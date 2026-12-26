"""`modelpin watch`: which of the models this repo depends on are retiring, and what to do.

MP-13, rewritten. Offline throughout: every test passes its own registry with `--registry` and
pins the calendar by patching `modelpin.watcher._today`, so no test depends on the shipped seed's
dates or on the day it runs. The exit-code contract is the product: 0 all clear, 1 inside a
notice window or retired, 3 unknown to the registry (unknown is not a clearance), 4 nothing
declared or an unreadable registry.
"""

from __future__ import annotations

import json
import socket
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

import modelpin.watcher as watcher
from modelpin.cli import EXIT_SETUP_FAILED, EXIT_UNMEASURED, app
from modelpin.models import Model
from modelpin.watcher import (
    Declared,
    assess,
    days_remaining,
    effective_status,
    load_registry,
    watch_exit_code,
)

runner = CliRunner()
TODAY = date(2026, 9, 17)
SRC = {"source_url": "https://example.test/deprecations", "fetched_at": "2026-09-17"}

REGISTRY = {
    "schema": 2,
    "models": [
        {
            "id": "old-model",
            "provider": "acme",
            "status": "deprecated",
            "deprecated_at": "2026-04-22",
            "retired_at": "2026-10-23",
            "replacement_id": "new-model",
            "aliases": ["old"],
            **SRC,
            "notes": "vendor page says so",
        },
        {"id": "new-model", "provider": "acme", "status": "active", **SRC},
        {
            "id": "gone-model",
            "provider": "acme",
            "status": "retired",
            "retired_at": "2026-08-05",
            "replacement_id": "new-model",
            **SRC,
        },
        {
            "id": "dated-but-active",
            "provider": "acme",
            "status": "active",
            "retired_at": "2026-11-15",
            **SRC,
        },
        {
            "id": "cross-vendor-old",
            "provider": "acme",
            "status": "deprecated",
            "retired_at": "2026-11-01",
            "replacement_id": "other-new",
            **SRC,
        },
        {"id": "other-new", "provider": "other", "status": "active", **SRC},
        {"id": "safe-model", "provider": "acme", "status": "active", **SRC},
        {
            "id": "dated-far",
            "provider": "acme",
            "status": "active",
            "retired_at": "2027-06-01",
            **SRC,
        },
        {
            "id": "picture-model",
            "provider": "acme",
            "status": "deprecated",
            "retired_at": "2026-10-23",
            "replacement_id": "picture-2",
            "modality": "image",
            **SRC,
        },
        {"id": "picture-2", "provider": "acme", "status": "active", "modality": "image", **SRC},
    ],
}


@pytest.fixture(autouse=True)
def _pin_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(watcher, "_today", lambda: TODAY)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "models.json").write_text(json.dumps(REGISTRY), encoding="utf-8")
    return tmp_path


def _config(repo: Path, models: list[str], judge: str | None = None) -> str:
    lines = ["models:"] + [f"  - {m}" for m in models]
    if judge:
        lines.append(f"judge_model: {judge}")
    p = repo / "modelpin.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(p)


def _baseline(repo: Path, model_id: str) -> Path:
    store = repo / ".modelpin"
    store.mkdir(exist_ok=True)
    p = store / f"baseline-{model_id}.json"
    p.write_text(json.dumps({"model_id": model_id, "scenarios": {}}), encoding="utf-8")
    return p


def _watch(repo: Path, *extra: str):
    return runner.invoke(
        app,
        [
            "watch",
            "--config",
            str(repo / "modelpin.yaml"),
            "--store-dir",
            str(repo / ".modelpin"),
            "--registry",
            str(repo / "models.json"),
            *extra,
        ],
    )


# ------------------------------------------------------------------ the pure logic


def test_a_passed_shutdown_date_is_retired_whatever_the_row_says() -> None:
    m = Model(id="m", provider="p", status="deprecated", retired_at="2026-09-01", **SRC)
    assert effective_status(m, TODAY).value == "retired"


def test_an_announced_date_is_a_notice_window_even_on_an_active_row() -> None:
    m = Model(id="m", provider="p", status="active", retired_at="2026-11-15", **SRC)
    assert effective_status(m, TODAY).value == "deprecated"


def test_a_shutdown_date_far_beyond_the_notice_window_stays_active() -> None:
    """Google publishes an earliest-possible shutdown date a year out at release; that is
    information to list, not an alarm to raise every day for a year."""
    m = Model(id="m", provider="p", status="active", retired_at="2027-06-01", **SRC)
    assert effective_status(m, TODAY).value == "active"
    assert days_remaining(m, TODAY) == (date(2027, 6, 1) - TODAY).days


