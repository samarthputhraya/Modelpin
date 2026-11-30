"""MP-364: the pre-spend line prices only the scenarios `check` will actually replay.

`[M] 2026-11-30` (fresh review) a baseline with no recorded fingerprints (written before they
shipped, or arriving inside a clone) made `check` announce "4 scenario(s) ... -> 20 replays,
>=20 paid calls + up to 180 judge calls", then skip every scenario as unverifiable and make
zero calls. A scenario whose definition changed since its baseline is skipped the same way.
The pre-spend number is a claim (ADR-0019, MP-32), so it counts what will run. Offline.
"""

from __future__ import annotations

import json
import re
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
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    return project


def _plan(demo: Path) -> tuple[str, int]:
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    flat = " ".join(r.output.split())
    m = re.search(r"\| (\d+) scenario\(s\) from \S+ -> (\d+) replays", flat)
    assert m, r.output
    return f"{m.group(1)}/{m.group(2)}", r.exit_code


def test_a_clean_baseline_prices_every_scenario(demo) -> None:
    assert _plan(demo) == ("4/20", 1)


def test_a_baseline_with_no_fingerprints_prices_nothing(demo) -> None:
    path = demo / ".modelpin" / "baseline-demo-model-v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data.pop("fingerprints")
    path.write_text(json.dumps(data), encoding="utf-8")
    assert _plan(demo) == ("0/0", 3)


def test_the_plan_line_says_how_many_it_left_out(demo) -> None:
    """Review: "0 scenario(s) ... -> 0 replays" read as an empty folder."""
    f = demo / "scenarios" / "greeting.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["input"]["messages"][-1]["content"] += " (edited)"
    f.write_text(json.dumps(data), encoding="utf-8")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    flat = " ".join(r.output.split())
    assert "; 1 skipped (no usable baseline), named after the run" in flat


def test_a_full_run_adds_nothing_to_the_plan_line(demo) -> None:
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert "skipped (no usable baseline)" not in " ".join(r.output.split())


def test_a_scenario_changed_since_its_baseline_is_not_priced(demo) -> None:
    f = demo / "scenarios" / "greeting.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["input"]["messages"][-1]["content"] += " (edited)"
    f.write_text(json.dumps(data), encoding="utf-8")
    plan, _ = _plan(demo)
    assert plan == "3/15"


def _edit(demo: Path, name: str) -> None:
    f = demo / "scenarios" / name
    data = json.loads(f.read_text(encoding="utf-8"))
    data["input"]["messages"][-1]["content"] += " (edited)"
    f.write_text(json.dumps(data), encoding="utf-8")


def test_a_stale_scenario_is_not_counted_as_compared(demo) -> None:
    """Fourth defect hunt: a stale scenario stayed in `compared`, so the migration report said
    it compared every recorded run while one scenario was never replayed."""
    _edit(demo, "greeting.json")
    runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    md = (demo / ".modelpin" / "migration-report.md").read_text(encoding="utf-8")
    assert "| Scenarios compared | 3 |" in md
    assert re.search(r"\| Recorded runs of `demo-model-v1` compared \| 15 \|", md), md


def test_the_uneven_warning_never_names_a_scenario_that_is_not_replayed(demo) -> None:
    path = demo / ".modelpin" / "baseline-demo-model-v1.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["scenarios"]["greeting"] = data["scenarios"]["greeting"][:3]
    path.write_text(json.dumps(data), encoding="utf-8")
    _edit(demo, "greeting.json")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert "different numbers of recorded runs" not in " ".join(r.output.split()), r.output


def test_a_stale_scenario_is_not_listed_under_its_own_match_mode(demo) -> None:
    """Claims review: the pre-run note named a stale scenario as compared under its own mode."""
    f = demo / "scenarios" / "greeting.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["match"] = "subset"
    data["input"]["messages"][-1]["content"] += " (edited)"
    f.write_text(json.dumps(data), encoding="utf-8")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    flat = " ".join(r.output.split())
    assert "scenario `match` overrides -- subset: greeting" not in flat, flat
    assert "greeting" in flat  # still named, as skipped
