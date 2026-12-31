"""The in-memory comparison gives the answer of comparing every pair by hand."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

from tracker.semantic.nearest import _BLOCK, VectorTable

K = 5
#: More postings than one block holds, so the edges between blocks are read too.
COUNT = 2 * _BLOCK + 40


@pytest.fixture(scope="module")
def corpus():
    """Ids out of order and with gaps, some companies smaller than K, one with
    nothing open, vectors of any length."""
    rng = np.random.default_rng(11)
    ids = [int(i) for i in rng.permutation(np.arange(1, 4 * COUNT, 4))[:COUNT]]
    company = {i: f"co{int(c)}" for i, c in zip(ids, rng.integers(0, 150, COUNT), strict=True)}
    is_open = {i: bool(rng.random() < 0.7) and company[i] != "co3" for i in ids}
    vectors = rng.normal(size=(COUNT, 16)).astype(np.float32) * rng.uniform(0.1, 9, size=(COUNT, 1)).astype(np.float32)
    table = VectorTable([(i, company[i], is_open[i]) for i in ids], 16)
    table.fill(ids[:300], vectors[:300])
    table.fill(ids[300:], vectors[300:])
    unit = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    cosine = unit @ unit.T
    score = {(a, b): float(cosine[x, y]) for x, a in enumerate(ids) for y, b in enumerate(ids) if a != b}
    return ids, company, is_open, score, table


def _by_hand(corpus, source: int) -> dict[str, list[int]]:
    ids, company, is_open, score, _table = corpus
    ranked = sorted((n for n in ids if n != source and is_open[n]), key=lambda n: -score[source, n])
    return {
        "within": [n for n in ranked if company[n] == company[source]][:K],
        "cross": [n for n in ranked if company[n] != company[source]][:K],
    }


def test_the_nearest_of_every_posting_in_each_scope(corpus):
    ids, _company, _open, score, table = corpus
    found: dict[int, set[int]] = {i: set() for i in ids}
    for source, neighbour, cosine in zip(*table.nearest(ids, K), strict=True):
        assert neighbour not in found[source], "a neighbour is listed once"
        assert cosine == pytest.approx(score[source, neighbour], abs=1e-6)
        found[source].add(neighbour)
    for source in ids:
        by_hand = _by_hand(corpus, source)
        assert found[source] == {*by_hand["within"], *by_hand["cross"]}


def test_an_arrival_displaces_exactly_the_postings_whose_lists_change(corpus):
    ids, company, is_open, score, table = corpus
    arrivals = set(ids[:_BLOCK + 20])
    within: dict[int, float] = {}
    cross: dict[int, float] = {}
    changed = set()
    for source in ids:
        old = [n for n in ids if n != source and n not in arrivals and is_open[n]]
        for scope, same in ((within, True), (cross, False)):
            kept = sorted((score[source, n] for n in old if (company[n] == company[source]) is same), reverse=True)[:K]
            if len(kept) == K:
                scope[source] = kept[-1]
        if arrivals & {n for scope in _by_hand(corpus, source).values() for n in scope}:
            changed.add(source)
    assert 0 < len(changed) < len(ids)
    assert table.displaced(arrivals, within=within, cross=cross, listed=[], tolerance=0)[0] == changed


def test_a_posting_that_already_lists_the_arrival_is_not_displaced_by_it(corpus):
    ids, *_rest, table = corpus
    arrival = next(i for i in ids if corpus[2][i])
    others = [i for i in ids if i != arrival]
    assert table.displaced({arrival}, within={}, cross={}, listed=[], tolerance=0)[0] == set(others)
    listed = [(source, arrival) for source in others[1:]]
    assert table.displaced({arrival}, within={}, cross={}, listed=listed, tolerance=0)[0] == {others[0]}


def test_a_posting_left_out_is_not_displaced_and_still_arrives():
    table = VectorTable([(1, "apple", True), (2, "meta", True), (3, "google", True)], 2)
    table.fill([1, 2, 3], np.array([[1, 0], [1, 0], [1, 0]], dtype=np.float32))
    tie = {1: 1.0, 2: 1.0, 3: 1.0}
    found, close = table.displaced({1, 2}, within={}, cross=tie, listed=[], leave_out={1, 2}, tolerance=1e-6)
    assert (found, close.tolist()) == (set(), [[3, 1], [3, 2]])
    found, close = table.displaced({1, 2}, within={}, cross={}, listed=[], leave_out={1, 2}, tolerance=1e-6)
    assert (found, close.tolist()) == ({3}, [])


def test_a_closed_arrival_displaces_nothing(corpus):
    ids, _company, is_open, _score, table = corpus
    closed = {i for i in ids if not is_open[i]}
    assert table.displaced(closed, within={}, cross={}, listed=[], tolerance=0)[0] == set()


def test_an_arrival_too_close_to_tell_is_named_with_its_posting():
    table = VectorTable([(1, "apple", True), (2, "meta", True), (3, "google", True)], 2)
    table.fill([1, 2, 3], np.array([[1, 0], [1, 0], [0, 1]], dtype=np.float32))
    tie = {1: 1.0, 3: 0.5}
    found, close = table.displaced({2}, within={}, cross=tie, listed=[], tolerance=1e-6)
    assert (found, close.tolist()) == (set(), [[1, 2]])
    # A list with room takes the arrival, whatever it scores.
    found, close = table.displaced({2}, within={}, cross={3: 0.5}, listed=[], tolerance=1e-6)
    assert (found, close.tolist()) == ({1}, [])
    found, close = table.displaced({2}, within={}, cross=tie, listed=[(1, 2)], tolerance=1e-6)
    assert (found, close.tolist()) == (set(), [])


def test_ordinary_vectors_warn_of_nothing(corpus):
    """An arithmetic warning would read as a corrupt vector."""
    ids, *_rest, table = corpus
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        table.nearest(ids, K)
        table.displaced(set(ids[:40]), within={}, cross={}, listed=[], tolerance=0)


def test_no_open_posting_leaves_every_list_empty():
    table = VectorTable([(1, "apple", False), (2, "meta", False)], 2)
    table.fill([1, 2], np.array([[1, 0], [0, 1]], dtype=np.float32))
    assert table.nearest([1, 2], K) == ([], [], [])
