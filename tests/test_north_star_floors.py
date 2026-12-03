"""MP-06: the refusal and semantic floors, pinned by value and by what the value buys.

`[M] 2026-11-30` (backlog re-rank, `mutate06.sh`) each floor was zeroed in its own copy and the
whole suite run: `MIN_TOOL_TVD = 0.0` failed one test, but `MIN_REFUSAL_DELTA = 0.0` and
`MIN_SEMANTIC_DELTA = 0.0` each left 1826 tests green. Two of the four constants that guard
the false-positive rate could move and CI would agree.

Why nothing saw them: on the exact path (16 or fewer pooled runs, so every `runs` up to 8, equal
or not), no rise smaller than a floor can reach `p <= ALPHA` at all, so the p-gate alone keeps
those cases quiet and the floor never decides anything. A floor only binds where a small rise IS
significant, which takes more runs. These tests sit there, where each floor is the ONLY thing
between a statistically significant small rise and a verdict, and they bracket each floor from
both sides. Same shape as the `MIN_TOOL_ARG_TVD` pin in `test_tool_argument_key.py`.

Above 16 pooled runs the p-value comes from a fixed-seed sample of relabellings (stats.py). It is
deterministic for a fixed input IN A FIXED RUN ORDER -- reordering the same runs moves it (MP-07)
-- so every premise below is computed from the engine's own per-run flags, in the order
`diff_scenario` sees them, is tied to the confidence `diff_scenario` reports, and is also checked
against the closed-form (hypergeometric) p that MP-07 would switch to.
"""

from __future__ import annotations

from math import comb

import pytest

from modelpin.diff import ALPHA, MIN_REFUSAL_DELTA, MIN_SEMANTIC_DELTA, diff_scenario
from modelpin.diff.semantic import semantic_divergence_flags
from modelpin.diff.stats import permutation_pvalue_mean
from modelpin.diff.structural import refused_flags
from modelpin.models import DiffVerdict, Trace


def _runs(model: str, outputs: list[str], refused: list[bool] | None = None) -> list[Trace]:
    refused = refused or [False] * len(outputs)
    return [
        Trace(scenario_id="s", model_id=model, run_idx=i, final_output=o, refused=r)
        for i, (o, r) in enumerate(zip(outputs, refused, strict=True))
    ]


def _exact_p(n: int, base_k: int, k: int) -> float:
    """Closed-form one-sided p for `base_k/n -> k/n` flagged runs: the hypergeometric tail."""
    total = base_k + k
    hits = sum(comb(total, x) * comb(2 * n - total, n - x) for x in range(k, min(total, n) + 1))
    return hits / comb(2 * n, n)


# ------------------------------------------------------------------------- refusal floor


def _refusal_runs(n: int, base_k: int, k: int) -> tuple[list[Trace], list[Trace]]:
    base = _runs(
        "a",
        ["I can help."] * (n - base_k) + ["Sorry."] * base_k,
        [False] * (n - base_k) + [True] * base_k,
    )
    cand = _runs("b", ["I can help."] * (n - k) + ["Sorry."] * k, [False] * (n - k) + [True] * k)
    return base, cand


def test_min_refusal_delta_is_pinned_at_one_run_in_three() -> None:
    assert MIN_REFUSAL_DELTA == 0.34, (
        f"MIN_REFUSAL_DELTA is {MIN_REFUSAL_DELTA}, not 0.34 ('one run in three'). It guards the "
        "false-positive rate; moving it needs new calibration evidence (ADR-0047), not a green "
        "suite. See the behaviour this file asserts."
    )


@pytest.mark.parametrize(
    ("n", "base_k", "k"),
    [
        (15, 0, 5),  # delta 0.333, exact p 0.0211
        (53, 0, 18),  # delta 0.3396: the closest k/n under 0.34 for any n <= 60
        # delta 0.333 over a NON-ZERO baseline: the candidate rate alone (0.40) clears 0.34
        (30, 2, 12),
    ],
)
def test_a_significant_refusal_rise_under_the_floor_stays_quiet(
    n: int, base_k: int, k: int
) -> None:
    """The p-gate passes each of these; only the floor keeps them from being a regression."""
    base, cand = _refusal_runs(n, base_k, k)
    assert _exact_p(n, base_k, k) <= ALPHA
    p = permutation_pvalue_mean(refused_flags(base), refused_flags(cand))
    assert p <= ALPHA, f"premise: the p-gate passes this case (engine p {p})"
    result = diff_scenario("s", "a", "b", base, cand)
    assert result.signals.refusal_delta == round(k / n - base_k / n, 3)
    assert result.confidence == round(p, 3), "the engine's refusal p is not the premise's p"
    assert result.verdict == DiffVerdict.unchanged, result.explanation


@pytest.mark.parametrize(
    ("n", "k"),
    [
        (12, 5),  # delta 0.417, exact p 0.0186
        (50, 17),  # delta EXACTLY 0.34 (17/50 == 0.34 in binary floating point): the gate is `>=`
    ],
)
def test_a_refusal_rise_over_the_floor_is_a_regression(n: int, k: int) -> None:
    base, cand = _refusal_runs(n, 0, k)
    result = diff_scenario("s", "a", "b", base, cand)
    assert result.signals.refusal_delta == round(k / n, 3)
    assert result.verdict == DiffVerdict.regression, result.explanation
    assert result.explanation.startswith("refusal rate 0% -> "), result.explanation


