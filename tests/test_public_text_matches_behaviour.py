"""MP-410: public text that said something the code does not do.

`[M] 2026-11-30` a claims-against-behaviour hunt on `main` e6370f0 found, among others:
`action.yml` documented `verdict-exit-code` as 0, 1 or 3 although the step writes the raw exit
code, 4 included; `fail-on-regression` was described as failing "on a regression" although it
gates every non-zero code; README and `check --help` said a bad flag value exits 4, but
`--runs abc` exits 2; `check --help` printed internal history and pointers to ADRs that are not
published; and a guide said the judge warning misses a dated alias, which it catches.

Each test pins a published sentence to the code it describes: the exit-code, `watch` and
`--help` tests run the CLI; the sampling, reasoning-model and judge tests read the constants and
functions the text summarises; the Action tests read the step the text documents. Offline.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import _same_model, app
from modelpin.providers.anthropic import _SAMPLING_FREE_API_VERSION, accepts_sampling
from modelpin.providers.openai import _REASONING_PREFIXES

REPO = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _action_description(name: str) -> str:
    m = re.search(
        rf"^  {re.escape(name)}:\n    description: \"([^\"]*)\"", _read("action.yml"), re.M
    )
    assert m, f"action.yml has no entry {name!r} with a one-line description"
    return m.group(1)


def _row(rel: str, start: str) -> str:
    rows = [ln for ln in _read(rel).splitlines() if ln.startswith(start)]
    assert len(rows) == 1, (rel, start, rows)
    return rows[0]


# ------------------------------------------------------------------ the GitHub Action


def test_the_check_step_writes_the_raw_code_and_every_code_is_documented_and_annotated() -> None:
    text = _read("action.yml")
    assert "code=$?" in text and 'echo "code=$code" >> "$GITHUB_OUTPUT"' in text
    desc = _action_description("verdict-exit-code")
    for code in (
        "0: no regression",
        "1: a behavioral regression",
        "3: the run could not answer",
        "4: Modelpin could not run",
        "2: a usage error",
    ):
        assert code in desc
    for code in "1234":  # a documented code is never annotated as "unexpected"
        assert f'"$MP_CODE" = "{code}"' in text, code
    readme_row = _row("actions/README.md", "| `verdict-exit-code` |")
    for code in "01234":
        assert f"`{code}` =" in readme_row, code


def test_fail_on_regression_says_it_gates_every_non_zero_code() -> None:
    text = _read("action.yml")
    assert "inputs.fail-on-regression == 'true' && steps.check.outputs.code != '0'" in text
    desc = _action_description("fail-on-regression")
    assert "exits anything but 0: 1 (a regression), 3" in desc and "or 2 (a usage error)" in desc
    row = _row("actions/README.md", "| `fail-on-regression` |")
    assert "anything but `0`" in row and "`2` (a usage error)" in row
    assert "never fails the job, whatever it exits" in row


# ------------------------------------------------------------------ exit codes and --help


@pytest.mark.parametrize(
    ("argv", "code", "other"),
    [(["--runs", "abc"], 2, "`--match nonsense`"), (["--match", "nonsense"], 4, "`--runs abc`")],
)
def test_the_exit_code_tables_name_flags_that_exit_as_they_say(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str], code: int, other: str
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models: [a]\nproviders: [fake]\n", encoding="utf-8")
    result = runner.invoke(app, ["check", "--to", "m", "--provider", "fake", *argv])
    assert result.exit_code == code, result.output
    assert argv[0].lstrip("-") in result.output  # refused for this flag, not for something else
    shown = f"`{' '.join(argv)}`"
    for doc in ("README.md", "docs/how-it-works.md"):
        row = _row(doc, f"| `{code}` |")
        assert shown in row and other not in row, (doc, row)


def _help_blocks() -> dict[str, str]:
    out = runner.invoke(app, ["check", "--help"]).output
    found = re.findall(r"^ {4}([0-4])  (.*?)(?=^ {4}[0-4]  |^\s*$)", out, re.M | re.S)
    return {code: " ".join(body.split()) for code, body in found}


def test_check_help_lists_each_code_with_its_own_example_and_no_internal_history() -> None:
    blocks = _help_blocks()
    assert sorted(blocks) == ["0", "1", "2", "3", "4"], blocks
    assert "--runs abc" in blocks["2"] and "--runs abc" not in blocks["4"]
    assert "--match nonsense" in blocks["4"] and "--match nonsense" not in blocks["2"]
    assert "Fix the error printed above" in blocks["4"]
    out = runner.invoke(app, ["check", "--help"]).output
    for internal in ("ADR-", "[M]", "MP-", "_fail", "abstain", "we do not emit it"):
        assert internal not in out, internal


# ------------------------------------------------------------------ what each provider is sent


def test_the_claude_sampling_rule_is_stated_with_the_api_version_the_code_reads() -> None:
    assert not accepts_sampling("claude-haiku-4-5", _SAMPLING_FREE_API_VERSION)
    assert accepts_sampling("claude-haiku-4-5", "2023-06-01")
    guide_row = _row("docs/writing-scenarios.md", "| `input.temperature`")
    assert (
        f"Claude gets neither on the API version current Anthropic SDKs send ({_SAMPLING_FREE_API_VERSION})"
        in guide_row
    )
    assert f"API version older than {_SAMPLING_FREE_API_VERSION}" in " ".join(
        _read("README.md").split()
    )
    assert f"version {_SAMPLING_FREE_API_VERSION}" in " ".join(
        _read("docs/how-it-works.md").split()
    )


def test_every_reasoning_model_prefix_the_code_uses_is_named() -> None:
    guide_row = _row("docs/writing-scenarios.md", "| `input.temperature`")
    how = " ".join(_read("docs/how-it-works.md").split())
    for prefix in _REASONING_PREFIXES:
        shown = f"`{prefix}*`" if prefix.startswith("gpt-") else f"`{prefix}`"
        assert shown in guide_row and shown in how, prefix


def test_the_judge_warning_does_catch_the_dated_snapshots_the_guide_names() -> None:
    guide = " ".join(_read("docs/writing-scenarios.md").split())
    assert "does not recognise a dated alias" not in guide
    assert _same_model("claude-haiku-4-5@20251001", "claude-haiku-4-5")
    assert _same_model("gpt-4.1-mini-2025-04-14", "gpt-4.1-mini")
    assert not _same_model("openai/gpt-4.1-mini", "gpt-4.1-mini")  # the gap the guide states
    assert "`claude-haiku-4-5@20251001`, `gpt-4.1-mini-2025-04-14`" in guide
    assert "(`openai/gpt-4.1-mini` judging `gpt-4.1-mini`) is not recognised" in guide


def test_how_it_works_quotes_the_plan_line_readme_pins() -> None:
    """`tests/test_readme_cost_sample.py` runs `check` and pins README's plan line; the guide
    quotes the same line, so it is held to README's."""
    plan = next(
        ln for ln in _read("README.md").splitlines() if ln.startswith("provider=openai from=")
    )
    assert plan in _read("docs/how-it-works.md").splitlines()