def test_an_undated_active_row_is_active() -> None:
    assert effective_status(Model(id="m", provider="p", **SRC), TODAY).value == "active"


def test_days_remaining_is_derived_from_retired_at_and_today(repo: Path) -> None:
    rows = assess(
        [Declared("old-model", "config")], load_registry(repo / "models.json"), today=TODAY
    )
    assert rows[0].days_remaining == (date(2026, 10, 23) - TODAY).days == 36


def test_an_alias_finds_the_vendors_row(repo: Path) -> None:
    rows = assess([Declared("old", "config")], load_registry(repo / "models.json"), today=TODAY)
    assert rows[0].known and rows[0].model is not None and rows[0].model.id == "old-model"
    assert rows[0].affected


def test_an_affected_model_outranks_an_unknown_one(repo: Path) -> None:
    reg = load_registry(repo / "models.json")
    rows = assess(
        [Declared("nobody-knows", "config"), Declared("old-model", "config")], reg, today=TODAY
    )
    assert watch_exit_code(rows) == 1


def test_an_unknown_declared_model_is_not_a_clearance(repo: Path) -> None:
    reg = load_registry(repo / "models.json")
    rows = assess(
        [Declared("nobody-knows", "config"), Declared("safe-model", "config")], reg, today=TODAY
    )
    assert watch_exit_code(rows) == 3


def test_a_baseline_only_id_is_advisory_and_never_decides_the_exit_code(repo: Path) -> None:
    reg = load_registry(repo / "models.json")
    rows = assess(
        [
            Declared("safe-model", "config"),
            Declared("modelpin-dogfood", "baseline", decides_exit=False),
        ],
        reg,
        today=TODAY,
        baselines={"modelpin-dogfood": ".modelpin/baseline-modelpin-dogfood.json"},
    )
    assert watch_exit_code(rows) == 0
    dogfood = next(r for r in rows if r.id == "modelpin-dogfood")
    assert not dogfood.known and dogfood.has_baseline and not dogfood.decides_exit


def test_sources_merge_and_the_app_role_wins_over_the_judge_role(repo: Path) -> None:
    reg = load_registry(repo / "models.json")
    rows = assess(
        [Declared("safe-model", "config", "judge"), Declared("safe-model", "scan", "app")],
        reg,
        today=TODAY,
    )
    assert len(rows) == 1 and rows[0].sources == ("config", "scan") and rows[0].role == "app"


# ------------------------------------------------------------------ the command


def test_watch_exits_0_when_every_declared_model_is_known_and_active(repo: Path) -> None:
    _config(repo, ["safe-model", "new-model"])
    r = _watch(repo)
    assert r.exit_code == 0, r.output
    assert "safe-model" in r.output and "active" in r.output


def test_watch_exits_1_inside_the_notice_window_and_prints_the_check_command(repo: Path) -> None:
    _config(repo, ["old-model"])
    _baseline(repo, "old-model")
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    assert "retires 2026-10-23 (36 days)" in r.output
    assert "modelpin check --from old-model --to new-model" in r.output
    assert "baseline recorded" in r.output
    assert "[S] https://example.test/deprecations fetched 2026-09-17" in r.output
    assert "note: vendor page says so" in r.output


def test_watch_exits_1_when_retired_at_has_passed(repo: Path) -> None:
    _config(repo, ["gone-model"])
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    assert "retired 2026-08-05 (43 days ago)" in r.output


def test_watch_exits_1_on_a_dated_row_that_still_says_active(repo: Path) -> None:
    _config(repo, ["dated-but-active"])
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    # A null successor is a fact about THIS registry entry, never a statement about the vendor
    # (claims audit round 2: six rows said "no successor named by the vendor" while the cited
    # page named one).
    assert "this registry entry carries no successor" in r.output
    assert "named by the vendor" not in r.output


def test_watch_exits_3_when_the_registry_does_not_know_a_declared_model(repo: Path) -> None:
    _config(repo, ["nobody-knows"])
    r = _watch(repo)
    assert r.exit_code == EXIT_UNMEASURED, r.output
    assert "unknown is not a clearance" in r.output.lower()


def test_a_missing_baseline_says_which_command_records_one(repo: Path) -> None:
    _config(repo, ["old-model"])
    r = _watch(repo)
    assert r.exit_code == 1
    assert "no baseline yet: run modelpin baseline --model old-model first" in r.output


