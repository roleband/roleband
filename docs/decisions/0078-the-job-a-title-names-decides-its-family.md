# 0078: The job a title names decides its family

## Context

A posting's family comes from its title, by keywords asked in a fixed order
(`backend/tracker/taxonomy/roles.py`). A keyword counts wherever it stands, so a
team, a product or a customer could decide the family over the job itself:
"Director of Product Marketing" read as product management, "Principal, HR
Business Partner, Applied AI" as machine learning, and "Executive Assistant to
SVP of Product" as a product leader. An engineer no keyword knew read as
software. The family decides which Boards show a posting, which company words
read its level, and which figure its posted range or filing goes into, so one
such title could set a company's pay for a job it is not.

## Decision

- The first part of a title that names a job decides the family, when it names a
  specific one. A generic software engineer and an engineering manager do not:
  a later part still says which kind ("Software Engineer, Machine Learning").
  Words of rank alone name no job, and neither does an organisation written
  first ("Machine Learning - Engineering Program Manager").
- Where no part decides, or a later part names a second business job ("Data
  Engineer, Project Manager"), the fixed order does.
- "Director of Product" followed by another function leads that function.
- An assistant to an executive runs an office. Neither the executive's function
  nor their rank is the assistant's.
- An engineer whose words name a discipline that designs or tests a physical
  product is hardware.
- An engineer of a discipline that runs a plant, a site or a supplier has no
  family of their own. The posting keeps the one the word "engineer" gives it, so
  a Board can still show it, and its pay, posted or filed, prices nothing.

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
