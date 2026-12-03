"""MP-403: an effect exactly at its floor meets it, whatever float rounding does to it.

`[M] 2026-11-30` (fourth defect hunt, main e6370f0): the floors are inclusive (`>=`), but each
effect is a difference of float rates. At 10 runs a side a judge divergence of 2/10 against
7/10 is `0.7 - 0.2 = 0.49999999999999994`, so `>= MIN_SEMANTIC_DELTA` (0.5) was False and a
change at exact p 0.0349 was reported `unchanged`, exit 0. Refusal 5/50 against 22/50 read
`0.33999999999999997` against 0.34. Nothing changes at 8 runs a side or fewer: no case there
both rounds below a floor and reaches p <= ALPHA. Offline.
"""

from __future__ import annotations

from modelpin.diff import (
    MIN_REFUSAL_DELTA,
    MIN_SEMANTIC_DELTA,
    MIN_TOOL_TVD,
    _meets,
    diff_scenario,
)
from modelpin.models import DiffVerdict, Scenario, ToolCall, Trace


def test_an_exact_floor_reached_through_rounding_meets_it() -> None:
    assert 0.7 - 0.2 < MIN_SEMANTIC_DELTA  # the rounding this guards against
    assert _meets(0.7 - 0.2, MIN_SEMANTIC_DELTA)
    assert _meets(22 / 50 - 5 / 50, MIN_REFUSAL_DELTA)
    assert _meets(MIN_TOOL_TVD, MIN_TOOL_TVD)


def test_a_real_shortfall_still_misses() -> None:
    assert not _meets(0.49, MIN_SEMANTIC_DELTA)
    assert not _meets(MIN_REFUSAL_DELTA - 1e-6, MIN_REFUSAL_DELTA)
    # The smallest real shortfall with 20,000 runs a side is ~5e-11; the slack is 1e-12.
    assert not _meets(MIN_SEMANTIC_DELTA - 5e-11, MIN_SEMANTIC_DELTA)


def _side(model: str, outputs: list[str], refused: int = 0) -> list[Trace]:
    return [
        Trace(scenario_id="s", model_id=model, run_idx=i, final_output=o, refused=i < refused)
        for i, o in enumerate(outputs)
    ]


def _calls(model: str, names: list[str], qs: list[str] | None = None) -> list[Trace]:
    qs = qs or ["x"] * len(names)
    return [
        Trace(
            scenario_id="s",
            model_id=model,
            run_idx=i,
            final_output="ok",
            tool_calls=[ToolCall(name=n, arguments={"q": q})],
        )
        for i, (n, q) in enumerate(zip(names, qs, strict=True))
    ]


def test_a_tool_shift_of_exactly_the_floor_at_14_runs_is_a_regression() -> None:
    """FP review: the strict tool distance reaches 0.5 only as 0.49999999999999994 here."""
    base = _calls("a", ["search"] * 2 + ["escalate"] * 12)
    cand = _calls("b", ["lookup"] + ["search"] * 8 + ["escalate"] * 5)
    r = diff_scenario("s", "a", "b", base, cand)
    assert r.verdict == DiffVerdict.regression, r.explanation


def test_a_disjoint_argument_change_at_24_runs_is_flagged() -> None:
    """FP review: from 22 runs a side a disjoint argument pool scored 0.9999999999999999."""
    base = _calls("a", ["lookup"] * 24, ["A"] * 13 + [f"a{i}" for i in range(11)])
    cand = _calls("b", ["lookup"] * 24, [f"c{i}" for i in range(8)] + ["B"] * 16)
    assert diff_scenario("s", "a", "b", base, cand).verdict == DiffVerdict.changed_minor


def test_a_refusal_rise_of_exactly_the_floor_is_a_regression() -> None:
    base = _side("a", ["ok"] * 50, refused=5)
    cand = _side("b", ["ok"] * 50, refused=22)
    r = diff_scenario("s", "a", "b", base, cand)
    assert r.verdict == DiffVerdict.regression, r.explanation
    assert "refusal rate" in r.explanation


def test_a_judge_divergence_rise_of_exactly_the_floor_at_10_runs_is_a_regression() -> None:
    """The hunt's case: baseline 2/10 diverge from the reference, candidate 7/10."""

    class Judge:
        def equivalent(self, reference, candidate, task=None) -> bool:
            return reference.split()[0] == candidate.split()[0]

    base = _side("a", [f"good {i}" for i in range(8)] + ["bad0 x", "bad1 x"])
    cand = _side("b", [f"wrong {i}" for i in range(7)] + [f"good c{i}" for i in range(3)])
    scenario = Scenario(id="s", name="s", input={"messages": [{"role": "user", "content": "q"}]})
    r = diff_scenario("s", "a", "b", base, cand, scenario, judge=Judge())
    assert r.verdict == DiffVerdict.regression, r.explanation
