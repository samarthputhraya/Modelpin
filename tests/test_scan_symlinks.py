"""MP-397: `scan` still does not descend into a directory symlink.

`os.walk(followlinks=False)` never entered a symlinked folder. The deferred walk MP-397 added for
junctions must not start doing so, or a symlink into a folder the scan skips on purpose (here
`node_modules`) would be read. Runs wherever a symlink can be made without privilege (Linux and
macOS CI; Windows only with Developer Mode).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from modelpin.detector import scan_repo


def test_a_symlink_into_a_skipped_folder_is_not_scanned(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "node_modules" / "pkg").mkdir(parents=True)
    (repo / "app.py").write_text('MODEL = "gpt-4o-mini"\n', encoding="utf-8")
    (repo / "node_modules" / "pkg" / "x.py").write_text('M = "gpt-4.1-nano"\n', encoding="utf-8")
    try:
        os.symlink(repo / "node_modules" / "pkg", repo / "vendored", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot make a symlink here: {exc}")
    assert {h["model"] for h in scan_repo(repo)} == {"gpt-4o-mini"}


def test_a_symlink_to_a_folder_inside_the_repo_lists_its_ids_once(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "shared").mkdir(parents=True)
    (repo / "shared" / "lib.py").write_text('M = "gpt-4.1-nano"\n', encoding="utf-8")
    try:
        os.symlink(repo / "shared", repo / "a_pkg", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot make a symlink here: {exc}")
    hits = scan_repo(repo)
    assert [h["model"] for h in hits] == ["gpt-4.1-nano"]
    assert Path(hits[0]["file"]).parent.name == "shared"
