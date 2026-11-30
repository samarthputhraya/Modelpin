"""Watcher paths coverage left unexercised (`modelpin/watcher/__init__.py` lines 50-53, 109).

Line 109 decides `watch`'s exit code: a row still marked `active` whose vendor deprecation date
has passed is `deprecated`, so the model is flagged rather than cleared. Lines 50-53 are the
messages for a `--registry` path that cannot be read or is not JSON. Offline.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from modelpin.models import Model, ModelStatus
from modelpin.watcher import RegistryError, effective_status, load_registry


def test_an_active_row_past_its_deprecation_date_is_deprecated() -> None:
    m = Model(
        id="m",
        provider="p",
        status=ModelStatus.active,
        deprecated_at=date(2026, 6, 1),
        source_url="https://example.test/deprecations",
        fetched_at=date(2026, 9, 17),
    )
    assert effective_status(m, date(2026, 9, 17)) is ModelStatus.deprecated
    assert effective_status(m, date(2026, 6, 1)) is ModelStatus.deprecated  # the day itself
    assert effective_status(m, date(2026, 5, 31)) is ModelStatus.active


def test_a_registry_path_that_cannot_be_read_names_the_path(tmp_path) -> None:
    missing = tmp_path / "nope.json"
    with pytest.raises(RegistryError, match="could not read the registry at .*nope.json"):
        load_registry(missing)


def test_a_registry_that_is_not_json_says_so(tmp_path) -> None:
    p = tmp_path / "models.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(RegistryError, match="is not valid JSON"):
        load_registry(p)


@pytest.mark.parametrize("doc", [[], {"models": {}}, {"schema": 2}])
def test_a_registry_without_a_models_list_says_so(tmp_path, doc) -> None:
    p = tmp_path / "models.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(RegistryError, match="has no `models` list"):
        load_registry(p)
