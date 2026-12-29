"""Ashby detail parser: description HTML plus structured compensation."""

from __future__ import annotations

import re
from collections.abc import Mapping

from tracker.connectors.detail.base import (
    DetailParseResult,
    HtmlDetailConnector,
    pay_section,
    pay_unread,
    promote_section,
    sections_to_text,
)
from tracker.pay_disclosure import (
    FieldWords,
    PayBasis,
    basis_of_field,
    says_on_target,
    says_total,
    text_says_on_target,
)
from tracker.pay_numbers import Amount, exact, explicit_amount
from tracker.pay_period import PayPeriod, decide_period, size_classes
from tracker.schema import SourceDisclosedComp

#: The interval units a posting may state, and the ones we show.
_UNITS = ("YEAR", "MONTH", "WEEK", "DAY", "HOUR")
_SHOWN = {"YEAR": PayPeriod.year, "MONTH": PayPeriod.month, "HOUR": PayPeriod.hour}


def _interval(raw: object) -> tuple[int, str] | None:
    """Ashby's `interval` ("1 YEAR", "2 WEEK") as (count, unit), or None when
    it states none ("NONE", empty, or a shape we cannot read)."""
    words = str(raw or "").upper().split()
    if len(words) == 1:
        words = ["1", *words]
    if len(words) != 2 or not words[0].isdigit():
        return None
    unit = words[1].removesuffix("S")
    return (int(words[0]), unit) if unit in _UNITS else None


_AMOUNT = r"(?:[$£€]\s*)?(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?"
#: The whole quote `_formatted_salary` writes for an amount stated over several
#: years: an optional label of words alone, one amount or range, at most a
#: currency code, then the count. "$180,000 - $220,000 per 2 years", "$180K - $220K USD per 2 years".
_YEARS_QUOTE_RE = re.compile(
    rf"(?:[^:;\n\d$£€]*:\s*)?{_AMOUNT}(?:\s*(?:-|–|—|to)\s*{_AMOUNT})?"
    r"(?:\s+[A-Z]{3})?\s+per (\d+) years"
)


def years_in_quote(quote: str | None, low: Amount | None, high: Amount | None) -> int:
    """How many years a stored Ashby quote says the band `low`-`high` covers:
    the count when the whole quote is that one band stated over several years,
    as `_formatted_salary` writes it; 1 otherwise. A quote that states any
    other figure or clause ("... per month; bonus $180,000 - $220,000 per 2
    years") is not one band, so it divides nothing."""
    match = _YEARS_QUOTE_RE.fullmatch((quote or "").strip())
    if match is None:
        return 1
    *numbers, years = match.groups()
    amounts = {
        explicit_amount(number, scale)
        for number, scale in zip(numbers[::2], numbers[1::2], strict=True)
        if number is not None
    }
    bounds = {bound for bound in (low, high) if bound is not None}
    return int(years) if bounds and bounds <= amounts else 1


def _stated_period(raw: object) -> PayPeriod | None:
    """The period the board's interval states: the unit we show, `unclear` for
    one we do not (a day, a week, a count other than one), None for none.

    Only a missing interval lets the size decide alone. A stated interval
    is never treated as "no word": "1 DAY" at $600-800 or "2 WEEK" at
    $5,000-6,000 reads `unclear`, never a period guessed from the size.
    """
    interval = _interval(raw)
    if interval is None:
        return None if str(raw or "").strip().upper() in ("", "NONE") else PayPeriod.unclear
    count, unit = interval
    return _SHOWN.get(unit, PayPeriod.unclear) if count == 1 else PayPeriod.unclear


def _salary_component(compensation: Mapping) -> Mapping | None:
    components = compensation.get("summaryComponents")
    return next(
        (
            component
            for component in components or []
            if isinstance(component, Mapping)
            and str(component.get("compensationType") or "").lower() == "salary"
        ),
        None,
    )


def _words(raw: object) -> str | None:
    return raw if isinstance(raw, str) else None


def _ends(*raw: object) -> tuple[Amount | None, ...]:
    return tuple(exact(end) if isinstance(end, (int, float)) else None for end in raw)


def _salary_words(compensation: Mapping) -> list[FieldWords]:
    """The employer's words around the Salary amount: the summary drops its label
    ("OTE $350K – $400K"), so they are read from the tiers it is drawn from, and
    from the summary only where the board serves no tiers."""
    tiers = compensation.get("compensationTiers") or [{
        "title": compensation.get("compensationTierSummary"), "components": compensation.get("summaryComponents"),
    }]
    return [
        FieldWords(
            (_words(part.get("summary")), _words(tier.get("title"))), _words(tier.get("additionalInformation")),
            _ends(part.get("minValue"), part.get("maxValue")),
        )
        for tier in (tiers if isinstance(tiers, list) else [])
        if isinstance(tier, Mapping)
        for part in tier.get("components") or []
        if isinstance(part, Mapping) and str(part.get("compensationType") or "").lower() == "salary"
    ]


def _salary_basis(compensation: Mapping, description_text: str) -> PayBasis:
    return basis_of_field(_salary_words(compensation), _year_bounds(compensation), description_text)


def _year_bounds(compensation: Mapping) -> list[Amount | None]:
    """The summary's ends as stored: a year's share of an amount for several years."""
    salary = _salary_component(compensation) or {}
    years = _years(salary)
    return [end if end is None or years == 1 else exact(end / years)
            for end in _ends(salary.get("minValue"), salary.get("maxValue"))]


