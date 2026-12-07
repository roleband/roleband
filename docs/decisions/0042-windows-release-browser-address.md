# 0042: Windows release browser address

## Context

A person bookmarks the Windows app's browser address and keeps their theme, language
and saved filters there. [Decision 0003](0003-windows-local-http.md) gives every
engine a random hostname, so the address changes at every engine start even though
[decision 0041](0041-windows-retained-browser-ports.md) keeps the port. Plain HTTP on
loopback cannot prove to a browser which program answers. Windows accounts share
loopback ports, so while this account's engine is stopped, another account's
program can listen on the saved port. A browser that opens the address then
treats that program as the origin.

## Decision

An installed Windows release serves its browser at
`http://roleband.localhost:<saved port>`. A release is a packaged build whose
validated `build.json` names the release channel (`paths.RELEASE`). Every engine of
the account uses this same hostname. Trials, source runs (`ROLEBAND_LOCAL_AUTH=1`)
and other platforms keep decision 0003's random hostname per engine. The engine
derives the choice from its own release identity; no environment variable or
native argument selects it.

The rest of decision 0003 holds:

- Each engine has a random instance in its session record and discovery.
- Each API process has a fresh control key.
- Browser keys last only as long as the engine.
- The browser handoff is a single-use ticket in the URL fragment.
- Host and Origin must match the published origin exactly.

The hostname no longer changes, so these keys are what keep out a tab, CLI or
native client of an earlier engine. A new engine knows none of them: an open tab is
refused without a proof and stays refused until it is opened again from the app. The
tab says so once for the whole page, since no screen's own retry can succeed. When the
app opens the address in a tab that already shows it, only the fragment changes, so
the dashboard loads the page again to take the new ticket.

Discovery format 1 names either `http://<instance>.localhost:<port>` or
`http://roleband.localhost:<port>`. The Python client, which the CLI uses, and the
native host accept exactly those two.

The page code a stable origin keeps is bounded. The dashboard shell is revalidated
on every load (`no-cache`), bundles are named by their content hash, and the
dashboard registers no service worker.

## Consequences

The address changes only when the person chooses another port (decision 0041).
Browser storage for the address survives engine restarts and updates.

Accepted residual risk: suppose another Windows account on the same computer
listens on the saved port while this account's engine is stopped, and the person
opens the address then. That program becomes the origin in the person's browser. It
can leave page code in the cache or a service worker. A later app handoff opened in
that browser can show its ticket to that code, which can then act on the engine as
that tab. This needs a second account running hostile code on the same computer at
the right moment. Same-account compromise was already outside decision 0003's
boundary.

A per-engine hostname closed this risk because a hostname was never reused. Serving
the stable hostname over HTTPS, with the account's constrained issuer from
[decision 0040](0040-windows-local-tls-identity.md), closes it again: a listener
without that issuer's key cannot complete the handshake. That remains optional
hardening.

`backend/tests/test_local_http_auth.py` runs the request, handoff and refusal tests
through the real middleware at both hostnames. It also covers:

- discovery refusing any other origin;
- the release-only derivation;
- a new release engine refusing the previous engine's control key, browser keys and
  tickets.

The native `TransportTests` cover the same discovery rules and a signed request to
the release hostname. Browser acceptance on an installed release remains a release
requirement.

## Alternatives considered

- **HTTPS first.** Activating decision 0040 closes the residual risk, but it needs a
  trust prompt in each account, plus trust repair, renewal and browser acceptance,
  before anyone gets a stable address.
- **A random hostname kept per account instead of per engine.** The first time the
  person opens it while the engine is stopped, the Host header sends the hostname to
  the foreign listener. It protects no more than a fixed name, and it is a worse
  address.
- **The native host choosing the hostname through an environment variable.** That
  is one more input that could let a trial or source engine claim the release
  address, and the engine already validates its own release identity.
