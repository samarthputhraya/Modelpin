"""MP-405: the migration report's run table names scenarios compared under their own `match`.

`[M] 2026-11-30` (fourth defect hunt): with one scenario declaring `"match": "subset"`, the PR
comment said `⚙️ opt — compared under subset` while `migration-report.md` said
`| Tool-call comparison | strict |` for the whole run. Offline.
"""

from __future__ import annotations

import json
import re

from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.report.migration import MigrationFacts, render_migration_report

runner = CliRunner()


def _facts(**kw) -> MigrationFacts:
    base = dict(
        date_iso="2026-11-30 12:00 UTC",
        from_model="m-old",
        to_model="m-new",
        provider="fake",
        runs=5,
        match_mode="strict",
        modelpin_version="0.5.8",
        judge_model=None,
        baseline_runs=5,
        candidate_runs=5,
        judge_calls=None,
        tokens_in=1,
        tokens_out=1,
    )
    return MigrationFacts(**(base | kw))


def test_the_row_names_every_override() -> None:
    md = render_migration_report(
        [], _facts(match_overrides=(("opt", "subset"), ("b|x", "unordered")))
    )
    row = next(r for r in md.splitlines() if r.startswith("| Tool-call comparison |"))
    assert row == (
        "| Tool-call comparison | `strict`, except `b\\|x` (`unordered`), `opt` (`subset`) |"
    )
    assert len(re.split(r"(?<!\\)\|", row.strip().strip("|"))) == 2


def test_no_override_reads_as_before() -> None:
    md = render_migration_report([], _facts())
    assert "| Tool-call comparison | `strict` |" in md


def test_check_names_a_scenario_that_declared_its_own_mode(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    demo = tmp_path / "modelpin-demo"
    monkeypatch.chdir(demo)
    f = demo / "scenarios" / "greeting.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["match"] = "subset"
    f.write_text(json.dumps(data), encoding="utf-8")
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    md = (demo / ".modelpin" / "migration-report.md").read_text(encoding="utf-8")
    assert "| Tool-call comparison | `strict`, except `greeting` (`subset`) |" in md, md