# ------------------------------------------------------------------ watch under the offline demo


def test_watch_under_fake_ignores_models_and_judge_but_not_scanned_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = {"source_url": "https://example.test/deprecations", "fetched_at": "2026-09-17"}
    registry = {
        "schema": 2,
        "models": [
            {"id": "gpt-4-0314", "provider": "openai", "status": "retired",
             "retired_at": "2026-08-05", "replacement_id": "gpt-6-luna", **src},
            {"id": "gpt-6-luna", "provider": "openai", "status": "active", **src},
        ],
    }  # fmt: skip
    monkeypatch.chdir(tmp_path)
    (tmp_path / "models.json").write_text(json.dumps(registry), encoding="utf-8")
    (tmp_path / "modelpin.yaml").write_text(
        "models: [gpt-4-0314]\njudge_model: gpt-4-0314\nproviders: [fake]\n", encoding="utf-8"
    )
    argv = ["watch", "--registry", "models.json"]
    assert runner.invoke(app, argv).exit_code == 0
    (tmp_path / "app.py").write_text('client.create(model="gpt-4-0314")\n', encoding="utf-8")
    assert runner.invoke(app, [*argv, "--scan"]).exit_code == 1
    row = " ".join(_row("README.md", "| `modelpin watch` |").split())
    assert "neither `models:` nor `judge_model` sets the exit code" in row
    assert "ids found by `--scan` still do" in row
