# 0050: Datasets ship in signed editions, and local changes sit over them

## Context

The level atlas and the benefits dataset are edited in `roleband/roleband-data`, and the app
ships a pinned copy of one commit. A corrected ladder or a new benefit reaches people only with
the next app release. Data the app downloads and then reads has to be as hard to forge as an app
update, and a bad dataset must not leave the app worse off than the copy it shipped with, either
in its files or in what the database derived from them.

What RoleBand ships is also only a base. The person, and the assistants they run on their own
computer, are the likeliest to find, correct and add data. Neither can change a ladder, a rung, a
pay table or a benefit: a plugin replaces a whole kind of data for every company, and the only
override of one value is a company fact the person pins.

The Mac app already trusts a release key and an offline spare, and the release key already signs a
second kind of file ([0022](0022-important-mark-is-its-own-signed-file.md)).

## Decision

### Signed editions

- **An edition is one data commit**, published as a release of `roleband/roleband-data` tagged
  `edition-<id>`: one file per dataset file, a manifest and a signature. The id is `YYYY.MM.DD.N`,
  compared as numbers. The manifest names the id, the commit, each dataset's schema version, each
  file's sha256 and size, what changed since the previous edition, an expiry five years after the
  cut, and any editions it withdraws.
- **The Mac release key signs it**, over `roleband-data-edition <id>` and a newline, then the
  manifest bytes. No other signed file starts that way, so none can stand in for another.
- **An engine downloads editions only when its app carries a data trust file**, which names the
  release key and its spare. The Mac app carries one. The Windows app does not: it trusts what it
  trusted before, and its shipped data changes with app releases.
- **Checks follow the app-update switch** ([0019](0019-update-checks-on-by-default.md)): once a
  day, and on Check now. With the switch off no request is sent, and an edition in use stays.
- **The shipped copy always remains**, is never written to, and is itself a published edition, so
  releases and editions share one history. The engine reads the newer of it and a valid
  downloaded one. It never takes an edition at or below one it has taken, nor one it refused or
  that was withdrawn.
- **Withdrawing rolls forward**: a newer edition holds the last good data and names the ones it
  withdraws.
- **An edition is checked before it is used**: its signature and hashes, then the data contract,
  in a separate process with a time limit. One that would break the running code is refused. Rows
  for a company only newer code names are skipped and counted, so older apps keep taking editions.
- **A large change waits.** An edition that removes, changes or reorders more of a table than the
  limit is held, unless it was signed with a recorded reason. The person or an assistant can take
  a held one, with its counts shown and an undo.
- **One edition per engine run.** The supervisor picks it at start and records it in the data
  folder, and every process on that folder reads the recorded one. A newly taken edition restarts
  the engine at the next moment no job runs; with nothing new there is no restart. An edition that
  is missing, damaged, withdrawn or refused at start falls back to the previous one or the shipped
  copy.
- **The database follows the edition.** Fingerprints hash data by logical name and content, and
  what derives from it re-runs in the existing batched passes. Company facts the edition in use no
  longer states are retracted, so falling back restores them too.

### Local changes

- **A change is one row in the database**: add, correct or remove a row of a dataset table, with
  the date and basis of its evidence, an optional source address, and who made it: the person or
  an assistant app ([0048](0048-each-assistant-app-holds-a-credential.md)). Changes are only
  appended; an undo appends the reversal.
- **They apply over the edition in use**, on Mac and Windows, by table key. The result passes the
  same data contract and takes effect the same way. A change that breaks the contract is refused
  with the reason.
- **A local change beats shipped data, and the newest local change wins**, whether the person or an
  assistant made it. When a newer edition changes the same row, the local change stays and the
  clash is listed.
- **An assistant can state a company fact**, in the same tier as the person's pin. Clearing one
  appends a reversal.
- **Assistants write through Keeping findings**, on by default
  ([0017](0017-agent-access-open-by-default.md)). Each change returns an undo and shows in Activity
  with its before and after.
- **Local rows may name the site they came from.** Published files may not.

## Consequences

- This is built in steps: the shared dataset root and data contract, then editions on the Mac, then
  local changes. Until a step lands, the app reads its shipped copy as before. Each step's change
  updates [architecture.md](../architecture.md), and [SECURITY.md](../../SECURITY.md) lists the
  request in the change that first sends it.
- Signing data adds no key and no dependency. A leaked release key could sign data as well as Mac
  updates, and is answered the same way: a release signed by the spare that replaces both.
- Local changes need one new table. The first release with fingerprints by logical name re-reads
  the whole inventory once.
- A data rule that only the app's own tests hold today has to move into the data contract, or an
  edition or a local change would skip it.
- An assistant can now outvote a value the person pinned, by stating it later. Activity and undo
  are the safeguard, as in [0055](0055-an-assistant-tunes-the-radar-for-the-person.md). This
  replaces the rule that only the person attests a company fact.
- Each edition is checked against every Mac release that can take one, and an app release whose
  data changed waits for its edition to be published.
- How Windows should trust editions is undecided. Its own release key could sign them too, or it
  could trust the Mac's keys for data; either adds a trust file and changes nothing else here.

## Alternatives considered

- **Data only with app releases.** Every correction waits for a release, and only maintainers can
  make one.
- **TUF, with its own root, targets, snapshot and timestamp keys.** It also stops a host from
  serving a stale listing, at the cost of four more keys, one of them online, and two
  dependencies. App updates already accept that risk from the same host.
- **A separate question before fetching data.** It is the same kind of request to the same host as
  the update check the person already controls.
- **A short expiry.** It only limits how long a withdrawn edition could be offered again, and an
  install that lags would lose newer data whenever no edition had been cut for a while.
- **Plugins as the local layer.** A plugin answers for a whole kind of data and cannot reach
  levels, so it cannot correct one row.
- **The person's change always beating an assistant's.** Assistants do most of the sourcing, so an
  old pin would hide newer evidence until someone noticed.
- **Switching editions in a running engine.** A job and the API could read different data against
  one database, and each would re-derive what the other wrote.
