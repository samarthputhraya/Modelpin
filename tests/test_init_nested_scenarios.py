"""MP-366: `init` agrees with the loader about whether a suite already has scenarios.

`[M] 2026-11-30` `init` checked `scenarios/*.json` (one level) while `load_scenarios` reads
every level (MP-199). A suite kept in subfolders therefore looked empty, and `init` added its
starter `sentiment.json` to it: one more paid scenario in every later run.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.scenarios import load_scenarios, scenario_file_paths

runner = CliRunner()

_SCENARIO = {
    "id": "invoice_parse",
    "name": "Parse an invoice",
    "input": {"messages": [{"role": "user", "content": "Total of: 2 x 3"}]},
}


def _nested_suite(root: Path) -> Path:
    d = root / "scenarios" / "billing"
    d.mkdir(parents=True)
    (d / "invoice_parse.json").write_text(json.dumps(_SCENARIO), encoding="utf-8")
    return root / "scenarios"


def test_init_does_not_add_the_starter_to_a_nested_suite(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    scen = _nested_suite(tmp_path)
    r = runner.invoke(app, ["init"])
    assert r.exit_code == 0, r.output
    assert not (scen / "sentiment.json").exists(), r.output
    assert [s.id for s in load_scenarios(scen)] == ["invoice_parse"]


def test_init_still_adds_the_starter_when_only_drafts_or_reserved_files_exist(
    tmp_path, monkeypatch
) -> None:
    """The loader skips `.drafts/` and reserved names, so `init` must not count them."""
    monkeypatch.chdir(tmp_path)
    scen = tmp_path / "scenarios"
    (scen / ".drafts").mkdir(parents=True)
    (scen / ".drafts" / "d.json").write_text(json.dumps(_SCENARIO), encoding="utf-8")
    (scen / "manifest.json").write_text("{}", encoding="utf-8")
    r = runner.invoke(app, ["init"])
    assert r.exit_code == 0, r.output
    assert (scen / "sentiment.json").exists(), r.output


def test_scenario_file_paths_is_the_loader_s_file_set(tmp_path) -> None:
    scen = _nested_suite(tmp_path)
    (scen / "top.json").write_text(json.dumps({**_SCENARIO, "id": "top"}), encoding="utf-8")
    (scen / "results").mkdir()
    (scen / "results" / "r.json").write_text("{}", encoding="utf-8")
    names = sorted(p.name for p in scenario_file_paths(scen))
    assert names == ["invoice_parse.json", "top.json"]
    assert len(names) == len(load_scenarios(scen))
    assert scenario_file_paths(tmp_path / "missing") == []


def test_init_over_an_existing_suite_says_so_and_never_points_at_a_starter(
    tmp_path, monkeypatch
) -> None:
    """First-run audit: with no starter written, Next still said "copy the starter file"."""
    monkeypatch.chdir(tmp_path)
    _nested_suite(tmp_path)
    r = runner.invoke(app, ["init"])
    flat = " ".join(r.output.split())
    assert "Found 1 existing scenario(s) in scenarios/ and left them alone." in flat
    assert "You already have 1 scenario(s) in scenarios/" in flat
    assert "copy the starter file" not in flat


def test_init_in_an_empty_directory_still_points_at_the_starter(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    r = runner.invoke(app, ["init"])
    flat = " ".join(r.output.split())
    assert "copy the starter file" in flat and "existing scenario" not in flat
