# 0078: The job a title names decides its family

## Context

A title names a job and, as often, something else: the team, the product or the
customer the job is for, or the person it assists. Any of them can carry a word
that names a family. "Director of Product Marketing", "Principal, HR Business
Partner, Applied AI" and "Executive Assistant to SVP of Product" each hold the
name of a family the job does not belong to, and "engineer" stands in titles of
every engineering discipline.

A posting has one family (`backend/tracker/taxonomy/roles.py`). It decides which
Boards show the posting, which company words read its level, and which figure its
posted range or filing goes into, so a word taken for the job can set a company's
pay for a job it is not.

## Decision

- The first part of a title that names a job decides the family, when it names a
  specific one. A generic software engineer and an engineering manager do not:
  a later part still says which kind ("Software Engineer, Machine Learning").
  Words of rank alone name no job, and neither does an organisation written
  first ("Machine Learning - Engineering Program Manager").
- Where no part decides, or a later part names a second business job ("Data
  Engineer, Project Manager"), the order the families stand in decides: the first
  whose keyword the title holds.
- "Director of Product" followed by another function leads that function.
- An assistant to an executive runs an office. Neither the executive's function
  nor their rank is the assistant's.
- An engineer whose words name a discipline that designs or tests a physical
  product is hardware. Where the words before "engineer" name only a rank or a
  kind of work, the next part says of what ("Test Engineer, Propulsion").
- An engineer of a discipline that runs a plant, a site or a supplier, or who
  runs a physical product rather than designs it, has no family of their own. The
  posting keeps the one the word "engineer" gives it, so a Board can still show
  it, and its pay, posted or filed, prices nothing.

## Consequences

- A figure rests on titles of its own job. Some keys lose their only evidence and
  go unanswered, and a key that gains filings can pass the limit at which they
  lead ([0075](0075-a-few-filings-yield-to-the-posted-range.md)).
- A posting of such a plant or site engineer still shows an estimate made for
  software when it states no pay.
- `level_base.csv` changes with the reader, so both are pinned together. The
  reader is part of the estimate fingerprint, so roles are filed again and
  re-estimated once ([pay.md](../pay.md#re-estimating)).
- `backend/tests/test_role_family_coverage.py` holds each rule with the titles it
  must not move.

## Alternatives considered

- **Reorder the keywords.** Marketing before product fixes one pair and breaks
  another: "Product Manager, Growth Marketing" is a product manager.
- **Read only the first part.** The team is the only word that says which
  engineering a "Software Engineer, Security" does.
- **File plant and site engineers in no family.** A posting with no family
  reaches no Board, and the word also names office work ("Process Engineer,
  Workforce Staffing").
