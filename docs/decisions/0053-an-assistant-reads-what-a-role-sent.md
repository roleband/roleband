# 0053: An assistant reads what a role sent, and what it was made from

[Decision 0072](0072-an-assistants-cv-waits-for-the-person.md) replaces the last
point below: an assistant may put a CV it made on a role, where it waits for the
person to choose it.

## Context

A person tailors a CV and a cover letter for a role from what they told
setup about themselves: the reading of their background
([0030](0030-an-operation-may-read-a-file-the-person-names.md), kept in
versions by `tracker/picks/background.py`). When an employer answers, or an
interview comes, the assistant helping them needs the exact files that went
and the reading they came from: a reading changes as the person's story
changes, and a CV made from last month's says what last month's said.
[0034](0034-a-role-keeps-the-cv-sent-with-it.md) and
[0047](0047-a-role-keeps-every-cv-and-letter-it-sent.md) kept a role's files
for the person's dashboard alone.

## Decision

- A document names the evidence it was made from:
  `pursuit_documents.background_version`, the version of the reading of the
  person's background that stood when the person kept the file. It moves
  with the row into its submission, so each copy that went names its own,
  and a newer reading never rewrites it. A file kept with no reading, or kept
  before the column, names none: what stood is not guessed. Removing the
  background clears the name (`ON DELETE SET NULL`); the files stay.
- Two read operations reach a role's documents:
  - `pursuits.documents` lists the drafts and every application sent, with
    the copies that went, and for each file its evidence: the reading's
    version, its source (`document`, `spoken`, `minimal`), whether the person
    confirmed it, when it was saved and superseded, and the file it was read
    from when the person gave one (its name, type and size, never its bytes).
  - `pursuits.document_file` reads one file's bytes in base64 parts bounded
    by the caller's tool tier, each naming the file's size and SHA-256; the
    CLI's `--output` (client effect `file_write`) joins them, checks them
    against that hash and writes the file whole, so the bytes stay out of the
    caller's context. A part asked for under another hash is refused
    (`revision_conflict`).
- Both need the person's pipeline (`private_pursuit`) and their background
  (`candidate`) shared with assistants. A CV is made of the person's
  background, so the pursuit alone does not open it; either category not
  shared refuses the call (`category_disabled`) with nothing of the role in
  the answer. Both descriptors declare `every_class_required`, so admission
  refuses them, and `capabilities` and `describe` show them unavailable,
  while either category is withheld.
- Writing stays the person's: no operation keeps, replaces, sends, takes
  back or discards a document. The file's stored name and folder are never
  in an answer.

## Consequences

- An assistant can say which CV and letter went with each application, read
  them, and tell whether the reading behind them still stands.
- The dashboard's routes and what they answer are unchanged; the file read
  joins the agent coverage ledger as `pursuits.document_file`.
- `backend/tests/test_pursuit_documents_agent_db.py` holds the evidence, the
  parts, the refusals and the categories; `tests/test_cli_commands.py` holds
  `--output` joining a file.

## Alternatives considered

- **Copy the reading into each document.** A sent copy would keep its
  evidence after the person removed their background, against their choice
  to remove it; readings are already kept in versions, so a name is enough.
- **Name the reading on the submission only.** A draft kept today and sent
  next week would name the reading of the day it went, not the one it was
  made from.
- **The pursuit's category alone.** It would open the person's background to
  an assistant they share only their pipeline with.
- **Only the list, no bytes.** An assistant that prepares the person for an
  interview needs what the employer read, not its name.
