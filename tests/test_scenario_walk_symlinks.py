"""MP-399: the scenario walk still does not descend into a directory symlink.

`os.walk(followlinks=False)` never entered a symlinked folder, and the deferred walk MP-399 added
for junctions must not start doing so: `[M] 2026-11-30` claims review, WSL, a symlink
`b_other_case -> real` made the walk list `real/s.json` twice, which `load_scenarios` refuses as
two scenarios sharing an id. Runs wherever a symlink can be made without privilege (Linux and
macOS CI; Windows only with Developer Mode).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from modelpin.scenarios import _scenario_files, load_scenarios


def test_a_symlinked_folder_is_not_walked(tmp_path: Path) -> None:
    root = tmp_path / "scenarios"
    (root / "real").mkdir(parents=True)
    doc = {"id": "s", "name": "s", "input": {"messages": [{"role": "user", "content": "s"}]}}
    (root / "real" / "s.json").write_text(json.dumps(doc), encoding="utf-8")
    try:
        os.symlink(root / "real", root / "b_link", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot make a symlink here: {exc}")
    assert _scenario_files(root) == [root / "real" / "s.json"]
    assert [s.id for s in load_scenarios(root)] == ["s"]
