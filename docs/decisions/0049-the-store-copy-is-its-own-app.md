# 0049: The Microsoft Store copy is its own app

## Context

[Decision 0012](0012-windows-distribution-and-signing.md) ships Windows on GitHub first and
adds the Microsoft Store as a second channel once a GitHub release has been updated through
RoleBand's own updater. The Store is how a PC with Smart App Control on, in S mode or limited
to Store apps installs RoleBand ([decision 0013](0013-windows-setup.md)). Microsoft signs the
Store's copy again with the publisher Partner Center assigns, so Windows treats it as a
different package family from the GitHub copy, and the Store updates its copies with its own
system, which asks the app nothing and keeps no package to go back to. Partner Center names the
package and publisher a submission must carry, and Microsoft describes the restricted capability
that keeps a package's data out of its own folders, `unvirtualizedResources`, as
[meant for certain PC games](https://learn.microsoft.com/windows/apps/package-and-deploy/app-capability-declarations).

## Decision

- **Identity.** The Store copy is the package, publisher and publisher display name Partner
  Center shows under Product management > Product identity, committed in
  `launcher/windows/store-identity.json`. That file holds no values until they are copied from
  Partner Center. A Store bundle is refused while any is missing, or when they name the GitHub
  package or publisher, or the trial's. A local test build (`assemble.py --channel store
  --store-test`) uses a fixed test identity instead, which `Tools/store.py check` refuses for
  submission.
- **One version.** A Store package's version is the release version with a fourth part of 0,
  like the GitHub package's. No channel numbers its packages on its own. Microsoft's package
  requirements say a Store version's first part cannot be 0, so every platform moves to 1.0.0
  in one release before the first Store submission, and `Tools/store.py check` refuses a package
  whose version starts with 0.
- **Its own data.** The Store copy keeps its history in its package's own folder
  (`ApplicationData.LocalFolder\data`), which Windows keeps across Store updates and deletes when
  the Store copy is uninstalled. Its manifest declares neither `unvirtualizedResources` nor a
  folder exclusion. Settings says that uninstalling it deletes its history. It never opens the
  GitHub copy's folder, `LocalAppData\RoleBand`, and development and trial engines never open
  `LocalAppData\Packages`, where the Store copy's folder is.
- **Moving between copies.** A person moves their history by bringing the whole stopped state of
  one copy into the other's empty state, in one Windows account. The receiving copy does the
  move: only while its own state has no database, the other copy's engine is stopped and the
  other copy's schema is not newer than the receiving copy can read. The other copy's folder is
  left as it was. Until that move is built, the copies' histories stay apart.
- **The Store updates it.** A Store build carries no release identity. Its update command says
  that the Microsoft Store updates it and contacts no release feed, and Settings shows that
  instead of Check now and automatic updates. A Store update is not journaled
  ([decision 0010](0010-windows-update-journal.md)): the new version's preparation still takes a
  pre-migration checkpoint before it migrates ([decision 0008](0008-windows-pre-migration-checkpoints.md)),
  and there is no Undo. The way past a Store version that cannot open its data is a newer one.
- **No plugins.** The Store copy runs no plugin code. Its package carries no `plugin-wheels`
  (`Package.ps1` and `Tools/store.py check` refuse one that does), the engine starts no plugin
  job even if one is installed in its folder (`paths.runs_plugins`), and Settings shows no
  plugins card: `GET /api/plugins` answers `offered: false`. No installed app offers a way to
  install a plugin: its `roleband` command and its API have none, Settings has no install control
  and only shows the command, and `scripts.plugin` runs only when someone starts it by hand. So this costs a Store user nothing today, and in the
  Store copy even a plugin installed that way never runs.
- **Both installed.** Each release and Store build records the other channel's package and
  publisher in `build.json` when they are known, and its Settings says when Windows has the
  other installed for this account, that each copy keeps its own history, and that the
  `roleband` command reaches the copy that opened last: both publish the command's app context
  to the same file ([decision 0038](0038-cli-discovery-and-workspace-preconditions.md)), so an
  assistant works in that copy's history. Each has its own default browser port: the GitHub
  copy 8010 and the Store copy 8120, further apart than a first use searches when its port is
  taken. Both can start at login and run at once without either finding the other on its port,
  and a browser keeps each copy's saved view choices apart, since they are at different
  addresses. Settings offers each copy its own default port to go back to
  ([decision 0041](0041-windows-retained-browser-ports.md)).

## Consequences

A PC that refuses the GitHub copy can install RoleBand from the Store, and the person loses
history they keep only in the Store copy if they uninstall it: 0011's promise that uninstalling
keeps history holds for the GitHub copy alone. A Store update that fails its migration leaves
the copy closed with its checkpoint until a newer version arrives. Certification decides whether
`runFullTrust` is approved; the submission gives the justification. Assembly, packaging and
`Tools/store.py` are tested in `launcher/windows/Tools`; the Store build's update command in
`backend/tests/test_cli_windows_command.py` and the host's channel, Settings rows and other-copy
check in `RoleBand.EngineHost.Tests`. A Store-signed install with Smart App Control on, a Store
update that keeps local data, and both copies on one PC are checked by hand on a clean machine
before the first publication.

## Alternatives considered

Sharing the GitHub copy's data folder makes moving free, but whichever copy is newer migrates
the database the older one then cannot open, and the two updaters would each read the other's
journals. Keeping `unvirtualizedResources` in the Store build keeps history past an uninstall
but uses a capability Microsoft describes for games, which certification may refuse. Data
outside `AppData` needs no capability but puts a RoleBand folder in the person's home folder.
Numbering Store packages differently from the release (the major version plus one) would show
a version no release has. Submitting a 0.x version to see whether the Store accepts it for a
desktop package would stake the first submission on a rule Microsoft states without exception. One
default port for both copies would make the one that starts second find its port taken at every
sign-in when both start with Windows, and open Settings each time, and the copies would share a
browser's saved view choices while keeping separate histories. Keeping plugins in the Store copy
and explaining them in the submission's notes would put certification on a reviewer accepting that
code someone installs by hand is not code the app downloads, for a feature no Store user
can reach.
