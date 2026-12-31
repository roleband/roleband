# 0059: A title in German, Spanish or Chinese names its family

## Context

A posting's family comes from its title, by the keywords in
`backend/tracker/taxonomy/roles.py`. Its department or team decides only when
the title names no family or only software engineering, and then by English
domain phrases ("data engineering", "information security"). A posting with
no family never reaches a Board, whatever the person tracks. Employers in
Germany, Spain, Latin America, China and Taiwan title many roles in their own
language ("Softwareentwickler (m/w/d)", "Jefe de Producto"), and the app
itself ships in Spanish and Chinese. Such a title names no family, and a
department in the same language names none either, so the posting is hidden
from everyone while the same role titled in English shows.

## Decision

- The families most people track carry their titles in German, Spanish and
  Chinese (simplified and traditional) beside the English ones: engineering
  management, product management, technical program management, program and
  project management, software engineering, data science and data engineering.
  Spanish has no common title for technical program management, so it has none
  there.
- They are keywords like the English ones, in the same group and the same
  precedence: a German product manager files where an English one does. Each
  translates a role the English keywords already name. No language gets a word
  the English list leaves out, such as a bare "developer", "Entwickler" or
  "desarrollador", which name a business developer as often as a software one.
- A title is matched with its accents taken off and a gender ending dropped
  ("Leiter:in", "Entwickler*in", "Jefe/a", "Ingeniero(a)"), so one keyword
  covers every spelling of the role. A Chinese keyword matches wherever it
  stands, since Chinese writes no space between words.
- A title in another language, or one naming another family in these, still
  names no family. Adding a language or a family is adding its keywords
  here, with a test per language.

## Consequences

- German, Spanish and Chinese postings for those roles reach the Boards that
  track them, with the level and place rules every posting gets.
- Search reads a query by the same table (`roles.classify_role`), so a query
  in one of these languages narrows to its family too, and the words it was
  read from leave the query's remainder (`roles.keyword_spans`).
- A dual title keeps its second role in any of these languages as in English:
  "Software Engineer, Jefe de Producto" is product management, because the
  team rule knows their role nouns.
- The lists are short and hand-kept; a spelling they miss files as no family,
  as an English one would. `backend/tests/test_enrich.py` holds a title per
  language and family with its English control, and the false friends that
  must stay out.

## Alternatives considered

- **Translate the title first.** A translation step is a model or a
  dictionary at collection time for every posting, and collection calls no
  model ([architecture](../architecture.md#intelligence)).
- **File an unknown title by its description.** The description is fetched
  only for postings that pass the scope gate, after the family has decided.
- **Admit a posting with no family to every Board.** It would show everyone
  the store and warehouse roles filed in no family on purpose
  (`roles.is_frontline_associate`), and any role no family names.
