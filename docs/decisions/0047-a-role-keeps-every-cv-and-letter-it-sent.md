# 0047: A role keeps every CV and cover letter it sent

[Decision 0053](0053-an-assistant-reads-what-a-role-sent.md) lets an assistant
read a role's documents, and the reading of the person's background each was
made from. [Decision 0072](0072-an-assistants-cv-waits-for-the-person.md) lets it
put a CV on a role to wait for the person, which is no draft in the sense below
until they choose it: it is never sent. Every other write stays the person's.

## Context

What an employer received is part of the record of an application, and the
person goes on working on their CV and letter after it goes. A CV or letter
that was sent has to stay exactly as it went whatever is edited later; a role
applied to again needs a copy of its own for that application; and a cover
letter goes with an application as the CV does.

## Decision

- A role keeps documents of two kinds, `cv` and `letter`, in
  `pursuit_documents`, each file in the data folder's `role-documents`
  directory as 0034 keeps the CV, with the same kinds of file and 10 MiB bound.
- A document with no `submission_id` is the role's **draft** of its kind, the
  one to send next: at most one per kind (`uq_pursuit_document_draft`). A draft
  can be replaced: a new file of the kind names the draft it takes the place of
  (`replaces`), and a file that does not is refused (`document-held`). The old
  draft's file is deleted once the replacement commits.
- Each application sent is a `pursuit_submissions` row with its `sent_at`.
  Sending moves every draft into a new submission: the row and its file become
  that submission's copy of its kind, at most one per kind
  (`uq_pursuit_document_submission_kind`), and a composite foreign key keeps a
  copy on a submission of its own role. No bytes are copied.
- A copy that was sent never changes: it cannot be replaced or discarded
  (`document-sent`). Taking a send back (`DELETE .../submissions/{id}`) returns
  its copies to drafts, refused while the role holds a draft of a kind it sent
  (`draft-held`).
- What sends is 0034's rule, now for both kinds: the person's own move that
  applies sends the drafts on that move, and Mark as sent in the reader sends
  them once the role is applied to (`POST .../submissions`, `nothing-to-send`
  with no draft). The write that moves the role answers the submission it made
  (`submission_id`) and the CV step it ticked (`ticked_step_id`),
  and Undo of that move, wherever the dashboard offers it, takes that send
  back, opens that step again and then moves the role back: the person says
  the application did not happen. A step ticked before the move stays ticked.
  A take-back that is refused leaves the role where the move put it, and when
  the move back is refused the dashboard sends the drafts and ticks the step
  again. These are separate writes, so an engine that stops between them can
  leave a role applied to with its drafts not sent. A move back into an applied
  stage sends nothing: a send it makes is taken back. Only a CV ticks the Tailor
  your CV step; a role that holds a CV, draft or sent, gets no step.
- The routes are the person's dashboard's, and the bytes go back only to it:
  `POST /api/jobs/{job_id}/pursuit/documents`, `GET` and `DELETE` on
  `.../documents/{id}`, `POST .../submissions` and `DELETE .../submissions/{id}`.
  Every write answers the role's documents, as `documents` in the application's
  detail: `drafts`, the CV first, and `submissions`, the latest first.
- History tells each change as `detail.documents`, a list of the kind, the
  action (`added`, `replaced`, `sent`, `unsent`, `discarded`) and the file's
  name; an event written under 0034 (`detail.cv`) reads as one CV change.
- The upgrade turns each sent CV into a submission dated its `sent_at` and
  leaves a CV not sent as the draft. Downgrading refuses while a letter, a
  second CV or a submission without a CV would be lost.

## Consequences

- An application sent twice keeps both: each submission names the exact CV and
  letter that went, readable after any later draft.
- No path deletes a sent copy. A copy leaves only by taking its send back and
  then discarding the draft it became.
- `backend/tests/test_role_documents_db.py` holds the drafts, the sends, the
  refusals, a failed write leaving no row and no file, and the upgrade from
  0034's rows; `test_tailor_cv_step_db.py` keeps the step's rules.
  `ApplicationsScreen.test.tsx` and `usePostingPipeline.test.tsx` hold Undo of
  a move that sent.
  `dashboard/src/features/applications/DocumentsSection.test.tsx` and
  `tests/ux/job-detail.spec.ts` hold the screen.
- 0034's other rules stand: the step, the reader, the files' place and
  permissions, and that no agent operation reads or writes a role's files.

## Alternatives considered

- **Copy the file on send.** The draft would stay in place after sending, but
  a draft that reads Ready to send for something already sent says the wrong
  thing, and every send would double the bytes on disk.
- **Versions without submissions.** A `sent_at` on each document would date a
  CV, but not say which letter went with which CV, nor that two files went
  together.
- **Let a sent copy be discarded.** It is the person's data, but the record
  of what an employer received is what this keeps; taking the send back first
  makes that removal deliberate.
- **A letter ticks the Tailor your CV step.** The step is named for the CV; a
  letter kept alone would tick a step whose CV is not there.
