"""MP-385: `modelpin report` sends the run's `reasoning_effort` and the Report says what was sent.

`[M] 2026-11-30` (second defect hunt, stub client, main e6370f0): with `reasoning_effort: high` in
modelpin.yaml, `baseline` sent `reasoning_effort: high` and `report` sent none, and the published
Report, whose settings table is the record a reader re-runs from, said nothing about it. A
Report on gpt-5.x measured the model's default effort while the user's config named another.
`report` now resolves the effort as `check` does (`--reasoning-effort`, else the config), the
settings table states the effort each side was SENT (read off the traces), and the reproduce
command carries the flag. Offline: a stub OpenAI client, never the network.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from modelpin import cli
from modelpin.cli import app
from modelpin.providers.openai import OpenAIAdapter

runner = CliRunner()


def _response(content: str = "ok"):
    message = SimpleNamespace(
        role="assistant",
        content=content,
        tool_calls=None,
        refusal=None,
        model_dump=lambda exclude_none=False: {"role": "assistant", "content": content},
    )
    usage = SimpleNamespace(prompt_tokens=3, completion_tokens=2)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=usage
    )


class Client:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return _response()


def _suite(root: Path) -> Path:
    suite = root / "suite"
    suite.mkdir()
    for sid in ("a", "b"):
        scenario = {
            "id": sid,
            "name": sid,
            "kind": "single",
            "input": {"messages": [{"role": "user", "content": f"hi {sid}"}]},
        }
        (suite / f"{sid}.json").write_text(json.dumps(scenario), encoding="utf-8")
    return suite


def _run(tmp_path, monkeypatch, config: str, *extra: str):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text(config, encoding="utf-8")
    suite = _suite(tmp_path)
    client = Client()
    monkeypatch.setattr(cli, "_adapter", lambda provider, fixtures: OpenAIAdapter(client=client))
    r = runner.invoke(
        app,
        [
            "report",
            "--from",
            "gpt-5.1",
            "--to",
            "gpt-5.2",
            "--provider",
            "openai",
            "--runs",
            "2",
            "--suite-dir",
            str(suite),
            "--output-dir",
            str(tmp_path / "out"),
            *extra,
        ],
    )
    assert r.exit_code == 0, r.output
    md = next((tmp_path / "out").glob("*.md")).read_text(encoding="utf-8")
    sidecar = json.loads(next((tmp_path / "out").glob("*.json")).read_text(encoding="utf-8"))
    return r, client, md, sidecar


def test_the_configured_effort_is_sent_on_every_replay(tmp_path, monkeypatch) -> None:
    r, client, md, sidecar = _run(tmp_path, monkeypatch, "reasoning_effort: high\n")
    assert len(client.requests) == 8  # 2 scenarios x 2 runs x 2 models
    assert {req.get("reasoning_effort") for req in client.requests} == {"high"}
    assert "| Reasoning effort | Reasoning effort sent: `gpt-5.1` `high` on every scenario" in md
    assert "`gpt-5.2` `high` on every scenario" in md
    assert "--reasoning-effort high" in sidecar["meta"]["reproduce_cmd"]
    assert sidecar["meta"]["reproduce_cmd"] in md
    assert "reasoning_effort=high" in r.output


def test_the_flag_overrides_the_config(tmp_path, monkeypatch) -> None:
    _, client, md, sidecar = _run(
        tmp_path, monkeypatch, "reasoning_effort: high\n", "--reasoning-effort", "low"
    )
    assert {req.get("reasoning_effort") for req in client.requests} == {"low"}
    assert "`gpt-5.2` `low` on every scenario" in md
    assert "--reasoning-effort low" in sidecar["meta"]["reproduce_cmd"]


def test_an_unknown_effort_is_refused_before_anything_is_spent(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    suite = _suite(tmp_path)
    client = Client()
    monkeypatch.setattr(cli, "_adapter", lambda provider, fixtures: OpenAIAdapter(client=client))
    r = runner.invoke(
        app,
        ["report", "--from", "gpt-5.1", "--to", "gpt-5.2", "--provider", "openai"]
        + ["--suite-dir", str(suite), "--reasoning-effort", "turbo"],
    )
    assert r.exit_code == 4 and "must be one of" in r.output
    assert client.requests == []


def test_unset_sends_nothing_and_the_reproduce_command_is_unchanged(tmp_path, monkeypatch):
    _, client, md, sidecar = _run(tmp_path, monkeypatch, "")
    assert all("reasoning_effort" not in req for req in client.requests)
    assert "not sent (the model's default) on every scenario" in md
    assert "--reasoning-effort" not in sidecar["meta"]["reproduce_cmd"]


@pytest.mark.parametrize("config", ["", "reasoning_effort: high\n"])
def test_a_report_with_no_reasoning_model_has_no_effort_row(tmp_path, monkeypatch, config):
    """The demo models are not reasoning models: no row, as `check`'s reports say nothing."""
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    if config:
        cfg = Path("modelpin.yaml")
        cfg.write_text(cfg.read_text(encoding="utf-8") + config, encoding="utf-8")
    r = runner.invoke(
        app,
        ["report", "--from", "demo-model-v1", "--to", "demo-model-v2", "--fixtures"]
        + ["traces.json", "--suite-dir", "scenarios", "--output-dir", "out"],
    )
    assert r.exit_code == 0, r.output
    md = next(Path("out").glob("*.md")).read_text(encoding="utf-8")
    assert "| Reasoning effort |" not in md


