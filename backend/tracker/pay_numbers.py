"""How a posting writes an amount of money: numbers and currencies.

The grammar both the band reader (`pay_disclosure`) and the period rule
(`pay_period`) build on, and nothing else: one written number and every value
it can mean ("104.800" is European thousands, "$1.250M" a decimal), the k/m
suffixes, and the currency table with its codes. Read `pay_disclosure`'s
docstring for how a band is chosen and grounded.

An amount is exact to the cent, the smallest unit a posting states. It is read
and scaled in decimal: as binary floats, 64.1 thousand is 64,099.99 and loses
its last dollar when cut.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_CENT = Decimal("0.01")

#: An amount of stated pay: an int when it is whole, as nearly all are, else a
#: float with at most two decimals. Such a float prints, compares and stores as
#: the decimal it was read from; arithmetic on one goes through `per_year`.
Amount = int | float


def exact(value: Decimal | float) -> Amount:
    """`value` to the cent. The one way an amount is made, so two reads of the
    same figure are always equal."""
    cents = Decimal(str(value)).quantize(_CENT, ROUND_HALF_UP)
    return int(cents) if cents == cents.to_integral_value() else float(cents)


def per_year(rate: Amount, periods: int) -> int:
    """A rate paid `periods` times a year as one year's pay, in whole units.
    Multiplied exactly and rounded once, at the end."""
    return int((Decimal(str(rate)) * periods).quantize(Decimal(1), ROUND_HALF_UP))

#: What parts thousands beside a comma and a dot: a space, plain or unbreakable
#: ("66 000 €"), or an apostrophe ("CHF 120'000").
_GROUP_MARK = "[ \xa0\u202f'\u2019]"

#: A US retirement plan, named by its section of the tax code: "$18 - $24 401(k)
#: match" states 24 and a plan, never 24,401.
_PLAN = r"(?:401\s*\(?[kK]|40[13]\s*\([aAbB]|457\s*\([bB])\)?(?![A-Za-z])"

#: Groups of exactly three digits after a space or an apostrophe ("66 000").
_MARKED_THOUSANDS = (
    r"(?<!\d)(?<!\d[.,])\d{1,3}(?:" + _GROUP_MARK + r"(?!" + _PLAN + r")\d{3}(?!\d|,\d{3}))+"
)

#: An amount whose thousands are parted by anything but a comma: "66 000",
#: "120'000", "104.800". Not a share ("0.125% equity", "1 100% remote role").
GROUPED_WITHOUT_COMMA = (
    r"(?:" + _MARKED_THOUSANDS + r"|(?<![\d.,])(?!0)\d{1,3}(?:\.\d{3})+(?!\.?\d))(?!\s*%)"
)

#: One written number. Either groups of exactly three digits after a space or an
#: apostrophe, or digits and comma groups, then dot groups of exactly three
#: digits (European thousands, "104.800", "1.250.000"); then at most one decimal
#: part. A looser `(?:\.\d+)*` would read a date ("01.10.2024") as ONE number
#: that has no value, which `explicit_amount` cannot read.
AMOUNT = (
    r"(?:" + _MARKED_THOUSANDS + r"(?:[.,]\d{2}(?!\d))?"
    r"|\d[\d,]*(?:\.\d{3}(?!\d))*(?:\.\d+)?)"
)

# Numbers written in a pay snippet, including k/m shorthand ("$180K" -> 180 and
# 180000), so we can check the model's bounds against what the text actually says.
# The suffix is a token of its own: without the lookahead the "M" of
# "Massachusetts" or "monthly" after a band would read as millions, the pair
# would fail the ratio check, and the band would be lost.
NUM_RE = re.compile(r"(" + AMOUNT + r")\s*([kKmM](?![A-Za-z]))?")


#: "104.800" and "1.250.000": a dot followed by groups of exactly three digits
#: is a thousands separator, the European way of writing 104,800.
#: Read as a decimal, "€104.800—€165.700 EUR" would be a €104 salary. Only
#: without a comma and without a k/m suffix ("$1.250M" is
#: 1.25 million), and no pay is written to three decimal places.
_GROUP_MARK_RE = re.compile(_GROUP_MARK)
_DOTTED_THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")


def number_readings(raw: str, suffix: str | None = None) -> list[Decimal]:
    """Every value `raw` can mean, the thousands reading first."""
    if _GROUP_MARK_RE.search(raw):
        # A comma after such groups is the decimal one: "66 000,50".
        return [Decimal(_GROUP_MARK_RE.sub("", raw).replace(",", "."))]
    readings: list[Decimal] = []
    if not suffix and "," not in raw and _DOTTED_THOUSANDS_RE.fullmatch(raw):
        readings.append(Decimal(raw.replace(".", "")))
    try:
        readings.append(Decimal(raw.replace(",", "")))
    except InvalidOperation:
        pass
    return readings


#: What one unit of a currency is worth in US dollars, roughly. Two uses, and
#: neither shows a converted amount: to place an amount in a size class, which
#: are ~10x apart, so a static factor cannot move a real salary into the wrong
#: one; and to compare pay in lists and pay filters
#: (`db/queries/jobs.base_pay`), where a few percent moves only the roles at the
#: very edge. Reviewed like any vocabulary literal. For a size, an unknown
#: currency reads as dollars; for a comparison, it compares with nothing.
USD_PER_UNIT: dict[str, float] = {
    "USD": 1.0, "CAD": 0.73, "AUD": 0.66, "NZD": 0.60, "SGD": 0.75, "HKD": 0.13,
    "GBP": 1.27, "EUR": 1.08, "CHF": 1.13, "SEK": 0.095, "NOK": 0.094, "DKK": 0.145,
    "PLN": 0.25, "CZK": 0.044, "ILS": 0.27, "AED": 0.27, "INR": 0.012, "JPY": 0.0067,
    "KRW": 0.00073, "CNY": 0.14, "BRL": 0.18, "MXN": 0.055, "ZAR": 0.055,
    "HUF": 0.0027, "IDR": 0.000062, "VND": 0.000039, "COP": 0.00025, "CLP": 0.00105,
}

#: Every code the size table knows, as a token of its own, so "USDC" does not
#: read as dollars. Public
#: because the pass's pre-filter must admit every code this parser reads
#: (`intelligence.prefilter`).
CURRENCY_CODE = r"(?<![A-Za-z])(?:" + "|".join(sorted(USD_PER_UNIT)) + r")(?![A-Za-z])"

#: The signs an amount is written with, and the currency each names. A yen sign
#: is also a yuan's: a code beside it decides, as beside a dollar.
SIGN_CURRENCIES = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "¥": "JPY", "₩": "KRW", "₪": "ILS"}
SIGNS = "".join(SIGN_CURRENCIES)
SIGN = f"[{SIGNS}]"

#: What a country writes before its dollar or real, and the currency that makes
#: it. Longest first, so "AU$" is not read as "U$" after an "A".
SIGN_PREFIX_CURRENCIES = {
    "CDN": "CAD", "US": "USD", "CA": "CAD", "AU": "AUD", "NZ": "NZD", "HK": "HKD", "SG": "SGD", "MX": "MXN",
    "C": "CAD", "A": "AUD", "S": "SGD", "R": "BRL",
}
SIGN_PREFIX = "(?:" + "|".join(SIGN_PREFIX_CURRENCIES) + ")"

#: A sign written after its amount ("66 000€", "250 000 zł"). A dollar is not
#: one: what follows an amount and starts with a dollar is the next amount.
TRAILING_SIGN_CURRENCIES = {"€": "EUR", "£": "GBP", "₹": "INR", "₪": "ILS", "zł": "PLN"}
TRAILING_SIGN = r"(?:[€£₹₪](?!\s?\d)|zł(?![a-ząćęłńóśźż]))"


_SUFFIX_SCALE = {"k": 1_000, "m": 1_000_000}


def scaled(value: Decimal, suffix: str | None) -> Amount:
    """A written number with its k or m applied."""
    return exact(value * _SUFFIX_SCALE.get((suffix or "").lower(), 1))


def explicit_amount(raw: str, suffix: str | None) -> Amount | None:
    """The amount `raw` states, or None when it has no reading at all
    ("120.000.00": dotted thousands with a dot decimal). The caller rejects
    the candidate: an unreadable number is a missed band, never a crash."""
    readings = number_readings(raw, suffix)
    if not readings:
        return None
    return scaled(readings[0], suffix)


def as_quoted(bounds: Iterable[Amount | None], quote: str | None) -> list[Amount | None]:
    """Stored `bounds` as their own quote states them, for a band kept in whole
    units: cut to one from a binary product, "$30.91" is 30 and "$64.1K" 64,099.

    A bound changes only where the quote leaves no doubt: it does not state that
    amount, and it states exactly one amount whose cut is that bound. Any other
    bound comes back as it is."""
    bounds = list(bounds)
    stated: set[Amount] = set()
    cut_from: dict[int, set[Amount]] = {}
    for match in NUM_RE.finditer(quote or ""):
        raw, suffix = match.groups()
        readings = number_readings(raw, suffix)
        if not readings:
            continue
        amount = scaled(readings[0], suffix)
        stated.add(amount)
        cut = int(float(readings[0]) * _SUFFIX_SCALE.get((suffix or "").lower(), 1))
        cut_from.setdefault(cut, set()).add(amount)

    def as_stated(bound: Amount | None) -> Amount | None:
        if bound is None or bound in stated or bound != int(bound):
            return bound
        found = cut_from.get(int(bound), set())
        return next(iter(found)) if len(found) == 1 else bound

    return [as_stated(bound) for bound in bounds]
