# 0076: An assistant leaves notes on a CV, and a score

An assistant saves with a role what it knows of the CV it makes: what is still
open, what the person told it, how each thing the posting asks stands in the CV,
and a score. How its draft waits for the person is
[0074](0074-an-assistants-cv-waits-for-the-person.md).

## Context

A CV is made in a conversation that people leave half done. They come back days
later, often in a new conversation that read none of the last one, and the
engine cannot see either. The role shows a draft and nothing of what was asked,
answered or found lacking.

What an assistant writes about a CV can also be wrong in ways the person will not
notice: a requirement the posting does not have, or a line their CV does not.

## Decision

- `pursuits.save_cv_notes` keeps one set of notes per pursuit
  (`pursuit_cv_notes`), replaced whole by each save against the revision read
  (`if_revision`). `pursuits.cv_notes` reads them. It is an operation of its own,
  not a part of `pursuits.draft_cv`: the questions come before there is a draft.
- Every quote is looked up. What the posting asks must be in the posting's text,
  and a line of the CV in the file the notes name, whose page is then kept with
  it. One that is not there refuses the save and is named by its place in the
  notes. Letters and digits are compared, in one case, so a line break, a
  hyphenation, a quote mark or another sign changes nothing, and a changed letter
  or number does. A quote may begin or end inside a word, since the text of a PDF
  can run two words together. A number keeps its point, comma and minus, and is
  never matched by a part of a longer one, nor two numbers with a sign between
  them by one, so 3-5 is not 35; a quote may start after the minus, which may be
  a list's dash. The page finds the same lines by the same rules
  (`cvMarks.ts`), and `backend/tests/fixtures/cv_quotes.json` holds the two equal.
- To look a line up, the engine reads the words of an assistant's own draft on the
  role (`tracker/agents/document_text.py`): a PDF with pypdf, a Word file, plain
  text. It reads them for that check alone, keeps none, and is bounded in pages,
  size and time. It never reads a file the person keeps of their own, nor the CV
  they gave for their background ([0030](0030-an-operation-may-read-a-file-the-person-names.md)).
- A file whose words cannot be read, such as a scan, is said to be not checked. It
  refuses neither the notes nor the draft.
- The score is the judgement of a reader that did not write the CV, 0 to 100 in
  fives, given to the draft and to the person's usual CV together. It says how well
  a CV shows what the posting asks, and nowhere that it is a chance of an interview.
  It belongs to one draft: a draft in its place has none until it is read too. The
  engine cannot tell who gave it, so that rule is the skill's (`cv.md`).
- The person's page shows the questions, the points and the score. Choosing a CV
  never waits for any of them.
- The notes hold the person's words, so both operations need the pipeline and the
  background shared. A save's answer, its Activity row and its refusals hold none
  of those words, since receipts and rows outlive the notes.

## Consequences

- The app sets out to show what the notes say and judges none of it. A quote being
  real does not make its point right.
- A number in fives is as fine as it goes: two readers of one CV differ by about
  that much.
- What the person told it is true for every role, so it is kept apart from the notes
  of one and never replaced with them
  ([0088](0088-what-you-tell-an-assistant-is-kept-for-every-role.md)).
- `backend/tests/test_cv_notes_db.py` holds the rules, and `test_cv_instructions.py`
  that the skill's example is one the engine takes.

## Alternatives considered

- **Count the words the CV shares with the posting.** It rewards repeating the
  posting, which is what an honest CV should not do.
- **Let the assistant score the CV it wrote.** It has every reason to find it good.
- **Trust the quotes.** The person reads them as their own CV and the employer's own
  words, and would have to look each one up to know better.
- **Read every CV the engine holds.** The check needs the draft alone.
