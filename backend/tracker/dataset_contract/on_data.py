"""Questions only a process started on a copy of the data can answer.

    ROLEBAND_DATASET_DIR=<copy> python -m tracker.dataset_contract.on_data load|evidence

Prints the problems as one JSON line. Data the app cannot be started on ends the
process with the loader's own error.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable

from tracker.enrich.builtin_pay import build_rows
from tracker.enrich.level_pay import LevelBase, level_bases
from tracker.levels import identity, pay_grades, titles
from tracker.levels.atlas import LEVEL_BASE, level_base_text
from tracker.levels.model import EQUITY_NONE
from tracker.levels.pay import policy_for
from tracker.profiles.benefits_builtin import builtin_cells, taxonomy
from tracker.schema import LevelBand

#: Imported for what they build from the data when they load.
_BUILT_AT_IMPORT = (identity, pay_grades, titles)

_BANDS = [band.value for band in LevelBand]


def level_base_row(lb: LevelBase) -> dict[str, object]:
    """One published row: our base, and annualised stock where we hold it or the
    policy grants none (zero); otherwise the stock is unknown."""
    stock = lb.estimated.equity if lb.estimated is not None else None
    if policy_for(lb.company).equity_rule == EQUITY_NONE:
        stock = 0
    return {"company": lb.company, "family": lb.family, "band": lb.band.value, "base_usd": lb.base, "stock_usd": stock}


def evidence_level_base() -> str:
    """`level_base.csv` as this process's data gives it."""
    rows = sorted((level_base_row(lb) for lb in level_bases().values()),
                  key=lambda r: (r["company"], r["family"], _BANDS.index(str(r["band"]))))
    return level_base_text(rows)


def _load() -> list[str]:
    """Build everything the app builds from the data; a row it cannot use raises."""
    build_rows()
    taxonomy()
    builtin_cells("")
    return []


def _evidence() -> list[str]:
    if LEVEL_BASE.path.read_text(encoding="utf-8") == evidence_level_base():
        return []
    return [f"atlas/{LEVEL_BASE.file}: not what the pay files give (rebuild it with scripts.build_level_base)"]


QUESTIONS: dict[str, Callable[[], list[str]]] = {"load": _load, "evidence": _evidence}


if __name__ == "__main__":
    print(json.dumps(QUESTIONS[sys.argv[1]]()))
