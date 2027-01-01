# 0082: A posting's own words say where the job is

## Context

Remote, hybrid or on-site came only from a field the careers site fills in. Many
sites leave it empty, and where the posting also says it in words, the two
sometimes disagree, usually because the field was never updated or has no value
for a mix of days. People filter by this answer and give top picks rules on it.

## Decision

- Six plain clues in the posting decide, over the site's field: a place that says
  it, the title, a #LI tag, a labelled line ("Work location: Remote"), "this role
  is ...", and the days asked for in the office.
- Clues that contradict each other give `unclear`, shown as "Unclear". It is not
  "not stated": the posting does say something. On-site for some days of the week
  is hybrid, not a contradiction.
- With no clue the site's field stands, and a city alone never decides.
- Only postings whose text reads as English are read.
- The site's field is kept beside the answer, so a change to the reader reaches
  stored postings without asking any site again.
- `unclear` never rules a posting out of top picks by itself.

The rules are in [field-authority.md](../field-authority.md#workplace).

## Consequences

- More postings have an answer, and a person who filters by Remote no longer gets
  the ones whose text asks for days in the office.
- An answer read from words can be wrong, and looks like any other. The mistakes
  known when the clues were chosen are tests marked as expected failures in
  `backend/tests/test_workplace.py`.
- The Remote filter leaves out a posting that says both remote and hybrid. It is
  found under Unclear.
- The posting inventory holds no text, so it holds the site's field. A posting is
  decided on its words when a scan reads it, and one top picks would admit on the
  field alone is stored with its text, so nothing later decides without it.

## Alternatives considered

- **Read every phrase about remote or office work.** It finds more postings and is
  wrong more often: most such phrases describe a team, a product or a perk.
- **The site's field first, the words only where it is empty.** It keeps the
  field's mistakes where the posting plainly says otherwise.
- **The most frequent or the strongest clue wins a contradiction.** It turns a
  posting nobody can place into a confident answer.
- **A language model.** It costs gigabytes of memory and seconds a posting for a
  fact most postings state in a few fixed forms.
