"""MP-397: `scan` walks each real directory once, so a folder link back into the repo ends.

`[M] 2026-11-30` (third defect hunt, Windows): `os.walk` descends into an NTFS junction, and a
junction that points at an ancestor INSIDE the repo passes the boundary check (MP-241), which
only refuses links that leave the repo. One junction to the root gave a copy of every hit per
level until the path reached the length limit (26 in the first test below); two junctions to
the root kept `mp scan` walking past 20 seconds. Creating a junction needs no privilege on Windows; elsewhere `os.walk` does not
follow a directory symlink at all, so these tests run where a junction can be made.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from modelpin.detector import scan_repo

_winapi = pytest.importorskip("_winapi")  # Windows only: the loop needs a junction


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text('MODEL = "gpt-4o-mini"\n', encoding="utf-8")
    return repo


def test_one_link_back_to_the_root_reports_each_hit_once(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _winapi.CreateJunction(str(repo), str(repo / "again"))
    hits = scan_repo(repo)
    assert [(h["model"], Path(h["file"]).name) for h in hits] == [("gpt-4o-mini", "app.py")]


def test_two_links_back_to_the_root_end(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _winapi.CreateJunction(str(repo), str(repo / "a"))
    _winapi.CreateJunction(str(repo), str(repo / "b"))
    result: list[list[dict]] = []
    t = threading.Thread(target=lambda: result.append(scan_repo(repo)), daemon=True)
    t.start()
    t.join(timeout=20)
    assert not t.is_alive(), "scan_repo was still walking after 20 s"
    assert [Path(h["file"]).name for h in result[0]] == ["app.py"]


def test_a_link_to_a_folder_inside_the_repo_is_read_once_by_its_real_path(tmp_path: Path) -> None:
    """MP-241's kept case: a link to a shared folder inside the repo. Real folders are walked
    before any link, so the file is listed once, under its own path, even when the link's name
    sorts first."""
    repo = _repo(tmp_path)
    (repo / "z_shared").mkdir()
    (repo / "z_shared" / "lib.py").write_text('M = "gpt-4.1-nano"\n', encoding="utf-8")
    _winapi.CreateJunction(str(repo / "z_shared"), str(repo / "a_pkg"))
    hits = scan_repo(repo)
    assert sorted(h["model"] for h in hits) == ["gpt-4.1-nano", "gpt-4o-mini"]
    lib = next(h for h in hits if h["model"] == "gpt-4.1-nano")
    assert Path(lib["file"]).parent.name == "z_shared"


def test_a_link_that_sorts_first_and_is_too_long_to_read_through_does_not_hide_its_target(
    tmp_path: Path,
) -> None:
    """Claims review: with the link walked first, its folder was marked seen; where the path
    through the link was past the Windows length limit the file could not be read, and the real
    folder was then skipped, so the id was never listed."""
    repo = _repo(tmp_path)
    (repo / "z").mkdir()
    # The link path stays under the 248 characters a folder can be created at; the file name
    # takes the path THROUGH the link past 260, while the path through `z` stays short.
    fname = "deep_" + "x" * 30 + ".py"
    (repo / "z" / fname).write_text('M = "gpt-4.1-nano"\n', encoding="utf-8")
    long_name = "a" * max(1, 240 - len(str(repo)))
    _winapi.CreateJunction(str(repo / "z"), str(repo / long_name))
    assert len(str(repo / long_name / fname)) > 260
    hits = scan_repo(repo)
    assert "gpt-4.1-nano" in {h["model"] for h in hits}


def test_two_real_folders_that_differ_only_in_case_are_both_read(tmp_path: Path) -> None:
    """Claims review: in a case-sensitive folder `Foo` and `foo` are two folders; a visited
    set keyed on `normcase` merged them and skipped one."""
    import subprocess

    repo = _repo(tmp_path)
    cs = repo / "cs"
    cs.mkdir()  # the flag is set on an empty folder
    r = subprocess.run(
        ["fsutil", "file", "setCaseSensitiveInfo", str(cs), "enable"],
        capture_output=True,
        text=True,
    )
    try:
        assert r.returncode == 0
        (cs / "Foo").mkdir()
        (cs / "foo").mkdir()
    except (AssertionError, FileExistsError):
        pytest.skip(f"cannot make a case-sensitive folder here: {r.stdout.strip() or r.stderr}")
    (cs / "Foo" / "a.py").write_text('M = "gpt-4o"\n', encoding="utf-8")
    (cs / "foo" / "b.py").write_text('M = "gpt-4.1-nano"\n', encoding="utf-8")
    models = {h["model"] for h in scan_repo(repo)}
    assert {"gpt-4o", "gpt-4.1-nano"} <= models
