# 0066: A role listed again before its old posting's closing is confirmed is a repost

## Context

A posting closes on its second complete miss, and `closed_at` is the time of
that second one. An employer can take a posting down and list the role again
under a new id between the two. `closed_at` then falls after the new posting
appeared, so on its own it cannot tell a repost from two postings listed at
once.

`last_seen` cannot settle it. A discovery probe does not stamp the open postings
it sees, a scan does not stamp one outside the person's scope, and one scan
stamps its own postings moments apart.

## Decision

- **The first miss says when the old posting was gone.** Once its closing is
  confirmed, it counts as gone from its last sighting if that miss came before
  the new posting appeared, or in the run that first listed the new one. A
  posting the inventory held before a scan stored it appeared at that earlier
  sighting.
- **Nothing is decided while the closing is unconfirmed.** One miss is not a
  closing, and the posting may come back. The closing has the pair read again.
- **The ordinary scoring rules still judge the pair**, as for any repost: title,
  text, places and posted range, and the place a board names as each posting's
  own.

## Consequences

- Pairs that would have waited in the review queue as duplicates link on their
  own as reposts.
- The link appears at the closing, a day or more after the new posting.
- A role found again by a probe, whose old posting only a later scan missed,
  stays unlinked or in review though it may be a repost.

## Alternatives considered

- **Also count a first miss that came after the new posting appeared.** It links
  more pairs, but the two may have been listed side by side until then.
- **Compare `last_seen` alone.** Two postings one scan listed together would
  read as a repost.
- **Leave such pairs overlapping.** The role loses its history each time an
  employer replaces a posting within a day or two.
