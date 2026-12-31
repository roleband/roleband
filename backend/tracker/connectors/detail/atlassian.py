"""Atlassian detail parser: the posting is already decomposed.

The listing adapter names the parts of a posting's page
(`listing.atlassian.posting_fields`):

    overview          -> "Working at Atlassian" prose
    responsibilities  -> the role
    qualifications    -> requirements
    compensation      -> the pay-philosophy paragraph
    payRanges         -> the ranges, per country or US pay zone

`payRanges` is the isolated pay block that licenses
`source_disclosed_comp_from_text` (the Greenhouse `.content-pay-transparency`
rule): a posting that states a band carries it here ("In Canada ... base pay
range for new hires is: CA$94,500 - CA$123,375"). `compensation` is kept as
prose and never read for a band. `payRanges` is therefore the posting's pay
section (`PAY_SECTION_KEY`), the one the model pay pass reads.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace

from tracker.connectors.detail.base import (
    DetailParseResult,
    HtmlDetailConnector,
    parse_row,
    sections_to_text,
)

#: (payload key, section key, title), in the order the careers page renders.
_SECTIONS = (
    ("overview", "about_company", "Working at Atlassian"),
    ("responsibilities", "responsibilities", "Responsibilities"),
    ("qualifications", "qualifications", "Qualifications"),
    ("compensation", "compensation", "Compensation"),
)

#: What Atlassian calls the ranges it prints: "our current base pay ranges for
#: new hires in each zone are:". It may stand in the pay paragraph, away from
#: the ranges themselves.
_STATED_BASE = re.compile(r"\bbase pay ranges?\b.{0,20}?\bnew hires\b", re.S)


class AtlassianDetailConnector(HtmlDetailConnector):
    source = "atlassian"
    pay_from_text = True
    text_fields = (*(field for field, _, _ in _SECTIONS), "payRanges")

    def parse_payload(self, payload: object, raw_html: str | None = None) -> DetailParseResult:
        if not isinstance(payload, Mapping):
            return self.html_failover(raw_html, "Atlassian posting fields are not an object")
        result = parse_row(payload, _SECTIONS, pay_field="payRanges", pay_title="Pay ranges")
        comp = result.source_disclosed_comp
        if comp is not None and _STATED_BASE.search(sections_to_text(result.sections) or ""):
            result = replace(result, source_disclosed_comp=replace(comp, pay_basis="base"))
        return result
