"""MP-358: an unknown top-level key in a scenario file is named, never silently ignored.

`[M] 2026-11-30` `Scenario` ignores extra keys, so `"assertion"` (singular) dropped the
assertion and its finding (`OK? 2 scenario(s) unchanged` where the right key gave a MINOR),
a top-level `"tools"` sent no tools, and `"match_mode"` left the scenario on `strict`. The
loader still accepts such a file, so an older or annotated suite keeps running; the run now
says which key is ignored and, where it can, what was meant. Offline.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.scenarios import load_scenarios, unrecognised_scenario_keys

REPO = Path(__file__).resolve().parents[1]
runner = CliRunner()


@pytest.fixture()
def demo(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    monkeypatch.chdir(project)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    return project


def _edit(path: Path, **changes) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _check(demo: Path) -> str:
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    return " ".join(r.output.split())


def test_a_misspelt_assertions_key_is_named_with_the_right_spelling(demo) -> None:
    f = demo / "scenarios" / "invoice_parse.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    _edit(f, assertion=data["assertions"], assertions=None)
    out = _check(demo)
    assert "1 top-level key(s) in your scenario files are not scenario fields" in out
    assert "`assertion` (invoice_parse): did you mean `assertions`?" in out


def test_misplaced_and_near_miss_keys_get_their_hint(demo) -> None:
    _edit(demo / "scenarios" / "greeting.json", tools=[], match_mode="subset")
    out = _check(demo)
    assert "`tools` (greeting): this belongs under `input`" in out
    assert "`match_mode` (greeting): did you mean `match`?" in out
    assert "a scenario reads `id` / `name` / `kind` / `input` / `assertions` / `match`" in out


def test_underscore_keys_and_correct_files_say_nothing(demo) -> None:
    _edit(demo / "scenarios" / "greeting.json", _comment="why this exists", _draft=True)
    out = _check(demo)
    assert "not scenario fields" not in out


def test_the_file_still_loads_so_an_older_suite_keeps_running(demo) -> None:
    _edit(demo / "scenarios" / "greeting.json", legacy_field=1)
    assert "greeting" in {s.id for s in load_scenarios(demo / "scenarios")}
    assert unrecognised_scenario_keys(demo / "scenarios") == {"legacy_field": ["greeting"]}


def test_no_committed_suite_carries_an_unknown_top_level_key() -> None:
    """Every example suite this repo ships reads cleanly, so the note is never noise on them."""
    for suite in sorted(p for p in (REPO / "examples").iterdir() if p.is_dir()):
        assert unrecognised_scenario_keys(suite) == {}, suite.name
