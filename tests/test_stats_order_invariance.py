"""MP-07: a p-value depends on what each side recorded, never on the order it was recorded in.

`[M] 2026-08-22`, re-measured 2026-11-30 (backlog re-rank, `repro_07.py`): above 16 pooled runs
the permutation test samples 5000 relabellings with a fixed seed over pool INDICES, so the same
runs in another order met a different sample. 200 orderings at 10 a side gave 93 distinct
distribution p-values and 65 mean p-values; baseline 0/10 refused against candidate 4/10 gave
p from 0.0366 to 0.0518, a verdict that flipped on identical data.

The statistic is invariant to order WITHIN a side, so each side is put in one canonical order
before pooling. On the exact path (16 pooled runs or fewer, every shipped default) every
relabelling is enumerated, so the order never mattered and nothing changes there: the second
half of this file holds that byte for byte.
"""

from __future__ import annotations

import random

import pytest

from modelpin.diff import stats
from modelpin.diff.stats import (
    MAX_EXACT_RUNS,
    permutation_pvalue_distribution,
    permutation_pvalue_mean,
)


def _shuffled(xs, seed):
    ys = list(xs)
    random.Random(seed).shuffle(ys)
    return ys


@pytest.mark.parametrize("n", [9, 10, 12, 15])
def test_the_sampled_mean_p_value_ignores_recording_order(n: int) -> None:
    base = [0.0] * n
    cand = [1.0] * 4 + [0.0] * (n - 4)
    ps = {permutation_pvalue_mean(_shuffled(base, s), _shuffled(cand, s + 1000)) for s in range(60)}
    assert len(ps) == 1, f"{len(ps)} distinct p-values for one multiset at {n} a side"


@pytest.mark.parametrize("n", [9, 10, 12])
def test_the_sampled_distribution_p_value_ignores_recording_order(n: int) -> None:
    base = [("lookup",)] * (n - 2) + [("lookup", "refund")] * 2
    cand = [("lookup", "refund")] * (n - 3) + [("lookup",)] * 3
    ps = {
        permutation_pvalue_distribution(_shuffled(base, s), _shuffled(cand, s + 1000))
        for s in range(40)
    }
    assert len(ps) == 1, f"{len(ps)} distinct p-values for one multiset at {n} a side"


def test_mixed_key_types_still_order_canonically() -> None:
    """Tool-trajectory keys are tuples of names, and `None` appears too; nothing may assume
    they compare. Shuffled like the tests above, so the canonical order is what is tested, not
    only that sorting mixed types does not raise (FP review: the reversed-list form of this test
    passed with the ordering removed)."""
    base = [("a",)] * 6 + [None] * 3 + [("b", "c")] * 3
    cand = [("b", "c")] * 6 + [("a",)] * 3 + [None] * 3
    ps = {
        permutation_pvalue_distribution(_shuffled(base, s), _shuffled(cand, s + 1000))
        for s in range(40)
    }
    assert len(ps) == 1, f"{len(ps)} distinct p-values for one multiset with mixed key types"


# ------------------------------------------------- the exact path is unchanged, byte for byte


def _old_mean(baseline, candidate):
    """The pre-MP-07 body, copied: the reference the exact path must still equal."""
    nb, nc = len(baseline), len(candidate)
    if nb == 0 or nc == 0:
        return 1.0
    observed = stats._mean(candidate) - stats._mean(baseline)
    if observed <= 0:
        return 1.0
    pool = list(baseline) + list(candidate)
    n = nb + nc
    hits = total = 0
    for cand_idx in stats._splits(n, nc):
        cand_sum = sum(pool[i] for i in cand_idx)
        base_sum = sum(pool) - cand_sum
        stat = cand_sum / nc - base_sum / nb
        total += 1
        if stat >= observed - stats._EPS:
            hits += 1
    return hits / total if total else 1.0


def test_every_exact_path_mean_p_value_is_unchanged() -> None:
    rng = random.Random(7)
    checked = 0
    for nb in range(1, 9):
        for nc in range(1, 9):
            assert nb + nc <= MAX_EXACT_RUNS
            for _ in range(12):
                base = [float(rng.random() < 0.3) for _ in range(nb)]
                cand = [float(rng.random() < 0.6) for _ in range(nc)]
                assert permutation_pvalue_mean(base, cand) == _old_mean(base, cand)
                checked += 1
    assert checked == 8 * 8 * 12


def _old_distribution(base_keys, cand_keys):
    """The pre-MP-07 body, copied."""
    nb, nc = len(base_keys), len(cand_keys)
    if nb == 0 or nc == 0:
        return 1.0
    observed = stats.total_variation_distance(base_keys, cand_keys)
    if observed <= 0:
        return 1.0
    pool = list(base_keys) + list(cand_keys)
    n = nb + nc
    hits = total = 0
    for cand_idx in stats._splits(n, nc):
        cand_set = set(cand_idx)
        cand_group = [pool[i] for i in cand_idx]
        base_group = [pool[i] for i in range(n) if i not in cand_set]
        total += 1
        if stats.total_variation_distance(base_group, cand_group) >= observed - stats._EPS:
            hits += 1
    return hits / total if total else 1.0


def test_every_exact_path_distribution_p_value_is_unchanged() -> None:
    rng = random.Random(11)
    keys = [("a",), ("a", "b"), ("b",), None]
    for nb in range(1, 9):
        for nc in range(1, 9):
            for _ in range(6):
                base = [rng.choice(keys) for _ in range(nb)]
                cand = [rng.choice(keys) for _ in range(nc)]
                assert permutation_pvalue_distribution(base, cand) == _old_distribution(base, cand)
