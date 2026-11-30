"""Watcher: which of the models a repo depends on are retiring, when, and what to check next.

The registry is embedded in ``registry.py`` (the wheel ships code only, ADR-0011) and mirrored
by ``data/models.json`` for contributors; ``scripts/registry_check.py --sync`` keeps the two
identical and ``tests/test_watcher.py`` pins it. Every dated entry names the vendor page it was
read from and the day it was read (MP-276); ``Model`` refuses one that does not, so an unsourced
date cannot enter from the seed or from a ``--registry`` file.

Nothing here touches the network. ``modelpin watch`` reads the embedded seed, or a newer JSON passed
with ``--registry``. Fetching is not implemented anywhere in the package; a scheduled workflow
that downloads a newer JSON and passes it in is the intended place for it, never this module.
"""

from __future__ import annotations

import difflib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from modelpin.models import Model, ModelStatus
from modelpin.watcher.registry import SEED_MODELS

#: The ``data/models.json`` layout this version reads. A file without a ``schema`` key loads as
#: this layout. A newer schema is refused (MP-387): its keys are ones this version does not
#: read, so a new field on an entry needs a new number here.
REGISTRY_SCHEMA = 2


class RegistryError(Exception):
    """A registry file could not be read, or one of its entries fails validation."""


def load_registry(path: Optional[Path] = None) -> list[Model]:
    """The model registry: the embedded seed, or an explicit override file.

    ``path=None`` returns the shipped seed -- no filesystem access, so this cannot depend on
    the caller's working directory (an earlier version searched ``./data/models.json``,
    which let an unrelated file in the user's cwd redefine the registry).
    """
    if path is None:
        return [Model(**m) for m in SEED_MODELS]
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise RegistryError(f"could not read the registry at {path} (--registry): {exc}") from exc
    except UnicodeDecodeError as exc:
        # MP-353: a file that is not UTF-8 at all (PowerShell 5.1's `>` writes UTF-16) is a
        # usage error with a message, never a traceback.
        raise RegistryError(
            f"the registry at {path} is not UTF-8 text ({exc}). Re-save it as UTF-8."
        ) from exc
    except json.JSONDecodeError as exc:
        raise RegistryError(f"the registry at {path} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("models"), list):
        raise RegistryError(f"the registry at {path} has no `models` list")
    _refuse_what_this_version_cannot_read(raw, path)
    try:
        models = [Model(**m) for m in raw["models"]]
    except ValidationError as exc:
        # The validator's own sentence is the message; pydantic's `[type=value_error, ...]`
        # trailer and its docs link are not in the user's vocabulary.
        reasons = "; ".join(
            str(err.get("msg", "")).removeprefix("Value error, ") for err in exc.errors()
        )
        raise RegistryError(f"the registry at {path} failed validation: {reasons}") from exc
    except TypeError as exc:
        raise RegistryError(f"the registry at {path} failed validation: {exc}") from exc
    _refuse_a_name_claimed_twice(models, path)
    return models


def _refuse_what_this_version_cannot_read(raw: Mapping[str, object], path: Path) -> None:
    """MP-387: a key or a schema this version does not read is refused, not dropped.

    A registry decides `watch`'s exit code, and a dropped key fails toward the clearance:
    `[M] 2026-11-30` an entry with `retire_at` (for `retired_at`) loaded as `active` and `watch`
    exited 0 where the right spelling exits 1, and a `schema: 3` file loaded under schema 2
    with `--json` reporting 2. `scripts/registry_check.py` already refused both for
    `data/models.json`; a `--registry` file never met that check."""
    # A miscapitalised `Schema` would otherwise read as "no schema" and load (claims review).
    for key in raw:
        if key != "schema" and str(key).casefold() == "schema":
            raise RegistryError(
                f"the registry at {path} has `{key}`; the key is `schema`, in lower case"
            )
    schema = raw.get("schema")
    if schema is not None:
        if type(schema) is not int:  # not bool, not 2.0, not "2"
            raise RegistryError(
                f"the registry at {path} has `schema: {json.dumps(schema)}`; it must be an "
                f"integer, written without quotes or a decimal point: {REGISTRY_SCHEMA} for "
                "this version of Modelpin"
            )
        if schema > REGISTRY_SCHEMA:
            raise RegistryError(
                f"the registry at {path} is schema {schema}, and this version of Modelpin "
                f"reads schema {REGISTRY_SCHEMA} at most, so it would drop what it cannot "
                "read. Upgrade Modelpin, or pass a registry written for this version."
            )
    known = set(Model.model_fields)
    entries = raw["models"]
    if not isinstance(entries, list):  # `load_registry` refused this before calling here
        return
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue  # `Model(**entry)` names it below
        unknown = sorted(str(k) for k in entry if k not in known)
        if not unknown:
            continue
        hints = []
        for key in unknown:
            near = difflib.get_close_matches(key, sorted(known), n=1, cutoff=0.7)
            hints.append(f"`{key}`" + (f" (did you mean `{near[0]}`?)" if near else ""))
        raise RegistryError(
            f"the registry at {path} failed validation: entry {entry.get('id', i)!r} has "
            f"{'a key' if len(unknown) == 1 else 'keys'} this version does not read: "
            f"{', '.join(hints)}. A key Modelpin does not read is refused rather than "
            "dropped, because a misspelt date could load as no date and clear the model. Fix "
            "the spelling, move free text into `notes`, or, if the file was written for a "
            "newer Modelpin, upgrade."
        )


def _refuse_a_name_claimed_twice(models: Iterable[Model], path: Path) -> None:
    """MP-387: every id and alias names one entry. `[M] 2026-11-30` an earlier entry's alias
    hid a later entry with that exact id: the lookup stopped at the alias, so the second
    entry's dates were never read."""
    owner: dict[str, tuple[int, str]] = {}
    for i, m in enumerate(models):
        for name in dict.fromkeys((m.id, *m.aliases)):
            first = owner.get(name)
            if first is not None:
                raise RegistryError(
                    f"the registry at {path} names {name!r} twice: in models[{first[0]}] "
                    f"({first[1]!r}) and in models[{i}] ({m.id!r}). Each id and alias must "
                    "name one entry, or a lookup reads one and never the other."
                )
            owner[name] = (i, m.id)


def get_model(model_id: str, registry: Optional[list[Model]] = None) -> Optional[Model]:
    """The entry for ``model_id``, by its id or by any alias the vendor lists for it. An exact
    id wins over an alias wherever the two appear (MP-387)."""
    reg = registry if registry is not None else load_registry()
    exact = next((m for m in reg if m.id == model_id), None)
    return exact or next((m for m in reg if model_id in m.aliases), None)


def deprecations(registry: Optional[list[Model]] = None) -> list[Model]:
    reg = registry if registry is not None else load_registry()
    return [m for m in reg if m.status in (ModelStatus.deprecated, ModelStatus.retired)]


def _today() -> date:
    """Today's UTC calendar date. A function so tests can pin the calendar."""
    return datetime.now(timezone.utc).date()


#: How close a vendor-published shutdown date has to be before an otherwise-active row counts
#: as inside its notice window. Google publishes an "earliest possible" shutdown date for some
#: models at release, a year out; alarming on that from day one would make every such model
#: read as retiring forever. Ninety days is longer than the shortest notice the vendors
#: publish (OpenAI: 2 weeks for previews; Anthropic: at least 60 days). OpenAI's 3- and
#: 6-month floors are unaffected: this branch is only reached by a row the vendor still marks
#: active, and a row it marks deprecated is inside its window whatever its date says.
NOTICE_DAYS = 90


def effective_status(model: Model, today: Optional[date] = None) -> ModelStatus:
    """The vendor's status, read against the calendar.

    A shutdown date that has passed is ``retired`` whatever the row still says. A row the
    vendor marked deprecated, or whose announced deprecation date has arrived, or whose
    shutdown date is within ``NOTICE_DAYS``, is inside its notice window: ``deprecated``. A
    row with a shutdown date further out is listed with that date but stays ``active``.
    """
    today = today if today is not None else _today()
    if model.status is ModelStatus.retired or (
        model.retired_at is not None and today >= model.retired_at
    ):
        return ModelStatus.retired
    if model.status is ModelStatus.deprecated:
        return ModelStatus.deprecated
    if model.deprecated_at is not None and today >= model.deprecated_at:
        return ModelStatus.deprecated
    if model.retired_at is not None and (model.retired_at - today).days <= NOTICE_DAYS:
        return ModelStatus.deprecated
    return ModelStatus.active


def days_remaining(model: Model, today: Optional[date] = None) -> Optional[int]:
    """Days until the shutdown date (negative once it has passed); None when none is announced."""
    if model.retired_at is None:
        return None
    return (model.retired_at - (today if today is not None else _today())).days


def newest_fetch(registry: Iterable[Model]) -> Optional[date]:
    """The most recent day any entry was read from its vendor page: the registry's freshness."""
    dates = [m.fetched_at for m in registry if m.fetched_at is not None]
    return max(dates) if dates else None


@dataclass(frozen=True)
class Declared:
    """One model id this repo depends on, and where that dependency was seen."""

    id: str
    source: str  # "config" | "scan" | "baseline"
    role: str = "app"  # "app" | "judge"
    #: Whether this sighting may decide the exit code. A stored baseline never does: its store
    #: key can be fictional by design (ADR-0021's ``modelpin-dogfood``), so an unknown
    #: baseline-only id is listed, not alarmed on.
    decides_exit: bool = True


@dataclass(frozen=True)
class WatchRow:
    """One model this repo depends on, crossed with the registry."""

    id: str
    sources: tuple[str, ...]
    role: str
    decides_exit: bool
    model: Optional[Model]
    effective: Optional[ModelStatus]
    days_remaining: Optional[int]
    replacement_id: Optional[str]
    replacement: Optional[Model]
    has_baseline: bool
    baseline_path: Optional[str]

    @property
    def known(self) -> bool:
        return self.model is not None

    @property
    def affected(self) -> bool:
        """Inside its notice window, or already retired."""
        return self.effective is not None and self.effective is not ModelStatus.active

    @property
    def replacement_provider(self) -> Optional[str]:
        if self.replacement is not None:
            return self.replacement.provider
        return self.model.provider if self.model is not None and self.replacement_id else None


def assess(
    declared: Iterable[Declared],
    registry: list[Model],
    *,
    today: Optional[date] = None,
    baselines: Optional[Mapping[str, str]] = None,
) -> list[WatchRow]:
    """Cross the models a repo declares with the registry. Pure; the CLI renders.

    One row per id, sources merged, in first-seen order. An id declared as the app's model AND
    as the judge is an app row. ``baselines`` maps a model id to the path of its stored
    baseline; presence only sets ``has_baseline`` (the Action keys on it), never the exit.
    """
    today = today if today is not None else _today()
    stores = dict(baselines or {})
    order: list[str] = []
    seen: dict[str, list[Declared]] = {}
    for d in declared:
        if d.id not in seen:
            order.append(d.id)
            seen[d.id] = []
        seen[d.id].append(d)
    rows: list[WatchRow] = []
    for mid in order:
        sightings = seen[mid]
        model = get_model(mid, registry)
        replacement_id = model.replacement_id if model is not None else None
        rows.append(
            WatchRow(
                id=mid,
                sources=tuple(dict.fromkeys(d.source for d in sightings)),
                role="app" if any(d.role == "app" for d in sightings) else "judge",
                decides_exit=any(d.decides_exit for d in sightings),
                model=model,
                effective=effective_status(model, today) if model is not None else None,
                days_remaining=days_remaining(model, today) if model is not None else None,
                replacement_id=replacement_id,
                replacement=get_model(replacement_id, registry) if replacement_id else None,
                has_baseline=mid in stores,
                baseline_path=stores.get(mid),
            )
        )
    return rows


def watch_exit_code(rows: Iterable[WatchRow]) -> int:
    """1 if any exit-driving row is affected; else 3 if any is unknown; else 0.

    Affected outranks unknown, as a regression outranks an unmeasurable scenario in ``check``.
    Unknown is not a clearance: the registry cannot vouch for a model it has never heard of,
    and a cron that stayed green on an unknown id would be the false comfort MP-55 removed.
    """
    driving = [r for r in rows if r.decides_exit]
    if any(r.affected for r in driving):
        return 1
    if any(not r.known for r in driving):
        return 3
    return 0
