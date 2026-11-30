"""MP-398: text from scenario files, baselines and model ids is printed as text, not markup.

`[M] 2026-11-30` (third defect hunt): Rich reads `[...]` in a console string as markup, so a
value holding `[/]` raised `MarkupError` and the command stopped with a traceback. Two `baseline`
warnings named scenario ids raw, `check`'s two "changed since its baseline" lines printed the
fingerprint read from the baseline file raw, and the line each command prints before it starts
held the scenarios folder raw. Separately,
`migration-report.md`'s run table wrote model ids as code spans made for prose: GitHub splits a
table row on `|` before it reads a code span, so a `|` in an id cut its cell short. Offline.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.report.migration import MigrationFacts, render_migration_report

runner = CliRunner()

KEY = "sk-" + "a1B2" * 12  # key-shaped, so `baseline` warns about it


def _demo(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    demo = tmp_path / "modelpin-demo"
    monkeypatch.chdir(demo)
    return demo


def test_a_scenario_id_with_brackets_in_the_key_warning_is_printed_as_text(
    tmp_path, monkeypatch
) -> None:
    demo = _demo(tmp_path, monkeypatch)
    sid = "faq[/]"
    scenario = {"id": sid, "name": "n", "input": {"messages": [{"role": "user", "content": "x"}]}}
    for f in (demo / "scenarios").glob("*.json"):
        f.unlink()
    (demo / "scenarios" / "a.json").write_text(json.dumps(scenario), encoding="utf-8")
    traces = [{"scenario_id": sid, "model_id": "demo-model-v1", "final_output": f"use {KEY}"}]
    (demo / "t.json").write_text(json.dumps(traces), encoding="utf-8")
    r = runner.invoke(app, ["baseline", "--fixtures", "t.json"])
    out = " ".join(r.output.split())
    assert "MarkupError" not in r.output and r.exit_code == 0, r.output
    assert f"a key-shaped token appears in the recorded traces for: {sid} (" in out


def test_a_bracketed_fingerprint_in_a_baseline_is_printed_as_text(tmp_path, monkeypatch) -> None:
    demo = _demo(tmp_path, monkeypatch)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    path = next((demo / ".modelpin").glob("baseline-*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    sid = next(iter(data["fingerprints"]))
    data["fingerprints"][sid] = "[/]"
    path.write_text(json.dumps(data), encoding="utf-8")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    out = " ".join(r.output.split())
    assert "MarkupError" not in r.output and "Traceback" not in r.output, r.output
    assert "recorded against [/]" in out
    assert r.exit_code != 1 or "REGRESSION" in out  # never a crash read as a regression


def _facts(**kw) -> MigrationFacts:
    base = dict(
        date_iso="2026-11-30 12:00 UTC",
        from_model="a|b",
        to_model="c|d",
        provider="openai",
        runs=5,
        match_mode="strict",
        modelpin_version="0.5.7",
        judge_model="j|k",
        baseline_runs=5,
        candidate_runs=5,
        judge_calls=3,
        tokens_in=1,
        tokens_out=1,
        reasoning_note="reasoning effort sent: `a|b` `high` on every scenario.",
    )
    return MigrationFacts(**(base | kw))


def _cells(row: str) -> int:
    """Cells GitHub sees in a table row: split on `|` that is not escaped."""
    import re

    return len(re.split(r"(?<!\\)\|", row.strip().strip("|")))


def test_every_row_of_the_run_table_keeps_two_cells_with_pipes_in_ids() -> None:
    md = render_migration_report([], _facts())
    table = md.split("## The run", 1)[1].split("\n\n", 2)[1]
    rows = [r for r in table.splitlines() if r.startswith("|") and not r.startswith("|---")]
    assert len(rows) > 5
    bad = [r for r in rows if _cells(r) != 2]
    assert bad == [], bad
    assert "| Reasoning effort | Reasoning effort sent:" in md


def test_a_scenario_id_with_brackets_in_the_empty_runs_warning_is_printed_as_text(
    tmp_path, monkeypatch
) -> None:
    """The third hunt's own case: an id `faq[/]` whose recorded run is empty."""
    demo = _demo(tmp_path, monkeypatch)
    sid = "faq[/]"
    scenario = {"id": sid, "name": "n", "input": {"messages": [{"role": "user", "content": "x"}]}}
    for f in (demo / "scenarios").glob("*.json"):
        f.unlink()
    (demo / "scenarios" / "a.json").write_text(json.dumps(scenario), encoding="utf-8")
    traces = [{"scenario_id": sid, "model_id": "demo-model-v1", "final_output": ""}]
    (demo / "t.json").write_text(json.dumps(traces), encoding="utf-8")
    r = runner.invoke(app, ["baseline", "--fixtures", "t.json"])
    assert "MarkupError" not in r.output and r.exit_code == 0, r.output
    assert f"empty for: {sid} (" in " ".join(r.output.split())


def _bracketed_scenarios_dir(demo: Path) -> str:
    """Move the demo's scenarios under a folder path holding `[/]` and point the config at it."""
    target = demo / "sc[" / "]x"
    target.mkdir(parents=True)
    for f in (demo / "scenarios").glob("*.json"):
        f.rename(target / f.name)
    cfg = demo / "modelpin.yaml"
    text = cfg.read_text(encoding="utf-8")
    assert text.count("scenarios_dir: scenarios\n") == 1
    text = text.replace("scenarios_dir: scenarios\n", 'scenarios_dir: "sc[/]x"\n')
    cfg.write_text(text, encoding="utf-8")
    return "sc[/]x"


def test_a_bracketed_scenarios_folder_in_the_plan_line_is_printed_as_text(
    tmp_path, monkeypatch
) -> None:
    demo = _demo(tmp_path, monkeypatch)
    src = _bracketed_scenarios_dir(demo)
    r = runner.invoke(app, ["baseline", "--fixtures", "traces.json"])
    assert "MarkupError" not in r.output and r.exit_code == 0, r.output
    assert src in r.output
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert "MarkupError" not in r.output and "Traceback" not in r.output, r.output
    assert src in r.output


def test_a_bracketed_store_folder_is_printed_as_text(tmp_path, monkeypatch) -> None:
    _demo(tmp_path, monkeypatch)
    r = runner.invoke(app, ["baseline", "--fixtures", "traces.json", "--store-dir", "st[bold]x"])
    assert r.exit_code == 0, r.output
    assert "st[bold]x" in r.output.replace("\n", "")


def test_every_scenario_stale_with_a_bracketed_fingerprint_is_printed_as_text(
    tmp_path, monkeypatch
) -> None:
    """The line `check` prints when nothing could be compared (exit 3), not reached above."""
    demo = _demo(tmp_path, monkeypatch)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    path = next((demo / ".modelpin").glob("baseline-*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["fingerprints"] = {sid: "[/]" for sid in data["fingerprints"]}
    path.write_text(json.dumps(data), encoding="utf-8")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert "MarkupError" not in r.output and "Traceback" not in r.output, r.output
    assert r.exit_code == 3, r.output
    assert "recorded against [/]" in " ".join(r.output.split())
