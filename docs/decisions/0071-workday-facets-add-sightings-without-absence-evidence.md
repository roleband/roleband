# 0071 — Workday facets add sightings while closure authority is withheld

## Context

Workday's CXS listing caps a search at 2,000 results. A location term can hit
the window while the tenant still has matching postings. The same response
can list filters that reveal those postings. A posting can have several
values for one filter, or none, and the tenant can omit available values from
its response. The facet counts can therefore add up to the window even when a
search by each value would leave postings unseen.

## Decision

When a location search hits the window, read the reachable parent rows and
then follow facets from that search under a shared per-source request budget.
Each child keeps the location term and contributes its reachable rows before
any further refinement. Requests use the adapter's existing HTTP
policy and take turns on the actual CXS host. Discovery probes keep their
short parent walk. All rows use the ordinary requisition identity and detail
selection.

Compare the reachable parent identities with the facet leaves before merging
coverage across location terms. The comparison can detect holes in the split.
Closure requires independent evidence for postings outside the parent's
window too. CXS supplies no exact count for that parent, so a saturated
Workday search stays `truncated` even when its leaves account for every
reachable parent posting.

## Consequences

- Saturated reads can add sightings without advancing misses for unseen jobs.
- Ordinary uncapped reads retain closure when their own counts reconcile.
- Only configured location terms supply pagination tuning history. Workday
  controls the facet values and can change them between reads.
- Faults in a required page and exhausted request budgets flow through the
  existing drift, refusal and truncation rules.

## Alternatives considered

- Replacing the parent with the facets would lose uncategorized postings the
  parent can still serve.
- Treating a matching facet sum or a clean sample as proof would put unseen
  roles at risk of false closure.
