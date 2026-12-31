"""NVIDIA's detail parser: Eightfold's, with the first range of several read.

A role open at two levels states a range for each, the lower level first: "The
expected base salary range for this position is 232,500 USD - 442,000 USD for
Level 3, and 285,000 USD - 546,000 USD for Level 4." The shared Eightfold
reader leaves several ranges to the text pass, since other tenants print one
per place. NVIDIA's go by level, and the text pass takes the first of them too.
Read here, a changed range is recorded as one change of pay, not as pay
withdrawn and then filled in.
"""

from __future__ import annotations

from tracker.connectors.detail.base import DetailParseResult, with_scanned_pay
from tracker.connectors.detail.eightfold import EightfoldDetailConnector
from tracker.schema import JobDescriptionSection


class NvidiaDetailConnector(EightfoldDetailConnector):
    def read_pay(
        self, decoded: str, sections: list[JobDescriptionSection], full_text: str
    ) -> DetailParseResult:
        return with_scanned_pay(sections, full_text)
