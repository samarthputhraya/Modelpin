"""MP-355: a lone UTF-16 surrogate in model output never reaches a file, a report or a judge.

`[M] 2026-11-30` (fresh review, reproduced on `main` e6370f0): a candidate run whose output
was `"Total: 5 \\ud83d"` (what `json.loads` makes of a broken emoji escape) stopped `check`
with `UnicodeEncodeError` while writing `last-report.md`, exit 1, and left that file at 0 bytes.
In the Action, exit 1 plus an empty sticky comment reads as "regression found". The character
is replaced with U+FFFD where it enters a `Trace`. Offline.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.models import ToolCall, Trace, valid_text

runner = CliRunner()
LONE = "\ud83d"


def test_a_lone_surrogate_becomes_the_replacement_character() -> None:
    t = Trace(scenario_id="s", model_id="m", final_output=f"Total: 5 {LONE}")
    assert t.final_output == "Total: 5 �"
    t.final_output.encode("utf-8")  # encodable now


def test_tool_calls_and_messages_are_cleaned_too() -> None:
    t = Trace(
        scenario_id="s",
        model_id="m",
        tool_calls=[{"name": f"look{LONE}up", "arguments": {"q": [f"a{LONE}"], LONE: 1}}],
        messages=[{"role": "assistant", "content": f"hi {LONE}"}],
    )
    assert t.tool_calls[0].name == "look�up"
    assert t.tool_calls[0].arguments == {"q": ["a�"], "�": 1}
    assert t.messages[0]["content"] == "hi �"
    assert ToolCall(name="x", arguments={"k": LONE}).arguments == {"k": "�"}


def test_clean_text_and_real_emoji_are_unchanged() -> None:
    for s in ["", "plain", "Total: 5 \U0001f600", "é ü 中文"]:
        assert valid_text(s) is s
    assert valid_text("😀") == "\U0001f600"  # a surrogate PAIR is the emoji it encodes
    assert valid_text(5) == 5 and valid_text(None) is None


def test_check_writes_its_report_when_model_output_holds_a_lone_surrogate(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    monkeypatch.chdir(project)
    assert runner.invoke(app, ["baseline", "--fixtures", "traces.json"]).exit_code == 0
    before = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    fx = project / "traces.json"
    records = json.loads(fx.read_text(encoding="utf-8"))
    for r in records:
        if r["scenario_id"] == "invoice_parse" and r["model_id"] == "demo-model-v2":
            r["final_output"] = f"Total: 5 {LONE}"
    fx.write_text(json.dumps(records), encoding="utf-8")  # ensure_ascii: stored as \ud83d
    r = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    assert r.exit_code == before.exit_code == 1, r.output  # the demo's real regressions, still
    report = Path(".modelpin/last-report.md").read_text(encoding="utf-8")
    assert report.strip(), "the report must not be left empty"
