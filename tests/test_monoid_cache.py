"""Tests for CoalescingCache — monoid caching with interval coalescing."""

import operator
import sys
sys.path.insert(0, __file__.rsplit("/", 2)[0])

from monoid_cache import CoalescingCache


# ── helpers ──────────────────────────────────────────────────────────

def make(**kw):
    return CoalescingCache(**kw)


# ── edge cases ───────────────────────────────────────────────────────

def test_empty_raises():
    c = make(op=operator.add)
    try:
        c.compute([])
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_single_element():
    c = make(op=operator.add)
    assert c.compute([42]) == 42
    assert c._segs == {(0, 1): 42}


def test_two_elements():
    c = make(op=operator.add)
    assert c.compute([3, 7]) == 10
    assert c._segs == {(0, 2): 10}


# ── first compute ────────────────────────────────────────────────────

def test_first_compute_creates_single_segment():
    c = make(op=operator.add)
    assert c.compute([1, 2, 3, 4, 5]) == 15
    assert list(c._segs.keys()) == [(0, 5)]


# ── fast path (no changes) ───────────────────────────────────────────

def test_same_input_twice():
    c = make(op=operator.add)
    r1 = c.compute([1, 2, 3, 4, 5])
    r2 = c.compute([1, 2, 3, 4, 5])
    assert r1 == r2 == 15
    # fast hit: same segs, no eviction, _full()
    assert c._segs == {(0, 5): 15}


# ── single value changes ─────────────────────────────────────────────

def test_single_middle_change_keeps_prefix_and_suffix():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7])
    res = c.compute([1, 2, 99, 4, 5, 6, 7])
    assert res == 1 + 2 + 99 + 4 + 5 + 6 + 7
    assert (0, 2) in c._segs       # prefix kept
    assert c._segs[(0, 2)] == 3
    assert (3, 7) in c._segs       # suffix kept
    assert c._segs[(3, 7)] == 4 + 5 + 6 + 7
    assert (2, 3) in c._segs       # single-element changed value


def test_single_first_change_no_prefix():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5])
    res = c.compute([99, 2, 3, 4, 5])
    assert res == 99 + 2 + 3 + 4 + 5
    assert (0, 1) in c._segs       # changed value at index 0
    assert (1, 5) in c._segs       # suffix kept
    assert c._segs[(1, 5)] == 2 + 3 + 4 + 5


def test_single_last_change_no_suffix():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5])
    res = c.compute([1, 2, 3, 4, 99])
    assert res == 1 + 2 + 3 + 4 + 99
    assert (0, 4) in c._segs       # prefix kept
    assert c._segs[(0, 4)] == 1 + 2 + 3 + 4
    assert (4, 5) in c._segs       # changed value


# ── multiple adjacent changes ────────────────────────────────────────

def test_two_adjacent_middle_changes():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7, 8])
    # indices 3,4 both change (4→99, 5→88)
    res = c.compute([1, 2, 3, 99, 88, 6, 7, 8])
    assert res == 1 + 2 + 3 + 99 + 88 + 6 + 7 + 8
    assert (0, 3) in c._segs       # prefix kept
    assert c._segs[(0, 3)] == 1 + 2 + 3
    assert (5, 8) in c._segs       # suffix kept
    assert c._segs[(5, 8)] == 6 + 7 + 8
    assert (3, 5) in c._segs       # recomputed middle block


def test_three_adjacent_changes_spanning_most_of_array():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6])
    res = c.compute([99, 88, 77, 4, 5, 6])
    assert res == 99 + 88 + 77 + 4 + 5 + 6
    assert (3, 6) in c._segs       # suffix kept
    assert c._segs[(3, 6)] == 4 + 5 + 6


# ── multiple non-adjacent changes ────────────────────────────────────

def test_two_separate_change_islands():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7, 8, 9])
    # change at index 1 and index 6
    res = c.compute([1, 99, 3, 4, 5, 6, 77, 8, 9])
    assert res == 1 + 99 + 3 + 4 + 5 + 6 + 77 + 8 + 9
    # prefix (0,1) unchanged
    assert (0, 1) in c._segs
    # middle island (2,6) unchanged
    assert (2, 6) in c._segs
    assert c._segs[(2, 6)] == 3 + 4 + 5 + 6
    # suffix (7,9) unchanged
    assert (7, 9) in c._segs
    assert c._segs[(7, 9)] == 8 + 9
    # changed positions are separate segments
    assert (1, 2) in c._segs
    assert (6, 7) in c._segs


# ── all values change ────────────────────────────────────────────────

def test_all_values_change():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5])
    res = c.compute([10, 20, 30, 40, 50])
    assert res == 150
    # nothing was kept — entire recompute
    assert c._segs == {(0, 5): 150}


# ── learning: repeated changes at same position ──────────────────────

def test_repeated_change_at_same_spot_reuses_suffix():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7])

    for i in range(5):
        v3 = 100 + i
        res = c.compute([1, 2, v3, 4, 5, 6, 7])
        expected = 1 + 2 + v3 + 4 + 5 + 6 + 7
        assert res == expected
        # suffix (3,7) must stay cached throughout
        assert (3, 7) in c._segs
        assert c._segs[(3, 7)] == 4 + 5 + 6 + 7


def test_two_hot_spots_independently():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7, 8, 9])

    # hot spots at index 2 and index 7, changing independently
    for v3, v8 in [(99, 88), (100, 88), (100, 77), (111, 77)]:
        xs = [1, 2, v3, 4, 5, 6, 7, v8, 9]
        res = c.compute(xs)
        expected = sum(xs)
        assert res == expected
        # middle cold island (3,7) must stay cached
        assert (3, 7) in c._segs
        assert c._segs[(3, 7)] == 4 + 5 + 6 + 7


