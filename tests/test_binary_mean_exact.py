"""MP-378: the one-sided mean statistic is exact on 0/1 runs at any pool size.

`[M] 2026-11-30` (FP review on MP-07, `ops/fp-notes/2026-11-30-mp07/worst.py`): above
`MAX_EXACT_RUNS` pooled runs the test drew a fixed-seed sample of relabellings, and the sample's
error decides verdicts near ALPHA. At 14 runs a side, refusal 2/14 against 7/14 has an exact p of
0.0516, above ALPHA = 0.05, and the sampled estimate always fell below it: a regression reported
where the exact test reports none. Every caller passes 0/1 flags, and for 0/1 the exact p is a
hypergeometric tail, so it is computed, not sampled. The sample erred the other way too: at 9 to
15 runs on both sides it missed 6 inputs the exact test puts below ALPHA. On the exact path (16 pooled
runs or fewer) the result is the identical float. Offline and deterministic.
"""

from __future__ import annotations

import random
from fractions import Fraction
from itertools import combinations
from math import comb

import pytest

from modelpin.diff import ALPHA
from modelpin.diff import stats as S

_EPS = 1e-12


def _enumerated(baseline: list[float], candidate: list[float]) -> float:
    """The exact permutation test written out, as it stood before MP-378 (pools <= 16)."""
    nb, nc = len(baseline), len(candidate)
    observed = sum(candidate) / nc - sum(baseline) / nb
    if observed <= 0:
        return 1.0
    pool = list(baseline) + list(candidate)
    hits = total = 0
    for idx in combinations(range(nb + nc), nc):
        cs = sum(pool[i] for i in idx)
        stat = cs / nc - (sum(pool) - cs) / nb
        total += 1
        hits += stat >= observed - _EPS
    return hits / total


def _sampled(baseline: list[float], candidate: list[float]) -> float:
    """The fixed-seed sampled path as it stood before MP-378, for pools above 16."""
    nb, nc = len(baseline), len(candidate)
    observed = sum(candidate) / nc - sum(baseline) / nb
    if observed <= 0:
        return 1.0
    pool = S._canonical(baseline) + S._canonical(candidate)
    hits = total = 0
    for idx in S._splits(nb + nc, nc):
        cs = sum(pool[i] for i in idx)
        stat = cs / nc - (sum(pool) - cs) / nb
        total += 1
        hits += stat >= observed - _EPS
    return hits / total


def _exact(nb: int, nc: int, kb: int, kc: int) -> Fraction:
    k, n = kb + kc, nb + nc
    return Fraction(
        sum(comb(k, x) * comb(n - k, nc - x) for x in range(kc, min(k, nc) + 1)), comb(n, nc)
    )


def _runs(n: int, ones: int) -> list[float]:
    return [1.0] * ones + [0.0] * (n - ones)


def test_on_the_exact_path_every_input_gives_the_identical_float() -> None:
    """Every (nb, nc) with 16 pooled runs or fewer, every count of ones on each side."""
    checked = 0
    for nb in range(1, 9):
        for nc in range(1, 9):
            for kb in range(nb + 1):
                for kc in range(nc + 1):
                    b, c = _runs(nb, kb), _runs(nc, kc)
                    assert S.permutation_pvalue_mean(b, c) == _enumerated(b, c), (nb, nc, kb, kc)
                    checked += 1
    assert checked == sum((nb + 1) * (nc + 1) for nb in range(1, 9) for nc in range(1, 9))


def test_the_order_within_a_side_never_matters() -> None:
    rng = random.Random(378)
    for _ in range(300):
        nb, nc = rng.randint(1, 20), rng.randint(1, 20)
        b, c = _runs(nb, rng.randint(0, nb)), _runs(nc, rng.randint(0, nc))
        want = S.permutation_pvalue_mean(b, c)
        assert S.permutation_pvalue_mean(rng.sample(b, nb), rng.sample(c, nc)) == want


def test_the_reviewed_case_no_longer_fires_below_alpha() -> None:
    b, c = _runs(14, 2), _runs(14, 7)
    p = S.permutation_pvalue_mean(b, c)
    assert p == pytest.approx(float(_exact(14, 14, 2, 7)), abs=1e-15)
    assert round(p, 4) == 0.0516 and p > ALPHA
    assert _sampled(b, c) < ALPHA  # what the fixed-seed sample used to report


@pytest.mark.parametrize("nb, nc", [(9, 9), (14, 14), (20, 5), (5, 20), (50, 50)])
def test_above_sixteen_pooled_runs_the_p_value_is_the_exact_tail(nb: int, nc: int) -> None:
    for kb in range(0, nb + 1, max(1, nb // 6)):
        for kc in range(0, nc + 1, max(1, nc // 6)):
            p = S.permutation_pvalue_mean(_runs(nb, kb), _runs(nc, kc))
            want = 1.0 if kc / nc <= kb / nb else float(_exact(nb, nc, kb, kc))
            assert p == pytest.approx(want, abs=1e-15), (nb, nc, kb, kc)


def test_the_floor_is_one_over_the_number_of_relabellings_at_any_size() -> None:
    for n in range(1, 31):
        assert S.min_achievable_pvalue_mean(n, n) == pytest.approx(1 / comb(2 * n, n), rel=1e-12)


def test_booleans_and_integers_are_binary_too() -> None:
    assert S.permutation_pvalue_mean(
        [False] * 9 + [True], [True] * 10
    ) == S.permutation_pvalue_mean(_runs(10, 1), _runs(10, 10))
    assert S.permutation_pvalue_mean([0] * 5, [1] * 5) == _enumerated(_runs(5, 0), _runs(5, 5))


def test_values_other_than_zero_and_one_still_take_the_permutation_path() -> None:
    b, c = [0.0, 0.5, 0.25, 0.0], [1.0, 0.75, 0.5, 1.0]
    assert S.permutation_pvalue_mean(b, c) == _enumerated(b, c)


def test_a_change_the_sample_missed_is_now_reported_at_its_exact_p() -> None:
    """The other direction: 3/12 against 8/12 has exact p 0.0498, at or below ALPHA, while
    the fixed-seed sample put it at 0.0562. The exact test is the remedy ADR-0005 names."""
    b, c = _runs(12, 3), _runs(12, 8)
    p = S.permutation_pvalue_mean(b, c)
    assert p == pytest.approx(float(_exact(12, 12, 3, 8)), abs=1e-15) and p <= ALPHA
    assert _sampled(b, c) > ALPHA
