"""MP-384: a baseline file belongs to the model it says it holds.

`[M] 2026-11-30` (second defect hunt, Windows): the file-name rule maps `/` and other characters
to `_`, and Windows and macOS file names ignore case, so two model ids can share one
`baseline-<id>.json`. `baseline --model Demo-Model-V1` replaced `demo-model-v1`'s recording, and
the next `check` compared against the wrong model and printed "unchanged", exit 0. `check --from
openai_demo-model-v1`, never recorded, loaded `openai/demo-model-v1`'s file. The rule itself is
frozen (output contract), so the file's own `model_id` is checked on read and on write. These
tests use `x/y` and `x_y`, which share a file on every OS. Offline.
"""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.models import Trace
from modelpin.storage import BaselineError, baseline_path, load_baseline, save_baseline

runner = CliRunner()


def _runs(model: str) -> dict[str, list[Trace]]:
    return {
        "s": [
            Trace(scenario_id="s", model_id=model, run_idx=i, final_output="ok") for i in range(5)
        ]
    }


def test_the_two_ids_really_share_one_file(tmp_path) -> None:
    assert baseline_path("x/y", tmp_path) == baseline_path("x_y", tmp_path)


def test_recording_another_model_never_replaces_the_file(tmp_path) -> None:
    path = save_baseline(_runs("x/y"), "x/y", tmp_path)
    before = path.read_bytes()
    with pytest.raises(BaselineError, match="already holds the baseline of 'x/y'"):
        save_baseline(_runs("x_y"), "x_y", tmp_path)
    assert path.read_bytes() == before


def test_loading_another_models_file_is_refused(tmp_path) -> None:
    save_baseline(_runs("x/y"), "x/y", tmp_path)
    with pytest.raises(BaselineError, match="holds the runs of 'x/y', not 'x_y'"):
        load_baseline("x_y", tmp_path)
    assert set(load_baseline("x/y", tmp_path)) == {"s"}


def test_re_recording_the_same_model_still_works(tmp_path) -> None:
    save_baseline(_runs("x/y"), "x/y", tmp_path)
    save_baseline(_runs("x/y"), "x/y", tmp_path)
    assert set(load_baseline("x/y", tmp_path)) == {"s"}


def test_a_file_with_no_model_id_is_left_to_the_old_rules(tmp_path) -> None:
    """A hand-written or very old store without `model_id` is not refused for lacking it."""
    path = baseline_path("x_y", tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"scenarios": {"s": [t.model_dump(mode="json") for t in _runs("x_y")["s"]]}}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert set(load_baseline("x_y", tmp_path)) == {"s"}
    save_baseline(_runs("x_y"), "x_y", tmp_path)


def test_check_from_an_id_that_was_never_recorded_is_could_not_measure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    store = tmp_path / "modelpin-demo" / ".modelpin"
    save_baseline(_runs("demo/model-v1"), "demo/model-v1", store)
    r = runner.invoke(
        app,
        ["check", "--from", "demo_model-v1", "--to", "demo-model-v2", "--fixtures", "traces.json"],
    )
    assert r.exit_code == 3, r.output
    assert "holds the runs of 'demo/model-v1', not 'demo_model-v1'" in " ".join(r.output.split())


def test_baseline_refuses_before_it_replays_anything(tmp_path, monkeypatch) -> None:
    """Claims review: the refusal came only at save time, after every (paid) replay. With
    fixtures that hold no trace for `x_y`, a replay attempt fails with "no canned trace", so
    seeing the ownership refusal instead proves nothing was replayed."""
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    store = tmp_path / "modelpin-demo" / ".modelpin"
    path = save_baseline(_runs("x/y"), "x/y", store)
    before = path.read_bytes()
    r = runner.invoke(app, ["baseline", "--model", "x_y", "--fixtures", "traces.json"])
    out = " ".join(r.output.split())
    assert r.exit_code == 4, r.output
    assert "already holds the baseline of 'x/y'" in out
    assert "no canned trace" not in out
    assert "Traceback" not in r.output
    assert path.read_bytes() == before


def _write_as(path, model: str) -> None:
    """A store file at `path` whose payload says it holds `model` (a hand rename or copy)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    runs = [t.model_dump(mode="json") for t in _runs(model)["s"]]
    path.write_text(json.dumps({"model_id": model, "scenarios": {"s": runs}}), encoding="utf-8")


def test_a_renamed_file_is_named_as_renamed_not_as_a_shared_name(tmp_path) -> None:
    """Claims review: `baseline-prod.json` copied from `baseline-demo.json` was refused as
    "maps to the same file name", which is false, and the advice led to a second error."""
    _write_as(baseline_path("prod", tmp_path), "demo")
    with pytest.raises(BaselineError) as got:
        load_baseline("prod", tmp_path)
    msg = str(got.value)
    assert "holds the runs of 'demo', not 'prod'" in msg
    assert "renamed or copied" in msg and "same file name" not in msg
    assert "set \"model_id\" in the file to 'prod'" in msg
    # First-run review: "otherwise record 'prod'" led straight into the refusal below, because
    # the file is still in the way. The advice moves it first.
    assert "move this file out of the store, then record 'prod'" in msg
    with pytest.raises(BaselineError) as got:
        save_baseline(_runs("prod"), "prod", tmp_path)
    msg = str(got.value)
    assert "renamed or copied" in msg and "Nothing was replaced" in msg


def test_a_case_only_difference_is_judged_by_the_disk(tmp_path) -> None:
    """`Demo-V1` and `demo-v1` share a file only where the file system ignores case. Asked of
    the disk: a shared file is "same file name" and is named as the disk spells it; on a
    case-sensitive disk the same bytes can only have been renamed by hand."""
    path = baseline_path("demo-v1", tmp_path)
    _write_as(path, "Demo-V1")
    case_blind = baseline_path("DEMO-V1", tmp_path).exists()
    with pytest.raises(BaselineError) as got:
        load_baseline("demo-v1", tmp_path)
    msg = str(got.value)
    if case_blind:
        assert "map to the same file name" in msg
    else:
        assert "renamed or copied" in msg
    if case_blind:
        with pytest.raises(BaselineError) as got:
            save_baseline(_runs("DEMO-V1"), "DEMO-V1", tmp_path)
        assert "baseline-demo-v1.json" in str(got.value)
        assert "baseline-DEMO-V1.json" not in str(got.value)
