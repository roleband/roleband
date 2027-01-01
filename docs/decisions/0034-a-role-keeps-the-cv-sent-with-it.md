# 0034: A role keeps the CV sent with it

[Decision 0047](0047-a-role-keeps-every-cv-and-letter-it-sent.md) replaces the
rule of one CV per role, `sent_at` on it, and the rejection of versions below:
a role keeps a draft CV and cover letter and every copy it sent.
[Decision 0053](0053-an-assistant-reads-what-a-role-sent.md) lets an assistant
read them while the person shares their pipeline and their background.
[Decision 0080](0080-an-undo-takes-back-a-whole-move.md) lets the Undo of a move
take back the CV step that move added or went past.
[Decision 0086](0086-backups-carry-the-files-and-keep-them.md) has backups copy the files,
and keep the copy of one that is discarded.

## Context

A person tailors a CV for a role before applying, and needs the one they sent
when the employer answers. RoleBand kept no file with a role: the one file it
stores is the background CV Top picks reads
([0030](0030-an-operation-may-read-a-file-the-person-names.md)), and no route
returns it. A next step was words and a day, so the engine could neither add a
step of its own nor know it again later, and the words it stored were English.

## Decision

- A role holds at most one CV: a `pursuit_documents` row of kind `cv`, its
  file in the data folder's `role-documents` directory under a name the engine
  makes, readable by this account only. It takes the kinds of file and the
  10 MiB bound of a background document. A second CV is refused (`cv-held`)
  until the first is discarded.
- The dashboard adds a CV (`POST /api/jobs/{job_id}/pursuit/cv`, the bytes as
  base64, since the API takes JSON), reads it back
  (`GET /api/jobs/{job_id}/pursuit/cv/{cv_id}`, the bytes with `no-store` and
  `nosniff`), marks it sent or not (`PATCH` on the same path, `{"sent": ...}`)
  and discards it (`DELETE` on the same path: the file, then the row). These
  routes are the person's own: no agent operation reads or writes a
  role's CV. 0030's rule that no route returns a stored file holds for the
  background documents; a role's CV goes back to the person's dashboard only.
- A next step may carry a kind. Its one kind, `tailor_cv`, is the step the
  engine adds the first time a role reaches Researching or Networking, once per
  role (`pursuits.cv_step_added_at`), never for a role that reached Applied or
  later first, unless the role holds a CV or the person turned the step off in
  Settings › Preferences (the view choice `pipeline.tailor-cv-step`, on when
  never set). A role that moved while the step was off gets it on its next
  move into one once it is on. The upgrade that adds the column marks every
  role that has reached a stage after applying, so it is past the step
  wherever it stands. The dashboard words the step
  by its kind, in the reader's language. Reworded, it becomes the person's own
  step, with no kind; a change of day keeps the kind.
- Keeping a CV ticks the step. A move to Applied, Interviewing, Offer or
  Accepted ticks it too. The CV is marked sent (`sent_at`, kept through later
  moves) by the person's own move that applies, from Saved, Researching or
  Networking to one of those stages, or by the person in the reader once the
  role is applied to, which they can take back. The CV shows what the person
  did: an assistant's move, a later move, a return from an ending, or a CV
  kept after applying leaves it as it was. A move to an ending leaves both alone.
- The empty page takes a CV while the role is prepared for or applied to, so
  a CV made after applying has a place: discarded, the one before it gives way
  to it, and it reads Ready to send until the person marks it sent.
- The dashboard shows a PDF in the browser's own viewer, framed from memory
  (`frame-src blob:`), text as text, and any other kind as a download. Safari
  gives that frame the page's own policy, so the dashboard may be framed by
  its own origin (`frame-ancestors 'self'`, `X-Frame-Options: SAMEORIGIN`);
  every other site is still refused.

## Consequences

- Discard deletes the CV from the role; a backup may keep a copy. The step stays ticked, since the CV was
  made. No path deletes a pursuit that holds a file, so a role's file leaves
  only by Discard. A write that adds a CV and then rolls back deletes the file
  it made.
- The CV is on disk beside the database, and a backup copies it into
  `backups/files`. [SECURITY.md](../../SECURITY.md) says where
  it is kept.
- The step's event names its kind, and so do `steps` in `pursuits.get`,
  `applications.board` and `applications.calendar` (`step_kind`), so an
  assistant knows the step the engine added from one the person wrote.
- `pipeline.tailor-cv-step` is the one view choice the engine reads
  (`tailor_cv_step_on`): what it means is a rule of the pursuit write, not of
  a screen, which narrows 0027's rule that a choice means what its screen
  reads it as.
- `backend/tests/test_tailor_cv_step_db.py` holds the step's rules and the
  stored file; `dashboard/src/features/applications/DocumentsSection.test.tsx` holds
  the section and the reader.

## Alternatives considered

- **Store the CV in the database.** A dump would hold it, but every read of
  the role's row would carry megabytes it does not need, and a background
  document already lives on disk under the same rules.
- **Several CVs per role, as versions.** A person sends one CV with an
  application; versions would ask which one went, which `sent_at` answers for
  the one kept.
- **The engine marks a CV kept after applying sent.** The role was applied
  to, but the person has not said this CV went with it; the card would show
  something they did not do.
- **Undo for Mark as sent in a toast.** The reader is a modal dialog: its
  focus trap keeps a toast out of the keyboard's reach. Undo takes Mark as
  sent's place instead, where the press was made.
- **Mark as not sent in every sent CV's reader.** A control on every reader
  for a rare correction; the button that marks it offers Undo while the
  reader is open.
- **A setting in `/api/settings`.** The settings the engine reads live there,
  but a save there applies the whole settings object again, scan scope
  included, for a switch that changes one rule of one write.
- **The step's words decide its kind.** No migration, but a step the person
  wrote in the same words would tick itself, and a translated step would not.