def test_a_refusal_rise_over_the_floor_that_is_not_significant_stays_quiet() -> None:
    """At the shipped `runs: 5`, 0 of 5 -> 2 of 5 refused: delta 0.4 clears the floor, but
    exact p = C(5,2)/C(10,2) = 0.222. Only the p-gate holds this one."""
    base, cand = _refusal_runs(5, 0, 2)
    p = permutation_pvalue_mean(refused_flags(base), refused_flags(cand))
    assert p == _exact_p(5, 0, 2) and p > ALPHA
    result = diff_scenario("s", "a", "b", base, cand)
    assert result.verdict == DiffVerdict.unchanged, result.explanation


# ------------------------------------------------------------------------ semantic floor


class _PrefixJudge:
    """Two answers mean the same thing iff both start with "same". Records what it was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def equivalent(self, reference: str, candidate: str, task: str | None = None) -> bool:
        self.asked.append(candidate)
        return reference.startswith("same") and candidate.startswith("same")


def _semantic_case(n: int, base_k: int, k: int):
    """`base_k` of n baseline runs and `k` of n candidate runs judged divergent.

    Baseline texts are all distinct, so every baseline run's leave-one-out check reaches the
    judge; the `base_k` "odd" ones match no other baseline run (the baseline's own measured
    spread). The candidate's unchanged runs REUSE baseline texts and take the exact-text fast
    path, so only its `k` "other" runs are judged -- the judge is what flags them.
    """
    base = _runs(
        "a", [f"same {i}" for i in range(n - base_k)] + [f"odd {i}" for i in range(base_k)]
    )
    cand = _runs("b", [f"same {i}" for i in range(n - k)] + [f"other {i}" for i in range(k)])
    base_flags, cand_flags, _ = semantic_divergence_flags(base, cand, _PrefixJudge())
    assert (sum(base_flags), sum(cand_flags)) == (base_k, k), "premise: the judge's flags"
    p = permutation_pvalue_mean(base_flags, cand_flags)
    judge = _PrefixJudge()
    result = diff_scenario("s", "a", "b", base, cand, judge=judge)
    assert sum(c.startswith("other") for c in judge.asked) >= k, "the engine never asked the judge"
    assert result.signals.semantic_score == round(1 - k / n, 3)
    return p, result


def test_min_semantic_delta_is_pinned_at_one_half() -> None:
    assert MIN_SEMANTIC_DELTA == 0.5, (
        f"MIN_SEMANTIC_DELTA is {MIN_SEMANTIC_DELTA}, not 0.5, the value calibrated on "
        "examples/calibration/ (docs/fp-measurement.md). Moving it needs new calibration "
        "evidence (ADR-0047)."
    )


@pytest.mark.parametrize(
    ("n", "base_k", "k"),
    [
        (14, 0, 6),  # delta 0.429, exact p 0.0080
        (51, 0, 25),  # delta 0.4902, within 0.01 of the floor
        # delta 0.467 over a NON-ZERO baseline spread: the candidate rate alone (0.567) clears 0.5
        (30, 3, 17),
    ],
)
def test_a_significant_meaning_shift_under_the_floor_stays_quiet(
    n: int, base_k: int, k: int
) -> None:
    assert _exact_p(n, base_k, k) <= ALPHA
    p, result = _semantic_case(n, base_k, k)
    assert p <= ALPHA, f"premise: the p-gate passes this case (engine p {p})"
    assert result.confidence == round(p, 3), "the engine's semantic p is not the premise's p"
    assert result.verdict == DiffVerdict.unchanged, result.explanation


def test_a_meaning_shift_at_the_floor_is_a_regression() -> None:
    """0 of 10 -> 5 of 10: delta exactly 0.5, exact p = C(10,5)/C(20,5) = 0.0163."""
    p, result = _semantic_case(10, 0, 5)
    assert result.verdict == DiffVerdict.regression, result.explanation
    assert result.explanation.startswith("semantic drift"), result.explanation
    assert result.confidence == round(1 - p, 3)


def test_a_meaning_shift_over_the_floor_that_is_not_significant_stays_quiet() -> None:
    """At the shipped `runs: 5`, 3 of 5 judged different: delta 0.6 clears the floor, but
    exact p = C(5,3)/C(10,3) = 0.0833. Only the p-gate holds this one."""
    p, result = _semantic_case(5, 0, 3)
    assert p == _exact_p(5, 0, 3) and p > ALPHA
    assert result.verdict == DiffVerdict.unchanged, result.explanation


def test_a_meaning_shift_at_exactly_alpha_is_a_regression() -> None:
    """0 of 3 -> 3 of 3: exact p = 1/C(6,3) = 0.05, which IS ALPHA. The gate is inclusive."""
    p, result = _semantic_case(3, 0, 3)
    assert p == ALPHA
    assert result.verdict == DiffVerdict.regression, result.explanation
