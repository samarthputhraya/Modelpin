"""MP-353: a UTF-8 byte-order mark at the start of a JSON file Modelpin reads.

Windows PowerShell 5.1's `Set-Content -Encoding utf8` and `Out-File -Encoding utf8` write one,
and so do older Notepad builds. `[M] 2026-11-30` with a BOM, a scenario file failed to load
("is not valid JSON: Unexpected UTF-8 BOM", exit 4) and a valid baseline was called corrupt,
with the advice to delete it and re-record (exit 3). After a model's shutdown that recording
cannot be made again. MP-190 had moved only the fixtures read to `utf-8-sig`.

Every JSON file a user can hand-edit or round-trip through a Windows shell is read with
`utf-8-sig` now, which reads a file without a BOM exactly as `utf-8` does. Offline.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.report.suite import read_manifest
from modelpin.scenarios import load_scenarios, unrecognised_assertion_keys
from modelpin.storage import baseline_path, load_baseline, load_baseline_fingerprints
from modelpin.watcher import load_registry
from modelpin.watcher.registry import SEED_MODELS

runner = CliRunner()
BOM = b"\xef\xbb\xbf"


def _add_bom(path: Path) -> None:
    data = path.read_bytes()
    assert not data.startswith(BOM)
    path.write_bytes(BOM + data)


@pytest.fixture()
def demo(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    monkeypatch.chdir(project)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    return project


def test_a_scenario_and_a_baseline_with_a_bom_check_as_without(demo) -> None:
    before = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    for f in (demo / "scenarios").glob("*.json"):
        _add_bom(f)
    _add_bom(baseline_path("demo-model-v1", demo / ".modelpin"))
    after = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert after.exit_code == before.exit_code == 1, after.output
    flat = " ".join(after.output.split())
    assert "not valid JSON" not in flat and "corrupt" not in flat
    assert "CHANGED since the baseline" not in flat  # the fingerprints were read too


def test_each_reader_accepts_a_bom(demo) -> None:
    store = demo / ".modelpin"
    scen = demo / "scenarios"
    ids = sorted(s.id for s in load_scenarios(scen))
    traces = load_baseline("demo-model-v1", store)
    prints = load_baseline_fingerprints("demo-model-v1", store)
    assert prints
    for f in scen.glob("*.json"):
        _add_bom(f)
    _add_bom(baseline_path("demo-model-v1", store))
    assert sorted(s.id for s in load_scenarios(scen)) == ids
    assert unrecognised_assertion_keys(scen) == {}
    assert load_baseline("demo-model-v1", store).keys() == traces.keys()
    assert load_baseline_fingerprints("demo-model-v1", store) == prints


def test_watch_reads_a_baseline_with_a_bom(demo) -> None:
    _add_bom(baseline_path("demo-model-v1", demo / ".modelpin"))
    r = runner.invoke(app, ["watch"])
    assert "could not read" not in r.output, r.output


def test_a_registry_and_a_suite_manifest_with_a_bom(tmp_path) -> None:
    reg = tmp_path / "models.json"
    reg.write_bytes(BOM + json.dumps({"schema": 2, "models": SEED_MODELS[:3]}).encode("utf-8"))
    assert [m.id for m in load_registry(reg)] == [m["id"] for m in SEED_MODELS[:3]]
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(
        BOM + json.dumps({"suite_id": "s", "suite_version": "1.2.3"}).encode("utf-8")
    )
    assert read_manifest(tmp_path) == ("s", "1.2.3")


def _to_utf16(path: Path) -> None:
    """What `Get-Content f > g` (or `$t = Get-Content f; $t > f`) leaves behind in stock
    Windows PowerShell 5.1: UTF-16LE with a byte-order mark. (`Get-Content f | ... > f` onto
    the same file empties it instead; that case is the corrupt-baseline test below.)"""
    path.write_bytes(path.read_text(encoding="utf-8").encode("utf-16"))


def test_a_utf16_baseline_is_could_not_measure_and_is_never_called_deletable(demo) -> None:
    """`[M] 2026-11-30` before MP-353 this was a traceback and exit 1, which reads as a
    regression. It is now exit 3 with advice to re-save the file, not to delete it."""
    _to_utf16(baseline_path("demo-model-v1", demo / ".modelpin"))
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert r.exit_code == 3, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    flat = " ".join(r.output.split())
    assert "not UTF-8 text" in flat and "do not delete it" in flat
    assert "Delete it" not in flat


def test_a_utf16_registry_is_a_message_not_a_traceback(tmp_path) -> None:
    reg = tmp_path / "models.json"
    reg.write_text(json.dumps({"schema": 2, "models": SEED_MODELS[:3]}), encoding="utf-16")
    r = runner.invoke(app, ["watch", "--registry", str(reg)])
    assert r.exit_code == 4, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    assert "not UTF-8 text" in " ".join(r.output.split())


def test_a_utf16_config_is_exit_4_not_a_traceback(demo) -> None:
    """`[M] 2026-11-30` a UTF-16 `modelpin.yaml` crashed every command with exit 1, against the
    README's "4 ... unreadable config"."""
    cfg = demo / "modelpin.yaml"
    cfg.write_bytes(cfg.read_text(encoding="utf-8").encode("utf-16"))
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert r.exit_code == 4, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    assert "not UTF-8 text" in " ".join(r.output.split())


def test_an_emptied_baseline_is_told_to_restore_before_deleting(demo) -> None:
    """`Get-Content f | ... > f` in PowerShell 5.1 leaves a 0-byte file. Once the old model is
    shut down the recording cannot be made again, so restoring from version control comes
    first in the advice."""
    baseline_path("demo-model-v1", demo / ".modelpin").write_bytes(b"")
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert r.exit_code == 3, r.output
    flat = " ".join(r.output.split())
    assert "is corrupt" in flat and "Restore it from version control" in flat
