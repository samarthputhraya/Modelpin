"""Load and validate modelpin.yaml. See spec sections 3-4."""

from __future__ import annotations

import difflib

from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_CONFIG_FILE = "modelpin.yaml"

#: Issue #24. A real modelpin.yaml is a few hundred bytes. The cap stops a mistaken path
#: (a log, a dataset, /dev/zero) from being read into memory and handed to the YAML parser
#: before any validation runs. 1 MiB is far above any plausible config.
MAX_CONFIG_BYTES = 1024 * 1024

#: The `reasoning_effort` values OpenAI's Chat Completions API names. Which model accepts
#: which value is the API's decision; its 400 reaches the user verbatim (MP-153).
ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]
REASONING_EFFORTS: tuple[str, ...] = ("none", "minimal", "low", "medium", "high", "xhigh")

#: The default provider when none is given. Every live adapter bills the user's own
#: credentials, so the default is the one `mp init` scaffolds and documents (`OPENAI_API_KEY`);
#: changing it would silently move a zero-config run onto a different account.
DEFAULT_PROVIDER = "openai"

#: Replays per scenario per side when neither `--runs` nor a `runs:` key is given.
#:
#: This is a STRUCTURAL floor, not a preference. The diff flags a change only when the
#: exact permutation test reaches ``p <= ALPHA`` (0.05), and the smallest p attainable at
#: N runs/side is ``2/C(2N, N)`` for the tool-trajectory signal:
#:
#:     N=2 -> 0.333   N=3 -> 0.100   N=4 -> 0.0286   N=5 -> 0.0079
#:
#: So below N=4 the tool signal cannot fire in the DEFAULT match modes (`strict`,
#: `unordered`) on any data — a total trajectory change scores `unchanged`. The directional
#: modes use a one-sided statistic (floor `1/C(2N,N)`) and do fire at N=3. N=3 was the
#: default until MP-03, which meant every run inheriting it was blind, in the default mode,
#: to the signal the product is named for.
#:
#: 5 (not 4) because at N=4 only a *perfect* split reaches significance, so a single noisy
#: run destroys the result. 5 is also the ONLY N this project has ever measured its
#: false-positive rate at (`docs/fp-measurement.md`), and N=3 was the worst possible N for
#: the binary signals: their conditional FP peaks at exactly ALPHA there (1/C(6,3) = 0.05)
#: and falls to 2.38% at N=5. See ADR-0016.
#:
#: Lowering this below 4 re-opens MP-03. ``tests/test_config.py`` pins the invariant.
DEFAULT_RUNS = 5

#: The most replays per scenario per side a run may plan. MP-334: `[M] 2026-11-26` audit:
#: `runs:` had no ceiling, so a config (one a pull request can edit) planned 6,000 paid
#: replays on the user's key with no refusal, and `runs: 1000000` spent minutes computing
#: permutation floors before printing anything. Every run is a paid call on the user's key,
#: and 100 is twenty times the default.
MAX_RUNS = 100


class ConfigError(Exception):
    """modelpin.yaml is malformed or fails validation. Carries a user-facing message."""


class ModelpinConfig(BaseModel):
    # MP-198. `extra="forbid"`, so a misspelled key is an ERROR rather than a silent
    # discard. pydantic v2 defaults to `extra="ignore"`, which meant `provider:` for
    # `providers:` loaded as the DEFAULT provider -- `openai`, a paid one, at 5 runs.
    # The forward-compat cost is real and accepted: a config carrying a key from a newer
    # Modelpin now fails loudly on an older one. For a file that decides whose key gets
    # spent, failing loudly is the correct direction to be wrong in.
    model_config = ConfigDict(extra="forbid")

    models: list[str] = Field(default_factory=list)
    scenarios_dir: str = "scenarios"
    providers: list[str] = Field(default_factory=lambda: [DEFAULT_PROVIDER])

    @field_validator("providers", mode="after")
    @classmethod
    def _one_spelling(cls, v: list[str]) -> list[str]:
        """MP-390: one canonical spelling, as `--provider` gets. `[M] 2026-11-30` `providers:
        [FAKE]` was the offline demo to `baseline` and an unknown host to `watch`, which reads
        the list as loaded."""
        return [name.strip().lower() for name in v]

    runs: int = Field(default=DEFAULT_RUNS, ge=1, le=MAX_RUNS)
    judge_model: Optional[str] = None
    #: Which HOST runs the judge. Optional, because `gpt-*` and `gemini-*` name their own
    #: vendor; required for every other id, because a Groq id and an OpenRouter id are
    #: indistinguishable from the string alone and guessing would spend the wrong key
    #: against the wrong host (MP-143). Unset and un-inferable, `check` falls back to the
    #: REPLAY provider and says so on the console rather than silently disabling the only
    #: channel that reads meaning.
    judge_provider: Optional[str] = None
    regression_threshold: float = 0.2
    #: MP-153. The `reasoning_effort` sent to OpenAI reasoning models (gpt-5.x, gpt-6,
    #: o-series) on every replay by `baseline`, `check` and `report` (MP-385), so a check
    #: measures the effort you will ship. Never sent to a model that is not a reasoning model.
    #: Unset, Modelpin sends nothing (the model's default applies), except `none` when a
    #: scenario sends tools to gpt-5.6, gpt-6-sol/luna or gpt-6.1-terra, the only effort Chat
    #: Completions accepts tools with from them. `--reasoning-effort` overrides it per command;
    #: a scenario's own key overrides both.
    reasoning_effort: Optional[ReasoningEffort] = None


