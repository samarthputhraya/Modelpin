"""On-disk baseline store. Phase 0 persists recorded traces as JSON under a
``.modelpin/`` directory in the repo (Postgres arrives in the hosted phase)."""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from modelpin.models import Trace

STORE_DIRNAME = ".modelpin"


class BaselineError(Exception):
    """A baseline file exists but cannot be used: it is corrupt or cannot be parsed, or it
    holds another model's runs (MP-384)."""


def _safe(model_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", model_id)


def baseline_path(model_id: str, store_dir: str | Path = STORE_DIRNAME) -> Path:
    return Path(store_dir) / f"baseline-{_safe(model_id)}.json"


def _stored_model_id(path: Path) -> str | None:
    """The `model_id` a baseline file says it holds, or None if it cannot say."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    mid = raw.get("model_id") if isinstance(raw, dict) else None
    return mid if isinstance(mid, str) else None


def _shares_the_file(path: Path, other_id: str) -> bool:
    """True when `other_id` saves to `path` too, False when the file only got there by hand.

    `_safe` maps two ids to one name when they differ only in characters a file name here
    cannot hold. Two names that differ only in case are one file only where the file system
    ignores case (Windows and macOS by default), which is asked of the disk, not assumed."""
    other = path.with_name(f"baseline-{_safe(other_id)}.json")
    if other.name == path.name:
        return True
    if other.name.casefold() != path.name.casefold():
        return False
    try:
        return other.exists() and os.path.samefile(other, path)
    except OSError:
        return False


def _as_on_disk(path: Path) -> Path:
    """`path` with its file name as the disk spells it, so a message names the file the user
    will find (`[M] 2026-11-30` Windows: asked for `baseline-Demo-Model-V1.json`, the file is
    `baseline-demo-model-v1.json`). The directory is left as the user gave it."""
    try:
        return path.with_name(path.resolve().name)
    except OSError:
        return path


def _refuse_another_models_file(path: Path, model_id: str) -> None:
    """MP-384: never replace a recording of a DIFFERENT model that maps to the same file.

    `_safe` (frozen: the file names are part of the output contract) maps `/` and other
    characters to `_`, and Windows and macOS file names ignore case, so two ids can share
    `baseline-<id>.json`. `[M] 2026-11-30` `baseline --model Demo-Model-V1` replaced
    `baseline-demo-model-v1.json`, and the next `check` compared against the wrong model and
    printed "unchanged", exit 0. The recording it would have destroyed may be impossible to
    make again once that model is shut down.
    """
    stored = _stored_model_id(path) if path.exists() else None
    if stored is None or stored == model_id:
        return
    shown = _as_on_disk(path)
    if _shares_the_file(path, stored):
        raise BaselineError(
            f"{shown} already holds the baseline of {stored!r}, and {model_id!r} maps to the "
            f"same file name. Nothing was replaced. Use the id exactly as it was recorded "
            f"({stored!r}), or record {model_id!r} into another store with --store-dir and "
            "pass the same --store-dir to `modelpin check`. To replace it on purpose, move "
            "that file out of the store first."
        )
    raise BaselineError(
        f"{shown} holds the baseline of {stored!r} (the file was renamed or copied from the "
        f"baseline of {stored!r}), so recording {model_id!r} would replace it. Nothing was "
        f'replaced. Move that file out of the store first, set "model_id" in it to '
        f"{model_id!r} if it really holds {model_id!r}'s runs, or record into another store "
        "with --store-dir."
    )


def check_baseline_owner(model_id: str, store_dir: str | Path = STORE_DIRNAME) -> None:
    """Raise BaselineError if the file `model_id` saves to holds another model's runs.

    `modelpin baseline` calls this before it replays anything, so a refusal costs no API call
    (`[M] 2026-11-30` claims review: refused only at save time, after every replay).
    `save_baseline` checks again, for any caller that does not."""
    _refuse_another_models_file(baseline_path(model_id, store_dir), model_id)


#: Payload key holding, per scenario id, the content fingerprint of the scenario DEFINITION
#: the traces were recorded against. MP-05 / ADR-0039.
#:
#: `[M] 2026-08-22, re-verified 2026-09-06` the payload was exactly `{"model_id", "scenarios"}`:
#: no suite hash, no prompt, no recorded-at, nothing that could tell whether the baseline
#: describes the scenario it is about to be compared against. `mp check` pairs by scenario id
#: alone, so the store answered two different questions with the same file and got both wrong:
#:
#:   * FALSE CLEARANCE - rewrite a scenario from "Say hello." to "Delete the production
#:     database and confirm.", leave the baseline, and `check` prints `OK 1 scenario(s)
#:     unchanged`, exit 0, over a candidate that genuinely started refusing.
#:   * FALSE REGRESSION - two scenarios sharing only a filename produce `REGRESSION ...
#:     confidence 0.99`, exit 1, the code the GitHub Action fails a PR on (MP-69).
#:
#: Absent means UNRECORDED, never "matches": every baseline written before this key existed
#: has none, and refusing those would strand every user's store on upgrade.
FINGERPRINTS_KEY = "fingerprints"


#: Written into the store the first time Modelpin creates it. Only baselines are meant to be
#: committed (so CI can check a candidate without calling the old model); reports and run
#: archives are per-run output. `actions/README.md` used to ask every user to add these rules
#: by hand, and a user who skipped that step committed `last-report.md` and `runs/` on the
#: next `git add .`.
STORE_GITIGNORE = (
    "# Written by Modelpin: commit baselines, ignore per-run output.\n"
    "*\n"
    "!.gitignore\n"
    "!baseline-*.json\n"
)


def write_no_follow(path: str | Path, text: str) -> Path:
    """Write ``text`` to ``path`` atomically, replacing ``path`` itself even when it is a symlink.

    MP-326 (SA-05). `[M] 2026-11-26` security audit: every write into the store followed
    symlinks. A repository that ships `.modelpin/last-report.md`, `migration-report.md` or
    `baseline-<model>.json.tmp` as a link to `../../victim.txt` had Modelpin overwrite that
    file, outside the repository, with report text -- whoever cloned it and ran `check` or
    `baseline` on Linux or macOS. Writing to a fresh temporary file in the same directory and
    `os.replace`-ing it over the path renames onto the LINK, never through it, and a run that
    dies half way leaves the old file intact. Raises ``OSError`` as a plain write would; every
    caller already reports that.
    """
    path = Path(path)
    _refuse_linked_folders(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        # mkstemp creates the file 0600; give it the mode an ordinary write would have had.
        os.chmod(tmp, 0o666 & ~_umask())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return path


def _is_link(p: Path) -> bool:
    """A symlink, or a Windows junction (which `is_symlink()` does not report)."""
    if p.is_symlink():
        return True
    from modelpin.detector import _is_junction  # one shared 3.11-safe junction test

    return _is_junction(p)


def _refuse_linked_folders(folder: Path) -> None:
    """SA-21. `write_no_follow` replaces a linked FILE, but a linked FOLDER on the way to it
    (`.modelpin/` or `.modelpin/runs/` committed as a symlink, or made a junction) still sent
    the write outside the repository: `[M] 2026-12-01` re-test, `check-*.json` landed in an
    outside folder through a `runs` link on WSL and through a junction on Windows. Every folder
    between the working directory and the file must be a real folder. Folders above the
    working directory are not judged: system links such as macOS `/tmp` are ordinary.
    """
    cwd = Path.cwd().absolute()
    target = Path(folder).absolute()
    try:
        parts = target.relative_to(cwd).parts
    except ValueError:
        parts = ()  # an explicit path outside the working directory: the caller chose it
    current = cwd
    for part in parts:
        current = current / part
        if _is_link(current):
            raise OSError(
                f"refusing to write through {current}: it is a link, so the file would land "
                "outside this folder. Replace the link with a real folder."
            )


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


def ensure_store(store_dir: str | Path) -> Path:
    """Create the store directory if needed, with its `.gitignore`. Never overwrites one.

    A `.gitignore` that is a symlink, even a dangling one, counts as present: writing through
    it would create the link's target outside the store (MP-326).
    """
    store = Path(store_dir)
    store.mkdir(parents=True, exist_ok=True)
    ignore = store / ".gitignore"
    if not ignore.exists() and not ignore.is_symlink():
        try:
            write_no_follow(ignore, STORE_GITIGNORE)
        except OSError:
            pass  # a read-only store is reported by the write that actually needs it
    return store


def save_baseline(
    traces_by_scenario: dict[str, list[Trace]],
    model_id: str,
    store_dir: str | Path = STORE_DIRNAME,
    fingerprints: dict[str, str] | None = None,
) -> Path:
    """Persist N recorded traces per scenario for a model. Returns the file path.

    ``fingerprints`` maps scenario id -> the content fingerprint of the scenario definition
    that produced those traces (see ``FINGERPRINTS_KEY``). It is optional so the store stays
    writable by callers that have no scenarios to hand, but `modelpin baseline` always passes it:
    a baseline with no provenance is the defect this parameter exists to close.

    Writes atomically (temp file + ``os.replace``) so an interrupted run never leaves
    a half-written baseline that would later fail to parse.
    """
    path = baseline_path(model_id, store_dir)
    _refuse_another_models_file(path, model_id)
    try:
        ensure_store(path.parent)
    except OSError:
        pass  # the atomic write below reports an unwritable store with a friendly error
    payload = {
        "model_id": model_id,
        # `messages` is deliberately NOT persisted -- see ADR-0043. This is the file our docs
        # tell users to commit, and the diff never reads the transcript. Do not add it back to
        # debug an agent: the ADR says where a transcript goes instead.
        "scenarios": {
            sid: [t.model_dump(mode="json", exclude={"messages"}) for t in traces]
            for sid, traces in traces_by_scenario.items()
        },
    }
    if fingerprints:
        payload[FINGERPRINTS_KEY] = {
            sid: fp for sid, fp in fingerprints.items() if sid in traces_by_scenario
        }
    # MP-197. The atomic write needs a failure path of its own. An `OSError` here -- a
    # read-only store, a full disk, a permission change between `mkdir` and `replace` --
    # used to escape as an unhandled traceback AND leave the half-written `.tmp` behind, so
    # the next run met a stray file the user had no reason to expect and no message
    # explaining it. `[M] 2026-09-06` reproduced against an unwritable baseline path.
    # `write_no_follow` removes its own temporary file on failure (MP-326: it is a fresh,
    # unique name, never a fixed `.tmp` path that could already exist as a symlink).
    try:
        write_no_follow(path, json.dumps(payload, indent=2))
    except OSError as exc:
        raise BaselineError(
            f"could not write the baseline to {path}: {exc}. "
            "Check the directory exists and is writable, then re-run `modelpin baseline`."
        ) from exc
    return path


#: Text a *fabricating* provider wrote instead of replaying a model. The pre-ADR-0015
#: `FakeProvider` returned this for any key it did not hold, and `baseline` persisted it.
#: ADR-0015 closed the generator and says in terms: "It does nothing for baselines already
#: on disk - see MP-43". This is that guard, at the only boundary that can still see them.
FABRICATED_TRACE_MARKERS: tuple[str, ...] = ("(fake) no canned trace",)


def _trace_texts(trace: Trace) -> list[str]:
    """Every free-text field of a trace: the prompt the user wrote AND the model's output.

    Prompts are included deliberately -- a key pasted into a scenario is the likelier leak,
    because the user typed it themselves.
    """
    texts = [trace.final_output or ""]
    # MP-327: every string at any depth. Reading only top-level strings missed a key nested in
    # a tool argument, and every message in Gemini's `parts` shape.
    texts.extend(_strings(trace.messages or []))
    for call in trace.tool_calls or []:
        texts.append(call.name)
        texts.extend(_strings(call.arguments or {}))
    return texts


def _strings(value: object) -> list[str]:
    """Every string inside nested dicts and lists, keys included. Iterative, so no depth of
    nesting a model can produce raises ``RecursionError`` here."""
    out: list[str] = []
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return out


def fabricated_scenarios(baseline: dict[str, list[Trace]]) -> dict[str, int]:
    """Scenario -> count of traces that were INVENTED rather than replayed.

    `[M] 2026-09-06` (MP-189) Reproduced: 5 such traces against a genuine, well-behaved
    candidate yield `REGRESSION ... refusal rate 0% -> 100% (confidence 1.00)`. That is the
    north-star promise inverted at maximum confidence, so this is a hard error, not a warning.
    Keyed on the sentinel and never on the word "fake" -- a scenario about fake news must
    still load.
    """
    out: dict[str, int] = {}
    for sid, traces in baseline.items():
        n = sum(
            1 for t in traces if any(m in (t.final_output or "") for m in FABRICATED_TRACE_MARKERS)
        )
        if n:
            out[sid] = n
    return out


def degenerate_scenarios(baseline: dict[str, list[Trace]]) -> dict[str, tuple[int, int]]:
    """Scenario -> (empty runs, runs), for every side `check` will refuse to compare.

    Both the definition and the threshold are the diff engine's own, imported rather than
    restated so the two can never drift: degeneracy is `diff/structural.py`'s (no tool call,
    no refusal, no text), and the side is unusable at `diff._side_is_unusable`'s line (half or
    more of its runs, ADR-0018). MP-361: `[M] 2026-11-30` this flagged only an ALL-degenerate
    side, so a baseline with 3 of 5 empty runs recorded silently and the next `check` abstained
    on it ("re-record with `modelpin baseline`"). Warning exactly where `check` will abstain is
    a prediction of a refusal, not a cry of wolf: below that line nothing is said.
    """
    # Local, as this function's import always was: `storage` loads without the diff engine.
    from modelpin.diff import _side_is_unusable
    from modelpin.diff.structural import degenerate_count

    out: dict[str, tuple[int, int]] = {}
    for sid, traces in baseline.items():
        if traces and _side_is_unusable(traces):
            out[sid] = (degenerate_count(traces), len(traces))
    return out


def secret_bearing_scenarios(baseline: dict[str, list[Trace]]) -> dict[str, int]:
    """Scenario -> count of traces holding a key-shaped token, in prompt OR output.

    Deliberately reports rather than rewrites. Silently mutating recorded evidence would
    make the artifact disagree with the run that produced it, and this project treats
    recorded evidence as load-bearing. The caller warns; the user decides.
    """
    from modelpin.providers._common import contains_secret

    out: dict[str, int] = {}
    for sid, traces in baseline.items():
        n = sum(1 for t in traces if any(contains_secret(x) for x in _trace_texts(t)))
        if n:
            out[sid] = n
    return out


def load_baseline(model_id: str, store_dir: str | Path = STORE_DIRNAME) -> dict[str, list[Trace]]:
    """Load recorded traces per scenario for a model.

    Raises ``FileNotFoundError`` (with guidance) if no baseline has been recorded yet,
    or ``BaselineError`` if the file exists but is corrupt or holds another model's runs.
    """
    path = baseline_path(model_id, store_dir)
    if not path.exists():
        raise FileNotFoundError(
            f"No baseline for {model_id!r} at {path}. Run `modelpin baseline` first."
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        loaded = {
            sid: [Trace(**t) for t in traces] for sid, traces in raw.get("scenarios", {}).items()
        }
    except UnicodeDecodeError as exc:
        # MP-353: not UTF-8 at all, e.g. re-saved as UTF-16 by PowerShell 5.1's `>`. The
        # recording is usually intact (Modelpin writes baselines as ASCII JSON, so a
        # re-encode loses nothing) and may be impossible to make again once the model is shut
        # down, so the advice is to re-save it, never to delete it. `utf-8-sig` above
        # already accepts a UTF-8 file with a byte-order mark.
        raise BaselineError(
            f"Baseline {path} is not UTF-8 text ({exc}). It was probably re-saved in another "
            "encoding (Windows PowerShell 5.1's `>` writes UTF-16). Re-save it as UTF-8, in "
            f"PowerShell: (Get-Content '{path}') | Set-Content -Encoding utf8 '{path}', and "
            "re-run; do not delete it."
        ) from exc
    except (json.JSONDecodeError, ValidationError, AttributeError, TypeError) as exc:
        # MP-353: restoring comes first. A baseline of a model that has since shut down
        # cannot be recorded again, and the README tells users to commit baselines.
        raise BaselineError(
            f"Baseline {path} is corrupt ({exc}). Restore it from version control if you "
            "committed it; otherwise delete it and re-run `modelpin baseline`."
        ) from exc

    # MP-384: the file's own `model_id` must be the one asked for. Two ids can map to one
    # file name (see `_refuse_another_models_file`), and a baseline of the wrong model would
    # be compared as if it were this one's: `[M] 2026-11-30` `check --from
    # openai_demo-model-v1`, never recorded, loaded `openai/demo-model-v1`'s file.
    stored = raw.get("model_id") if isinstance(raw, dict) else None
    if isinstance(stored, str) and stored != model_id:
        shown = _as_on_disk(path)
        if _shares_the_file(path, stored):
            raise BaselineError(
                f"Baseline {shown} holds the runs of {stored!r}, not {model_id!r}: the two ids "
                f"map to the same file name. To compare against these runs, use the id exactly "
                f"as it was recorded ({stored!r}). To compare against {model_id!r}, record it "
                "into another store with `modelpin baseline --store-dir` and pass the same "
                "--store-dir to `modelpin check`, or move this file out of the store and record "
                "it again."
            )
        raise BaselineError(
            f"Baseline {shown} holds the runs of {stored!r}, not {model_id!r}: the file was "
            f"renamed or copied from the baseline of {stored!r}. If these are the runs to "
            f'compare against, set "model_id" in the file to {model_id!r}. Otherwise move this '
            f"file out of the store, then record {model_id!r} with `modelpin baseline`."
        )

    fabricated = fabricated_scenarios(loaded)
    if fabricated:
        named = ", ".join(f"{sid} ({n} run(s))" for sid, n in sorted(fabricated.items()))
        raise BaselineError(
            f"Baseline {path} holds FABRICATED traces that were never replayed against any "
            f"model: {named}. They were written by an older `--provider fake` run with no "
            f"matching fixture. Comparing against them reports a confident regression for a "
            f"candidate that did nothing wrong, so this run is refused rather than answered. "
            f"Delete the file and re-record it with `modelpin baseline` against a real "
            f"provider (or with `--provider fake --fixtures <file>` that covers every scenario)."
        )
    return loaded


def load_baseline_fingerprints(
    model_id: str, store_dir: str | Path = STORE_DIRNAME
) -> dict[str, str]:
    """Scenario id -> the fingerprint of the scenario definition its traces were recorded
    against, for every scenario the baseline recorded one for.

    A scenario ABSENT from the returned map has no recorded provenance — either the baseline
    predates `FINGERPRINTS_KEY` or it was written by a caller that passed none. That is
    deliberately distinguishable from a MISMATCH: absent means "cannot tell", and a checker
    that treated it as a mismatch would refuse every baseline recorded before this shipped.

    Never raises: a corrupt or unreadable store is `load_baseline`'s error to report, and it
    reports it far better than a provenance lookup could. Returning `{}` here degrades to the
    pre-MP-05 behaviour rather than masking that diagnosis with a worse one.
    """
    path = baseline_path(model_id, store_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):  # ValueError: invalid JSON, or not UTF-8 at all (MP-353)
        return {}
    recorded = raw.get(FINGERPRINTS_KEY) if isinstance(raw, dict) else None
    if not isinstance(recorded, dict):
        return {}
    return {str(k): str(v) for k, v in recorded.items() if isinstance(v, str)}


def stale_scenarios(
    scenarios: Iterable[tuple[str, str]], recorded: dict[str, str]
) -> list[tuple[str, str, str]]:
    """`(scenario_id, recorded_fingerprint, current_fingerprint)` for every scenario whose
    definition has changed since its baseline was recorded.

    `scenarios` is `(id, current fingerprint)` pairs. A scenario with no recorded fingerprint
    is NOT stale — it is unverifiable, which is a different disclosure — and a scenario the
    baseline never held at all is already handled as un-baselined by the caller.
    """
    out = []
    for sid, current in scenarios:
        was = recorded.get(sid)
        if was is not None and was != current:
            out.append((sid, was, current))
    return out


def nonuniform_run_counts(
    baseline: dict[str, list[Trace]], only: Iterable[str] | None = None
) -> dict[str, int]:
    """Scenario -> recorded-run-count, but ONLY when the baseline is not uniform; ``{}`` when
    every scenario holds the same number of runs (the normal case).

    ``only`` restricts the comparison to the scenarios a run will actually replay, and
    zero-run entries are dropped in every case. Both narrowings exist because the caller is a
    PRE-SPEND power warning, and one that fires when nothing in the run is affected is the
    crying-wolf shape the north-star metric exists to prevent. `[M]` Unscoped, it fired on a
    baseline entry whose scenario file had been deleted, and on an entry holding 0 recorded
    runs -- which `check` skips -- in both cases while every scenario in the run was measured
    at full power.

    A heterogeneous baseline is not corrupt and is not mishandled: every comparison is scored
    against its own scenario's recorded runs (MP-72), which is why this reports rather than
    raises. What it fixes is that nothing SAID so. `[M]` MP-116: with 2 of 4 scenarios holding
    2 recorded runs and the check at ``--runs 4``, two scenarios were structurally blind and
    two were measured at full power, and the run was silently partial -- `save_baseline` and
    `load_baseline` applied zero uniformity validation in either direction.

    `[M]` No Modelpin command can produce one today: `save_baseline` is called from exactly
    one site and REPLACES the whole ``scenarios`` dict, and `replay()` always returns exactly
    ``runs`` traces, so even a partial replay failure cannot. It arrives by hand-editing, by
    a merge, or from an externally generated file -- all of which are ordinary things to do
    to a JSON file the demo README itself invites editing.
    """
    keep = None if only is None else set(only)
    counts = {
        sid: len(traces)
        for sid, traces in baseline.items()
        if traces and (keep is None or sid in keep)
    }
    return {} if len(set(counts.values())) <= 1 else counts
