# 0056: An assistant reads an application's offer and drafts its notes

## Context

An application keeps its offer, read against the pay its posting states and
the pay estimated for its role
([0052](0052-an-offer-belongs-to-its-application.md)). Before this, the
person's assistant read only the Stock tab's offer, through `offer.get`
([0019](0019-assistants-read-the-offer.md)), with no comparison. Working
through an offer with the person means reading the same comparison the
Pipeline shows, and putting the negotiation notes where the person keeps
them, from figures both of them can find.

## Decision

- `offer.compare` reads one application's offer through the comparison the
  Pipeline reads (`user_profile/offer_compare.compare_kept_offers`): the
  terms, the offer by the year, the stated band and the estimate, each with
  its own status, never combined. Every figure with a value carries a ref
  that names its evidence and its point: `offer:<id>:base`,
  `job:<id>:stated:base:high`, `job:<id>:estimate:<source>:total:middle`. A
  figure the comparison cannot read has no ref, never a zero.
- `offer.notes.patch` replaces that offer's notes, and nothing else. It names
  the offer's revision as `offer.compare` read it; an offer that moved since
  is refused (`revision_conflict`) and left as it is. A note cites a figure
  by its ref in square brackets, and one that cites a ref the offer does not
  answer now, under the categories this call may read, is refused
  (`invalid_input`, the refs in `details.refs`) with nothing written.
- The offer is the first category both declare. An application's offer is
  also the person's pursuit, so both are refused (`category_disabled`, field
  `opportunity_id`) while pursuits are not shared. The stated band is the
  posting's and the estimate a market statistic: either one not shared is
  left out of the answer, with its figures, and cannot be cited.
- The write belongs to `tracking_progress`, as every pursuit write does. It
  lists itself on the Activity screen with the notes before and after, so the
  person sees what changed and can put their own words back.
- The terms stay the person's: no operation records, changes or removes an
  offer's terms, deadline or currency, attaches the Stock tab's offer, or
  removes an offer.

## Consequences

- An assistant can show the person where an offer sits against what the
  posting states and what is estimated, and draft what to ask for from
  figures the person finds on the same offer in its Offer block.
- `capabilities` lists both as available while pursuits are withheld, as it
  does for any second category; the call itself is refused.
- `backend/tests/test_agent_offer_workbench_db.py` holds the read to
  `GET /api/offers`, and holds the refs, the stale and uncited writes, the
  Activity row and every category and switch that refuses.

## Alternatives considered

- **Notes appended rather than replaced.** The person edits the same text in
  the Offer block; an append-only note would grow a second copy of what they
  rewrote. The Activity row keeps the words replaced.
- **Refs left unchecked.** A note could cite an estimate the person keeps
  back, or a figure that does not exist, and read as evidence.
- **Every category required.** An offer read without its estimate is still
  the person's offer; refusing it whole would hide the terms over a market
  statistic.
- **Writes to the terms.** The terms are what the employer offered; an
  assistant's guess at them would read as the offer.
