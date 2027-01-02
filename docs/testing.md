# Testing

Which checks a change needs, what a good test looks like here, how to run each
suite, and what CI runs. Setup is in [development.md](development.md).

## Change-scoped gate

Run the checks for every surface your change touches, from the directory
shown, and report any check you skipped with its reason.

| Change | Commands |
|---|---|
| Any change | From the repository root: `python backend/scripts/check_comment_hygiene.py` and `python backend/scripts/check_project_name.py` (standard library only, seconds) |
| Docs only (`*.md`, `docs/images/`) | From `backend/`: `.venv/bin/python -m pytest -m reads_docs`, the tests CI runs for such a change; the link check runs in CI |
| Any backend change (`backend/`) | `.venv/bin/ruff check tracker tests scripts ../sdk/python ../examples`, `.venv/bin/lint-imports`, `.venv/bin/mypy`, `.venv/bin/python -m pytest`; a new module under `tracker/` is type-checked without being listed |
| Native Mac launcher | From the root: `launcher/macos/test-core.sh`, `node dashboard/scripts/export-launcher-copy.mjs --check`, and `launcher/macos/build-app.sh`, then `python3 launcher/macos/test-transport.py` with the built app's `Contents/MacOS/RoleBandLauncher` to test its HTTP client. `test-core.sh` also fails a run that ended early with status 0: every test that started must have ended, and every test bundle must have printed its `Test run with N tests` line (`Tools/whole_test_run.py`). A test that needs AppKit's event loop, as a real quit or a window's timeline does, runs in a process of its own (`AppCopy.swift`): afterwards a window-server event can stop the main run loop, which ends a test process with status 0. Installer changes also run `python3 -m unittest discover -s launcher/macos/Tools -p 'test_*.py'`, and from `backend/` `.venv/bin/ruff check ../launcher/macos/Tools ../launcher/macos/test-transport.py`, and build/mount/verify the disk image with its pinned packaging tools. Source installation and release tests replace external commands, use scratch app folders, and never register launchd or contact GitHub. Update staging, transaction and helper tests use scratch app folders and stopped Postgres clusters; a release trial still needs the persistent signing identity and a previous release's real data. Run the deploy and CI workflow contracts for installer/workflow changes. Test first open, login approval and return from Settings, Escape, browser reopening, sleep/wake, and the update window while typing in another app and over a full-screen app on a real Mac. |
| Standalone Mac bundle | Build the dashboard with `deploy/build_dashboard.sh`, install `zstd`, then use `launcher/macos/build-bundle.sh` to build a candidate without private keys. A change to the backend requirements or constraints regenerates `launcher/macos/runtime-lock.txt` with `Tools/lock_runtime.py`. Move its Swift build folder aside, make the app read-only, then run the app executable with `--check-copy` and `--check-engine` plus a new scratch directory. The probe refuses an external database, writes only its own state and verifies unchanged bundle hashes. It runs the bundled interpreter in isolation, checks native imports and that every skill `roleband connect` installs, the command's operations index and the dashboard shell are in the app, starts a scratch database with vector and pg_trgm and installs the SDK wheels offline; it never starts setup or owns a source installation. Use `Tools/release.py candidate` to package it. Locally, `Tools/signing.py seal` copies the candidate into a new app signed with a scratch keychain and release public key; `Tools/release.py prepare` verifies nested signatures, release provenance, the image checksum and Ed25519 signature. A separately trusted public key is required for verification and local attachment. The release identity comes from `generate --spare-directory`, which asks for the release-key passphrase and the certificate password; `import` asks for the certificate password and `prepare` for the passphrase when used. |
| Pre-launch installation guide | Also run `node launcher/macos/Tools/test_guide.mjs` after installing the dashboard dependencies and Playwright Chromium/WebKit. It tests offline file navigation, language persistence, the no-warning branch, recovery, keyboard controls, responsive themes and the no-JavaScript fallback. Verify the Settings link with real Safari and Chrome; WebKit engine tests alone do not prove Safari's external-protocol handling. |
| API route or response model | The backend checks; `.venv/bin/python -m scripts.export_openapi`, then `npm run gen:api` and `npm run build`; commit both generated files. A route added or removed also runs `.venv/bin/python -m scripts.freeze_route_table` |
| Model or migration | `.venv/bin/alembic upgrade head`, then `.venv/bin/alembic check`, which must report "No new upgrade operations detected"; `.venv/bin/python -m scripts.freeze_schema_metadata`; the backend checks |
| Listing or detail connector | The backend checks including `tests/contracts/`; the new fixture (scrubbed with `scripts.scrub_fixtures`) and harness entry; a `SOURCE_REVIEWS` row; `.venv/bin/python -m scripts.smoke_adapters <company> 5` |
| Pipeline, persistence or post-pass | The backend checks (including `tests/test_pipeline_lifecycle.py` and `tests/test_post_passes.py`); `.venv/bin/python -m tracker.daily --max-list 150 --no-hydrate -v` |
| Dashboard component or logic (`dashboard/`) | `npm run lint`, `npm run knip`, `npm run test:unit`, `npm run build` |
| A primitive, a story or the workbench (`dashboard/src/ui/`, `dashboard/.storybook/`, any `*.stories.tsx`) | The dashboard checks plus `npm run build-storybook` and `npm run test:workbench`, which runs axe over every story in both themes. Chromium only, so it runs on macOS as it is, on the installed Google Chrome unless Playwright's own Chromium is there |
| Dashboard route or UX | The dashboard checks plus `npm run test:ux`; `ROLEBAND_UX_MODE=build npm run test:ux` before pushing (on macOS, `deploy/check_local.py ux --docker-browsers`); a run of a new spec on its own |
| UI that reads a changed API | Start the API (`.venv/bin/uvicorn tracker.api.app:app --port 8010 --no-proxy-headers`) and `npm run dev`, load the changed route on `http://localhost:5173`, and check the browser console and network |
| The product's icon (`brand/`) | From the root: `python brand/write_icons.py` (standard library only), then look at the changed icons at their real size on light and on dark. From `backend/`: `.venv/bin/ruff check ../brand` and `.venv/bin/python -m pytest tests/test_brand_icons.py`, which draws every file again and fails when a committed one differs |
| A dataset file (in a `roleband-data` checkout) | From `backend/`: `.venv/bin/python -m scripts.check_datasets --root ../../roleband-data`; then `scripts.data pin --try ../../roleband-data` and the backend checks; `scripts.data pin` once the data is pushed ([development.md](development.md#7-change-a-dataset)) |
| A workflow (`.github/workflows/`) | From the root: `docker run --rm -v "$PWD:/repo:ro" -w /repo rhysd/actionlint@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667`, the image CI runs (1.7.12), with its shellcheck; from `backend/`: `.venv/bin/python -m pytest tests/test_ci_workflow_*.py` |
| User-facing text | `npm run copy:check`, and `npm run test:unit`, which fails while a translation is stale (see [copy.md](copy.md)) |

`CommandTests` exercise the Windows console executable against a process boundary
probe: argument boundaries, Unicode, separate streams, caller directory and
selectors, independent concurrent commands, exit status (including 1 when the command
cannot start its client), Ctrl+C, broken pipes,
absent input and cleanup of descendants when its caller ends.
The Windows CLI console regression also interrupts real Python subprocesses
while HTTP headers or body bytes are withheld and checks a prompt exit with the
interrupted JSON envelope. The process probe alone does not exercise Python's
network wait. Package tool tests execute the manifest transformation and validate
every channel's alias with the Windows SDK, and that a release names the app, not the
command, whichever application the manifest lists first. Runtime package identity and alias
activation need a registered synthetic package and ordinary terminals; development
registration can exercise these without signing. Signed MSIX acceptance separately
checks installed-file permissions, publisher trust and the release lifecycle.

Local TLS identity tests exercise offline key renewal, expiry and clock refusal,
fresh verified OpenSSL handshakes and negative DNS/IP/purpose certificates. Windows
storage tests use real private ACLs, exclusive leases, rename denial and publisher
termination around the atomic commit. A served context is checked to present a
renewed leaf without a new server, and `test_windows_http_engine.py` starts the real
API asked for HTTPS: issuer-pinned clients reach it, a client pinning another issuer
is refused, and an identity it cannot serve leaves it on plain HTTP. Storage
exhaustion is fault-injected; these tests do not fill the disk, enroll OS trust, or
open the HTTPS origin in a browser.

`test_windows_ports.py` checks real exclusive IPv4/IPv6 ownership, IPv4 alone only
where `::1` cannot be bound (simulated) and never where it is merely busy,
saved-choice recovery, invalid and stale acceptance, another workspace's saved port set aside,
a failed record write retried without stopping the engine, and private record
refusals; a move of a serving engine that commits only on acceptance and only then
lets the old port go, a busy target refused with the selected-port record unchanged, and an
unaccepted move returned to the old port and reported. `test_windows_http_engine.py`
restarts the actual API on borrowed dual listeners and checks IPv6 requests and
continued reservation, and moves it to new listeners while the old ones stay held. Native
`BrowserPortTests` check proof parsing, move answers and localized conflict controls;
`PortSettingTests` the Settings port card and how a move is answered; a
`LifecycleTests` stand-in moves while its server is silent for four seconds, which is not
a failure, and one whose move is abandoned reports the failure from the new port and is
silent for five seconds before serving its old port again, which is not a failure either;
`EngineTrialTests` occupy a saved port, race its suggestion, select another and
crash/recover the source engine without losing its accepted choice. Native Settings
also needs a real-window check of the suggestion, manual input, invalid and
browser-blocked values, keyboard focus and recovery after the conflict clears, and of the
port card: Change, a move that lands, a port in use and Back to the copy's default port.

The source-engine tests read the native interpreter from `pyvenv.cfg`; create the
virtual environment directly with the base Python.

The Windows native host runs from the root with `dotnet test
launcher/windows/RoleBand.EngineHost.Tests`, on the .NET SDK that `global.json` names
exactly: each SDK patch brings its own native-compiler packages, which Setup's lock file
records, so a new SDK is a change to `global.json` and that lock together. Set `ROLEBAND_WINDOWS_TRIAL_RESOURCES`
to an assembled trial's `Resources` directory to include its packaged runtime;
without it that test explicitly reports inconclusive. The tests use private
synthetic databases and verify authenticated requests, refusal of forged and
stalled responses, an exclusive desktop lease, retained roles, clean shutdown
and automatic recovery after terminating their owned engine. `LifecycleTests` drive
the session against a stand-in engine process built from the engine's own record,
discovery and health code: one stop request per engine, a preserved engine and lease
when a stop is not confirmed, both let go once that engine exits so the next start reaches
Ready, one-click retry after failed preparation, the restart limit, an engine that never
answers, a preparation that stops changing (one that keeps changing outlasts the deadline),
three failed reads in a row after Ready (an answer between them ends the row), an engine
whose input is full, whose unread port acceptance is a failed read, a stop during the wait before a restart, a stop
that a process holding the engine's output open does not hold up, recycled process IDs, a
record that names no running engine, and a timestamped host log with one rotated copy. The same
stand-in drives `UpdateCoordinator` with recording package-manager and command stand-ins:
an update is journaled only after the engine stopped, a refused journal never switches the
package, a switch Windows refuses is resumed as never happened, an update or undo cancelled
while the engine stops records and installs nothing, an update this version left applying
goes to Windows' deployment log first, even with updates unavailable, while a status that
cannot be read settles nothing, and the new version settles the update by its preparation;
the real package switch needs an installed trial. `UpdateWindowTests` hold when the update window
opens, waits for setup or an update, or lets a release go; Later's three days and its third Later;
an important release's day after any Later and its recommended line;
what it shows from the offer to Windows' install; and a real window that takes neither the
foreground nor a click's activation, and shows on top wherever the desktop lets any window be
topmost (a hosted runner does not). Build the actual
app with `dotnet build launcher/windows/RoleBand.App -p:Platform=x64` and
check on Windows: the icon's flyout opens by the icon and closes on a second click, Esc or a click
elsewhere; the right-click menu's bold default, pause and Quit; Settings and setup; the update window
while typing in another app, which stays on top and keeps the keyboard while its buttons answer the first click; Quit
stops the engine. A source run started with `--simulate-update <scenario>` plays the update commands and
Windows' installer instead of the real ones, opens Settings and presses what the scenario follows,
so each update state (a download, a pause, a full disk, Windows' install, a failed update, an Undo
and its refusals, the next open's result) can be looked at without a signed build;
`SimulatedUpdate.Scenarios` names them, and `--theme light` or `dark` draws in that theme. A
packaged app ignores both. `TrayTests` hold every engine state to a name in all three languages, Open Radar to Ready,
the icon's name to the shell's limit, and the icon's flags to never asking for a tooltip. `CompanionTests` drive the flyout, the icon's badge and the
menu with status replies in the engine's schema: the summary for a scan, rest, a pause, a hold, an
engine on its way and a stopped engine; the menu's order, its one bold default, a pause as a checked
item that can only be lifted, and items left out rather than greyed; the default command, and a
launch from Start waiting for the engine rather than opening Settings; the Settings banner; and
words in all three languages. `TrayArtTests` hold the notification-area icon to one file per state and
taskbar theme, each frame taken at the size it was drawn for, and the flyout's place against a
taskbar on any edge, an auto-hidden one and a second display. The icon files come from
`brand/write_icons.py`; `backend/tests/test_brand_icons.py` holds each to its size, each state to a
shape of its own and each frame to one ink.
`ScanTests` drive the scan model with status replies in the engine's schema: which press
each scan queue allows, the picture against the status card, the gold place, the new-roles link,
the schedule line, words for every state in all three languages, and Scan now and Pause refusing a
state that moved without sending a change. `EngineTrialTests` read a real engine's status, pause and
resume its schedule and open New through a browser handoff; Scan now is left to a manual check,
because it reads real job boards. `SetupTests` hold first open to its rules: nothing runs before
Welcome's Continue, an existing database never waits there, Get ready waits for the database and
service but not the model, the start-with-Windows choice registers only on a change or on leaving
the last step and stays when Windows refuses, the last step completes only with an engine that
answers, there are three steps, and every page has Windows words in all three languages. The startup task itself needs an installed package; a source run reports it
unavailable. `AboutTests` hold the update row to a check the feed answered, a failure or rate limit
to Couldn't check with Check now still offered, the choice to its pinned English words, and Start
with Windows to Windows' own state; they also run the engine's own `update consent`, `status` and `check`
on a throwaway folder, where a source build has no release identity and asks nothing of the feed.
`EngineAlertTests` and `tests/test_osnotify.py` both read `launcher/windows/contracts/engine-alerts.json`:
the engine is given the folder the app reads, an alert is shown once in the order written and its
file is gone, a file still being written waits, a malformed, stale or undeletable one is never
shown, a burst shows the first few, and the words reach Windows as text. The Mac app's own
`EngineAlertTests` hold it to the same contract, and `NotificationTests` hold when macOS is asked,
what a refusal or the switch stops, and what a click opens. Neither reaches Notification Center, so
the question and a real click need an installed app. Windows notifications themselves need an installed package; a source run takes the
alerts without showing them. `SessionEndTests` send Windows' end-of-session messages to a real
window on its own message loop, whose posted work arrives as window messages, as the app's
dispatcher's does: when Windows confirms the end (an install's or a sign-out's), and never on the
query alone, an end called off or a listener that is gone, the engine stops before Windows is
answered, even when its steps need the window's thread, and for at most the patience; the app is
asked to close once, only after the answer, and a Quit already under way also goes on only then; an
engine that did not stop keeps an ordinary Quit open but not Windows' end; and the app asks to end
before processes at the default shutdown level. `TrayHookTests` hold the icon's hook on such a window
to a shell that refuses the icon, as at sign-in: the app runs on without it, tries again on a timer,
hears once when the tries are spent or at once when an icon that was shown cannot join a new taskbar,
and tries again when the taskbar is created, and an exception from the add or a handler never leaves the window
procedure; a hook its owner dropped stays callable until removed. `FirstInstallTests` also hold Setup
to stopping when it cannot read whose desktop it runs on, its trust step to an exit code whatever
fails, and any error of an attempt to a page with buttons once the download is removed. That the
built app then exits is checked by asking a running source run to close through Restart Manager
(`RmShutdown` without force), which reports whether it closed.
Check generated native
copy with `node dashboard/scripts/export-launcher-copy.mjs --windows --check`.
Packaging tool changes run `python -m unittest discover -s launcher/windows/Tools -p "test_*.py"`:
assembly refuses tracked edits, untracked files and ignored files in the engine
sources, a bundle that lacks a skill `roleband connect` installs, the command's operations
index or the dashboard's shell, a release identity that is not RoleBand's own package and publisher on the
shared feed with a spare key, and a trial identity for that feed or another package,
and never gives a trial the release identity. A Store build trusts no update identity, names the
GitHub copy, and is refused while `store-identity.json` is not filled in, filled in part way, or
names the GitHub copy's or the trial's package or publisher; `store.py check` refuses the test
identity, a revision other than 0, a version before 1.0.0, the GitHub copy's kept folder or `unvirtualizedResources`, and
passes the manifest `Package.ps1` writes for a Store bundle, which the Windows SDK also validates. `runtime-lock.txt` must agree, name for
name and version for version, with `backend/requirements.txt` and
`backend/constraints/windows-x86_64.txt`, and hash every wheel; the lock resolves only on
Windows, so a backend pin change also reruns `Tools/lock_runtime.py` there. `Package.ps1` refuses a bundle edited,
extended or trimmed after assembly, one naming no channel or two, and a release
without its publisher, and can package the same bundle again. `identity.py check`
refuses a certificate that is not the committed one, lacks its private key, names
another subject or expires within a year; a failed `generate` leaves both folders
empty, and on Windows .NET opens the signing file with its key, as `signtool` does.
`release.py prepare` refuses a release package that keeps the trial's folder or name,
and a release key whose passphrase is missing or wrong, with a reason; `release.py important` attaches a mark only
with the release key, to a published release with all four Windows files, once. Its `resources.pri` step, which lets Windows find
the sized icons and keeps the app's own resources, is checked by dumping the file with `makepri`. MSIX packing alone does not prove installation, retention or package recovery.

`launcher/windows/Tools/PackageContextProbe` exercises the native package-policy
bootstrap against installed trial resources. Build it with `dotnet build`, then
launch its executable with `Invoke-CommandInDesktopPackage` using the installed
trial's family and app ID, without `-PreventBreakaway`. Pass absolute
`--resources`, fresh synthetic `--state` and writable `--report` paths in `-Args`.
Its JSON report requires authenticated fixture reads, retained rows after restart,
and clean shutdown. Keeping the policy switch on the launcher under test prevents
the test runner from masking a broken bootstrap. This needs an installed trial;
ordinary unpackaged native tests cannot verify package-context inheritance.

`tests/test_windows_checkpoint.py` exercises real PG16 exports and scratch restores:
Unicode and dated observations, saved-role state, sequences, a concurrent commit,
damaged archives, mismatched restored data, private storage and refusal of an
existing or overlapping target. It also runs the desktop command against stopped
app-owned synthetic clusters and verifies both lifecycle leases. Run it on Windows
with explicit throwaway state overrides. Scratch clusters are stopped and retained.
The operator entry point is `backend/desktop.py --source checkpoint create` with
explicit `--pgdata`, `--database`, `--destination` and `--verification-state`;
`checkpoint verify` takes `--checkpoint` and a fresh `--verification-state`.
Neither command restores over the source database. These checks do not establish
package rollback or a complete update recovery transaction.

`tests/test_windows_recovery.py` terminates real drill coordinators before and
during scratch database startup, then exercises retry, abandonment, changed
checkpoint refusal, damaged journals and live lifecycle leases. It verifies that
unfinished drills block run/prepare/seed and direct embedded-server startup, while
abandonment preserves the original database, credentials, key and saved roles.
The native `RecoveryTests` verify that blocked startup never spawns an engine and
releases its desktop lease. The command is `desktop.py --source recovery begin
--state <retained-state> --checkpoint <verified-checkpoint>`; `status`, `retry` and
`abandon` require the same explicit `--state`. Run these only with synthetic trial
state. They establish scratch recovery behavior, not database promotion.

`tests/test_windows_restore.py` promotes real bound checkpoints, verifies retained
encrypted settings and byte-identical displaced databases, and rejects changed
keys, passwords, schema heads and unbound checkpoints. It terminates a real
coordinator during preparation and uses Windows sharing handles to interrupt
directory promotion and metadata publication. Resume must recognize an already
completed switch; abort is allowed only before that switch. A final check that keeps
failing after the switch is reinstated: the original returns byte for byte with its
credentials, key and later history, and a reinstatement interrupted at each
directory move or the reader-floor write resumes. Native `RestoreTests`
require pending restores and newer reader contracts to stop before engine spawn.
The operator command is `desktop.py --source restore begin --state <retained-state>
--checkpoint <bound-checkpoint> --preserve-current`; `status`, `resume`, `abort`
and `reinstate` take the same explicit `--state`. Use synthetic trial state. These checks prove
offline checkpoint promotion, not signed application rollback.

`tests/test_windows_migration.py` runs `desktop.py prepare` on real app-owned state
one migration behind head. A migration made to fail leaves the previous schema and
a verified checkpoint bound to its heads and credentials, which a retry reuses;
a blocked checkpoint folder stops the upgrade; a current schema takes no checkpoint.
The guard's own cases check reuse only while the archive and history are unchanged.

The engine and the native host each validate the retained records that gate
startup: storage metadata and the restore and drill journals. Both read the cases in
`launcher/windows/contracts/retained-records.json` (`tests/test_windows_records.py`
and native `RecordContractTests`) and must reach each case's verdict: accepted,
damaged, needs a newer reader, or unfinished. A rule changed on one side is a new
case there, so the other side fails until it agrees.

`tests/test_windows_restart.py` terminates a real scratch postmaster and verifies
automatic restart with Unicode history, saved state and unchanged credentials/key.
It also exercises PID reuse, an unrecorded live postmaster, foreign or malformed
PID records and refusal to restart from a cancellable child. Stale PID evidence is
retained. PostgreSQL's active log stays outside PGDATA. The native lifecycle tests
start with a dead predecessor record from a different resource root or retained
state; a live predecessor, of this installation or another, remains a refusal.

The native engine-host integration tests accept `ROLEBAND_HOST_TEST_RESOURCES`
pointing at an assembled app's `Contents/Resources`. They exercise its real
Python, Postgres, supervisor and API with a new scratch home and database;
network jobs run in dry-run mode. Without an assembled bundle those two tests
are explicitly skipped. The remaining host tests use scratch interpreters and
process groups and never signal an installed engine.

## What a good test is

A test is a behaviour contract, not coverage. Name the invariant in the test
name or docstring, then write the smallest test that fails when it breaks.

- **It fails for a plausible broken implementation.** Prefer fail-first: run
  the test before the fix and watch it fail. When that is not practical,
  mutation-check it: remove the guard, revert the fix or break the branch the
  test covers, and confirm the test goes red.
- **Negative paths are required where behaviour branches**: empty results, a
  failed fetch, a rollback, an unknown provider, source drift, a capped scan.
  Show a guard refusing what it must refuse. Plant data that must not leak
  with absurd values, so a leak shows in the answer.
- **Mock at the boundary, never the subject.** Replace the network, the clock,
  storage and outside services. Behaviour that needs real SQL (upserts, unique
  indexes, retractions) runs against real Postgres.
- **Test a value through the parser that produces it.** An adapter that
  parses with `ijson` sees `Decimal`, not the `float` a hand-built dict carries.
- **No snapshot-only or "current output" assertions.**
- **Assert what the user sees.** Select by role, label or text, and add an
  accessible label when the UI has none. Assert "visible and clickable" where
  the element paints, with `expectOnTop` and `pointAndClick` in
  `dashboard/tests/ux/paint.ts`: `toBeVisible()` passes for a covered element.
- **Realistic data.** Postings carry company, level, family, location, pay and
  lifecycle fields. Dashboard tests build API responses from
  `dashboard/src/test/fixtures.ts` and read UI text through `msg()` from
  `dashboard/src/test/msg.ts`.
- **No real waiting.** Inject clocks and sleeps. Failure fixtures may use
  `Retry-After: 0` and zero pacing when timing is not the contract, but keep
  the request-count assertions. A race between two database sessions waits on
  Postgres's lock queue (`until_waiting` in `backend/tests/barriers.py`), never
  on a fixed sleep: under load a sleep ends before the second session reaches
  its read, and the test passes with the lock removed.
- **Never weaken, skip or delete a test to land a change.** When the expected
  behaviour changes, change the test in the same PR and say why.
- If a check is slow or flaky in the browser, move it down-stack to Vitest or
  pytest and keep one UX test for the user path.

## Suites

| Suite | Where | Command | Covers |
|---|---|---|---|
| Backend | `backend/tests/` | `.venv/bin/python -m pytest` | Logic, API routes, persistence, adapter parsing |
| Registry contracts | `backend/tests/contracts/` | `.venv/bin/python -m pytest tests/contracts` | Every registered connector and provider |
| Backend static | `backend/pyproject.toml` | `ruff`, `lint-imports`, `mypy` (full lines in the gate below) | Lint, layer contracts, types for every module `[tool.mypy] exclude` does not name |
| Dashboard unit | `dashboard/src/**/*.test.{ts,tsx}` | `npm run test:unit` | Vitest + Testing Library (jsdom); also typechecks `tests/ux/` |
| Dashboard UX | `dashboard/tests/ux/` | `npm run test:ux` | Playwright on desktop Chromium and iPhone 14 (WebKit) |
| Dashboard workbench | `dashboard/tests/workbench/` | `npm run test:workbench` | Playwright on desktop Chromium over the built workbench; `npm run build-storybook` writes what it reads |
| Dashboard lint, build | `dashboard/` | `npm run lint`, `npm run build` | Import rules, TypeScript, bundle size |
| Dashboard dead code | `dashboard/knip.jsonc` | `npm run knip` | Unused files, packages and exports; an export only its own file uses loses `export` |

Backend commands run from `backend/`, dashboard commands from `dashboard/`.
Backend tests run in parallel: `-n auto` in `backend/pytest.ini`, sized by
`backend/conftest.py` to the machine (at least 4 workers, at most 10, leaving
cores and memory free); unattended preflight runs 4. It also gives NumPy's OpenBLAS
one thread, unless `OPENBLAS_NUM_THREADS` is set, because each thread's buffer is
committed in every worker. `--shard INDEX/TOTAL`
(also in `backend/conftest.py`) runs one of TOTAL parts of the selection, split by
test file, as CI does. Use
`.venv/bin/python -m pytest -n 0` for `--pdb` or readable output. Install the
Playwright browsers once with `npx playwright install chromium webkit`.

Vitest isolates each file in a VM worker with a 512 MB recycling threshold.
The native bundler integration tests use a Node process: its native callbacks
require objects from Node's own realm. DOM tests retain jsdom and the shared
cleanup setup. Both projects retain file isolation and run through the same
`npm run test:unit` command.

Plugin authors test against `FakeHost` in
`sdk/python/roleband_plugin_sdk/testing.py`; see [plugins.md](plugins.md).

### Local profiles and timings

From the repository root, `backend/.venv/bin/python deploy/check_local.py all`
runs the standard backend and dashboard gates sequentially; `all --parallel` runs
the backend lane (root checks, static checks, pytest) and the dashboard lane at the
same time. Each lane stops at its own first failure, the other runs on, and the
cluster cleanup waits for both. Choose `backend` or
`dashboard` for one surface, `unit` for dashboard unit tests plus UX typechecking,
or `ux` for a typechecked build and both browser projects. API/schema generation,
migration checks and live smoke commands in the change-scoped gate still apply
where required. The runner reports its own invocation; it does not certify the
supervisor's preflight.

On Windows, run `backend/.venv/Scripts/python.exe deploy/check_local.py windows`
from the root. It runs the Windows functional suite, packaging tools, native host
tests, WinUI build and a native publish of Setup. The packaging tests use PowerShell 7 (`pwsh`). `--test`
selects specific pytest files or cases instead.
`--windows-lane checkpoints|engine|suite|native` runs one CI lane (`suite` is the rest of the backend suite, which the
Windows app's engine runs too), `--windows-lane suite --shard INDEX/TOTAL` runs one CI shard of it, cut by test
file into shards of about equal time by the seconds each file took on Windows
(`backend/tests/windows-suite-weights.json`; a file it does not name keeps the path hash
the Linux suite's shards use), and `--backend-workers` sets the pytest worker count
(default four). A test still running after two minutes prints its name, every thread's stack,
the coroutines each asyncio task awaits and what each session on its scratch database waits for
into `pytest.log`, and runs on (`--stall-seconds`, from `backend/conftest.py`). One still running
after five minutes prints every thread's stack and its worker ends (`--hang-seconds`, through
faulthandler's own watchdog, so a call that holds the GIL cannot stop it); the lane does not
replace a worker that ends (`--max-worker-restart=0`), so the run stops at once and fails with
that test reported as crashed, instead of waiting for the job's limit. To refresh the weights,
download the `windows-test-results-suite-*` artifacts of one or more green `windows` runs
that have every current test file, one directory per run, and run
`.venv/bin/python -m scripts.windows_suite_weights <dir>...` from `backend/`; it takes each
file's median and refuses a run with a shard report missing, a report given twice or another
lane's report. Each run uses a short directory under
`%SystemDrive%\rb` for PostgreSQL, native test scratch space and reports. The bundled
PostgreSQL needs short-name aliases for non-ASCII paths. Keep scratch on a volume
that creates them. The runner stops its throwaway clusters, releases successful
scratch space and keeps reports and failed scratch state for diagnosis.

For browser tests on Windows, start Docker Desktop in Linux container mode and use
`backend/.venv/Scripts/python.exe deploy/check_local.py ux --docker-browsers --ux-workers 4`.
The same source snapshot, Playwright image version and offline build and browser
steps are used on macOS and Windows. Native Windows tests run on the host.

The runner keeps logs, JUnit/JSON test results and a timing report in a new
temporary directory outside the checkout. `--output` selects a new directory
there. It records HEAD, tracked and untracked source content, dirty paths,
interpreter/package versions, command arguments, per-step lane, start, wall and
CPU times, and the integration mode. A step's CPU time is its own process tree's,
so it stays correct while the lanes overlap. Changed source or installed packages invalidate the result with exit 76;
a failed command stops the profile and retains its evidence. CPU time sums work
across processes and is not elapsed time. Windows reports wall time and leaves
per-process-tree CPU time empty. Use a frozen worktree and run one heavy
benchmark at a time when comparing settings.

`--backend-workers`, `--unit-workers` and `--ux-workers` set independent worker
budgets. Unspecified values retain each suite's default. `--ci-parity` requires
backend integration tests with `ROLEBAND_REQUIRE_INTEGRATION=1`; ordinary local
skips remain visible in the report. The backend uses a separate temporary
Postgres cluster, and cleanup stops only clusters within this run's directory.
In a worktree, invoke the script with the main checkout's interpreter.

For a focused run, use `unit`, `ux` or `backend` with repeatable `--test` file/node
selectors. A focused run is recorded as such and does not replace a full gate.

The dashboard profile builds once and serves that artifact on its own port,
with separate browser results and a dead API proxy target. Standalone Playwright
also supports `ROLEBAND_UX_MODE=dev|build|preview`: `dev` starts Vite, `build`
builds and previews, and `preview` serves an already prepared build. Built modes
forbid `.only` and run the CSP checks. `CI=1` remains a supported built-mode
shortcut with two workers; local built mode uses the local worker default.
`ROLEBAND_UX_WORKERS`, `ROLEBAND_UX_PORT` and `ROLEBAND_UX_OUTPUT_DIR` override
the standalone worker budget, port and results directory. Every mode starts its
own server with a strict port; an existing server is refused.

`ROLEBAND_UX_SHARD=INDEX/TOTAL` runs one CI shard: whole spec files, balanced by
the seconds each took in a recorded run (`tests/ux/shard-weights.json`). A spec
with no recorded time weighs the median, so a stale file costs only balance. To
refresh it, download the `playwright-results-*` artifacts of one green `dashboard`
run on a commit that has every current spec, and run
`node scripts/ux-shard-weights.mjs <dir>/*/*/results.json` from `dashboard/`. The
script adds up every report it is given, so it refuses reports that leave a spec
file untimed in a project (a missing shard artifact) or time a test twice (the
reports of two runs). A spec too heavy to balance fails `src/test/ux-shards.test.ts`;
split it.

`--docker-browsers` (for `all`, `dashboard` or `ux`) runs the checked build and
both browser projects in Linux, in the Playwright image of the locked
`@playwright/test` version, with 12 browser workers unless `--ux-workers` says
otherwise. Lint and Vitest still run on the host. Use it on macOS for a full
browser run: there WebKit's window captures accumulate in WindowServer until it
aborts and ends the desktop session, and Linux has no WindowServer. A few specs
on the host are fine. The container
receives a tar of exactly the files the report fingerprints. Its packages are
installed once per image and lockfile, into a Docker volume named
`roleband-ux-node-modules-<hash>`; that install is the only step with a network,
so the build and the browsers cannot reach an API on the host. Containers carry
the run's label and cleanup removes any an interrupted run leaves. The mode needs
a running Docker engine and is never part of unattended execution: Docker stays
optional, and nothing the supervisor runs calls this runner.

The browser focus sweep waits for actual CSS transitions under reduced motion;
normal-motion and missing-ring controls retain the painted contract.

## The test database

Most backend tests are pure and need no database. A test that needs one takes
the `db_session` fixture from `backend/tests/conftest.py`:

- Each test process creates its own scratch database, `roleband_test_<pid>`,
  on whatever server the settings resolve to, so parallel workers never
  collide. Locally that is the embedded Postgres, which starts on first use;
  in CI it is a Postgres 16 service with pgvector, named by
  `ROLEBAND_DATABASE_URL`. When the settings resolve to a cluster the Mac app
  made, every test that needs a database fails and names `ROLEBAND_PGDATA`; the
  suite never starts the app's database.
- The schema is built from the SQLAlchemy models with the `vector` and
  `pg_trgm` extensions. Before each test every table is emptied and every
  sequence its columns own is restarted. The tables holding committed rows are
  emptied with one `DELETE` statement, which creates no files; a table past
  1 MiB, dead rows and indexes included, is truncated instead, and every table
  is truncated while another session on the scratch database is inside a
  transaction. The database is dropped at session end. Tests never touch your `roleband`
  database.
- `api_client` drives the real FastAPI routes on the scratch database, a fresh
  session per request, so commit your seed rows.
- A workspace many tests start from goes through `built_once`
  (`backend/tests/snapshots.py`): the first test of a process builds it, and later
  ones get a copy of its rows. The copy holds the database only, so keep a patch in
  the fixture around it.

Autouse guards fail a test that reaches the live database
(`tracker.db.session.get_engine`; take the `scratch_scope` fixture instead,
which points every module's `session_scope` at the scratch database), refuse a file lock in the checkout's `data/` (where the
live run locks are; give the code a data directory under `tmp_path`), refuse
DNS, answer the outage and power probes, keep usage sharing off, and give each
test its own secret key file. A test of one of those features sets its own answer. A test
driving a route that would really start a scrape or spend money also takes
`no_escape`, which refuses subprocesses, signals and outbound HTTP.
`backend/tests/test_process_tripwire.py` fails a module that can start or signal
a process unless it is named there, and a test module that can reach one without
`no_escape`. The embedding model's process is named apart, as contained: it runs only
this code and ends with its owner, so a test module that reaches it needs no `no_escape`.

**Skips.** With no reachable server, database tests skip locally. CI sets
`ROLEBAND_REQUIRE_INTEGRATION=1`, which turns every skip into a failure unless
its reason matches `OPTIONAL_SKIPS` in `backend/tests/skip_policy.py`. A new,
legitimate skip is added there with the reason it may stay a skip. A test that
makes a symbolic link takes the `symlinks` fixture: it skips on a Windows account
without the right to make one (turn on Developer Mode to run it), never in CI.

**Clusters that outlive their run.** The embedded server stays up after the
last process that opened it exits, as the app needs, and each running cluster
holds a shared memory segment: macOS allows 32 (`kern.sysv.shmmni`), after
which every `initdb` fails. So a test run stops the cluster its database tests
used once its workers have let go of it, if it sits in a temporary folder or
`~/.cache` and no other process holds it. A cluster another process holds, an
app's, and a development database elsewhere stay up. A killed run, or any
other command run with a throwaway
`ROLEBAND_PGDATA`, can still leave one behind. From `backend/`,
`.venv/bin/python -m scripts.stray_clusters` lists every cluster this account
runs with its data directory and the processes holding it, and `--stop` stops
the strays: clusters in those throwaway places whose recorded holders have all
exited. It keeps their data; the next command that opens one starts it again.

**Real-cluster tests.** `backend/tests/test_embedded_db.py` starts a
throwaway embedded cluster and checks the extensions, the pinned locale, the
Postgres features the code uses, and that every migration applies with
`alembic check` clean. It also starts clusters with a memory preset, without
one, and through the app's own start; `backend/tests/test_database_presets.py`
pins each memory size's preset and the line it shares with the model. On
Windows a cluster the test process creates skips `initdb`'s flush to disk, because
clusters created at once wait for each other's; the app's own clusters are always
flushed, and so are those of a process a test starts. `./setup.sh` installs the prebuilt `pg_trgm` they
need; in a virtualenv made without it, run
`.venv/bin/python -m scripts.install_pg_contrib` once. The populated-upgrade
rehearsal is opt-in locally and always runs in CI:
`ROLEBAND_REHEARSE_UPGRADE=1 .venv/bin/python -m pytest tests/test_upgrade_rehearsal.py`.

## UX specs never reach a real backend

The dev server proxies `/api` to the API on `:8010`, but the server Playwright
starts proxies it to the dead port `127.0.0.1:9` unless `VITE_API_TARGET` names
another target (`DEAD_API_TARGET` in `tests/ux/runProfile.ts`): WebKit can
release a request a spec parked and never answered after its test ends, and it
must not reach an API running on your machine. If you point a run at a live API,
an unmocked spec passes locally on real data and fails in CI, so every spec is
hermetic:

- Specs import `test` and `expect` from `dashboard/tests/ux/fixtures.ts`, never
  from `@playwright/test` (eslint `no-restricted-imports`, held by
  `src/test/ux-fixture-imports.test.ts`). Its automatic `apiGuard` is a
  catch-all route on the app's `/api/**` that aborts any request no mock
  claimed and throws `Unmocked API request: <method> <url>`. Service workers
  are blocked so nothing bypasses interception.
- Mock with `mockGet` or `mockApi` from the same file. They match on method, so
  a read mock never acknowledges a write.
- Route patterns are anchored to the app's origin: write `"/api/jobs?**"`,
  never `"**/api/jobs?**"`, which also matches the dev server's modules under
  `/src/api/` and stops the app booting. `src/test/ux-route-patterns.test.ts`
  names an unanchored pattern by file and line.
- `tests/ux/api-guard.spec.ts` holds the guard's decision against planted
  cases in both directions.

The one exception is the browser walk over the
[scenario workspace](#the-scenario-workspace), which has its own config and
folder (`tests/scenarios/`) and runs only when that command starts it.

Every Playwright run already points the proxy at the dead port, so a new spec
that needs a backend fails on its own. From `dashboard/`, run it on a free port:

```bash
ROLEBAND_UX_PORT=5183 npm run test:ux -- tests/ux/<your-spec>.spec.ts
```

A dead port alone does not prove it, because an app that swallows a failed
request can leave a spec green; the guard's throw is what fails by name.

## The scenario workspace

A made-up job search, the same every time, to click through before a release and
to test against. `scripts.scenario_workspace` builds it on a database of its own:
postings as long and as untidy as real ones, pay stated in every form the app
reads, a role at every stage of the pipeline with its CVs, letters, interviews
and offers, an assistant that chose Top picks, and the notifications all of that
left. Every employer in it is invented. From `backend/`:

```bash
.venv/bin/python -m scripts.scenario_workspace build
```

```bash
.venv/bin/python -m scripts.scenario_workspace serve
```

`build` starts over, so change anything while you look, then stop `serve` and build
again to reset: `build` and `stop` refuse while `serve` or `walk` uses the workspace.
Days count back from the day it is built, so something is due today only on that
day, and `check` and `walk` refuse one built on another. `stop` stops its database,
which otherwise stays up. The header says "Needs attention" because no scanner runs beside it.

`scripts/scenarios/catalogue.py` lists every scenario once: where to open it,
what a person should see, the words the page must carry and what the API must
answer. Three things read that list:

| What | When |
|---|---|
| `tests/test_scenario_workspace.py` builds the workspace on the scratch database and asks the API every question | With the backend suite, in CI |
| `scripts.scenario_workspace walk` opens every page in a browser, looks for its words, a failed request, a console error or a sideways scroll, and keeps a picture of each | By hand before a release, and after a change that touches many screens |
| The checklist `serve` opens beside the dashboard (<http://localhost:5251>), one page of links with what to look for on each | A person, before a release |

The scans, the person and their assistant act through the app's own code: the
scan's persistence and post-passes, the routes the dashboard calls and the
routes the `roleband` command calls. Only the time is made up: each act runs now,
and `scripts/scenarios/clock.py` then moves what it stamped to the day the story
gives it. So a scenario states what went in (a posting missing from two scans)
and checks what the app made of it (closed), never the other way round.

To add one, add what goes in (`postings.py`, `pay.py` or `search.py`) and its
entry in `catalogue.py`. An entry says what is right. Where the app does not do
that yet, give it a `gap` in plain words and the wrong answer it gives today: the
check then expects that answer, and fails on any other and on the right one, so the
mark leaves in the change that closes the gap.
Never write today's wrong answer down as the expected one.

## Fixtures

- **Recorded listings.** `backend/tests/fixtures/listings/<adapter>/` holds
  `page1.json` (and `page2.json` where the board pages) with the raw body the
  board serves. A counted adapter's fixture rows add up to its declared total.
  The conventions are in the docstring of `backend/tests/contracts/conftest.py`.
- **Scrub before commit.** Every new capture goes through
  `.venv/bin/python -m scripts.scrub_fixtures` (from `backend/`). It reduces a
  page to what its parser reads and replaces analytics ids, CSRF tokens and
  people's names, emails and ids with placeholders. Every email address outside
  the reserved example domains (`example.com`, `example.org`, `example.net`, `*.example`,
  `*.invalid`, `*.test`) becomes one, in any format a fixture holds. `--check`
  exits 1 if anything would change, and `backend/tests/test_scrub_fixtures.py`
  fails on an unscrubbed fixture or on any address outside those domains.
- **Real shapes.** Take a fixture's shape from a capture or the source's own
  documented example; a hand-written shape only proves the shape you invented.

## Registry-backed contract suites

`backend/tests/contracts/` parametrizes over each registry: listing connectors
(`HARNESSES` in `conftest.py`, run in normal, repeated-page, broken-payload and
429-then-recover modes), detail parsers (`REALISTIC_DETAILS`), pay, price and
intelligence providers, LLM clients, and the location and completeness rules.

A new implementation ships its fixture and harness entry in the same change;
the suite fails by name without them. Never add a skip or an allowlist entry to
land a connector. The same rule holds for `backend/tests/test_company_blueprint.py`
(a built-in company's artifacts) and `backend/tests/test_source_review.py` (a
listing adapter's `SOURCE_REVIEWS` row).

## Frozen artifacts

These files change only on purpose, in the direction shown. Regenerating one to
silence a failure your change did not intend is not allowed.

| Artifact | Guard | How it moves |
|---|---|---|
| `backend/tests/fixtures/route_table.json` | `tests/test_api_route_table.py` | `scripts.freeze_route_table` for a deliberate route change, named in the PR; `modelled_count` only rises, except by the modelled routes a deliberate removal takes away, and `route_count - modelled_count` (the routes without a model) never rises |
| `backend/tests/fixtures/schema_metadata.json` | `tests/test_schema_metadata.py` | `scripts.freeze_schema_metadata`, with the model change's migration |
| `backend/tests/fixtures/skill_versions.json` | `tests/test_agent_hosts.py` | With the skill whose files changed: its version goes up in `tracker/platform/agent_hosts.py` and its `SKILL.md`, and the version and digest here follow |
| `ignore_imports` in `backend/pyproject.toml` | `tests/test_import_contracts.py` | Only shrinks |
| `dashboard/src/test/ratchet-baseline.json` | `src/test/ratchet.test.ts` | Only lowered |
| `dashboard/src/design/card-recipe-names.json`, `label-recipe-names.json`, `button-paint-names.json` | `src/design/card-recipe.test.ts`, `label-recipe.test.ts`, `button-paint.test.ts` | Only shrink: a name leaves in the change that removes its copy |
| `dashboard/src/design/shared-classes-unnamed.json` | `src/design/primitive-doc.test.ts` | Only shrinks: a class leaves when `docs/ui.md` names it or its sheet drops it |
| `dashboard/src/design/rhythm-literals-baseline.json` | `src/design/rhythm-literals.test.ts` | Only lowered. `features/menu/features.css` is counted for its row drawings, whose lengths are proportions of the drawing's own unit and not distances on the page; no other new sheet enters above none |
| `LEGACY_EDGES` in `dashboard/eslint.config.js` | `src/test/layer-edges.test.ts` | Only shrinks |
| `dashboard/src/test/copy-check-baseline.json` | `src/test/copy-check.test.ts`, `npm run copy:check` | Only lowered (`npm run copy:check -- --freeze`) |
| `dashboard/bundle-baseline.json` | `npm run build` | `npm run bundle:record` when a change deliberately moves the startup bundle |
| `dashboard/openapi.json`, `dashboard/src/api.gen.ts` | `contract-drift` workflow | Regenerated, never edited (see the gate) |

`src/design/frozen-lists.test.ts` holds the dashboard rows above that only shrink or fall (the four name lists, `rhythm-literals-baseline.json`, `ratchet-baseline.json`, `copy-check-baseline.json` and `LEGACY_EDGES`) to the version at the merge base with `origin/main`: a name that is new, a counter that went up or a new row with a count fails by name. A move is not growth: a selector that left one sheet for another, or a counter whose sheet or folder was renamed, paid for by the entry it left. A fixed entry never pays for an unrelated new one, and a retired import edge never pays for another. The dashboard job checks out full history for it; a checkout without `origin/main` skips the comparison, and CI fails instead of skipping. A new frozen dashboard list is added to `FROZEN` in `src/design/frozenLists.ts`.

## No live network in tests

No automated test contacts a live job board, pay source or API. Adapters run
against `httpx.MockTransport` and recorded fixtures; a test that builds a real
adapter takes `no_escape` and mocks `make_tier_client`. Live confidence comes
from smoke commands run by hand from `backend/`: one adapter with
`.venv/bin/python -m scripts.smoke_adapters <company> 5`, catalog board tokens
with `.venv/bin/python -m scripts.check_catalog_tokens`, a capped pipeline
run (which never closes postings) with
`.venv/bin/python -m tracker.daily --max-list 150 --no-hydrate -v`, and one
tool-calling round trip against a model server on your own computer with
`.venv/bin/python -m scripts.smoke_model_tools --model <model>` (the server's key,
if it needs one, in `ROLEBAND_SMOKE_LOCAL_API_KEY`).

## Benchmarks carry negative controls

Model and classifier accuracy is measured by the `backend/scripts/bench_*`
scripts and the eval fixtures in `backend/tests/fixtures/`. Every eval set
includes inputs the instrument must fail on: a measurement that cannot fail
measures nothing, and an unchecked one tends to flatter what it measures.
For example,
`.venv/bin/python -m scripts.bench_level_bands compare <snapshot> --expect <companies>`
exits 1 when a company outside `--expect` moves or a planted control is
misjudged.

## What CI runs

| Workflow | Runs on | Steps |
|---|---|---|
| `backend.yml` | Every push and PR; a PR that changes no backend input runs only the tests that read past `backend/`, and one that changes only documentation only those that read it | Dependency audit of the locked graph; the MiniLM model for the embedding golden test; Postgres 16 with pgvector; install the prebuilt `pg_trgm`; ruff; mypy; import-linter; pytest with `ROLEBAND_REQUIRE_INTEGRATION=1`, split by test file across two shards; the required `backend` check passes when both shards do |
| `dashboard.yml` | Every push and PR; a PR that changes no dashboard input skips its checks and starts no browser shard or workbench sweep | Dependency audit of production packages; lint; knip; build; the checks that both native apps' exported copy is current; Vitest; Playwright on both projects against the built app, split across four shards by whole spec file and recorded time (`ROLEBAND_UX_SHARD`); each shard runs in the Playwright image of the locked `@playwright/test` version, the one `--docker-browsers` uses, so nothing is installed over it; the image is pinned by digest, so a Playwright upgrade moves its tag and digest in the same change; a `workbench` job that builds the workbench, the only check that its static build still builds, and runs axe over every story in both themes in the same image; the required `dashboard` check passes only when `dashboard (checks)`, `workbench` and every `ux` shard did, or when the change has no dashboard input and they were skipped |
| `contract-drift.yml` | Every push and PR; a PR that changes no schema input skips it | Regenerates `openapi.json` and `api.gen.ts` (`regenerate`), fails on any diff; the required `regen-diff` check passes only when that job did, or was skipped because the change cannot touch the schema |
| `hygiene.yml` | Every push and PR | `backend/scripts/check_project_name.py`, `backend/scripts/check_comment_hygiene.py`; actionlint on every workflow, with shellcheck on its `run:` steps, from its image pinned by digest; the required `hygiene` check passes only when all three did |
| `mac-launcher.yml` | Every push and PR, weekly, and each release; its jobs run only when needed | A Linux `changes` job picks the tiers. Native tier (macOS): Swift tests, which fail when any that started did not end, installer and release tests, install guide in Chromium and WebKit, source app build, transport test. Bundle tier (macOS, never on a PR): the dashboard and the standalone app with its engine, launched read-only, packaged as a candidate for local signing; the required `mac-launcher` check passes only when each tier did, or was skipped because the change did not need it |
| `windows-release.yml` | By hand only, for a published release's tag: Actions > windows-release > Run workflow from `main`, or `gh workflow run windows-release.yml --ref main -f tag=<tag>` | Builds, signs and attaches the Windows files ([architecture.md](architecture.md#the-windows-app) says how). It releases, so it tests nothing a pull request has not |
| `windows.yml` | Main pushes and PRs; a PR that changes no Windows input starts no Windows runner, and every backend input is a Windows input, since the `suite` lane runs the backend suite | On separate `windows-2025` runners, one per lane: checkpoint, recovery and migration tests (`checkpoints`); remaining Windows and supervisor tests with local authentication and skip-policy tests (`engine`); the rest of the backend suite (`suite`), split by test file across four runners (`windows lane (suite, 1)` to `windows lane (suite, 4)`, each uploading its own `windows-test-results-suite-N`); packaging tools, native host tests, WinUI build and Setup's native publish, failing when a build rewrites a `packages.lock.json` (`native`). Uses the local Windows runner and strict integration skips. The bundled-engine test runs when assembled trial resources are supplied. The required `windows` check passes only when every lane and shard did, or when the change has no Windows input and the lanes were skipped whole; a cancelled run fails it |
| `codeql.yml` | Every push and PR, and weekly; the Swift scan only when it is needed | Code scanning with the default query suite. `actions`, `csharp` (the Windows app), `javascript-typescript` and `python` on Linux, without a build. Swift on macOS with the Xcode `mac-launcher.yml` pins, traced through a release build of the `RoleBandLauncher` product, the one `build-app.sh` ships; its `changes` job runs it when the package it compiles (`launcher/macos/Package.swift`, `Package.resolved`, `Sources/`), the decision script `launcher/macos/Tools/ci_changes.py` or the workflow changed, and a weekly or manual run always does. Advisory: no required check waits on it |
| `links.yml` | Markdown changes, and weekly | External links in every tracked `*.md` resolve (lychee; loopback skipped, a rate limit counts as alive). Only the weekly run fails; on a pull request it reports |
| `vendored-provenance.yml` | Monthly, and when vendored, runtime or embedded Postgres pins change | Vendored snapshots against upstream, the apps' bundled Python against the newest release of its series, and the embedded Postgres and pgvector against theirs, each check running after another failed; a notice, never a PR blocker. A check that crashed exits 70 and fails the run, so a crash never reads as a verdict |

Every job names its runner's version (`ubuntu-24.04`, `macos-15`), never a
`-latest` label, which GitHub moves to a new operating system on its own
schedule; an upgrade is a change of its own. Every action is pinned to a commit
and every image to a digest, every checkout sets `persist-credentials: false`,
and every download retries. `backend/tests/test_ci_workflow_pins.py` holds these
rules.

The dependency audits fail on any known advisory (in the dashboard, high or
critical in a production package) that no current entry in
`backend/audit-exceptions.toml` or `dashboard/audit-exceptions.json` accepts.
An entry names the advisory, the package, the reason and an expiry date; an
expired entry, or one that matches nothing, fails the run too. Run them locally
with `.venv/bin/python -m scripts.check_dependency_audit` from `backend/` and
`npm run audit:check` from `dashboard/`.

The secret scan is gitleaks with the repository's `.gitleaks.toml`, which excuses
known harmless lines by file and line shape, never a whole file. A release
export stops on any finding. `backend/tests/test_gitleaks_config.py` scans the
tracked tree, plants a secret beside every excused line, and checks that each
exception is still needed. It skips where `gitleaks` is not installed; the
backend workflow installs the same version the release export uses (8.30.1),
checked against its release checksum, so in CI it always runs.

A draft pull request runs `hygiene.yml` and `links.yml` in full. `backend.yml`,
`dashboard.yml`, `contract-drift.yml`, `mac-launcher.yml`, `windows.yml` and `codeql.yml`
skip their jobs on a draft, except the short one behind each required check ([Required
checks](#required-checks) says what it reports), and run in full once the pull request is
marked ready for review. To test a draft's branch in
full without marking it ready, start the workflow by hand on that branch.
[CONTRIBUTING.md](../CONTRIBUTING.md#several-pull-requests-on-the-same-files) says when a
pull request should be a draft.

Every workflow can also be started by hand (`workflow_dispatch`). The six
that judge a pull request (backend, dashboard, contract-drift, hygiene,
mac-launcher, windows) take no `paths:` filter, so a required check never waits on a run
that was never scheduled; `backend/tests/test_ci_workflow_triggers.py` holds
that, and fails when a filtered workflow's `paths:` misses a file its steps read.

### Required checks

The ruleset that guards `main` requires one check per gate workflow: `backend`,
`dashboard`, `regen-diff`, `hygiene`, `mac-launcher` and `windows`. Each is a job of its
own that waits on every other job in its workflow, runs `always()`, and passes only when
each of them passed, or was skipped because the change did not need it. GitHub counts a
skipped job as a passed required check, so a check that did the work itself, or ran only
`if: !cancelled()`, would pass a run someone cancelled. `REQUIRED_CHECKS` in
`backend/tests/test_ci_workflow_triggers.py` names them, and the test runs each check's
step against every outcome of the jobs it stands for. A change to that list changes the
ruleset with it.

On a draft the heavy gates start none of those jobs, and the job that stands for them
reports under another name, such as `backend (not run on a draft)`. The required check is
then missing from the draft's commit. GitHub keeps a commit's checks when a draft is marked
ready, so a check that passed or was skipped there would let the commit merge before the
full run reports; a missing one holds the merge, and shows nothing red. `hygiene` keeps its
name on a draft because it runs there in full. The same test plays a draft, a ready pull
request and a push through each workflow.

The Mac workflow filters inside itself instead. Its `changes` job lists the paths
each tier watches (`NATIVE_PATHS`, `BUNDLE_PATHS`) and
`launcher/macos/Tools/ci_changes.py` compares them with the change; a tier that
is not needed reports as skipped, which the required `mac-launcher` check accepts only
when the decision said the tier was not needed. A release, a
manual or weekly run, or a diff that cannot be read runs both tiers. The bundle
copies the whole engine and dashboard but watches only its own inputs, so an
engine change it does not name is built by the weekly run or the next release.
The same test holds that each tier's list covers every file its steps read, and every
file the Swift tests name off their own `#filePath`.

The backend, contract-drift and dashboard workflows filter the same way, with one tier
each (`TIER`, `PATHS` in their `changes` job), and only a pull request can skip it: a push
to `main` or a manual run runs everything. A pull request that changes none of the
backend's paths still runs the backend tests that read past `backend/`
(`pytest -m repo_wide`; `backend/tests/repo_wide.py` marks them), because a change
anywhere can break the secret scan, the vendor-name scan or a docs check; the rest of the
suite and the linters are skipped. One that changes only documentation (`DOCS_PATHS`: any
`*.md` file and `docs/images/`) runs fewer still, `pytest -m reads_docs`: the repo-wide
modules whose code names a Markdown file, a `docs` path or a `*.md` glob, or lists the
tracked tree, such as the docs checks and the secret and vendor-name scans. A Markdown
file the backend's paths name, such as `CHANGELOG.md`, runs the whole suite instead. The
source cannot show every read, so whenever the suite runs an audit hook watches the files
each test opens, and a test that opened documentation without the mark fails.
`contract-drift`'s `regenerate` watches the schema exporter's whole import closure, the
files that closure names, the locks and the two generated files, so a pull request that
cannot change the schema skips it. A dashboard pull request outside the dashboard's paths
skips the `dashboard (checks)` and `workbench` jobs and the whole `ux` matrix, which then reports one `ux`
check in place of `ux (1)` to `ux (4)` and pulls no browser image. A pull request outside
the Windows paths skips the whole Windows matrix, which reports one `windows lane` check.
No required check names a shard or a lane, so a matrix may be skipped whole.
When the `changes` job fails, each of these workflows runs in full.
CodeQL's Swift scan is a tier of the same kind that a push may skip too
(`SKIP_EVENTS`), since no required check waits on it, and it scans when its
`changes` job fails. It traces its own build (`build-mode: manual`): the test holds
that the build names the product and configuration `build-app.sh` ships, on the
runner and `DEVELOPER_DIR` of the `mac-launcher` build, and that
`security-events: write` is granted only to a job that uploads an analysis.
`backend/tests/test_ci_workflow_triggers.py` derives each list from the jobs' steps and
from the files the code under test names outside its directory, and fails on a path
it misses.

In CI Playwright forbids `.only` and never
retries: a flaky test is diagnosed, not retried.

The six gates and CodeQL cancel superseded runs of the same pull request. Converting a pull
request to a draft does not stop a run in progress: a cancelled run fails its required check.
Main-branch pushes use independent run groups and do not cancel one another.

## Triaging a flaky UX failure

A red UX run is not automatically your change.

1. **Check the load.** On a busy machine timeouts look like regressions; a
   slower total run time is the tell. Compare baseline and change by
   alternating runs in the same window, not one batch after the other.
2. **Check the test port.** Playwright refuses an occupied port. Choose
   `ROLEBAND_UX_PORT` or use the local runner's automatic port instead of
   adopting a server that may belong to another checkout.
3. **Do not edit files during a local run.** Hot reload mid-run produces
   failures that look real.
4. **Check both serving modes.** CI serves a build: run
   `ROLEBAND_UX_MODE=build npm run test:ux`.
5. **Read the evidence.** Traces are kept on failure;
   `dashboard/test-results/results.json` has every result.
6. **Do not stop at the first explanation.** A mechanism that fits the symptom
   may not be the only cause.
7. **Pin the ordering down-stack.** Once you know the failing interleaving,
   drive it directly in a Vitest test. Never add retries.
