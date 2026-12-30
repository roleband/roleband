# 0076: A company on another's board merges into it

## Context

A company can stop having a job board of its own because another company, its
parent as a rule, lists its roles. SpaceXSI, followed here as SpaceXAI, is one:
the Greenhouse board `xai` answers "no such board", and its roles are on
SpaceX's board, tagged with a program. Pointing the old company at that board
would show every SpaceX role under it, and show each role twice to anyone who
follows both. Leaving it alone rings "careers page gone" for a page that will
not come back.

The search for a moved board could not say any of this. It read a careers page
only when the page itself was a job board, and guessed from the company's name,
which never reaches a parent's.

## Decision

- **The company is merged into the one that lists its roles**
  (`company_catalog.MERGED_COMPANIES`). It leaves the catalog, the discovery
  list and the directory. Its names become aliases of the other company, so
  searching any of them finds that one.
- **A follow passes on once** (`company_store.follow_merged_companies`): the
  other company is followed and the merged one unfollowed. The person's own
  choices win. Nothing passes on from a company they do not follow, hid, or
  pointed at another board, and where they turned the other company off, both
  stay as they are and the notice stays for them to answer. Turning "every
  other company" off is no choice about one company, so it holds nothing back.
- **Nothing the merged company holds is moved, closed or deleted.** Its slug is
  never given to another company: adding one by that name adds the company that
  lists the roles. Its name, ladder and pay stay readable for the postings kept
  under it, and calendar invites naming it still find an application there.
- **The search for a moved board reads the page's links**
  (`ats_detect.detect_links`), the board the company already reads aside. One
  board linked is offered; two are none. The links are read only in that search,
  not when a company is added by its address.
- **A link is no proof of whose board it is.** Pages link to partners and
  portfolio companies too, so a linked board moves the company on its own only on
  the evidence a guessed name needs, and a guess that shows more of the company's
  roles is the answer instead.
- **A linked board that is another company's is only offered, never followed
  without asking** (`company_store.company_on_board`), and the offer says whose
  it is and that all of its roles would show here. This narrows
  [0035](0035-a-moved-careers-page-is-followed-without-asking.md), where a page
  naming a board with overlapping roles moves the company: a parent's board
  overlaps by nature.

## Consequences

- Following the merged company alone is no longer possible: the person sees all
  of the other company's roles that fit their radar.
- An application at the merged company stays on its old posting. The role listed
  again belongs to another company, so duplicate detection does not link the two.
- A top picks rule that avoids the merged company does not cover the roles listed
  again: avoiding all of the other company would be more than the person said.
- The company that takes the roles needs its own identity, ladder and pay facts
  in the dataset; until then `backend/tests/fixtures/atlas_gaps.json` lists it.
- `tests/test_merged_companies.py` holds the choices that must not be overruled,
  and `tests/test_board_moves.py` the same linked board with and without another
  company on it.

## Alternatives considered

- **Read only the tagged roles, as a company of its own.** The tag is one
  employer's custom field, and the parent would have to leave those roles out to
  avoid showing each twice, so two companies would depend on one filter.
- **Move the merged company's postings to the other company.** Postings and
  their history are keyed by company and id; rewriting them changes a record
  that cannot be rebuilt, to save a person one look at an older posting.
- **Move to a linked board like any other.** The overlap that proves a move
  between a company's own boards is also what a parent's board shows.
