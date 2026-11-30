"""MP-387: a `--registry` file is refused where reading it as given could clear a model.

`[M] 2026-11-30` (second defect hunt, main e6370f0), each a path to a false exit 0 or a false
`--json` field:

- an entry with `retire_at` (for `retired_at`) loaded as `active`, and `watch` exited 0 where the
  correct spelling exits 1: the unknown key was dropped;
- a `schema: 3` file loaded under schema 2, and `watch --json` reported `"registry_schema": 2`;
- an earlier entry's alias hid a later entry with that exact id, so the later entry's shutdown
  date was never read.

`scripts/registry_check.py` already refused all three for `data/models.json`; a `--registry` file
never met that check. Offline: every test writes its own registry.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app
from modelpin.models import Model
from modelpin.watcher import (
    REGISTRY_SCHEMA,
    RegistryError,
    get_model,
    load_registry,
)
from modelpin.watcher.registry import SEED_MODELS

runner = CliRunner()

SRC = {"source_url": "https://example.test/deprecations", "fetched_at": "2026-09-17"}
RETIRING = {"id": "old-model", "provider": "openai", "status": "deprecated", **SRC}


def _write(tmp_path: Path, models: list[dict], **top) -> Path:
    p = tmp_path / "models.json"
    p.write_text(json.dumps({"schema": 2, **top, "models": models}), encoding="utf-8")
    return p


def _watch(tmp_path: Path, registry: Path, model: str = "old-model", *extra: str):
    (tmp_path / "modelpin.yaml").write_text(f"models:\n  - {model}\n", encoding="utf-8")
    return runner.invoke(
        app,
        ["watch", "--config", str(tmp_path / "modelpin.yaml"), "--store-dir"]
        + [str(tmp_path / ".modelpin"), "--registry", str(registry), *extra],
    )


# ------------------------------------------------------------------ unknown keys


def test_a_misspelt_date_is_refused_with_the_spelling_it_meant(tmp_path) -> None:
    entry = {"id": "old-model", "provider": "openai", "retire_at": "2026-10-23", **SRC}
    with pytest.raises(RegistryError) as got:
        load_registry(_write(tmp_path, [entry]))
    msg = str(got.value)
    assert "entry 'old-model' has a key this version does not read" in msg
    assert "`retire_at` (did you mean `retired_at`?)" in msg


def test_the_misspelt_date_no_longer_clears_the_model(tmp_path) -> None:
    """The exit code the hunt measured: 0 on main, a setup failure (4) now."""
    entry = {"id": "old-model", "provider": "openai", "retire_at": "2026-10-23", **SRC}
    r = _watch(tmp_path, _write(tmp_path, [entry]))
    assert r.exit_code == 4, r.output
    assert "retire_at" in " ".join(r.output.split())


def test_an_unknown_key_with_no_near_spelling_is_still_refused(tmp_path) -> None:
    entry = {**RETIRING, "region": "eu"}
    with pytest.raises(RegistryError, match=r"`region`\. A key Modelpin does not read"):
        load_registry(_write(tmp_path, [entry]))


def test_the_seed_and_the_contributor_mirror_have_no_unknown_keys() -> None:
    known = set(Model.model_fields)
    assert all(set(m) <= known for m in SEED_MODELS)
    data = json.loads(Path("data/models.json").read_text(encoding="utf-8"))
    assert all(set(m) <= known for m in data["models"])
    assert data["schema"] == REGISTRY_SCHEMA


def test_the_shipped_mirror_still_loads_as_a_registry_file() -> None:
    assert len(load_registry(Path("data/models.json"))) == len(SEED_MODELS)


# ------------------------------------------------------------------ schema


def test_a_newer_schema_is_refused(tmp_path) -> None:
    with pytest.raises(RegistryError, match="is schema 3, and this version of Modelpin reads"):
        load_registry(_write(tmp_path, [RETIRING], schema=3))


@pytest.mark.parametrize("schema", ["2", 2.0, True, [2]])
def test_a_schema_that_is_not_a_whole_number_is_refused(tmp_path, schema) -> None:
    with pytest.raises(RegistryError, match="it must be an integer"):
        load_registry(_write(tmp_path, [RETIRING], schema=schema))


def test_an_older_or_missing_schema_still_loads(tmp_path) -> None:
    assert load_registry(_write(tmp_path, [RETIRING], schema=1))[0].id == "old-model"
    p = tmp_path / "bare.json"
    p.write_text(json.dumps({"models": [RETIRING]}), encoding="utf-8")
    assert load_registry(p)[0].id == "old-model"


def test_watch_json_never_reports_a_schema_it_did_not_read(tmp_path) -> None:
    """The hunt: `schema: 3` loaded and `--json` said `"registry": {"schema": 2, ...}`."""
    r = _watch(tmp_path, _write(tmp_path, [RETIRING], schema=3), "old-model", "--json")
    assert r.exit_code == 4, r.output
    assert '"schema": 2' not in r.stdout


# ------------------------------------------------------------------ names claimed twice


def test_an_alias_that_is_another_entrys_id_is_refused(tmp_path) -> None:
    shadow = {"id": "new-model", "provider": "openai", "aliases": ["old-model"], **SRC}
    with pytest.raises(RegistryError) as got:
        load_registry(_write(tmp_path, [shadow, RETIRING]))
    msg = str(got.value)
    assert (
        "names 'old-model' twice: in models[0] ('new-model') and in models[1] ('old-model')" in msg
    )


def test_an_alias_listed_by_two_entries_is_refused(tmp_path) -> None:
    a = {"id": "a", "provider": "openai", "aliases": ["shared"], **SRC}
    b = {"id": "b", "provider": "openai", "aliases": ["shared"], **SRC}
    with pytest.raises(RegistryError, match="names 'shared' twice"):
        load_registry(_write(tmp_path, [a, b]))


def test_a_repeated_alias_inside_one_entry_is_not_a_conflict(tmp_path) -> None:
    a = {"id": "a", "provider": "openai", "aliases": ["a", "x", "x"], **SRC}
    assert load_registry(_write(tmp_path, [a]))[0].id == "a"


def test_the_shadowed_model_is_not_cleared_any_more(tmp_path) -> None:
    shadow = {"id": "new-model", "provider": "openai", "aliases": ["old-model"], **SRC}
    r = _watch(tmp_path, _write(tmp_path, [shadow, RETIRING]))
    assert r.exit_code == 4, r.output


def test_an_exact_id_wins_over_an_alias_in_a_list_built_in_code() -> None:
    shadow = Model(id="new-model", provider="openai", aliases=["old-model"], **SRC)
    target = Model(**RETIRING)
    found = get_model("old-model", [shadow, target])
    assert found is not None and found.id == "old-model"
    found = get_model("old-model", [target, shadow])
    assert found is not None and found.id == "old-model"
    alias = get_model("new-model", [target, shadow])
    assert alias is not None and alias.id == "new-model"


# ------------------------------------------------------------------ claims review follow-ups


def test_a_miscapitalised_schema_key_is_refused(tmp_path) -> None:
    """`Schema: 3` read as "no schema" and loaded under this version (claims review)."""
    p = tmp_path / "models.json"
    p.write_text(json.dumps({"Schema": 3, "models": [RETIRING]}), encoding="utf-8")
    with pytest.raises(RegistryError, match="has `Schema`; the key is `schema`, in lower case"):
        load_registry(p)


def test_a_comment_key_on_an_entry_is_refused_with_where_free_text_goes(tmp_path) -> None:
    entry = {**RETIRING, "_comment": "checked by hand"}
    with pytest.raises(RegistryError, match="move free text into `notes`"):
        load_registry(_write(tmp_path, [entry]))


def test_top_level_notes_still_load(tmp_path) -> None:
    p = _write(tmp_path, [RETIRING], _note="hand-made", generated_by="me")
    assert load_registry(p)[0].id == "old-model"


def test_a_name_claimed_twice_says_where_both_entries_are(tmp_path) -> None:
    dup = {**RETIRING, "status": "active"}
    with pytest.raises(RegistryError) as got:
        load_registry(_write(tmp_path, [RETIRING, dup]))
    assert "in models[0] ('old-model') and in models[1] ('old-model')" in str(got.value)


def test_the_contributor_check_agrees_with_the_loader_on_a_float_schema() -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.registry_check import validate

    raw = json.loads(Path("data/models.json").read_text(encoding="utf-8"))
    assert not any("schema" in p for p in validate(raw))
    raw["schema"] = float(raw["schema"])
    assert any("`schema` must be" in p for p in validate(raw))
