"""How the scheduled freshness checks end: with their verdict, or as a crash CI can tell apart.

Each check exits 1 for a verdict its workflow step reports as a warning on a green run
("upstream changed", "a newer release is out"). Python exits 1 on an uncaught exception
too, so a check that crashed would read as that verdict.
"""

from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from typing import NoReturn

#: The check itself failed (sysexits' EX_SOFTWARE); its traceback is on stderr.
EXIT_CRASHED = 70


def exit_with(main: Callable[[], int]) -> NoReturn:
    """Exit with `main()`'s code, or with `EXIT_CRASHED` and the traceback when it raises.

    `SystemExit` passes through: argparse ends a bad command line with it, and that is the
    check's own answer, not a crash."""
    try:
        code = main()
    except Exception:
        traceback.print_exc()
        sys.exit(EXIT_CRASHED)
    sys.exit(code)
