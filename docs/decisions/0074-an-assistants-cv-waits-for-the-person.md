# 0074: An assistant's CV waits for the person

An assistant may put a CV it made on a role, as a draft only the person can
choose. What an assistant reads of a role's documents is
[0053](0053-an-assistant-reads-what-a-role-sent.md).

## Context

A person asks their assistant to tailor a CV for a role. The assistant makes a
file on their computer, which the role knows nothing of until it is put there.
Neither the CV step nor an empty page for the CV shows on a role in Considering,
or outside the pipeline.

A file the person keeps is Ready to send, and their move to Applied records it as
sent. Kept the same way, an assistant's file would be recorded as sent with no
one having read it, and one put in place of the person's draft would delete a
file of theirs.

## Decision

- `pursuits.draft_cv` puts a CV on a role. It waits
  (`pursuit_documents.awaiting_review`) beside the CV the person chose, at most
  one, each in place of the last that waited. The file is read by the command
  (`--file`, [0030](0030-an-operation-may-read-a-file-the-person-names.md)), kept
  under the same names, kinds and bound as the person's, and names the reading
  of their background that stood. A role the person took out of the pipeline
  takes none: any write to it would put it back, and an assistant may finish
  long after they decided.
- A CV that waits is never sent: not by a move to Applied, and not by Mark as
  sent. It never takes the place of a CV the person chose, and it moves no stage.
- Only the person chooses it (`PUT .../documents/{id}/choice`), takes the choice
  back (`DELETE` on the same path) or discards it. Chosen, it is the draft to
  send, and a CV chosen before it is deleted, which the reader asks about first.
  The choice names the CV the person saw it replace: a role holding another, added
  in a second window, refuses it and the reader asks. There is no operation for
  any of these.
- The role's one CV step says which of two things there is to do. Its kind turns
  from `tailor_cv` to `review_cv` as a draft lands and back when it is
  discarded; the step ends when the person has a CV. The person's tick of Review
  your CV chooses the draft it names, since that is what they say by it, where
  that draft is the role's one unsent CV. Beside a CV they chose, the tick is a
  tick alone: only the reader, which asks, puts one in place of the other. In the
  Workspace, which shows the draft, the tick is that choice and names it, so a
  draft that took its place since is refused. In Up next, which shows the step
  alone, the tick names the draft its card was read with (`choose_draft`), and is
  refused the same way. Either refusal sends the person to the CV and does not ask
  them to try again, which would choose the new draft unread. A page that still showed Tailor your CV when the draft
  landed names none, and finishes the step alone.
  Opening the step again takes back the choice it made and no other
  (`pursuit_documents.chosen_at`), and its kind is again what there is to do. An
  assistant's tick chooses nothing.
- Opening the hand-off writes nothing. The CV is started when the person takes the
  sentence to their assistant, by the button that opens it or by copying, and
  that moves a role still in Considering, or outside the pipeline, to
  Researching. The move is said with Undo, which puts the role back where it
  was, outside the pipeline included. A role further on stays.
- The write needs changes to the pipeline allowed (Tracking progress), and both
  the pipeline and the background shared, as reading a role's documents does. Its
  answer and its Activity row name no file: a receipt outlives the file a person
  discards.
- How a CV is made is the `roleband` skill's to say (`cv.md`), in that skill's
  folder and not a skill of its own: a file new in a version reaches an assistant
  connected before, and a skill new in one waits for the person to connect again.

## Consequences

- A draft that comes back is named CV draft in the Workspace, with no mark, and
  the posting's own end says Review your CV. Nothing says that a CV is being
  made: the engine cannot see an assistant work, so the role shows only what
  arrived.
- An open role is read again while it is on screen, which is how the person sees a
  draft their assistant put there meanwhile.
- The sentence is the person's, and the title and company in it are the
  posting's author's: they go in on one line, cut to the length of a name, the
  title in quotes (`inSentence`).
- A chat that was open before an update holds the skill without `cv.md`. The
  first command that refreshes the files tells it which to read again.
- A role may hold a CV to send and one that waits at the same time, so what
  reads a role's drafts says which of the two it means (`drafts`, `for_review`).
- The buttons use the links the assistants document (`claude-cli://open`,
  `codex://new`). They type the sentence in and leave sending it to the person.
  Where no app takes the link nothing opens, so the sentence stays under them.
- `backend/tests/test_cv_draft_review_db.py` holds the rules,
  `test_cv_instructions.py` what the skill may tell an assistant to run, and
  `dashboard/tests/ux/cv-flow.spec.ts` the way from a posting to a CV ready to
  send.

## Alternatives considered

- **Keep the file as the person's draft, and ask at Applied which one went.** The
  question comes weeks after the reading, about files the person may not tell
  apart.
- **Refuse a draft while the person has a chosen CV.** Changing a CV they already
  chose is a common request, and the refusal would leave the new file on their
  computer with no way onto the role but by hand.
- **Let the assistant choose when the person says so in the chat.** The one thing
  that marks a CV as theirs would then rest on a model's reading of a
  conversation.
- **A state that says the assistant is working.** Nothing tells the engine when
  one starts, stops or gives up, so the state would be a guess that can stay for
  ever.