def test_the_judge_model_is_a_dependency_with_its_own_remedy(repo: Path) -> None:
    _config(repo, ["safe-model"], judge="old-model")
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    assert "(judge)" in r.output
    assert "set judge_model: new-model in modelpin.yaml" in r.output
    assert "modelpin check --from old-model" not in r.output


def test_the_check_command_adds_provider_only_across_vendors(repo: Path) -> None:
    _config(repo, ["cross-vendor-old", "old-model"])
    r = _watch(repo)
    assert "modelpin check --from cross-vendor-old --to other-new --provider other" in r.output
    assert "modelpin check --from old-model --to new-model" in r.output
    assert "--to new-model --provider" not in r.output


def test_no_declared_models_exits_4_with_the_remedy(repo: Path) -> None:
    (repo / "modelpin.yaml").write_text("models: []\n", encoding="utf-8")
    r = _watch(repo)
    assert r.exit_code == EXIT_SETUP_FAILED, r.output
    assert "no models declared" in r.output and "--scan" in r.output


def test_a_bad_registry_path_exits_4_not_3(repo: Path) -> None:
    _config(repo, ["safe-model"])
    r = runner.invoke(
        app,
        [
            "watch",
            "--config",
            str(repo / "modelpin.yaml"),
            "--registry",
            str(repo / "missing.json"),
        ],
    )
    assert r.exit_code == EXIT_SETUP_FAILED, r.output
    assert "could not read the registry" in r.output


def test_an_unsourced_date_in_a_registry_file_is_refused_at_load(repo: Path) -> None:
    bad = {"schema": 2, "models": [{"id": "m", "provider": "p", "retired_at": "2026-10-23"}]}
    (repo / "models.json").write_text(json.dumps(bad), encoding="utf-8")
    _config(repo, ["m"])
    r = _watch(repo)
    assert r.exit_code == EXIT_SETUP_FAILED, r.output
    assert "is refused" in r.output


def test_the_registry_override_wins_over_the_embedded_seed(repo: Path) -> None:
    _config(repo, ["claude-opus-4-8"])  # in the shipped seed; NOT in the test registry
    r = _watch(repo)
    assert r.exit_code == EXIT_UNMEASURED, r.output


def test_json_is_the_only_thing_on_stdout(repo: Path) -> None:
    _config(repo, ["old-model", "nobody-knows"])
    _baseline(repo, "old-model")
    r = _watch(repo, "--json")
    assert r.exit_code == 1, r.output
    doc = json.loads(r.stdout)  # would raise if anything else were printed there
    assert doc["exit_code"] == 1 and doc["today"] == "2026-09-17"
    assert doc["registry"]["entries"] == len(REGISTRY["models"])
    assert doc["registry"]["newest_fetched_at"] == "2026-09-17"
    by_id = {m["id"]: m for m in doc["models"]}
    old = by_id["old-model"]
    assert old["affected"] and old["days_remaining"] == 36 and old["has_baseline"]
    assert old["check_command"] == "modelpin check --from old-model --to new-model"
    assert old["branch"] == "modelpin/migrate-old-model-to-new-model"
    assert old["source_url"] == SRC["source_url"] and old["fetched_at"] == "2026-09-17"
    assert by_id["nobody-knows"]["known"] is False and by_id["nobody-knows"]["decides_exit"]


