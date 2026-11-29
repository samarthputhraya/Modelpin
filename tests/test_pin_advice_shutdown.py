"""MP-345: "Pin to <from> until resolved" names the vendor's shutdown date when there is one.

`[M] 2026-11-29` reproduced offline: a regression from `gpt-4o-mini` (the registry's alias of
`gpt-4o-mini-2024-07-18`, shut down 2027-01-14, replacement `gpt-6-luna`) printed "Pin to
gpt-4o-mini until resolved" on the console and in the PR comment, and nothing in the console
output, `last-report.md`, `migration-report.md` or the run archive named the date. Run on 10
January that advice expires in four days; run after the 14th it can't be followed at all.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin import cli, watcher
from modelpin.cli import app
from modelpin.models import Model, ModelStatus

runner = CliRunner()


def _check(tmp_path: Path, monkeypatch, *, today: date, old: str = "gpt-4o-mini"):
    """The offline demo, its fixtures relabelled so the baseline model is `old`."""
    monkeypatch.setattr(watcher, "_today", lambda: today)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    monkeypatch.chdir(project)
    for name in ("traces.json", "modelpin.yaml"):
        f = project / name
        text = f.read_text(encoding="utf-8").replace("demo-model-v1", old)
        f.write_text(text.replace("demo-model-v2", "gpt-6-luna"), encoding="utf-8")
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    result = runner.invoke(app, ["check", "--to", "gpt-6-luna", "--fixtures", "traces.json"])
    assert result.exit_code == 1, result.output  # the demo's two confirmed regressions
    report = (project / ".modelpin" / "last-report.md").read_text(encoding="utf-8")
    return " ".join(result.output.split()), report


def test_before_the_shutdown_the_pin_names_its_end(tmp_path, monkeypatch) -> None:
    console, report = _check(tmp_path, monkeypatch, today=date(2027, 1, 10))
    assert (
        "-> Pin to gpt-4o-mini until resolved. Its vendor shuts it down on 2027-01-14, "
        "so a pin lasts only until then." in console
    ), console
    assert (
        "→ Pin to `gpt-4o-mini` until resolved, or review the full diff above. Its vendor "
        "shuts it down on 2027-01-14, so a pin lasts only until then." in report
    ), report


def test_after_the_shutdown_there_is_no_pin_advice(tmp_path, monkeypatch) -> None:
    console, report = _check(tmp_path, monkeypatch, today=date(2027, 1, 20))
    assert "Pin to" not in console and "Pin to" not in report
    assert (
        "-> gpt-4o-mini was shut down on 2027-01-14, so it can't be pinned: review the diff "
        "above before relying on gpt-6-luna." in console
    ), console
    assert (
        "→ `gpt-4o-mini` was shut down on 2027-01-14, so it can't be pinned: review the full "
        "diff above before relying on `gpt-6-luna`." in report
    ), report


def test_a_model_with_no_shutdown_keeps_the_plain_advice(tmp_path, monkeypatch) -> None:
    console, report = _check(tmp_path, monkeypatch, today=date(2027, 1, 10), old="demo-model-v1")
    assert "-> Pin to demo-model-v1 until resolved." in console
    assert "shuts it down" not in console and "shut down" not in console
    assert "→ Pin to `demo-model-v1` until resolved, or review the full diff above." in report
    assert "shuts it down" not in report


@pytest.mark.parametrize(
    ("row", "today", "expected"),
    [
        # A far-off date on a row the vendor still marks active: no doubt cast on the pin.
        (dict(status="active", retired_at=date(2028, 6, 1)), date(2027, 1, 1), None),
        # Inside the notice window.
        (
            dict(status="deprecated", retired_at=date(2027, 3, 1)),
            date(2027, 1, 1),
            (date(2027, 3, 1), False),
        ),
        # Past the date, whatever the row still says.
        (
            dict(status="deprecated", retired_at=date(2027, 3, 1)),
            date(2027, 3, 1),
            (date(2027, 3, 1), True),
        ),
        # Retired with no date published: still not pinnable.
        (dict(status="retired"), date(2027, 1, 1), (None, True)),
        # Deprecated but undated: nothing to add to the advice.
        (dict(status="deprecated"), date(2027, 1, 1), None),
    ],
)
def test_which_rows_change_the_advice(monkeypatch, row, today, expected) -> None:
    entry = Model(
        id="m-1",
        provider="openai",
        source_url="https://example.invalid/deprecations",
        fetched_at=date(2026, 11, 29),
        **{**row, "status": ModelStatus(row["status"])},
    )
    monkeypatch.setattr(watcher, "load_registry", lambda *a, **k: [entry])
    monkeypatch.setattr(watcher, "_today", lambda: today)
    got = cli._from_shutdown("m-1")
    assert (tuple(got) if got is not None else None) == expected
    assert cli._from_shutdown("not-in-the-registry") is None
