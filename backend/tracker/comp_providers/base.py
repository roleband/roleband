"""Compensation provider interface + shared value types.

Providers are pluggable and degradable: each returns a `CompEstimate` or None,
and the resolver aggregates whatever succeeds, so the stored-row, built-in and
static tiers and any plugin's rows plug in without touching the pipeline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from tracker.blueprint import BLUEPRINT
from tracker.schema import LevelBand, LevelBasis
from tracker.taxonomy.roles import all_slugs as all_family_slugs

#: The provider value of the core's own dataset.
BUILTIN = "builtin"
#: The country every figure of RoleBand's own data is for: its dataset, its
#: seed pay and its own stored rows are US pay. They answer a US posting only.
OUR_PAY_COUNTRY = "US"
#: And the currency those figures are in. A rung a plugin publishes carries
#: its own; nothing converts between them, so a reader compares within one.
OUR_PAY_CURRENCY = "USD"


def family_stamp(kind: str, family: str) -> str:
    """The close of a provenance: what the figure is, and the job family it
    was read for, which `stamped_family` reads back."""
    return f"({kind}, {family})" if kind else f"({family})"


def stamped_family(provenance: str | None) -> str | None:
    """The job family a provenance says its figure was read for, or None
    when it names none. A figure read for another family than the role's is
    borrowed (`cross_family`): its family is the one record of that a stored
    estimate keeps."""
    if not provenance or not provenance.endswith(")") or "(" not in provenance:
        return None
    word = provenance[provenance.rfind("(") + 1:-1].rsplit(",", 1)[-1].strip()
    return word if word in all_family_slugs() else None


def company_name(slug: str) -> str:
    """The company as a reader names it: its built-in display name, else its slug in words."""
    blueprint = BLUEPRINT.get(slug)
    return blueprint.display if blueprint else slug.replace("-", " ").title()


@dataclass
class CompContext:
    """Everything a provider needs to look up comp for a posting."""

    company: str
    band: LevelBand
    family: str | None
    location_group: str | None
    #: The one country the posting's pay is for (`taxonomy.locations.pay_country`);
    #: None when it names several or none, and then nothing answers: a figure is
    #: for one country and is never shown for a posting in another.
    country: str | None
    title: str
    #: What decided `band`. An unplaced basis (`schema.UNPLACED_BASES`) means the
    #: band is a guess kept for sorting, and the resolver prices no rung for it.
    #: None reads as generic, as a NULL stored basis does.
    level_basis: LevelBasis | None = None


@dataclass
class CompEstimate:
    median: int | None
    low: int | None
    high: int | None
    currency: str
    source: str  # human-readable provenance, e.g. "Google L6 estimated median (software_engineering)"
    detail: dict
    #: The base range, its own estimate; None = unknown.
    base_median: int | None = None
    base_low: int | None = None
    base_high: int | None = None
    #: Who published the answering data: a plugin id, a core-written source,
    #: or `builtin` for the core's own dataset.
    provider: str | None = None
    as_of: date | None = None

    @property
    def component(self) -> str | None:
        """total | base: the widest component this estimate answers."""
        if self.median is not None:
            return "total"
        if self.base_median is not None:
            return "base"
        return None

    @property
    def borrowed(self) -> bool:
        """Another family's figure, read for a job whose family has none of its
        own (`cross_family`): the provider says so in `detail`."""
        return bool(self.detail.get("borrowed"))


class CompProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def lookup(self, ctx: CompContext) -> CompEstimate | None:
        raise NotImplementedError

    async def aclose(self) -> None:
        """Release any resources (HTTP clients, caches). Optional."""
        return None
