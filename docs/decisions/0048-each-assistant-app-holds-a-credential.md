# 0048: Each assistant app holds a credential the engine accepted

## Context

Decision 0033 gives each assistant app its own access, and tells apps apart by
the `X-RoleBand-Host` header the `roleband` command sets from the variables its
host puts in every command it runs (`agent_hosts.running_host`). The header is
declared, not proven: a program that sets it gets that app's access, and the
person cannot cut one app off without cutting off all of them. Every agent
write acts as one principal, `agent`, so receipts and the changes feed's
positions cannot tell apps apart, and two apps that send one idempotency key
share one receipt.

Decision 0016 names what a fix needs: a distinct agent credential bound to a
principal and the workspace, not the control key with a client name beside it.

Requests reach the engine two ways. Where local authentication is required
(packaged Windows, or `ROLEBAND_LOCAL_AUTH=1`) every request is signed with the
account's control key, which the command reads from private discovery. On macOS
the engine trusts loopback (0016). A credential has to work under both, and
under host sandboxes that may not let a command write the host's own folder.

## Decision

- **A credential per app, kept as a hash.** The command makes a random secret
  for the app it runs under (Claude Code, the Codex app), saves it in that
  host's settings folder (`~/.claude`, `~/.codex`, or the folder the host's
  variable names) in a file only the account can read, keyed by workspace, and
  only then registers it with the engine, sending its SHA-256 hash. The engine
  keeps the hash, the app, the workspace and when the credential was
  registered, allowed and revoked. The secret crosses the wire only inside
  later requests, never to be stored by the engine.
- **The first credential is accepted; every later one is the person's.** An
  app's first credential in a workspace is active at once: connecting an app
  is the person's consent to it (0033), and an app connected before
  credentials keeps working through the upgrade. Once an app has held an
  active credential, a new one is pending until the person allows it on the
  app's card in Settings › AI, and allowing it retires the old one. A request
  with a pending credential is refused as `credential_pending`. So an
  assistant that was cut off cannot connect itself again through its own
  calls, and a caller that names an app cannot take over that app while the
  app has a credential. Under loopback trust a local process can still call
  the allow route itself (see Consequences).
- **The credential, not the header, names the app.** A request with an active
  credential acts as that app: its narrowing (0033), and the app as the
  principal on receipts, activity rows and changes feed positions, so a
  reconnected app keeps its receipts. The header is ignored. A request without
  a credential is `other`, under the `agent` principal, once the app its
  header names has held one; before that the header still names the app.
- **Revocation is per app and immediate.** Revoke on an app's card marks the
  credential revoked; the row stays. A request with a revoked or unknown
  credential is refused (`credential_revoked`, `credential_unknown`) and listed
  in Activity, never served as `other`, so the assistant can tell the person
  what happened. The command keeps sending a revoked credential until
  `roleband connect` replaces it, and the new one waits for the person. The
  master switch and every access choice work as before.
- **Registration is part of the transport, not an operation.** It needs the
  master switch on and nothing else, so an app the person lets only read still
  gets its credential.
- **Upgrading needs no reconnect.** The first call under a host that finds no
  saved credential for the workspace makes and registers one. Where the host's
  folder cannot be written, nothing is registered and the call goes as before,
  until `roleband connect` runs where it can write. A retry that crosses the
  upgrade replays its receipt: an app that finds no receipt of its own under a
  key reads the `agent` receipt that its own write, admitted without a
  credential, left under that key (the write's change row names the app), and a
  changes feed position taken as `agent` stays readable.
- **Bound to the workspace.** A credential is accepted only by the workspace it
  was registered in, so a scratch copy that takes a new workspace identity
  (0016) accepts none of the original's.
- **Both local protection modes keep their transport.** Under required local
  authentication the request is still signed with the control key and the
  credential rides inside it; under loopback trust the credential is the only
  thing the request carries. Neither mode's boundary moves.

## Consequences

- Supersedes 0033 where it says the host header names the app and in its
  consequence that a program setting the header gets that app's access. The
  choices themselves, the ceiling and the refusal settings are unchanged.
  0016 is unchanged: the boundary is still the machine under loopback trust
  and the account under signed requests.
- A process of the person's account can read a host's folder, and with it
  that app's credential, as it can read discovery's control key; under
  loopback trust any local process can also call the Settings routes that
  allow and revoke. The credential makes an app's identity something the
  engine accepted and the person can revoke, and keeps a forged header from
  borrowing another app's access; it does not keep one same-account program
  from posing as another whose files it can read.
- Scripts and the person's own terminal call as `other` under the `agent`
  principal, as before.
- `status` says which app the engine took the call as and whether a
  credential named it.
- The Settings card shows each app's credential: active since, pending with
  Allow, revoked; and Revoke for an active one.
- `tests/test_agent_credentials.py` holds two apps with different access, a
  revoked app beside a working one, retry attribution across the upgrade, and
  the refusals of a forged header, a pending, a revoked and an unknown
  credential.

## Alternatives considered

- **The engine makes the secret and hands it back.** A sandbox that lets the
  command reach the engine but not write the host's folder would leave an
  issued credential the client never kept, and the app would drop to `other`.
- **Sign each request with a per-app key.** The engine would have to keep each
  key in a form it can sign with, not a hash; the control-key signature
  already proves the transport where one is required.
- **A principal per credential.** A reconnected app would lose its receipts
  and feed positions; one app holds one active credential at a time, so the
  app is the principal.
- **The person approves every credential, the first included.** Connecting is
  already the person's act, and an app connected before credentials would stop
  working until someone clicks.
- **Accept any new credential, replacing the app's current one.** Any caller
  naming an app could take that app's access and lock the real one out, and a
  revocation would last until the app's next call.
- **One credentials file beside the command's contexts.** It would put every
  app's credential in one place; a host's own folder is where a person looks
  to disconnect it.
