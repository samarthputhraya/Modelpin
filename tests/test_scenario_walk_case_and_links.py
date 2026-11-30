"""MP-399: the scenario walk cannot hide a folder behind its visited set.

`[M] 2026-11-30` (claims review on MP-397, which fixed the same two flaws in `scan`):
- the visited set was keyed on `normcase`, so in a case-sensitive folder (`fsutil file
  setCaseSensitiveInfo`, no admin needed) the real folders `Foo` and `foo` shared one key and one
  folder's scenarios were never loaded: a silent clearance for those scenarios;
- a folder link that sorted before its target claimed it, so the target's scenarios were read
  through the link's path, and a link path past the Windows length limit could not be read.
Windows only: junctions and case-sensitive folders are what reach these paths.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from modelpin.scenarios import _scenario_files, load_scenarios

_winapi = pytest.importorskip("_winapi")


def _scenario(folder: Path, sid: str, fname: str | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    doc = {"id": sid, "name": sid, "input": {"messages": [{"role": "user", "content": sid}]}}
    (folder / (fname or f"{sid}.json")).write_text(json.dumps(doc), encoding="utf-8")


def test_two_scenario_folders_that_differ_only_in_case_are_both_loaded(tmp_path: Path) -> None:
    root = tmp_path / "scenarios"
    root.mkdir()
    r = subprocess.run(
        ["fsutil", "file", "setCaseSensitiveInfo", str(root), "enable"],
        capture_output=True,
        text=True,
    )
    try:
        assert r.returncode == 0
        (root / "Foo").mkdir()
        (root / "foo").mkdir()
    except (AssertionError, FileExistsError):
        pytest.skip(f"cannot make a case-sensitive folder here: {r.stdout.strip() or r.stderr}")
    _scenario(root / "Foo", "upper")
    _scenario(root / "foo", "lower")
    assert sorted(s.id for s in load_scenarios(root)) == ["lower", "upper"]


def test_a_folder_reached_by_a_link_that_sorts_first_is_read_by_its_own_path(
    tmp_path: Path,
) -> None:
    root = tmp_path / "scenarios"
    _scenario(root / "z_real", "s")
    _winapi.CreateJunction(str(root / "z_real"), str(root / "a_link"))
    assert _scenario_files(root) == [root / "z_real" / "s.json"]
    assert [s.id for s in load_scenarios(root)] == ["s"]


def test_a_link_too_long_to_read_through_does_not_stop_the_load(tmp_path: Path) -> None:
    root = tmp_path / "scenarios"
    fname = "s_" + "x" * 40 + ".json"
    _scenario(root / "z", "s", fname)
    long_name = "a" * max(1, 240 - len(str(root)))
    _winapi.CreateJunction(str(root / "z"), str(root / long_name))
    assert len(str(root / long_name / fname)) > 260
    assert [s.id for s in load_scenarios(root)] == ["s"]
