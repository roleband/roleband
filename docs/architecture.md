# Architecture

RoleBand is a job-seeker's opportunity radar that runs on your own computer. It
reads the careers boards of the companies you follow, classifies every posting
(role, level, location, pay) and keeps every observation, so it can tell you what
is new, what closed and how hiring moves. A React dashboard shows the best
openings, and the `roleband` command lets an AI agent you run ask the same questions.

This document explains how the pieces fit, the rules that hold them together and
the tests that enforce them. Setup and daily commands are in
[development.md](development.md); the testing contract is in
[testing.md](testing.md).

## System overview

Everything runs locally against one database.

| Process | Entry point | What it does |
|---|---|---|
| Embedded Postgres | `backend/tracker/platform/embedded_db.py` | Postgres 16 with pgvector from a pinned Python wheel, started on first use with a [memory preset](#embedded-database-settings) picked from the computer's memory; setup installs a matching [prebuilt pg_trgm](third-party.md#installed-then-shipped-or-run). Data lives in `~/.roleband/db`; `ROLEBAND_PGDATA` moves it, `ROLEBAND_DATABASE_URL` uses an external server. |
| Pipeline | `backend/tracker/workflows/pipeline.py` (`python -m tracker.daily`) | One collection run: read boards, enrich, persist, run the post-passes. |
| Supervisor | `backend/tracker/supervisor/` (`python -m tracker.supervisor run`) | The one background process: it serves the API as its child and runs every background job (scans, the directory read, plugins, prices, backups, health, the preflight). See [Background work](#background-work). |
| Scan tick | `backend/tracker/workflows/scheduler.py` | The supervisor's `scan` job: a short tick that runs what is due, a full read when the computer wakes or the last one is old, the rest of a full read something stopped, a quick discovery check on a repeat while it is on (`backend/tracker/workflows/schedule_plan.py`). |
| API | `backend/tracker/api/app.py` | FastAPI on `127.0.0.1:8010` by default (the Mac app can move it, see `EnginePort`): dashboard reads, the user's own writes, requests for background work, and the built dashboard from `dashboard/dist`. It starts no process: what it asks for, the supervisor runs. |
| Dashboard | `dashboard/src/` | React 19, TypeScript, Vite. In development Vite serves `:5173` and proxies `/api` to `:8010`. |
| The `roleband` command | `backend/tracker/cli/` | The agent interface ([0015](decisions/0015-agents-use-the-cli.md), [0023](decisions/0023-the-mcp-server-is-removed.md)): a client of the running engine through `/api/agent/v1/`, with its trust and identity in [0016](decisions/0016-agent-trust-and-workspace-identity.md) and its access choices in [0017](decisions/0017-agent-access-open-by-default.md). It answers `status`, `capabilities`, `describe`, `connect` (which sets up an agent host and asks no engine), `tools export` (the operations as tool definitions for someone's own agent) and one generated command per catalog operation. See [cli.md](cli.md). |
| Health | `backend/tracker/workflows/watchdog.py` | The supervisor's `health` job: database reachability, stuck runs, stale data (asks for a scan), a stale backup, desktop alerts. |

On macOS, `deploy/install.sh` installs one per-user background item,
`com.roleband`, which runs the supervisor (`deploy/roleband`). Elsewhere the
supervisor runs in the foreground under whatever service manager you use.

The installed macOS checkout publishes launcher discovery at
`~/.roleband/launcher/installation.json`. The installer and each supervisor
startup refresh it only when the user's installed `com.roleband` plist names
that checkout. Its identity uses the resolved checkout path and its API origin
uses the configured bind address and port. Other checkouts leave it alone;
uninstall removes only the matching registration. This file discovers an
engine; it grants no permission to start or stop one. The file is written
atomically, readable by its user only, and holds a product code, a format
version, a fingerprint of the resolved checkout path, the version and the HTTP
origin. A wildcard bind address publishes its loopback counterpart; any other
non-loopback address publishes nothing. A changed port or version keeps the
fingerprint; a moved checkout changes it. A missing, malformed or unrelated file
survives uninstall. A discovery failure never stops the engine. Publishing or
removing the file needs no database and starts no scan or other work, and the
file does not prove that the API answers or that the background item runs.

The native Mac launcher uses AppKit for its menu-bar item and SwiftUI for the
panel and first-open setup. At launch it selects placement guidance, attachment
to a verified existing engine, a database-ownership block, a database-in-use
block, or ownership of the packaged engine. The in-use block covers a cluster
whose record names the app while a postgres from outside the app serves it: the
app starts nothing, leaves that server running and offers only Quit. Every five
seconds it makes the launch decision again, and once the changed decision holds on
two looks in a row it starts a helper in its own session and quits; a server that
lets go for a moment and comes back does not reopen the app. The helper waits for it to exit and
then opens the app, which launches as from any open. The app cannot open its
successor itself: Launch Services waits for a new copy to finish launching, and
only one copy launches at a time. When such a server appears after the app owns the engine, the
host stops retrying and waits in needs-attention, making the same check every
five seconds and starting the engine once the server is gone; Quit still
finishes. In attached mode Try again makes the launch decision again too, and a
changed decision reopens the app the same way. Attached mode verifies `/api/status.launcher` before opening
the browser and leaves the engine running on Quit. An explicit source-engine
Start request requires the registered checkout, installed plist and loaded
per-user job to match and the job to be confirmed stopped. An HTTP timeout alone
never permits Start.

Owned mode uses the [packaged process host](#packaged-process-host).
Its schema-free identity health and first-open database/model preparation follow
[First-open preparation](#first-open-preparation). Quit stops
only owned processes. Closing setup continues preparation, with no automatic
browser opening or login registration. Native text is exported from the shared
Fluent catalog. The backend's status presentation distinguishes actual work,
queued work, holds, attention, coverage and the last finished scan; pending rows
never prove execution. Careers sites holding automatic scans back (asked to slow
down, paused or switched off) are `/api/status.scheduler.held`, one row per site
with its company count, never the companies; when they hold every company
(`held_all`) that is still not a hold, so Scan now and the last scan stay.
Beside it, `/api/status.launcher.scan` carries the scan
picture: while a run executes, its heartbeat progress (percent, the companies
read longest, roles pending and recorded); always, the last finished run's
companies, new roles, postings and whether the person stopped it, and the next
scheduled scan when scheduling is on. An engine without the field, or with a
malformed one, leaves the panel on its status card. `/api/status.launcher.top_picks_on`
says whether Top picks is on, which is when the app asks macOS to allow notifications if
setup never did. The panel has Scan, Settings
and About tabs, with the update banner above them on every tab.

The canonical release version is `dashboard/package.json`; the backend's
`tracker.__version__`, FastAPI metadata and native app build read that value.
For a packaged engine the build writes that value to immutable release metadata;
runtime paths, supervision and resource layout are in
[Packaged engine](#packaged-engine).
The lockfile and matching changelog heading are checked against it. The local
`GET /api/release-notes` returns the installed version's exact changelog section
with the engine identity, never an unreleased draft or a different version's
notes. Native What's new renders those notes as text. The first verified
connection establishes a baseline per installation; newer installed releases
remain unread until their notes are displayed. This local flow contacts no
external update service.

Native update checks use the public GitHub releases API once a day unless the
person turns automatic checks off ([decision 0019](decisions/0019-update-checks-on-by-default.md)).
An install that never chose checks without recording a choice; turning the switch
off or on records one. An explicit manual check authorizes one request
independently of that setting and changes no choice. A choice to turn checks off,
or a declined choice kept in older preferences, prevents all passive requests.
The native update interaction and
content rules are in [ui.md](ui.md#native-launcher-updates).
Daily checks are throttled across restarts, including failed attempts; server
rate limits also delay manual checks. Requests carry no credentials, refuse
redirects and bound the response size and duration. Only stable semantic
versions and release pages in the official repository are accepted. A failed
check preserves the last validated offer. Release files attach after the release
is published, so a release is offered only once its image, checksum, metadata
and signature are all uploaded; until then a check finds nothing new. The release
listing is not signed, so a check also reads the release's signed checksum and
metadata and offers it only when they verify with the installed app's keys. A
release that fails is treated as no release and is never announced; a check that
cannot read them fails. A verified offer is not replaced by an older listing. Offered notes have their own preview
and never acknowledge an installed version. Update in the panel downloads the
release, verifies and stages it, then quits the app and hands the replacement to
the helper. A lost connection pauses the download until the network returns; a
server that times out eight times in a row without sending more ends it as a
failure. Update is the only press: a running scan stops, and the roles it found stay.
The next open reports the result. Launcher preferences retain the
English consent text, language and time of the choice.
The native core stages the signed image and a helper replaces the app and
database as one recoverable transaction, as [Mac app updates](#mac-app-updates)
describes.
Release checks only find an offer; these operations run only after the person
presses Update. The update window is a non-activating floating panel the app shows
itself, so it needs no notification permission. It opens only for a release an
automatic check found and verified, and launcher preferences record each version's
Laters (see [ui.md](ui.md#native-launcher-updates) and
[decision 0021](decisions/0021-update-window-replaces-notifications.md)); a verified
important mark shortens the wait after Later to a day
([decision 0022](decisions/0022-important-mark-is-its-own-signed-file.md)).
An offline demo feed and faster interval require a preview bundle with an
explicit registration; normal source installation and release packaging reject
bundles containing that feed configuration.

The optional source installer builds and verifies the native app before copying
it into the user's Applications folder. A running launcher, a foreign bundle or
a symbolic-link target prevents replacement; a failed publication restores the
previous app. It registers no login item. Engine installation offers it after
registering the background service and keeps engine success independent of the
optional app. Native build metadata records the source revision and dirty state.
First-open guidance lives outside the app, in the disk image's Start here guide
([ui.md](ui.md#launcher-installation-guide)), because macOS can block a
downloaded app before its own setup runs.
Release packaging accepts only a clean matching stable version and source,
Apple silicon executable, macOS 14 deployment target and ad-hoc signature. It
verifies the mounted image and publishes its checksum and source manifest
together. CI builds with read permission only and attaches nothing.

```text
careers boards
   | connectors/listing (RawJob) + connectors/detail (description sections)
   v
enrich (level, family, location, pay) -> scope filter
   v
persist: jobs (current) + job_observations (append-only) + lifecycle events
   v
post-passes: embeddings, skills, place sets, lineage, demand, pay metrics, ...
   v
Postgres -> api/routers -> dashboard/src/api -> screens
         -> api/routers/agent -> cli (roleband) -> your agent
```

One writer collects at a time: the pipeline holds a file lock (`data/daily.lock`)
and a Postgres advisory lock, so a scheduled run, a manual sync and a retry never
overlap.

The product's icon belongs to no single app: `brand/` holds its one drawing and the
script that writes every icon file and frame of movement from it
([0070](decisions/0070-a-small-light-with-a-lantern-is-the-icon.md)).

## The Windows app

`launcher/windows/RoleBand.App` is the WinUI 3 window. The
`RoleBand.EngineHost` library owns lifecycle, private storage and authenticated
browser handoff. `backend/desktop.py` selects source or packaged resources before
importing configuration. Its supervisor owns PostgreSQL outside cancellable jobs
and shuts down through a parent-only pipe. These boundaries are owned by
[the native host decision](decisions/0004-windows-native-engine-host.md).

After claiming its state, a production Windows engine publishes its private
discovery location as the CLI's `app` context. Discovery and workspace admission
are owned by [the CLI discovery decision](decisions/0038-cli-discovery-and-workspace-preconditions.md)
and [cli.md](cli.md).

`launcher/windows/RoleBand.Command` is the package's independent console entry
point. It launches the shared `packaged.py client` with isolated Python, inherited
streams and caller directory, and owns its process tree through a Windows job.
Its execution aliases and package-context boundary are recorded in
[decision 0039](decisions/0039-windows-console-command.md).

The offline TLS identity library (`platform/local_tls.py`, `platform/windows_tls.py`)
owns private, atomic certificate/key snapshots and leaf renewal. An engine serves
HTTPS with it only when the native host names a hostname (`ROLEBAND_TLS_HOST`) that the
engine's own release identity lets it claim (`roleband.localhost` for an installed release
only, a trial hostname otherwise), and publishes discovery format 2 with the issuer its
clients pin; otherwise, or when the identity cannot be served, it keeps its plain HTTP origin. It is independent of
trust enrollment. Its profile, key storage, serving, repair refusals and activation
boundary are in
[decision 0040](decisions/0040-windows-local-tls-identity.md).
Windows desktop startup retains its selected browser port and exclusive loopback
sockets across API restarts: both families, or IPv4 alone where the system has no
IPv6 loopback. An occupied saved port waits, with native
Settings controls for a replacement, and Settings moves a running engine to another
port: the API restarts on new sockets while the old ones stay held until the new port
commits. A browser key verifies only at the origin it was issued at, so a tab left at
the old address has no key that works at the new one. A choice commits only after authenticated
workspace readiness and parent-pipe native acceptance; the browser waits for that
commit ([decision 0041](decisions/0041-windows-retained-browser-ports.md)).
An installed release opens the browser at `http://roleband.localhost:<port>`: every engine
uses that hostname, with the saved port above, so the address changes only when the port
does. Trials and source runs keep a random hostname per engine
([decision 0042](decisions/0042-windows-release-browser-address.md)).

The host reads the engine's health every second. A ready engine restarts after three
failed reads in a row; a valid health answer ends the row, and a port acceptance or
acknowledgement the engine has not taken from its input within five seconds is a failed
read. While a move the host asked for is unanswered (until the engine serves the new port,
refuses it as busy, or, after refusing it as failed, serves its own port again, and at most
four minutes), its silence is not counted. One still preparing restarts after a minute without an answer, or
when its preparation has not changed for the preparation deadline (1920 seconds); the
deadline starts at the first answer and counts from the last change, so a long migration is
waited for while its preparation keeps changing, and the engine bounds each of its own steps
within it. Answers that repeat the same preparation renew only the minute of silence.
An engine that does not confirm a stop is kept with the data lock until it exits, and its
exit releases the lock so the next start runs.

Windows ends the app by asking its windows with `WM_QUERYENDSESSION` and confirming
with `WM_ENDSESSION`, at sign-out and when it installs a new version of the package
while the app runs. A window that only agrees stays open, and Windows waits about
thirty seconds before it terminates the process and records a hang. Once the
confirmation is answered, Windows may end the app and the engine's processes at any
moment, so the app (`SessionEnd` in the host library) stops the engine before it
answers, waiting at most fifteen seconds with its messages still running, and quits
after the answer, as Quit does, closing even when the engine has not confirmed its
stop. A Quit already under way goes on at the same point. The app also asks Windows
to end it before processes at the default shutdown level, the engine's among them.
At sign-out Windows shows that the app is still closing once it takes more than a few
seconds, and the person can sign out without waiting; then the engine stops as
Windows ends it, and PostgreSQL recovers on the next start, as after a power cut.

The engine's desktop alerts (`tracker/osnotify.py`: a failed scan, a health
condition that starts firing, a finished re-ranking, a top pick, Top picks checks
that fell behind) reach the screen through the app
([decision 0067](decisions/0067-the-app-shows-its-own-notifications.md)). The app names a folder in
the engine's environment (`ROLEBAND_ALERTS_DIR`, `alerts` in the state folder, `~/.roleband/alerts`
on macOS); each engine process writes one JSON file there per alert, whole and in order, and
the app takes them on its own one-second clock, deletes them and shows each as a
notification under its own identity: a Windows notification under the package's, or a macOS
one (`EngineAlerts.swift`, `LauncherNotifications.swift`), whose click opens the dashboard
path the alert names. Alerts reach the app this way
even while the API does not answer, which is one thing they report. An engine no
app started has no folder and shows nothing; at most 20 alerts wait, and the app
drops one older than an hour and shows at most three from one look. Both sides
read `launcher/windows/contracts/engine-alerts.json`, on both systems.

Two conditions make no alert. Data that is out of date reaches only `alerts.log`,
since the next scan refreshes it. A step that keeps failing after the scans reaches
only the [feed](copy.md#notifications-are-said-twice).

`launcher/windows/Tools/assemble.py` builds a bundle from one clean commit: it
refuses local changes, builds the dashboard itself and records the revision, so
every bundled byte traces to that commit. It refuses a bundle whose engine lacks a skill
`roleband connect` installs, the command's operations index or the dashboard's
shell, as the Mac bundle probe does. A pinned standalone Python and hashed
Windows wheels keep development Python out of the runtime layout. A bundle names
one channel. A trial (`trial.json`) runs synthetic data with network jobs off in
its own `LocalAppData\RoleBandTrials` folder and never opens installed data. It
trusts only `launcher/windows/trial-identity.json`, never the release identity:
assembly refuses one for `roleband/roleband` or for a package other than the
trial's, and a trial without one offers no update. A release (`build.json`,
`--channel release`) needs the committed `release-identity.json`, for RoleBand's
own package and publisher on `roleband/roleband` with a spare key. It opens the
person's own data, in the folder `EngineConfiguration.ReleaseState` names, and
never takes a fixture; only that engine works in installed data, so Undo can
restore its database. The Microsoft Store copy (`build.json`, `--channel store`) is a
release the Store updates: it carries no update identity, so its update command answers
that the Store updates it and asks no feed, and it keeps the person's data in its
package's own folder (`EngineConfiguration.StoreState`), which Windows deletes with the
package. Its package, publisher and both display names come from
`launcher/windows/store-identity.json`, which holds Partner Center's values once they are
copied in; `--store-test` builds it under a test identity instead, to try on one machine.
It runs no plugins: its bundle keeps no `plugin-wheels`, its engine starts no plugin job
(`paths.runs_plugins`), and Settings shows no plugins card
([decision 0049](decisions/0049-the-store-copy-is-its-own-app.md)).
A release or Store build names the other channel's package and publisher in `build.json`
(`other_copy`) when both are known, and Settings says when Windows has that copy installed;
the Store copy starts from its own default browser port, 8120 (`store_preferred` in
`browser_ports.json`), so both can run at once
([decision 0049](decisions/0049-the-store-copy-is-its-own-app.md)). A bundle naming both
a trial and a release or Store channel, or neither, is refused.
`Package.ps1` refuses a bundle that differs from its assembly hashes
(`bundle-hashes.json`), then validates and packs an unsigned MSIX: a trial keeps
the trial identity, a release takes the package name and publisher from its
update identity, and RoleBand's name and kept `LocalAppData\RoleBand` folder
([decision 0012](decisions/0012-windows-distribution-and-signing.md)), and the Store copy
takes Partner Center's identity and declares neither that folder nor
`unvirtualizedResources`. Every package's version is the release's with a fourth part of 0.
`Tools/store.py check` reads a Store package's own manifest before it is uploaded and
refuses one Partner Center would not match to the committed identity, the test identity,
a version that starts with 0, which the Store does not accept ([decision 0049](decisions/0049-the-store-copy-is-its-own-app.md)),
or one that keeps the GitHub copy's folder or capability.

`launcher/windows/Tools/identity.py generate` makes that identity once: RoleBand's
self-signed code-signing certificate and the release key in one folder, the spare
release key in another kept offline. `launcher/windows/release-identity.json` and
the public `launcher/windows/RoleBand.cer` are committed.
`.github/workflows/windows-release.yml` runs only by hand, for a published
release's tag, and builds that tag with no secret; a tag whose commit has neither
file gets no Windows files. A release event would run the tag's own copy of the
workflow, so the workflow takes none. Signing runs only when it is run from `main`,
in the `windows-release` environment, which admits only `main`. The signing job refuses a tag whose commit `main`
does not hold before any step sees a secret, and runs only `main`'s own tools; from
the tagged commit it reads, as files, the package, `RoleBand.cer`,
`release-identity.json` and the version. `identity.py check` confirms that the
certificate is that committed `RoleBand.cer` with its own private key and that the
release key is the one the identity names.
The job then signs the package and Setup with `signtool` (not timestamped), prepares
the four release files and attaches them and `RoleBand-Setup-<version>.exe` to that
release, the checksum file last: the app reads a release as
carrying Windows files only once it is attached, so a rerun replaces what an
interrupted one attached, and refuses a release that already has it. Both jobs install
their tools only from the hashed wheels in `launcher/windows/signing-requirements.txt`,
which `Tools/lock_runtime.py` writes from the runtime lock. `release.py prepare`
refuses a package whose own manifest names another package, publisher or version
than the release it prepares, or, for RoleBand's own package, another name or
kept folder.

`launcher/windows/RoleBand.Setup` is the first install
([decision 0013](decisions/0013-windows-setup.md)): a native program, compiled with the
version, `release-identity.json` and `RoleBand.cer` of its build, that stops on Windows
before 11, a start as another administrator account or a Store-only policy; starts itself
again through the administrator prompt only to add that certificate to Local Machine >
Trusted People; downloads its release's package from the feed, checks its size, SHA-256,
manifest and Windows' verdict on its signer (`FirstInstall.cs` in the host library); and
installs it for the person who started it. Each attempt downloads into
`RoleBand-Setup\<version>` in the temporary folder and removes it, and Setup's folder
when nothing else is in it, before the attempt's outcome is known: Setup ends its process
as soon as an install succeeds, so a removal still under way then would be cut off. A file
another program holds without sharing deletion is tried again for ten seconds. The checks
are tested in `RoleBand.EngineHost.Tests/FirstInstallTests.cs`; the window is Windows'
task dialog.

A rehearsal tries a release's install and update on one machine before the first
real release: `identity.py generate --rehearsal` makes an identity for
`roleband/roleband-windows-trials`, and `assemble.py --channel release --rehearsal`
builds a release from a commit whose `release-identity.json` is that identity
(`identity.py check --rehearsal` checks its signing material). A rehearsal keeps
the release's package name and publisher, and Windows updates an installed package
in place from any certificate with that publisher the machine trusts. A machine
used for a rehearsal therefore removes the rehearsal certificate from Trusted
People before it installs a real release.

`backend/desktop.py checkpoint` creates or rechecks a private logical recovery
checkpoint through a fresh-cluster restore drill. The command requires explicit
paths and refuses a running source engine; it neither promotes a restored
database nor replaces an application. Its contract is owned by
[the recovery checkpoint decision](decisions/0005-windows-recovery-checkpoints.md).

`backend/desktop.py recovery` runs a durable scratch-only restore drill. Unfinished
or malformed journals block the native host, desktop preparation and embedded
database startup. Retry uses fresh storage; explicit abandonment preserves the
unchanged current database and all diagnostic attempts. The journal and resolution
contract are owned by [the drill decision](decisions/0006-windows-recovery-drills.md).

`backend/desktop.py restore` promotes a bound checkpoint through an offline,
resumable directory switch while retaining the displaced database and account
secrets; after the switch begins it can still reinstate the retained original.
Storage reader contracts block incompatible engine startup. The
[promotion decision](decisions/0007-windows-checkpoint-promotion.md) owns the
journal, compatibility fence and recovery limits.

Windows preparation makes a verified pre-migration checkpoint before upgrading a
retained schema and does not upgrade without one; a retry over unchanged data
reuses it. [Decision 0008](decisions/0008-windows-pre-migration-checkpoints.md)
owns where it lives and what it may hold.

A Windows update is accepted only as a newer release whose metadata the owner's
Ed25519 key signed for the installed package's feed and identity, and whose package
matches the signed digest; [decision 0009](decisions/0009-windows-release-authorization.md)
owns the release files and checks. An update is journaled before the package switches
and settled by the version that runs next; [decision 0010](decisions/0010-windows-update-journal.md)
owns the phases and what each entry point refuses. The update window
([decision 0021](decisions/0021-update-window-replaces-notifications.md)) is a window the app shows
above the others without activating it; its switch and each version's Laters live in
`launcher\update-window.json` in the account's state, and it opens only for a release an automatic
check found and verified. A release's important mark
([decision 0022](decisions/0022-important-mark-is-its-own-signed-file.md)) is
`RoleBand-<version>-Windows-x64.important`, signed by the Windows release key; the update command reads it
only when the listing names it, keeps it with the offer once it verifies, and `Tools\release.py important`
attaches it.

The Windows app ships as one signed MSIX per release;
[decision 0011](decisions/0011-windows-msix-packaging.md) owns what the package and
Windows own and what RoleBand's own records must carry.

## The Mac app

### Packaged engine

`backend/packaged.py`, the entry point for the app's supervisor, for the `roleband`
command and for the retired MCP entry point older agent hosts launch, sets `ROLEBAND_PACKAGED=1` before importing the engine and disables
bytecode writes, which child processes inherit. Source entry points keep their
defaults, and packaged settings load no `.env`. `Contents/Resources` holds
`engine` (code, Alembic files, constraints and `release.json`, whose version
running processes read instead of git), `dashboard` (the built site and its
CSP), the changelog and `plugin-wheels` (the SDK and robots-matcher wheels that
plugin environments install, so nothing writes into the app). The app runs from
a read-only tree; the build supplies this layout and validates the version and
wheels.

`packaged.py client` runs the `roleband` client. Each time the app starts its own
engine, the supervisor writes `~/.local/bin/roleband`
(`backend/tracker/platform/command_shim.py`), a script that runs the bundle's
Python with `-I -B` on that mode, so the command writes no bytecode into the app
and reads no project `.env`. The script names the bundle's own path, and is
written only for an app in `/Applications` or `~/Applications`, never from a disk
image or a translocated copy. Once the app has moved away, it prints one line
asking the person to open the app and exits 3. No start of the app edits a shell
profile; `roleband connect --apply`, which the person runs, adds the folder to
`PATH` there ([cli.md](cli.md#the-command-on-your-path)), and
a `roleband` the app did not write is left alone. After it claims its database,
the same start names its engine as the command's `app` context in the context
file ([where it lives and what is kept](cli.md#connecting-an-agent),
`backend/tracker/platform/cli_context.py`).

All writable state lives in `~/.roleband` (database, plugins, logs, locks,
pacing, models, backups, supervisor files), so moving or replacing the app moves
none of it. The files the app writes outside it are the `roleband` command in
`~/.local/bin`, which names the app's path, and the command's `app` context,
which names the engine's port: after a move or a port change each stays stale
until the app starts again. Database and secret-key overrides exist for isolated tests. Packaged
supervision has no git activation, source preflight or dashboard build; schema
compatibility still gates database jobs. Startup only checks that `pg_trgm` is
available.

Every logical backup is one function (`back_up` in `backend/tracker/platform/backups.py`): the
nightly `backup` job, `deploy/backup_db.sh` by hand, and the one the packaged Mac
engine takes before a migration (Windows takes a
[checkpoint](decisions/0008-windows-pre-migration-checkpoints.md) instead). It uses
the bundled Postgres client tools on the database the app reads, verifies the whole
archive before publishing it, and keeps 14 daily archives and every monthly one. A
database with no postings is refused while an archive is of one that had some, so a
cluster that was silently recreated cannot push out the good ones; an install that has found
none yet is backed up like any other. The backup before a migration is never
refused, and of an emptied database it removes nothing, so an update can always go
through. Each run clears the partial files an interrupted one left, once they are older than
any backup still running could be (an hour).

A dump names the CVs, letters and background documents and does not hold them, so each
backup also copies the `documents` and `role-documents` folders into `backups/files`
(`backend/tracker/platform/backup_files.py`). In a source installation,
`python -m scripts.restore_files` puts back the missing ones; `deploy/restore_db.sh` runs it
after a restore, and on Windows a person runs it by hand.
[0086](decisions/0086-backups-carry-the-files-and-keep-them.md) holds the rules: what is
kept, what fails a run, and how a person puts a file back in an installed app.

The app and a source installation share `~/.roleband/db`, so a cluster names its
maker: before creating one, packaged mode writes `db.owner.json` containing
`{"owner": "app"}` beside it, and a source installation writes none. Packaged
mode, and the app before it starts anything, refuse a cluster without that
record, including one a source uninstall left behind. Packaged mode never
migrates, takes over or stops a source installation. In the other direction, a
source process on macOS or Linux refuses any cluster with a `db.owner.json`
beside it, following a `ROLEBAND_PGDATA` link to the cluster it names, and on
Windows refuses one inside the installed app's data folder. The test harness
fails a test that needs that database instead of skipping it, and the watchdog
reports the refusal without stopping the server.

### Packaged process host

`LauncherCore.EngineHost` runs the engine in owned mode. It checks source
discovery and app placement again before spawning, and a private file lock lets
one app own the engine. It reads health through the schema-free identity client
with the identity and loopback port its caller gives, exposes lifecycle state,
and creates no schema, provisions no model and never targets a source
installation.

Before each spawn the host binds the engine's port as the engine's server does
(127.0.0.1, `SO_REUSEADDR`) and lets go. When a listener refuses that bind, the
start ends with `portInUse` rather than an engine that cannot listen. A listener
on 127.0.0.1 refuses it; one on ::1, or one of this account on every address,
shares the port number only and leaves the bind free. Like a
database another program holds, the port is looked at again every few seconds
and the engine starts once it is free. The host names the program when it runs under this account (the kernel
shows no other account's sockets) and offers the first unused port after it. A
port to move to, offered or typed, must be unused: binds on 127.0.0.1, ::1,
0.0.0.0 and [::] all succeed, still with `SO_REUSEADDR`, so a port in TIME_WAIT
counts as unused, but an engine never takes 127.0.0.1's connections from a
program listening on every address. `use(port:)` moves a stopped engine to another port. A port is usable from 1024
to 65535, less the Fetch standard's bad ports, which browsers refuse to open.

The interpreter starts isolated, in a new process group, with only packaged
mode, the data directory, embedded Postgres and the loopback address and port
in its environment; ambient Python paths, database URLs and source settings
cannot reconfigure it. Before spawning, the host publishes a private recovery
record holding a random marker that every engine child inherits, even one in its
own session, so the next host finds them after the supervisor or the app dies.

Health is read every three seconds. Startup gets a minute, renewed by each valid
preparation response; an engine that has answered restarts after three failed
reads. Restart delays double from one second, at most three automatic restarts
run in ten minutes, healthy reads do not refill that budget, and after it only
an explicit start or restart runs the engine.

Shutdown signals the supervisor, API and job groups and kills what still runs
after ten seconds. Every signal checks that the PID is the current user's and
its kernel start time; a recovered group must also carry the marker. Postgres
stops after its clients: the host confirms the data directory's server belongs
to a RoleBand app bundle and its PID file matches the server's start time and
directory, sends SIGINT, then SIGKILL after ten seconds. An app server left by a
previous launch stops before a new engine starts. Source-install servers never
receive these signals.

`Installation.owned` builds the owned identity from the bundle alone: the
instance is the first 24 hex characters of the SHA-256 of the POSIX-resolved
Resources path bytes, as the Python engine computes it; the version is
`RoleBandVersion`; the origin is `http://127.0.0.1:8010`, or the port the person
chose in the panel's Settings (`EnginePort`, kept in the app's preferences, which
the update helper reads too), with a port override for isolated runs. The
browser keeps bookmarks and a page's stored settings per address, so the port
changes only when the person changes it. A source-only shell or incomplete bundle metadata has no
owned identity. It reads no source registration and writes no discovery state.

### First-open preparation

Before any database job, the packaged entry point claims only new or app-owned
storage and refuses source registrations and foreign clusters. While a child
process creates or migrates the database, backing up an existing versioned
schema first, a short-lived loopback responder serves `/api/launcher-health`; it
closes its socket before the supervisor's API takes the port. A failure keeps
the diagnostics and the responder until Retry or Quit.

Preparation facts (database, service and model state, artifact bytes, tier, and
a waiting or failure reason) live in an account-owned JSON file under the data
folder, outside Postgres, written atomically under a private file lock. Missing
or invalid facts read as waiting. The file is observational and can be
recreated; the database and partial model files hold the finished work. The
responder and the API publish the same identity and preparation contract without
opening a database session, and progress reads never hash model files.

An engine with the right identity is not yet a usable dashboard, so the host
checks identity apart from readiness. A database or service failure waits for
Retry; unreachable health, a wrong identity or dead children get the host's
bounded recovery. The model keeps its persisted RAM-based tier; its downloads
resume with Range validation, restart when a server ignores Range and retry in
the background, while the API answers with lexical search. Quit stops the owned
process tree and its database; the next launch repeats initialization safely and
resumes downloads.

### Release signing and keys

`launcher/macos/build-bundle.sh` installs a checksum-pinned CPython and, by
hash, one macOS 14 wheel per package from `runtime-lock.txt`, which agrees with
the backend constraints, so the build machine cannot change what ships; every
binary loads on macOS 14. The dashboard must carry the tree stamp of
`deploy/build_dashboard.sh` for the commit built, because git ignores built
files. A build signs ad hoc: macOS can run it, but it has no publisher identity
and no update key, so it is a candidate that cannot be attached. CI builds
candidates with no release keys and no write token.

`launcher/macos/Tools/signing.py seal` runs on the maintainer's Mac, where the
private keys stay. It re-signs a candidate with the release certificate, clears
group-write, other-write, setuid and setgid modes, and stamps the signed
Info.plist with `RoleBandUpdatePublicKey`, `RoleBandUpdateSpareKey`,
`RoleBandUpdateRequirement` and `RoleBandUpdateFeed` set to `roleband/roleband`.
`launcher/macos/release-identity.json` records the certificate's SHA-256 and
both public keys; seal, `release.py prepare` and `release.py attach` refuse any
other, because macOS ties a person's approvals to the certificate and apps trust
only their own keys. `signing.py record` writes it once, replaces it only when
asked (keeping a recorded rule) and refuses a production identity without a
spare.

No single folder can sign a release. `generate` writes the spare's private half
to a separate folder and encrypts both release keys and the certificate's p12
with secrets typed at use and never stored beside them; `record` refuses a
production identity whose folder holds the spare's private half, a stored
password or an unencrypted key. Importing the certificate uses a scratch
keychain with a random password.

A lost or leaked release key is replaced by an update signed with the spare,
which becomes the current key with a new spare beside it. The requirement names
the release certificate, or a wider `update_requirement` from the identity, so
an ordinary update cannot change the certificate and losing it ends updates. A
new signer, such as an Apple Developer ID, arrives in one release signed with
the current certificate whose rule accepts both. The app reads offers and
downloads only from its stamped feed, never from a setting, and refuses an
update naming another feed; `prepare` and `attach` accept only that feed.

Release files are the image, its checksum, source metadata and an Ed25519
signature over the checksum and metadata bytes together. `prepare
--before-you-update` adds one paragraph of at most 400 characters and makes the
metadata format 3, format 2 plus `before_you_update`; a release without a notice
stays format 2, which older apps accept, and an app accepts format 3 only with a
valid notice. `release.py important` marks a published release important: it signs
`roleband-important v<version>` and a newline with the release key and attaches the
64-byte signature as `RoleBand-<version>-macOS-arm64.important`, once, only beside all four
files. An app reads the mark only when the listing names it and trusts it only when a
release key it holds signed that version; older apps never read it.
`prepare` requires the sealed app to carry and meet the recorded
rule and refuses any file group or others may write, setuid or setgid files, and
anything but regular files, folders and links, because code signatures do not
cover modes; installed apps refuse the same in an update. Pre-releases get the
same checks; drafts and moved tags take no assets. Attachment runs locally after
signing; CI publishes nothing. A published release is never withdrawn, because
installed apps keep a verified newer offer: a newer release fixes a bad one.

Each build records its image size. Growth over 15 percent from the last released
image needs a note in `launcher/macos/bundle-size.json`, null or one short
sentence, which apps show as optional text. Attaching to the production feed
records the new baseline and clears the note; commit it before the next release.

### Update downloads

`LauncherCore.VerifiedArtifact` authenticates the exact checksum and metadata
bytes with CryptoKit before reading any field, with keys from the installed
release bundle only; source companions, previews and key-free candidates supply
no trust. It checks version, file name, architecture, format, key pin and source
commit, and hashes the image as a regular file, links unfollowed, bounded by the
signed length. A valid manifest is not enough: extraction and code-signing
checks still come before replacement.

`UpdateDownloader` takes no caller-supplied key, writes to a private
account-owned cache under a file lock, and authenticates the image's name,
length and digest from bounded downloads of the signed files before requesting
it. Redirects are capped and never leave HTTPS. A transport failure keeps the
bytes and retries after a cancellable delay; a Range answer must match the saved
offset and signed total, and a server ignoring Range restarts the file. A wrong
offset alone is a download failure. Free space must cover the rest of the
download plus the caller's backup and staging reserve. Failed verification
discards the partial image; a cached image is verified again before reuse.
Starting a download deletes other release folders unless another process holds
their lock, following no links. The downloader never stops an engine, mounts an
image or replaces an app or database.

### Mac app updates

- `UpdateImageStager` (`launcher/macos/Sources/LauncherCore/UpdateBundle.swift`)
  rechecks the signed image digest, mounts it read-only without opening Finder,
  and validates the candidate before and after copying it to a private staging
  folder.
- Both app signatures verify. The candidate meets the installed app's signing
  rule (`RoleBandUpdateRequirement`, stamped at sealing), or the same leaf
  certificate when the installed app has no rule, and also the rule it carries
  itself, or every later update would be refused.
- The candidate's release key is the installed app's current or spare key, and
  its version and source commit match the authenticated release.
- No candidate file is writable by group or others or carries setuid or setgid,
  and the bundle holds only regular files, folders and links, because the copy
  keeps modes the code signature does not cover.
- The executable is arm64, engine release metadata matches the app version, and
  runtime paths stay inside the bundle. Candidates, previews, dirty sources and
  source companions never qualify.
- A candidate that fails is a failed check, and its download is discarded.
  Cleanup detaches that exact mount; a forced detach touches only that mount.
- The app writes a private plan into the update's folder (paths, both versions
  and source commits, its release keys, signing rule, leaf certificate and
  process identity). It then starts its own executable as the helper in a new
  session, with a fixed environment that never carries the engine's owner
  marker.
- The helper holds a per-update lease for its life. It waits up to two minutes
  for the planning process (PID and start time) to exit, and touches nothing if
  it does not. It validates every bundle against the plan's identity, so trust
  never moves with the app being replaced.
- The helper stops an app it opened with SIGTERM, then SIGKILL after 30 seconds,
  and reclaims an engine left behind through the engine's own record and marker.
  It never discovers or kills other processes, and it launches through Launch
  Services. A failure before the journal exists leaves the app and database
  untouched, and the helper reopens the app.
- `UpdateTransaction` refuses source registrations, foreign or unmarked
  databases, symlinks and anything but an upgrade. A per-home installation lock
  excludes other replacements, and a pending journal is recovered before another
  update starts.
- It takes the engine's ownership lock, requires a stopped cluster, copies the
  database outside the app, verifies the whole tree's contents and permissions,
  and publishes that backup before changing the app. The fingerprint normalizes
  macOS path aliases and refuses symlinks and special files. Encryption keys,
  model files and other home state stay out of the copy.
- A private, versioned journal (app versions, transaction identity, backup
  fingerprint, progress) is atomically replaced and synced before each
  replacement step. A loaded journal's paths must match the configuration.
  Renames keep the previous app beside its original location. The ownership lock
  is released before the new app launches.
- Launch and health share a two-minute monotonic deadline. Each report that the
  engine is still preparing its database moves the deadline two minutes on, up
  to the engine's 30-minute preparation limit plus two minutes, so a large
  upgrade can finish and a hung one still rolls back.
- Only a health read showing the installed app's identity, the new version and a
  ready database and service commits the update.
- A launch failure or an unhealthy version starts recovery, whether or not the
  request is cancelled. Recovery stops owned work, retakes the ownership lock
  and verifies the backup before moving the failed database aside. It restores
  the database before it restores and launches the previous app.
- A damaged backup or a newly found foreign owner blocks recovery rather than
  overwrite current data. The journal and the filesystem let a new transaction
  repeat an interrupted recovery.
- An installation never starts an old engine on a migrated database before
  recovery completes. Before an owned app starts its engine, it reads the update
  folders. A live lease means a helper is at work, so the app quits, unless it
  is the version the helper opened. An unfinished journal with no helper makes
  it start a recovery helper and quit.
- The recovery helper runs from the previous app beside the stage when that app
  passes a strict signature check and meets the running app's signing rule, and
  otherwise from the running app.
- A recovery helper that cannot finish leaves a mark beside the journal,
  releases its lease and opens the app. That open, and every later one, starts
  nothing and shows that the update stopped, with the helper's log and a way to
  retry recovery. An unreadable journal, or an unfinished one written for
  another app location, shows the same window without the retry.
- Failed databases stay beside the journal. App bundles are dropped when the
  transaction finishes: they can be downloaded again, and logs stay in the home
  folder.
- The two newest verified managed backups are kept. Older managed copies retire
  only while that pair is intact. Unknown archives and backups of failed
  transactions are kept; a copy that was cut off before it was verified is
  removed by the rollback, or by the next update. A cleanup failure keeps extra
  backups and never undoes a healthy update.
- The journal covers process interruption, not storage loss, and does not
  replace independent backups.

## Background work

One process, the supervisor (`backend/tracker/supervisor/`), runs everything
outside the API's request path. It holds advisory lock 91247 on its database for
life, so a second supervisor (another checkout, a worktree) waits instead of
dispatching twice.

- **Jobs** are rows of `JOBS` (`registry.py`): what runs, on which schedule
  (every N seconds from the last start, daily with catch-up, on request, when a
  fingerprint settles, at a deadline the job named), in which power state, and
  whether it waits for the preflight. `due.py` decides from the registry, the
  last runs, the queued requests and the world (power, gate, schema,
  dependencies), as a pure function.
- **Each job is contained**, in its own POSIX session or Windows Job Object, through the trampoline
  (`child.py`), which records the exit code beside the run. A supervisor that
  restarts adopts what is still running; nothing is killed to restart it.
- On Windows the trampoline owns the sole non-inheritable Job Object handle.
  Its exit ends any descendants left behind. Console cancellation requests
  cleanup before escalation. Adoption verifies account, kernel start time,
  parsed run marker and the result directory. The API uses a separate contained
  trampoline watching the supervisor's kernel handle, so it ends with the
  supervisor. PostgreSQL starts outside cancellable containment.
- Windows timeout time uses unbiased interrupt time, excluding suspend and
  hibernation. Requested keep-awake state belongs to the trampoline's thread
  and ends when it exits. Windows exit statuses retain their DWORD bits in a
  signed SQL integer.
- **Requests are a durable doorbell**: the API writes a `job_requests` row in the
  same transaction as its own change and NOTIFYs; the supervisor listens and
  polls every 30 s regardless. The domain queue stays the truth about what to
  do, so a replayed request does no duplicate work.
- **Every run is recorded** in `job_runs` (process state, exit code, the job's
  structured result, links to `scrape_runs` and the like), and every job's state
  and reason in `job_status`, which `/api/status.jobs` serves.
- **The preflight gate** holds the jobs that read third-party sites or write
  collected or derived data while a dirty tree has not passed its own suite
  (`deploy/preflight.sh`). Prices, backups, health and the API never wait for it.
- **Activation** (`activation.py`) follows HEAD, never dirty content: after a
  landing it holds database jobs while the schema or the installed dependencies
  are behind (`setup.sh` finishes them), rebuilds a stale dashboard aside and
  swaps it in (`deploy/build_dashboard.sh`), then restarts itself and the API on
  the new code.
- **Maintenance** (`python -m tracker.supervisor maintenance on|off`) stops or
  drains the running jobs, stops the API and lets go of the database; a live
  restore (`deploy/restore_db.sh`) refuses to swap while a supervisor holds 91247.
- **Logs** are `data/logs/<job>.log`, `api.log` and `supervisor.log`, plus
  `data/alerts.log` and the embedded Postgres server's `log`, each cut at 10 MB
  with one rotated copy. A run whose log has rotated since it started says so
  (`job_runs.log_rotated`). A log that cannot be rotated, on a full disk for
  example, stays as it is and is tried again; it never ends the supervisor. The
  backup job reports by exit code alone; the health job raises the backup alert
  from a failed run that left no new dump. A run that failed only because a CV, letter or
  document is damaged or has no copy leaves one, so it raises no alert: its log and its
  failed run are the only signs.
- **Liveness.** The supervisor is a single point of failure, so it stays thin (no
  models, no web server of its own): the service manager restarts it, a stall
  thread ends it when a task stops beating, and `/api/status.jobs` reports
  `supervisor_stale` while its heartbeat is old. Without a running supervisor
  nothing the API asks for happens.

## Backend layers

`backend/tracker/` is one package in strict layers; imports go downward only.

| Layer | Modules | Notes |
|---|---|---|
| L6 interface | `api`, `mcp`, `cli` | Independent front doors onto the same services. `api/app.py` only composes. `cli` is the `roleband` client: it reaches the engine over HTTP and imports no database module. `mcp` holds only the entry point older agent hosts launch, which imports nothing and names `roleband connect` ([0023](decisions/0023-the-mcp-server-is-removed.md)). |
| L5 workflows | `workflows`, `daily`, `scheduler`, `watchdog`, `discover_roles`, `agents`, `supervisor` | Runs, scheduling, supervision. |
| L4 services | The L4 row of the layers contract in `backend/pyproject.toml` is the list: `db`, the services (`enrich`, `skills`, `lineage`, `semantic`, `search`, `scope`, `profiles`, `analytics`, `notifications`, `picks`, `intelligence_runtime`, `plugins`, ...) and the stores (`settings_store`, `pay_store`, `company_store`, ...) | Same-layer imports allowed; `db` is the shared store. `intelligence` sits just above L3 and composes the model backends. |
| L3 implementations | `connectors`, `comp_providers`, `prices`, `cloud_llm`, `local_llm` | Never import each other. Their contracts and registries live inside them. |
| L1 vocabulary | `schema.py`, `config.py`, `taxonomy`, `levels`, `blueprint.py`, `company_catalog.py`, `source_policy.py`, `source_review.py`, `provider_pacing.py`, `pay_*`, `plugin_manifest.py` | Domain types and settings. |
| L0 primitives | `platform`, `vendored.py` | HTTP, rate limits, paging, locks, clocks, paths. Imports no other tracker module. Robots evaluation is `roleband_robots`, its own distribution, because the plugin SDK's fake host answers with the same code and the API may not load the SDK. |

Import-linter contracts in `backend/pyproject.toml` enforce this:

1. **Layers**, strictly downward. `ignore_imports` holds one permanent entry
   (`tracker.blueprint -> tracker.connectors`: the artifact checks reach upward at
   test time) and only shrinks.
2. **Concrete adapters are private**: everything outside `connectors` reaches a
   listing adapter through `ADAPTER_REGISTRY` and `ConnectorBundle`
   (`backend/tracker/connectors/__init__.py`), never by importing its module.
   The contract binds every package above the L3 row (the rows below are held
   by the layers); `backend/tests/test_import_contract_registry.py` derives
   both sides, the registry's adapters and those packages, so neither drifts.
3. **Listing and detail connectors are independent.**
4. **API, MCP and CLI are independent interfaces.**
5. **The CLI reaches no database**: `tracker.cli` imports nothing from
   `tracker.db`, `tracker.config` or the embedded server, directly or through
   another module.

`backend/tests/test_import_contracts.py` fails a top-level module no layer row
in `pyproject.toml` names, freezes the allowlist, and plants a violation against each contract to
prove it still fires. If a contract trips, move the code or edit the layer row,
never the allowlist. mypy checks every module under `tracker/` but those
`[tool.mypy] exclude` names, a list that only shrinks; it runs once for the platform it is on and once for each of the others,
because a body behind a platform gate is unreachable, and so unchecked, for
every run but one (`backend/tests/test_typing_pilot.py`).

## Data model and persistence

The models in `backend/tracker/db/models.py` are the schema source of truth;
`backend/alembic/versions/` holds a frozen schema baseline and subsequent
migrations.

- **Current state.** `jobs` holds one row per posting, upserted in place:
  `status`, `in_scope`, enrichment, description sections, embedding.
- **History.** `job_observations` is append-only: every run that sees a posting
  adds a row, nothing updates or deletes one. `job_lifecycle_events` records
  opened, closed, reopened and changed. Data safety rules are in
  [AGENTS.md](../AGENTS.md#data-safety).
- **Arrival.** `jobs.arrival` (`backend/tracker/db/arrival.py`) says whether a
  role's first sighting dates its posting. It is set once, when a writer creates
  the role (`persist_rows`, `admit_from_inventory`). The first sighting is the
  earlier of the role's creation and the inventory's `first_seen_at`, and
  `first_seen` holds it; the creation time stays in the role's `opened` or
  `added` event. The company is known at that sighting when a complete or empty
  read finished before it inside the retention window (no window when retention
  is Never), or, for a company never read in full, after two partial reads that
  kept rows. The role is `first_read` when the company was not known,
  `already_listed` when it was admitted from the inventory or the inventory saw
  it first, and `new` otherwise. The classification reads `first_seen` as the
  creation, so it runs once per role: on rows a writer just created, or on rows
  still NULL. A NULL arrival counts as a sighting until it is filled.
  `backend/tracker/workflows/arrival_backfill.py` fills NULL rows while the app
  prepares the database, in batches that commit, then rebuilds the lineage
  projection; a source install drains its launchers and runs
  `scripts.backfill_arrival`. A downgrade drops `arrival` and keeps `first_seen`.
- **New.** A role is new when it is open, original or standalone, and listed in
  the last 2 days by the best evidence, `least(first_posted_at, first_seen)`; a
  first read counts only when the employer's own date is that recent. One rule
  holds this (`posting_reality.is_new_listing`, in SQL
  `queries.jobs.new_listing_clause`), and every reader of new goes through it:
  the header count, the New view, `JobRow.new_listing`, the Hiring tile, the
  demand pass and the digest. Arrival is stored rather than derived on read
  because the header count runs on every request, served by the partial index
  `ix_jobs_open_listed_since`. A role a wider scope admits counts at its first
  sighting, never at the admission, so widening the scope adds no openings on
  the day it widens.
- **Opened and came down.** Overview, Pace and Hiring count both from one
  module, `db/queries/motion.py`, which reads the scope's postings once per
  request and joins them into roles: a place set once and a lineage once. A
  windowed read starts from the postings first seen or closed since the
  window's start (and, for Pace, the open ones) and walks out to every posting
  their roles join, by lineage, stored set and closing note in both
  directions, so each role is read whole and the read does not grow with the
  history; an all-time read reads every scoped posting.
  Stored place sets hold open postings only, so a closing records its role on
  the `closed` event while the posting is still open
  (`place_sets.closing_role_notes`, called by `repo.close_missing`): the ids
  of the role's postings that stay open (`listed_with`) and of those closing
  in the same read (`closed_with`). Ids rather than a verdict, because only the
  reader knows the scope: the ids join only postings the scope holds, so a
  sibling at a place out of scope keeps no in-scope role listed. A closing
  without ids counts its posting as its own role, and the note is best effort:
  a failed read closes the posting without one. With place sets off no note
  is written. Reading the note keeps the
  place-set rule, which compares posting texts, off the request path. A role
  first seen in a window, by its earliest posting, picked before the window
  applies, **opened** when it was new when found, by the New rule asked at its
  first sighting (a first scan's find opens only when its employer dated it
  within the New window); any other original was **already listed**, and a
  repost or duplicate is **reposted**. A role **came down** when every
  in-scope posting of it is closed, counted when the scan confirmed its last
  closing (`closed_at`), as an opening counts at our first sighting; the first
  miss stays on the event. A role that came back is open, not come down. A
  window, and every count in it, starts no earlier than the scope's history:
  the start of the scan after which one of its companies was known, by the rule
  that dates arrivals (`db/arrival.py`, `db/queries/insights.history_since`),
  so a scan before it adds no openings, and before any such scan nothing counts
  as opened. Hiring's
  closed count uses the New rule's period, so its new and closed numbers
  describe one stretch of time.
- **Role ages.** Pace ages a role from its listing start over every posting it
  joins, the earliest `least(first_posted_at, first_seen)`, and its time posted
  runs to its closing. A first scan's posting with no earlier employer date has
  no knowable start; when it would be a role's earliest, the role's age is
  unknown and is counted beside the bands and medians, never in them
  (`analytics/age_basis.py`). A company's time posted needs 5 closed roles with
  a known start.
- **Runs.** `scrape_runs` holds a heartbeat, totals, `per_source` (each company's
  counts, errors and outcome) and `drift_alerts`, the audit surface for adapter
  failures and drift. `per_source` is written once, when the run ends; a run
  still going, stopped or orphaned reads the sources it committed from
  `scrape_source_runs`, whose `stats` leaves out the fields that say nothing
  happened: `db/source_record.py` gives the whole record back, and a query on the
  column itself reads a missing field as its usual value. A run whose process ended first is closed as a stopped
  one is, by the next scheduler tick that holds the run lock: its status is the
  projection of what it committed, capped at `partial`, and it claims no full
  refresh. Keep both intact when changing an adapter or the pipeline.
- **Bindings.** `source_bindings` ties a company to its source and carries
  `closure_capability`, which RoleBand's validation assigns; a source definition
  never declares its own authority to close jobs.
- **Saved keys.** A key saved in Settings is stored as `sealed:v1:<Fernet token>`
  (`tracker/platform/secrets.py`). The Fernet key is `secret.key` in the app's
  state folder (`ROLEBAND_STATE_DIR`, else `~/.roleband` on macOS and Linux and
  `%LOCALAPPDATA%\RoleBand\data` on Windows) unless `ROLEBAND_SECRET_KEY_FILE` names
  another file. It is created on the first save, readable by this account only
  (mode 0600, or on Windows an access list naming only this account and SYSTEM),
  and never inside `data/`, so no dump or database backup holds it; a copy of the
  whole state folder holds it. To restore a database backup on another computer,
  copy that file too, or enter the keys again. Only the stores read those rows (`profiles/prices.py`,
  `intelligence_runtime/cloud_profiles.py`, `intelligence_runtime/local_profiles.py`):
  each seals on save and opens on read. A value without the prefix reads as
  itself, and `scripts.seal_secrets --apply` seals it in place. A sealed value
  this machine cannot open reads as no key, so the user is asked again; it is
  never sent to a provider as ciphertext.

### Embedded database settings

- Every start of the embedded cluster selects one of three memory
  presets, passed on the server's command line on POSIX and regenerated in a
  runtime include file on Windows
  (`backend/tracker/platform/database_presets.py`), picked from installed memory:
  Small below 16 GB or when memory cannot be read, Standard from 16 GB, Large
  from 32 GB. The 16 GB line is the embedding model's
  (`backend/tracker/platform/memory.py`), so a small computer gets the small
  model and the Small preset together.
- The preset is picked again at every start, so a change takes
  effect when the cluster next starts; an app update restarts it. The person
  never chooses it; `ROLEBAND_DB_PRESET` names one for support.
  `SHOW roleband.preset` and `SHOW roleband.memory_bytes` report the running
  server's preset and the memory that picked it.
- Every preset spaces checkpoints 30 minutes apart (`checkpoint_timeout`) and
  compresses the page copies in the write-ahead log (`wal_compression`), because
  a scan changes the same pages for an hour or more and Postgres copies each whole
  page again after every checkpoint. `max_wal_size` stays at 1 GB, which bounds
  the log a start replays after a crash; a start waits up to a minute for that on
  every platform.
- Logical backups carry no runtime settings. A start without a preset runs
  Postgres's defaults. A process that attaches to a running server leaves its
  settings alone. An outside server (`ROLEBAND_DATABASE_URL`) keeps its own
  settings. Windows starts through the native adapter with account-private
  credentials and SCRAM authentication. The adapter pins UTF8 and an explicit
  locale during initialization, refuses unrecognized or trust-login clusters,
  and verifies the postmaster process and loopback listener before connecting.
  Windows runtime settings are regenerated before a stopped cluster starts.
  Under the private startup lease, a dead or recycled postmaster PID record is
  retained as evidence only after checking its data path and ruling out another
  live postmaster using that directory. Uncertain identities block startup.
  PostgreSQL logs to its private per-cluster authentication directory outside
  PGDATA so crash recovery can sync the data directory without sharing violations.
- `posting_inventory` keeps 15% of each page free (`fillfactor` 85), so marking a
  role seen again updates the row in place and leaves its indexes alone; `jobs`,
  whose rows are wider, keeps 30%. The
  free space arrives as scans rewrite pages, at that much more disk, never
  through a locking `VACUUM FULL`.

### Changing a company's source

`db/reconciliation.py` owns reviewed source changes and their append-only
`binding_reconciliation_decisions` audit. A shadow read is a full, robots-allowed
listing through the recipe engine that writes no jobs, observations, inventory or
lifecycle events; the audit keeps its whole output and the open canonical
postings. Closed postings with exact identity evidence are candidates too, so a
returning posting reopens its record. Only a mutually unique exact provider ID or
canonical URL links automatically; URLs compare scheme, path and query exactly
and ignore only host case and fragments. Conflicting ID and URL evidence stays
unresolved, title and location are only review evidence, and links are one to
one. Retiring an old identity keeps its posting and observations and removes it
from the new binding's closure scope; it claims nothing about the employer, and
changing its availability is a separate decision. A running collection blocks
saving or activating a change. A changed canonical listing or binding, a
conflicting canonical key, an unvalidated revision or a shadow older than 24
hours blocks activation; cancelling allows a fresh shadow. Activation and
rollback hold the pipeline's database lock. Job IDs and keys never change;
persistence and scope promotion resolve the reviewed aliases. Rollback restores
the prior company configuration and keeps every audit record, alias and
observation. No switch, retirement or rollback closes a job, and a new binding's
first complete reconcile validates it only after that run's closure is decided.

`POST /api/companies/{company}/recipe-rebind` takes a `recipe` slug and shadows
its activated revision. The response and
`GET /api/companies/{company}/recipe-rebind/{binding_id}` include the complete
comparison, decisions and unresolved IDs and keys. The existing adapter keeps
collecting until activation.

Under that binding URL, `POST /decisions` takes `decision` (`map`, `new`, or
`retire`), the applicable `job_id` and/or `source_key`, and a `reason`.
`POST /activate` requires every posting resolved and the pinned revision
validated. `POST /rollback`, with a `reason`, cancels a pending proposal or
restores its prior binding. Both directions withhold closure authority for
the first run. These operations are available through the API; recipe binding
without a comparison still refuses an adapter-collected company.

A company that moves its roles to another job board leaves its page gone from
its address (`board_missing`) or listing nothing. `board_relocate.find_moved_board`
looks for the new board: the board the company's careers page names (the page
itself, or the one board its links lead to, `ats_detect.detect_links`), then the
company's name on Ashby, Greenhouse, Workable, Lever and SmartRecruiters, a
guess counting only if its roles overlap what RoleBand read there. Where a
family's probe only proves a board is there (Lever, SmartRecruiters), a board
that answers is read the way a scan reads it (`board_relocate.read_listing`),
at most 500 roles. A board read only in part (past that limit, cut by the
adapter's own page ceiling, or with a page lost) can still be suggested on its
titles, but its titles never move it on a guess: the part read cannot show that
the company's roles are half of the board, and a shorter listing only flatters
that share. A role that board lists in the same words can still move it, as
below. A guess that another guess matched exactly moves the company no way at
all, by titles or by a role's words: which of two equally alike boards wins is
the order they happened to be tried in, so one is suggested and the answer
stays the person's. The company's own careers page is fetched whoever asked,
since reading it is how a move is found at all; each provider's board route is
a listing request, so `source_policy.may_ask_board` decides that read: a search
nobody started never asks a source read at its user's direction whether a board
is there. A gone page rings a Coverage notice that offers the board found, and
the person's answer is `PUT /api/companies/{company}/board`. A careers page can
link to a partner's or a parent's board, so a linked one needs the evidence a
guessed name needs, and one that another company we know is read from
(`company_store.company_on_board`) never moves the company on its own, and the
offer says whose it is.
An empty page rings nothing, since it is far more often a company between
openings. The `board_moves` post-pass (`workflows/board_moves.py`) searches for
both on its own, for companies the run read, once a week at most, and moves a
company without asking only when `board_relocate.moves_on_its_own` holds
([0035](decisions/0035-a-moved-careers-page-is-followed-without-asking.md)),
or, where the titles fall short, when the found board lists one of the roles
the company left open in the same words, judged by duplicate detection's
scorer (`workflows.moved_roles`,
[0036](decisions/0036-a-role-in-the-same-words-moves-its-company.md)).
Either way the move is `company_store.record_board_move`: the old binding
retires and the new one is seeded with closure withheld, so the old board's
postings close by the ordinary rule once the new one is read in full. A role the
new board lists again appears while its old posting is still open. When the
detector checks the new posting, an old posting whose every board retired before
the new one appeared, and that nothing has seen since, counts as gone from its
last sighting (`lineage.listing_time.listing_ended`): the pair is a repost, not a
duplicate, and it links on its own when it passes the ordinary scoring rules
(`lineage.score.score_pair`), so the role keeps its history. A pair the scoring
gates or demotes is rejected or waits for review as any other.

The place-set rule claims every pair of one title and one text, and it has no
sense of time, so the detector weighs it against when each posting was listed
(`lineage.detect._listed_side_by_side`). Two postings listed at once are one
role in two places and never link. A posting that appeared after the other
stopped being listed is the role listed again and links by the scoring rules,
unless the board names a different place as each one's own.

A posting closes on its second complete miss, so an employer can list a role
again while its old posting is still open. Once that closing is confirmed, the
old posting counts as gone from its last sighting if the first miss came before
the new posting appeared or in the run that made its first sighting
(`lineage.listing_time.MISSED_FIRST_SQL`,
[0066](decisions/0066-a-role-relisted-before-its-closing-is-confirmed.md)). A
first miss in a later run leaves the two overlapping, since a probe or a partial
read that found the new posting says nothing of the old one. For a closing on the
provider's word
([0043](decisions/0043-a-settled-provider-claim-closes-only-where-no-listing-can.md)),
its first gone answer counts in place of a miss, if it came before the new posting
appeared. The closing marks
the later posting to be read again (`_PRIOR_CLOSED_SINCE_SQL`).

When a tracked posting closes and the role is listed again, the notification
says it was reposted and opens the new posting. A scan tells its closings as it
saves them, before the lineage pass, so the detector is asked there and then:
the open posting already linked as following it, or one the detector links on
its own (`lineage.detect.listed_again_as`). A pair that would wait for review
does not count, nor does a posting with no embedding yet, as one the same scan
opened usually is. Where neither names one, the place-set rule may: a posting in
the same words at the same place, judged by the same test of when the old
posting was gone (`lineage.place_sets.relisted_in_place`). A posting listed
beside the closed one all along is no repost: the notification says the role is
still listed, and opens one at the closed posting's own place before any other
(`lineage.place_sets.listed_in_place`). "In another place" is kept for a role
listed only somewhere else.

A role the person tracks is kept from the new board by its title, inside their
scope or not (`lineage.moved`), so it can be linked to its old posting, and the
pipeline says it moved instead of reporting the old posting's closing. An
unlinked posting of the same title reads as a possible move, and the closing
still notifies
([0064](decisions/0064-a-tracked-role-follows-its-company-to-a-new-board.md)).

### Table ownership

**Table ownership.** Every table is claimed once in
`backend/tracker/db/ownership.py` as `TableOwnership(claim, lifecycle, writers,
readers)`. Claims: `core` (the run, bootstrapping, notifications),
`post_pass:<name>`, `user`, `manual:<route>`, `seed`, `infra`, `planned:<note>`.
`lifecycle` says how rows age (`append_only`, `canonical`, `derived`, `authored`,
`reference`, `operational`, `unpopulated`); `writers` is exhaustive.
`backend/tests/test_table_ownership.py` fails an unclaimed table;
`backend/tests/test_table_writers.py` fails an undeclared writer or an update to
an `append_only` table. A new derived table is a `post_pass:` claim plus a
`POST_PASSES` entry in the same change. An API handler writes through a store its
router calls; the router/table pairs that still write directly are frozen in
`ROUTER_WRITERS` (`backend/tests/test_table_writers.py`), which only shrinks.

**Migrations.** A model change ships its migration. After `alembic upgrade head`,
`alembic check` must report no new operations. The schema metadata file that
moves with it is listed under [frozen artifacts](testing.md#frozen-artifacts).

The baseline is `c5e1a9d3f7b2`, a revision with no parent. It declares its own
tables, indexes, constraints and extensions. It never imports the application
models, because what it creates would then change with them, and it seeds no
user preferences. A fresh database creates its schema directly; a database
already at that revision needs no stamping or data rewrite. New revisions
descend from it. The baseline cannot be downgraded: recovery restores a backup
(see **Restore** below). A database at an earlier revision is not supported by
this tree: restore a backup taken at or after the baseline, or start a fresh
database. An unknown revision is an error. Never stamp an older schema to pass
for the baseline. `backend/tests/test_upgrade_rehearsal.py` holds this boundary.

**Restore.** `deploy/restore_db.sh` never writes into the live database. Every
mode restores the dump in one transaction into a new, empty database, so
`pg_restore` runs without `--clean`, and verifies a schema revision, postings and
observations there. `--check` and `--into` stop at that copy, and a copy
`--into` keeps gets a new workspace id, so an agent never takes it for the
original; a restore over the live database keeps the dump's. A restore that
names no target then swaps: it closes the live database to connections, renames
it `<live>_before_<timestamp>` and gives the verified copy the live name, and it
puts the first rename back if the second fails. The displaced database stays
until you drop it, because a wrong dump is recoverable only while it exists.
The CV and letter files only the displaced database names are held for 30 days
(see the role's documents), so putting it back within that time keeps them. A
live restore then puts back the files its rows name that are missing, and a drill
fails when the copy of one is damaged or missing. A
dump older than the live schema applies, and a passed drill means the dump will
apply: `backend/tests/test_restore_drill.py` holds both paths to the same
statements up to the swap. The script's header, printed by `-h`, is the
operator's guide.

## The collection pipeline

### Connectors

- **Listing adapters** (`backend/tracker/connectors/listing/`) read one source
  family (Greenhouse, Ashby, Lever, Workday, Eightfold, SmartRecruiters, ...) or one
  company's own site and yield `RawJob`s (`backend/tracker/schema.py`). Shared
  mechanics (paging, location queries, tenant maps, `close_listing`,
  `BoardProbe`) are in `backend/tracker/connectors/listing/base.py`.
- **Detail parsers** (`backend/tracker/connectors/detail/`) turn a source payload
  into ordered description sections, plus pay the source states in structure.
  What each line of a section is (a heading, a list item, a paragraph) is read by
  one reader for every source, `connectors/detail/structure.py`: a parser only
  names the text the source sent (`text_fields`, `markup`), and a new way of
  writing a heading is taught there, never in one parser
  ([decision 0068](decisions/0068-one-reader-says-what-a-line-is.md)).
- **Recipes** (`backend/tracker/connectors/recipes/`) are declarative listing
  definitions compiled to an immutable plan and run deterministically. HTML is
  parsed with selectolax's Lexbor engine. Recipe validation records its engine
  and extractor fingerprint; a different fingerprint withholds closure until
  the pinned revision is validated again.
- Connectors import the SDK (`backend/tracker/connectors/sdk/`);
  `connectors/runtime/` (transports, fetch tiers) is private; retry and the
  breaker's accounting live in `platform/http.py`.

Each listing adapter ships fixtures in `backend/tests/fixtures/listings/greenhouse/` and its siblings (one directory per adapter);
`backend/tests/contracts/` runs every registered adapter over them and fails by
name when they are missing. Scrub new captures with
`python -m scripts.scrub_fixtures`. Tests never fetch a live source; use
`python -m scripts.smoke_adapters <company> 5` for live confidence.

Per-provider pacing (minimum delay, boards in flight, shared or per-tenant host)
is one table, `backend/tracker/provider_pacing.py`, read by adapters and
scheduler alike. The same file declares the watch lane, the share of a
provider's slots the posting-check sweep may take ahead of the roster read;
the lane reorders the slot file's one queue and never changes the rate
(`platform/ratelimit.py`).

[Decision 0081](decisions/0081-workday-shares-a-cooldown-per-host.md) describes
the Workday cooldown shared by collection workers.

### One run

The docstring of `backend/tracker/workflows/pipeline.py` is the transaction map;
change a commit boundary there first. In short: take the advisory lock and commit
the `running` marker; commit built-ins, bindings and profiles; `collection.py`
fetches with no session while one writer (`run_persistence.py`) commits rows as
they arrive and each company as its scan ends (scope flags, closure, catalog,
per-source record), each commit with the notices its events earn for saved and
pursued roles, so a scan cut short has told what it saved; `post_passes.py` runs each pass with its own commit, and a
pass that rewrites the whole table commits chunk by chunk inside it; the
terminal status is recorded, or the failure after a rollback. A failing company
is recorded in `per_source` and never stops the others.

### Outcomes

`backend/tracker/connectors/recipes/outcome.py` is the only outcome vocabulary:

| `SourceOutcome` | Meaning |
|---|---|
| `ok` | No errors, listing complete. |
| `capped` | An operator item cap (`--max-list`) is set, fired or not. |
| `bounded` | Our time ceiling cut a source still producing. |
| `truncated` | Our page ceiling cut a listing still serving. |
| `suspended` | The computer slept or lost its network mid-scan. |
| `lossy` | Under 1% of records unreadable; the rest served. |
| `empty` | The board answered in full and lists nothing. |
| `degraded` | Usable data, but errors, an incomplete listing or a stall. |
| `failed` | Nothing usable. |
| `blocked` | The source refuses us outright. |

`scrape_runs.status` is its projection (`run_status_for`): `ok` when every source
is `ok`, `capped` or `empty`; `error` when none produced usable data; else
`partial`, still a successful refresh. Never add a second taxonomy or test
`status == "error"` when you mean "less than clean".

### Completeness and closure

- **Two gates.** Run quality (an uncapped, complete, reconciling scan) decides
  whether a listing is evidence; the binding's closure scope decides which
  postings it speaks for.
- **A place listing speaks for its places.** A `filtered` or `windowed` source
  is complete only over the location groups it was asked about
  (`planned_location_items`), so its scope holds only postings with a place at
  or under one of them (`binding.listed_by_query`). A posting in a place no
  longer tracked, or with no place, keeps its count untouched.
- **Top picks places are asked about too.** `collect_source` asks for the
  union of the Board's places and Top picks' own (unless Top picks hides the
  company), so a place only Top picks names enters the closure scope and the
  role catalog's places like a Board place: its postings close on two complete
  misses. A place Top picks stops naming leaves the scope the same way.
- **Two misses.** A posting closes on its second complete miss, at least
  `closure_second_miss_min_hours` (20 h) after the first. Any sighting resets
  it, and a `degraded`, `failed` or `blocked` scan of the company resets every
  count (`RESETS_ABSENCE`).
- **Our bounds are never evidence.** `capped`, `bounded`, `truncated` and
  `suspended` neither count nor reset a miss and never grant authority. Discovery
  scans (`ScanMode.DISCOVERY`) never close.
- **Incomplete is not broken.** A lost page is `invalidate_listing`; a lost row is
  `drop_record` (under 1%, `lossy`); a row that names its id but cannot be built is
  `observe_present`, which keeps it open. All three suppress closure as needed and
  live on the drift sink (`backend/tracker/platform/drift.py`).
- **Counted listings end on `close_listing`.** `listing_complete` defaults to
  true, so silence keeps authority. Fewer unique ids than the declared total is
  never complete, and a `declares_total` board that stops declaring one has
  changed shape. A board that serves an empty page before its count shrank while
  it was read: the adapter stops there and leaves the shortfall to
  `close_listing`, so a few rows on a large board read `lossy`, never `degraded`. A total at the search window is the window: refine with
  `platform.paging.expand_saturated`, only on facets verified to fail closed.
  [Workday facet reads](decisions/0071-workday-facets-add-sightings-without-absence-evidence.md)
  extend a capped listing's sightings while its closure authority stays withheld.
  [Provider recovery](decisions/0072-provider-recovery-stays-in-collection.md)
  applies the same bounded Workday facets to incomplete pagination.
- **Scope is not closure.** Leaving scope flips `jobs.in_scope`; it never closes,
  reopens or reposts a posting.
- **One order for scope writes.** Everything that changes what `jobs.in_scope` is
  projected from, or projects it, takes its locks before it reads: a save takes
  first setup's lock (`api/scope_saves.begin_scope_save`), then the projection's
  (`repo.hold_scope_projection`), which `recompute_saved_scope` takes itself. A
  pass that writes other columns of `jobs` first takes the projection's lock
  before that write. Read first and lock later, and a save made in between is
  undone; write first and lock later, and the two deadlock
  (`tests/test_scope_write_races.py`). The level re-read commits its refresh of
  printed levels before it reads the table, so no row it wrote is held while it
  reads.
- **Asking a posting directly closes only what no listing can.** A sweep asks
  the postings a person tracks at their own provider, up to
  `posting_checks_per_run` whose turn has come (`workflows/posting_checks`).
  Two controls, not one: the supervisor starts the lane every six hours
  (`Every(6 * HOUR)` in `supervisor/registry`), and
  `posting_check_cadence_seconds` decides when an answered posting is due again,
  so shortening the cadence makes postings due sooner without making the sweep
  run more often. A slot that passed while the machine slept is not caught up.
  The queue includes postings at a company no longer followed, which no listing
  read reaches. What counts as gone is each source's own signal
  ([decision 0044](decisions/0044-a-tracked-posting-is-asked-about-directly.md)).
  Two gone answers from two sweeps at least
  `posting_check_settle_hours` apart settle a claim
  ([decision 0043](decisions/0043-a-settled-provider-claim-closes-only-where-no-listing-can.md)).
  Where a complete listing can speak for the posting, the claim asks the
  scheduler for that company's next read and `close_missing` closes; only where
  none can does the sweep close it, under `ClosureBasis.PROVIDER_STATED_NOT_LISTED`.
  A flagged board and an answer we did not get conclude nothing; a provider-wide
  burst of gone answers concludes nothing for a posting until
  `posting_check_burst_hours` after it first held that posting back. A posting
  the sweep closed is asked until `posting_check_horizon_days` and reopened by
  the sweep if its provider serves it again.

### Time bounds and tuning

Each source gets a `SourceClock` (`backend/tracker/platform/clock.py`).
`scraper_source_stall_seconds` slides on progress, and silence counts against the
source; `scraper_source_budget_seconds` is a fixed ceiling for a discovery probe
only, and hitting it means we stopped a working source (`bounded`). A full read
(reconcile) has no ceiling: a source that keeps making progress is read to the
end of its list, however long that takes, and only silence stops it. Pass the
clock into the transports and ask `bound_fired()`; never use `asyncio.wait_for`,
which discards the pages read.
A run has no time limit: it lasts until every company is read or has a reason it
was not, however slow the network (`backend/tracker/workflows/collection.py`).
The schedule decides when scans start, never how much they read. A source that
ignores its clock hits a backstop, and one that then will not close is left behind
so its lane goes on. Never-read companies go first, in the plan's roster
(`scheduler.planned_roster`) and inside each lane (`collector_lanes`). A full read
something stopped is continued, not started over: while the newest full read began
within `daily_full_after`, a tick reads the companies with no full read since it
began (`schedule_plan.continuation_start`, `left_to_read`) as a `continue` plan run.
A run whose process ended is closed as `interrupted` and continued at the next
tick. A `continue` run that finished or failed is tried again only after
`FAILED_RETRY`, so a network that stays down is asked every half hour, not on every
tick. A company whose read failed in a way another try may change
(`schedule_plan.RETRY_OUTCOMES`: `RETRYABLE` without `unattempted`) is read again
in the same full read, `FAILED_RETRY` after its failed read and then at doubling
gaps, while its provider is out of cooldown and never before its own next
deadline. Before a retry reads, the tick holds that deadline past the end of the
full read (`schedule_plan.longest_full_read`); the retry's recorded read sets it
as usual, so a process killed mid-retry
leaves the company for the next full read instead of restarting the retry on
every tick. A company with a scan time of its own is outside these retries: after a
read that did not take in its whole board it waits `sync_provider_backoff_seconds`,
twice as long after each such read in a row, and never past its next regular time;
after a page ceiling it waits for that time (`scheduler._retry_at`).
A board gone from its address, a
refusal, a page ceiling or a lossy read answers the same later and waits for the
next full read. A tick of retries alone records no plan run, so it moves neither
the next quick check nor the next full read. Each retry's record is marked
`retry`, and a retry that fails again adds nothing to the feed: the full read
already reported that failure (`run_result._read_sources`). A company asked for
by name during a run is queued, taken by the run's writer between companies or on
a short timer, and read
at the front of its lane or in a lane of its own at the next free slot
(`run_pipeline(join_requests=True)`); asking for every company during a run queues
nothing. A scan is stuck only when it finishes no company and no source makes
progress (the run's published `last_progress_at_ms`) for a company's budget plus
15 minutes while it still reads: the health job then asks the supervisor to
stop it (`watchdog.stop_stuck_scan`), and the plan never treats a run as abandoned
for its age. `schedule_plan_runs.kind` admits `continue` and its `outcome` admits
`interrupted`; a downgrade refuses while continuation rows exist. The "Scan ran out
of time" notice keeps its copy only to show notifications already stored; no run
produces it.
The background directory pass shares the scan's pacers, so it never reads while
a scan is live.
Progress is completed work (out-of-scope rows included), reported after any
deliberate wait such as an honoured `Retry-After`.

Page ceilings and time budgets (a probe's; a full read has none) are learned per binding in
`source_binding_tuning`: the rule is pure (`backend/tracker/workflows/tuning.py`),
the only writer a post-pass (`backend/tracker/workflows/tuning_pass.py`). A bound
that fired is multiplied; only a natural stop lowers one, slowly, never below p95,
always inside operator limits.

### Post-passes

`POST_PASSES` (`backend/tracker/workflows/post_passes.py`) is the one producer of
derived data: backfills, content fingerprint, search vectors, skills, embeddings,
disclosed pay, posting pages, place sets, lineage, twins, similarity,
demand, pay metrics, prices, tuning, and the watch on posting structure
(`workflows/posting_structure.py`), which keeps a note of a source whose
postings lost the headings or lists they usually show;
`scripts/check_posting_structure.py` reports it. Order matters (the fingerprint gates
embeddings and pay extraction). Each entry says whether it runs on capped or
discovery scans and whether its failure is fatal. A long run also runs the
discovery passes between companies, every `scan_refresh_minutes`, over the rows
written since the last refresh (`run_refresh_passes`), on a session of their own:
one that fails costs neither the scan nor the rows its writer holds. The whole-corpus passes
wait for the end of the run, where every pass runs over all the run's rows. One entry, `prices`, is
`scheduled`: a pipeline run skips it, and the supervisor's `prices` job runs it
through `run_scheduled_pass`, which records it as a pipeline run would. It is
still the one writer of `company_price` and `company_price_history`. Every
request to the price feed is reserved in `price_feed_requests` before it is sent,
and the hour, the New York day and the month's symbols are counted from those
rows (limits are settings, the free plan's by default).

Place sets are formed a company at a time, and comparing its texts is the cost, so
the pass (`lineage/place_set_refresh.py`) keeps one md5 per company of everything
the rule reads of it: its postings, open and closed, and what a person decided
about them. Only a company whose md5 moved is formed again; a change to the rule's
code or its setting forms them all. Each batch commits its sets with their md5s, so
a run that is cut off resumes.

Groupings stack postings, never merge them: lineage, duplicates, twins and place
sets leave every posting and its history in place, and the detector never
overwrites a human review decision.

## Source policy

How sources are reviewed, walled, consented to and fetched, and the one place a
request is refused, is in [sources.md](sources.md). Copied upstream code is
covered in [third-party.md](third-party.md).

## Companies

**Built-ins** are one `BLUEPRINT` entry each in `backend/tracker/blueprint.py`
(slug, name, adapter, public, ticker, colour, curated). `config.COMPANIES` derives
from it, and `ensure_builtins()` re-seeds `tracked_company` on every API start,
run and tick, so remove a built-in in code before touching data. Every
per-company artifact registers an `ARTIFACT_CHECKS` entry;
`backend/tests/test_company_blueprint.py` runs each for every company and names
what a new one lacks.

**Discovery, catalog and directory.** `backend/tracker/company_discovery.py`
(`COMPANY_DISCOVERY`) is the product's recommendation, a short list per sector;
`backend/tracker/company_catalog.py` (`CATALOG`) holds the boards that can be
enabled at once, each with its adapter and token; `backend/tracker/company_directory.json`,
read through `company_directory.py`, is the larger set of live boards nobody
recommends, searched by name.
`tracked_company` is the single record of what the user follows.

A company whose roles another company's board lists is merged into that company
(`company_catalog.MERGED_COMPANIES`,
[0077](decisions/0077-a-company-on-anothers-board-merges-into-it.md)): it is no
longer offered, its names become aliases of the company that lists its roles,
and `company_store.follow_merged_companies` passes a follow on at startup and
before a scan, unless the person turned that company off. Its slug, postings and
reference data stay.

**Board tokens are guesses** until `python -m scripts.check_catalog_tokens`
confirms them live and naming the right company. A dead token is loud (404, and
the user is offered the new careers page); a wrong one is quiet, because another
company's live board passes every check. Multi-tenant adapters declare a
`BoardProbe`; multi-region boards store `tracked_company.board_region`. An empty
board is not dead. A pasted careers URL is fetched through
`backend/tracker/platform/safe_fetch.py`, which refuses non-public addresses.

**Profiles** hang off the slug: `company_profile`, `company_comp_level` (per-level
pay a plugin publishes), `company_benefit`, and `company_fact`, append-only
claims. Fields resolve by trust then recency (`backend/tracker/profiles/sources.py`):
a manual entry always wins, a plugin ranks at most 50. Our own facts
(`levels/atlas/company_identity.csv`) cover the directory as well as the named
companies ([0073](decisions/0073-company-facts-cover-the-directory.md)). RoleBand's own benefits
come from `backend/tracker/profiles/benefits_dataset/`: `observations.jsonl` is
the dataset (one evidence record per line, never built; a benefit with no record
is unknown) and `taxonomy.json` names the types. Both datasets are pinned copies
of `roleband/roleband-data`, named in `backend/tracker/datasets.lock.json`
([development.md](development.md#7-change-a-dataset)); `scripts.check_datasets`
holds every file to the app's rules. The pinned copy is the only one the app reads.
[Decision 0050](decisions/0050-datasets-ship-in-signed-editions-under-local-changes.md)
settles how signed editions and local changes will add to it. Local changes are not
built. Editions have their store and client, `backend/tracker/dataset_editions/`. The
app uses them for one thing, the recovery catalog of a packaged Mac release
(`backend/tracker/workflows/recovery_catalog.py`,
[decision 0072](decisions/0072-provider-recovery-stays-in-collection.md)); no dataset is
read from an edition yet:

- `manifest.py` verifies an edition: one Ed25519 signature, by a key the engine holds,
  over the edition's id and the manifest that lists every file's size and sha256.
- `client.py` checks the data repository's releases with the request rules the Windows
  update check also uses (`platform/release_feed.py`), and takes, holds or refuses what
  it finds. Without data keys it sends no request.
- `examine.py` runs the data contract and the change limit in a process of its own.
- `store.py` keeps the editions, and picks what an engine start reads: the edition in
  use, else the one before it, else the shipped copy.

## Enrichment

`backend/tracker/enrich/` turns a `RawJob` into an `EnrichedJob` before
descriptions are fetched, so only kept postings cost a detail request.

- **Levels come from our dataset**, the level atlas
  (`backend/tracker/levels/atlas/`, see its README), never an outside pay source's
  pairing. A plugin rung the atlas cannot place is banded from its words
  (`band_source = "words"`). Fix a wrong rung in the atlas, not in
  `company_comp_level`. Tickers come from the atlas's `company_identity.csv`; a
  price feed answers prices, never identity.
- **Roles.** The taxonomy is `backend/tracker/taxonomy/roles.py`; which roles are
  tracked lives in the settings store. No dashboard-only role filters. The job a
  title names decides its family, not the team or product beside it
  ([0078](decisions/0078-the-job-a-title-names-decides-its-family.md)). Titles
  are read in English and, for the families most people track, in German,
  Spanish and Chinese
  ([0059](decisions/0059-a-title-in-german-spanish-or-chinese-names-its-family.md)).
- **Locations fail closed.** A stated place must classify into a location group,
  or the posting is shown to nobody (`backend/tests/contracts/test_place_classification.py`,
  `python -m scripts.check_location_coverage`). Fixtures carry the shape the
  board really sends.
- **Pay** is in [pay.md](pay.md); a filed figure outside the range a company posts
  on enough postings gives way to it
  ([0079](decisions/0079-filings-outside-the-posted-range-yield-to-it.md)), an
  estimate for a role's own family leads one borrowed from another
  ([0058](decisions/0058-the-jobs-own-family-leads-a-borrowed-estimate.md)),
  and our posted ranges cover directory companies as well as named ones
  ([0061](decisions/0061-our-posted-pay-covers-the-directory.md)).
- **Where the job is done** (`tracker/workplace.py`) is read from the posting's own
  words before the careers site's field
  ([0082](decisions/0082-a-postings-own-words-say-where-the-job-is.md)).

Who may write a posting's level, description, places, workplace or pay is in
[field-authority.md](field-authority.md).

## Intelligence

Semantic features run locally: a bundled ONNX embedding model (768 dimensions,
CPU), downloaded once from a pinned revision and checked against our sha256 per
file (`backend/tracker/semantic/manifest.py`). Vectors live in pgvector;
embeddings and similarity are post-passes.

The model runs in a process of its own, started by whichever process needs a
vector and closed when idle: after five minutes for the API, ten seconds for a
scan or any other job (`backend/tracker/semantic/encoder_process.py`,
[0089](decisions/0089-the-embedding-model-runs-in-its-own-process.md)). The API
and a scan each start their own, so a scan never delays a search. A search ranks
by words alone when the model fails.

**The aim sentence** (Settings > Intelligence) and the vector that ranks by it
have one reader and writer, `backend/tracker/semantic/aim.py`. The sentence is
kept with the person's levels whether or not the model is ready; the vector is
derived, in a record of its own that names the sentence, model and tier it was
made from, and ranks only while all three still hold (a record older than tiers
names none, and counts as made at the active one). A sentence without a current
vector gets one when the model loads at startup, in the next scan's
embedding pass, or first thing in a re-embed after a tier switch.

**No automatic pass calls a language model.** Pay extraction is a deterministic scanner
(`backend/tracker/intelligence_runtime/disclosed_comp.py`); the relevance
advisory compares embeddings in-process. Model backends are optional: local
OpenAI-compatible profiles (`backend/tracker/local_llm/`, loopback only) and
cloud profiles (`backend/tracker/cloud_llm/`), unreachable unless the user turns
on AI egress (`ai_egress_enabled`, off by default). The one model task the
product runs is duplicate review, on a pair the user picks, by their local model
(`backend/tracker/intelligence/duplicate_review.py`). [Top picks](#top-picks)
is judged by the person's own assistant, outside the engine, so it adds none.
The one line that can add a
cloud tier is in `backend/tracker/intelligence_runtime/routing.py`, a ladder only
the model bench drives. Search query parsing (`backend/tracker/search/llm.py`)
takes the same switch. The tool-calling transport below refuses a tier the
ladder blocked but cannot tell where a tier came from, so its callers take
their tiers from `build_tiers`; nothing calls it yet.

Tool calling, for a runner that loops a model over operations, is
`backend/tracker/intelligence/tool_calls/`: a provider-neutral conversation
(messages, tool definitions, a turn of text or tool calls, usage and a stop
reason), the OpenAI-compatible and Anthropic wire formats, and a transport made
only from a rung of that ladder (`transport_for_tier`). A tier the ladder
blocked is refused before any request exists. The switch itself is read by
`build_tiers`, so a caller takes its tiers from there, built for each model
call; a tier made by hand would carry no admission. What a model
writes never raises: malformed arguments or an unknown tool come back as a
call with a problem for the runner to answer. Tools are generated from
operation descriptors by `backend/tracker/agents/tool_definitions.py`. Nothing
calls it yet; the one-prompt clients in `local_llm` and `cloud_llm` are separate.

Offline level experiments use `analytics/level_context.py` to extract quoted
facts without writing canonical fields. Component ownership refers to the
technical or physical product itself; customer activation, adoption and usage
are separate duties. Organizational impact requires direct responsibility for
an organization-wide strategy, standard, initiative or other named outcome;
collaboration and meetings across the organization do not establish it. These
facts describe stated work, not a level or a probability. Missing evidence stays
missing, and qualification clauses retain their own modality and negation.
Explicit multi-level availability with matching in-content route headings keeps
each alternative in `experience_routes`, with exact availability, heading and
years-field spans. Route identity uses source positions, including when hard
masking removes the heading's seniority words. A missing or unsupported years
field stays null. Route-specific years and duties never become posting-wide
features. The standalone label/value reader shares the numeric years grammar
and does not change runtime qualification extraction or infer a universal minimum.

Offline manual level review uses `analytics/level_review.py`. Reviewer packets
contain only an opaque assignment code and captured company, title and description;
candidate output, incumbent classifications, sampling strata and group identities
stay outside them. The private assignment key binds source fingerprints and gives
independent reviewers different codes for repeated cases. The protocol requires
600 group-disjoint cases in 250 high-confidence, 250 representative and 100 edge
strata, with Apple capped at 40% of each; 150 receive a second blind review.
High-confidence selections must belong to a supplied frozen candidate pool.
Quote validation checks exact offsets in the text shown to reviewers. Permissible
band sets and not-identifiable judgments remain distinct; agreement treats label
sets as categories and leaves kappa undefined for a single observed category.
Collection never adjudicates automatically. Explicit human adjudications produce
a scope benchmark, not proof of an employer's undisclosed internal level.

`analytics/level_study_sources.py` separately admits reviewed employer-source
targets. Source decisions bind captured facts and eligibility inputs, without
using stored level verdicts. An approved target requires source-grade evidence,
a reviewed role, a mapping grounded in a fingerprinted document and an explicitly
reviewed group with unchanged members and source fingerprints. A structured
grade matches the employer's configured field and normalized captured value;
this does not reconstruct the original board payload. Description grades retain
every quoted rung. Company vocabulary requires an independent vocabulary review;
generic title, salary and model-derived mapping bases are rejected. Mappings are
limited to their reviewed families and tracks. Management, commercial and explicit
leadership roles remain outside the initial study slice, including a director
classified into a product track. All reviewed grade alternatives map to a full
permissible band set. Multiple native rungs can support one coarse band, but
cross-band alternatives cannot become a single-band target. Exclusion versus
set preservation is an explicit study policy. Pending or incomplete reviews
produce no targets; admission alone does not pass grouping or promotion gates.

## Top picks

Top picks is the few open roles worth leaving a job for, chosen by the
person's own assistant ([0028](decisions/0028-an-assistant-chooses-the-top-picks.md)).
The conversation and the scheduled check are the assistant's: the engine
starts no assistant and calls no model for it
([0029](decisions/0029-model-conversations-happen-in-the-persons-assistant.md)).
`backend/tracker/picks/` holds everything code decides, an L4 service:
`background` (who the person is), `brief` (what they want), `rules` (the
checkable hard rules), `queue`, `runs`, `verdicts`, `health`, `setup` (where
setup stands, read from what is saved) and `mode` (on, off, opened, Remove).
Nothing in it commits; the operation or route around it owns the transaction.
The assistant reaches it through the `background`, `brief` and `picks`
operations (`tracker/agents/operations/`), the app through
`tracker/api/routers/picks.py` and the Radar's own list. Every operation whose
answer carries the background, the brief or a verdict declares the candidate
profile as its first data class, so keeping that category from assistants
refuses it as `category_disabled`; `picks.next` and `picks.samples` answer
postings only.

**Storage and ownership.** The picks tables are claimed by `user` in
`db/ownership.py` and written by their owners in `tracker/picks/`.
The authored tables are `candidate_document` (the file the
person gave, by name, type, size and SHA-256), `candidate_background` (each
reading of the person's background, the newest standing), `pick_brief` (one
row per version of the brief), `pick_run` (each run of the judge, written by
`runs.py` and by `verdicts.py`, which counts a run's verdicts on its row) and
`pick_verdict`. The append-only `pick_delivery` table records first handoffs
from `runs.py` ([0031](decisions/0031-top-picks-charges-for-delivery.md)).
A stored file's bytes are not in the database: they sit in the
data folder's `documents` directory under a name the engine makes, readable by
this account only and never parsed
([0030](decisions/0030-an-operation-may-read-a-file-the-person-names.md)). An
assistant reads them back in parts (`background.document_file`) while the person
shares `candidate` ([0085](decisions/0085-an-assistant-reads-the-cv-you-stored.md)).
The mode is the `top_picks` row of `app_settings` (`settings_store.py`): its
state (`never_set_up`, `on` or `off`), when it was last turned on, the
assistant that runs the check and when, the daily limit, when the person last
opened Top picks, and the revisions a removed brief and a dropped scope held,
which the next of each starts past. Every
write of the picks tables holds one advisory lock (`picks/lock.py`) from
before its first read until its commit, so a version number, the one active
brief and a run's queue are each decided by one writer; a write that also
changes the `top_picks` row takes the picks lock first.

**The brief.** One JSON document of named parts and a plain-text summary
(`picks/brief.py`). At most one row is `active`, which the judge reads, and
at most one `draft`, which setup writes until the person confirms it; a change
of the active brief is a new version, with who made it (`person` or
`routine`) and why, and the version it replaces is `superseded`. A revision is
never reused, Remove included, so a change stated against a replaced version
is refused rather than applied to the new one. The engine gives each rule,
pull, trade-off and proposed rule an id it never reuses, so a verdict's reason
keeps pointing at the item it rests on. A write that names its run is the
routine's: it may change the pulls, trade-offs, examples and proposed rules,
and any other part, the summary or activating a draft answers
`needs_the_person`.

**Hard rules.** A rule is checkable when one of six forms decides it (a base
floor, a total floor, places, work modes, a level floor, companies to avoid),
and judged otherwise. `picks/rules.py` turns each checkable form into a SQL
condition that is true or false, never NULL, and rules a posting out only on
a field it states: no pay band, no placed level, an unknown work mode or no
place keeps the posting for the judge, and `rules.unsettled` names it: in a
run, the posting carries the ids of those rules in `rules_to_read` (a sample
of `picks.samples` carries none), and the judge reads
its text against them as against a judged rule. The run's brief lists every
rule, each marked judged or checked. A pay floor reads the employer's stated
band on its basis (base or total), in the rule's currency and per year (a band
with no stored period counts as yearly only when only a year can hold it),
and only its top: a band with no top rules nothing out, and an estimate is
never read. A places rule with remote accepted keeps a posting that states no
work mode.

**The queue is a query.** Each run takes its own ranked slice
(`picks/queue.py`). The query starts
from the open roles in the top picks scope (`apply_job_filters` with the
scope's gate in place of `jobs.in_scope`: at a followed company not hidden from
the radar, not a role the person hid, one row per place set), and narrows it in three steps:
the newest posting the scope admits of each duplicate stack; no posting whose case is closed, because it or another
posting of its stack or place set has a verdict for its current text
(`content_hash`) that stands; and no posting a checkable rule rules out. A
newer brief takes a second look only where its change could turn the answer:
a pick the person has not saved, pursued or marked, a near miss of the last 14
days, and a pass as `not_better` on a posting first seen in the last 14 days.
What is left is ordered best fit first (`search/fit.fit_expr` against the
person's intent, newest listing first without one, a posting with no
embedding last); fit orders the work and drops nothing. Roles open before the
mode was turned on are in the queue like any other, and a role waits from its
first sighting or from that moment, whichever is later, so an old role does
not make the routine look late. When the routine has more work than its
remaining daily allowance and roles have waited a day, it reserves room for
older roles alongside the strongest matches. A trial, at the end of setup, takes every open
role the rules leave, judged or not, up to 30, and its verdicts are kept
apart. `queue.volume` reads the rules against the last 21 days of arrivals,
for the expected daily volume and the share each rule removes.

**The top picks scope** (`picks/scope.py`, decision
[0037](decisions/0037-top-picks-reads-its-own-scope.md)) holds the Board's
axes (roles of each kind, levels, unstated levels, places and their excepted
places, domains) and its own work modes, in `app_settings`
(`top_picks_scope`). Until top picks first writes (`brief.patch`,
`picks.begin`, `picks.scope.patch`) it reads as the Board's, live, through
`jobs.in_scope`; that first write stores a copy, and from then on the gate is
`job_scope_expr` over the scope's own values with the learned exclusions. A
scan can keep a posting either scope admits, and for sources that search by
place it asks for the places either scope names. The Board still projects
`jobs.in_scope` from its own saved filters. Fresh inventory matches can
also join Top picks on save or in the bounded inventory pass.
`not_collected` counts matching inventory postings still to admit. See
[0046](decisions/0046-collect-for-the-board-and-top-picks.md) for collection
and reading limits.
`picks.scope.patch` changes it by values added and removed, with a dry run and
the change that undoes it; `picks.preflight` compares it with the brief, the
followed companies and the open roles, and answers typed issues with counts.
The person changes it in the app through `PATCH /api/picks/scope`, the same
change on the same input less `run`: a stale `if_revision` answers 409
`picks-scope-moved` with the revision it holds now, and a refusal answers 422
`picks-scope-refused` with its `reason` (and the emptied `filters`). `GET
/api/picks/scope` answers the scope with the kinds of role and the places a
change can name: each track with the families the classifier files under it,
the metros, countries and regions, and the tracked cities of the Board and the
scope.

**Runs and verdicts.** `picks.begin` opens a run with its queue (each
posting's id and content hash) and the active brief's version, and answers
what the judge needs in one call: the brief, this month's picks, the person's
reactions since the last run and the first postings. `picks.next` hands out
a further batch, `picks.decide` records up to 50 verdicts and `picks.finish`
closes the run, `finished` or `stopped` with a note. Batch answers, including
first-batch replays, and new verdicts recheck the queue under the run's brief.
If the active brief changes, batch requests return `brief_changed` in the
error details. They record no handoffs, and the assistant can still close the
run as `stopped`. The bundled routine applies reactions after the last batch's
verdicts and before it closes the run.
The engine treats a run as abandoned after two hours and closes it when the
same assistant starts another. A closed run refuses batches, including a replay of the first
batch, and accepts no new writes. Routine runs share a limit for each local
day (1,000 by default, 1 to 5,000). The queue is ranked at begin, up to the
remaining allowance, and uses none of it. The engine records a handoff when
it commits an answer that first includes that posting in that run. The
engine's local calendar date sampled under the lock at the start of the
batch transaction owns the charge, even when the run began yesterday. A lost
reply can be retried, and repeated or overlapping pages reuse the same
handoff. Reissuing a posting in another run uses a new
slot, even if it is still unjudged. Closing a run leaves unused allowance
available. A trial uses its own run limit. Older runs without handoff
tracking count their whole queue on the local day they started and retain
verdict admission for that queue.

Begin and paging serialize under the picks lock. Paging checks the current
limit, including any reduction. Previously delivered entries keep their
charge and can be shown again while eligible. A page keeps its queue positions
and original ranks when it omits an entry for eligibility or capacity. Retry
the same cursor to check that window again. `counts.handed` describes the
first delivery and `counts.held_back` describes candidates beyond the run's
queue limit at begin. A verdict on an entry needs a recorded handoff for that
run. A verdict (`picks/verdicts.py`) is a `pick` (two to four reasons, never
`weaker` than the person's baseline), a `near_miss` (the one reason it failed) or a `pass`
(a code); a reason is plain text of at most 140 characters, its `opening` fact
apart from the `rest`, naming the brief item it rests on. Each verdict is
checked and saved in its own savepoint, so one refused item (`not_in_run`,
`posting_changed`, `brief_changed`, `already_judged`, `posting_ineligible`, or
out of form) leaves the batch's others saved. A posting is judged once per text, brief version and trial
(`uq_pick_verdict_case`); a verdict on a new case supersedes the one before.
`picks/health.py` reads the stored runs: `off`, `stopped_early` when the run
that ended last in the current enabled period stopped or was abandoned,
`never_ran`, and `late` when a role has waited over 36 hours and no run
finished in that time. Otherwise health is `healthy`.

**The mode and Remove.** Off pauses the checks. It closes open routine runs
as abandoned in the same transaction as the switch. New routine runs answer
`mode_off` while paused. Setup trials can still start and continue, and
saved verdicts stay. On needs an active brief (`brief_required`). The
assistant uses `picks.switch` to change the mode and daily limit. The app
uses `PUT /api/picks/mode`.
`DELETE /api/picks/setup`, the app's Remove, has no operation: under the picks
lock it deletes every file in the `documents` directory (backups keep their copies), every reading and
document row and every version of the brief; clears the reasons and notes of
past verdicts and runs, ending the verdicts that stand, since a reason quotes
the person's own facts; closes a run still open as abandoned; drops the stored
copy of the top picks scope, so the scope follows the Board again and a setup
after it copies the Board as it stands then, keeping the dropped revision as a
floor, as it does the brief's, so a change stated against the scope before a
Remove is refused rather than applied to that copy; deletes the receipts and the
Activity rows of the writes that saved something about the person, the
background, its documents, the brief and the scope (`receipts.forget` and
`activity.forget`, the one place each is deleted, so neither `command_receipts`
nor `agent_activity` is append only), since a receipt repeats the whole answer
and a change's row lists the values it wrote; drops what the person said in
passing for Top picks during first setup (`first_setup.forget_remarks`); and returns the mode to never set
up. What they told their assistants about themselves goes only with
`with_told`. Saved roles, hidden roles, postings, runs and verdict rows stay, as do
the Activity rows of every other operation. Files go before rows. A Remove
that fails after deleting the files leaves no CV on disk, only rows naming
files that are gone; one that fails while deleting them leaves the file it
could not delete and those it had not reached. Either way every row stays,
and another Remove retries what is left; until then the same bytes given again
write a missing file back under the id the readings name.

**What rings.** A pick that stands and the checks falling behind each ring one
notification and a desktop banner, from `notifications/top_picks.py`: the pick
in the `picks.decide` write that saved it (`routers/agent.py`, so a replay
rings nothing), the stall at each scan, when a run finishes and when the mode
is switched or removed. Neither repeats a reason or a run's note, so Remove
leaves the pick rows, which name only the posting; the stall row goes with the
mode. While the mode is on the daily digest is not written. The kinds and their
words are in [copy.md](copy.md).

**What the app reads.** `GET /api/jobs?top_picks=true` is the Radar's list
over the top picks scope, with one condition more: the role is a pick that
stands and no current hard rule rules it out. The scope is the one the judge
read (`picks/scope.row_gate` in place of `jobs.in_scope`, asked of the row and
of the peers that may represent its place set), so a pick the person's wider
net reached is listed where they read their picks, whatever the Board's filters
hide; a role their own narrowing of the scope puts outside it goes, as a role
the Board drops goes from the Board. Followed companies, hidden companies and
hidden roles stay shared. Every filter, the search, each sort and the paging work
as on the Radar; Newest orders by when the pick was made, and each row carries
`pick_reasons` and `picked_at`. Radar and Top picks send their Showing mode
to `GET /api/facets` with the same `status` and `dismissed_only` values as the
list, and the picks facets read the same scope as the list they describe. Top
picks offers only what that list contains. The unqualified facets
route counts open roles across the visible market. `GET /api/picks/state` answers the mode, its health,
what waits, the week's reads and passes, the last check, the daily limit,
whether a pick arrived since the person last opened Top picks (`unseen_pick`,
which `POST /api/picks/opened` resets), the routine assistant's connection
as its own files state it, and how far the setup conversation has come
(`setup`: the stages saved, the next one and those that wait for roles, read
through the same reader as the assistant's `picks.status`, and when an assistant
last called a `picks.*` operation), and the run open now as it reads (`reading`:
the roles it was handed and how many it has judged, null with no run open). `GET /api/picks/passed` lists the last seven days'
near misses, passes by code and what the rules ruled out before any reading.
The hidden picks are `GET /api/jobs?top_picks=true&dismissed_only=true&status=`,
newest mark first: `status` defaults to `open`, and the empty value keeps the
hidden picks whose postings have closed, as the Radar's own Hidden does. Each of those rows also
carries the reason the person gave (`dismiss_reason`, `dismiss_reason_text`).
Hiding is the Board's own dismissal (`PUT /api/jobs/{job_id}/feedback`), which keeps a
reason code and up to 200 characters of the person's words
(`job_feedback.reason_text`) for the assistant to read back; clearing it puts
a pick back on both screens. These routes are the app's, `GET` and `PATCH
/api/picks/scope` among them: the agent switches do not gate them and Activity
lists nothing for them.

## API contract

**Routers** live in `backend/tracker/api/routers/`; `app.py` only composes them
(`backend/tests/test_api_composition.py`). A router is transport and wire shape;
a read several surfaces share lives in its domain module (job visibility, filters
and sort in `backend/tracker/db/queries/jobs.py`, where pay compares as US dollars
a year ([decision 0065](decisions/0065-pay-in-a-list-compares-as-dollars-a-year.md)),
Best match in `backend/tracker/search/best_match.py`). A serializer lives in the router that
sends it, or in `backend/tracker/api/serializers/` when more than one router sends
that shape.

**Transactions.** Each request gets one session. A route that waits on the
outside (a careers site, a model server, a cloud provider) reads what it needs,
ends the read with `end_read` (`backend/tracker/api/deps.py`), and writes after
the answer, so no pooled connection sits in a transaction while the outside
answers (`backend/tests/test_api_outbound_transactions.py`).

**Response models.** Every JSON route declares a Pydantic `response_model`
(`backend/tracker/api/schemas/`), except the `NON_JSON_ROUTES` named in
`backend/tests/test_api_route_table.py`. Shapes the code builds (`Built`,
`backend/tracker/api/schemas/base.py`) forbid unknown keys; a shape read back
from JSONB (`Stored`) keeps the keys it does not name. The person's calculator
offer is a `pursuit_offers` row with no application, read through
`PursuitOffer` and validated as `StoredOffer`; the private valuations
(`StoredValuation`) are read back from `app_settings`. Both stay `Built`: a
stored value with a key the shape does not name reads as nothing, never as
figures half understood ([decision 0003](decisions/0003-offer-in-local-database.md);
the offer's store is [decision 0052](decisions/0052-an-offer-belongs-to-its-application.md),
its figures [pay.md](pay.md)).

**Generated types.** `python -m scripts.export_openapi` writes
`dashboard/openapi.json`; `npm run gen:api` writes `dashboard/src/api.gen.ts`.
Commit both; CI diffs them (`.github/workflows/contract-drift.yml`). Never edit
the generated file or hand-write a response type.

**Errors and text.** API errors are codes, and every API string field declares
its text class: both are in [copy.md](copy.md).

**Agent operations.** `/api/agent/v1/` serves the `roleband` client
(`backend/tracker/cli/`), one explicit route per operation
(`backend/tracker/api/routers/agent.py`). Each operation is a descriptor in
`backend/tracker/agents/operations/`: its typed input and result, its engine
and client effects, data classes, tool tiers and idempotency, registered once
in `catalog.py`. Every answer, a failure included, is one envelope whose error
code maps to an HTTP status and a process exit status in `outcomes.py`. The
agent switches in Settings admit them: a read needs `enabled`, a write also
`allow_writes`, and with `enabled` off every operation is refused, whatever
else the row holds. Beside the switches, `agent_access.categories` holds the
person's choice per data category: `any_model`, `local_only` or `not_shared`
([decision 0017](decisions/0017-agent-access-open-by-default.md)). A category
with no choice is shared, and a row the engine cannot read is everything off;
the Settings switches keep the stored choices when they save. Every caller of
these operations is outside the engine, so only `any_model` shares a category
(`policy.shared`). A category that is not shared is absent, not masked: an
operation whose first declared data class is not shared is refused as
`category_disabled` (exit 4, HTTP 403, `details.setting` naming the choice),
and `capabilities` shows it unavailable for that reason. An operation that
declares `every_class_required` is refused, and shown unavailable, the same way
while any class it declares is not shared, because each class is in every
answer it gives (`pursuits.documents`, `pursuits.document_file`,
`pursuits.sent_posting`); one that
declares `required_classes` is, while any of that many leading classes is not
shared (`offer.compare` and `offer.notes.patch` need the offer and the pursuit,
not the posting or the estimate). Otherwise an
operation leaves out the part of its answer from any other class it declares: its keys are
absent, never null, and optional in the result schema (a search column leaves
`columns` and every row). It refuses an input that selects by that part, and
lists in `meta.data_classes` the classes it declares that are shared: those
its answer may draw on, not a trace of what one call used. A class that only
orders an answer counts the same way: queryless best match blends the profile
statement and the saved, pursued and dismissed roles into the person's intent,
each only while its class is shared, and without pursuits search lists the
roles the person dismissed like any other; without market statistics its base
pay bounds and pay sort read only the range a posting states, never the
estimate a row falls back to. Beside the categories, `agent_access.groups`
holds the person's choice per action group, `on` or `off`. Every write
declares the one group it belongs to (`OperationDescriptor.action_group`; a
read declares none), and a write whose group is off is refused as
`writes_disabled` with `details.setting` naming that group's choice. A group
with no choice is on, and with `allow_writes` off every group is off. The
Settings route answers every category and group with a missing choice filled
in as open, and a group as off while the connection is on and `allow_writes`
off. A Settings save of the two switches keeps the stored choices, those the
engine cannot read as they are, so the row still reads as everything off.
The dialog for all apps saves just the named choices under the same row lock
as the master switch. It uses the current connection state. Turning on a group from a
read-only connection grants the named groups and starts the others off.
Under `agent_access.apps.<app>` each app (`claude-code`, `codex`, and `other`
for every caller that names neither) holds its own choices: per category
`shared` or `not_shared`, per group `on` or `off`
([decision 0033](decisions/0033-each-assistant-app-gets-its-own-access.md)).
They only narrow: `AgentAccessConfig.for_app` turns a category the app holds
back into `not_shared` and a group it turns off into `off`, and the engine
narrows the row to the host the call names (`agent_hosts.caller`) once per
request, before it admits the operation. The Settings route lists each app's
own choices filled in as open, and `PATCH /api/intelligence/agents/apps/{app}`
saves the named ones under the same lock.
A keyed write's receipt keeps the whole result; its
answer, fresh or replayed, leaves the part out. Every operation but the
handshake declares at least one data class.
A class covers what its part reveals, not where the part is stored. Public
postings are the postings themselves, their fields, and the vocabulary and
counts that page through them. Market statistics are figures read across
postings or from outside data: estimates, pay ladders and offer rules, a
company's facts and share price, its open roles and their places, and the
Insights. Pursuits and notes are the person's saves, pursuits, notes,
dismissals and due steps, and any count of them, such as the overview's saved
roles. A class that decides whether a posting is found counts too: a saved or
pursued posting at a hidden company is found only while pursuits are shared,
so `opportunities.history` and `opportunities.reality` declare them. The radar's
scope (the companies followed or hidden, the person's places) bounds every
answer and is no category of its own: `companies.list` lists the followed
companies, so `companies.get` marking one `unfollowed` and the compensation
figures marking a country `yours` say nothing the scope does not.
`backend/tests/test_agent_categories.py` refuses every operation whose first
class is off, and names for each later class the test that shows its part left
out; a class declared without one fails it.
`workspace_identity` holds the workspace's durable id, which these answers
carry; it outlives engine restarts and updates, unlike the engine session id.
A write route takes a JSON body and runs through
`OperationContext.write` (`backend/tracker/api/agent_operations.py`). For a
keyed write, the caller sends an idempotency key header. The key is
serialized and its receipt (`command_receipts`, `tracker/agents/receipts.py`)
looked up before anything else, so an identical retry replays the committed
result and another request under the key is `idempotency_conflict`; only a
new execution checks the revision the caller read (`revision_conflict`), and
the write, its event and the receipt commit together. A natural-key write
commits its domain change and event together and checks its own durable
identity on every call. `pursuits.revision`
counts every write of a pursuit, the dashboard's included; the mapper advances
it. The actor of an agent write comes from its principal, never its input.
The principal is the app an active credential names, or `agent` for a call
without one (`tracker/agents/credentials.py`,
[0048](decisions/0048-each-assistant-app-holds-a-credential.md)); an app's
lookup also replays the `agent` receipt its own write left under the key
without a credential, found through that write's change row.
Duplicate verdict retries and receipt reads check whether both postings of
each pair are still visible. An unavailable pair answers `not_found` and
counts as refused in the reply. The stored verdict and receipt stay intact.
Every operation that answers, and every policy refusal, is listed in
`agent_activity` (`tracker/agents/activity.py`), which Settings › AI › Activity
reads through `GET /api/agent-activity`, newest first, 50 to a page, with a
keyset cursor over `(occurred_at, id)`, and one entry by its id
(`GET /api/agent-activity/{entry_id}`) for a link to an entry on an older page. A change is listed inside the write's
own transaction, beside its receipt, with the before and after of each field it
touched, read under the same lock as the write; a write that rolls back lists
nothing, and a replay lists nothing again. A read is listed on a session of its
own after it answers, and a read that cannot be listed answers `internal_error`
instead of its data, so nothing is read unlisted. A refusal
(`access_disabled`, `writes_disabled`, `category_disabled`) is listed the same
way, best effort, since it read nothing. An entry stores codes and facts
(`subject.topic` and its fields) that the dashboard words, and an English
`summary` for a topic it does not know; it lists the data categories the
answer could draw on, never the data itself. What a row says is never
changed. A removal of the person's own text deletes the rows that hold it and
the receipts that repeat it, so the screen does not outlive what it describes
(`tracker/agents/forgetting.py`). Removing the top picks setup takes the rows and
receipts of the writes that saved the person's own facts; removing an offer,
those of its notes writes. Deleting a step takes its step rows (by
`subject.step_id`, or, in a row that names no step, by any wording its edits
show the step had, so another step with the same words loses such a row too)
and the patch rows that wrote one of those wordings as the next action;
clearing the notes, the patch rows that changed them. Since every step, patch
and save answers with the whole application, those removals, and deleting an
interview round, take all of that role's application receipts, the proposal
receipts too for a round. A row such a removal keeps that names no role was
found through one of those receipts, so the removal first writes the role into
its subject, and the next removal on the role still finds it. A removal on one
role takes that role's records only, and every other row stays.
The client reads its bundled index, `backend/tracker/cli/operations.json`
(`scripts.export_agent_operations`), for help and offline answers.
Every other command is generated from that index (`backend/tracker/cli/commands.py`),
with no code per operation: an operation's dotted id is its words
(`opportunities.search` is `roleband opportunities search`), a field its route
takes in the path is a positional argument, every other scalar or list field is
a flag (except a sent file's fields, below), and `--input @FILE|-` gives the input as one JSON object (a nested
field, an explicit null), in UTF-8 with or without a byte order mark, or in UTF-16 behind
its mark, as Windows PowerShell 5.1's Out-File saves by default. Arguments and flags add the fields that object leaves
out; a field given both ways is refused, never resolved by precedence. A call
without `--input` whose standard input already holds data is refused too, since
that data would otherwise be dropped; the check reads only what is there without
waiting (`select` on macOS and Linux, `PeekNamedPipe` on Windows), so an empty,
closed or unwritten standard input runs as given. An operation whose answer is a
document (`context.export`, `pursuits.document_file` and `background.document_file`,
the `file_write` client effect) takes `--output FILE`:
the client reads every part, checks the whole against the manifest's hash and
writes it at once, readable by its owner only, never over a file already there
unless `--overwrite` says so (`backend/tracker/cli/output.py`). An operation that
sends a file (`background.add_document`, the `file_read` client effect) takes
`--file PATH` in place of flags for `filename` and `content_base64`: the client
reads one regular, non-empty file of at most 10 MiB, opening it without waiting
so a named pipe is refused at once, and refuses a second `--file` or a `--file`
whose fields `--input` also gives; `--input` may carry both fields itself.
The index carries each operation's route, and the
export refuses an operation without one. Help builds from the index alone,
without the engine's models or an HTTP library.
`opportunities.search` (`backend/tracker/agents/operations/search.py`) runs the
Board's query with its filters and sorts. A filter value is strict: one that
matches no accepted spelling (`agents/operations/vocabulary.py`, listed by
`vocabulary.list`) fails the search with the lookup to run, never an empty page.
Its rows are a column table sized to the tool tier's budget; under a location
filter a row names first a place the filter matched. A page whose rows
outgrow it stops early with a `page_shortened` warning, and an offset cursor
bound to the request and the workspace (`agents/operations/cursor.py`) continues it.
`roleband connect [claude-code|codex] --print|--apply` (`backend/tracker/cli/connect.py`)
writes what a host needs to run the command without a prompt per call: for
Claude Code the sandbox exclusion `roleband *` and the rule `Bash(roleband *)`,
and on Windows `PowerShell(roleband *)` for its PowerShell tool,
for Codex `network_access` in workspace-write mode. It merges into the person's
file, keeps a backup, changes nothing on a second run, puts the command's folder on
`PATH` in the person's shell profile where it is missing, and installs the skills
in `backend/tracker/cli/skills/` file by file, never over a file the person
edited. Any other host is refused as `unsupported_host`. How the host is found
when none is named, and how the skills are kept current, is in
[cli.md](cli.md#connecting-an-agent).
`roleband tools export --dialect openai|anthropic [--tier small|standard|full]`
(`backend/tracker/cli/tools.py`) gives someone who builds their own agent one
tool per operation, in the OpenAI-compatible or Anthropic format. The tools come
from the builder the engine's runner uses (`backend/tracker/agents/tool_definitions.py`),
applied to the input schemas of the bundled index, so the client loads no engine
model. Like `capabilities`, it asks the engine which operations are available and
exports only those, so a write appears only while changes are allowed and a
category that is not shared takes its operations with it; `not_exported` names
the rest with their reason. `--offline` exports every bundled operation of the tier
with availability unknown. The connection's own operations (`status`,
`capabilities`, `describe`) are not tools. Beside the tools, the document maps each
tool name to its operation and command words, since a tool name cannot be read
back as an id: a call's arguments are that command's `--input`. `--output FILE`
writes the document atomically, refuses to replace a file or follow a link unless
`--overwrite` is given (a folder without hard links cannot place a new file
atomically, so there only `--overwrite` writes), and reports its path, size and SHA-256. The export grants
nothing: the switches still decide each call.

Discovery answers fit the standard tier's capability index budget, 1,500
tokens, and the default index 1,475, which leaves room for operations to come
(`tests/test_agent_operations.py`, `tests/test_cli.py`), because every session
reads them and a small model carries them on every turn. By default
`capabilities` lists each resource's one-line summary (`RESOURCES` in
`catalog.py`) with the ids of its operations; `operations_by_effect` lists,
under each effect beyond reading, the ids that have it, and
`unavailable_by_reason`, under each reason, the ids the switches turn off
(null offline, where it is unknown). Each effect and reason is named once, so
an operation adds only its id: a write adds it under `state_write` too, and
under `writes_disabled` while changes are off. Neither reuses `effects` or
`unavailable`, which a client of this contract reads by operation id: such a
client finds the key missing, and says availability is unknown, rather than
reading an effect or a reason as an id. The client reads `unavailable` from
an engine that still answers it. `describe` gives how to call one: its
summary, its input schema without generated titles, and no output schema.
Each names its `view` `full` in `continue_with`
(`backend/tracker/agents/operations/index.py`, shared with the client's
offline answers).

A read takes its input from the path and query; one that takes a document
(`recipes.validate`) takes it as a POST body, one JSON object.
An answer that can grow past the caller's tool tier (the detail view of
`opportunities.get`) is a typed excerpt marked `truncated`, never cut JSON.
Its `continue_with` names the calls that read the rest (the description from
a character on, the notes whole), so following them reads everything; the
summary view's `continue_with` names the detail read the same way. `describe`
of a partial id, such as a resource's name, lists the operations it starts.
A list cursor (`pursuits.list`) resumes after its last row in the current
order, with no snapshot; a whole list is read from the first page.
The radar, posting, history and pursuit reads reuse the dashboard's query
owners, and `backend/tests/test_agent_reads.py` holds each to the rows and
routes that own the same answer. The pursuit writes are `pursuits.save` (PUT)
and `pursuits.patch` (PATCH), which
write through `upsert_pursuit` as the agent, and their event records
`via: agent_api`; `recipes.draft.save` appends a draft revision and never
activates. A pursuit is addressed by its opportunity's id, and a pursuit
record (the pursuit operations' answers, and the pursuit in `opportunities.get`
and `context.export`) names it as `opportunity_id`, with no row id beside it
that a command could be given instead. A patch states the revision it read
(`if_revision`, 0 for a role with no pursuit yet); a revision above 0 for a
role with no pursuit is `not_found` with the revision 0, never a conflict
that reading again cannot resolve; it points to `pursuits.list` for the ids
and never suggests creating one, since the likely cause is a wrong id. It
reads its fields by presence: null clears the notes, a field left out is
untouched, and a null stage or priority is an input error. Its `next_action`
and `next_action_due` change the soonest open next step, add one when there is
none, and null words tick it done. A save may state the revision; without
one it is last-writer-wins on priority. `receipts.get` reads a write's receipt
back by operation and key, in this workspace and for the caller's principal;
it is a read, so it answers with writes off.
A pursuit's next steps are rows of `pursuit_steps`, listed soonest first in
`steps` by `pursuits.get`, `applications.board` and `applications.calendar`
([0025](decisions/0025-several-next-steps-per-role.md)). `steps.add`,
`steps.edit`, `steps.done` and `steps.undo` (`agents/operations/steps.py`)
write through `tracker/agents/pursuits.py` against the pursuit's revision and
answer the pursuit as `pursuits.get` does; a ticked step stays in the history
and `steps.undo` opens it again. No operation deletes a step. The server keeps
`pursuits.next_action` and `next_action_due` as the soonest open step in the
same transaction as every step write.
`backend/tests/test_agent_pursuit_and_draft_writes.py` holds each write to
the rows it changes.
A pursuit's interview rounds are rows of `pursuit_interviews` in a sequence
(`position`, 1 for the first), which a new date never changes; a round's date
is optional, and one with none is on no day of any calendar read
([0051](decisions/0051-interview-rounds-are-a-sequence.md)). `pursuits.get`
and `applications.board` name the soonest dated round to come
(`next_interview`), the round awaiting its outcome, and the first round with
no date yet (`unscheduled_round`), each with its position and its
`calendar_uid`, the UID of its calendar file. A round keeps the keys of the
preparation ticked for it (`prepared`); the checklist itself is built by the
dashboard from the role's page. Rounds are written from the dashboard alone
(`/api/jobs/{job_id}/pursuit/interviews`); `backend/tests/test_interview_rounds_db.py`
holds the sequence, the optional date and the preparation.
A change to the rounds that someone else noticed waits as a proposal
(`pursuit_proposals`) until the person accepts or dismisses it on the role's
page (`/api/jobs/{job_id}/pursuit/proposals/{id}/accept`, `.../dismiss`): a
new round, a new date or a cancellation, from a recruiter's mail the person's
assistant read (`pursuits.propose`, naming the message) or from an invite in a
connected calendar. Accepting writes the round as the person's own change and
tells it in History with the proposal's source; it names the fields the person
was shown, and a proposal the calendar changed since is refused; no proposal moves a stage, and
the same proposal is made once whatever its answer: an invite is one
proposal, and a message is one per round it names (a new round by its name,
spacing and case aside; a new date or a cancellation by the round it
changes), and an
invite cancelled, moved into the past or naming another role before the
answer withdraws its proposal; an invite is one round, so accepting one that
another round follows already withdraws it (`tracker/agents/proposals.py`). Connected calendars (`calendar_accounts`)
follow the rounds both ways under one set of rules, whatever the provider
(`tracker/agents/calendar_sync.py`): each round's event is linked per account
(`calendar_event_links`) with the state both sides last agreed on, the
calendar leads for a linked event, and RoleBand writes its dated, live rounds
by their `calendar_uid`, recording each write on its link before sending it so
a lost answer never reads as the calendar's change
([0057](decisions/0057-an-interview-follows-the-persons-calendar.md)).
`backend/tests/test_calendar_proposals_db.py` and
`backend/tests/test_calendar_sync_db.py` hold both, the second against a
stand-in calendar.
A step may carry a kind: `tailor_cv` is the step the engine adds the first
time a role reaches Researching or Networking, once per role
(`pursuits.cv_step_added_at`, also set by a first move to Applied or later, so
a role applied to first never gets it; the Undo of the move that set it clears
it, unless the person has made the step theirs,
[0080](decisions/0080-an-undo-takes-back-a-whole-move.md)), while the view choice `pipeline.tailor-cv-step`
is on and the role holds no CV the person chose or sent. Where a draft waits for
their review by then, the step it adds is `review_cv`, to review it. `_write_pursuit`
adds the step with the stage move, and ticks it when the role reaches Applied or
later; rewording it clears the kind ([0034](decisions/0034-a-role-keeps-the-cv-sent-with-it.md)).
A role keeps a CV and a cover letter (`tracker/agents/role_documents.py`):
`pursuit_documents` rows of kind `cv` or `letter`, each file in the data
folder's `role-documents` directory. A row with no `submission_id` that does not
wait for review (`awaiting_review`) is the role's draft of its kind, at most one
each; the person's dashboard adds one
(`POST /api/jobs/{job_id}/pursuit/documents`), puts another in its place
(`replaces`, the old file deleted once the new row commits), reads and
discards it (`.../documents/{id}`, the file deleted once the discard commits).
A file no row names, which a stop between such a commit and its delete leaves,
is moved into the folder's `unnamed` subfolder when the engine starts if it is
over an hour old, and deleted after 30 days there
(`role_documents.sweep_unnamed`); a held file a row names again, after a
restore is put back or a write commits late, returns at the next start or the
first read of it. Only names the engine makes are read. Each row names the reading of the
person's background that stood when it was kept (`background_version`, null
when none did), and keeps it when sent. An assistant reads the drafts, the
sends and that evidence (`pursuits.documents`) and a file's bytes in parts
(`pursuits.document_file`) while the person shares both `private_pursuit` and
`candidate` ([0053](decisions/0053-an-assistant-reads-what-a-role-sent.md)). The one
operation that writes one, `pursuits.draft_cv`, puts a CV the assistant made on
the role with `awaiting_review` set: it stands beside the draft to send, at most
one, is refused for a role outside the pipeline, is never sent, and becomes
that draft only when the person chooses it
(`PUT .../documents/{id}/choice`, `DELETE` to take it back). The choice deletes the
draft it takes the place of, so it names the one the person saw there
(`replaces`), and a role holding another refuses it (`document-held`). A tick of
the review step on the board chooses the draft its card named (`cv_to_review`,
`choose_draft`), and one that no longer waits refuses it.
`chosen_at` is the moment of the choice and of the step it ticked, so opening
that step again takes back that choice alone
([0074](decisions/0074-an-assistants-cv-waits-for-the-person.md)). What the
assistant noted while it made that CV is one `pursuit_cv_notes` row per pursuit
(`tracker/agents/cv_notes.py`): the open questions, the points the posting asks with
the CV's lines, and the scores. `pursuits.save_cv_notes`
replaces it whole against the revision read, and refuses quotes that are not in the
posting's text or in the draft it names, whose words `tracker/agents/document_text.py`
reads for that alone. `document_id` goes null when another draft takes the place of
that one (`about_draft` stays), so its score is never read as the new draft's
([0076](decisions/0076-an-assistant-leaves-notes-on-a-cv.md)).

**What the person told their assistants.** `told_entries` (`tracker/agents/told.py`)
keeps each thing the person said about themselves, once, for every role: their words,
a topic, the question, the day and the role it came up on. `superseded_by` names the
entry that corrected one, `hidden_at` is set when an assistant was told to forget it,
and the entries nothing replaced lead. Words are compared without case, spaces or a
final stop, so two apps never keep one answer twice, and every write holds one
advisory lock from before its first read. `pursuits.cv_notes` hands over what was said
for this role and its reposts (`told`) and for others (`told_before`, 8,000 bytes at
most, `told_before_left_out` for the rest): pinned first, then closest to the posting
by `tracker/agents/word_match.py`, then newest. The `told` lines of
`pursuits.save_cv_notes` are added here and never taken away; the column of that name
on `pursuit_cv_notes` keeps the lines from before and is read by nothing. `told.list`
searches these entries with the person's notes on roles, comments, interview notes,
dismissal reasons and active brief (`told_search.py`); `told.save` and `told.forget`
change them and answer no word of them. Settings › AI reads and changes them through
`/api/told`, where deleting an entry also takes the same line out of that old column
([0088](decisions/0088-what-you-tell-an-assistant-is-kept-for-every-role.md)).

**The CV step and what was sent.** A role's one CV
step has the kind `tailor_cv`, or `review_cv` while such a draft waits; keeping
or choosing a CV ticks it. Each application sent is a
`pursuit_submissions` row: the person's own move that applies (from Saved,
Researching or Networking to Applied or later), or Mark as sent in the reader
(`POST .../submissions`), moves every draft to send onto a new submission, where it
never changes; a copy that was sent is refused replace and discard
(`document-sent`). The submission keeps the posting as it read at `sent_at`, the
moment the send was recorded (`posting_title`, `posting_text`, `posting_sections`),
since a later scan writes the employer's edits over the job's. Only `submit_drafts`
writes it, for both ways of sending. The lists say what was kept (`posting`: `kept`, `no_text` where only the
title was known, `not_kept` for a send recorded with none, which is never answered
with the posting as it reads now), and the words are read alone
(`GET .../submissions/{id}/posting`, and `pursuits.sent_posting` for an assistant
while the person shares both `private_pursuit` and `public_posting`). That operation
answers the role's first send unless one is named, since a letter marked as sent later
keeps the words of its own day, and lists the others (`other_submissions`); sections
with no room beside the text are left out and counted (`omitted_sections`)
([0087](decisions/0087-a-send-keeps-the-posting-as-it-read.md)). Taking a send
back (`DELETE .../submissions/{id}`) returns its copies to drafts, and the kept
posting goes with the submission. An assistant's move, a later move, a return from an
ending, or a draft kept after applying sends nothing
([0047](decisions/0047-a-role-keeps-every-cv-and-letter-it-sent.md)).
Every change to a document is a `pursuit_events` row whose `detail.documents`
names each kind, what was done (`added`, `replaced`, `sent`, `unsent`,
`discarded`; `drafted`, `chosen`, `unchosen` for an assistant's CV) and the
file's name, so History tells it: kept with the role,
replaced, sent by the person or by their move that applies (on the move's own
event), the send taken back, discarded. An event from before letters were
kept tells one CV change as `detail.cv` and reads the same way. Reading or
downloading a file, or sending with nothing to send, records nothing;
`backend/tests/test_tailor_cv_step_db.py`, `test_role_documents_db.py` and
`test_cv_draft_review_db.py` hold them, and `test_sent_posting_db.py` the kept posting.
The role's page saves the notes over the text it started from (`notes_was`):
notes written elsewhere meanwhile are refused with `notes-moved`, and the page
merges the two and saves again. The person's saves from the page fold into
writing sessions in History, and each session's last text is an earlier
version the page can put back
([0026](decisions/0026-notes-saved-over-what-they-started-from.md));
`backend/tests/test_pursuit_notes_db.py` holds both.
How the person arranges the screens (the Workspace's blocks per stage, the
Pipeline's columns, crossings dismissed, folded sections, the Insights view,
each screen's filters) is kept in `app_settings`, one row per view choice, not
in the browser ([0027](decisions/0027-view-choices-in-local-database.md));
`backend/tests/test_view_choices.py` holds it. A change that builds on the saved
value (a column hidden, an order moved in) goes through `changeViewChoice`
(`dashboard/src/hooks/viewChoices.ts`): while the saved choices are unread it
shows on the page and is made to the saved value once a read answers, so
defaults never replace what the person saved. A screen's filters are saved
only under a key the server lists (`FILTER_KEYS`); the list is shared with the
dashboard in `backend/tests/fixtures/filter_memory_keys.json`, so a screen that
remembers its filters adds its key there and on the server in one change
(`dashboard/src/routing/pipelineViews.test.ts` holds the dashboard's half).
Insights' funnel (`GET /api/applications/funnel`) and the Pipeline's weekly
review (`GET /api/applications/week`) count from one record per application,
built in `tracker/agents/pipeline_record.py` from its `pursuit_events` stage
changes and its star: the stages it reached, as its own page lists them in
`stages_reached`, how long each stay lasted, and where it ended. A stay counts
in the week it began; the week's due list keeps a round as the board's next
one does ([0054](decisions/0054-an-application-is-counted-by-its-record.md));
`backend/tests/test_pipeline_record_db.py` holds both reads to the same history.
A role leaves the pipeline at any stage with nothing deleted: its star goes and
its pursuit returns to Considering, so the board's rule (`shown_on_board`)
leaves it out of every pipeline read; saving it again brings it back at
Considering, and the removal's Undo restores the stage it left and its star
([0062](decisions/0062-a-role-leaves-the-pipeline-and-keeps-its-record.md)).
A stage move keeps all it did on its own event (`detail.did`: the star, the send,
the step it ticked or added, the round, the reminders it retracted), and its Undo
(`POST /api/jobs/{job_id}/pursuit/moves/{move_id}/undo`, `undo_move`) takes back
the whole of it in one transaction or refuses and changes nothing. The `undone`
event names what it undoes, and every reader of the record leaves both out
(`db.models.undone`), so the role reads as if the move never happened; History
lists both. A pursuit only that move made is deleted with it when nothing else
hangs from it, so a role never pursued has none
([0080](decisions/0080-an-undo-takes-back-a-whole-move.md)).
`backend/tests/test_move_undo_db.py` holds it.
How long a company has been silent is one derived time, the last contact
(`db/queries/contact.last_contact`), read by the board as `last_contact_at` and by
the quiet reminder. A write to a pursuit, its comments or its rounds reconciles the
reminders in its own transaction; the calendar's pass, which writes several roles
in one, does so once after the last, because the reminders' lock is always taken
after a role's
([0069](decisions/0069-gone-quiet-is-the-companys-silence.md)).
A role's `pursuit_events` read in the order they were committed. Every writer
inserts under the role's write lock (`lock_role_writes`), and `created_at` is the
moment of the insert (`clock_timestamp()`, not the transaction's start, which a
write that began before another's commit would carry back past it), so the
stamps follow the commits and the events of one write keep their write order,
unless the system clock moves backwards. A read of one role's events orders by
`id`, assigned at the same insert, which stays right then: the record's stays,
the board's last change, the stage a card last entered, the removal an Undo
reads, a notes writing session. A stay whose stamps run backwards is left out of
the funnel's time in stage. The History list, which also holds comments, sorts by
time and breaks a tie by `id`; a comment is stamped at its insert too, so it
lists above the events written before it, the pursuit's creation its first
comment brings included. `backend/tests/test_pursuit_event_order_db.py` holds
these rules ([0063](decisions/0063-a-roles-history-reads-in-commit-order.md)).
The company reads (`companies.list`, `companies.get`, `companies.facts.list`,
`companies.prices.get`, `agents/operations/companies.py`) and the posting
relations (`opportunities.similar`, `opportunities.duplicates`,
`opportunities.reality`, `agents/operations/relations.py`) call the services
the Companies screen and the posting screen read (`tracker/profiles/read.py`,
`tracker/lineage/decks.py`, `db/queries/jobs.standing_facts`), so the two
cannot drift; `backend/tests/test_agent_company_reads.py` and
`test_agent_relation_reads.py` hold each to its route. A company the person hid,
or a posting at one they neither saved nor pursued, is `not_found`, where the
screen opens it. A fact names its basis (official, estimated, dataset, seed,
inferred, human or plugin) from `profiles/sources.py`. Duplicates, twins and
place sets come back as decks: each posting stays its own member, never merged,
and a deck names no posting an agent could not read by id.
The postings an answer names are search rows sized to the tier; those left
over are one `opportunities.get_many` call in `continue_with`. `get_many` reads
up to 100 ids and refuses more rather than cutting the list; when some ids
name nothing it answers the rest with `partial_result` (exit 9), the found rows
in `data` and the missing ids in `data.not_found`.
Their rows are search's columns less those of a category the person does not
share (`search.shared_columns`), and without their pursuits a save or a pursuit
opens no posting at a hidden company.

`changes.list` (`backend/tracker/agents/operations/changes.py`) reads what changed
after a position, in commit order: openings, closings, reopenings and reposts
from `job_lifecycle_events`, stated-pay changes from its `disclosed_base`
detail, source health from `scrape_source_runs`, a plugin job's health from
`plugin_run_ends` (one row per plugin run closed since the table exists,
inserted by the transaction that closes it), and next steps falling due from
`pursuit_steps.due` and the `pursuit_events` that scheduled or reactivated
them, one event per open step. Each event says whether it is recorded or derived
at the read (a repost label, a health move, a due time). The records carry the
inserting transaction (`change_xact`, `xid8`, and `change_cluster`), and a read
stops below the oldest transaction of the database still running, so a row that
commits late is read later, never passed over
([0020](decisions/0020-changes-feed-commit-order.md)). `next_since` is the
position after a page, bound to the workspace, the principal, the kinds and the
cluster; one that cannot continue is refused as `invalid_input` with the call to
start again, never reset. Pursuit due times are the `private_pursuit` category
and the rest `public_posting`: while a category is not shared its kinds are left
out of the feed, and asking for one by name is refused as `category_disabled`.

The Insights reads (`insights.*`, `backend/tracker/agents/operations/insights.py`)
answer from the dashboard's own route functions: the agent route calls the
statistics or skills route with the operation's filters and reads its answer
through a shape that mirrors the route's response field for field, so no
statistic has a second implementation. Each answer carries its `coverage`
beside the figures: the population, the scope (side, disciplines, and the
companies and places it was narrowed to), the window, the history depth and
when the radar last read those companies. Its long lists stop at the
tier's budget with a `page` whose `continue_with` reads on, never cut.
`backend/tests/test_agent_insights.py` holds each operation to its route.

`offer.get` (the offer, [0019](decisions/0019-assistants-read-the-offer.md)),
`applications.board` and `applications.calendar` (the pursuits) call the stores
their dashboard routes call and answer the same fields, paged to the tool tier's
budget. `doctor` turns `GET /api/status` into checks and lists the settings that
differ from their defaults; every string passes a redactor first, so a secret, a
credential in a URL and a path outside the data folder never reach the caller.
At the full tier a value too long for the budget is cut after redaction to the
length that lets every setting fit, ending with a marker that gives its whole
length, and is named in `settings_shortened`.
`context.export` reads one opportunity's posting, pay evidence, company facts
(with market statistics) and, when pursuits are shared, its pursuit in one
repeatable-read snapshot, and answers them as
canonical JSON text with a SHA-256 per component and for the whole packet: the
same inputs give the same bytes. Values that move without the content moving
(last seen, an estimate's run time) are in the manifest's source timestamps, not
the packet. A packet past the tier's budget comes in parts that join to it; each
continuation names the packet's hash, and a part of a packet that changed since
is refused as `revision_conflict`. A company fact's observation time is in the
manifest, not the packet.
`backend/tests/test_agent_offer_export_reads.py` holds each read to its route.
`offer.compare` answers one application's offer through the Pipeline's
comparison, whole and unpaged, with a ref for each figure; `offer.notes.patch`
writes its notes ([0056](decisions/0056-an-assistant-drafts-offer-notes.md),
held by `backend/tests/test_agent_offer_workbench_db.py`).

**Trust boundary.** Mac and ordinary source mode use loopback access control.
`LoopbackBoundary` (`backend/tracker/api/boundary.py`, outermost) refuses a Host
that does not name this machine and an unsafe request from a foreign origin or
with a form-style body. No GET commits.
`backend/tests/test_api_trust_boundary.py` walks every unsafe route.
Packaged Windows and source mode with `ROLEBAND_LOCAL_AUTH=1` additionally require
request-bound authentication for every API read, write and health response.
Account-private `launcher/http-engine.json` discovery rotates its control key for
each HTTP process; browser keys last for the engine at the origin they were issued at, and so does the
browser hostname except an installed release's, which every engine shares. The native client connects directly to loopback,
verifies signed responses and obtains a single-use browser handoff. The browser
holds a separate key in tab storage and signs through
`dashboard/src/api/localAuthentication.ts`. A tab the dashboard opens on one of its own
screens, a click with Ctrl, Cmd or Shift held or the middle button included, starts with
a copy of that key; a typed or bookmarked address does not.
Exact Host and Origin checks include the endpoint port. The protocol, replay
bounds and browser-origin isolation are owned by
[the local HTTP decision](decisions/0003-windows-local-http.md).
Every file of the dashboard build is served under one Content-Security-Policy
(`dashboard/csp-policy.json`, rendered by `backend/tracker/api/csp.py` with the
configured usage-statistics host), with `X-Content-Type-Options: nosniff` and
`X-Frame-Options: SAMEORIGIN`: scripts from this origin only, connections to
this origin and that host alone, and no other site may frame it. The dashboard
frames only a file it holds in memory (`frame-src blob:`): a role's CV or letter opened
to read. Safari gives such a file the page's own policy, so `frame-ancestors`
is `'self'` rather than `'none'`, or the reader's frame would be refused.
The API serves no documentation pages and no schema route;
`scripts.export_openapi` builds the schema in process. `vite preview` serves the same
file, and `dashboard/tests/ux/csp.spec.ts` walks every route of the build for a
refusal.

**Outside profiles and sign-in.** There are no LinkedIn profile, activity or
sign-in routes, and no LinkedIn app, grant or sign-in state is stored. Such a
feature arrives only with a screen that uses it, its secrets encrypted as
[SECURITY.md](../SECURITY.md#the-security-model) describes. The person's
background for Top picks is what their assistant read and the file the person
gave it ([Top picks](#top-picks)), not an outside profile.

## Dashboard

**Layers.** Imports run downward only:

| Tier | Where | Holds |
|---|---|---|
| F0 tokens | `dashboard/src/design/tokens.css` | Every design value, as `--app-*` custom properties |
| F1 primitives | `dashboard/src/ui/` | Controls, overlays, badges, loading and empty states, icons; import from `src/ui` |
| F2 services | `api/`, `context/`, `hooks/`, `routing/`, `format.ts` | No presentation |
| F3 patterns | `dashboard/src/patterns/` | Shared compositions: `Cover`, `FilterSurface`, `RailShell`, `PageHeader`, `ResultsSummary`, `Pager`, job rows in `patterns/jobs/` |
| F4 features | `features/`, one directory per domain | One screen each, with co-located CSS |
| F5 routes | `dashboard/src/routes/` | Route components |
| F6 shell | `dashboard/src/shell/`, `App.tsx`, `main.tsx` | Nav rail, top bar, command palette, sync button, shortcuts sheet |

A feature never imports a sibling feature; nothing below F6 imports `shell/`; the
shell never imports `routes/` or `dashboard/src/routeRegistry.tsx`. The zones are
eslint errors (`dashboard/eslint.config.js`, `npm run lint`) whose exception list
stays empty (`dashboard/src/test/layer-edges.test.ts`). Import cycles are errors
with no allowlist; `dashboard/src/test/import-cycles.test.ts` keeps a planted
cycle failing so the rule cannot go quiet.

**Routing.** Metadata is `dashboard/src/navigation.ts`; screens are
`preloadable()` loaders in `dashboard/src/routeRegistry.tsx`, fetched one after
another once the first screen has drawn. A new screen is a `NAV_TABS` row plus a
`preloadable()` entry, never a static import in the shell
(`dashboard/src/route-registry.test.ts`). URL state goes through
`dashboard/src/routing/`: path is the view, query is the lens.

**Typed client.** `dashboard/src/api/` is split by domain; `transport.ts` is the
one request boundary, `index.ts` composes `api`. Every response type aliases
`dashboard/src/api.gen.ts` (`dashboard/src/test/api-contract.types.ts` fails the
type check otherwise), and so does each query a screen sends: the same file
holds every hand-written params type to its route's generated query. The shell imports only `dashboard/src/api/shell.ts`, so the
startup chunk stays small.

**Shared state** is three providers under `AppProviders`
(`dashboard/src/context/`): `JobWorkspace` (compare, viewed, saving),
`MissionState` (stats, board query, lenses), `SyncState` (run status, polling,
trigger, cancel). Nine hooks split them by cadence and by value versus action;
subscribe to the narrowest, because a context re-renders every reader when its
value changes. SyncState reads MissionState, so order matters. The shell's
routed screen is memoized on its location (`dashboard/src/App.tsx`), so what
only the chrome reads, like the header counts, never re-renders the open screen.
`dashboard/src/context/isolation.test.tsx` pins this as render counts. The
board's lenses are page state, not query: `/?lens=new` is an entry from outside
the page (the Mac panel), which `MissionState` reads once, turns into the New
lens and drops from the address (`dashboard/src/context/missionLensEntry.test.tsx`). Async
reads use `hooks/useAsyncResource`; several writers to one subject order through
`hooks/useWriteQueue`. A read-mostly read passes `keep`, so a screen opened again
paints its last answer and refreshes it in place; every write through
`transport.ts` forgets all kept answers (`dashboard/src/api/keptAnswers.ts`). A
read whose rows must not move under the reader, like the Board's list, keeps
nothing. A read whose inputs the reader changes in place passes `bridge`: the
Radar's and Top picks' list keeps its last answer drawn, marked `stale`, while
a changed filter reads, so the list never blinks through a loading state; the
offer of a newer list and the unfiltered count never read the stale rows.

**Comparison per screen.** Radar and the Pipeline each keep a comparison of
their own. The store holds one selection per screen (`compare_selection.scope`,
`radar` or `pipeline`), the compare-selection routes take `?scope=`, and
`JobWorkspace` keeps both, acting on the one of the screen under the reader
(`listScreenOf` in `routing/paths.ts`). The screen rules are in
[ui.md](ui.md#cover), and why a pick belongs to its screen is
[decision 0002](decisions/0002-compare-per-screen.md).

**Look and wording.** The visual system is in [ui.md](ui.md). Every user-facing
string is a catalog message, never a literal: see [copy.md](copy.md).

**Setup magnification.** First-run setup grows on a large window with CSS `zoom`
on the root, so it keeps its 1440 x 900 layout at a larger size. Media queries and scripts
still read the real window, so setup code that places a box or reads a pointer in
pixels converts between the window and the magnified page. The rules are in
[ui.md](ui.md#first-run-setup-magnification), and why zoom over a re-layout is
[decision 0001](decisions/0001-setup-magnification.md).

**First setup through an assistant.** The two ways into setup and the
assistant screen are routes outside the tab table (`DOORS_PATH` and
`ASSISTANT_SETUP_PATH` in `routing/setupMode.ts`), on the welcome's ground.
`GET /api/setup/state` answers where first setup stands: the draft the
assistant saved (`tracker/scope/first_setup.py`), each company named with its
name, whether it is followed and whether following it needs the person's
agreement, which of the seven answers are saved, the last assistant call, and
the assistant apps whose folder is on the computer. The assistant screen reads it and assistant access while the
window is visible, a newer answer of each kind winning, and writes nothing but
access. By hand turns the draft into the walk's selection in the browser
(`features/scope/firstSetup/handOff.ts`) and leaves it in the setup stash, so
the walk's Start stays its one commit. The engine's side is in
[cli.md](cli.md) and [decision 0045](decisions/0045-an-assistant-sets-the-radar-once-at-first-setup.md);
the filters an assistant changes after it, in
[decision 0055](decisions/0055-an-assistant-tunes-the-radar-for-the-person.md).

## What can leave the computer

Everything that can leave the machine, and when, is listed in
[SECURITY.md](../SECURITY.md).

### Usage sharing

What can be sent, and how a user turns it on or off, is in
[usage-data.md](usage-data.md), held equal to the code in both directions by
`backend/tests/test_usage_docs.py`. The engineering is in
`backend/tracker/usage_stats/`:

- `registry.py` declares every backend event and each property's type (enums,
  flags, bounded numbers, short patterned strings, never free text).
- `consent.py` stores per group the answer, the exact text and language shown,
  and a fingerprint of the kinds of data covered. Widening a group re-asks its
  sharers; narrowing never does. Consent edits and the sender's final consent
  read, rollup and claim share a transaction lock; every write to the outbox
  reads consent under it in shared mode, so an edit waits for rows not yet
  committed and withdraws them with the rest. A committed claim is the
  boundary after which a batch is already in flight; the network call holds
  no database transaction.
- `kill.py` reads `ROLEBAND_NO_USAGE_STATS`, `DO_NOT_TRACK` and `CI` live; the
  environment can only turn sharing off.
- `recorder.py` is the one door into the `usage_events` outbox (switches,
  consent, catalogue first); `backend/tracker/api/usage_counter.py` counts API
  actions.
- `flush.py` sends at most once a day from the supervisor's `usage_send` job
  (every 6 h; the send decides whether one is due), never in a maintenance wake, with no transaction open; `batch.py` re-checks every row
  against the catalogue; `scrub.py` reduces crashes to exception types and
  RoleBand frames, with company-named modules anonymised.
- `dashboard/src/diagnostics/sharing.ts` loads the browser library only after
  the user shares, loads no remote code, never records sessions and rewrites
  URLs to screens.

## Plugins

A plugin adds an outside source (per-level pay, company facts, benefits) without
the core importing it. It depends only on the plugin SDK, runs as a separate
process talking to the host over stdio, fetches only its manifest's hosts, paced
no faster than the core, and publishes validated rows into fixed slots. The core
reads only what the host stored, filtered by `backend/tracker/plugins/registry.py`;
turning a plugin off brings RoleBand's own answers back.
`backend/tests/test_plugin_registry.py` imports the API and pipeline without the
SDK to prove it, and `backend/tests/test_release_gate.py` fails on an outside
data source's name anywhere in the tree. Writing one: [plugins.md](plugins.md).