def _years(salary: Mapping) -> int:
    """How many years the amount is stated for: 2 for "2 YEAR", else 1."""
    interval = _interval(salary.get("interval"))
    return interval[0] if interval is not None and interval[1] == "YEAR" and interval[0] > 1 else 1


def _quote_label(
    compensation: Mapping, basis: PayBasis, description_text: str, base_label: str | None = None,
) -> str | None:
    """The words the stored quote puts before the amount, so a reader of the text
    alone is told what the figure is."""
    if basis is PayBasis.total:
        # As the basis is read: the amount's own names before a note, which may be
        # about another figure, and the posting's text last.
        whole = [end for end in _year_bounds(compensation) if end is not None]
        tiers = [(words, [end for end in words.amounts if end is not None] or whole)
                 for words in _salary_words(compensation)]
        for said in ([(label, own) for words, own in tiers for label in words.labels if label],
                     [(words.note, own) for words, own in tiers if words.note]):
            if any(says_on_target(one, own) for one, own in said):
                return "On-target earnings"
            if any(says_total(one) for one, _ in said):
                return "Total compensation"
        named = any(text_says_on_target(description_text, own) for own in (*(own for _, own in tiers), whole))
        return "On-target earnings" if named else "Total compensation"
    # Said in the quote, or the convention for an unmarked range (`settle_band`) would
    # call an amount base pay whose own label says it may hold more.
    return base_label if basis is PayBasis.base else "Base pay or total compensation"


def _formatted_salary(compensation: Mapping, *, label: str | None = None) -> str | None:
    summary = compensation.get("scrapeableCompensationSalarySummary")
    salary = _salary_component(compensation)
    if not isinstance(summary, str) or not summary.strip():
        if not isinstance(salary, Mapping):
            return None
        low, high = salary.get("minValue"), salary.get("maxValue")
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
            return None
        summary = " - ".join(f"${end:,}" if isinstance(end, int) else f"${end:,.2f}" for end in (exact(low), exact(high)))

    suffix: list[str] = []
    if isinstance(salary, Mapping):
        currency = salary.get("currencyCode")
        if isinstance(currency, str) and currency and currency not in summary:
            suffix.append(currency)
        # The unit the board states, so the stored quote says why a day rate
        # reads "could not tell": "per day", "per 2 weeks".
        interval = _interval(salary.get("interval"))
        if interval is not None:
            count, unit = interval
            suffix.extend(["per", unit.lower()] if count == 1 else ["per", str(count), f"{unit.lower()}s"])
    text = " ".join([summary.strip(), *suffix]).strip()
    return f"{label}: {text}" if label else text


def _source_disclosed_comp_from_salary(
    compensation: Mapping, pay_text: str, basis: PayBasis
) -> SourceDisclosedComp | None:
    salary = _salary_component(compensation)
    if not isinstance(salary, Mapping):
        return None
    low, high = salary.get("minValue"), salary.get("maxValue")
    if not isinstance(low, (int, float)) and not isinstance(high, (int, float)):
        return None
    currency = salary.get("currencyCode")
    currency = currency if isinstance(currency, str) and currency else "USD"
    # An amount stated over several years is that many years' pay, never one
    # year's: the size rule alone would read "$180,000 per 2 years" as a
    # $180,000 salary. A year's share is the figure, as a yearly band; the
    # stored quote keeps the board's own words.
    years = _years(salary)
    if years > 1:
        low = low / years if isinstance(low, (int, float)) else low
        high = high / years if isinstance(high, (int, float)) else high
    # The board's own interval is a word next to the amount; a structured pay
    # field is pay by definition, so its size alone may decide when it states
    # no interval. "1 YEAR" on $45 reads `unclear`; "NONE" on
    # $180,000 reads `year`; "1 DAY" on $600 reads `unclear`, never `hour`.
    decided = decide_period(
        size_classes(low if isinstance(low, (int, float)) else None,
                     high if isinstance(high, (int, float)) else None, currency),
        PayPeriod.year if years > 1 else _stated_period(salary.get("interval")),
        structured=True,
    )
    if decided is None:
        return None
    pay_period = decided.value
    return SourceDisclosedComp(
        base_min=exact(low) if isinstance(low, (int, float)) else None,
        base_max=exact(high) if isinstance(high, (int, float)) else None,
        currency=currency,
        pay_basis=basis.value,
        pay_period=pay_period,
        source_snippet=pay_text[:240],
        confidence="high",
    )


class AshbyDetailConnector(HtmlDetailConnector):
    source = "ashby"
    text_fields = ("descriptionHtml",)

    def parse_payload(
        self, payload: object, raw_html: str | None = None
    ) -> DetailParseResult:
        if not isinstance(payload, Mapping):
            return self.html_failover(raw_html, "Ashby detail payload is not an object")

        description = payload.get("descriptionHtml")
        html = description if isinstance(description, str) else raw_html
        result = self.parse_html(html)
        compensation = payload.get("compensation")
        display = payload.get("shouldDisplayCompensationOnJobPostings")
        expects_pay = display is True
        pay_text = None
        if isinstance(compensation, Mapping):
            text = sections_to_text(result.sections) or ""
            basis = _salary_basis(compensation, text)
            pay_text = _formatted_salary(compensation, label=_quote_label(compensation, basis, text))
        if pay_text:
            pay = pay_section(pay_text)
            sections = promote_section(result.sections, pay) if pay else result.sections
            return DetailParseResult(
                sections,
                source_disclosed_comp=_source_disclosed_comp_from_salary(compensation, pay_text, basis),
            )
        if expects_pay:
            return pay_unread(
                result.sections, "Ashby compensation display flag set but salary object missing"
            )
        return result
