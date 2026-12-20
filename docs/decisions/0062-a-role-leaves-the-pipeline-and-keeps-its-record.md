# 0062: A role leaves the pipeline and keeps its record

## Context

The pipeline shows a role while it is starred or its pursuit is past
Considering. A pursuit keeps what the person wrote and did with the role: its
stage history, steps, interviews, notes, comments, documents and offer.

A person stops caring about a role at any stage: the posting closed in a way
they do not want to record as an ending, they saved it by mistake and moved it,
or they no longer want it on the board. An ending (Withdrawn, Rejected, Role
closed, Declined) is a fact about the application, counted in Insights. Taking
a role out of view is not. The person may also change their mind and save the
same role again weeks later, and expect to find what they had.

## Decision

- **Remove from pipeline is offered at every stage**, in the stage menu
  wherever it opens: a Board card, the role page's star and Stage row, and a
  list row's star (`DELETE /api/jobs/{id}/favorite`).
- **Nothing is deleted.** Removing takes the star away and puts the pursuit at
  Considering, so the board's own rule leaves it out
  (`db.models.shown_on_board`). A `removed` event records the stage it left.
- **Saving again brings it back at Considering** (`PUT .../favorite`), with a
  `returned` event; its page lists all it held, and History shows the removal
  and the return.
- **Undo puts it back where it was** (`PUT .../favorite?restore=true`): the
  stage it left, Considering included, and its star with the date it was
  first given (the removal keeps it in the role's history), with a
  `restored` event. A role starred with no pipeline record has no history to
  keep the date in, so its Undo is a plain save, dated anew.
- **Time away is not a stay.** The record (decision
  [0054](0054-an-application-is-counted-by-its-record.md)) leaves a removed
  role out of the funnel and the week while it is away. A return starts a new
  Considering stay; the stages it reached before stay reached. An Undo leaves
  the record as if nothing happened: the stage keeps its clock, and an ended
  role keeps the stage it ended from.
- **What a role owes stops while it is out**: due steps, overdue reminders,
  expiring offers and synced interviews all follow the board's rule, and come
  back with the role.
- **A lit star on a list row opens the stage menu** (Radar, Top picks, Passed
  over, Compare), as the role page's does, so leaving and moving are one place
  for every surface. An unlit star saves in one press.

## Consequences

- A removed role is invisible on every pipeline surface and in Insights until it
  is saved again. Its rows stay in the database; nothing is lost.
- Writing a pursuit on a removed role (an assistant's write, quick capture)
  saves it, so it returns first and the write lands on a role in the pipeline.
- The assistant cannot remove a role: no operation takes a star away.
- `backend/tests/test_applications_db.py` holds removal at every stage, the
  return and the restore; `test_pipeline_record_db.py` holds the record;
  `test_pursuit_reminders_db.py`, `test_offers_db.py` and
  `test_agent_changes_db.py` hold what a role out of the pipeline owes.
  `dashboard/src/features/applications/RowStageMenu.test.tsx` holds the row
  menu.

## Alternatives considered

- **Refuse removal past Considering, and offer Withdrawn.** Records an ending
  the person did not have, and counts it in Insights.
- **Delete the pursuit.** Loses notes, documents and history the person cannot
  write again; saving the role again would start blank.
- **A hidden stage or an archived flag.** Adds a state every reader must learn
  to skip; the board's rule already answers who is shown, and Considering with
  no star is exactly a role nobody is pursuing.
