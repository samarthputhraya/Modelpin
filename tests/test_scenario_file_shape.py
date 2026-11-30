"""MP-381: a scenario file that holds something other than one JSON object says what it holds.

`[M] 2026-11-30` (claims review on MP-371, also on `main`): a file holding a JSON array, such as
several scenarios in one list, printed "could not be loaded: modelpin.models.Scenario() argument
after ** must be a mapping, not list". That is Python internals, with no word of what a scenario
file must be. Offline.
"""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.scenarios import ScenarioError, load_scenarios

runner = CliRunner()

_ONE = {"id": "a", "name": "a", "input": {"messages": [{"role": "user", "content": "hi"}]}}


@pytest.mark.parametrize(
    "payload, kind",
    [
        ([_ONE, {**_ONE, "id": "b"}], "an array"),
        ("a scenario", "a string"),
        (3, "a number"),
        (1.5, "a number"),
        (True, "true or false"),
        (None, "null"),
    ],
)
def test_the_message_names_what_the_file_holds(tmp_path, payload, kind) -> None:
    (tmp_path / "s.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ScenarioError) as got:
        load_scenarios(tmp_path)
    msg = str(got.value)
    assert f"is not a valid scenario: it holds {kind}" in msg
    assert "a scenario file holds one JSON object" in msg and '"id", "name"' in msg
    assert "argument after **" not in msg and "mapping" not in msg
    assert ("put each in its own .json file" in msg) == isinstance(payload, list)


def test_check_on_an_array_file_is_a_setup_error_not_python_internals(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    (tmp_path / "modelpin-demo" / "scenarios" / "many.json").write_text(
        json.dumps([_ONE, {**_ONE, "id": "b"}]), encoding="utf-8"
    )
    r = runner.invoke(app, ["baseline", "--fixtures", "traces.json"])
    out = " ".join(r.output.split())
    assert r.exit_code == 4, r.output
    assert "many.json is not a valid scenario: it holds an array" in out
    assert "put each in its own .json file" in out
    assert "Traceback" not in r.output and "argument after **" not in out


@pytest.mark.parametrize(
    "payload, kind, remedy",
    [
        ([], "an empty array", "Add a scenario as its own .json file, or delete this one."),
        ([_ONE], "an array", "remove the surrounding [ ] so the file holds the object itself"),
    ],
)
def test_an_empty_or_one_item_array_gets_its_own_advice(tmp_path, payload, kind, remedy) -> None:
    """First-run review: "keep several scenarios" fits neither `[]` nor `[{...}]`."""
    (tmp_path / "s.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ScenarioError) as got:
        load_scenarios(tmp_path)
    msg = str(got.value)
    assert f"it holds {kind}," in msg and remedy in msg
    assert "several scenarios" not in msg


def test_an_object_still_loads(tmp_path) -> None:
    (tmp_path / "s.json").write_text(json.dumps(_ONE), encoding="utf-8")
    assert [s.id for s in load_scenarios(tmp_path)] == ["a"]
