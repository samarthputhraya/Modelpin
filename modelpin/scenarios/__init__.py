"""Scenarios — load a repo's representative cases. See spec section 4.3.

A scenario is a JSON file: {id, name, kind, input:{messages,tools?}, assertions?}.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import ValidationError

from modelpin.models import Assertion, Scenario


class ScenarioError(Exception):
    """A scenario file is unreadable, not valid JSON, or fails validation."""


#: Indent that lines a continuation up under the first word of `cli._fail`'s output, which
#: prints ``error: <message>``. Mirrors `_fail_no_scenarios`, the only other multi-line
#: message the setup path produces; a second alignment would look like a rendering bug.
_CONTINUATION = "\n       "

#: pydantic prefixes the message of every `ValueError` a validator raises with this. It is
#: bookkeeping about WHICH pydantic mechanism fired, not about the user's file, and the
#: sentences behind it (`models.Scenario._check_input_shape`, `_friendly_match_error`) are
#: already written for a user to read.
_PYDANTIC_VALUE_ERROR_PREFIX = "Value error, "

#: What every scenario must have, quoted back when validation fails. The validation path is
#: the one place a user can be holding a file whose SHAPE is wrong, and unlike a JSON parse
#: error -- which names a line and a column and needs no further help -- "input.messages must
#: be a list" does not say what the rest of the file should look like. Deliberately not a URL:
#: the defect this replaces was a link to *pydantic's* docs, and a link to ours would still be
#: something to go and read instead of the answer.
_SCENARIO_SHAPE = (
    'A scenario is {"id", "name", "kind": "single" or "agent", '
    '"input": {"messages": [...]}} with optional "assertions" and "match".'
)


def explain_validation_error(exc: ValidationError) -> str:
    """Render a pydantic `ValidationError` as the sentences a user can act on.

    `[M] 2026-09-09` first-run audit of 0.3.0. A scenario file that was valid JSON with no
    ``messages`` key produced this, verbatim::

        error: scenarios\\nomessages.json is not a valid scenario: 1 validation error
        for Scenario
          Value error, scenario 'nomessages': input.messages must be a list of message
        dicts [type=value_error, input_value={'id': 'nomessages',
        'nam...'must_contain': ['hi']}}, input_type=dict]
            For further information visit
            https://errors.pydantic.dev/2.13/v/value_error

    The load-bearing sentence -- the one this project wrote, in ``models.Scenario`` -- is in
    there, wrapped across two lines, between a truncated dump of the user's own file and a
    link to a THIRD PARTY's documentation. One test earlier in the same audit, the malformed
    JSON path printed ``... is not valid JSON: Expecting property name enclosed in double
    quotes: line 7 column 1 (char 176)``: same failure class, same command, one clean line.
    The two messages sat beside each other and only one of them had been written for a human.

    So this reads `exc.errors()` rather than `str(exc)` and keeps only what the reader needs:
    the field that failed and why. `type=`, `input_value=`, `input_type=` and the pydantic URL
    are all bookkeeping about how the check was implemented, and none of them survives.

    Every error is reported, not just the first: pydantic collects them all in one pass, and
    an empty ``{}`` fails three ways at once (``id``/``name``/``input`` all required). Fixing
    those one error per run is three edits and three commands for no reason.
    """
    parts: list[str] = []
    for err in exc.errors():
        # `.removeprefix` and not `.replace`: only a LEADING marker is pydantic's, and a
        # validator sentence that happened to contain those words must not be rewritten.
        message = str(err.get("msg", "")).removeprefix(_PYDANTIC_VALUE_ERROR_PREFIX)
        # `loc` is empty for a model-level validator, whose message already names the
        # scenario; it is the field path for everything else, and without it "Field
        # required" does not say WHICH field, which is the whole content of that error.
        loc = ".".join(str(p) for p in err.get("loc", ()))
        parts.append(f"{loc}: {message}" if loc else message)
    return _CONTINUATION.join([*parts, _SCENARIO_SHAPE])


#: Reserved filenames in a scenarios/suite directory that are NOT scenarios (e.g. the public
#: report suite's manifest, or the examples tree's fit/score role declaration). Skipped so they
#: don't fail validation as malformed scenarios.
#: `labels.json` joins them for MP-224: a labelled calibration set carries its ground truth
#: beside the scenarios it labels, for the same reason `manifest.json` sits beside the suite it
#: describes -- a label that lives in a script is a label that drifts from its corpus. `[M]`
#: Without this, `load_scenarios` parses it as a scenario and raises `ScenarioError: labels.json
#: is not a valid scenario`, which would have been found after the run was paid for.
#:
#: Enumerated, never inferred from shape, for the reason `_RESERVED_DIRS` gives below: "skip any
#: JSON that does not look like a scenario" would silently swallow a scenario with a typo'd
#: field, which is the exact silence MP-199 exists to remove.
_RESERVED_FILES = {"manifest.json", "roles.json", "labels.json"}

#: Directory names under a scenarios dir that hold OUTPUTS, not scenarios. Skipped when
#: recursing (MP-199).
#:
#: `[M] 2026-09-06` This is not hypothetical tidiness: switching `glob` to `rglob` immediately
#: pulled `examples/calibration/results/*.json` -- six measurement OUTPUT files -- into the
#: loader and failed three tests, because a run result has no `id`, `name` or `input`. Keeping
#: run output beside the scenarios that produced it is an obvious thing for a user to do too,
#: so the same shape would have met them on their own repo.
#:
#: Enumerated rather than inferred from file shape ON PURPOSE. "Skip any JSON that does not
#: look like a scenario" would reintroduce exactly the silence MP-199 exists to remove: a
#: scenario with a typo'd field would then be skipped without a word instead of raising. A
#: named directory is a decision the user can see; a shape heuristic is one they cannot.
_RESERVED_DIRS = {"results", "__pycache__"}


def _scenario_files(root: Path) -> list[Path]:
    """Every `*.json` under ``root`` whose real path is inside ``root``, each directory once.

    MP-335. `[M] 2026-11-26` audit: `rglob` followed an NTFS junction (which is not a symlink
    to Python) out of the scenarios directory and loaded the files it found there, and two
    junctions pointing back at their parent made it walk forever. This is the boundary
    MP-241 gave `scan`: a directory or file whose real path leaves ``root`` is not read, and
    a directory already walked is not walked again. Sorted like `sorted(rglob(...))` was.

    MP-399, the two rules MP-397 gave `scan`'s walk, so the visited set cannot hide a folder:
    the key is the real path as the disk spells it, never `normcase`d (in a case-sensitive
    folder `Foo` and `foo` are two folders, and one key for both skipped one), and a folder
    LINK is walked only after every real folder, so a scenario is read through its own path,
    not through a link that sorted first and may be too long to read through.
    """
    root_real = os.path.normcase(os.path.realpath(root))

    def inside(p: str) -> bool:
        real = os.path.normcase(os.path.realpath(p))
        return real == root_real or real.startswith(root_real.rstrip(os.sep) + os.sep)

    seen: set[str] = set()
    links: list[str] = []
    found: list[Path] = []

    def walk(top: str) -> None:
        for dirpath, dirnames, filenames in os.walk(top):
            here = os.path.realpath(dirpath)
            if here in seen or not inside(dirpath):
                dirnames[:] = []
                continue
            seen.add(here)
            kept: list[str] = []
            for d in dirnames:
                sub = os.path.join(dirpath, d)
                if not inside(sub):
                    continue
                # A link is a folder whose real path is not the real path of this folder plus
                # its own name. `os.walk` never descends into a SYMLINK (followlinks=False),
                # and that stays so; only a junction, which it did descend into, is queued, to
                # be walked after every real folder. Queuing a symlink too would read folders
                # this walk never read: `[M] 2026-11-30` claims review, POSIX, a symlink to a
                # sibling listed `s.json` twice.
                if os.path.realpath(sub) != os.path.join(here, d):
                    if not os.path.islink(sub):
                        links.append(sub)
                else:
                    kept.append(d)
            dirnames[:] = kept
            found.extend(
                Path(dirpath, name)
                for name in filenames
                if name.endswith(".json") and inside(os.path.join(dirpath, name))
            )

    walk(str(root))
    while links:
        walk(links.pop(0))
    return sorted(found)


def _is_scenario_file(f: Path, root: Path) -> bool:
    """Should ``f`` be loaded as a scenario? Reserved filenames, output dirs and dot-dirs out.

    Dot-directories are excluded because ``scenarios_dir`` is user-supplied and pointing it
    at a repo root is a realistic mistake -- ``.git`` and ``.modelpin`` are full of JSON that
    is emphatically not a scenario.
    """
    if f.name in _RESERVED_FILES:
        return False
    return not any(
        part in _RESERVED_DIRS or part.startswith(".") for part in f.relative_to(root).parts[:-1]
    )


def scenario_file_paths(scenarios_dir: str | Path) -> list[Path]:
    """The files `load_scenarios` would read, without reading them.

    MP-366: for callers that must agree with the loader about whether a suite HAS scenarios.
    `[M] 2026-11-30` `init` asked a non-recursive `glob("*.json")`, so a suite kept in
    subfolders looked empty and got the starter scenario added to it: one more paid scenario
    in every later run.
    """
    d = Path(scenarios_dir)
    if not d.is_dir():
        return []
    return [f for f in _scenario_files(d) if _is_scenario_file(f, d)]


def unrecognised_assertion_keys(scenarios_dir: str | Path) -> dict[str, list[str]]:
    """Assertion keys in the FILES that this version's `Assertion` model does not have.

    MP-147 deleted `expected_tool_calls` and `output_schema`, which were consulted by
    nothing. Deleting a pydantic field does not make a file carrying it an error -- the model
    ignores extra keys -- so on its own the deletion would move the "silently does nothing"
    defect out of our model and INTO the user's scenario file, where it is harder to see.
    Reading the raw keys is what keeps the silence removed.

    Returns `{key: [scenario ids]}`. Never raises: a file that cannot be read is a problem
    for `load_scenarios` to report, not for an advisory.
    """
    known = set(Assertion.model_fields)
    found: dict[str, list[str]] = {}
    d = Path(scenarios_dir)
    if not d.exists():
        return found
    # MP-199. `rglob`, matching `load_scenarios`. These two globs must stay identical: an
    # advisory that reads fewer files than the loader would quietly stop advising about the
    # nested ones, which is the same silence one directory deeper.
    for f in _scenario_files(d):
        if not _is_scenario_file(f, d):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            assertions = data.get("assertions")
            if not isinstance(assertions, dict):
                continue
            sid = str(data.get("id") or f.stem)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, AttributeError):
            continue
        for key in assertions:
            if key not in known:
                found.setdefault(key, []).append(sid)
    return found


def unrecognised_scenario_keys(scenarios_dir: str | Path) -> dict[str, list[str]]:
    """Top-level keys in the scenario FILES that `Scenario` does not have (MP-358).

    `Scenario` keeps pydantic's default of ignoring extra keys, so a misspelt or misplaced
    key loads without a word and does nothing. `[M] 2026-11-30` a file with `"assertion"`
    (singular) lost its assertion and the run printed `OK? 2 scenario(s) unchanged` where the
    correct key gave a MINOR; a top-level `"tools"` sent no tools; `"match_mode"` left the
    scenario on `strict`. Same remedy as `unrecognised_assertion_keys` one level down: read
    the raw keys, and advise rather than refuse, so an older file never stops a run.

    Keys starting with `_` are skipped: they are the comment convention (`_comment`, `_note`)
    and `modelpin draft`'s `_draft` marker, which stays on a draft moved into the suite.

    Returns `{key: [scenario ids]}`. Never raises: an unreadable file is `load_scenarios`'s
    to report. `utf-8-sig`, so a byte-order mark never hides a key (MP-353).
    """
    known = set(Scenario.model_fields)
    found: dict[str, list[str]] = {}
    d = Path(scenarios_dir)
    if not d.exists():
        return found
    for f in _scenario_files(d):  # the loader's own file set (MP-199)
        if not _is_scenario_file(f, d):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                continue
            sid = str(data.get("id") or f.stem)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue
        for key in data:
            if not str(key).startswith("_") and key not in known:
                found.setdefault(str(key), []).append(sid)
    return found


#: JSON's own names for what `json.loads` returns, so the message speaks the file's language.
_JSON_KIND = {
    list: "an array",
    str: "a string",
    int: "a number",
    float: "a number",
    bool: "true or false",
}


def _not_one_object(path: Path, data: object) -> str:
    """MP-381: a scenario file holding anything but one JSON object.

    `[M] 2026-11-30` a file holding `[{...}, {...}]` (several scenarios in one array, an
    ordinary guess) printed "could not be loaded: modelpin.models.Scenario() argument after **
    must be a mapping, not list": Python internals, and no word of what a scenario file is."""
    kind = "null" if data is None else _JSON_KIND.get(type(data), type(data).__name__)
    remedy = ""
    if isinstance(data, list):
        if not data:
            kind, remedy = (
                "an empty array",
                " Add a scenario as its own .json file, or delete this one.",
            )
        elif len(data) == 1:
            remedy = " To keep it, remove the surrounding [ ] so the file holds the object itself."
        else:
            remedy = " To keep several scenarios, put each in its own .json file."
    return (
        f"{path} is not a valid scenario: it holds {kind}, and a scenario file holds one JSON "
        f"object. {_SCENARIO_SHAPE}{remedy}"
    )


def load_scenarios(scenarios_dir: str | Path = "scenarios") -> list[Scenario]:
    """Load every scenario under ``scenarios_dir``, refusing duplicate ids.

    **MP-199 -- ``rglob``, not ``glob``.** `[M] 2026-09-06` the non-recursive glob dropped
    `scenarios/auth/nested.json` without a word, and the run went on to print
    ``OK 1 scenario(s) unchanged``, exit 0, over a nested scenario whose candidate refused
    every run. A false clearance -- the north-star failure -- caused by nothing but putting
    scenarios in folders, which is the first thing anyone does past a handful of them.

    **MP-192 -- a repeated ``id`` is an error, raised before anything is replayed or spent.**
    `[M] 2026-09-06` two files sharing an id silently lost one recording: the store is keyed
    on ``Scenario.id`` (`cli.py`), so the second file's replays were PAID FOR and discarded,
    while the console still said ``5 scenario(s) x5 runs`` and the PR comment published
    ``**REGRESSIONS (3)**`` for two distinct regressions, listing one twice. Copying a
    scenario file and editing only the prompt is an ordinary thing to do.

    The two fixes belong together: recursing creates new ways for ids to collide, so shipping
    ``rglob`` without the duplicate check would widen the defect it is meant to close.
    """
    d = Path(scenarios_dir)
    if not d.exists():
        return []
    out: list[Scenario] = []
    #: id -> the file that claimed it, so the error can name BOTH paths. Without them the
    #: user is told an id is duplicated and left to find where, which is most of the work.
    seen: dict[str, Path] = {}
    for f in _scenario_files(d):
        if not _is_scenario_file(f, d):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ScenarioError(_not_one_object(f, data))
            scenario = Scenario(**data)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ScenarioError(f"{f} is not valid JSON: {exc}") from exc
        except ValidationError as exc:
            # NOT `{exc}`: `str(ValidationError)` is a debugging dump aimed at whoever wrote
            # the model, and it shipped to users through this line. See
            # `explain_validation_error`.
            raise ScenarioError(
                f"{f} is not a valid scenario: {explain_validation_error(exc)}"
            ) from exc
        except (TypeError, OSError) as exc:
            raise ScenarioError(f"{f} could not be loaded: {exc}") from exc
        if scenario.id in seen:
            raise ScenarioError(
                f"two scenarios share the id {scenario.id!r}: {seen[scenario.id]} and {f}. "
                "Baselines are keyed on the id, so one of these would be recorded and the "
                "other silently discarded after being replayed -- and every printed count "
                "would still claim both were measured. Give one of them a different `id`."
            )
        seen[scenario.id] = f
        out.append(scenario)
    return out