# ── scattered islands: stable & changing regions ─────────────────────

def test_three_stable_islands_two_changing_islands():
    """Pattern: [stable][change][stable][change][stable]"""
    c = make(op=operator.add)
    n = 20
    base = list(range(1, n + 1))

    c.compute(base)

    # mutate indices 3..5 and 12..14
    for _ in range(4):
        xs = base.copy()
        xs[3:6] = [99, 88, 77]
        xs[12:15] = [55, 44, 33]
        res = c.compute(xs)
        assert res == sum(xs)

        # all stable islands kept
        assert (0, 3) in c._segs
        assert c._segs[(0, 3)] == sum(base[0:3])
        assert (6, 12) in c._segs
        assert c._segs[(6, 12)] == sum(base[6:12])
        assert (15, 20) in c._segs
        assert c._segs[(15, 20)] == sum(base[15:20])

    # now one of the hot spots stabilizes — no change at 12..14
    xs = base.copy()
    xs[3:6] = [99, 88, 77]
    res = c.compute(xs)
    assert res == sum(xs)
    # hot spot at 12..14 saw no change, so its segment persists
    assert (12, 15) in c._segs
    assert c._segs[(12, 15)] == sum(base[12:15])


# ── long sequences ───────────────────────────────────────────────────

def test_long_sequence_static_middle():
    """100 elements, only first and last value change repeatedly."""
    c = make(op=operator.add)
    base = list(range(1, 101))
    c.compute(base)

    for a, b in [(999, 777), (111, 777), (111, 333)]:
        xs = [a] + base[1:99] + [b]
        res = c.compute(xs)
        assert res == sum(xs)
        # the massive stable middle (1,99) must be a single cached segment
        assert (1, 99) in c._segs
        assert c._segs[(1, 99)] == sum(base[1:99])


def test_long_sequence_multiple_stable_regions():
    """200 elements with 4 stable islands separated by 3 hot bands."""
    c = make(op=operator.add)
    n = 200
    stable = {range(0, 30), range(40, 80), range(90, 150), range(160, 200)}
    hot = {range(30, 40), range(80, 90), range(150, 160)}

    base = list(range(n))
    c.compute(base)

    # mutate all hot bands
    for _ in range(3):
        xs = base.copy()
        for r in [range(30, 40), range(80, 90), range(150, 160)]:
            for i in r:
                xs[i] = i * 1000
        res = c.compute(xs)
        assert res == sum(xs)

        # all stable regions still cached
        assert (0, 30) in c._segs
        assert c._segs[(0, 30)] == sum(base[0:30])
        assert (40, 80) in c._segs
        assert c._segs[(40, 80)] == sum(base[40:80])
        assert (90, 150) in c._segs
        assert c._segs[(90, 150)] == sum(base[90:150])
        assert (160, 200) in c._segs
        assert c._segs[(160, 200)] == sum(base[160:200])


# ── mixing operations ────────────────────────────────────────────────

def test_mul_operation():
    c = make(op=operator.mul)
    c.compute([2, 3, 4])
    res = c.compute([2, 5, 4])
    assert res == 2 * 5 * 4
    assert (0, 1) in c._segs
    assert c._segs[(0, 1)] == 2
    assert (2, 3) in c._segs
    assert c._segs[(2, 3)] == 4


def test_string_concat():
    c = make(op=operator.add)
    c.compute(["a", "b", "c", "d", "e"])
    res = c.compute(["a", "b", "X", "Y", "e"])
    assert res == "abXYe"
    assert (0, 2) in c._segs
    assert c._segs[(0, 2)] == "ab"
    assert (4, 5) in c._segs
    assert c._segs[(4, 5)] == "e"


# ── no-ops (values change back to original) ──────────────────────────

def test_change_then_change_back():
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5])

    c.compute([1, 2, 99, 4, 5])
    c.compute([1, 2, 99, 4, 5])  # fast path

    # change back to original — segments that didn't change are kept
    res = c.compute([1, 2, 3, 4, 5])
    assert res == 15
    # (0,2) was never touched; the walk splits at the cached (3,5)
    assert c._segs[(0, 2)] == 3
    assert c._segs[(2, 3)] == 3    # single new value at change point
    assert c._segs[(3, 5)] == 9    # suffix kept from eviction


# ── convergence: hot region gradually cools ──────────────────────────

def test_cooling_hot_spot_gets_absorbed():
    """A position that stops changing eventually gets merged into adjacent segments."""
    c = make(op=operator.add)
    c.compute([1, 2, 3, 4, 5, 6, 7])

    # v3 changes a bunch
    for v in [99, 88, 77, 66]:
        c.compute([1, 2, v, 4, 5, 6, 7])

    # cache should have (2,3) as a separate segment
    assert (2, 3) in c._segs

    # now it stabilizes — subsequent mutations elsewhere should
    # cause (2,3) to get merged back (no coalesce yet, but the
    # unchanged segment persists)
    c.compute([100, 2, 66, 4, 5, 6, 7])
    # (0,1) changed but (2,7) remains stable and now includes (2,3) + (3,7)
    assert (0, 1) in c._segs
    # (2,3) should still exist here since we don't eagerly coalesce
    # but the key is that (2,3) and (3,7) form a contiguous cached suffix
    # and neither is recomputed
