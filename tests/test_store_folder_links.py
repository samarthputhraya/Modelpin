"""SA-21: a linked FOLDER on the way to a store file is refused, not written through.

`[M] 2026-12-01` re-test of the SA-05 fix: files in `.modelpin/` that were links were replaced,
but a `.modelpin/runs` folder that was a link (a committed symlink on Linux/macOS, a junction
on Windows) still received `check-*.json` / `check-*.md` outside the repository.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from modelpin.storage import write_no_follow


def _make_dir_link(link, target) -> bool:
    """A directory symlink, or on Windows a junction (no admin right needed). False if neither."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":
        r = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True
        )
        return r.returncode == 0
    return False


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / ".modelpin").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


def test_a_linked_runs_folder_is_refused_and_nothing_lands_outside(repo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    if not _make_dir_link(repo / ".modelpin" / "runs", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    with pytest.raises(OSError, match="refusing to write through"):
        write_no_follow(repo / ".modelpin" / "runs" / "check-x.json", "{}")
    assert list(outside.iterdir()) == []


def test_a_linked_store_folder_is_refused(repo, tmp_path):
    outside = tmp_path / "outside2"
    outside.mkdir()
    (repo / ".modelpin").rmdir()
    if not _make_dir_link(repo / ".modelpin", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    with pytest.raises(OSError, match="refusing to write through"):
        write_no_follow(repo / ".modelpin" / "last-report.md", "report")
    assert list(outside.iterdir()) == []


def test_ordinary_nested_folders_still_work(repo):
    (repo / ".modelpin" / "runs").mkdir()
    written = write_no_follow(repo / ".modelpin" / "runs" / "check-x.json", "{}")
    assert written.read_text(encoding="utf-8") == "{}"


def test_a_relative_path_from_the_working_directory_is_checked_too(repo, tmp_path):
    outside = tmp_path / "outside3"
    outside.mkdir()
    if not _make_dir_link(repo / ".modelpin" / "runs", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    with pytest.raises(OSError):
        write_no_follow(os.path.join(".modelpin", "runs", "check-y.md"), "x")
    assert list(outside.iterdir()) == []
