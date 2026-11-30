"""MP-162: the published Report states what its run count could detect, never more or less.

`[M] 2026-11-30` `modelpin report --runs 3` on the demo printed "1 regression(s)" in its headline
and, in Coverage, that nothing below could have fired and that no change could have been
reported in any scenario at any effect size. At 3 runs a side (strict or unordered matching)
only the two-sided tool-call and argument tests are blind; the refusal, text-assertion and judge
checks reach exactly 0.05, so they catch a change seen on every candidate run and no reference
run. Which scenarios count as underpowered is unchanged, so every headline keeps its kind
(Incomplete stays Incomplete); the sentences now say what the run could and could not detect.
At 2 runs, where nothing can reach 0.05, the wording is unchanged. Offline.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app

runner = CliRunner()


@pytest.fixture()
def demo(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    monkeypatch.chdir(project)
    return project


def _md(demo: Path, runs: int, to: str) -> str:
    out = demo / f"rep-{runs}-{to}"
    r = runner.invoke(
        app,
        ["report", "--from", "demo-model-v1", "--to", to, "--runs", str(runs),
         "--provider", "fake", "--fixtures", "traces.json", "--suite-dir", "scenarios",
         "--output-dir", str(out)],
    )  # fmt: skip
    assert r.exit_code == 0, r.output
    return " ".join(next(out.glob("*.md")).read_text(encoding="utf-8").split())


def test_a_three_run_regression_is_never_beside_nothing_could_be_reported(demo) -> None:
    md = _md(demo, 3, "demo-model-v2")
    assert "1 regression(s)" in md
    assert "no change could have been reported" not in md
    assert "nothing below could have fired" not in md
    assert "**Run count:** all 4 scenario(s) were compared at 3 runs per side" in md
    assert "only for a change seen on all 3 candidate runs and none of the 3 reference runs" in md
    assert "the tool-call and argument checks cannot reach it at all" in md


def test_a_clean_three_run_report_stays_incomplete_with_true_words(demo) -> None:
    md = _md(demo, 3, "demo-model-v1")
    assert (
        "❔ **Incomplete: at this run count the tool-call checks could not have reported a "
        "change, and the other checks only one seen on every run.**" in md
    )
    assert "a change in tool calls or their arguments could not have been reported" in md
    assert "No behavioral change observed" not in md
    assert "could not have reported a regression at all" not in md


def test_a_tool_only_change_at_three_runs_is_not_called_reportable(demo) -> None:
    """Claims review: "only a change on every run could have been reported" read as if one
    WOULD have been, but a tool-trajectory change on 3 of 3 runs goes unreported at 3 runs."""
    fx = demo / "traces.json"
    records = json.loads(fx.read_text(encoding="utf-8"))
    v2_refund = [
        r
        for r in records
        if r["model_id"] == "demo-model-v2" and r["scenario_id"] == "refund_request"
    ]
    v3 = [
        {**r, "model_id": "demo-model-v3"}
        for r in records
        if r["model_id"] == "demo-model-v1" and r["scenario_id"] != "refund_request"
    ] + [{**r, "model_id": "demo-model-v3"} for r in v2_refund]
    fx.write_text(json.dumps(records + v3), encoding="utf-8")
    md = _md(demo, 3, "demo-model-v3")
    assert "only a change on every run could have been reported" not in md
    assert "the tool-call checks could not have reported a change" in md


def test_two_runs_keeps_the_strong_wording(demo) -> None:
    md = _md(demo, 2, "demo-model-v1")
    assert "❔ **Incomplete: this run could not have reported a change.**" in md
    assert "no change could have been reported in them at any effect size" in md


def test_five_runs_has_no_run_count_line(demo) -> None:
    assert "**Run count:**" not in _md(demo, 5, "demo-model-v1")
