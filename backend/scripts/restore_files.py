"""Put back the CVs, letters and background documents a database names, from the backups folder.

A database backup holds the rows that name these files; the files are copied beside it
(`tracker/platform/backup_files.py`). `deploy/restore_db.sh` runs this after a restore. In a
source installation, run it by hand when files are missing from the data folder; on Windows,
with `.venv\\Scripts\\python.exe`:

    .venv/bin/python -m scripts.restore_files --check     # say what would be put back
    .venv/bin/python -m scripts.restore_files             # put it back

It does not work on an installed app's data: a source run does not open the app's database,
and the app has no command for this. There, a missing file is copied back by hand, under the
same name, from `backups/files` in the data folder.

It writes only files that are missing: one that is there is never written over or deleted.
One that is there and damaged is named; to get its copy, move it away and run this again.
It exits 1 when a named file is damaged or its copy is, or could not be put back. A file with
no copy, such as one kept since the last backup, is named, and fails only `--check`, which
opens every copy.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scripts.db_uri import _with_database
from tracker.config import get_settings
from tracker.platform.backup_files import named_files, restore_files
from tracker.platform.paths import DATA_DIR


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.restore_files", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--check", action="store_true", help="write nothing; say what a restore would do")
    parser.add_argument("--database", help="read the rows of this database on the same server (default: the app's)")
    parser.add_argument("--backups", type=Path, default=DATA_DIR / "backups", help="the backups folder to read")
    args = parser.parse_args(argv)
    server = get_settings().database_server()
    dsn = _with_database(server.dsn(), args.database) if args.database else server.dsn()
    done = restore_files(DATA_DIR, args.backups, named_files(dsn, server.bin_dir), check=args.check)
    print(
        f"restore_files: {done.present} in place, {len(done.restored)} {'to put back' if args.check else 'put back'}, "
        f"{len(done.missing)} with no copy, {len(done.failed)} failed"
    )
    for name in done.missing:
        print(f"restore_files: no copy of {name}", file=sys.stderr)
    for name, reason in done.failed.items():
        print(f"restore_files: {name}: {reason}", file=sys.stderr)
    return 1 if done.failed or (args.check and done.missing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
