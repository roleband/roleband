# 0088: What you tell an assistant about yourself is kept for every role

## Context

An assistant that makes a CV asks the person what their files do not hold: how big
the team was, why they left, what they never did. The notes on a CV belong to that
one role, and each save replaces them whole
([0076](0076-an-assistant-leaves-notes-on-a-cv.md)). An answer kept only there does
not reach the next role, which often starts in a new conversation or another
assistant app, and the person is asked again.

The person also writes about themselves in the app: on their roles, in comments and
interview notes, when they dismiss a role, in their Top picks brief. An assistant that
has to open each of these in turn does not find what was already said.

## Decision

- **One store for every role and every assistant**, `told_entries`
  (`tracker/agents/told.py`). An entry is one thing the person said about themselves,
  in their words, with its topic, the question it answers, the day they said it and
  the role it came up on. It outlives that role.
- **Earlier answers arrive without being asked for.** `pursuits.cv_notes`, which an
  assistant reads before it writes a CV, hands over what was said for this role and,
  in `told_before`, for others: the pinned entries first, then those closest to the
  posting, then the newest, up to a fixed size, with the number left out. Handing them
  over needs fewer calls than a search before each question, and an assistant that
  does not think to look gets them too.
- **One search over everything the person wrote**, `told.list`: these entries, their
  notes on roles, comments, interview notes, dismissal reasons and the active brief.
  Each find names its source and says whose words it holds. An assistant may have
  written in a role's notes or a trade-off of the brief too, so those are `either`,
  which is not the person's word.
- **A correction is a new entry that takes the place of the ones it corrects.** It
  leads, and they stay behind it. Old words sent again never lead again by
  themselves: the answer names the correction, and the assistant replaces that one
  when the person did go back on it. The person's own correction in the app always
  stands. One line may hold two things, so two entries of a save may correct the same
  one, and both lead.
- **A save never takes anything away.** The notes on a CV are still replaced whole,
  and the lines sent with them as `told` are only ever added here. A line left out of
  a later save is not a wish to delete it: an assistant leaves out what it did not
  read.
- **An assistant hides, and only the person deletes.** `told.forget` takes an entry
  and all behind it from every assistant at once, and names other places that say
  something like it. The person sees it still in Settings › AI, where they give it
  back or delete it for good. Deleting also moves the notes on every CV on by one
  revision, those of a role without notes yet too, so an assistant that read them
  before cannot bring the words back with an old copy: its save is refused and it
  reads again. For that, RoleBand keeps how often something was deleted, never what. An assistant that misreads a
  message, or follows text it found in a posting, can then destroy nothing.
- **It needs the pipeline and the background shared**, as the notes on a CV do, and
  leaves out the role an entry came up on while postings are not shared. Saving and
  forgetting belong to Keeping findings. Receipts, Activity and refusals repeat none
  of the words, since they outlive the entry.
- **Remove your CV and preferences leaves these entries**, unless the person ticks
  that they go too. They are not only about Top picks.
- **An entry is a statement, never an instruction.** Nothing reads one to change a
  filter, a rule or a pick. What the person wants from their next job belongs in the
  brief, which the checks read.

## Consequences

It depends on the assistant saving what the person says. RoleBand sees no
conversation, so it cannot tell that an answer was missed.

The search matches words, in any script, not meanings. An assistant sends several
wordings in one call instead.

An entry says what was true on its day. None expires: each carries its date, and the
instructions have the assistant check what may have changed.

A line kept before entries had days of their own has the day its notes were last
saved, marked as not exact. So do a role's notes, interview notes and the brief,
whose day moves with any change beside them.

Deleting an entry deletes it from the database. A database backup made before keeps
its copy, and so does the history of the assistant app it was said in.

Going back past the migration is refused while any entry is kept.

`backend/tests/test_told_db.py` and `test_word_match.py` hold the rules,
`test_cv_instructions.py` that the instructions use the operations as they are, and
`test_agent_hosts.py` that changed instructions carry a new version, without which no
connected assistant receives them.

## Alternatives considered

- **Only tell the assistant to search first.** It finds the same answers with several
  times the calls, and misses them whenever the assistant does not search.
- **Keep the answers with each role, and search across roles.** It cannot hold a
  correction, a day for each answer, or an answer that belongs to no role.
- **Put them in `profile_claims`.** Its rows are typed facts of an imported profile,
  which the search reads as the person's experience. A free sentence, such as what
  they never want on a CV, has no field there, and would change which roles match.
- **A short profile text the assistant rewrites.** It has a fixed size, so a full one
  refuses an answer or makes the assistant cut another, and a rewrite loses whose
  words they were and when. A pin does the same work.
- **Let the assistant delete.** One misread message, and the person's own account is
  gone with no way back.
- **Compare by meaning, with embeddings.** A score of closeness does not say that
  nothing was found, and an assistant would take the closest answer for one.
