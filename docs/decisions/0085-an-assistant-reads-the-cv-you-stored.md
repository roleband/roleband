# 0085: An assistant reads the CV you stored

An assistant may read back the file the person gave about themselves, while they
share their background. How the file is taken and kept is
[0030](0030-an-operation-may-read-a-file-the-person-names.md).

## Context

A person gives their CV once, at the setup of Top picks, and RoleBand keeps the
file. 0030 let nothing return it: an assistant had the reading, a summary. A CV
for one role is not made from a summary, since every employer, date, number and
result in it has to come from the person's own files. With no CV chosen or sent on
any role yet, the assistant asks for the same file again.

An assistant already reads the CVs a role holds
([0053](0053-an-assistant-reads-what-a-role-sent.md)), which say as much of the
person as this file does.

## Decision

- `background.document_file` reads the stored file in base64 parts bounded by the
  caller's tool tier, each naming the file's size and SHA-256. The CLI's `--output`
  joins them, checks them against that hash and writes the file whole. The shapes
  and the read are those of `pursuits.document_file` (`file_parts.py`); a part asked
  for under another hash is refused (`revision_conflict`).
- It needs the background (`candidate`) shared with assistants and nothing else.
  Not shared, every part is refused (`category_disabled`).
- With no `document_id` it answers the file named by the newest reading that names
  one still held, or the last file stored when no reading does. A reading corrected
  in conversation names no file, and the file it corrects is still the one the
  person agreed to, not another they stored and never confirmed.
- The manifest says when the person first gave the file (`added_at`), since it may be
  an old CV or a LinkedIn export; the same file given again keeps that date. The skill tells them which file it works from and
  that day, and asks whether it is still current.
- A file that is gone from the disk is refused as such (`not_found`, reason
  `file_missing`), never answered empty. A removed one is not found. The stored name
  and folder are in no answer.
- The skill (`cv.md`) reads it after a file given in the chat and after a CV the
  person chose or sent, which are nearer to what they would send now, and before
  asking them.

## Consequences

- The file reaches the assistant's model provider when an assistant reads it, as the
  person's CVs on a role do. Both need the profile shared; the CVs on a role need the
  pipeline shared as well ([SECURITY.md](../../SECURITY.md#the-security-model)).
- It covers every stored file, whenever the person gave it, with no new question to
  those who share their profile already. The release notes say so to them, and setup
  says so when it takes a file.
- RoleBand still never parses the file. No dashboard route returns it.
- `backend/tests/test_background_file_agent_db.py` holds the parts, the refusals and
  the category, and `test_cv_instructions.py` the order in which the skill looks for
  a CV.

## Alternatives considered

- **Keep asking for the file.** The promise stays simple, but the person is asked for
  what they gave, by an assistant that can see it is stored.
- **A fuller reading in place of the file.** A second copy of the CV in the engine's
  own shape, which can be wrong or out of date where the file is not.
- **A switch of its own.** The CVs on a role are as private, and the profile is what
  opens them too; a second switch would suggest a difference there is not.
