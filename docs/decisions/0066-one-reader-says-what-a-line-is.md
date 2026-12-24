# 0066: One reader says what each line of a posting is

## Context

A posting's headings and lists are the way a person scans it. Employers write
them in many ways: heading tags, bold lines, underlined lines, capitals, lines
with no mark above a list. Which way does not follow the provider: one board
holds them all, often in one posting. Rules written per provider therefore fix
one employer and miss the next, and a screen that guesses the shape back from
plain text cannot tell a heading from the first item of its list.

## Decision

- One reader (`connectors/detail/structure.py`) says what each line is, for every
  source. A connector names the text the source sent (`markup`, `text_fields`)
  and nothing about how it is written.
- A line is read by its part in the text. A heading is a short line that stands
  out from its neighbours and has something under it. With no mark, a line is a
  heading when it stands right above a list, or when it is a phrase many
  employers mark as one (`heading_phrases.json`, learned from the postings that
  do by `scripts/learn_heading_phrases.py`).
- The kinds are stored beside the words, in each section's `lines`, and change no
  word. Whatever reads the words (search, pay, skills, duplicates, the agent
  commands) reads them without the kinds.
- A source that sends plain text with no sign in it gets no kinds, and the screen
  reads its shape from the words, as it does for a posting read before kinds were
  kept.
- Each scan counts how many postings showed a heading and a list, and a source
  that falls under half its usual share is noted for a maintainer
  (`workflows/posting_structure.py`), never as a scan problem: the postings were
  read in full.

## Consequences

- A new way of writing a heading is taught once and holds for every provider,
  with its case in `tests/test_posting_structure.py`.
- Stored postings gain their kinds as they are read again. No migration and no
  rewrite of rows; `scripts/refetch_descriptions.py` does it sooner for one source.
- Keeping words the parser used to drop or run together (a heading straight above
  another, a list inside an item) does change the text of the postings that have
  them, so those are fingerprinted and embedded again. Until two postings in the
  same words have both been read again they can be linked as related roles; the
  link goes when the second one is.
- Two connectors still split sections at bold lines of their own (Eightfold,
  Microsoft). That decides where a section starts, not what a line is: the
  sections those postings are stored and compared by stay as they are.
- The phrase list is as good as the postings it was learned from, so it is
  thinner outside English. It is read last, for a line with no other sign.

## Alternatives considered

- **A rule per provider.** Each covers the employers seen while it was written,
  and the same case comes back on the next provider.
- **Better guessing on the screen.** The signs are gone by then: bold, list tags
  and line breaks are not in the stored words.
- **Store the employer's HTML and draw it.** It brings the employer's layout and
  styles, needs sanitizing at every reader, and still leaves a bold line a bold
  line, not a heading.
- **Make every bold heading a section of its own.** It changes the words and
  sections every stored posting is compared by, and re-reads the whole corpus, for
  a difference the kinds already show.
