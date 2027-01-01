# 0087: An application keeps the posting as it read when it was recorded as sent

## Context

An application keeps the exact CV and cover letter that went
([0047](0047-a-role-keeps-every-cv-and-letter-it-sent.md)), and an assistant can
read them ([0053](0053-an-assistant-reads-what-a-role-sent.md)). The other half,
what the employer asked for, is held once, on the job, and every scan writes the
employer's edits over it. By the time of an interview the posting may name another
title, other duties and other requirements, or be gone from the employer's site,
and nothing says what the person answered.

## Decision

- **The application keeps the posting's title, text and sections** as RoleBand held
  them at the moment the send was recorded (`sent_at`), on its own
  `pursuit_submissions` row. One function, `submit_drafts`, writes them for both ways
  of sending: the person's move that applies, and Mark as sent.
- **It is named by that day, never as what the person applied to.** RoleBand knows when
  a send was recorded, not when the person pressed the employer's button, so the reader
  says "The posting as it read on" that day.
- **It never changes, and it goes with the send.** No scan, repair or later send
  touches it. Taking the send back, or undoing the move that made it
  ([0080](0080-an-undo-takes-back-a-whole-move.md)), deletes the row and the copy with
  it; sent again, the application keeps the posting as it reads then.
- **What was kept is one of three things, and each is said.** `kept`; `no_text`, the
  title alone, for a posting whose text was not read by then; `not_kept`, for an
  application recorded with no copy. The last is never answered with the posting as it
  reads now, on screen or to an assistant.
- **Nothing is filled in.** The migration adds empty columns. The job's present words
  may differ from the ones the person applied to, and nothing could tell which do.
- **The person reads it where they read what they sent**: the reader of a sent CV or
  letter turns to the posting of that send.
- **An assistant reads it with `pursuits.sent_posting`**, while the person shares both
  their pipeline and postings. That a posting was applied to is private, and its words
  are a posting's. The person's background is not needed, since the copy holds none of
  it.
- **The role's first send answers for the application** when an assistant names none. A
  CV goes with the application and a letter may be marked as sent weeks later, after the
  employer rewrote the posting: the letter's send is the newer, and its words are not the
  ones the person applied to. The answer lists the role's other sends, and each is read by
  name.
- **Going back refuses to lose one.** The migration's downgrade raises while any
  application holds a copy.

## Consequences

An application marked as sent days after it went keeps the posting of the day it was
marked, and says that day. A role applied to again after an ending answers with its first
application until the later one is named.

An application RoleBand records with no CV or letter makes no submission, so it keeps
no posting.

Each application holds one posting's text more. The lists of documents carry only what
was kept, never the words, so they cost no more to read.

`backend/tests/test_sent_posting_db.py` holds the rules: the employer's edit after both
ways of sending, a letter marked as sent after it, a send taken back and a move undone,
the three states, the sharing choices and the migration both ways.
`DocumentsSection.test.tsx`, `job-detail.spec.ts` and `cv-flow.spec.ts` hold the reader.

## Alternatives considered

- **Keep every version of every posting.** It answers this question and many nobody
  asks, for every posting scanned rather than the few applied to.
- **A table of its own.** It would hold one row per submission and live and die with it,
  so it adds a join and a second thing to delete.
- **Point at a stored version by its hash.** The job keeps the hash of its text, not the
  text a hash once named.
- **Answer with the latest send.** It is the newest CV or letter, but it can keep a
  posting rewritten after the person applied.
- **Show today's posting for an older application, marked as such.** A reader preparing
  for an interview would take it for what they applied to, which is the mistake this
  prevents.
