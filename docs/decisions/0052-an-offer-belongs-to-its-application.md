# 0052: An offer belongs to its application

## Context

The person's offer was one row in `app_settings`, entered in the Stock tab's
calculator ([0003](0003-offer-in-local-database.md)). An application that
reaches Offer had nowhere to keep the offer it got, so two offers could not be
read side by side, a deadline could not remind anyone, and notes on a
negotiation lived apart from the figures. 0003 left the choice to this moment:
whether an application's offer is that row or one of its own.

## Decision

- Offers are rows of `pursuit_offers`: one per application, and at most one
  attached to none, the offer the Stock tab's calculator works on. The
  calculator's routes (`/api/profile/offer`) and the assistant's `offer.get`
  read and write that unattached row with the shapes they always had.
- The terms are the calculator's inputs, kept as JSON and checked against
  `user_profile/offer.OfferTerms` on the way in and out, so the calculator and
  the Pipeline ask the same questions and a row another version wrote reads as
  no figures. The currency, start date, deadline and the person's negotiation
  notes are columns of their own.
- The upgrade moves the kept offer into the table. It is attached to the one
  application its `started_from` names (company and title, or the one at Offer
  or Accepted among several), else left unattached in the Stock tab, where an
  application at Offer can take it.
- An offer is read against its role's evidence by one function,
  `user_profile/offer_compare.compare_offer`, which every surface uses: the
  band the posting states and the shown source's estimate for the role's
  level, company and place, each compared on its own and never combined. A
  figure in another currency, a rate by the hour or the month, a band of no
  stated basis, or an estimate for a level that is a guess is said to be so,
  never converted or read as the offer's kind.
- A write names the revision it read and is refused when the offer moved since.
  Revisions come from one sequence for the table, so an offer removed and
  recorded again is never mistaken for the one a page still holds.
- The deadline rings in the bell from three days before it, with the pursuit
  reminders, until the application ends; a changed deadline is a new reminder.
- Private-company valuations stay per company in `app_settings`: every offer
  at that company reads the same one.

## Consequences

- The offer stays in the local database and reaches only the assistant the
  person shares it with ([0019](0019-assistants-read-the-offer.md)); no usage
  event counts any offer route.
- A downgrade refuses while an offer is attached to an application, and puts
  the calculator's own offer back in `app_settings`.
- `tests/test_offers_db.py` holds the upgrade, the stale write, the reminder
  that follows a changed deadline and the comparison's refusals to mix pay.

## Alternatives considered

- **Keep the one `app_settings` row and point it at an application.** One
  offer cannot sit beside another, which is the comparison people need.
- **Typed columns for every term.** The calculator's shape would then live in
  two places that drift; the shape check on JSON already keeps an unreadable
  row from reading as figures.
- **Convert currencies and hourly rates to compare them.** A rate and an
  exchange rate are assumptions the person did not make; the comparison says
  the figures differ in kind and shows both.
