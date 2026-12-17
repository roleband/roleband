# 0057: An interview round follows the person's calendar; mail only proposes

## Context

Once a round is booked, the facts about it arrive outside RoleBand: the
recruiter's invite lands in the person's calendar, and the moves and
cancellations come by invite update or by mail. The person keeps the calendars
they already use (the Mac's Calendar, Google, Microsoft), on a Mac or on
Windows, and wants their rounds there without copying anything by hand. A
calendar event and a round each have an identity of their own, and either
side can change while the other is not looking. Mail is the person's most
private data, and their assistant already reads it under the person's own
sign-in.

## Decision

- Each connected calendar is an account (`calendar_accounts`) with one
  calendar that rounds are written to, by default the account's main
  calendar. Its token is sealed like every saved key.
- A round and its event are linked per account (`calendar_event_links`), with
  the state both sides last agreed on and the provider's version of the event.
  An event RoleBand writes carries the round's `calendar_uid` as its UID, so a
  write repeated after a lost answer finds its own event. Each write is
  recorded on its link before it is sent, so the calendar reporting it back
  reads as RoleBand's own write, never as the calendar's change, even when
  the answer to it was lost; a write carries the event's version it was based
  on, and a calendar changed since refuses it until the next read.
- The calendar leads. For a linked event, a moved time re-dates the round and
  a cancelled or deleted event cancels it; when both sides changed since they
  last agreed, the calendar's change stands. Neither moves the role's stage,
  and each is told in the role's History with the source `calendar`.
- RoleBand writes each dated round of a role on the board that is not
  cancelled, from a day ago on, and removes the event of a round cancelled,
  undated or removed in RoleBand.
- Reading the account's other events is on by default, one switch per
  account. An event RoleBand did not write that names exactly one role's
  company becomes a proposal (`pursuit_proposals`), never a round. Accepting
  links the round to that event, which is then followed but never written to.
- RoleBand reads no mail. The person's assistant proposes from the mail it
  reads (`pursuits.propose`), naming the message; the person accepts or
  dismisses each proposal on the role's page. The same message or invite is
  one proposal, and a dismissed one is never raised again. An invite that
  moves before the answer moves its proposal; one cancelled, moved into the
  past or naming another role before the answer withdraws it.
- The sync's rules live in the engine (`tracker.agents.calendar_sync`); a
  provider only carries events and writes.

## Consequences

- The sync can be tested without any provider, against a stand-in calendar
  (`backend/tests/test_calendar_sync_db.py`); proposals through the real
  routes (`backend/tests/test_calendar_proposals_db.py`).
- Each provider adds its own transport and its row in SECURITY.md's "What
  leaves your computer": the Mac's Calendar through the Mac app, which holds
  the system's calendar permission; Google and Microsoft through the browser
  consent of an app registration the project holds.
- A round's event in a work calendar may be seen by others who see that
  calendar: the connect screen names the calendar the rounds go to.
- A round can be linked to an event that someone else organizes; RoleBand
  then follows its time and never changes it, so a RoleBand edit to such a
  round's time does not reach the invite.

## Alternatives considered

- **A local `.ics` subscription feed.** No account access at all, but one-way:
  a recruiter's reschedule never reaches the round.
- **RoleBand's own calendar in each account.** A narrower permission at
  Google, but the person asked for their rounds in the calendar they live in.
- **Every calendar change as a proposal.** Safer against a mistaken edit, but
  the person would confirm in RoleBand what they already did in their
  calendar.
- **RoleBand reading mail itself.** Broader access than any part of RoleBand
  needs (a restricted scope at Google), when the assistant already reads it.
