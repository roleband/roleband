"""Exact nearest neighbours over every vector at once, in memory.

Asked of Postgres one posting at a time, an exact answer reads every other
vector again for each posting. Held as one matrix (3 KB a posting), the same
comparisons are matrix products, and a whole corpus takes minutes. The vector
index would be quick too, but its answer is approximate, and it cannot say
which postings a new vector displaces a neighbour of.

No database here: `semantic.similarity` reads the vectors and writes the result.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

import numpy as np

#: Postings compared in one matrix product: 256 rows against 100,000 vectors
#: is 100 MB.
_BLOCK = 256


class VectorTable:
    """The vectors of the postings that keep neighbours. `postings` gives each
    one's id, its company, and whether it is open: only an open one may be
    offered as a neighbour. `fill` brings the vectors; until then, and for a
    posting it never names, a posting is as near to one as to another."""

    def __init__(self, postings: Iterable[tuple[int, str, bool]], size: int) -> None:
        # Open postings first, company by company: the candidates are then the
        # head of the matrix, and one company's are a slice of it, with no copy.
        ordered = sorted(postings, key=lambda posting: (not posting[2], posting[1], posting[0]))
        self.ids = np.array([job_id for job_id, _company, _open in ordered], dtype=np.int64)
        self._row = {job_id: row for row, (job_id, _company, _open) in enumerate(ordered)}
        self._offered = sum(is_open for _job_id, _company, is_open in ordered)
        codes: dict[str, int] = {}
        self._company = np.array([codes.setdefault(name, len(codes)) for _id, name, _open in ordered], dtype=np.int64)
        self._slices: dict[int, tuple[int, int]] = {}
        for row, code in enumerate(self._company[:self._offered].tolist()):
            self._slices[code] = (self._slices.get(code, (row, row))[0], row + 1)
        self._unit = np.zeros((len(ordered), size), dtype=np.float32)

    def fill(self, ids: Sequence[int], vectors: np.ndarray) -> None:
        length = np.linalg.norm(vectors, axis=1, keepdims=True)
        self._unit[[self._row[job_id] for job_id in ids]] = vectors / np.where(length > 0, length, 1)

    def _cosines(self, rows: list[int], through: int) -> np.ndarray:
        # Apple's Accelerate raises these flags on finite unit vectors whose
        # products are right, so they say nothing about the vectors.
        with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
            return self._unit[rows] @ self._unit[:through].T

    def nearest(self, job_ids: Collection[int], k: int) -> tuple[list[int], list[int], list[float]]:
        """The `k` nearest open postings of each posting, in its own company and
        in the others: three lists that go together, a posting, one neighbour of
        it and their cosine."""
        sources: list[int] = []
        neighbours: list[int] = []
        cosines: list[float] = []

        def keep(row: int, scores: np.ndarray, start: int) -> None:
            top = np.arange(len(scores)) if len(scores) <= k else np.argpartition(scores, -k)[-k:]
            top = top[np.isfinite(scores[top])]
            found = start + top
            sources.extend([int(self.ids[row])] * len(found))
            neighbours.extend(self.ids[found].tolist())
            cosines.extend(scores[top].tolist())

        rows = [self._row[job_id] for job_id in job_ids if job_id in self._row]
        for at in range(0, len(rows), _BLOCK):
            block = rows[at:at + _BLOCK]
            for row, scores in zip(block, self._cosines(block, self._offered), strict=True):
                if row < self._offered:
                    scores[row] = -np.inf
                first, last = self._slices.get(int(self._company[row]), (0, 0))
                keep(row, scores[first:last], first)
                scores[first:last] = -np.inf
                keep(row, scores, 0)
        return sources, neighbours, cosines

    def displaced(
        self,
        arrivals: Collection[int],
        *,
        within: dict[int, float],
        cross: dict[int, float],
        listed: Collection[tuple[int, int]],
        leave_out: Collection[int] = (),
        tolerance: float,
    ) -> tuple[set[int], np.ndarray]:
        """The postings an arrival now belongs among the neighbours of, and the
        (posting, arrival) pairs too close to tell, one per row.

        `within` and `cross` give the score a neighbour must beat, for each
        posting that keeps a full list in that scope; any arrival belongs in a
        list that is not full. Single precision cannot tell whether one that
        comes within `tolerance` of the score beats it: those are the pairs,
        left out for a posting that another arrival displaces anyway. `listed`
        holds the (posting, neighbour) pairs already kept, which displace
        nothing. A posting in `leave_out` is never named as displaced, and may
        still be an arrival."""
        rows = [self._row[a] for a in arrivals if self._row.get(a, self._offered) < self._offered]
        kept: dict[int, list[int]] = {}
        for source, neighbour in listed:
            if source in self._row:
                kept.setdefault(neighbour, []).append(self._row[source])
        to_beat_within = np.array([within.get(int(i), -np.inf) for i in self.ids])
        to_beat_cross = np.array([cross.get(int(i), -np.inf) for i in self.ids])
        left_out = [self._row[i] for i in leave_out if i in self._row]
        to_beat_within[left_out] = to_beat_cross[left_out] = np.inf
        hit = np.zeros(len(self.ids), dtype=bool)
        close: list[tuple[int, np.ndarray]] = []
        for at in range(0, len(rows), _BLOCK):
            block = rows[at:at + _BLOCK]
            for row, scores in zip(block, self._cosines(block, len(self.ids)), strict=True):
                to_beat = np.where(self._company == self._company[row], to_beat_within, to_beat_cross)
                reached = scores > to_beat - tolerance
                reached[row] = False
                reached[kept.get(int(self.ids[row]), [])] = False
                beaten = scores > to_beat + tolerance
                hit |= reached & beaten
                close.append((row, np.flatnonzero(reached & ~beaten)))
        pairs = [
            np.column_stack((self.ids[sources], np.full(len(sources), self.ids[row])))
            for row, near in close if len(sources := near[~hit[near]])
        ]
        return set(self.ids[hit].tolist()), np.concatenate(pairs) if pairs else np.empty((0, 2), dtype=np.int64)
