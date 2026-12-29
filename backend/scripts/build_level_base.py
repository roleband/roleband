"""Build the atlas's per-level base pay (`atlas/level_base.csv`).

    .venv/bin/python -m scripts.build_level_base            # write atlas/level_base.csv
    .venv/bin/python -m scripts.build_level_base --check    # exit 1 if the file is stale, write nothing

One row per company x taxonomy family x band that `enrich.level_pay.level_bases`
answers: the base our own evidence gives (filed offer, else posted range, else
an estimated point; never mixed), and annualised stock where we hold it
(or 0 where the policy grants none). The computation stays in
code; this file is its published result, the dataset's per-level pay, so the
company profile reads a file instead of rebuilding from every filing. Rebuild
after any atlas pay file or the title reader changes; `scripts.check_datasets`
fails on a stale file and names this command. It reads the pay files this process
reads, so set `ROLEBAND_DATASET_DIR` to a data checkout to rebuild from its own.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scripts.data import OUT_HELP, build_target
from tracker.dataset_contract.on_data import evidence_level_base
from tracker.levels.atlas import LEVEL_BASE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is stale; write nothing")
    parser.add_argument("--out", type=Path, help=OUT_HELP)
    args = parser.parse_args(argv)
    target = build_target("atlas", LEVEL_BASE.file, args.out, args.check)
    text = evidence_level_base()
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    if args.check:
        stale = current != text
        print(f"{target.name}: {'stale, run scripts.build_level_base' if stale else 'current'}")
        return 1 if stale else 0
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"{target}: {text.count(chr(10)) - 1} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
