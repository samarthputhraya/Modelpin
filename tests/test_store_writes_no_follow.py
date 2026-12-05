"""Every file Modelpin writes into its store replaces the path itself, never what it links to.

MP-326. `[M] 2026-11-26` security audit: store writes followed symlinks, so a repository that
shipped `.modelpin/last-report.md` (or `migration-report.md`, a run file, or the baseline's
fixed `.tmp` name) as a link made `check` or `baseline` overwrite the link's target, outside
the repository. `write_no_follow` writes a fresh temporary file and renames it over the path:
a rename replaces a link, it does not write through it.

The symlink tests skip where creating a symlink needs a privilege (Windows by default); CI on
Linux runs them.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.models import Trace
from modelpin.storage import ensure_store, save_baseline, write_no_follow

runner = CliRunner()


def _symlink(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create a symlink here: {exc}")


def test_a_symlink_in_the_path_is_replaced_and_its_target_is_untouched(tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL\n", encoding="utf-8")
    store = tmp_path / "store"
    store.mkdir()
    _symlink(store / "last-report.md", victim)
    write_no_follow(store / "last-report.md", "REPORT\n")
    assert victim.read_text(encoding="utf-8") == "ORIGINAL\n"
    assert not (store / "last-report.md").is_symlink()
    assert (store / "last-report.md").read_text(encoding="utf-8") == "REPORT\n"


def test_a_dangling_gitignore_link_is_left_alone(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.mkdir()
    target = tmp_path / "created-outside"
    _symlink(store / ".gitignore", target)
    ensure_store(store)
    assert not target.exists(), "ensure_store wrote through a dangling .gitignore link"


def test_a_planted_tmp_link_cannot_redirect_the_baseline(tmp_path: Path) -> None:
    victim = tmp_path / "victim.json"
    victim.write_text("ORIGINAL\n", encoding="utf-8")
    store = tmp_path / "store"
    store.mkdir()
    _symlink(store / "baseline-m1.json.tmp", victim)
    traces = {"s": [Trace(scenario_id="s", model_id="m1", final_output="ok")]}
    path = save_baseline(traces, "m1", store_dir=store)
    assert victim.read_text(encoding="utf-8") == "ORIGINAL\n"
    assert json.loads(path.read_text(encoding="utf-8"))["model_id"] == "m1"


def test_check_never_writes_its_reports_through_a_link(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "repo"
    (root / "scenarios").mkdir(parents=True)
    (root / "modelpin.yaml").write_text(
        "models:\n  - m1\nscenarios_dir: scenarios\nproviders:\n  - fake\nruns: 5\n",
        encoding="utf-8",
    )
    scenario = {"id": "s", "name": "s", "input": {"messages": [{"role": "user", "content": "hi"}]}}
    (root / "scenarios" / "s.json").write_text(json.dumps(scenario), encoding="utf-8")
    (root / "traces.json").write_text(
        json.dumps(
            [
                {"scenario_id": "s", "model_id": "m1", "final_output": "Refund issued."},
                {"scenario_id": "s", "model_id": "m2", "final_output": "Refund issued."},
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(root)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    victims = {}
    for name in ("last-report.md", "migration-report.md"):
        victims[name] = tmp_path / f"victim-{name}"
        victims[name].write_text("ORIGINAL\n", encoding="utf-8")
        (root / ".modelpin" / name).unlink(missing_ok=True)
        _symlink(root / ".modelpin" / name, victims[name])
    res = runner.invoke(app, ["check", "--to", "m2", "--fixtures", "traces.json"])
    assert res.exit_code == 0, res.output
    for name, victim in victims.items():
        assert victim.read_text(encoding="utf-8") == "ORIGINAL\n", name
        written = root / ".modelpin" / name
        assert not written.is_symlink() and written.read_text(encoding="utf-8").strip(), name


def test_an_ordinary_file_is_replaced_and_no_temporary_file_is_left(tmp_path: Path) -> None:
    target = tmp_path / "last-report.md"
    target.write_text("OLD\n", encoding="utf-8")
    write_no_follow(target, "NEW\n")
    assert target.read_text(encoding="utf-8") == "NEW\n"
    assert [p.name for p in tmp_path.iterdir()] == ["last-report.md"]


def test_a_failed_write_raises_oserror_and_cleans_up(tmp_path: Path) -> None:
    (tmp_path / "last-report.md").mkdir()  # a directory where the file should go
    with pytest.raises(OSError):
        write_no_follow(tmp_path / "last-report.md", "NEW\n")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["last-report.md"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_the_file_gets_the_mode_an_ordinary_write_would_have(tmp_path: Path) -> None:
    mask = os.umask(0)
    os.umask(mask)
    write_no_follow(tmp_path / "f", "x")
    assert stat.S_IMODE((tmp_path / "f").stat().st_mode) == 0o666 & ~mask
