# 0067: The Mac app shows its own notifications

## Context

The engine has news for a person who is not looking at the dashboard: a new top pick, or
scanning that stopped working. macOS credits a notification to the program that posts it, and
a click opens that program. An engine that posts through `osascript` therefore sends its
news as Script Editor, and a click opens an empty script window. A test run or a scratch
workspace posts on the same screen, where nothing tells its news from the installed app's.

The Windows app already shows the engine's alerts itself, from files the engine leaves for it.

## Decision

- An engine never posts a notification. It leaves each alert for the app that started it, in
  the folder the app names in its environment, on macOS as on Windows. An engine no app
  started has no folder and shows nothing.
- An alert may name the dashboard path a click opens. One new pick opens its role, several
  open Top picks; an alert without a path opens the app.
- Notifications are on from the start, with a switch in setup's At login step and in the
  panel's Settings. macOS is asked when the person continues past that step with the switch
  on, or turns it on later.
- A person whose setup did not ask is asked once Top picks is on or the first alert arrives.
- Updates keep their own window ([0021](0021-update-window-replaces-notifications.md)).

## Consequences

- A notification carries the app's name and icon, and a click leads to its subject.
- News needs macOS's permission. A person who refuses it still has the dashboard's own
  notifications, and the Settings row says how to allow them again.
- A source install on a Mac shows no desktop notifications, and neither does a test,
  a dev server or a scratch workspace.
- Enforced by `backend/tests/test_osnotify.py`, `EngineAlertTests.swift` and
  `NotificationTests.swift`; described in [ui.md](../ui.md#mac-notifications) and
  [architecture.md](../architecture.md).

## Alternatives considered

- **Keep `osascript` and change the words.** No script can choose the sender or what a click
  opens.
- **Bundle `terminal-notifier`.** Another program to sign, ship and update, still under its
  own name, for what the app can do itself.
- **Show no desktop notifications.** It needs no permission, but a person learns of a new
  pick only by opening the dashboard, which is what Top picks saves them.
- **Ask for permission at the first alert only.** The question then comes at a moment the
  person did not choose, and the alert it is about waits behind it.