def _run_suite(tmp_path, monkeypatch, config: str, scenarios: list[dict], frm: str, to: str):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text(config, encoding="utf-8")
    suite = tmp_path / "suite"
    suite.mkdir()
    for sc in scenarios:
        (suite / f"{sc['id']}.json").write_text(json.dumps(sc), encoding="utf-8")
    client = Client()
    monkeypatch.setattr(cli, "_adapter", lambda provider, fixtures: OpenAIAdapter(client=client))
    r = runner.invoke(
        app,
        ["report", "--from", frm, "--to", to, "--provider", "openai", "--runs", "2"]
        + ["--suite-dir", str(suite), "--output-dir", str(tmp_path / "out")],
    )
    assert r.exit_code == 0, r.output
    md = next((tmp_path / "out").glob("*.md")).read_text(encoding="utf-8")
    sidecar = json.loads(next((tmp_path / "out").glob("*.json")).read_text(encoding="utf-8"))
    return r, md, sidecar


def _sc(sid: str, **inp) -> dict:
    return {
        "id": sid,
        "name": sid,
        "kind": "single",
        "input": {"messages": [{"role": "user", "content": f"hi {sid}"}], **inp},
    }


def test_a_skipped_scenario_is_not_counted_in_the_effort_row(tmp_path, monkeypatch) -> None:
    """Claims review: `high` with tools to gpt-5.6-sol is refused before it is sent, so the
    scenario is skipped; the row said "`high` on every scenario" over a Report listing it."""
    tool = {"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}
    r, md, sidecar = _run_suite(
        tmp_path,
        monkeypatch,
        "reasoning_effort: high\n",
        [_sc("a", tools=[tool]), _sc("b")],
        "gpt-5.2",
        "gpt-5.6-sol",
    )
    assert sidecar["meta"]["skipped"] == ["a"]
    tail = "Counted over the 1 compared scenario(s); the 1 skipped scenario(s) are not included."
    assert tail in md
    assert tail in " ".join(r.output.split())


def test_a_model_compared_with_itself_is_stated_once(tmp_path, monkeypatch) -> None:
    _, md, _ = _run_suite(
        tmp_path, monkeypatch, "reasoning_effort: low\n", [_sc("a")], "gpt-5.2", "gpt-5.2"
    )
    row = next(line for line in md.splitlines() if line.startswith("| Reasoning effort |"))
    assert row.count("`gpt-5.2`") == 1 and "`low` on every scenario" in row
