"""Non-determinism handling for the behavioral diff. See spec section 6C.

Models are noisy: identical input yields slightly different runs. We therefore
compare the candidate *distribution* (N runs) against the baseline *distribution*
and only call something changed when the gap is unlikely to be sampling noise.
This is the core defense of the north-star metric: the FALSE-POSITIVE rate.

The test is an EXACT two-sample permutation test — no SciPy, fully deterministic:
enumerate every way to relabel the pooled runs into two groups of the original
sizes, and measure how often chance alone produces a gap at least as large as the
one observed. Small N (5 runs/side by default, see ``config.DEFAULT_RUNS``) is enumerated
exactly; large pools fall back to a fixed-seed random sample so the cost stays bounded and
reproducible. Each side is put in a canonical order first (MP-07), so on the sampled path too
the p-value depends only on what each side recorded, never on the order it was recorded in.
The mean statistic on 0/1 runs, which is every caller of it today, needs no sample at any
size: its exact p-value is a hypergeometric tail (MP-378).

Note the hard floor this creates. The smallest p attainable at N runs/side is
``2/C(2N, N)`` for the two-sided distributional statistic used by the ``strict`` and
``unordered`` match modes, so in THOSE modes the tool signal cannot reach ``p <= ALPHA``
below N=4 on any data. The directional modes (``subset``/``superset``) go through the
one-sided mean statistic, whose floor is ``1/C(2N, N)`` — they do fire at N=3. N is
therefore a correctness input, not a cost dial. See MP-03.

Two statistics:
- a difference of means, for binary per-run signals (refusal rate, assertion-failure
  rate) — one-sided, because we only care when the *bad* rate rises;
- total-variation distance between categorical distributions, for tool-call
  sequence keys — two-sided, because any distributional shift is interesting.

A higher p-value means "more consistent with no real change". We flag only when
p is small AND the observed effect clears a minimum size, so trivial-but-significant
jitter at large N never trips an alarm.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Hashable, Sequence
from itertools import combinations
from math import comb
from typing import TypeVar

_K = TypeVar("_K", bound=Hashable)

#: Pools at or below this many total runs are enumerated exactly; larger pools are
#: sampled. 16 total covers the spec's 3-8 runs-per-side range with exact p-values.
MAX_EXACT_RUNS = 16
SAMPLED_PERMUTATIONS = 5000
_SAMPLING_SEED = 0
_EPS = 1e-12


def _splits(n: int, k: int):
    """Yield candidate-group index tuples (size ``k``) over a pool of ``n`` runs.

    Exact (all ``C(n, k)`` combinations) for small pools; a deterministic,
    de-duplicated random sample for large ones. BOTH paths include the
    actually-observed labeling — the candidate occupies the last ``k`` pooled
    indices, so ``observed`` is yielded first on the sampled path — which keeps
    the permutation p-value valid (strictly positive: hits/total >= 1/total).
    Omitting it would let a clean spike report p=0.0, biasing toward false
    positives — the one thing this engine must never do.
    """
    if n <= MAX_EXACT_RUNS:
        yield from combinations(range(n), k)  # combinations() includes the observed split
        return
    observed = tuple(range(n - k, n))
    seen: set[tuple[int, ...]] = {observed}
    yield observed
    rng = random.Random(_SAMPLING_SEED)
    pool = list(range(n))
    target = min(SAMPLED_PERMUTATIONS, comb(n, k))
    while len(seen) < target:
        pick = tuple(sorted(rng.sample(pool, k)))
        if pick not in seen:
            seen.add(pick)
            yield pick


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _canonical(values: Sequence[_K]) -> list[_K]:
    """One side's runs in a single canonical order (MP-07).

    Both statistics are invariant to order WITHIN a side, but the sampled path draws its
    relabellings over pool INDICES, so above ``MAX_EXACT_RUNS`` the same runs recorded in
    another order met a different sample and could get a different verdict. `[M] 2026-11-30`
    200 orderings of one 10-a-side multiset gave 93 distinct distribution p-values. Sorting
    each side first makes the p-value a function of what was recorded, not of when. The key
    is ``(type name, repr)``, so tool-trajectory tuples, ``None`` and floats order without
    comparing across types, and nothing depends on ``PYTHONHASHSEED``. On the exact path every
    relabelling is enumerated, so this changes no p-value there.
    """
    return sorted(values, key=lambda v: (type(v).__name__, repr(v)))


def _is_binary(values: Sequence[float]) -> bool:
    return all(v == 0 or v == 1 for v in values)


def _binary_upper_tail(nb: int, nc: int, ones_b: int, ones_c: int) -> float:
    """The exact permutation p-value of the mean statistic on 0/1 runs, at any pool size (MP-378).

    With 0/1 values a relabelling's statistic depends only on how many of the pooled ones land
    in the candidate group, and it rises with that count, so the share of relabellings scoring
    at least the observed one is a hypergeometric upper tail:
    ``sum_{x >= ones_c} C(K, x) C(n - K, nc - x) / C(n, nc)`` with ``K`` pooled ones. On the
    exact path that is the very count the enumeration makes, as one integer ratio, so the float
    is the same; above ``MAX_EXACT_RUNS`` it replaces the fixed-seed sample (ADR-0005's named
    remedy). `[M] 2026-11-30` the sample's residual error ran both ways: over every 0/1 count
    at 9 to 15 runs on both sides it put 1 input below ALPHA that the exact test does not (14v14,
    refusal 2/14 vs 7/14: exact p 0.0516, sampled 0.0456) and 6 above it that the exact test
    puts below (`ops/fp-notes/2026-11-30-mp378/cross.py`).
    """
    n, k = nb + nc, ones_b + ones_c
    hits = sum(comb(k, x) * comb(n - k, nc - x) for x in range(ones_c, min(k, nc) + 1))
    return hits / comb(n, nc)


def permutation_pvalue_mean(baseline: Sequence[float], candidate: Sequence[float]) -> float:
    """One-sided p-value for ``mean(candidate) > mean(baseline)``.

    Use for binary per-run rates (refusal, assertion failure) where only an
    increase is a regression. Returns 1.0 (no evidence) when the observed
    increase is non-positive or a group is empty.
    """
    nb, nc = len(baseline), len(candidate)
    if nb == 0 or nc == 0:
        return 1.0
    observed = _mean(candidate) - _mean(baseline)
    if observed <= 0:
        return 1.0
    if _is_binary(baseline) and _is_binary(candidate):
        return _binary_upper_tail(nb, nc, int(sum(baseline)), int(sum(candidate)))
    pool = _canonical(baseline) + _canonical(candidate)  # MP-07: order-invariant
    n = nb + nc
    hits = total = 0
    for cand_idx in _splits(n, nc):
        cand_sum = sum(pool[i] for i in cand_idx)
        base_sum = sum(pool) - cand_sum
        stat = cand_sum / nc - base_sum / nb
        total += 1
        if stat >= observed - _EPS:
            hits += 1
    return hits / total if total else 1.0


def _frequencies(keys: Sequence[Hashable]) -> dict[Hashable, float]:
    n = len(keys)
    return {k: v / n for k, v in Counter(keys).items()}


def total_variation_distance(a_keys: Sequence[Hashable], b_keys: Sequence[Hashable]) -> float:
    """0 (identical distributions) .. 1 (disjoint) over two categorical samples."""
    fa, fb = _frequencies(a_keys), _frequencies(b_keys)
    keys = set(fa) | set(fb)
    return 0.5 * sum(abs(fa.get(k, 0.0) - fb.get(k, 0.0)) for k in keys)


def permutation_pvalue_distribution(
    base_keys: Sequence[Hashable], cand_keys: Sequence[Hashable]
) -> float:
    """Two-sided p-value that two categorical samples share one distribution, using
    total-variation distance as the statistic. Returns 1.0 when the samples are
    identical or a group is empty."""
    nb, nc = len(base_keys), len(cand_keys)
    if nb == 0 or nc == 0:
        return 1.0
    observed = total_variation_distance(base_keys, cand_keys)
    if observed <= 0:
        return 1.0
    pool = _canonical(base_keys) + _canonical(cand_keys)  # MP-07: order-invariant
    n = nb + nc
    hits = total = 0
    for cand_idx in _splits(n, nc):
        cand_set = set(cand_idx)
        cand_group = [pool[i] for i in cand_idx]
        base_group = [pool[i] for i in range(n) if i not in cand_set]
        total += 1
        if total_variation_distance(base_group, cand_group) >= observed - _EPS:
            hits += 1
    return hits / total if total else 1.0


def min_achievable_pvalue_mean(n_baseline: int, n_candidate: int) -> float:
    """The SMALLEST p-value ``permutation_pvalue_mean`` can return at these run counts.

    An exact permutation test over ``C(nb+nc, nc)`` relabelings has a hard floor: even a
    maximally separated sample cannot score below ``1/C(nb+nc, nc)``. Below a certain N that
    floor sits ABOVE ``ALPHA``, and the signal is not merely weak -- it is structurally
    incapable of ever reporting a regression, at any effect size.

    Measured by construction, not asserted: this runs the REAL test on the most extreme input
    the statistic admits, so the number can never drift from the implementation it describes.
    """
    return permutation_pvalue_mean([0.0] * n_baseline, [1.0] * n_candidate)


def min_achievable_pvalue_distribution(n_baseline: int, n_candidate: int) -> float:
    """The SMALLEST p-value ``permutation_pvalue_distribution`` can return at these run counts.

    Two-sided, so with EQUAL run counts its floor is twice the mean statistic's: the maximally
    separated labelling and its mirror both tie the observed TVD. With UNEQUAL counts no such
    mirror exists at the required group sizes and the two floors coincide -- `[M]` at 5 vs 2
    both are 0.047619, not 0.095238. Trusting the doubled form off the diagonal flips the
    `> ALPHA` answer at 5v2 and 6v2, which is a regime `modelpin check` reaches whenever a stored
    baseline holds more runs than `--runs`. See ``min_achievable_pvalue_mean``.
    """
    return permutation_pvalue_distribution(["b"] * n_baseline, ["c"] * n_candidate)
