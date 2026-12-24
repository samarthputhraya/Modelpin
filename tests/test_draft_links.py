"""MP-445: `modelpin draft` writes its files only inside the working directory, never through a link.

`[M] 2026-12-05` reproduced on Linux with an offline adapter: a dangling link at
`scenarios/.drafts/refund.json` made the draft land at the link's target outside the
repository, and a `.drafts/` folder that was a link put every draft in the outside folder, both
with exit 0. Store writes already refuse this (SA-05, SA-21); drafts now do too.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from modelpin import cli
from modelpin.cli import app
from modelpin.models import Trace
from modelpin.providers.base import ProviderAdapter

runner = CliRunner()
REPLY = {"scenarios": [{"id": "refund", "user_message": "Order A-1 arrived broken."}]}


class _Drafter(ProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def run(self, scenario, model_id, run_idx=0):
        self.calls += 1
        return Trace(scenario_id=scenario.id, model_id=model_id, final_output=json.dumps(REPLY))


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
    root, outside = tmp_path / "repo", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "app.py").write_text("SYSTEM = 'refunds desk'\n", encoding="utf-8")
    monkeypatch.chdir(root)
    drafter = _Drafter()
    monkeypatch.setattr(cli, "_adapter", lambda provider, fixtures: drafter)
    return root, outside, drafter


def _draft(*extra):
    return runner.invoke(
        app, ["draft", "app.py", "--model", "gpt-4o-mini", "--provider", "openai", *extra]
    )


def test_a_dangling_link_in_drafts_is_left_alone_and_nothing_lands_outside(repo):
    root, outside, _ = repo
    drafts = root / "scenarios" / ".drafts"
    drafts.mkdir(parents=True)
    victim = outside / "victim.txt"  # never created: the link dangles
    try:
        os.symlink(victim, drafts / "refund.json")
    except (OSError, NotImplementedError):
        pytest.skip("this system cannot create a file symlink")
    result = _draft()
    assert result.exit_code == 0, result.output
    assert not victim.exists(), "the draft went through the link"
    assert (drafts / "refund.json").is_symlink(), "the committed link was replaced"
    assert json.loads((drafts / "refund_2.json").read_text(encoding="utf-8"))["id"] == "refund_2"


def test_a_dangling_folder_link_named_like_a_draft_is_skipped_before_the_call(repo):
    """`[M] 2026-12-15` claims review: `is_symlink()` does not see a Windows junction, so a
    dangling junction named `refund.json` was picked, and the write failed after the paid call."""
    root, outside, drafter = repo
    drafts = root / "scenarios" / ".drafts"
    drafts.mkdir(parents=True)
    if not _make_dir_link(drafts / "refund.json", outside / "gone"):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    result = _draft()
    assert result.exit_code == 0, result.output
    assert drafter.calls == 1
    assert json.loads((drafts / "refund_2.json").read_text(encoding="utf-8"))["id"] == "refund_2"
    assert list(outside.iterdir()) == []


def test_a_linked_drafts_folder_from_the_config_is_refused_before_the_paid_call(repo):
    root, outside, drafter = repo
    (root / "scenarios").mkdir()
    if not _make_dir_link(root / "scenarios" / ".drafts", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    result = _draft()
    assert result.exit_code == 4, result.output
    assert "outside this directory" in result.output
    assert drafter.calls == 0, "a refusal must cost no model call"
    assert list(outside.iterdir()) == []


def test_a_linked_drafts_folder_under_an_explicit_dir_is_refused_too(repo):
    root, outside, drafter = repo
    (root / "scenarios").mkdir()
    if not _make_dir_link(root / "scenarios" / ".drafts", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    result = _draft("--scenarios-dir", "scenarios")
    assert result.exit_code == 4, result.output
    assert "refusing to write through" in " ".join(result.output.split())
    assert "paid call" not in result.output, "a refusal must not announce a call first"
    assert drafter.calls == 0
    assert list(outside.iterdir()) == []


def test_a_linked_scenarios_folder_is_refused(repo):
    root, outside, drafter = repo
    if not _make_dir_link(root / "scenarios", outside):
        pytest.skip("this system can create neither a directory symlink nor a junction")
    result = _draft("--scenarios-dir", "scenarios")
    assert result.exit_code == 4, result.output
    assert drafter.calls == 0
    assert list(outside.iterdir()) == []


def test_a_config_scenarios_dir_outside_the_directory_is_refused(repo):
    root, outside, drafter = repo
    (root / "modelpin.yaml").write_text(
        "models: [gpt-4o-mini]\nscenarios_dir: ../outside\n", encoding="utf-8"
    )
    result = _draft()
    assert result.exit_code == 4, result.output
    assert "outside this directory" in result.output
    assert drafter.calls == 0
    assert list(outside.iterdir()) == []


def test_an_explicit_scenarios_dir_outside_is_the_users_choice(repo):
    root, outside, _ = repo
    result = _draft("--scenarios-dir", str(outside / "scenarios"))
    assert result.exit_code == 0, result.output
    assert (outside / "scenarios" / ".drafts" / "refund.json").is_file()


def test_ordinary_drafts_are_still_written(repo):
    root, _, drafter = repo
    result = _draft()
    assert result.exit_code == 0, result.output
    assert drafter.calls == 1
    written = root / "scenarios" / ".drafts" / "refund.json"
    assert json.loads(written.read_text(encoding="utf-8"))["id"] == "refund"
