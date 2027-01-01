# 0086: Backups carry the files, and keep them

## Context

A person's background document and the CVs and letters roles keep are files beside
the database ([0030](0030-an-operation-may-read-a-file-the-person-names.md),
[0034](0034-a-role-keeps-the-cv-sent-with-it.md),
[0047](0047-a-role-keeps-every-cv-and-letter-it-sent.md)). A dump holds the rows
that name them and not the files, so a dump restored where the files are gone says
which CV went with an application and cannot show it.

## Decision

- **One copy of each file serves every dump.** A stored file never changes under its
  name, so `backups/files` holds a `documents` and a `role-documents` folder with one
  copy of each file, not a set per dump. Files the sweep holds are copied too, since a
  dump made earlier may name them. Links and names the engine does not make are not.
- **A copy is whole or absent.** It is written under another name, read back and then
  given its own, for this account only. A stored name begins with the first 16 digits of
  its content's SHA-256: every backup checks each file and its copy against that, makes a
  damaged copy again from the file, and never copies a damaged file.
- **The files are copied before the dump and after it**, so one discarded or added while
  the dump is made has its copy. Where the disk may not hold the new copies and the dump,
  the dump goes first and the files are copied only after it.
- **A file costs no dump.** When one is damaged or cannot be copied, the dump is published,
  then the backup run fails and its log names each file and why. Before a migration on a
  Mac or Linux it is a warning in the log, and the update goes on.
- **No copy is ever deleted.** A CV the person discards, a draft another took the place
  of and a background they remove keep theirs. Where the app asks first, it says that a
  backup may keep a copy, never that the file goes for good: before Discard, before a
  waiting draft takes a chosen CV's place, and before the background is removed. Replace
  takes the file the person picks and asks nothing.
- **A restore puts back what its rows name and nothing else.** `scripts.restore_files`
  reads the names from the database, writes the files missing from the data folder,
  checked against the row's whole SHA-256, and leaves every file that is there as it is,
  naming one that is damaged. `deploy/restore_db.sh` runs it after a live restore. The
  drill writes nothing and opens the copy of every file the dump names, in place or not:
  a damaged or missing one fails it. The command is Python alone, so a source installation
  on Windows can run it, where the shell script does not run.

## Consequences

- The backups are in the data folder, on the same disk: they answer a lost or damaged
  database or file, not a lost disk or a deleted data folder.
- The copies only grow, by at most 10 MiB a file. To erase one for good, the person
  deletes it from `backups/files`, and the dumps that hold its row or the reading made
  from it.
- A discarded CV comes back only with a database that still names it. The start-up sweep
  leaves it alone there, because a row names it.
- A file added and discarded between two backups has no copy.
- A dump that names a file discarded before any backup copied it fails its drill, and
  says which file: its database restores, and that file is gone.
- **An installed app has no command that restores a daily dump or puts a file back.** A
  source run refuses to open the app's database, and the app's own engine takes no such
  command. What the person can do is copy a missing file back by hand, under the same name,
  from `backups/files/role-documents` to `role-documents`, or from `backups/files/documents`
  to `documents`, in the data folder; the app reads it again at once.
- On Windows no command restores a whole database from a daily dump. A recovery checkpoint
  ([0007](0007-windows-checkpoint-promotion.md)) replaces the database folder alone and
  leaves both file folders as they are.
- `backend/tests/test_backup_files.py` holds the copies, the failures and a backup
  restored into another place; `test_restore_drill.py` holds the script.

## Alternatives considered

- **Delete the copy when the person discards the file.** The app could still say "for
  good", but restoring an older dump would give back a row whose file is gone, which is
  the loss this ends.
- **Delete a copy no kept dump names.** A month's dump is kept for good and nothing
  records what each one names, so every pruning would have to read them all.
- **A set of files in each dump's own folder.** Each dump would stand alone, and the same
  bytes would be on the disk 14 times and once more for every month.
- **Store the files in the database.** Rejected in 0034: every read of a role's row would
  carry them.
- **Stop the backup when a file cannot be copied.** One unreadable CV would end the
  nightly backup of everything else.
- **Always dump first and copy after.** It needs no check of the disk, and a file discarded
  while the dump is made would be named by that dump and have no copy.
