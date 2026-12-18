# 0058: A role's own family leads a figure borrowed from another family

## Context

Our estimate asks three providers in turn: stored per-level rows, the seed on a
rung, and our dataset's base. Within one source the widest answer led, so a
total beat a base whatever family each was for.

The seed (`seed_median_usd` on a rung) is one figure per company and rung,
read from the company row or its engineering ladder: the reference family's
pay. Our dataset holds a base per family. For a senior designer or recruiter at
a company whose dataset prices their family, the seed's total therefore beat
their own family's base, and they were shown the engineering rung's figure
with nothing saying it was borrowed.

`docs/pay.md` rules out a pay multiplier per family: a family with no row of its
own borrows another family's and is labelled `cross_family`.

## Decision

- The seed says which family it is (`detail.family`, the reference family) and,
  for a role of any other family or of none, that it is borrowed
  (`detail.borrowed`, and "borrowed from" in its provenance), as a borrowed
  stored row already does. The figure is the rung's own: borrowing labels it,
  never scales it.
- Within one source an answer for the role's own family leads any borrowed
  answer, so a family's own base outranks a borrowed total. Among answers of
  the same standing the widest still leads.

## Consequences

- A designer or recruiter at a company whose dataset prices their family sees
  that family's base and no total; a family with no row still gets the seed's
  total, labelled borrowed. An engineer's estimate does not move.
- Fewer roles show an estimated total: a base-only estimate builds one base
  segment in the package and no bonus or equity.
- The rule holds for every provider of a source, including a stored row read
  from the reference family.
- `docs/pay.md` (RoleBand's own estimate, Rules) states it;
  `tests/test_estimate_family.py` enforces it, with the engineering role as the
  control.

## Alternatives considered

- **Label the seed borrowed and keep the widest answer leading.** Honest, but a
  designer would still see the engineering total while their own family's row
  sits unused.
- **Stop the seed pricing any family but the reference one.** A family with no
  row of its own would lose its only estimate instead of reading a labelled
  borrowed one.
- **Scale the seed per family.** A per-family pay multiplier, which
  `docs/pay.md` rules out.
