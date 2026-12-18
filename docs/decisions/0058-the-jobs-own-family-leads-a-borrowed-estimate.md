# 0058: A role's own family leads a figure borrowed from another family

## Context

Our estimate asks three providers in turn: stored per-level rows, the seed on a
rung, and our dataset's base. Several of them can answer one role, and one
answer becomes the headline.

The seed (`seed_median_usd` on a rung) is one figure per company and rung, read
from the company row or its engineering ladder: the reference family's pay, a
total. Our dataset holds a base per company, family and band. So a senior
designer at a company our dataset prices for design is answered twice: by the
reference family's total and by design's own base.

A rule that lets the widest answer lead picks the total, which shows a designer
or a recruiter the engineering rung's pay. `docs/pay.md` rules out a pay
multiplier per family: a family with no row of its own borrows another family's
and is labelled `cross_family`.

## Decision

- The seed says which family it is (`detail.family`, the reference family) and,
  for a role of any other family or of none, that it is borrowed
  (`detail.borrowed`, and the family slug in its provenance), as a borrowed
  stored row does. The figure is the rung's own: borrowing labels it, never
  scales it.
- Within one source an answer for the role's own family leads any borrowed
  answer, so a family's own base outranks a borrowed total. Among answers of
  the same standing the widest leads.

The selection rules themselves are in
[pay.md](../pay.md#rolebands-own-estimate).

## Consequences

- A designer or recruiter at a company whose dataset prices their family sees
  that family's base and no total; a family with no row gets the seed's total,
  labelled borrowed in the estimate's `detail` and provenance, which the API
  and agents read. An engineer's estimate is the seed's, unlabelled.
- Fewer roles show an estimated total: a base-only estimate builds one base
  segment in the package and no bonus or equity.
- The rule holds for every provider of a source, including a stored row read
  from the reference family.
- `docs/pay.md` (RoleBand's own estimate, Rules) states it;
  `tests/test_estimate_family.py` enforces it, with the engineering role as the
  control.

## Alternatives considered

- **Label the seed borrowed and let the widest answer lead.** Honest, but a
  designer sees the engineering total while their own family's row sits
  unused.
- **Stop the seed pricing any family but the reference one.** A family with no
  row of its own has no estimate at all instead of a labelled borrowed one.
- **Scale the seed per family.** A per-family pay multiplier, which
  `docs/pay.md` rules out.
