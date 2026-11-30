"""MP-404: `migration-report.md` names the scenarios dropped since the baseline and withholds the
clearance for them, as the PR comment does (MP-333).

`[M] 2026-11-30` (fourth defect hunt, main e6370f0): with a baselined scenario's file removed,
the PR comment said `1 scenario(s) recorded in the m-old baseline are not in this run, so m-new
was NOT checked on them: s1`, while the migration report said "No change in behavior was found
on the scenarios tested; switching to m-new looks safe for them" and never named `s1`. Offline.
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.models import DiffResult, DiffVerdict
from modelpin.report.migration import MigrationFacts, render_migration_report

runner = CliRunner()


def _facts() -> MigrationFacts:
    return MigrationFacts(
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


def _clean() -> list[DiffResult]:
    return [
        DiffResult(
            scenario_id="s0", from_model="m-old", to_model="m-new", verdict=DiffVerdict.unchanged
        )
    ]


def test_a_dropped_scenario_is_named_and_the_clearance_withheld() -> None:
    md = render_migration_report(_clean(), _facts(), dropped=["s1"])
    assert "not in this run, so `m-new` was NOT checked on them: `s1`" in md
    assert "is not cleared yet" in md


def test_nothing_dropped_reads_as_before() -> None:
    assert render_migration_report(_clean(), _facts()) == render_migration_report(
        _clean(), _facts(), dropped=()
    )
    assert "is not cleared yet" not in render_migration_report(_clean(), _facts())


def test_check_names_a_scenario_whose_file_was_removed(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    demo = tmp_path / "modelpin-demo"
    monkeypatch.chdir(demo)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    (demo / "scenarios" / "greeting.json").unlink()
    runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    md = Path(demo / ".modelpin" / "migration-report.md").read_text(encoding="utf-8")
    flat = " ".join(md.split())
    assert "NOT checked on them: `greeting`" in flat, md
