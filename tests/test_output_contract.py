"""MP-342: the output contract, every string, field and file name a program reads back.

`check` and `watch` are read by programs as well as people: CI steps, the GitHub Action, and
integrations that parse the files under `.modelpin/`. Those readers match exact text and exact
keys: the confirmation notes, the coverage line, the not-replayed lines, the run record's
fields, the file names, the safe-id rule, the exit codes, `watch --json`'s keys and the shape
of the embedded registry. `[M] 2026-11-29` three test files quoted some of these strings
(`test_confirm_regression.py`, `test_migration_report.py`, `test_census_contradiction.py`),
none listed the set, and a rewording would have passed every test that did not happen to
quote it.

This file names each one once. A failure here is not a bug report. It says the change will
break a reader that parses the old form: make it on purpose, say so in the CHANGELOG, and
update this file in the same pull request. Offline: the demo suite, the `fake` provider.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import EXIT_SETUP_FAILED, EXIT_UNMEASURED, app
from modelpin.diff.confirm import CONFIRMED_NOTE, UNCONFIRMED_NOTE, UNMEASURED_NOTE
from modelpin.models import DiffResult, DiffVerdict, Model
from modelpin.report import render_pr_comment
from modelpin.storage import baseline_path

REPO = Path(__file__).resolve().parents[1]
runner = CliRunner()


@pytest.fixture(scope="module")
def demo(tmp_path_factory) -> dict:
    """One offline `init --demo` -> `baseline` -> `check` -> `watch --json`, read back."""
    root = tmp_path_factory.mktemp("contract")
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(root)
        assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
        project = root / "modelpin-demo"
        mp.chdir(project)
        base = runner.invoke(app, ["baseline", "--fixtures", "traces.json"])
        check = runner.invoke(app, ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"])
        watch = runner.invoke(app, ["watch", "--json"])
    return {"project": project, "baseline": base, "check": check, "watch": watch}


# ------------------------------------------------------------------------------ exit codes


def test_the_exit_codes() -> None:
    """0 clear, 1 regression, 2 usage error, 3 could not tell, 4 never ran (ADR-0018, ADR-0035)."""
    assert (EXIT_UNMEASURED, EXIT_SETUP_FAILED) == (3, 4)
    assert runner.invoke(app, ["check", "--no-such-option"]).exit_code == 2


def test_the_demo_exits_as_documented(demo: dict) -> None:
    assert demo["baseline"].exit_code == 0, demo["baseline"].output
    assert demo["check"].exit_code == 1, demo["check"].output  # two confirmed regressions
    assert demo["watch"].exit_code == 0, demo["watch"].output


# ------------------------------------------------------------------------------ wording


def test_the_confirmation_notes_are_verbatim() -> None:
    assert CONFIRMED_NOTE == "reproduced on a second set of candidate runs, scored on its own"
    assert UNCONFIRMED_NOTE.startswith("not confirmed: ")
    assert UNMEASURED_NOTE.startswith("could not confirm: ")


def test_the_report_carries_the_confirmation_and_the_coverage_line(demo: dict) -> None:
    md = (demo["project"] / ".modelpin" / "last-report.md").read_text(encoding="utf-8")
    assert f"({CONFIRMED_NOTE})" in md
    coverage = [line for line in md.splitlines() if line.startswith("<sub>coverage: ")]
    assert len(coverage) == 1, "exactly one coverage line"
    assert coverage[0].endswith("</sub>")
    assert coverage[0].startswith("<sub>coverage: inert this run -- "), coverage[0]


def test_the_not_replayed_lines() -> None:
    result = DiffResult(
        scenario_id="kept",
        from_model="a",
        to_model="b",
        verdict=DiffVerdict.unchanged,
        confidence=1.0,
    )
    md = render_pr_comment(
        [result], "a", "b", 5, rejected=[("lost-one", "the provider rejected the request")]
    )
    lines = md.splitlines()
    assert "**COULD NOT REPLAY (1)** - excluded from every number below" in lines
    assert "❗ `lost-one` — the provider rejected the request" in lines


# ------------------------------------------------------------------------------ files


def test_the_files_a_check_writes(demo: dict) -> None:
    store = demo["project"] / ".modelpin"
    assert (store / "last-report.md").is_file()
    assert (store / "migration-report.md").is_file()
    assert (store / "baseline-demo-model-v1.json").is_file()
    stems = {p.stem for p in (store / "runs").iterdir()}
    assert len(stems) == 1, stems
    (stem,) = stems
    assert re.fullmatch(r"check-demo-model-v1-to-demo-model-v2-\d{8}T\d{6}Z", stem), stem
    assert {p.suffix for p in (store / "runs").iterdir()} == {".md", ".json"}


def test_the_safe_id_rule() -> None:
    """Every character outside `A-Za-z0-9._-` becomes `_` in a baseline's file name."""
    assert baseline_path("openai/gpt-4o:2024 x", ".modelpin").name == (
        "baseline-openai_gpt-4o_2024_x.json"
    )
    assert baseline_path("claude-haiku-4-5@20251001", "s").name == (
        "baseline-claude-haiku-4-5_20251001.json"
    )


