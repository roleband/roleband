"""The offers kept with applications, each read against its role's pay
(docs/pay.md, "An application's offer")."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import Field

from tracker.api.schemas.base import Built
from tracker.api.schemas.profile import OfferInputs
from tracker.api.schemas.text_class import text
from tracker.user_profile.offer_compare import OfferComparison

#: An ISO 4217 code: every figure of the offer is in it.
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$", json_schema_extra=text("code"))]
Revision = Annotated[int, Field(ge=0, description="The offer's revision as it was read; 0 for an application with none.")]


class OfferRole(Built):
    """The application an offer belongs to."""

    job_id: int
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    stage: str = Field(json_schema_extra=text("code"))


class OfferView(Built):
    """One kept offer with its comparison. `role` is null for the Stock tab's
    own offer, which is attached to no application; `terms` is null when the
    stored terms cannot be read."""

    id: int
    revision: int
    role: OfferRole | None
    terms: OfferInputs | None
    currency: str = Field(json_schema_extra=text("code"))
    start_date: date | None
    expires_at: datetime | None
    notes: str | None = Field(json_schema_extra=text("content"))
    saved_at: datetime
    comparison: OfferComparison


class OffersResponse(Built):
    """Every kept offer: the applications' by deadline, soonest first, then
    the Stock tab's own."""

    offers: list[OfferView]
    #: The country of each place the person's scope includes, as the
    #: location taxonomy names it, in taxonomy order and once each; a region
    #: spanning countries names none. A new offer for a role whose posting
    #: states no currency starts in the first one's currency.
    place_countries: list[str] = Field(json_schema_extra=text("code"))


class ApplicationOfferResponse(Built):
    offer: OfferView


class ApplicationOfferWrite(Built):
    """`PUT`: the whole offer as the person has it now."""

    revision: Revision
    terms: OfferInputs
    currency: Currency = "USD"
    start_date: date | None = None
    expires_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=20_000, json_schema_extra=text("content"))


# A partial write: a field left out keeps its value; a null clears it,
# except `terms` and `currency`, which a null is refused for.
class ApplicationOfferUpdate(Built):
    revision: Revision
    terms: OfferInputs | None = None
    currency: Currency | None = None
    start_date: date | None = None
    expires_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=20_000, json_schema_extra=text("content"))


class OfferAttach(Built):
    """`POST .../offer/attach`: the Stock tab's offer, at the revision read."""

    revision: Annotated[int, Field(ge=1)]
