# 0033: Each assistant app can be given less than all apps get

## Context

Decision 0017 lets the person hold back a data category or an action group from
every assistant app at once. People connect more than one app, and they trust
them differently: one may be allowed to track their progress while another
only reads postings. The engine cannot tell apps apart by a credential: every
app calls through the same `roleband` command on the same machine
(decision 0016). What it can tell is the host the command names in the
`X-RoleBand-Host` header (`agent_hosts.caller`): `claude-code` or `codex` when
the command runs inside that app, `other` for anything else.

## Decision

Each app (Claude Code, the Codex app, and Other app for every other caller)
has its own choices, which can only narrow what all apps get.

- The choices for all apps (decision 0017) are a ceiling. Per app, the person
  chooses for each data category **shared** or **not shared**, and for each
  action group **on** or **off**. An app gets a category only while it is
  shared with all apps and not held back from that app, and an action group
  only while it is on for all apps and not off for that app.
- An app's choices live in the `agent_access` row under `apps.<app>`, beside
  the choices for all apps. A choice left out reads as open, and a row that
  holds an app choice the engine cannot read reads as everything off.
- The engine narrows the row to the calling app once per request, before it
  admits the operation, so every check that reads the switches (availability,
  refusals, answers that leave a category out) sees what that app gets.
- There is no switch per app. Connecting an app is the person's consent to it;
  the master switch still turns every app off at once.

## Consequences

- The Settings card shows a gear for all apps beside the master switch and a
  gear on each app's card. An app's dialog shows a choice that all apps lack
  as locked, since opening it there would change nothing.
- The host header is declared by the caller, not proven. Per-app choices keep
  apart apps that run the `roleband` command as it ships; a program that sets
  the header itself gets that app's access. Every app is still on the
  person's machine, inside the trust boundary of decision 0016, and holding a
  category back from all apps keeps it from every caller.
- A refusal names the setting whose change would open the call: the app's own
  (`agent_access.apps.<app>.categories.<c>`, `agent_access.apps.<app>.groups.<g>`)
  when it alone holds the category or group back, else the one for all apps.
- `tests/test_agent_app_access.py` holds the narrowing to the ceiling and the
  per-host refusals.

## Alternatives considered

- **Per-app choices that can open what all apps hold back.** Two places could
  then decide one thing, and the choice for all apps would stop meaning all.
- **A credential per app.** The right base once the engine issues one, but the
  macOS engine has none to give; the header lets the person act on the trust
  they already place in each app now, and a credential can replace it later
  without changing the choices.
- **A switch per app.** Opening an app's dialog already says the person wants
  that app; a second switch would repeat the master switch for one app.