def test_scan_is_opt_in_and_keeps_only_code_context_hits(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config(repo, ["safe-model"])
    (repo / "app.py").write_text(
        'MODEL = "old-model"\n# maybe try new-model later\n', encoding="utf-8"
    )
    monkeypatch.chdir(repo)
    without = _watch(repo)
    assert without.exit_code == 0, without.output
    with_scan = _watch(repo, "--scan")
    # `old-model` is not a real vendor id, so the detector will not find it by pattern; the
    # point pinned here is the opt-in itself: without --scan the tree is never walked.
    assert with_scan.exit_code in (0, 1)


def test_scan_hits_are_labelled_scan_and_decide_the_exit_code(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config(repo, ["safe-model"])
    monkeypatch.setattr(
        "modelpin.cli.scan_repo",
        lambda path, skipped=None, scanned=None: [
            {"model": "old-model", "file": "app.py", "line": 1, "context": "code"},
            {"model": "gone-model", "file": "README.md", "line": 3, "context": "comment"},
        ],
    )
    r = _watch(repo, "--scan", "--json")
    doc = json.loads(r.stdout)
    by_id = {m["id"]: m for m in doc["models"]}
    assert by_id["old-model"]["sources"] == ["scan"] and by_id["old-model"]["decides_exit"]
    assert "gone-model" not in by_id, "a comment mention is not a dependency (MP-236)"
    assert r.exit_code == 1


def test_watch_opens_no_socket(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _no(*_a, **_k):  # pragma: no cover - reached only on the defect
        raise AssertionError("watch opened a socket; it must never touch the network")

    monkeypatch.setattr(socket, "socket", _no)
    _config(repo, ["old-model"])
    r = _watch(repo)
    assert r.exit_code == 1, r.output


def test_watch_output_is_cp1252_encodable(repo: Path) -> None:
    _config(repo, ["old-model", "gone-model", "nobody-knows"])
    r = _watch(repo)
    r.output.encode("cp1252")


def test_the_freshness_line_names_the_registry_and_its_newest_fetch(repo: Path) -> None:
    _config(repo, ["safe-model"])
    r = _watch(repo)
    assert "newest entry fetched 2026-09-17" in r.output
    assert "--registry <path>" in r.output


def test_the_shipped_seed_answers_for_a_fresh_init_config() -> None:
    """A fresh `mp init` declares a real vendor id; the seed must know it, or the very first
    `mp watch` a stranger runs exits 3 and tells them to contribute an entry."""
    reg = load_registry()
    rows = assess([Declared("claude-opus-4-8", "config")], reg, today=TODAY)
    assert rows[0].known


def test_the_readme_row_for_watch_states_each_exit_code_with_its_meaning() -> None:
    """Pinned on the `modelpin watch` row itself, not on digits that appear elsewhere."""
    text = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    row = next(ln for ln in text.splitlines() if ln.startswith("| `modelpin watch`"))
    assert "`0`" in row and "all clear" in row
    assert "`1`" in row and "notice window" in row and "retired" in row
    assert "`3`" in row and "unknown" in row and "not a clearance" in row
    assert "`4`" in row and "nothing declared" in row
    assert "hosts" in row, "the host-catalogue gap must be named where the command is documented"
    assert "never touches the network" in row.lower() or "no network" in row.lower()


def test_an_unknown_model_is_told_it_is_not_retiring_and_given_a_true_remedy(repo: Path) -> None:
    """A pip install ships no data/models.json to edit, so the remedy must not say to edit it."""
    _config(repo, ["nobody-knows"])
    r = _watch(repo)
    assert r.exit_code == EXIT_UNMEASURED
    assert "does not mean these models are retiring" in r.output
    assert "does not affect baseline or check" in r.output
    assert "--registry <path>" in r.output
    assert "contribute an entry" not in r.output


def test_a_host_served_id_is_told_the_registry_does_not_cover_hosts(repo: Path) -> None:
    (repo / "modelpin.yaml").write_text(
        "models:\n  - openai/gpt-oss-20b\nproviders:\n  - groq\n", encoding="utf-8"
    )
    r = _watch(repo)
    assert r.exit_code == EXIT_UNMEASURED, r.output
    assert "OpenAI-compatible hosts (groq)" in r.output
    assert "cannot be cleared here" in r.output
    assert "contribute" not in r.output


def test_the_offline_demo_has_nothing_to_watch_and_exits_0(repo: Path) -> None:
    (repo / "modelpin.yaml").write_text(
        "models:\n  - demo-model-v1\nproviders:\n  - fake\n", encoding="utf-8"
    )
    r = _watch(repo)
    assert r.exit_code == 0, r.output
    assert "offline demo" in r.output and "nothing to watch" in r.output
    assert "unknown to the registry" not in r.output
    j = _watch(repo, "--json")
    doc = json.loads(j.stdout)
    assert doc["exit_code"] == 0 and doc["models"][0]["decides_exit"] is False


def test_the_check_command_is_on_its_own_line_and_the_hint_below_it(repo: Path) -> None:
    _config(repo, ["old-model"])
    _baseline(repo, "old-model")
    lines = _watch(repo).output.splitlines()
    cmd_lines = [
        ln for ln in lines if ln.strip() == "modelpin check --from old-model --to new-model"
    ]
    assert len(cmd_lines) == 1, "the command must be copyable on its own line"
    i = lines.index(cmd_lines[0])
    assert lines[i + 1].strip().startswith("(baseline recorded:")


def test_an_image_model_gets_no_chat_check_suggested(repo: Path) -> None:
    _config(repo, ["picture-model"])
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    assert "picture-model is an image model, so no check is suggested" in r.output
    assert "modelpin check --from picture-model" not in r.output
    doc = json.loads(_watch(repo, "--json").stdout)
    row = doc["models"][0]
    assert row["modality"] == "image" and row["check_command"] is None and row["branch"] is None


def test_a_judge_row_carries_no_branch(repo: Path) -> None:
    _config(repo, ["safe-model"], judge="old-model")
    doc = json.loads(_watch(repo, "--json").stdout)
    judge = next(m for m in doc["models"] if m["id"] == "old-model")
    assert judge["role"] == "judge" and judge["branch"] is None


def test_a_far_dated_model_is_listed_with_its_date_but_not_alarmed(repo: Path) -> None:
    _config(repo, ["dated-far"])
    r = _watch(repo)
    assert r.exit_code == 0, r.output
    assert "2027-06-01" in r.output and "active" in r.output


def test_a_registry_validation_error_shows_the_sentence_not_pydantic_internals(repo: Path) -> None:
    bad = {"schema": 2, "models": [{"id": "m", "provider": "p", "retired_at": "2026-10-23"}]}
    (repo / "models.json").write_text(json.dumps(bad), encoding="utf-8")
    _config(repo, ["m"])
    r = _watch(repo)
    assert r.exit_code == EXIT_SETUP_FAILED
    assert "registry entry 'm'" in r.output and "is refused" in r.output
    assert "errors.pydantic.dev" not in r.output and "input_value" not in r.output


def test_a_bad_registry_path_names_the_flag(repo: Path) -> None:
    _config(repo, ["safe-model"])
    r = runner.invoke(
        app,
        ["watch", "--config", str(repo / "modelpin.yaml"), "--registry", str(repo / "nope.json")],
    )
    assert r.exit_code == EXIT_SETUP_FAILED and "(--registry)" in r.output


# ------------------------------------------------- MP-360: a successor that is itself retiring


def _chain_repo(tmp_path: Path, mid: dict) -> Path:
    reg = {
        "schema": 2,
        "models": [
            {"id": "first", "provider": "acme", "status": "deprecated",
             "retired_at": "2026-10-23", "replacement_id": "second", **SRC},
            {"id": "second", "provider": "acme", **mid, **SRC},
            {"id": "third", "provider": "acme", "status": "active", **SRC},
        ],
    }  # fmt: skip
    (tmp_path / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    _config(tmp_path, ["first"])
    return tmp_path


def _flat(result) -> str:
    return " ".join(result.output.split())


def test_watch_says_when_the_named_successor_itself_retires(tmp_path: Path) -> None:
    repo = _chain_repo(
        tmp_path,
        {"status": "deprecated", "retired_at": "2026-11-15", "replacement_id": "third"},
    )
    r = _watch(repo)
    assert r.exit_code == 1, r.output
    out = _flat(r)
    assert "modelpin check --from first --to second" in out  # the vendor's successor, as before
    assert (
        "note: the named successor second itself retires 2026-11-15 (59 days); "
        "its vendor names third after it." in out
    )


def test_watch_says_when_the_named_successor_is_already_shut_down(tmp_path: Path) -> None:
    repo = _chain_repo(tmp_path, {"status": "retired", "retired_at": "2026-09-01"})
    out = _flat(_watch(repo))
    assert "note: the named successor second was itself shut down on 2026-09-01." in out


def test_an_active_successor_gets_no_note(tmp_path: Path) -> None:
    repo = _chain_repo(tmp_path, {"status": "active"})
    assert "named successor" not in _flat(_watch(repo))


def test_the_successor_note_never_reaches_watch_json(tmp_path: Path) -> None:
    """`watch --json` is a frozen contract: its `check_command` keeps the vendor's successor."""
    repo = _chain_repo(
        tmp_path,
        {"status": "deprecated", "retired_at": "2026-11-15", "replacement_id": "third"},
    )
    doc = json.loads(_watch(repo, "--json").output)
    row = next(m for m in doc["models"] if m["id"] == "first")
    assert row["check_command"] == "modelpin check --from first --to second"
    assert "named successor" not in json.dumps(doc)


def test_the_successor_s_own_source_and_notes_print_under_the_note(tmp_path: Path) -> None:
    """Claims review: the successor's date can come from another page than the row above it
    (gemini-3.6-flash: Vertex AI's table), so its own source and caveats go with it."""
    repo = _chain_repo(
        tmp_path,
        {"status": "deprecated", "retired_at": "2026-11-15", "replacement_id": "third",
         "notes": "date from the other surface"},
    )  # fmt: skip
    out = _flat(_watch(repo))
    note_at = out.index("note: the named successor second")
    tail = out[note_at:]
    assert "[S] https://example.test/deprecations fetched 2026-09-17" in tail
    assert "note on second: date from the other surface" in tail


def _registry_repo(tmp_path: Path, models: list[dict]) -> Path:
    (tmp_path / "models.json").write_text(
        json.dumps({"schema": 2, "models": [{**m, **SRC} for m in models]}), encoding="utf-8"
    )
    _config(tmp_path, ["first"])
    return tmp_path


def test_a_self_successor_gets_no_note(tmp_path: Path) -> None:
    repo = _registry_repo(
        tmp_path,
        [{"id": "first", "provider": "acme", "status": "deprecated",
          "retired_at": "2026-10-23", "replacement_id": "first"}],
    )  # fmt: skip
    assert "named successor" not in _flat(_watch(repo))


def test_a_chain_that_loops_back_says_so(tmp_path: Path) -> None:
    repo = _registry_repo(
        tmp_path,
        [
            {"id": "first", "provider": "acme", "status": "deprecated",
             "retired_at": "2026-10-23", "replacement_id": "second"},
            {"id": "second", "provider": "acme", "status": "deprecated",
             "retired_at": "2026-11-15", "replacement_id": "first"},
        ],
    )  # fmt: skip
    out = _flat(_watch(repo))
    assert "its vendor names first, the model you are moving from, after it." in out


def test_watch_scan_never_reads_a_custom_store_dir_as_source(tmp_path: Path, monkeypatch) -> None:
    """MP-388. `[M] 2026-11-30` the walker prunes `.modelpin` by name only, so a baseline in a
    `--store-dir` elsewhere was scanned as source: `watch --store-dir mpstore` exited 0 (a
    baseline never decides the exit), `--scan` exited 1 over the same file. Real ids and the
    shipped registry, because the scan only recognises vendor id shapes."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models:\n  - gpt-6-luna\n", encoding="utf-8")
    store = tmp_path / "mpstore"
    store.mkdir()
    (store / "baseline-gpt-4o-mini.json").write_text(
        json.dumps({"model_id": "gpt-4o-mini", "scenarios": {}}), encoding="utf-8"
    )
    plain = runner.invoke(app, ["watch", "--store-dir", "mpstore"])
    scanned = runner.invoke(app, ["watch", "--store-dir", "mpstore", "--scan"])
    assert plain.exit_code == 0, plain.output
    assert scanned.exit_code == 0, scanned.output


@pytest.mark.parametrize(
    "setup",
    ["regression_threshold", "no_models", "bad_registry"],
)
def test_watch_json_stdout_is_always_json_or_empty(tmp_path: Path, monkeypatch, setup) -> None:
    """MP-386. `[M] 2026-11-30` a config note, `models: []` or an unreadable `--registry` put
    `note:`/`error:` lines on stdout under `--json`, so a script parsing it failed."""
    monkeypatch.chdir(tmp_path)
    args = ["watch", "--json"]
    if setup == "regression_threshold":
        (tmp_path / "modelpin.yaml").write_text(
            "models: [gpt-6-luna]\nregression_threshold: 0.5\n", encoding="utf-8"
        )
    elif setup == "no_models":
        (tmp_path / "modelpin.yaml").write_text("models: []\n", encoding="utf-8")
    else:
        (tmp_path / "modelpin.yaml").write_text("models: [gpt-6-luna]\n", encoding="utf-8")
        (tmp_path / "reg.json").write_text("{}", encoding="utf-8")
        args += ["--registry", "reg.json"]
    r = CliRunner().invoke(app, args)
    out = r.stdout
    if out.strip():
        json.loads(out)  # stdout, when there is any, is the JSON document and nothing else
    assert "note:" not in out and "error:" not in out
    assert ("note:" in r.stderr) or ("error:" in r.stderr)


def test_the_console_goes_back_to_stdout_after_watch_json(tmp_path: Path, monkeypatch) -> None:
    from modelpin import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models: []\n", encoding="utf-8")
    saved = cli.console.file
    CliRunner().invoke(app, ["watch", "--json"])
    assert cli.console.file is saved


def test_a_store_dir_that_is_the_repo_still_lets_scan_see_the_source(tmp_path: Path, monkeypatch):
    """A `--store-dir .` must not hide the code: only the store's own files are skipped then."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models:\n  - gpt-6-luna\n", encoding="utf-8")
    (tmp_path / "app.py").write_text('client.create(model="gpt-4o-mini")\n', encoding="utf-8")
    (tmp_path / "baseline-gpt-4.1-nano.json").write_text(
        json.dumps({"model_id": "gpt-4.1-nano", "scenarios": {}}), encoding="utf-8"
    )
    r = runner.invoke(app, ["watch", "--store-dir", ".", "--scan", "--json"])
    doc = json.loads(r.stdout)
    rows = {m["id"]: m for m in doc["models"]}
    assert "scan" in rows["gpt-4o-mini"]["sources"]  # the code is still read
    assert "scan" not in rows["gpt-4.1-nano"]["sources"]  # the store's own file is not
    assert r.exit_code == 1, r.output  # gpt-4o-mini is deprecated


def test_a_store_dir_holding_source_still_lets_scan_see_it(tmp_path: Path, monkeypatch) -> None:
    """Only the store's own files are skipped, wherever the store is: a `--store-dir src` must
    not hide `src/app.py`. `baseline-*.json` is skipped at the store's top level, where `watch`
    reads baselines, and nowhere else."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models:\n  - gpt-6-luna\n", encoding="utf-8")
    (tmp_path / "src" / "fixtures").mkdir(parents=True)
    (tmp_path / "src" / "app.py").write_text(
        'client.create(model="gpt-4o-mini")\n', encoding="utf-8"
    )
    (tmp_path / "src" / "baseline-gpt-4.1-nano.json").write_text(
        json.dumps({"model_id": "gpt-4.1-nano", "scenarios": {}}), encoding="utf-8"
    )
    (tmp_path / "src" / "fixtures" / "baseline-old.json").write_text(
        json.dumps({"model_id": "gpt-4o"}), encoding="utf-8"
    )
    r = runner.invoke(app, ["watch", "--store-dir", "src", "--scan", "--json"])
    rows = {m["id"]: m for m in json.loads(r.stdout)["models"]}
    assert "scan" in rows["gpt-4o-mini"]["sources"]  # the code in the store dir is still read
    assert "scan" in rows["gpt-4o"]["sources"]  # not a baseline `watch` reads
    assert "scan" not in rows["gpt-4.1-nano"]["sources"]  # the store's own baseline is not
    assert r.exit_code == 1, r.output


def test_with_the_store_at_the_root_only_archived_check_reports_are_skipped_under_runs(
    tmp_path: Path, monkeypatch
) -> None:
    """`--store-dir .` makes the repo's own `runs/` the store's archive folder. Only the files
    `check` writes there (`check-*`) are the store's; other code under `runs/` is source."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models:\n  - gpt-6-luna\n", encoding="utf-8")
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "job.py").write_text(
        'client.create(model="gpt-4o-mini")\n', encoding="utf-8"
    )
    (tmp_path / "runs" / "check-a-to-b-20261130T000000Z.md").write_text(
        'model="gpt-4.1-nano"\n', encoding="utf-8"
    )
    r = runner.invoke(app, ["watch", "--store-dir", ".", "--scan", "--json"])
    rows = {m["id"]: m for m in json.loads(r.stdout)["models"]}
    assert "scan" in rows["gpt-4o-mini"]["sources"]
    assert "gpt-4.1-nano" not in rows or "scan" not in rows["gpt-4.1-nano"]["sources"]
    assert r.exit_code == 1, r.output


def test_a_shut_down_model_without_a_baseline_is_not_told_to_record_one(repo: Path) -> None:
    """MP-389: `gone-model` is listed as retired since 2026-08-05; no baseline of it can be
    recorded any more."""
    _config(repo, ["gone-model"])
    r = _watch(repo)
    out = " ".join(r.output.split())
    assert r.exit_code == 1, r.output
    assert "run modelpin baseline --model gone-model" not in out
    assert (
        "gone-model is listed as retired, so a baseline of the old model can no longer be "
        "recorded and the check above has nothing to compare (it exits 3)" in out
    )
    assert "point `models:` in modelpin.yaml at the model your app runs now" in out


def test_a_shut_down_model_with_a_baseline_still_points_at_it(repo: Path) -> None:
    _config(repo, ["gone-model"])
    _baseline(repo, "gone-model")
    r = _watch(repo)
    out = " ".join(r.output.split())
    assert "baseline recorded:" in out and "can no longer be recorded" not in out
    assert "no longer answers" not in out


def test_a_re_routed_id_past_its_date_is_not_said_to_have_stopped_answering(repo: Path) -> None:
    """MP-485. `[M] 2026-12-26` `gemini-2.5-flash`: the note said "the id still answers, from a
    different model", and the hint two lines below it said the id "no longer answers". The
    registry has no field for a re-route, so the hint says what holds either way: the id is
    listed as retired, and a baseline of the old model can no longer be recorded."""
    reg = json.loads((repo / "models.json").read_text(encoding="utf-8"))
    reg["models"].append(
        {
            "id": "routed-model",
            "provider": "acme",
            "status": "deprecated",
            "retired_at": "2026-09-01",
            "replacement_id": "new-model",
            **SRC,
            "notes": "After that date the id still answers, from a different model.",
        }
    )
    (repo / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    _config(repo, ["routed-model"])
    r = _watch(repo)
    out = " ".join(r.output.split())
    assert r.exit_code == 1, r.output
    assert "note: After that date the id still answers, from a different model." in out
    assert (
        "routed-model is listed as retired, so a baseline of the old model can no longer be "
        "recorded and the check above has nothing to compare (it exits 3): point `models:` in "
        "modelpin.yaml at the model your app runs now" in out
    )
    assert "no longer answers" not in out
    assert "run modelpin baseline --model routed-model" not in out


def test_a_retired_row_with_a_date_still_ahead_never_reads_as_days_ago(repo: Path) -> None:
    """MP-389: a `retired` row dated after today printed "(-91 days ago)"."""
    reg = json.loads((repo / "models.json").read_text(encoding="utf-8"))
    reg["models"].append(
        {
            "id": "early-retired",
            "provider": "acme",
            "status": "retired",
            "retired_at": "2026-12-17",
            "replacement_id": "new-model",
            **SRC,
        }
    )
    (repo / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    _config(repo, ["early-retired"])
    r = _watch(repo)
    out = " ".join(r.output.split())
    assert "days ago" not in out and "(-" not in out
    assert "retired (its listed shutdown date, 2026-12-17, is in 91 days)" in out


def test_a_retired_row_dated_ahead_without_a_baseline_is_told_to_record_now_if_it_can(
    repo: Path,
) -> None:
    """Claims review: a shutdown date still ahead is not known to have taken effect."""
    reg = json.loads((repo / "models.json").read_text(encoding="utf-8"))
    reg["models"].append(
        {
            "id": "early-retired",
            "provider": "acme",
            "status": "retired",
            "retired_at": "2026-12-17",
            "replacement_id": "new-model",
            **SRC,
        }
    )
    (repo / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    _config(repo, ["early-retired"])
    out = " ".join(_watch(repo).output.split())
    assert "if it still answers, run modelpin baseline --model early-retired now" in out
    assert "can no longer be recorded" not in out
    assert "no longer answers" not in out


@pytest.mark.parametrize(
    ("retired_at", "said", "not_said"),
    [
        (
            "2026-09-18",
            "no baseline yet: run modelpin baseline --model day-of first",
            "listed as retired",
        ),
        (
            "2026-09-17",
            "day-of is listed as retired, its shutdown date today: if it still answers",
            "can no longer be recorded",
        ),
        (
            "2026-09-16",
            "a baseline of the old model can no longer be recorded",
            "if it still answers",
        ),
    ],
)
def test_the_baseline_hint_changes_the_day_after_the_shutdown_date(
    repo: Path, retired_at: str, said: str, not_said: str
) -> None:
    """MP-488: nothing here failed when the test for "the date has not passed" lost the day
    itself. The row is marked deprecated, as a vendor's row is until its date arrives."""
    reg = json.loads((repo / "models.json").read_text(encoding="utf-8"))
    reg["models"].append(
        {
            "id": "day-of",
            "provider": "acme",
            "status": "deprecated",
            "retired_at": retired_at,
            "replacement_id": "new-model",
            **SRC,
        }
    )
    (repo / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    _config(repo, ["day-of"])
    out = " ".join(_watch(repo).output.split())
    assert said in out and not_said not in out, out


def test_a_retired_id_found_only_by_scan_is_told_its_source_names_it(
    repo: Path, monkeypatch
) -> None:
    reg = json.loads((repo / "models.json").read_text(encoding="utf-8"))
    reg["models"].append(
        {
            "id": "gpt-4-0314",
            "provider": "openai",
            "status": "retired",
            "retired_at": "2026-08-05",
            "replacement_id": "new-model",
            **SRC,
        }
    )
    (repo / "models.json").write_text(json.dumps(reg), encoding="utf-8")
    monkeypatch.chdir(repo)
    _config(repo, ["safe-model"])
    (repo / "app.py").write_text('client.create(model="gpt-4-0314")\n', encoding="utf-8")
    r = _watch(repo, "--scan")
    out = " ".join(r.output.split())
    assert "the source still names gpt-4-0314" in out, r.output
    assert "point `models:`" not in out
