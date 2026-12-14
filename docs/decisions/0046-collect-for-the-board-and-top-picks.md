# 0046: Collect for the Board and Top picks

## Context

The Board is the set a person wants to browse. Top picks can look for a
different set of roles at the same followed companies. A source that searches
by place may need an additional listing query before RoleBand can see a match.
The assistant's daily reading limit and the number of picks the person wants
are separate decisions.

## Decision

- One scan reads each authorized source for the places either search names.
  Keep a posting if it passes either complete filter. Each filter applies
  its own role, level, location and domain requirements together. The saved
  Board projection decides what appears on the Board. Top picks uses the
  independently saved filter during setup and while on, at visible followed
  companies. Pausing stops its additional collection on subsequent scans.
- Use the posting inventory to replay fresh, still-open matches. A Top picks
  filter save admits up to 100 matches if it can acquire the run lock
  immediately. The bounded inventory pass admits Board matches first and
  uses its remaining capacity for Top picks. Replays preserve the original
  sighting and observation. They start with listing facts and become fuller
  on subsequent reads. Source policy, consent, freshness and the binding's
  closure authority still govern.
- Additional detail reads have a per-source allowance sized like the
  discovery detail budget. Board reads keep their usual allowance. A posting
  can reach the reading queue with only listing facts while its text is being
  filled. The assistant uses available evidence and keeps missing details
  unknown.
- Use the same hard rules, duplicate handling, and reading and pick limits
  for every roster size. When the daily allowance cannot cover the queue
  and roles have waited a day, reserve up to a quarter of the available
  slots, with a minimum of one, for older roles alongside the strongest
  matches. Trial runs keep their own allowance and order.

## Consequences

- A few followed companies and strict filters can yield zero picks. Setup
  can finish while there is nothing to judge, and a match can be picked when
  it appears. Counts distinguish matching roles already held from fresh
  listings that still await admission. The inventory can count only places
  and postings a source has exposed.
- A wide search can create a multi-day review queue. The engine can read
  and store candidates without sending all their text to the assistant on
  the same day. The pick budget remains a ceiling on what the user sees.
- The [Top picks architecture](../architecture.md#top-picks) describes the
  collection and queue contracts. The pipeline, scope and queue tests cover
  independent filters, bounded detail reads, inventory replay and overload.

## Alternatives considered

- Separate scans for Top picks would duplicate listing traffic, provider
  pacing and closure decisions. One scan can share those facts.
- Storing every listed job up front would spend detail and storage on roles
  outside both searches. The posting inventory already holds the minimal
  facts needed to revisit them.
