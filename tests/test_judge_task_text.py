"""MP-372: the semantic judge is told the user's request as text, also for a content-part list.

`[M] 2026-11-30` (fresh review after MP-356): `_scenario_task` passed `str(content)` to the judge,
so a scenario whose last user message was `[{"type": "text", "text": "..."}]`, valid input every
adapter now sends as text, gave the judge `"[{'type': 'text', 'text': '...'}]"` as the request it
should judge equivalence against. The judge now reads its text parts with `message_text_parts`,
the adapters' own reader, one per line. Offline: a recording judge, never the network.
"""

from __future__ import annotations

from modelpin.diff import _scenario_task, diff_scenario
from modelpin.models import Scenario, Trace


def _scenario(content) -> Scenario:
    return Scenario(id="s", name="s", input={"messages": [{"role": "user", "content": content}]})


PARTS = [
    {"type": "text", "text": "Refund order 42"},
    {"type": "image_url", "image_url": {"url": "https://example.test/x.png"}},
    {"type": "text", "text": "to the original card."},
]


def test_a_content_part_list_is_the_judge_task_as_text() -> None:
    task = _scenario_task(_scenario(PARTS))
    assert task == "Refund order 42\nto the original card."  # one part per line, no glued word
    assert "'type'" not in (task or "")


def test_a_string_and_a_missing_content_are_unchanged() -> None:
    assert _scenario_task(_scenario("Refund order 42")) == "Refund order 42"
    assert _scenario_task(_scenario(None)) == ""
    assert _scenario_task(None) is None


def test_the_judge_receives_the_text_through_diff_scenario() -> None:
    seen: list[str | None] = []

    class Judge:
        def equivalent(self, reference, candidate, task=None) -> bool:
            seen.append(task)
            return True

    def side(model: str) -> list[Trace]:
        return [
            Trace(scenario_id="s", model_id=model, run_idx=i, final_output=f"ok {i}")
            for i in range(5)
        ]

    diff_scenario("s", "a", "b", side("a"), side("b"), _scenario(PARTS), judge=Judge())
    assert seen, "the judge was not called"
    assert set(seen) == {"Refund order 42\nto the original card."}
