#!/usr/bin/env bash
# Back up the database, and the files its rows name, to data/backups/ now: the run the
# supervisor's `backup` job makes every night, by hand. The folder is deliberately apart
# from the cluster's own storage (~/.roleband/db), so losing or recreating the cluster
# cannot take the backups with it.
#
# What a backup is (which database, the verification, what is kept, when an empty
# database is refused) lives in backend/tracker/platform/backups.py. The exit code is
# the report, and the reason for a failure goes to stderr.
#
#   Restore / drill: deploy/restore_db.sh --check
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/backend"
exec "$ROOT/backend/.venv/bin/python" -m tracker.supervisor.entries backup