def test_the_run_record_fields(demo: dict) -> None:
    (path,) = (demo["project"] / ".modelpin" / "runs").glob("check-*.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    assert set(record) == {
        "modelpin_version",
        "from_model",
        "to_model",
        "exit_code",
        "results",
        "candidate_runs",
    }
    assert record["exit_code"] == 1
    for r in record["results"]:
        assert {"scenario_id", "verdict", "explanation", "confidence"} <= set(r), r
    calls = [c for runs in record["candidate_runs"].values() for t in runs for c in t["tool_calls"]]
    assert calls, "the demo's candidate runs call tools"
    assert all(set(c) == {"name", "arguments"} for c in calls), calls[:3]


# ------------------------------------------------------------------------------ watch --json


def test_the_watch_json_keys(demo: dict) -> None:
    doc = json.loads(demo["watch"].stdout)
    assert set(doc) == {"modelpin_version", "today", "exit_code", "registry", "models", "notes"}
    assert set(doc["registry"]) == {"path", "schema", "entries", "newest_fetched_at"}
    assert doc["models"], "the demo declares its models"
    for m in doc["models"]:
        assert set(m) == {
            "id",
            "sources",
            "role",
            "decides_exit",
            "known",
            "status",
            "effective_status",
            "deprecated_at",
            "retired_at",
            "days_remaining",
            "affected",
            "replacement_id",
            "replacement_provider",
            "source_url",
            "fetched_at",
            "notes",
            "modality",
            "has_baseline",
            "baseline_path",
            "check_command",
            "branch",
        }, sorted(m)


# ------------------------------------------------------------------------------ the registry


def test_the_embedded_registry_is_a_plain_literal() -> None:
    """`SEED_MODELS` stays a literal list of dicts, so a reader can take it without running it.

    Anyone who wants the registry from an installed wheel (for `watch --registry` on an older
    version, say) can `ast.literal_eval` it. A computed entry or a helper call would break that.
    """
    source = (REPO / "modelpin" / "watcher" / "registry.py").read_text(encoding="utf-8")
    (node,) = [
        n
        for n in ast.parse(source).body
        if isinstance(n, ast.AnnAssign | ast.Assign)
        and any(
            isinstance(t, ast.Name) and t.id == "SEED_MODELS"
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
        )
    ]
    assert node.value is not None
    entries = ast.literal_eval(node.value)
    assert isinstance(entries, list) and entries
    fields = set(Model.model_fields)
    for e in entries:
        assert isinstance(e, dict), e
        assert {"id", "provider", "source_url", "fetched_at"} <= set(e) <= fields, e.get("id")