def _key_as_typed(key: Any) -> str:
    """A non-text YAML key in the words the user typed, not Python's `True`/`None` (MP-382)."""
    if key is True:
        return "on, yes or true (read as true)"
    if key is False:
        return "off, no or false (read as false)"
    if key is None:
        return "null, ~ or an empty key (read as null)"
    return f"{key} (read as a number)"


def load_config(path: str | Path = DEFAULT_CONFIG_FILE) -> ModelpinConfig:
    p = Path(path)
    if not p.exists():
        return ModelpinConfig()
    if not p.is_file():
        raise ConfigError(f"{p} is not a regular file.")
    size = p.stat().st_size
    if size > MAX_CONFIG_BYTES:
        raise ConfigError(
            f"{p} is {size:,} bytes; a modelpin config is capped at {MAX_CONFIG_BYTES:,}. "
            "Check that --config points at modelpin.yaml."
        )
    try:
        data: Any = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{p} is not valid YAML: {exc}") from exc
    except UnicodeDecodeError as exc:
        # MP-353: e.g. re-saved as UTF-16 by Windows PowerShell 5.1's `>`. Was a traceback; an
        # unreadable config is exit 4.
        raise ConfigError(f"{p} is not UTF-8 text ({exc}). Re-save it as UTF-8.") from exc
    if data is None:
        return ModelpinConfig()
    if not isinstance(data, dict):
        raise ConfigError(f"{p} must be a YAML mapping (got {type(data).__name__}).")
    # MP-382: `ModelpinConfig(**data)` needs text keys. `[M] 2026-11-30` a key YAML reads as
    # something else -- `on:` (YAML 1.1 reads it as true, and pasting from a workflow file
    # brings it), `1:`, `null:` -- raised an uncaught TypeError and a traceback. It is a config
    # error, exit 4, with the fix named.
    odd = [k for k in data if not isinstance(k, str)]
    if odd:
        shown = "; ".join(_key_as_typed(k) for k in odd[:5])
        more = f"; and {len(odd) - 5} more" if len(odd) > 5 else ""
        noun = "a key" if len(odd) == 1 else f"{len(odd)} keys"
        raise ConfigError(
            f"{p} has {noun} YAML does not read as text: {shown}{more}. Remove it, or quote it "
            '("on":) so YAML reads it as a name.'
        )
    try:
        return ModelpinConfig(**data)
    except ValidationError as exc:
        unknown = [
            str(e["loc"][0])
            for e in exc.errors()
            if e.get("type") == "extra_forbidden" and e["loc"]
        ]
        if unknown:
            raise ConfigError(f"{p}: {_unknown_key_message(unknown)}") from exc
        raise ConfigError(f"{p} has invalid settings: {_settings_errors(exc)}") from exc


#: How many validation errors the message lists before it summarises the rest.
_MAX_ERRORS_SHOWN = 10


def _settings_errors(exc: ValidationError) -> str:
    """The validation errors, one clause each, without rendering the offending input whole.

    MP-334. `[M] 2026-11-26` `str(exc)` reprs every invalid input in full, and YAML aliases let
    a few hundred bytes of config stand for a nested list of a billion items: a 417-byte file
    spent 10.6 s, and each extra alias level about ten times that, building this one message,
    before any check or key preflight ran. A scalar is still quoted (shortened); a container is
    named by its type.
    """
    parts = []
    for err in exc.errors(include_url=False):
        loc = ".".join(str(x) for x in err["loc"]) or "(top level)"
        value = err.get("input")
        if value is None or isinstance(value, (str, int, float, bool)):
            got = repr(value)
            got = got if len(got) <= 60 else got[:57] + "..."
        else:
            got = f"a {type(value).__name__}"
        parts.append(f"{loc}: {err['msg']} (got {got})")
    more = len(parts) - _MAX_ERRORS_SHOWN
    shown = "; ".join(parts[:_MAX_ERRORS_SHOWN])
    return shown + (f"; and {more} more" if more > 0 else "")


def _unknown_key_message(unknown: list[str]) -> str:
    """Name the unknown key and, when it is a near miss, the one that was probably meant.

    MP-198. Until this existed, `ModelpinConfig` was a plain `BaseModel`, so pydantic v2's
    default ``extra="ignore"`` discarded every misspelled key in silence. `[M] 2026-09-06`
    ``provider: [fake]`` + ``run: 1`` -- singular, the most natural slip on this file --
    loaded as ``providers=['openai']``, ``runs=5``: a config written to get a free offline
    check billed the user's own key for **five** paid replays per scenario. The BYO-key
    guardrail (ADR-0008) failing in the direction that spends their money.

    The nearest-match hint is not decoration. Every field here that a user can plausibly
    mistype is a singular/plural pair, so a bare "unknown key 'provider'" makes the reader
    hunt for a difference they cannot see -- the two words look identical at a glance, which
    is exactly why the typo happens.
    """
    known = sorted(ModelpinConfig.model_fields)
    parts = []
    for key in unknown:
        near = difflib.get_close_matches(key, known, n=1, cutoff=0.7)
        parts.append(f"{key!r} (did you mean {near[0]!r}?)" if near else repr(key))
    label = "unknown setting" if len(parts) == 1 else "unknown settings"
    return (
        f"{label} {', '.join(parts)}. Modelpin refuses to guess here rather than silently "
        f"falling back to its defaults -- the default provider is {DEFAULT_PROVIDER!r} at "
        f"{DEFAULT_RUNS} runs, so a discarded key can spend your API key on a run you "
        f"thought was offline. Known settings: {', '.join(known)}."
    )
