"""Modelpin CLI (Typer). Wires the pipeline end-to-end:

    modelpin scan      -> detector
    modelpin init      -> scaffold modelpin.yaml + scenarios/
    modelpin baseline  -> replay current model N times, persist traces
    modelpin check     -> replay a new model, diff vs baseline, print the PR-style report

Replays use the END USER's API key from the environment (BYO-key, spec section 9);
`--provider fake --fixtures <file>` runs the whole flow offline for demos/tests.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shlex
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from collections.abc import Callable, Mapping, Sequence, Set as AbstractSet
from typing import IO, Any, NoReturn, Optional, cast

import typer
from pydantic import ValidationError
from rich.box import ASCII as ASCII_BOX
from rich.console import Console
from rich.table import Column, Table
from rich.text import Text

from modelpin import __version__
import modelpin.watcher as watcher_mod
from modelpin.config import (
    DEFAULT_CONFIG_FILE,
    DEFAULT_PROVIDER,
    DEFAULT_RUNS,
    MAX_RUNS,
    REASONING_EFFORTS,
    ConfigError,
    ModelpinConfig,
    load_config,
)
from modelpin.demo import DEMO_DIRNAME, DEMO_FIXTURES, DEMO_TO, write_demo
from modelpin.detector import (
    DEFAULT_EXTS,
    ENV_TEMPLATE_NAMES,
    MAX_SCAN_BYTES,
    ScanRefusedError,
    scan_repo,
)
from modelpin.diff import (
    MatchMode,
    ALPHA,
    EQUIVALENCE_MODES,
    MIN_REFUSAL_DELTA,
    MIN_SEMANTIC_DELTA,
    MIN_TOOL_ARG_TVD,
    MIN_TOOL_TVD,
    diff_scenario,
)
from modelpin.diff.confirm import confirm_regression
from modelpin.diff.stats import (
    min_achievable_pvalue_distribution,
    min_achievable_pvalue_mean,
)
from modelpin.judge import JudgeTally
from modelpin.models import (
    MATCH_MODES,
    Assertion,
    DiffResult,
    DiffVerdict,
    Model,
    Scenario,
    Trace,
)
from modelpin.providers import ProviderAdapter, ProviderError, get_adapter, provider_help
from modelpin.providers.fake import FakeProvider
from modelpin.providers.openai import (
    MAX_TOOL_TURNS,
    OPENAI_COMPATIBLE_PROVIDERS,
    OpenAIAdapter,
    _is_reasoning_model,
    _tools_need_reasoning_off,
)
from modelpin.replay import replay
from modelpin.report import escape as _rich_escape
from modelpin.report import visible_controls
from modelpin.report import (
    ChannelCensus,
    ReportMeta,
    Shutdown,
    _md_code,
    render_cli,
    render_pr_comment,
    render_report_md,
    to_report_sidecar,
)
from modelpin.report.evidence import Example, pick_examples
from modelpin.report.migration import (
    MIGRATION_REPORT_FILENAME,
    MigrationFacts,
    render_migration_report,
)
from modelpin.report.reasoning import ReasoningDisclosure, reasoning_disclosure
from modelpin.report.suite import (
    compute_suite_hash,
    read_manifest,
    scenario_fingerprint,
    slug,
)
from modelpin.scenarios import _RESERVED_FILES as _RESERVED_IN_DIR
from modelpin.scenarios import _is_scenario_file, _scenario_files
from modelpin.scenarios import (
    ScenarioError,
    load_scenarios,
    scenario_file_paths,
    unrecognised_assertion_keys,
    unrecognised_scenario_keys,
)
from modelpin.scaffold import (
    CREDENTIAL_HINT,
    _same_model,
    has_credentials,
    infer_setup,
    render_config,
    sdk_installed,
)
from modelpin.scenarios.starter import AGENT_STARTER_FILENAME, write_agent_starter
from modelpin.watcher import (
    REGISTRY_SCHEMA,
    Declared,
    RegistryError,
    WatchRow,
    assess,
    load_registry,
    newest_fetch,
    watch_exit_code,
)
from modelpin.storage import (
    STORE_DIRNAME,
    ensure_store,
    BaselineError,
    check_baseline_owner,
    load_baseline,
    load_baseline_fingerprints,
    nonuniform_run_counts,
    degenerate_scenarios,
    save_baseline,
    secret_bearing_scenarios,
    stale_scenarios,
    write_no_follow,
)

#: A behavioral diff compares run *distributions*; fewer than this can't form one.
MIN_RUNS = 2
#: `mp check` exit code when at least one scenario could not be measured at all. Distinct
#: from 1 (a real regression) so a caller can tell "it broke" from "we could not tell", and
#: distinct from 2, which Click already returns for a usage error. See ADR-0018.
EXIT_UNMEASURED = 3
#: Exit code when Modelpin produced NO VERDICT AT ALL: a setup, configuration or environment
#: failure. Everything that reaches `_fail`. See ADR-0035.
#:
#: `[M] 2026-09-06` These used to exit **1**, the code `check --help` documents as "at least one
#: real regression (the CI gate)" and `action.yml:167-181` publishes as
#: `::error::Modelpin detected a behavioral regression`. So a contributor who forgot to add
#: `OPENAI_API_KEY` to repository secrets got a GitHub annotation asserting that their model
#: migration regressed -- with no replay run and no scenario compared. Reproduced:
#: `mp baseline` with no key exported, and `mp check --match nonsense`, both EXIT=1.
#:
#: Distinct from 3 on purpose. Exit 3 is an ABSTENTION from a run that really happened
#: (ADR-0018); this is the absence of a run. Collapsing them would make "not cleared"
#: ambiguous between "we looked and could not tell" and "we never looked".
EXIT_SETUP_FAILED = 4
#: Below this, the permutation test is underpowered — warn but proceed. Derived from the
#: config default so the number a user is warned about and the number they get by default
#: can never disagree; three copies of it drifting apart is exactly what MP-03 was.
RECOMMENDED_RUNS = DEFAULT_RUNS
#: Tool-call trajectory match modes accepted by `--match` (validated at the CLI boundary
#: so an unknown mode fails friendly here rather than deep in the diff engine). Aliased from
#: `models.MATCH_MODES` rather than re-listed: MP-227 gave the same four names a third home
#: (`Scenario.match`), and three hand-maintained copies of one list is exactly the drift MP-03
#: and MP-204 each cost a session to unpick.
VALID_MATCH_MODES = MATCH_MODES


def _text(value: str) -> Text:
    """A rich ``Text`` (never parsed as markup) with control characters shown (MP-330)."""
    return Text(visible_controls(value))


app = typer.Typer(
    help=(
        "Modelpin. Pin the behavior, not the model: check a new LLM model against your app's "
        "recorded behavior before you switch."
    ),
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,  # plain Click help: ASCII-only, never crashes on cp1252
    # MP-328. Never print local variables in a traceback: a frame's locals can hold
    # credentials and prompts. Typer's default for this differs between the versions
    # `typer>=0.12` allows, so it is set here rather than inherited.
    pretty_exceptions_show_locals=False,
)


class _EncodingSafeStdout:
    """``sys.stdout``, resolved at write time, that can never raise ``UnicodeEncodeError``.

    MP-191. The console is not allowed to decide the exit code. `cli.py` documents ``1`` as
    "at least one real regression (the CI gate)" and ``action.yml:167-181`` turns any
    non-zero, non-3 code into ``::error::Modelpin detected a behavioral regression`` -- so an
    id outside the console's codepage used to post a false regression claim on someone's PR
    over a migration that did not regress. `[M] 2026-09-06`, reproduced end to end over
    BYTE-IDENTICAL traces: exit 1, while the report written moments earlier said
    ``**UNCHANGED (1)**``.

    `[M]` PR #73 did not cause this, it UNCOVERED it: before ``utf-8-sig`` the same fixtures
    file died earlier, at *read*. MP-190 fixed text going INTO the engine; this is the same
    class coming OUT of it, and the two are one defect seen from both ends.

    `[M]` The blast radius is also wider than one line. rich clears its buffer *before*
    writing it, so when the write raised, the un-written text stayed queued and re-raised on
    the NEXT print: one unencodable id poisoned every subsequent line, including lines that
    were pure ASCII. Reproduced in `tests/test_console_safety.py` -- an ASCII control failed
    only when it ran after an unencodable print.

    Three properties, in the order they matter:

    1. **It never raises.** Degrade the text, print it, keep the verdict's own exit code.
    2. **It degrades only when it must.** The stream is asked whether it can take the text
       before anything is rewritten, so a modern UTF-8 terminal -- almost every user -- keeps
       ids verbatim. Sanitising unconditionally would mangle output for everyone to protect a
       minority, and is guarded against by a test.
    3. **It resolves ``sys.stdout`` per write** rather than capturing it at import. Typer's
       ``CliRunner`` and pytest's capture both replace the stream after this module loads; a
       captured handle would silently write past them.

    ``backslashreplace``, not ``replace``: ``\\u554f\\u3044`` still identifies WHICH scenario
    regressed, where ``?????`` does not. This is a diagnostic tool -- a degraded id the user
    can look up beats a row of question marks.
    """

    def __getattr__(self, name: str) -> Any:
        # Deliberately not a stored handle: see property 3 above. AttributeError propagates,
        # which is what lets rich's `getattr(file, "rich_proxied_file", file)` fall back.
        return getattr(sys.stdout, name)

    def write(self, text: str) -> int:
        stream = sys.stdout
        encoding = getattr(stream, "encoding", None)
        if encoding:
            try:
                text.encode(encoding)
            except UnicodeEncodeError:
                text = text.encode(encoding, "backslashreplace").decode(encoding, "replace")
        return stream.write(text)

    def flush(self) -> None:
        sys.stdout.flush()


# `cast`, not `# type: ignore`: this IS a deliberate duck-typed proxy, and saying so in
# the type system is more honest than suppressing the complaint. rich only ever calls
# `.write()`, `.flush()` and stream predicates on it, all of which are provided or
# forwarded -- the full `IO[str]` protocol is not implemented and is not needed.
console = Console(file=cast(IO[str], _EncodingSafeStdout()))

# A literal, unlike the agent starter in `scenarios/starter.py`, which is built from a real
# `Scenario` object: this is the file a stranger reads first, so its bytes are hand-laid-out.
#
# A small classifier rather than "say hello". `[M] 2026-09-15` live on Gemini, "Say hello in
# one short sentence." came back as "Hi there!" and "Hello there!" -- and `must_contain` is
# case-sensitive, so the old starter's own assertion failed on most runs of most models. A
# starter whose check is flaky teaches the wrong lesson on the first run. This one asks for a
# constrained answer the assertion can actually hold the model to.
_SAMPLE_SCENARIO_FILENAME = "sentiment.json"
_SAMPLE_SCENARIO = """{
  "id": "sentiment",
  "name": "Classify the sentiment of a customer message",
  "kind": "single",
  "input": {
    "messages": [
      {"role": "system", "content": "Classify the sentiment of the user's message. Answer with exactly one lowercase word: positive, negative, or neutral."},
      {"role": "user", "content": "The new update made the app so much faster, thank you!"}
    ]
  },
  "assertions": {"must_contain": ["positive"], "must_not_contain": ["negative"]}
}
"""

# What `modelpin init` writes when it can see nothing: no model in the code and no credentials
# in the environment. The live scaffold is chosen per repo by `modelpin.scaffold.infer_setup`.
_SAMPLE_CONFIG = render_config(infer_setup([], env={}))


def _fail(message: str) -> NoReturn:
    """Print an error and exit 4 (`EXIT_SETUP_FAILED`, ADR-0035; this line said "exit 1"
    until MP-368). The message is ESCAPED: it is text, never markup.

    MP-161 + MP-170. `[M] 2026-09-02` Unescaped, rich parsed any bracketed run in an error
    message as a style tag, with two distinct failure modes:

        in : pip install 'modelpin[providers]'   ->  out: pip install 'modelpin'
        in : scenario [bold]alpha[/] failed      ->  out: scenario alpha failed

    The first is the worst message in the product to corrupt: it is what a stranger whose
    install lacks the SDK is told to run, so they are handed the command they just ran. The
    second is worse in kind -- no exception, no signal, a plausible message naming something
    that does not exist. Scenario ids have no pattern validator and provider messages are
    remote text, so neither input is ours to trust.

    `[M]` This class was found FIVE times at individual call sites, and four separate
    comments claimed the last one was closed. `_fail_no_scenarios` even escaped its own
    argument and explained why -- the symptom patched one function away from the cause. The
    escape belongs HERE; that local workaround is removed in the same commit, because
    keeping both would double-escape and print a literal backslash at the one careful site.

    `[M]` Checked across all **28** `_fail` call sites (`grep -c "_fail("` reports 29 and
    counts this definition; two more reach it via the `_fail_*` wrappers): none passes
    intentional markup.
    """
    console.print(f"[red]error:[/] {_rich_escape(message)}")
    # ADR-0035. `EXIT_SETUP_FAILED`, not 1: every one of these call sites is a setup,
    # configuration or environment failure -- surveyed, all 28 -- and none is a measurement.
    # Exiting 1 made `action.yml` publish "Modelpin detected a behavioral regression" over a
    # run that never happened.
    raise typer.Exit(code=EXIT_SETUP_FAILED)


def _adapter(provider: str, fixtures: Optional[str]) -> ProviderAdapter:
    try:
        if provider == "fake":
            return FakeProvider.from_fixtures(fixtures) if fixtures else FakeProvider()
        return get_adapter(provider)
    except FileNotFoundError as exc:
        _fail(f"fixtures file not found: {exc}")
    except (json.JSONDecodeError, TypeError, ValidationError) as exc:
        # A malformed fixtures file raised a raw traceback (first-run review, 2026-09-15).
        _fail(
            f"fixtures file {fixtures} is not a JSON array of trace objects "
            f"({type(exc).__name__}). `modelpin init --demo` writes an example traces.json."
        )
    except ValueError as exc:  # unknown provider
        _fail(str(exc))


def _resolve_reasoning_effort(
    flag: Optional[str], cfg: ModelpinConfig, provider: str
) -> Optional[str]:
    """`--reasoning-effort`, else `reasoning_effort:` in modelpin.yaml, else None (MP-153).

    Printed when set, and when the provider will not use it: the setting reaches OpenAI
    reasoning models only, and a check that silently ignored it would measure a configuration
    the user did not ask for while they believed otherwise."""
    if flag is not None and flag not in REASONING_EFFORTS:
        _fail(
            f"--reasoning-effort must be one of {', '.join(REASONING_EFFORTS)} " f"(got {flag!r})."
        )
    effort = flag if flag is not None else cfg.reasoning_effort
    if effort is None:
        return None
    if provider != "openai" and provider not in OPENAI_COMPATIBLE_PROVIDERS:
        console.print(
            f"[yellow]note:[/] reasoning_effort={_rich_escape(effort)} is sent only to OpenAI "
            f"reasoning models (gpt-5.x, gpt-6, o-series); the {_rich_escape(provider)} adapter "
            f"does not send it."
        )
    else:
        console.print(
            f"[dim]reasoning_effort={_rich_escape(effort)}: sent to reasoning models only "
            f"(gpt-5.x, gpt-6, o-series), never to other models.[/]"
        )
    return effort


def _with_reasoning_effort(adapter: ProviderAdapter, effort: Optional[str]) -> ProviderAdapter:
    """Hand the run's `reasoning_effort` to the OpenAI adapter (and the hosts it drives);
    every other adapter has no such setting, which `_resolve_reasoning_effort` already said."""
    if isinstance(adapter, OpenAIAdapter):
        adapter.reasoning_effort = effort
    return adapter


def _unimplemented_msg(provider: str) -> str:
    return (
        f"the {provider!r} adapter isn't implemented yet. Try `--provider fake "
        "--fixtures <file>` to run offline, or pick `--provider openai`."
    )


def _preflight_or_fail(adapter: ProviderAdapter, provider: str) -> None:
    """Fail before any tokens are spent if the provider isn't ready (key/SDK)."""
    try:
        adapter.preflight()
    except ProviderError as exc:
        _fail(str(exc))


def _guard_replay(provider: str, fn):
    """Run a replay step, converting adapter failures into friendly CLI errors."""
    try:
        return fn()
    except NotImplementedError:
        _fail(_unimplemented_msg(provider))
    except ProviderError as exc:
        _fail(str(exc))


def _progress(done: int, total: int, scenario_id: str, provider: str) -> None:
    """One dim line as each scenario starts on a live run.

    `[M] 2026-09-15` a 12-scenario live `baseline` on Gemini printed its plan line and then
    nothing for several minutes: indistinguishable from a hang to someone watching it, and in
    CI a silent step. The offline `fake` provider finishes instantly, so it stays quiet.
    """
    if provider == "fake":
        return
    console.print(f"[dim]  {done}/{total} {_rich_escape(scenario_id)}[/]")


def _replay_plan(
    count: int,
    src_dir: str,
    runs: int,
    provider: str,
    judge_model: Optional[str],
    sides: int = 1,
    ref_runs: Optional[int | Sequence[int]] = None,
) -> str:
    """Describe the size of the run that is ABOUT to happen, for the pre-spend line.

    The `>=` is load-bearing and must not be "tidied" into an exact count: one replay is one
    `adapter.run()`, but an agent scenario's replay drives a tool loop of up to
    `MAX_TOOL_TURNS` completions, so replays FLOOR the paid calls and never cap them.
    ADR-0019 governs this contract, including why `fake` must claim no cost at all.

    `sides` is how many models are replayed LIVE: 1 for `baseline` (which WRITES the store
    via `save_baseline` and has no reference side at all) and for `check` (whose reference
    traces come off disk), and 2 for `report`, which replays `--from` and `--to` both. It
    scales replays and therefore paid calls -- but deliberately NOT the judge axis, because
    `semantic_divergence_flags` scores every run on both sides regardless of where those
    traces came from. [M] MP-70: the same 14-scenario suite queues 70 replays under `check`
    and 140 under `report`. Both disclose `up to 140 judge calls` WHEN the reference side
    holds `runs` traces per scenario; see `ref_runs` below for when `check`'s does not.
    (That ceiling
    is deliberately loose: a real run needs at most 126, because an output identical to the
    modal baseline skips the judge -- `up to` is the honest word for a bound.) Deriving the
    judge count from `replays` would overstate `report`'s judge bill 2x -- the false-claim
    defect ADR-0019 rejects, merely pointed the other way.

    `ref_runs` is the TOTAL number of reference-side runs the judge will score, summed
    over the scenarios being replayed. It exists because `count * runs` is the CANDIDATE
    side's size and only accidentally the reference side's. `check` reads its reference
    traces off disk, and `load_baseline` returns however many runs were RECORDED --
    `--runs` bounds the replay, never the recording -- so a baseline taken at `--runs 20`
    and checked at `--runs 5` scores 20 reference runs, not 5. [M] MP-72: that pairing
    issues 24 judge calls for ONE scenario against a `2 x 1 x 5 = 10` disclosure. Left as
    None the reference side is assumed to be `count * runs`: VACUOUS for `baseline` (the
    judge clause never renders, so the value is unreachable) and EXACT for `report` (both
    sides come from `replay()`, so both are `runs` by construction) -- hence those two
    render byte-identically to before.
    Under-disclosing a paid axis is the same ADR-0019 violation as claiming an exact
    count, merely pointed the other way again.
    """
    replays = count * runs * sides
    plan = f"{count} scenario(s) from {src_dir}"
    if sides > 1:
        plan += f" x {sides} models"
    plan += f" -> {replays} replays"
    if provider == "fake":
        return plan  # canned traces, no network, nothing billed
    plan += f", >={replays} paid calls"
    if judge_model:
        # `[M] 2026-09-07` ADR-0040 changed the question the semantic channel asks. It used to
        # be "is this run equivalent to the ONE modal baseline run", so the bound was simply
        # `reference runs + candidate runs`. It is now "is this run equivalent to ANY baseline
        # run", so each candidate run can cost up to `b` calls and each baseline run up to
        # `b - 1` (leave-one-out). Left at the old formula this line UNDER-disclosed a paid
        # axis by roughly `b`x -- the same ADR-0019 violation as overstating one, pointed the
        # other way. `up to` is doing real work here: both short-circuits (identical text, and
        # stopping at the first equivalence) usually bring the true number far below it.
        # Per scenario: `b` reference runs (what was RECORDED, MP-72) and `runs` candidate
        # runs. Each reference run is compared against the other b-1; each candidate run
        # against all b. The two sides are NOT the same size, and using one for both is the
        # MP-72 defect over again.
        #
        # `[M] 2026-09-07 FP review` The depths must be summed PER SCENARIO, never averaged
        # first. `b*(b-1)` is convex, so Jensen makes an averaged bound an UNDER-statement on
        # any uneven baseline -- a state `nonuniform_run_counts` exists precisely because the
        # store supports. Measured on a first draft of this line: `[5,5,20]` disclosed 420
        # against a true 570 (26% under), `[1,1,30]` disclosed 420 against 1030 (59% under).
        # The pre-ADR-0040 formula was linear in the total and so was exact for any shape;
        # losing that would be the ADR-0019 violation this clause exists to avoid.
        # A SEQUENCE gives the exact bound for any shape, and `check` passes one. An int keeps
        # the legacy meaning -- the TOTAL, assumed evenly spread -- and is exact only when the
        # baseline is uniform, which is why the real call site does not use it.
        if ref_runs is None:
            depths = [runs] * count
        elif isinstance(ref_runs, int):
            depths = [ref_runs // max(count, 1)] * count
        else:
            depths = list(ref_runs)
        judged = sum(b * max(b - 1, 0) + runs * b for b in depths)
        plan += f" + up to {judged} judge calls"
    return plan


class _CountingJudge:
    """A judge that counts its calls and changes nothing else.

    The migration report states how many judge calls a check made. The judge classes keep no
    count, and the diff engine must not change (ADR-0047), so the count is taken here, at the
    one place `check` hands the judge to the engine. Every attribute reads through, including
    ``parallel_safe``, which decides whether the engine judges runs concurrently.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls = 0
        self._lock = threading.Lock()

    def equivalent(self, reference: str, candidate: str, task: Optional[str] = None) -> bool:
        with self._lock:
            self.calls += 1
        return bool(self._inner.equivalent(reference, candidate, task))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _attach_tally(judge: Any) -> Optional[JudgeTally]:
    """Give a live judge a `JudgeTally` (SA-01), on the judge itself, before any wrapping.

    `_CountingJudge` reads attributes through but would keep an attribute SET on it, so the
    tally goes on the inner judge, where `judge._verdict` records each reply.
    """
    if judge is None:
        return None
    tally = JudgeTally()
    judge.tally = tally
    return tally


def _judge_gaps(
    tally: Optional[JudgeTally], results: Sequence[DiffResult]
) -> dict[str, tuple[int, int]]:
    """SA-01: the compared scenarios whose judge replies were read as equivalent unclearly."""
    if tally is None:
        return {}
    compared = {r.scenario_id for r in results}
    return {sid: gap for sid, gap in tally.gaps().items() if sid in compared}


def _write_migration_report(
    results: list[DiffResult],
    *,
    store_dir: str,
    from_model: str,
    to_model: str,
    provider: Optional[str],
    runs: int,
    match_mode: str,
    judge: Any,
    judge_model: Optional[str],
    confirm: bool,
    baseline_counts: Sequence[int],
    candidate_runs: Mapping[str, list[Trace]],
    underpowered: Sequence[str] = (),
    census: Any = None,
    rejected: Sequence[tuple[str, str]] = (),
    skipped: Sequence[str] = (),
    examples: Optional[Mapping[str, tuple[Example, Example]]] = None,
    reasoning: Optional[ReasoningDisclosure] = None,
    dropped: Sequence[str] = (),
    match_overrides: Optional[Mapping[str, str]] = None,
) -> str:
    """Write `migration-report.md` beside `last-report.md`; return the note to print.

    A failure to write it is reported and never changes the exit code, for the reason
    `_publish_report` gives: a report-write failure must not mask a real regression.
    """
    traces = [t for runs_ in candidate_runs.values() for t in runs_]
    facts = MigrationFacts(
        date_iso=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        from_model=from_model,
        to_model=to_model,
        provider=provider,
        runs=runs,
        match_mode=match_mode,
        modelpin_version=__version__,
        judge_model=judge_model if judge is not None else None,
        baseline_runs=sum(baseline_counts),
        candidate_runs=len(traces),
        judge_calls=getattr(judge, "calls", None) if judge is not None else None,
        tokens_in=sum(t.tokens_in for t in traces),
        tokens_out=sum(t.tokens_out for t in traces),
        confirm=confirm,
        baseline_counts=tuple(sorted(set(baseline_counts))),
        reasoning_note=reasoning.note if reasoning is not None else None,
        reasoning_off_for_tools=reasoning.reasoning_off_for_tools if reasoning is not None else (),
        match_overrides=tuple(sorted((match_overrides or {}).items())),
    )
    text = render_migration_report(
        results,
        facts,
        underpowered=underpowered,
        census=census,
        rejected=rejected,
        skipped=skipped,
        examples=examples,
        judge_gaps=_judge_gaps(getattr(judge, "tally", None), results),
        dropped=dropped,
    )
    path = Path(store_dir) / MIGRATION_REPORT_FILENAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_no_follow(path, text)
    except OSError as exc:
        return f"[yellow]note:[/] could not write the migration report: {_rich_escape(str(exc))}"
    return f"[dim]Migration report for a non-engineering reader: {_rich_escape(str(path))}[/]"


def _build_judge(
    provider: str,
    cfg: ModelpinConfig,
    to_model: str | None = None,
    from_model: str | None = None,
):
    """Construct + preflight the semantic LLM-judge if configured. Returns None when no
    judge_model is set or the run is offline (fake), so the diff stays purely structural."""
    if not cfg.judge_model or provider == "fake":
        return None
    try:
        from modelpin.judge import build_judge

        from modelpin.judge import infer_judge_provider

        # The judge is independent of the models being compared, so a cross-vendor check
        # (e.g. google vs openai) can still judge. MP-143: which HOST runs it is resolved
        # explicitly -- `judge_provider:` first, then an unambiguous model-id prefix, then
        # the REPLAY provider as the last resort. That last step is what makes the common
        # zero-config case work for a Groq-only user, who otherwise had no channel that
        # reads meaning at all; it is never a guess between two hosts, and the host is
        # printed below so the choice is visible before any of the user's money is spent.
        host = cfg.judge_provider or infer_judge_provider(cfg.judge_model) or provider
        judge = build_judge(cfg.judge_model, provider=host)
        judge.preflight()
    except (ProviderError, ImportError) as exc:
        _fail(f"semantic judge ({cfg.judge_model!r}): {exc}")
    console.print(
        f"[dim]semantic judge: {_rich_escape(cfg.judge_model)} on {_rich_escape(host)}[/]"
    )
    # MP-196. BOTH sides, not just the candidate. `[M] 2026-09-06` this compared against
    # `to_model` alone, so a judge equal to the BASELINE never triggered it -- and that is
    # precisely the state `mp init` shipped, since the scaffold wrote `models: [gpt-4o-mini]`
    # and `judge_model: gpt-4o-mini`. A brand-new user's first `check` therefore had a judge
    # reading its own output as the reference, silently.
    #
    # The baseline side is not the milder case. A judge grading its own output as the
    # REFERENCE biases toward calling the pair equivalent, which is a false NEGATIVE -- the
    # failure the semantic channel exists to prevent, in the run where the user trusts it most.
    # MP-311: compared as models, not strings, so `gpt-4.1-mini` judging a baseline recorded on
    # `gpt-4.1-mini-2025-04-14` (the same snapshot) is caught too.
    if any(m and _same_model(cfg.judge_model, m) for m in (to_model, from_model)):
        # Not an error -- it can be a deliberate, cheap choice -- but a model judging its own
        # output is not an independent reading of it, and the north-star metric is the FP
        # RATE of what we publish. Say so once, at the point of choosing.
        side = (
            "being checked"
            if to_model and _same_model(cfg.judge_model, to_model)
            else "it is compared against"
        )
        console.print(
            f"[yellow]note:[/] the judge model is the model {side}, so the semantic "
            "channel is not an independent reading. Prefer a different judge model."
        )
    return judge


def _first_non_directory(path: Path) -> Optional[Path]:
    """`path` or its nearest ancestor that exists and is not a directory, or None (MP-391)."""
    for p in (path, *path.parents):
        if p.exists() and not p.is_dir():
            return p
    return None


def _refuse_a_yml_config(default: Path, *, can_pass_config: bool = True) -> None:
    """MP-383: a `modelpin.yml` beside a missing `modelpin.yaml` is the user's config, misnamed.

    `[M] 2026-11-30` it was ignored without a word: `load_config` returned the defaults for the
    missing `.yaml`, so a demo config renamed to `.yml` (`providers: [fake]`) planned a run on
    `openai` with ">=20 paid calls", and `init` wrote a second config beside it. The detector
    already treats `modelpin.yml` as Modelpin's own file. Refused, with the rename, rather than
    read: one name means one file a reader can find.
    """
    if default.name != DEFAULT_CONFIG_FILE or default.exists():
        return
    yml = default.with_name(f"{Path(DEFAULT_CONFIG_FILE).stem}.yml")
    if yml.is_file():
        # `init` has no --config, so its remedy is the rename alone (first-run review).
        remedy = (
            f"rename it to {default.name}, or pass --config {yml}. Nothing was run."
            if can_pass_config
            else f"rename it to {default.name}, then run `modelpin init` again. Nothing was "
            "written."
        )
        _fail(f"found {yml} but Modelpin reads {default.name}: {remedy}")


def _load_config_or_fail(config_path: str) -> ModelpinConfig:
    # A `--config` the user typed that does not exist is a typo, not a fresh repo. `[M]`
    # first-run audit 2026-09-15: `baseline --config typo-config.yaml` beside a valid
    # modelpin.yaml loaded the defaults and blamed a `models:` key that was already set.
    # Before the not-found check, so `--config ./modelpin.yaml` beside a `.yml` gets the
    # rename too, not a bare "not found" (first-run review).
    _refuse_a_yml_config(Path(config_path))
    if config_path != DEFAULT_CONFIG_FILE and not Path(config_path).exists():
        _fail(f"config file not found: {config_path}")
    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        _fail(str(exc))
    if "regression_threshold" in cfg.model_fields_set:
        # Accepted so existing configs keep loading, but nothing reads it: the decision rule
        # is fixed (docs/how-it-works.md). Silently accepting a tuning knob that does nothing
        # is the defect MP-142 removed for assertion fields (first-run review, 2026-09-15).
        console.print(
            "[yellow]note:[/] `regression_threshold` in modelpin.yaml has no effect and can be "
            "removed; the decision rule is fixed (see docs/how-it-works.md)."
        )
    return cfg


#: How the directory we searched was chosen — quoted back to the user, because
#: "no scenarios in 'examples/scenarios'" never said *who* asked for that path.
_SOURCE_LABEL = {
    "flag": "from --scenarios-dir",
    "config": "from scenarios_dir: in modelpin.yaml",
    "default": "the built-in default",
    "suite": "from --suite-dir",
}
_REPO_URL = "https://github.com/samarthputhraya/modelpin"


def _dir_state(p: Path) -> str:
    """Which of the states that `load_scenarios()` collapses into `[]` are we actually in?"""
    if not p.exists():
        return "that directory does not exist"
    if not p.is_dir():
        return "that path is a file, not a directory"
    # MP-371: every level, as the loader reads (MP-199). One level used to tell a folder that
    # held only `.drafts/*.json` that it "contains no .json files".
    jsons = _scenario_files(p)
    if not jsons:
        return "it exists but contains no .json files"
    if all(f.name in _RESERVED_IN_DIR and f.parent == p for f in jsons):
        names = ", ".join(f.name for f in jsons)
        return f"it contains only reserved files ({names}) and no scenario files"
    if not any(_is_scenario_file(f, p) for f in jsons):
        shown = [f.relative_to(p).as_posix() for f in jsons[:3]]
        more = f", and {len(jsons) - 3} more" if len(jsons) > 3 else ""
        from modelpin.scenarios.draft import DRAFTS_DIRNAME

        # The skip rules in docs/writing-scenarios.md's own words; the draft remedy only when a
        # skipped file is a draft (claims review: it printed for a `results/` file too).
        state = (
            f"its .json files are all skipped ({', '.join(shown)}{more}): Modelpin does not "
            "read manifest.json, roles.json or labels.json, or anything inside a hidden "
            "folder such as .drafts/ or a folder named results"
        )
        if any(DRAFTS_DIRNAME in f.relative_to(p).parts[:-1] for f in jsons):
            state += ". To use a draft, move it from .drafts/ into this folder"
        return state
    return "no .json file there loaded as a scenario"


def _init_target(config_path: str) -> Optional[Path]:
    """The scenarios dir `modelpin init` would actually create here, or None if unknowable."""
    try:
        sub = load_config(config_path).scenarios_dir if Path(config_path).exists() else "scenarios"
    except ConfigError:
        return None
    return (Path.cwd() / sub).resolve()


def _demo_hint(resolved: Path) -> str:
    """A generated demo sitting right next to the user is almost always what they meant.

    Without this, forgetting `cd modelpin-demo` sends a deliberately key-less user down the
    `modelpin init` path, which scaffolds a REAL provider config -- and the next command then
    demands a billed OPENAI_API_KEY, contradicting the "no API key" promise they just read.
    """
    for base in (Path.cwd(), resolved.parent):
        candidate = base / DEMO_DIRNAME
        if (candidate / DEMO_FIXTURES).is_file():
            return f"There is an offline demo right here: `cd {DEMO_DIRNAME}` first, then re-run. "
    return ""


def _scenarios_remedy(resolved: Path, source: str, config_path: str) -> str:
    """Advice that is TRUE in this state. `modelpin init` is only named when it would create
    exactly this path — otherwise the user follows it, succeeds, retries, and loops."""
    if source == "suite":
        return (
            "`modelpin init` does not create suite directories. The open public suite ships in "
            f"the repo, not in the wheel: clone {_REPO_URL} and pass "
            "--suite-dir <checkout>/examples/report-suite."
        )
    if resolved == _init_target(config_path):
        return _demo_hint(resolved) + (
            "Run `modelpin init` to scaffold it with a starter scenario, or "
            "`modelpin init --demo` "
            "for a runnable offline demo."
        )
    if source == "flag":
        return (
            "`modelpin init` will NOT create this path. Either add scenario *.json files there, "
            "or drop --scenarios-dir to use the directory from modelpin.yaml."
        )
    return (
        "`modelpin init` scaffolds the directory named by scenarios_dir: in modelpin.yaml, "
        "is not this path. Either add scenario *.json files here, or fix scenarios_dir:."
    )


def _fail_no_scenarios(raw: str, source: str, config_path: str) -> NoReturn:
    resolved = Path(raw).resolve()
    # No local escape: `_fail` escapes its whole message now (MP-161/MP-170). Escaping here
    # too would print a literal backslash before the bracket -- making the one call site
    # that had been careful the only one that looks broken.
    _fail(
        f"no scenarios found in {resolved} ({_SOURCE_LABEL[source]}) -\n"
        f"       {_dir_state(Path(raw))}.\n"
        f"       {_scenarios_remedy(resolved, source, config_path)}"
    )


def _load_scenarios_or_fail(
    scenarios_dir: str, *, source: str, config_path: str = "modelpin.yaml"
) -> list[Scenario]:
    try:
        scenarios = load_scenarios(scenarios_dir)
    except ScenarioError as exc:
        _fail(str(exc))
    if not scenarios:
        _fail_no_scenarios(scenarios_dir, source, config_path)
    _warn_unrecognised_assertions(scenarios_dir)
    _warn_unrecognised_scenario_keys(scenarios_dir)
    return scenarios


#: Keys the replay layer reads from a scenario's `input` (`replay/`, `providers/`), so a
#: top-level one is almost certainly a misplaced copy. Used only to word the advice below.
_INPUT_KEYS = ("messages", "tools", "tool_results")


def _warn_unrecognised_scenario_keys(scenarios_dir: str) -> None:
    """MP-358: say once, per run, that a scenario file carries a top-level key nothing reads.

    A note, not an error, for `_warn_unrecognised_assertions`'s reason: refusing to run over
    an unknown key would turn an older or hand-annotated file into a hard failure.
    """
    found = unrecognised_scenario_keys(scenarios_dir)
    if not found:
        return
    console.print(
        f"[yellow]note:[/] {len(found)} top-level key(s) in your scenario files are not "
        "scenario fields, so they are ignored:"
    )
    fields = list(Scenario.model_fields)
    # One line per key, naming the scenarios that carry IT: with several keys across several
    # files, a single id list would leave the user opening files to see which is where.
    for key in sorted(found):
        where = ", ".join(_rich_escape(sid) for sid in sorted(found[key]))
        if key in _INPUT_KEYS:
            hint = ": this belongs under `input`"
        elif near := difflib.get_close_matches(key, fields, n=1, cutoff=0.6):
            hint = f": did you mean `{near[0]}`?"
        else:
            hint = ""
        console.print(f"  `{_rich_escape(key)}` ({where}){hint}")
    console.print(f"[dim]  a scenario reads {' / '.join(f'`{f}`' for f in fields)}.[/]")


#: The assertion fields this version actually CHECKS, quoted back to the user when their file
#: declares something else. Read off the model so the message cannot drift from the code --
#: three hand-maintained copies of one list is the MP-03 shape, and MP-128 hit it again.
def _live_assertion_fields() -> str:
    return " / ".join(f"`{f}`" for f in Assertion.model_fields)


#: Keys MP-147 deleted, each with the remedy that is actually true for IT. Kept separate from
#: the generic "this version checks ..." line because that line is correct advice for a TYPO
#: and misleading for these two: neither has a `must_contain` equivalent.
_REMOVED_ASSERTION_KEYS: dict[str, str] = {
    "expected_tool_calls": (
        "removed in suite v3. The tool-TRAJECTORY channel already measures which tools a "
        "scenario calls, distributionally over N runs -- it always did the work this field "
        "appeared to. Delete the field; you lose nothing."
    ),
    "output_schema": (
        "removed in suite v3. No version ever checked it. For a structural claim about the "
        "output, assert a marker with `must_contain` / `must_not_contain`, or delete it."
    ),
}


def _warn_unrecognised_assertions(scenarios_dir: str) -> None:
    """Say once, per run, that a declared assertion key is not one this version checks.

    MP-142's defect was the word SILENTLY -- "a model field that silently does nothing is the
    same class of defect as a green tick over an unmeasured run". MP-147 then deleted the two
    dead fields (`expected_tool_calls`, `output_schema`), which alone would have made this
    WORSE for anyone with existing scenario files: pydantic ignores unknown keys, so their
    assertion would have gone from documented-but-inert to invisible. So the advisory moved
    with the fields -- it now reads the raw JSON rather than the parsed model, and therefore
    also catches a typo (`must_containn`) that no version has ever checked.

    A warning, not an error: refusing to run over an unknown key would turn a stale scenario
    file into a hard failure on upgrade, which is a worse trade than an honest note.
    """
    found = unrecognised_assertion_keys(scenarios_dir)
    if not found:
        return
    # `_rich_escape` for the same reason the ids below it are escaped: these keys are read
    # out of the user's own scenario JSON, so they are text, not markup. Escaping one and not
    # the other on the same printed line is the inconsistency that hides the next defect.
    keys = ", ".join(f"`{_rich_escape(str(k))}`" for k in sorted(found))
    ids = sorted({sid for sids in found.values() for sid in sids})
    console.print(
        f"[yellow]note:[/] {len(ids)} scenario(s) declare {keys} under `assertions`, which "
        f"this version does not check -- no verdict, no exit code, and no coverage is derived "
        f"from them ({', '.join(_rich_escape(i) for i in ids)})."
    )
    # A key MP-147 REMOVED needs its own remedy. `[M]` first-run review, 2026-08-31: the
    # generic line below is right for a typo and WRONG for `expected_tool_calls` -- there is
    # no text assertion that expresses "expect this tool call", so a user reading it either
    # guesses the field is safe to delete or wastes time shoehorning a tool check into
    # `must_contain`. Say what actually does the job instead.
    for key in sorted(k for k in found if k in _REMOVED_ASSERTION_KEYS):
        console.print(f"[dim]  `{key}`: {_REMOVED_ASSERTION_KEYS[key]}[/]")
    if any(k not in _REMOVED_ASSERTION_KEYS for k in found):
        console.print(f"[dim]  this version checks {_live_assertion_fields()}.[/]")


def _scenarios_source(scenarios_dir: Optional[str], config_path: str) -> str:
    """Where the scenarios directory came from, for the error message to quote back."""
    if scenarios_dir:
        return "flag"
    return "config" if Path(config_path).exists() else "default"


def _resolve_provider(provider: Optional[str], cfg: ModelpinConfig) -> str:
    # MP-390: one canonical spelling. `get_adapter` already lower-cased the name but `_adapter`
    # compared `== "fake"` as typed, so `--provider Fake` dropped `--fixtures`, planned paid
    # calls, then failed saying no fixtures were supplied.
    name = provider or (cfg.providers[0] if cfg.providers else DEFAULT_PROVIDER)
    return name.strip().lower()


def _unknown_provider(provider: str, *, from_config: Optional[str] = None) -> Optional[str]:
    """The error for a provider name no adapter serves, or None. By name only (MP-156).

    The same names, compared the same way (lower-cased), as `get_adapter`, which raises this
    message when it is finally asked to build the adapter; `test_provider_name_check.py` keeps
    the two in step. Checking the name costs nothing, so the commands do it before reading
    any file. `[M] 2026-11-27` Checked only at adapter time, `--provider mistral` in an empty
    directory reported "no scenarios found ... run `modelpin init`" instead: the user
    scaffolded and recorded before learning the name was never valid.

    ``from_config`` names the config file when the name came from its `providers:` list
    rather than `--provider`, so a user who never typed the name knows where it is.
    """
    from modelpin.providers import LIVE_PROVIDERS

    known = {"fake", *LIVE_PROVIDERS, *OPENAI_COMPATIBLE_PROVIDERS}
    if provider.lower() in known:
        return None
    where = f" (from `providers:` in {from_config})" if from_config else ""
    return f"Unknown provider: {provider}{where}. Valid: {provider_help()}"


def _provider_source(provider: Optional[str], config_path: str) -> Optional[str]:
    """For `_unknown_provider`: the config file, when `--provider` was not given."""
    return None if provider else config_path


def _resolve_runs(
    runs: Optional[int],
    cfg: ModelpinConfig,
    *,
    mode: str = "strict",
    baseline_sizes: Sequence[int] | None = None,
) -> int:
    n = cfg.runs if runs is None else runs  # an explicit --runs 0 must hit the floor, not coerce
    if n < MIN_RUNS:
        _fail(
            f"--runs must be >= {MIN_RUNS}: the diff compares run *distributions*, and "
            f"a single run can't form one (got {n})."
        )
    if n > MAX_RUNS:
        # MP-334. Checked before anything is priced or planned: see `MAX_RUNS`.
        _fail(
            f"--runs must be <= {MAX_RUNS} (got {n}): every run is a paid call on your key, "
            f"and {MAX_RUNS} runs per scenario already detect far smaller changes than the "
            f"default {DEFAULT_RUNS}."
        )
    # ADR-0019 discloses the run SIZE before a command spends. A size that cannot reach
    # ALPHA is the same disclosure one level up: the user is about to pay for a run that is
    # structurally incapable of reporting a regression, and "less power" does not say that.
    # [M] MP-55: the shipped demo at `--runs 2` printed `OK 4 scenario(s) unchanged`, exit 0,
    # and wrote "looks safe to adopt" -- where the SAME fixtures at `--runs 5` find two
    # regressions and a minor.
    #
    # Priced on BOTH sides and on the MODE, or the warning becomes the very defect it exists
    # to prevent. [M] Pricing it on the candidate alone asserted "this run cannot report a
    # regression" over `baseline --runs 5` + `check --runs 2` -- an invocation that then
    # reported two regressions and exited 1, because the real 5v2 floor is 0.047619, below
    # ALPHA. [M] And the distribution floor only gates the tool/argument signals under the
    # EQUIVALENCE modes; the directional ones route through the mean statistic
    # (`diff/__init__.py`), so warning about them under `--match subset` was simply false --
    # reproduced firing a `subset` tool-call regression in the same invocation as the warning
    # that said it could not.
    #
    # MP-124: priced on the DEEPEST replayed baseline, because each warning below is a claim
    # about the whole run ("This run cannot report a regression"), and the floor falls as the
    # baseline deepens, so it is true of every scenario only when it is true of the deepest.
    # [M] Priced on `min()`, a 1-run entry printed it over a run that then reported two
    # regressions. A run whose scenarios differ in depth gets the uniformity warning instead.
    nb = max(baseline_sizes) if baseline_sizes else n
    floor = min_achievable_pvalue_mean(nb, n)
    if floor > ALPHA:
        console.print(
            f"[bold yellow]warning:[/] at {nb} vs {n} runs/side the exact permutation test "
            f"cannot return a p-value below {floor:.3f}, so NO signal can reach p <= {ALPHA}. "
            f"[bold]This run cannot report a regression[/], whatever the models do. "
            f"Use --runs {RECOMMENDED_RUNS}."
        )
    elif mode in EQUIVALENCE_MODES and min_achievable_pvalue_distribution(nb, n) > ALPHA:
        dist_floor = min_achievable_pvalue_distribution(nb, n)
        console.print(
            f"[yellow]warning:[/] at {nb} vs {n} runs/side the tool-call and argument signals "
            f"cannot reach p <= {ALPHA} under `{mode}` (their floor is {dist_floor:.3f}). The "
            f"one-sided signals — refusal, format drift and the semantic judge — reach "
            f"{floor:.3f}. Use --runs {RECOMMENDED_RUNS}."
        )
    elif n < RECOMMENDED_RUNS:
        console.print(
            f"[yellow]warning:[/] only {n} runs/scenario; {RECOMMENDED_RUNS}+ gives the "
            "statistical diff real power and a lower false-positive rate."
        )
    return n


def _cannot_reach_alpha(nb: int, nc: int, mode: str) -> bool:
    """True when NO signal could have reached ``p <= ALPHA`` at these run counts (MP-55).

    Shared by ``check`` and ``report`` (MP-140) so one rule produces the disclosure on
    every surface. ``check`` reads ``nb`` off the STORED baseline, which can hold a
    different depth than ``--runs`` gives the candidate; ``report`` replays both sides
    itself, so ``nb == nc``.

    Priced on both sides and on the MODE. `[M]` The narrower trap is a MORE confident false
    clearance than the blunt one: at 3v3 `strict` the demo's ``refund_request`` -- whose
    only change is the tool-call trajectory -- rendered "no behavioral change" and "looks
    safe to adopt", while N=4 on identical fixtures reports a regression. The equivalence
    modes route the tool and argument signals through the two-sided test, whose floor is
    higher; the directional signals do not, so applying it under `subset`/`superset` would
    assert blindness about signals that can and do fire.
    """
    if min_achievable_pvalue_mean(nb, nc) > ALPHA:
        return True  # no signal at all could have fired
    return mode in EQUIVALENCE_MODES and min_achievable_pvalue_distribution(nb, nc) > ALPHA


def _exercised_tools(*sides: Sequence[Trace]) -> bool:
    """Did a tool actually get CALLED, on any run of any side?

    MP-159. This is the question the tool channel's liveness turns on, and
    ``Trace.tool_calls`` (`models.py`) is the only thing that can answer it. `[M]` The
    diff signal cannot: ``DiffSignals.tool_call_match`` reads **1.00** -- a perfect match --
    between two sides that each called zero tools, so a signal-based proxy would report the
    channel live in exactly the case it is dead.
    """
    return any(t.tool_calls for side in sides for t in side)


def _publish_report(
    markdown: str,
    store_dir: str,
    from_model: str,
    to: str,
    candidate_traces: Optional[Mapping[str, list[Trace]]] = None,
    results: Sequence[DiffResult] = (),
    exit_code: Optional[int] = None,
) -> list[str]:
    """Write `last-report.md` and its durable archive copy; RETURN the notes to print.

    MP-160 extracted this because the zero-comparison exit paths did not write one. `[M]`
    A run whose scenarios are all un-baselined exits EXIT_UNMEASURED, and it used to leave
    the PREVIOUS run's `last-report.md` untouched -- which `action.yml` posts whenever it
    exists, independent of the exit code. CI published a stale verdict under a failing run.

    It returns its console notes rather than printing them so the CALLER can write the
    artifact first and print afterwards. `[M] 2026-09-01` that ordering is load-bearing: the
    console summary can raise `UnicodeEncodeError` on a cp1252 terminal, and while it printed
    first a crash there cost the artifact entirely.

    MP-150's write order is preserved: the stable path CI reads is written FIRST and the
    archive second, so if only one write can succeed it is the one CI reads.
    """
    notes: list[str] = []
    report_path = Path(store_dir) / "last-report.md"
    try:
        ensure_store(report_path.parent)
        write_no_follow(report_path, markdown)
        notes.append(
            f"[dim]PR-style Markdown report written to {_rich_escape(str(report_path))}[/]"
        )
    except OSError as exc:
        notes.append(
            f"[yellow]warning:[/] could not write report to "
            f"{_rich_escape(str(report_path))}: {_rich_escape(str(exc))}"
        )
        return notes
    try:
        archived = _archive_path(Path(store_dir), from_model, to)
        write_no_follow(archived, markdown)
        notes.append(f"[dim]archived for citation: {_rich_escape(str(archived))}[/]")
    except OSError as exc:
        notes.append(f"[yellow]warning:[/] could not archive the report: {_rich_escape(str(exc))}")
        return notes
    if candidate_traces or results:
        # The machine-readable record of this run, beside its report: every verdict (the
        # `DiffResult`s) and every candidate run recorded. A verdict line and one example per
        # side say WHAT changed; the full runs are what a reviewer needs to decide whether it
        # matters, and scripts need the verdicts without parsing Markdown. Until now both were
        # discarded when the process exited. Prompts are excluded, as in a baseline
        # (ADR-0043); the store's .gitignore keeps the file out of commits.
        record_path = archived.with_suffix(".json")
        payload = {
            "modelpin_version": __version__,
            "from_model": from_model,
            "to_model": to,
            "exit_code": exit_code,
            "results": [r.model_dump(mode="json") for r in results],
            "candidate_runs": {
                sid: [t.model_dump(mode="json", exclude={"messages"}) for t in runs]
                for sid, runs in (candidate_traces or {}).items()
            },
        }
        try:
            write_no_follow(record_path, json.dumps(payload, indent=2))
            notes.append(f"[dim]verdicts and candidate runs: {_rich_escape(str(record_path))}[/]")
        except OSError as exc:
            notes.append(
                f"[yellow]warning:[/] could not save the run record: {_rich_escape(str(exc))}"
            )
    return notes


def _channel_census(
    scenarios: Sequence[Scenario],
    judge: object | None,
    prov: str,
    *,
    tool_active: AbstractSet[str],
) -> ChannelCensus:
    """MP-138's census, read off the scenarios that were actually COMPARED (MP-140).

    Shared by ``check`` and ``report``. The judge half is read off the config; the TOOL half
    is read off the RECORDED TRACES, carried in by ``tool_active`` -- the ids whose runs
    actually called a tool.

    MP-159 replaced a declaration read with that trace read, for the reason this module
    already applies to refusal one screen below. `[M] 2026-08-31`, reproduced end to end on
    byte-identical fixtures: a scenario declaring one `tools` entry that NO run on either
    side ever called flipped `could not measure ... NOT cleared on content` into
    `no behavioral change ... looks safe to adopt` -- over a baseline of *"FRAUD DETECTED:
    block this transaction"* against a candidate of *"Looks fine, approve it. asdf qwerty
    zzzz garbage."* A declared tool that nothing calls sits in exactly the position
    ``hard_content_channels`` already excludes refusal for: it can only fire if the
    candidate STARTS calling tools, so a confident wrong answer never touches it. Counting
    it restored the false comfort this census exists to remove -- and the disclosure's own
    printed remedy, *"add `tools`"*, was what bought the green.

    ``tool_active`` is keyword-only with NO default on purpose. A caller that cannot supply
    traces must be made to say so at the call site: defaulting to "none exercised" would be
    safe in DIRECTION but would put a false sentence -- "no run called a tool" -- inside the
    disclosure that exists to be honest, which is the same defect one surface over.

    `[M]` The judge reason is computed HERE from the provider rather than inferred from
    ``judge is None`` downstream: the offline `fake` provider disables the judge regardless
    of config (``_build_judge``), so inferring "no judge_model configured" would put a false
    statement inside the disclosure that exists to be honest.
    """
    judge_enabled = judge is not None

    # MP-141. A scenario's OWN content coverage: the judge is suite-wide (one config key),
    # but a tool call happens per scenario, so with the judge off a scenario whose runs
    # called nothing has no CI-failing channel that reads content -- whatever its neighbours
    # did. MP-159 is the second half of that sentence: the trace must show a CALL, not just
    # the suite a declaration.
    #
    # BOTH halves are required, and the conjunction is the whole point of the shape. `[M]`
    # FP review BLOCKED the first cut, which tested `s.id in tool_active` alone: a scenario
    # with NO `tools` key whose traces nevertheless carry `tool_calls` went from HEAD's
    # "NOT cleared on content" to "looks safe to adopt" over the same content inversion --
    # MP-159's own defect, arriving through the other door in the same commit. That state is
    # not reachable from a live replay (both live adapters gate the request `tools` on
    # `scenario.input["tools"]`), but it is reachable from a hand-edited `traces.json` --
    # which `README.md` explicitly invites -- and from a baseline recorded before the `tools`
    # key was removed, since the store round-trips `tool_calls` faithfully.
    #
    # Requiring both makes the new blind set a SUPERSET of the old one for every input, so
    # this change can only ever withhold a clearance HEAD granted, never grant one HEAD
    # withheld. That monotonicity is the property that makes it safe to ship without new
    # calibration, and it is the same one MP-141 claimed for itself.
    def _tool_live(s: Scenario) -> bool:
        return bool(s.input.get("tools")) and s.id in tool_active

    blind = () if judge_enabled else tuple(s.id for s in scenarios if not _tool_live(s))
    return ChannelCensus(
        tools_exercised=any(_tool_live(s) for s in scenarios),
        # MP-159. The scenarios that ASKED for the tool channel and did not get it. Only the
        # remedy wording reads this, and that is the point: telling a user to "add `tools`"
        # when they already have is not merely useless, it is the advice that bought the
        # false clearance in the first place.
        declared_unused_tools=tuple(
            s.id for s in scenarios if s.input.get("tools") and s.id not in tool_active
        ),
        # MP-194. The mirror: runs that CALLED a tool the scenario never declared. Read only
        # by the disclosure wording, and only to stop it saying "called no tool" about a
        # scenario whose traces show a call -- the clearance itself is unchanged.
        undeclared_tool_calls=tuple(
            s.id for s in scenarios if not s.input.get("tools") and s.id in tool_active
        ),
        # MP-141. Read the fields the ENGINE reads, not the presence of an `Assertion`
        # object. `[M]` `diff/__init__.py` consults only `must_contain` / `must_not_contain`
        # (`structural.py::violates_text_assertions`). MP-147 deleted the two fields that
        # were read by nothing, so today an `Assertion` with neither live field set is an
        # EMPTY one -- which is still not coverage, and this check is still what says so.
        # `[M]` The shipped demo relied on the difference: `angry_customer` once carried an
        # `Assertion` whose only field was dead, and the old test counted it as armed in the
        # suite a brand-new user runs first.
        assertions_declared=any(
            s.assertions is not None
            and (s.assertions.must_contain or s.assertions.must_not_contain)
            for s in scenarios
        ),
        judge_enabled=judge_enabled,
        judge_off_reason=(
            "disabled on the offline `fake` provider"
            if prov == "fake"
            else "no `judge_model` configured"
        ),
        blind_scenarios=blind,
        compared=len(scenarios),
    )


def _resolve_match_mode(mode: str) -> str:
    if mode not in VALID_MATCH_MODES:
        _fail(f"--match must be one of {', '.join(VALID_MATCH_MODES)} (got {mode!r}).")
    return mode


def _effective_match(scenario: Scenario, mode: str) -> MatchMode:
    """The match mode this ONE scenario is diffed under (MP-227).

    A scenario that declares nothing gets the run's global `--match`, which is how every
    scenario written before MP-227 behaves. A scenario that declares `match` overrides it,
    because the relation is a property of the scenario's own prompt: `[M]` a prompt that says
    of a tool *"use it when it would be useful"* is stating a SUBSET relation, and under
    `strict` the model exercising that discretion publishes `regression` @ 0.952 and a red
    build on a same-model null (MP-220). `[M]` The inverse global fix does not work -- making
    `subset` the default exposes only 3 of the 10 detection rows -- so the declaration has to
    be per scenario.

    The scenario's value is already one of `VALID_MATCH_MODES`: `Scenario.match` is typed
    `Literal`, so an unknown mode is refused by `load_scenarios` with the offending file named,
    before anything is replayed or spent.
    """
    # `mode` reaches here only through `_resolve_match_mode`, which `_fail`s on anything
    # outside `VALID_MATCH_MODES`, and `scenario.match` is typed `Literal` -- so the cast
    # narrows what is already true and cannot mask a bad value.
    return cast(MatchMode, scenario.match or mode)


def _match_override_note(scenarios: list[Scenario], mode: str) -> str:
    """A one-line disclosure of every scenario that is NOT being diffed under `--match`.

    Printed beside the run header rather than left implicit. `[M]` The header line already
    prints `match=<mode>`, and with per-scenario overrides live that line alone would be a
    false statement about part of the run -- the same class of defect as a published verdict
    that does not say what produced it. Empty string when nothing overrides, so the ordinary
    run gains no noise.
    """
    overrides = sorted(
        {s.match for s in scenarios if s.match is not None and s.match != mode}  # type: ignore[misc]
    )
    if not overrides:
        return ""
    per_mode = [
        f"{m}: {', '.join(sorted(s.id for s in scenarios if _effective_match(s, mode) == m))}"
        for m in overrides
    ]
    return "scenario `match` overrides -- " + "; ".join(per_mode)


@app.command()
def version() -> None:
    """Print the Modelpin version."""
    console.print(f"modelpin {__version__}")


@app.command()
def scan(path: str = typer.Argument(".", help="Repo root, or a single file, to scan.")) -> None:
    """Detect which AI models this repo depends on, and where."""
    skipped: list[str] = []
    scanned: list[str] = []
    try:
        hits = scan_repo(path, skipped=skipped, scanned=scanned)
    except FileNotFoundError:
        # `[M] 2026-09-15` A missing path walked nothing and printed "No model identifiers
        # found.", exit 0 -- a typo read exactly like a clean repo.
        _fail(f"path not found: {path}")
    except ScanRefusedError as exc:
        _fail(str(exc))
    if not hits:
        # Say how much was read, so "found nothing" cannot be mistaken for "read nothing".
        n = len(scanned)
        console.print(f"No model identifiers found in {n} file{'' if n == 1 else 's'} scanned.")
        if not n:
            exts = " ".join(sorted(DEFAULT_EXTS | ENV_TEMPLATE_NAMES))
            console.print(f"[dim]scan reads these file types: {exts}[/]")
        _print_scan_skips(skipped)
        return

    # `[M] 2026-09-09` MP-236. The detector labels every hit `code` (a wired-up call or an
    # active config value) or `comment` (a code comment, or documentation prose). Pooling the
    # two was the audit's finding: the headline count is the first number a stranger reads and
    # it must mean models this repo CALLS. A mention is still worth showing -- `# TODO:
    # evaluate gpt-5.5` is a real intention, and hiding it would be the blind half of the same
    # defect -- so it is listed and counted separately rather than deleted or merged.
    called = [h for h in hits if h.get("context", "code") == "code"]
    mentioned = [h for h in hits if h.get("context", "code") != "code"]

    def _rows(rows: list[dict], title: str) -> Table:
        table = Table("model", "file", "line", title=title, box=ASCII_BOX)
        for h in sorted(rows, key=lambda x: (x["model"], x["file"], x["line"])):
            # `_text(...)`, not raw strings: a rich Table parses cell content as MARKUP, and
            # these cells are paths discovered in someone else's repo. `[M] 2026-09-02` a
            # folder named `src [experimental]` rendered as `src ` -- `scan` reporting a file
            # path that does not exist, on one of the first commands a stranger runs. A
            # Next.js repo, whose route folders are literally `[slug]`, would have every such
            # row corrupted. `Text` is used rather than `_rich_escape` because it cannot be
            # re-parsed downstream.
            table.add_row(_text(h["model"]), _text(h["file"]), _text(str(h["line"])))
        return table

    if called:
        console.print(_rows(called, "Models this repo depends on"))
        console.print(f"[dim]{len({h['model'] for h in called})} distinct model(s) called.[/]")
    else:
        console.print("No model identifiers found in code or configuration.")

    if mentioned:
        only = {h["model"] for h in mentioned} - {h["model"] for h in called}
        console.print(_rows(mentioned, "Also mentioned (comments and docs -- not counted above)"))
        console.print(
            f"[dim]{len(only)} of these appear only in prose. A mention is not a dependency; "
            "read them before treating any as one.[/]"
        )
    _print_scan_skips(skipped)


def _print_scan_skips(skipped: list[str]) -> None:
    """Say which files `scan` did NOT read, and why.

    MP-242. A file over ``MAX_SCAN_BYTES`` is skipped rather than read, and that must be
    visible: a scan that quietly looked past a file would be claiming coverage it did not
    have -- and "No model identifiers found" is exactly the moment a skipped file matters.
    """
    if not skipped:
        return
    mb = MAX_SCAN_BYTES // (1024 * 1024)
    shown = ", ".join(_rich_escape(p) for p in skipped[:5])
    rest = f", and {len(skipped) - 5} more" if len(skipped) > 5 else ""
    console.print(
        f"[yellow]note:[/] {len(skipped)} file(s) over {mb} MB were not scanned: "
        f"{shown}{rest}. A model id inside them would not be listed above."
    )


def _watch_is_chat(row: WatchRow) -> bool:
    """Modelpin compares chat behaviour; an image or audio model gets no check suggested."""
    return row.model is None or row.model.modality == "chat"


def _watch_check_command(row: WatchRow) -> Optional[str]:
    """The exact `modelpin check` line for an affected row, or the judge remedy."""
    if not row.replacement_id or not _watch_is_chat(row):
        return None
    if row.role == "judge":
        return f"set judge_model: {row.replacement_id} in modelpin.yaml"
    # MP-330. Quoted: a registry is user-supplied (`--registry`), and an id is printed as a
    # command to copy. Real ids use only shell-safe characters, so they print unchanged.
    cmd = f"modelpin check --from {shlex.quote(row.id)} --to {shlex.quote(row.replacement_id)}"
    if row.model is not None and row.replacement_provider not in (None, row.model.provider):
        cmd += f" --provider {shlex.quote(row.replacement_provider)}"
    return cmd


def _watch_successor_note(row: WatchRow, today: date) -> Optional[str]:
    """MP-360: say when the successor `watch` points at is itself retiring or retired.

    `[M] 2026-11-30` (`modelpin watch` on a config listing `gemini-3.5-flash`) that id names
    `gemini-3.6-flash`, which Vertex AI retires 2027-01-28 (the Gemini API page announces no
    date; the registry carries the earlier one), and `watch` printed the check command with
    nothing about the successor's own date. The command is unchanged (it is the vendor's
    named successor, and `--json`'s `check_command` is frozen); the note, with the
    successor's own source line printed under it, lets the reader choose the next one.

    A user-supplied `--registry` can name a model as its own successor, or loop back: neither
    gets a note that sends the reader in a circle.
    """
    from modelpin.models import ModelStatus

    nxt = row.replacement
    if nxt is None or not row.replacement_id:
        return None
    here = {row.id} | ({row.model.id, *row.model.aliases} if row.model is not None else set())
    if nxt.id in here:
        return None
    status = watcher_mod.effective_status(nxt, today)
    if status is ModelStatus.active:
        return None
    if status is ModelStatus.retired:
        when = (
            f"was itself shut down on {nxt.retired_at.isoformat()}"
            if nxt.retired_at
            else "is itself retired"
        )
    elif nxt.retired_at is not None:
        left = watcher_mod.days_remaining(nxt, today)
        when = f"itself retires {nxt.retired_at.isoformat()} ({left} days)"
    else:
        when = "is itself deprecated, with no shutdown date announced"
    then = nxt.replacement_id
    if then and then in here:
        after = f"; its vendor names {then}, the model you are moving from, after it"
    elif then:
        after = f"; its vendor names {then} after it"
    else:
        after = ""
    return f"note: the named successor {row.replacement_id} {when}{after}."


def _watch_branch(row: WatchRow) -> Optional[str]:
    """The branch name a pull-request workflow would use for this migration, if one applies."""
    if not row.replacement_id or row.role != "app" or not _watch_is_chat(row):
        return None
    return f"modelpin/migrate-{slug(row.id)}-to-{slug(row.replacement_id)}"


def _watch_source_line(row: WatchRow) -> str:
    return _watch_source_line_for(row.model)


def _watch_source_line_for(m: Optional[Model]) -> str:
    if m is None or not m.source_url:
        return "no source recorded"
    fetched = f" fetched {m.fetched_at.isoformat()}" if m.fetched_at else ""
    return f"[S] {m.source_url}{fetched}"


@app.command()
def watch(
    config_path: str = typer.Option(DEFAULT_CONFIG_FILE, "--config"),
    store_dir: str = typer.Option(STORE_DIRNAME, "--store-dir"),
    registry_path: Optional[str] = typer.Option(
        None,
        "--registry",
        help="A models.json newer than the one shipped with this version. A path; the CLI "
        "never fetches.",
    ),
    scan_source: bool = typer.Option(
        False,
        "--scan",
        help="Also read model ids from this repository's source (walks the tree; off by "
        "default).",
    ),
    as_json: bool = typer.Option(
        False, "--json", help="Machine-readable JSON on stdout; notes go to stderr."
    ),
) -> None:
    """Which of the models this repo depends on are retiring, when, and what to check next.

    Reads the sourced registry shipped with this version (or --registry); never the network.
    Every date printed carries the vendor page it was read from and the day it was read.

    Exit codes: 0 every declared model is known and active; 1 a declared model is inside its
    notice window or already retired; 3 a declared model is unknown to the registry (unknown
    is not a clearance); 4 nothing is declared, or the registry could not be read.
    """
    if not as_json:
        _watch(config_path, store_dir, registry_path, scan_source, as_json)
        return
    # MP-386: `--json` promises JSON on stdout and notes on stderr, but the config notes and
    # every `_fail` print through the shared console, which writes to stdout. `[M] 2026-11-30`
    # a `regression_threshold:` note, `models: []` or a bad `--registry` put `note:`/`error:`
    # lines where a script parses JSON. For this command only, the console writes to stderr.
    saved = console.file
    console.file = sys.stderr
    try:
        _watch(config_path, store_dir, registry_path, scan_source, as_json)
    finally:
        console.file = saved


def _watch(
    config_path: str,
    store_dir: str,
    registry_path: Optional[str],
    scan_source: bool,
    as_json: bool,
) -> None:
    """The body of `modelpin watch`; see its docstring."""
    try:
        registry = load_registry(Path(registry_path) if registry_path else None)
    except RegistryError as exc:
        _fail(str(exc))
    notes: list[str] = []
    cfg = _load_config_or_fail(config_path)
    declared: list[Declared] = [Declared(m, "config", "app") for m in cfg.models]
    if cfg.judge_model:
        declared.append(Declared(cfg.judge_model, "config", "judge"))
    if scan_source:
        skipped: list[str] = []
        try:
            hits = scan_repo(".", skipped=skipped)
        except ScanRefusedError as exc:
            _fail(str(exc))
        # MP-388: the store is not source. The walker prunes `.modelpin` by name only, so a
        # `--store-dir` elsewhere was scanned and a baseline-only id became an exit-deciding
        # "scan" dependency: `[M] 2026-11-30` `watch --store-dir mpstore` exit 0, `--scan` exit 1.
        store_real = os.path.normcase(os.path.realpath(store_dir))
        runs_real = os.path.join(store_real, REPORT_ARCHIVE_DIRNAME)

        # Only what the store itself holds is skipped, wherever the store is: the baselines
        # `watch` reads below (`baseline-*.json` at the store's top level) and the reports
        # `check` archives (`runs/check-*`). So `--store-dir .`, a store above the tree, or a
        # store inside a source folder never hides the code. `[M] 2026-11-30` claims review:
        # skipping everything under the store made `--store-dir src` drop `src/app.py`, exit 0
        # where main exits 1.
        def _in_store(rel: str) -> bool:
            real = os.path.normcase(os.path.realpath(rel))
            parent, name = os.path.split(real)
            if parent == store_real:
                return name.startswith("baseline-") and name.endswith(".json")
            return parent == runs_real and name.startswith("check-")

        # Only a wired-up call or an active config value is a dependency; a mention in a
        # comment or a doc is not (MP-236), and this command decides an exit code on it.
        for h in hits:
            if h.get("context", "code") == "code" and not _in_store(h["file"]):
                declared.append(Declared(h["model"], "scan", "app"))
        if skipped:
            notes.append(
                f"{len(skipped)} file(s) over the size cap were not scanned; a model id inside "
                "them is not listed"
            )
    baselines: dict[str, str] = {}
    for p in sorted(Path(store_dir).glob("baseline-*.json")):
        try:
            mid = json.loads(p.read_text(encoding="utf-8-sig")).get("model_id")
        except (OSError, ValueError, AttributeError):
            notes.append(f"could not read {p}; skipped")
            continue
        if isinstance(mid, str) and mid:
            baselines[mid] = str(p)
            declared.append(Declared(mid, "baseline", "app", decides_exit=False))
    # The offline demo replays recorded traces under `providers: [fake]`; no vendor retires a
    # fictional model, so its rows are listed and never alarmed on (first-run audit, M1).
    fake_only = bool(cfg.providers) and set(cfg.providers) <= {"fake"}
    if fake_only:
        declared = [
            Declared(d.id, d.source, d.role, decides_exit=False) if d.source == "config" else d
            for d in declared
        ]
        notes.append(
            "providers: [fake] is the offline demo. No vendor retires a fictional model, so "
            "there is nothing to watch here and the exit code is 0."
        )
    elif not any(d.decides_exit for d in declared):
        _fail(
            "no models declared: set `models:` in modelpin.yaml, or pass --scan to read them "
            "from the source"
        )
    hosts = sorted(set(cfg.providers) & set(OPENAI_COMPATIBLE_PROVIDERS))

    # Read through the module so a test can pin the calendar (`watcher._today`).
    today = watcher_mod._today()
    rows = assess(declared, registry, today=today, baselines=baselines)
    code = watch_exit_code(rows)
    newest = newest_fetch(registry)

    if as_json:
        doc = {
            "modelpin_version": __version__,
            "today": today.isoformat(),
            "exit_code": code,
            "registry": {
                "path": registry_path,
                "schema": REGISTRY_SCHEMA,
                "entries": len(registry),
                "newest_fetched_at": newest.isoformat() if newest else None,
            },
            "models": [
                {
                    "id": r.id,
                    "sources": list(r.sources),
                    "role": r.role,
                    "decides_exit": r.decides_exit,
                    "known": r.known,
                    "status": r.model.status.value if r.model else None,
                    "effective_status": r.effective.value if r.effective else None,
                    "deprecated_at": (
                        r.model.deprecated_at.isoformat()
                        if r.model and r.model.deprecated_at
                        else None
                    ),
                    "retired_at": (
                        r.model.retired_at.isoformat() if r.model and r.model.retired_at else None
                    ),
                    "days_remaining": r.days_remaining,
                    "affected": r.affected,
                    "replacement_id": r.replacement_id,
                    "replacement_provider": r.replacement_provider,
                    "source_url": r.model.source_url if r.model else None,
                    "fetched_at": (
                        r.model.fetched_at.isoformat() if r.model and r.model.fetched_at else None
                    ),
                    "notes": r.model.notes if r.model else None,
                    "modality": r.model.modality if r.model else None,
                    "has_baseline": r.has_baseline,
                    "baseline_path": r.baseline_path,
                    "check_command": _watch_check_command(r),
                    "branch": _watch_branch(r),
                }
                for r in rows
            ],
            "notes": notes,
        }
        # The document is the only thing on stdout; a consumer parses it whole.
        sys.stdout.write(json.dumps(doc, indent=2) + "\n")
        for note in notes:
            typer.echo(f"note: {note}", err=True)
        if code:
            raise typer.Exit(code)
        return

    # Commands and source lines are copied by the reader; a wrapped one is broken (MP-73).
    out = Console(file=console.file, soft_wrap=True, highlight=False)
    # `overflow="fold"`: a narrow terminal folds a long id onto a second line rather than
    # truncating it with an ellipsis. A table whose one job is to name models must never cut
    # a name; the full id also appears, unwrapped, in the lines below the table.
    table = Table(
        Column("model", overflow="fold"),
        Column("seen in", overflow="fold"),
        Column("status", overflow="fold"),
        Column("retires", overflow="fold"),
        Column("days left", overflow="fold"),
        Column("successor", overflow="fold"),
        title="Models this repo depends on",
        box=ASCII_BOX,
    )
    for r in rows:
        seen = ", ".join(r.sources) + ("" if r.role == "app" else " (judge)")
        status = r.effective.value if r.effective else "unknown"
        retires = r.model.retired_at.isoformat() if r.model and r.model.retired_at else "-"
        days = str(r.days_remaining) if r.days_remaining is not None else "-"
        # `Text`, never raw strings: ids and paths are not ours to trust as markup (MP-236).
        table.add_row(
            _text(r.id),
            _text(seen),
            _text(status),
            _text(retires),
            _text(days),
            _text(r.replacement_id or "-"),
        )
    out.print(table)

    for r in rows:
        if not r.affected or r.model is None:
            continue
        m = r.model
        retired = r.effective is not None and r.effective.value == "retired"
        if retired:
            # MP-389: a row the vendor marks `retired` can carry a date still ahead (a
            # `--registry` file, or a page that marks it early); `[M] 2026-11-30` it printed
            # "(-91 days ago)". The date is stated as listed, and the count as it is.
            if m.retired_at and r.days_remaining is not None and r.days_remaining > 0:
                when = (
                    f"retired (its listed shutdown date, {m.retired_at.isoformat()}, is in "
                    f"{r.days_remaining} day{'' if r.days_remaining == 1 else 's'})"
                )
            elif m.retired_at and r.days_remaining == 0:
                when = f"retired {m.retired_at.isoformat()} (today)"
            elif m.retired_at and r.days_remaining is not None:
                when = f"retired {m.retired_at.isoformat()} ({-r.days_remaining} days ago)"
            else:
                when = "retired"
        elif m.retired_at:
            when = f"retires {m.retired_at.isoformat()} ({r.days_remaining} days)"
        else:
            when = "deprecated; no shutdown date announced"
        arrow = f" -> {r.replacement_id}" if r.replacement_id else ""
        out.print(_text(f"  {r.id}{arrow}: {when}"))
        out.print(_text(f"     {_watch_source_line(r)}"))
        if m.notes:
            out.print(_text(f"     note: {m.notes}"))
        cmd = _watch_check_command(r)
        if not _watch_is_chat(r):
            out.print(
                _text(
                    f"     Modelpin compares chat behaviour; {r.id} is an {m.modality} model, "
                    "so no check is suggested."
                )
            )
        elif cmd is None:
            out.print(
                _text(
                    "     this registry entry carries no successor: choose one and run "
                    f"modelpin check --from {r.id} --to <model>"
                )
            )
        else:
            # The command on its own line: it is copied (first-run audit, H2). The hint below.
            out.print(_text(f"     {cmd}"))
            if successor_note := _watch_successor_note(r, today):
                out.print(_text(f"     {successor_note}"))
                # The successor's date comes from ITS row, which may be another page or
                # surface than the line above (gemini-3.6-flash: Vertex AI's table, while the
                # Gemini API page announces no date). Every date printed carries its own
                # source and caveats (README; `watch --help`). Not None: the note needs it.
                nxt = r.replacement
                if nxt is not None:
                    out.print(_text(f"       {_watch_source_line_for(nxt)}"))
                    if nxt.notes:
                        out.print(_text(f"       note on {r.replacement_id}: {nxt.notes}"))
            if r.role == "app":
                if r.has_baseline:
                    hint = f"baseline recorded: {r.baseline_path}"
                elif retired:
                    # MP-389, as `init` says it (MP-316): `[M] 2026-11-30` seed
                    # `gpt-4.1-nano`, listed as retired since 2026-10-23, was told to record a
                    # baseline on itself. A shutdown date of today or still ahead is not known
                    # to have taken effect, so that row is told to record now if it can; an id
                    # found only by `--scan` is not in `models:`.
                    # MP-485: the hint says "listed as retired", not that the id "no longer
                    # answers". A vendor may re-route a retired id to a newer model: `[M]
                    # 2026-12-26` the note printed above said so for `gemini-2.5-flash` while
                    # this hint denied it. The id then still answers, and what can no longer
                    # be recorded is a baseline of the old model.
                    fix = (
                        "point `models:` in modelpin.yaml at the model your app runs now"
                        if "config" in r.sources
                        else f"the source still names {r.id}; change it to the model your app "
                        "runs now"
                    )
                    due = _shutdown_not_past(r.days_remaining)
                    if due is not None:
                        hint = (
                            f"no baseline in {store_dir}; {r.id} is listed as retired, its "
                            f"shutdown date {due}: if it still answers, run modelpin baseline "
                            f"--model {r.id} now; if not, {fix}"
                        )
                    else:
                        hint = (
                            f"no baseline in {store_dir}, and {r.id} is listed as retired, so a "
                            "baseline of the old model can no longer be recorded and the check "
                            f"above has nothing to compare (it exits 3): {fix}"
                        )
                else:
                    hint = f"no baseline yet: run modelpin baseline --model {r.id} first"
                out.print(_text(f"       ({hint})"))
    unknown = [r for r in rows if not r.known and r.decides_exit]
    if unknown:
        ids = ", ".join(r.id for r in unknown)
        # Unknown is not an alarm and not a clearance. The remedy must be true for someone who
        # installed the wheel, which ships no data/models.json to edit (first-run audit, H1).
        if hosts:
            remedy = (
                "The registry covers OpenAI, Anthropic and Google model pages only, not the "
                f"catalogues of OpenAI-compatible hosts ({', '.join(hosts)}), which rotate "
                "without published dates, so an id served by one of them cannot be cleared "
                "here."
            )
        else:
            remedy = (
                "A newer registry can be passed with --registry <path> (data/models.json in "
                "the Modelpin repository); an entry needs the vendor page it comes from."
            )
        out.print(
            _text(
                f"  unknown to the registry: {ids}. This does not mean these models are "
                "retiring, and it does not affect baseline or check; it means this command "
                f"cannot vouch for them, and unknown is not a clearance. {remedy}"
            )
        )
    advisory = [r for r in rows if not r.known and not r.decides_exit and not fake_only]
    if advisory:
        ids = ", ".join(r.id for r in advisory)
        out.print(
            _text(f"  baseline-only, not in the registry (store keys can be fictional): {ids}")
        )
    for note in notes:
        out.print(_text(f"  note: {note}"))
    origin = (
        f"{registry_path}"
        if registry_path
        else f"embedded seed shipped with modelpin {__version__}"
    )
    fresh = f"; newest entry fetched {newest.isoformat()}" if newest else ""
    out.print(
        _text(
            f"registry: {origin}, {len(registry)} entries{fresh}. Pass --registry <path> to use a "
            "newer data/models.json."
        )
    )
    if code:
        raise typer.Exit(code)


def _shutdown_not_past(days: Optional[int]) -> Optional[str]:
    """For an id listed as retired: "today" or "still ahead" while its shutdown date has not
    passed, else None. `watch` and `init` both ask this, so they give the same advice.

    MP-488. `effective_status` calls an id retired from its shutdown date on, that day
    included, and the registry does not say at what hour an id stops answering. `[M]
    2026-12-26`, with the day pinned to 2027-01-14, `init` said a baseline of `gpt-4o` "can no
    longer be recorded" while `watch` said "if it still answers, run modelpin baseline".
    """
    if days is None or days < 0:
        return None
    return "today" if days == 0 else "still ahead"


def _retirement_note(model_id: str) -> Optional[str]:
    """MP-313. One line when the model `init` just configured is retiring, or already gone.

    `[M] 2026-11-24` first-run audit: a repo calling `claude-sonnet-4-5` (retiring 2026-11-30)
    was told "Configured claude-sonnet-4-5 ... Edit modelpin.yaml if that is wrong" and nothing
    else, so the one fact that makes a baseline urgent -- it can only be recorded while the
    model still answers -- reached only users who already knew to run `modelpin watch`. Reads
    the same registry `watch` does, so the two never disagree; None for a model it doesn't know.

    MP-456. `[M] 2026-12-26` the two did disagree: for an audio or image model the note said
    "Record its baseline before then" while `watch` said no check is suggested. For those the
    note keeps the date and the replacement, drops the baseline advice and gives `watch`'s
    reason in `watch`'s words ("suggested": `baseline` itself does not look at `modality`).
    """
    from modelpin.models import ModelStatus
    from modelpin.watcher import days_remaining, effective_status, get_model

    try:
        entry = get_model(model_id)
    except RegistryError:
        return None  # `watch` reports a broken registry; `init`'s advice must not break on it
    if entry is None:
        return None
    status = effective_status(entry)
    if status is ModelStatus.active:
        return None
    is_chat = entry.modality == "chat"
    if status is ModelStatus.retired:
        # MP-485: "listed as retired", as step 2 of the same run and `watch` say it, not "was
        # shut down". `[M] 2026-12-26` for `gemini-2.5-flash` this note said "was shut down
        # on 2026-12-01" and sent the reader to `watch`, whose registry note says the id still
        # answers, from a different model.
        due = _shutdown_not_past(days_remaining(entry))
        if is_chat and due is not None:
            head = (
                f"{model_id} is listed as retired, its shutdown date {due} "
                f"({entry.retired_at}): if it still answers, record its baseline now."
            )
        else:
            when = f" (shutdown date {entry.retired_at})" if entry.retired_at else ""
            head = f"{model_id} is listed as retired{when}"
            head += ", so a baseline of that model can no longer be recorded." if is_chat else "."
    elif entry.retired_at is not None:
        # Never "today": from its shutdown date on, `effective_status` calls the row retired.
        days = days_remaining(entry)
        in_days = f"in {days} day{'' if days == 1 else 's'}"
        head = f"{model_id} is due to retire on {entry.retired_at}, {in_days}."
        if is_chat:
            head += " Record its baseline before then: after that date nobody can."
    else:
        head = f"{model_id} is deprecated; no shutdown date is announced yet."
    successor = (
        f" The replacement its vendor names is {entry.replacement_id}."
        if entry.replacement_id
        else ""
    )
    not_chat = (
        ""
        if is_chat
        else (
            f" Modelpin compares chat behaviour; {model_id} is an {entry.modality} model, "
            "so no baseline or check is suggested for it."
        )
    )
    return f"{head}{successor}{not_chat} `modelpin watch` shows the date and the vendor's page."


def _modality_if_not_chat(model_id: str) -> Optional[str]:
    """The registry's `modality` for a model that is not chat ("audio" or "image"), else None.

    MP-483. `[M] 2026-12-26` first-run audit: `init` on an app that calls `gpt-4o-mini-tts`
    printed a note saying no baseline or check applies, and three lines below it listed
    `modelpin baseline` and `modelpin check` as the next steps. None for a chat model, for one
    the registry does not know, and when the registry cannot be read: in each of those the
    usual steps stay.
    """
    from modelpin.watcher import get_model

    try:
        entry = get_model(model_id)
    except RegistryError:
        return None
    if entry is None or entry.modality == "chat":
        return None
    return entry.modality


def _retired_step(model_id: str) -> Optional[str]:
    """The step `init` lists before `baseline` for a model listed as retired (by its status,
    or by a shutdown date that has arrived), else None; None too for a model it doesn't know
    (MP-316).

    Listed as retired does not mean the id is silent: a vendor may re-route it to a newer
    model, and then it still answers, from that one (MP-485). While the shutdown date is today
    or still ahead the id may still answer as itself, so the step says to go on now if it
    does (MP-488)."""
    from modelpin.models import ModelStatus
    from modelpin.watcher import days_remaining, effective_status, get_model

    try:
        entry = get_model(model_id)
    except RegistryError:
        return None
    if entry is None or effective_status(entry) is not ModelStatus.retired:
        return None
    named = f" (its vendor names {entry.replacement_id})" if entry.replacement_id else ""
    where = f"`models:` in modelpin.yaml at the model your app runs now{named}"
    due = _shutdown_not_past(days_remaining(entry))
    if due is not None:
        return (
            f"{model_id} is listed as retired, its shutdown date {due}: if it still answers, "
            f"go on now; if not, first point {where}."
        )
    return (
        f"Point {where}: {model_id} is listed as retired, so a baseline of the old model can no "
        "longer be recorded."
    )


def _from_shutdown(model_id: str) -> Optional[Shutdown]:
    """The registry's shutdown for the model a run would tell the user to pin (MP-345).

    Only a model inside its notice window or past it: a far-off "earliest possible" date on a
    row the vendor still marks active is not a reason to doubt a pin. None when the model is
    unknown, active, or the registry can't be read.
    """
    from modelpin.models import ModelStatus
    from modelpin.watcher import effective_status, get_model

    try:
        entry = get_model(model_id)
    except RegistryError:
        return None
    if entry is None:
        return None
    status = effective_status(entry, watcher_mod._today())
    if status is ModelStatus.retired:
        return Shutdown(entry.retired_at, passed=True)
    if status is ModelStatus.deprecated and entry.retired_at is not None:
        return Shutdown(entry.retired_at, passed=False)
    return None


def _watch_remark(model: str, judge_model: str) -> str:
    """What `modelpin watch` will answer about the models `init` just wrote, when it is not 0.

    MP-316. Computed with the same `assess` and `watch_exit_code` `watch` runs, over the two
    ids `init` wrote, so the remark appears only when it applies. Ids found by `scan` can also
    move the exit; the remark makes no claim about them.
    """
    try:
        rows = assess(
            [
                Declared(model, "config", "app"),
                Declared(judge_model, "config", "judge"),
            ],
            load_registry(),
        )
    except RegistryError:
        return ""
    code = watch_exit_code(rows)
    if code == 1:
        named = next(r.id for r in rows if r.affected)
        return f" -- exit 1 is its answer: {named} is retiring or gone"
    if code == 3:
        named = next(r.id for r in rows if not r.known)
        return f" -- exit 3 is its answer: the registry does not know {named}"
    return ""


@app.command()
def init(
    directory: str = typer.Argument(".", help="Repo to scaffold."),
    demo: bool = typer.Option(
        False,
        "--demo",
        help="Write a runnable offline demo instead of scaffolding this repo "
        "(no API key, no cost).",
    ),
    agent_example: bool = typer.Option(
        False,
        "--agent-example",
        help="Also scaffold a runnable `kind: agent` scenario with input.tools and "
        "tool_results, showing the tool-call trajectory diff. Costs more to replay.",
    ),
) -> None:
    """Create modelpin.yaml + scenarios/ in the current repo (never overwrites)."""
    root = Path(directory)
    if root.exists() and not root.is_dir():
        # First-run review, 2026-11-30: `init m/f` with `m/f` a file ended in a raw
        # FileNotFoundError traceback and exit 1.
        _fail(f"{root} is a file; `modelpin init` takes a directory (the default is this one).")

    if demo and agent_example:
        # Refused rather than silently ignored. `--demo` returns before the scaffold path
        # ever runs, so honouring only one of two flags the user typed is the MP-198 shape:
        # input stated, discarded without a word, run continues. The two ARE different
        # things -- the demo is a fake-provider sandbox that costs nothing, this is a
        # scenario replayed on the user's own key -- so say which one to run.
        _fail(
            "--demo and --agent-example scaffold different things and cannot be combined. "
            "`--demo` writes a self-contained offline sandbox (fake provider, no key, no "
            "cost); `--agent-example` adds a real agent scenario to THIS repo's scenarios/, "
            "which `modelpin baseline` replays on your own key. Run whichever you want."
        )

    if demo:
        try:
            written = write_demo(root)
        except OSError as exc:
            # MP-391: `[M] 2026-11-30` a FILE named `modelpin-demo` here made the mkdir raise
            # FileExistsError: a traceback and exit 1. Name what is actually in the way, which
            # can be a parent (`init --demo m/f` with `m/f` a file), not the demo folder.
            # The error's own path is the one the OS could not make, which is not always the
            # blocker: `[M] 2026-11-30` CI, Linux: mkdir of `modelpin-demo/scenarios` under a
            # FILE `modelpin-demo` raises NotADirectoryError on the child, and the message
            # named the child. The blocker is the nearest path that exists and is not a folder.
            blocker = _first_non_directory(Path(exc.filename)) if exc.filename else None
            if isinstance(exc, (FileExistsError, NotADirectoryError)) and blocker is not None:
                _fail(
                    f"could not create the demo: {blocker} is in the way and is not a "
                    "directory. Move or rename it, or run `modelpin init --demo` somewhere else."
                )
            _fail(f"could not write the demo under {Path(root) / DEMO_DIRNAME}: {exc}")
        if written:
            console.print("[green]Offline demo written:[/]")
            for p in written:
                # `[M] 2026-09-02` These paths are built from the directory the USER named on
                # the command line, so `init --demo "target [wip] dir"` reported writing to
                # `target  dir` -- the tool misdescribing files it had just created, using the
                # argument the user typed.
                console.print(f"  - {_rich_escape(str(p))}")
        else:
            console.print(
                f"[dim]{_rich_escape(str(root / DEMO_DIRNAME))} already exists; "
                f"left untouched.[/]"
            )
        console.print("\nNext, run these three lines:")
        console.print(f"  [bold]cd {DEMO_DIRNAME}[/]")
        console.print(f"  [bold]modelpin baseline --fixtures {DEMO_FIXTURES}[/]")
        console.print(f"  [bold]modelpin check --to {DEMO_TO} --fixtures {DEMO_FIXTURES}[/]")
        console.print(
            f"\n[dim]`modelpin check` exits 1 there on purpose - that is the CI gate. "
            f"See {DEMO_DIRNAME}/README.md.[/]"
        )
        return

    cfg_path = root / "modelpin.yaml"
    _refuse_a_yml_config(cfg_path, can_pass_config=False)  # MP-383: never a second config
    # Honour an existing modelpin.yaml's scenarios_dir. Hardcoding "scenarios" here made
    # `mp init` scaffold a directory the rest of the CLI would then not read — the second
    # no-exit loop: the error says run `mp init`, `mp init` succeeds, nothing changes.
    sub = "scenarios"
    if cfg_path.exists():
        try:
            sub = load_config(cfg_path).scenarios_dir
        except ConfigError as exc:
            _fail(str(exc))
    scenarios_dir = root / sub
    # MP-335. `init` writes starter scenarios, so it writes them only inside this directory:
    # a `scenarios_dir` in a modelpin.yaml that someone else wrote can point anywhere.
    root_real = os.path.normcase(os.path.realpath(root))
    dir_real = os.path.normcase(os.path.realpath(scenarios_dir))
    if dir_real != root_real and not dir_real.startswith(root_real.rstrip(os.sep) + os.sep):
        _fail(
            f"scenarios_dir {sub!r} in {cfg_path} is outside this directory, and `modelpin "
            "init` writes only inside it. Point scenarios_dir at a directory here, or create "
            "the scenarios there yourself."
        )

    created: list[str] = []
    setup = None
    if not cfg_path.exists():
        # Zero-config: read the model this repo already calls, and which provider credentials
        # are set, so the first `modelpin baseline` runs instead of asking for a key the user
        # does not have. A scan failure must never cost the scaffold.
        try:
            hits = scan_repo(root)
        except Exception:  # noqa: BLE001 - best effort; the defaults still load
            hits = []
        setup = infer_setup(hits)
        cfg_path.write_text(render_config(setup), encoding="utf-8")
        created.append(str(cfg_path))
    scenarios_dir.mkdir(parents=True, exist_ok=True)
    # Reserved-aware, and it must stay that way: `_dir_state()` reports a dir holding
    # only manifest.json as having no scenarios, so if this check disagrees, `init`
    # silently writes nothing and the error's advice loops forever. That is the exact
    # defect class MP-01 was about, reintroduced one function away. And recursive, like the
    # loader (MP-199): a suite kept in subfolders is not empty (MP-366).
    existing = scenario_file_paths(scenarios_dir)
    if not existing:
        (scenarios_dir / _SAMPLE_SCENARIO_FILENAME).write_text(_SAMPLE_SCENARIO, encoding="utf-8")
        created.append(str(scenarios_dir / _SAMPLE_SCENARIO_FILENAME))
    # Additive, and deliberately NOT gated on `existing`: a user who initialised a week ago
    # and now wants to see the tool-trajectory feature is the main person who asks for this,
    # and gating it would hand them the "Already initialised" line and nothing else -- the
    # no-exit loop MP-01 and the reserved-file glob above were both about.
    agent_written = write_agent_starter(scenarios_dir) if agent_example else []
    created.extend(str(p) for p in agent_written)

    # The provider whose SDK the next command will need -- from the config `init` just wrote,
    # or from the one it adopted. `[M] 2026-09-16` claims audit: gating this on `setup` alone
    # meant only the very FIRST `init` in a repo could warn, and the user who hits the missing
    # SDK is usually the one cloning a repo that already HAS a modelpin.yaml onto a machine
    # that does not have the SDK -- exactly the branch that stayed silent.
    warn_provider: Optional[str] = setup.provider if setup is not None else None
    if warn_provider is None and cfg_path.exists():
        try:
            configured = load_config(cfg_path).providers
            warn_provider = configured[0] if configured else None
        except ConfigError:
            warn_provider = None  # already reported above; never let advice break `init`
    sdk_missing = warn_provider is not None and not sdk_installed(warn_provider)

    if created:
        console.print("[green]Scaffolded:[/]")
        for c in created:
            console.print(f"  - {_rich_escape(str(c))}")
        if existing:
            # MP-366: say what was adopted, as the "Already initialised" branch does (MP-32):
            # these are the scenarios `baseline` will replay on the user's key.
            console.print(
                f"Found {len(existing)} existing scenario(s) in {_rich_escape(str(sub))}/ "
                "and left them alone."
            )
        if setup is not None:
            console.print(
                f"\nConfigured [bold]{_rich_escape(setup.model)}[/] on "
                f"[bold]{setup.provider}[/] ({_rich_escape(setup.model_source)}), judged by "
                f"[bold]{_rich_escape(setup.judge_model)}[/]. Edit modelpin.yaml if that is wrong."
            )
            retiring = _retirement_note(setup.model)
            if retiring:
                console.print(f"[yellow]note:[/] {_rich_escape(retiring)}")
        steps = [
            # MP-366: no starter is written into a suite that already has scenarios, so the
            # advice to copy it would point at a file that is not there.
            (
                (
                    f"You already have {len(existing)} scenario(s) in {_rich_escape(str(sub))}/; "
                    "`modelpin baseline` replays all of them on your own key."
                )
                if existing
                else "Put a few real cases from your app in scenarios/ "
                "(copy the starter file; one JSON file per case)."
            )
        ]
        # MP-316. `[M] 2026-11-25` first-run review: with no model found, the only "set yours"
        # sat inside the Configured sentence and Next went straight to `baseline`, which then
        # records the placeholder; for a model already shut down, the note said no baseline
        # can be recorded and Next still listed `modelpin baseline`. Both now say to change
        # `models:` first.
        if setup is not None and setup.model_source.startswith("a placeholder"):
            steps.append(
                "Set `models:` in modelpin.yaml to the model your app calls; "
                f"{_rich_escape(setup.model)} is only a placeholder."
            )
        elif setup is not None and (retired_step := _retired_step(setup.model)) is not None:
            steps.append(_rich_escape(retired_step))
        # Two separate ways the next command can fail before it spends anything, and the SDK
        # one comes first: a key is no use without the library that sends it. `[M]`
        # `pip install modelpin` + `modelpin init` used to promise "credentials are already
        # set" and then die on `baseline` with "The Google GenAI SDK is not installed" -- a
        # wall on the very step `init` had just recommended. Not gated on `setup`: a repo
        # whose config already existed still needs the warning before `baseline`.
        if sdk_missing:
            steps.append(
                f'[bold]pip install "modelpin\\[providers]"[/]  # the {warn_provider} SDK '
                "is not installed yet, so the next step cannot run"
            )
        if setup is not None:
            steps.append(
                f"Credentials for {setup.provider} are already set in your environment."
                if has_credentials(setup.provider, os.environ)
                else f"Set {CREDENTIAL_HINT[setup.provider]} in your environment."
            )
        # MP-316: `watch` right after `init` exits 1 (a model is retiring) or 3 (one it does
        # not know, such as a Vertex `@` id) by design, and nothing said that is an answer.
        # Said only when it applies to the models just written.
        remark = _rich_escape(_watch_remark(setup.model, setup.judge_model)) if setup else ""
        watch_step = (
            "[bold]modelpin watch[/]               # which of your models are retiring, and when"
            + remark
        )
        steps.append(watch_step)
        # MP-483: for an audio or image model, `watch` is the one step that applies. The
        # others (scenarios, the SDK, a key, `baseline`, `check`) are work for a chat model,
        # and listing them contradicted the note above. A chat id added SECOND would not help
        # either: `baseline` and `check` take the first id under `models:`.
        modality = _modality_if_not_chat(setup.model) if setup is not None else None
        if setup is not None and modality is not None:
            steps = [
                watch_step,
                (
                    f"Nothing else for {_rich_escape(setup.model)}: Modelpin compares chat "
                    f"behaviour, and this is an {modality} model. If your app also calls a chat "
                    "model, put that id first under `models:` in modelpin.yaml (and its vendor "
                    "first under `providers:`, if that differs), put a few real cases in "
                    "scenarios/, then run `modelpin baseline` and `modelpin check --to <model>`."
                ),
            ]
        else:
            steps.append(
                "[bold]modelpin baseline[/]            # record how your current model behaves"
            )
            steps.append(
                "[bold]modelpin check --to <model>[/]  # replay on a candidate and compare"
            )
        console.print("\nNext:")
        for number, step in enumerate(steps, start=1):
            console.print(f"  {number}. {step}")
        console.print(
            "[dim]No API key yet? Run `modelpin init --demo` for a free offline walkthrough.[/]"
        )
    else:
        # MP-32: this branch means `init` ADOPTED a config it did not write. Reporting a bare
        # "already initialised" let a cloned repo's config hand the user a scenario set they
        # had never seen, which `baseline` then replayed on their key. Name what was adopted.
        # `existing` is not stale here: this branch means nothing was created, so neither
        # greeting.json nor the agent starter was written after the glob -- both append to
        # `created`, so writing either takes the branch above instead.
        # `sub` is the config's own `scenarios_dir:` value and `cfg_path` derives from the
        # directory argument -- both user-authored text on the line that exists to tell a user
        # WHAT they just adopted (MP-32). Corrupting it defeats the disclosure.
        _sub = _rich_escape(str(sub))
        console.print(f"Already initialised (modelpin.yaml + {_sub}/ present).")
        console.print(
            f"[dim]{len(existing)} scenario(s) in {_sub}/ - `modelpin baseline` replays "
            f"all of them on your own key. Not yours? Check {_rich_escape(str(cfg_path))}.[/]"
        )
        # This branch names `modelpin baseline` too, so it owes the same warning. It is also
        # the likelier one to need it: adopting someone else's checked-in modelpin.yaml is
        # how a person ends up configured for a provider whose SDK they never installed.
        if sdk_missing:
            console.print(
                # `\\[` or rich eats `[providers]` as a markup tag and prints
                # `pip install "modelpin"` -- an install line that silently drops the extra.
                f"[yellow]note:[/] the {warn_provider} SDK is not installed, so "
                "`modelpin baseline` cannot run. Install it with: pip install "
                '"modelpin\\[providers]"'
            )

    # Printed on BOTH branches, because both are dead ends for the tool-trajectory feature
    # otherwise. `[M] 2026-09-09` first-run audit: the only worked agent examples the README
    # cites live in `examples/suite/`, which ADR-0011 keeps out of the wheel -- so this line
    # is what stops "go and read GitHub" being the answer to "how do I diff a tool call".
    if not agent_example:
        console.print(
            "[dim]Want to see the tool-call trajectory diff? "
            "`modelpin init --agent-example` writes a runnable `kind: agent` scenario "
            "with tools and canned results, annotated.[/]"
        )
    elif agent_written:
        console.print(
            f"\n[bold]{_rich_escape(AGENT_STARTER_FILENAME)}[/] is a `kind: agent` scenario: "
            f"one replay drives up to {MAX_TOOL_TURNS} model calls as the tool loop turns, "
            f"where a `single` scenario costs one. It is a fictional refunds desk - read it, "
            f"then replace it with your own tools or delete it."
        )
    else:
        console.print(
            f"[dim]{_rich_escape(AGENT_STARTER_FILENAME)} already exists; left untouched.[/]"
        )


@app.command()
def draft(
    source: str = typer.Argument(..., help="ONE source file of your app that builds its prompts."),
    count: int = typer.Option(3, "--count", help="How many draft scenarios to write."),
    model: Optional[str] = typer.Option(
        None, "--model", help="Model that writes the drafts (default: models[0] in config)."
    ),
    provider: Optional[str] = typer.Option(None, "--provider", help=provider_help(False)),
    config_path: str = typer.Option("modelpin.yaml", "--config"),
    scenarios_dir: Optional[str] = typer.Option(None, "--scenarios-dir"),
) -> None:
    """Draft scenarios from one file of your app, for you to review (one model call).

    Drafts go to scenarios/.drafts/, which baseline and check ignore. The system prompt and
    tools are kept only if they appear in the file; user messages are invented and marked so.
    """
    from modelpin.scenarios.draft import DRAFTS_DIRNAME, draft_scenarios

    path = Path(source)
    if not path.is_file():
        _fail(f"file not found: {source}")
    if count < 1:
        _fail("--count must be at least 1.")
    cfg = _load_config_or_fail(config_path)
    model_id = model or (cfg.models[0] if cfg.models else None)
    if not model_id:
        _fail("no model to draft with. Pass --model or run `modelpin init` first.")
    prov = _resolve_provider(provider, cfg)
    if prov == "fake":
        _fail("`draft` needs a live model; the offline `fake` provider cannot write scenarios.")
    adapter = _adapter(prov, None)
    target = Path(scenarios_dir or cfg.scenarios_dir)
    if scenarios_dir is None:
        # MP-445, as MP-335 did for `init`: a modelpin.yaml someone else wrote can point
        # scenarios_dir anywhere, so drafts from the config's folder are written only inside
        # this directory. A folder passed with `--scenarios-dir` may be outside it. Just below,
        # a link on the way to its `.drafts/` is refused when the path is inside this
        # directory or relative to it; an absolute path outside it is the user's choice.
        root_real = os.path.normcase(os.path.realpath(Path.cwd()))
        drafts_real = os.path.normcase(os.path.realpath(target / DRAFTS_DIRNAME))
        if not drafts_real.startswith(root_real.rstrip(os.sep) + os.sep):
            _fail(
                f"the drafts folder {target / DRAFTS_DIRNAME} (scenarios_dir in {config_path}) "
                "is outside this directory, and `modelpin draft` writes only inside it. Point "
                "scenarios_dir at a folder here, or pass --scenarios-dir."
            )
    from modelpin.storage import _refuse_linked_folders

    try:  # before the "1 paid call" line, so a refusal never announces a call it will not make
        _refuse_linked_folders(target / DRAFTS_DIRNAME)
    except OSError as exc:
        _fail(str(exc))
    size = path.stat().st_size
    console.print(
        f"[dim]sending {_rich_escape(str(path))} ({size:,} bytes) to "
        f"{_rich_escape(model_id)} on {prov} -> 1 paid call. Key-shaped strings are redacted "
        "first.[/]"
    )
    _preflight_or_fail(adapter, prov)
    try:
        result = draft_scenarios(path, target, adapter, model_id, count=count)
    except (ProviderError, ValueError, OSError) as exc:  # OSError: a refused link (MP-445)
        _fail(str(exc))
    except NotImplementedError:
        _fail(_unimplemented_msg(prov))
    if result.redacted_secrets:
        console.print(
            "[yellow]note:[/] the file contained key-shaped strings; they were replaced with "
            "[redacted] before sending. Rotate any real credential kept in source code."
        )
    if result.dropped_system_prompt:
        console.print(
            "[yellow]note:[/] the model's system prompt did not appear in the file word for "
            "word, so it was left out. Paste your real system prompt into each draft."
        )
    if result.dropped_tools:
        console.print(
            f"[yellow]note:[/] tools not found in the file were left out: "
            f"{_rich_escape(', '.join(result.dropped_tools))}."
        )
    if result.name_only_tools:
        console.print(
            f"[yellow]note:[/] the model named these tools without a definition, so the "
            f"drafts list them by name only: {_rich_escape(', '.join(result.name_only_tools))}. "
            "That runs, but the model cannot send arguments to them; for that, replace the "
            f"name in `input.tools` with the tool's full definition from {_rich_escape(source)}."
        )
    if not result.written:
        _fail("the model returned no usable scenarios. Nothing was written; try again.")
    console.print(f"[green]Drafted {len(result.written)} scenario(s)[/] (not used yet):")
    for p in result.written:
        console.print(f"  - {_rich_escape(str(p))}")
    console.print(
        f"\nReview each one: replace the invented user message with a real request, check "
        f"any `tool_results` against what your tools really return, add the `assertions` "
        f"you expect, then move it from "
        f"{_rich_escape(str(target / DRAFTS_DIRNAME))} into {_rich_escape(str(target))}. "
        "Only then does `modelpin baseline` use it."
    )


@app.command()
def baseline(
    model: Optional[str] = typer.Option(
        None, "--model", help="Model to baseline (default: config)."
    ),
    provider: Optional[str] = typer.Option(None, "--provider", help=provider_help()),
    fixtures: Optional[str] = typer.Option(
        None, "--fixtures", help="Canned traces for --provider fake (required with it)."
    ),
    runs: Optional[int] = typer.Option(None, "--runs", help="Replays per scenario."),
    config_path: str = typer.Option("modelpin.yaml", "--config"),
    scenarios_dir: Optional[str] = typer.Option(None, "--scenarios-dir"),
    store_dir: str = typer.Option(STORE_DIRNAME, "--store-dir"),
    reasoning_effort: Optional[str] = typer.Option(
        None,
        "--reasoning-effort",
        help="reasoning_effort for OpenAI reasoning models (none, minimal, low, medium, high, "
        "xhigh). Overrides `reasoning_effort:` in modelpin.yaml.",
    ),
) -> None:
    """Record current model behavior for your scenarios (N runs)."""
    cfg = _load_config_or_fail(config_path)
    # MP-156: the name first, before any file is read. Every later setup failure here also
    # exits 4, so failing earlier changes which message is shown, never the exit code.
    prov = _resolve_provider(provider, cfg)
    if unknown := _unknown_provider(prov, from_config=_provider_source(provider, config_path)):
        _fail(unknown)
    src_dir = scenarios_dir or cfg.scenarios_dir
    scenarios = _load_scenarios_or_fail(
        src_dir,
        source=_scenarios_source(scenarios_dir, config_path),
        config_path=config_path,
    )
    from_model = model or (cfg.models[0] if cfg.models else None)
    if not from_model:
        _fail("no model to baseline. Pass --model or set `models:` in modelpin.yaml.")
    # MP-384: refuse a file that holds another model's runs BEFORE the first paid replay;
    # `save_baseline` refuses too, but only after every replay has been spent.
    try:
        check_baseline_owner(from_model, store_dir)
    except BaselineError as exc:
        _fail(str(exc))
    n = _resolve_runs(runs, cfg)
    adapter = _with_reasoning_effort(
        _adapter(prov, fixtures), _resolve_reasoning_effort(reasoning_effort, cfg, prov)
    )
    plan = _replay_plan(len(scenarios), src_dir, n, prov, judge_model=None)
    console.print(
        f"[dim]provider={prov} model={_rich_escape(from_model)} runs={n} | {_rich_escape(plan)}[/]"
    )
    _preflight_or_fail(adapter, prov)

    failed: list[tuple[str, str]] = []

    def _record_all() -> dict[str, list[Trace]]:
        recorded: dict[str, list[Trace]] = {}
        for i, s in enumerate(scenarios, start=1):
            _progress(i, len(scenarios), s.id, prov)
            try:
                recorded[s.id] = replay(s, from_model, adapter, runs=n)
            except ProviderError as exc:
                # One scenario the provider rejects must not throw away every other paid
                # recording -- the same rule `check` follows (MP-148). `[M] 2026-09-15` a
                # Gemini safety block on one of 8 scenarios exited 4 and saved nothing.
                console.print(
                    f"[yellow]note:[/] scenario {_rich_escape(repr(s.id))} could not be "
                    f"recorded: {_rich_escape(str(exc))}"
                )
                failed.append((s.id, str(exc)))
        return recorded

    traces = _guard_replay(prov, _record_all)
    if not traces:
        # Nothing recorded at all: almost always one cause for every scenario (a model id that
        # does not exist, a rejected key), so it is the setup failure it looks like.
        _fail(
            f"no scenario could be recorded. First error: {failed[0][1]}"
            if failed
            else "no scenario could be recorded."
        )
    # MP-197. A store that cannot be written is a setup failure, not a traceback. `_fail`
    # gives it the friendly message and EXIT_SETUP_FAILED (ADR-0035), which is right: nothing
    # was measured, so nothing is claimed.
    try:
        # MP-05: record WHICH scenario definition produced each set of traces, so a later
        # `check` can tell whether this baseline describes the scenario it is about to be
        # compared against. Without it the store answers by id alone and cannot.
        path = save_baseline(
            traces,
            from_model,
            store_dir,
            fingerprints={s.id: scenario_fingerprint(s) for s in scenarios},
        )
    except BaselineError as exc:
        _fail(str(exc))
    console.print(
        f"[green]Baseline recorded[/] for [bold]{_rich_escape(from_model)}[/]: "
        f"{len(traces)} scenario(s) x{n} runs -> {_rich_escape(str(path))}"
    )
    if failed:
        console.print(
            f"[yellow]warning:[/] {len(failed)} scenario(s) were NOT recorded and have no "
            f"baseline: {_rich_escape(', '.join(sid for sid, _ in failed))}. `modelpin check` "
            "will skip them until a `modelpin baseline` records them."
        )

    # MP-189. Recording used to be unconditionally green, which made two failure modes silent.
    # `[M] 2026-09-06` A side whose runs are mostly degenerate (half or more, `check`'s own line
    # since MP-361) exits 0 here, and the later `check` tells the user to "re-record with
    # `modelpin baseline`" -- which succeeds again under the same conditions, forever. Naming it
    # at RECORDING time is the only place the loop breaks.
    degenerate = degenerate_scenarios(traces)
    if degenerate:
        named = ", ".join(
            f"{sid} ({empty} of {n_runs} run(s))"
            for sid, (empty, n_runs) in sorted(degenerate.items())
        )
        # A partly-empty side can come out clean on a re-run by chance and still carry the
        # fault, so the advice differs from the all-empty case (claims review, MP-361).
        rerun = (
            "Re-running `modelpin baseline` will NOT fix this on its own, because the same "
            "conditions produce the same result"
            if all(empty == n_runs for empty, n_runs in degenerate.values())
            else "Re-running `modelpin baseline` is unlikely to fix this on its own: whatever "
            "emptied those runs is probably still there, and a re-run that happens to record "
            "fewer empty runs still carries it"
        )
        console.print(
            f"[yellow]warning:[/] half or more of the recorded runs are empty for: "
            f"{_rich_escape(named)}. "
            "Nothing was captured in those runs -- no tool call, no refusal, no text -- "
            f"so `modelpin check` cannot compare them and will say so. {rerun}. Check the "
            "provider, the model id and the scenario's own messages first."
        )

    # `[M] 2026-09-06` A key-shaped token in a prompt or a model output is persisted verbatim.
    # `.gitignore` deliberately un-ignores `baseline-*.json` and `actions/README.md` tells the
    # user to `git add` it, so the default path publishes it. We report and never rewrite:
    # silently editing recorded evidence would make the artifact disagree with its own run.
    leaky = secret_bearing_scenarios(traces)
    if leaky:
        named = ", ".join(f"{sid} ({n_hits} trace(s))" for sid, n_hits in sorted(leaky.items()))
        console.print(
            # MP-398: `named` holds scenario ids, which are text, not Rich markup.
            f"[yellow]warning:[/] a key-shaped token appears in the recorded traces for: "
            f"{_rich_escape(named)}. "
            # MP-240: the baseline no longer stores prompts, so a key found in one lives in the
            # user's scenario file -- which they commit too. Name both places, and say
            # precisely what the baseline does still hold, since that is the file we told
            # them to publish.
            f"If it is in a prompt, it is in your scenario file; {_rich_escape(str(path))} "
            "keeps the model's "
            "output and tool-call arguments verbatim and is NOT git-ignored by default. "
            "Review both before committing, and rotate the credential if it is real."
        )

    if failed:
        # Exit 3, not 0: the store is usable but incomplete, and a CI step recording baselines
        # must not read a partial recording as a clean one.
        raise typer.Exit(code=EXIT_UNMEASURED)


@app.command()
def check(
    to: str = typer.Option(..., "--to", help="The new model id to test against your baseline."),
    from_: Optional[str] = typer.Option(None, "--from", help="Baseline model (default: config)."),
    provider: Optional[str] = typer.Option(None, "--provider", help=provider_help()),
    fixtures: Optional[str] = typer.Option(
        None, "--fixtures", help="Canned traces for --provider fake (required with it)."
    ),
    runs: Optional[int] = typer.Option(None, "--runs", help="Replays per scenario."),
    mode: str = typer.Option(
        "strict",
        "--match",
        help="Tool-call match mode: strict, unordered, subset or superset. A scenario file's "
        'own "match" key overrides this for that scenario.',
    ),
    config_path: str = typer.Option("modelpin.yaml", "--config"),
    scenarios_dir: Optional[str] = typer.Option(None, "--scenarios-dir"),
    store_dir: str = typer.Option(STORE_DIRNAME, "--store-dir"),
    confirm: bool = typer.Option(
        True,
        "--confirm/--no-confirm",
        help="Before a regression can fail the build, replay the candidate again for that "
        "scenario and require the regression to reproduce (default: on).",
    ),
    reasoning_effort: Optional[str] = typer.Option(
        None,
        "--reasoning-effort",
        help="reasoning_effort for OpenAI reasoning models (none, minimal, low, medium, high, "
        "xhigh). Overrides `reasoning_effort:` in modelpin.yaml.",
    ),
) -> None:
    """Replay scenarios on a new model and report behavioral regressions.

    \b
    Exit codes:
      0  no regression.
      1  at least one real regression (the CI gate): pin your current model
         until you have looked.
      3  the run could not answer: a compared scenario could not be measured,
         the provider rejected one, or nothing could be compared (no usable
         baseline, or every scenario skipped or rejected). It is not a clean
         result: read the notes printed above it.
      4  Modelpin never produced a verdict: a missing key, a flag value it
         refuses (--match nonsense), an unreadable config, no scenarios. Fix
         the error printed above and re-run.
      2  a usage error from the command-line parser: an unknown option, a
         missing --to, or a value of the wrong type (--runs abc).

    3 is deliberately not 1: "we could not tell" is a different claim from "it
    broke".

    A scenario that cannot be compared is named in the report, on the console
    and in the run record, and the run is not cleared, but it does not by
    itself fail the build. Three things cause it: no baseline was recorded;
    the scenario was edited since its baseline was (comparing it would measure
    the edit, not the model); or the baseline predates scenario fingerprints,
    so nothing can confirm it was recorded for this scenario (re-run
    `modelpin baseline` once). The run keeps the exit code its compared
    scenarios earned, 0 or 1. Only when nothing is left to compare does it
    exit 3.
    """
    # MP-410: `--help` is public, so the history and the private ADR pointers live here.
    # `[M] 2026-09-06` The help once read *"no scenarios found exits 1, and a bad flag exits 2,
    # which is Click's usage code."* Both halves were false: `_fail` exited 1 across all 28 of
    # its call sites, so a missing `OPENAI_API_KEY` and `--match nonsense` both returned the
    # CI-gate code, which `action.yml` published as "Modelpin detected a behavioral regression".
    # ADR-0035 gives setup failure its own code (4). Click still exits 2 for a value it cannot
    # convert (`--runs abc`, `[M] 2026-11-30`), which the help said Modelpin never emits.
    # The uncomparable-scenario rule: ADR-0033 and ADR-0039.
    # `[M]` first-run review, 2026-08-31: the exit codes were documented in the README and in
    # `action.yml` and NOWHERE in `--help` -- which is where someone staring at a nonzero exit
    # in a CI log actually looks. Kept short above on purpose: the rationale belongs here, the
    # user-facing surface gets the answer.
    mode = _resolve_match_mode(mode)
    cfg = _load_config_or_fail(config_path)
    # Resolved ABOVE the baseline load so the abstain branch below can publish an artifact.
    prov = _resolve_provider(provider, cfg)
    # MP-156: the name is checked before any file is read, so an empty directory cannot hide
    # it behind "no scenarios found". It is PRINTED here, but the run still stops where it
    # always did -- at the latest, just before the adapter is built -- so every exit code is
    # unchanged, including the abstain (3) for a missing baseline.
    unknown = _unknown_provider(prov, from_config=_provider_source(provider, config_path))
    if unknown:
        console.print(f"[red]error:[/] {_rich_escape(unknown)}")
    src_dir = scenarios_dir or cfg.scenarios_dir
    scenarios = _load_scenarios_or_fail(
        src_dir,
        source=_scenarios_source(scenarios_dir, config_path),
        config_path=config_path,
    )
    from_model = from_ or (cfg.models[0] if cfg.models else None)
    if not from_model:
        _fail("no baseline model. Pass --from or set `models:` in modelpin.yaml.")
    try:
        base = load_baseline(from_model, store_dir)
    except (FileNotFoundError, BaselineError) as e:
        # EXIT_UNMEASURED, not 1. `[M] 2026-09-01` claims review: with no usable baseline the
        # run replays nothing and compares nothing, and this exited **1** -- so `action.yml`
        # took its else-branch and annotated the PR with "Modelpin detected a behavioral
        # regression migrating to 'X'" over a run that never called a model. A false claim
        # about someone's model, posted into their PR: the same class MP-160 fixed one
        # instance of, reached through the setup path instead of the scenario path. ADR-0018:
        # a run that measured nothing abstains.
        console.print(f"[yellow]could not measure:[/] {_rich_escape(str(e))}")
        # `[M] 2026-09-01` This was the THIRD zero-comparison exit, and the only one still
        # writing nothing -- the very defect `_publish_report` was extracted to remove, one
        # branch from the extraction, added by the same commit. `action.yml` posts
        # `last-report.md` whenever it exists with no reference to the exit code, so the
        # PREVIOUS run's red header was republished under a run that never called a model.
        # Every scenario is un-baselined here by construction, so all of them are skipped.
        for _note in _publish_report(
            render_pr_comment(
                [], from_model, to, runs or cfg.runs, prov, (), None, (), [x.id for x in scenarios]
            ),
            store_dir,
            from_model,
            to,
        ) + [
            # The previous run's migration report must not outlive a run that compared
            # nothing, for the same reason as `last-report.md` above.
            _write_migration_report(
                [],
                store_dir=store_dir,
                from_model=from_model,
                to_model=to,
                provider=prov,
                runs=runs or cfg.runs,
                match_mode=mode,
                judge=None,
                judge_model=None,
                confirm=confirm,
                baseline_counts=[],
                candidate_runs={},
                skipped=[x.id for x in scenarios],
            )
        ]:
            console.print(_note)
        raise typer.Exit(code=EXIT_UNMEASURED) from None
    # [M] MP-116: an uneven baseline is scored correctly per scenario (MP-72), but it splits
    # the run into a measured half and a structurally blind half, and NOTHING said so -- the
    # posted report then led with a green clearance. Reported, not raised: `load_baseline` is
    # right not to fail over a file it can use, and the user can act on this before spending.
    # Printed BEFORE the pre-spend disclosure below, which is a claim about the whole run and
    # so is priced on the deepest replayed baseline (MP-124): this warning covers the rest.
    _recorded_fp = load_baseline_fingerprints(from_model, store_dir)
    # MP-05 / ADR-0039. Which scenario DEFINITION each baseline entry was recorded against.
    # A scenario absent from this map has no recorded provenance (a baseline written before
    # the fingerprint shipped); that is unverifiable, not stale, and is left alone.
    _stale = stale_scenarios(((s.id, scenario_fingerprint(s)) for s in scenarios), _recorded_fp)
    _stale_ids = {sid for sid, _, _ in _stale}
    #: Baselined scenarios whose store records no fingerprint at all — written before MP-05,
    #: or shipped inside a clone. These are not KNOWN to be wrong; they are unverifiable, and
    #: they are refused for the same reason a mismatch is. `[M]` This is the exact path MP-69
    #: measured: a fresh clone's tracked baseline plus a user's own `scenarios/refund_request
    #: .json` — two scenarios sharing nothing but a filename — produced `REGRESSION ...
    #: confidence 0.99`, exit 1, the code the GitHub Action fails a PR on. "If Modelpin says
    #: it broke, it broke" cannot survive a pairing nothing can vouch for, so an unprovable
    #: comparison abstains (ADR-0018) instead of being asserted at confidence 0.99.
    _unverified = sorted(s.id for s in scenarios if s.id in base and s.id not in _recorded_fp)
    _unverified_ids = set(_unverified)
    # MP-124 / MP-364: price only the scenarios this run will REPLAY. [M] Priced on every
    # stored entry, a 1-run entry for a scenario whose file was deleted said "This run cannot
    # report a regression" over a run that then reported two. [M] 2026-11-30 and priced on
    # every baselined scenario, a store with no fingerprints announced "20 replays, >=20 paid
    # calls + up to 180 judge calls" before a run that skipped all four and made zero calls:
    # the stale and unverifiable ones are skipped below, so they are computed above, first.
    _will_replay = [
        s
        for s in scenarios
        if base.get(s.id) and s.id not in _stale_ids and s.id not in _unverified_ids
    ]
    # MP-364 follow-up: only the scenarios this run replays (fourth defect hunt: a stale one
    # was named here, and it is never replayed).
    uneven = nonuniform_run_counts(base, [s.id for s in _will_replay])
    if uneven:
        # `escape`, not raw: `[M]` a first-run review crashed `mp check` with an unhandled
        # rich MarkupError and a full traceback (exit 1, no warning printed) on a scenario
        # id containing a lone `[/]`. Scenario ids are author-controlled text and reach
        # every console string through this path; `report/render_cli` already escapes them.
        detail = ", ".join(f"{_rich_escape(sid)}={k}" for sid, k in sorted(uneven.items()))
        console.print(
            f"[yellow]warning:[/] the baseline for '{_rich_escape(from_model)}' holds different numbers of "
            f"recorded runs per scenario ({detail}), so statistical power differs between "
            f"them and some may be unable to report a regression at all. Re-record with "
            f"`modelpin baseline --runs {RECOMMENDED_RUNS}` for uniform coverage."
        )
    replayed = [len(base[s.id]) for s in _will_replay]
    n = _resolve_runs(runs, cfg, mode=mode, baseline_sizes=replayed)
    if unknown:  # already printed above; `_adapter` below used to fail with the same exit
        raise typer.Exit(code=EXIT_SETUP_FAILED)
    effort = _resolve_reasoning_effort(reasoning_effort, cfg, prov)
    adapter = _with_reasoning_effort(_adapter(prov, fixtures), effort)
    # Only scenarios with a usable baseline are replayed (the rest are skipped below), so
    # count those - an inflated pre-spend number is its own kind of false claim. MP-32.
    billable = len(_will_replay)
    # The judge scores the STORED baseline runs, however many were recorded -- `--runs`
    # bounds this run's replays, not a past run's recording. Counting the traces on disk
    # rather than assuming `n` of them is what keeps `up to N judge calls` a bound when a
    # 20-run baseline is checked at `--runs 5`. MP-72.
    # `[M] 2026-09-07 FP review` PER SCENARIO, not summed: under ADR-0040 the judge bound is
    # convex in a scenario's recorded depth, so collapsing the depths to a total and spreading
    # them evenly UNDER-states an uneven baseline by up to 59%. The list is available here; the
    # sum was throwing away exactly the information the bound needs.
    ref_runs = list(replayed)
    plan = _replay_plan(billable, src_dir, n, prov, cfg.judge_model, ref_runs=ref_runs)
    # MP-364: say what was left out of that count, in the after-run note's own words, so "0
    # scenario(s)" never reads as an empty folder. Nothing is added when nothing is held back.
    if _held := len(scenarios) - billable:
        plan += f"; {_held} skipped (no usable baseline), named after the run"
    console.print(
        f"[dim]provider={prov} from={_rich_escape(from_model)} to={_rich_escape(to)} runs={n} match={mode} | {_rich_escape(plan)}[/]"
    )
    # MP-227. The line above says `match=<mode>`; with per-scenario overrides live that
    # is only true of the scenarios that declare nothing, so name the rest before the
    # run rather than leaving the header quietly wrong about part of it. Only the scenarios
    # this run replays (MP-364 follow-up): a stale one was named here and never compared.
    if _note := _match_override_note(_will_replay, mode):
        console.print(f"[dim]{_rich_escape(_note)}[/]")
    if confirm and prov != "fake" and billable:  # nothing replays, nothing to confirm
        # ADR-0019: the confirmation is a paid axis, so its size is disclosed before spending.
        # Per flagged scenario the fresh sample is `n` replays, and re-diffing it can ask the
        # judge up to `b(b-1)` baseline leave-one-out questions plus `n*b` candidate ones.
        _deepest = max(ref_runs, default=n)
        _judge_extra = (
            f", up to {_deepest * max(_deepest - 1, 0) + n * _deepest} judge calls"
            if cfg.judge_model
            else ""
        )
        console.print(
            f"[dim]a scenario flagged as a regression is replayed again before it can fail "
            f"the build: +{n} replays{_judge_extra} per flagged scenario (--no-confirm to "
            "skip)[/]"
        )
    _preflight_or_fail(adapter, prov)
    judge = _build_judge(prov, cfg, to_model=to, from_model=from_model)
    judge_tally = _attach_tally(judge)
    # Counted for the migration report's "calls made" line; delegates every call unchanged.
    judge = _CountingJudge(judge) if judge is not None else None

    results = []
    skipped: list[str] = []
    #: MP-159. Scenario ids whose runs ACTUALLY called a tool, on either side. Accumulated
    #: in the replay loop because that is the only place both sides' traces exist: `cand` is
    #: a loop local and `DiffResult` carries no traces, so a census computed after the loop
    #: has nothing left to read and used to fall back on the declaration.
    tool_active: set[str] = set()
    #: One baseline and one candidate run per flagged scenario, shown beside its verdict.
    examples: dict[str, tuple[Example, Example]] = {}
    #: Every candidate run recorded, per compared scenario, archived beside the report.
    candidate_runs: dict[str, list[Trace]] = {}
    #: (scenario_id, provider message) for scenarios the provider REFUSED outright. A
    #: different condition from `skipped` (no baseline recorded) and from an
    #: `insufficient_evidence` verdict (replayed, but nothing usable came back).
    rejected: list[tuple[str, str]] = []

    def _run_check() -> None:
        for _i, s in enumerate(scenarios, start=1):
            _progress(_i, len(scenarios), s.id, prov)
            if s.id in _stale_ids or s.id in _unverified_ids:
                # The store holds traces recorded against a DIFFERENT definition of this
                # scenario. Comparing them measures the edit, not the model, and it does so
                # confidently in whichever direction the edit happened to push: a stale
                # baseline over a candidate that started refusing prints `OK ... unchanged`
                # and exit 0, while two scenarios sharing only a filename print `REGRESSION
                # ... confidence 0.99` and exit 1. Both are the north-star promise inverted,
                # so this pairing is not made at all: the scenario joins `skipped`, is
                # disclosed on the console and in the published report, and is replayed by
                # nothing - which also means the user is not charged for it.
                skipped.append(s.id)
                continue
            base_traces = base.get(s.id)
            if not base_traces:
                skipped.append(s.id)
                continue
            try:
                cand = replay(s, to, adapter, runs=n)
            except ProviderError as exc:
                # MP-148. One scenario the provider rejects must not delete the others.
                # `[M] 2026-08-31` three hard 400s on the live aegis run each killed all six
                # scenarios and produced NOTHING -- including one where the model
                # HALLUCINATED a tool name, which is itself the behaviour change this tool
                # exists to catch. `report` already survived this; `check`, the command CI
                # runs, did not. Deliberately NOT a retry (that is MP-139's rule, and a 400
                # must still not be retried): skip, disclose, and refuse to call the run
                # clean. ProviderError messages are key-scrubbed by the adapters.
                console.print(
                    # repr FIRST, then escape. `[M] 2026-09-01` the other order is a LIVE
                    # crash: escaping inserts a backslash before the bracket, then repr
                    # doubles that backslash, and rich re-parses the result as a literal
                    # backslash followed by a live `[/]` tag. Inherited from MP-148; the
                    # sibling site in `report()` already uses this order.
                    f"[yellow]note:[/] scenario {_rich_escape(repr(s.id))} could not be "
                    f"replayed: {_rich_escape(str(exc))}"
                )
                rejected.append((s.id, str(exc)))
                continue

            def _diff(candidate: list[Trace], s: Scenario = s, base_traces=base_traces):
                return diff_scenario(
                    s.id,
                    from_model,
                    to,
                    base_traces,
                    candidate,
                    s,
                    # MP-227: the scenario's own declaration wins over the global flag.
                    _effective_match(s, mode),
                    judge=judge,
                )

            stage = "the semantic judge failed"
            if judge_tally is not None:
                judge_tally.scope = s.id
            try:
                result = _diff(cand)
                if confirm and result.verdict == DiffVerdict.regression:
                    stage = (
                        "it was flagged as a regression, but re-checking it on fresh "
                        "candidate runs failed"
                    )

                    def _replay_more(s: Scenario = s) -> list[Trace]:
                        return replay(s, to, adapter, runs=n)

                    result, cand = confirm_regression(
                        result, cand, replay_more=_replay_more, rediff=_diff
                    )
            except ProviderError as exc:
                # The judge spends a provider call too, and so does a confirmation replay.
                # One that fails after the SDK's own retries must cost this scenario its
                # verdict, not the whole run: every other scenario's paid replays still stand.
                # Same disclosure and exit path as a replay the provider rejected (MP-148),
                # and the stage is named so a flagged first sample is not silently lost.
                console.print(
                    f"[yellow]note:[/] scenario {_rich_escape(repr(s.id))} could not be "
                    f"compared ({stage}): {_rich_escape(str(exc))}"
                )
                rejected.append((s.id, f"{stage}: {exc}"))
                continue
            if _exercised_tools(base_traces, cand):
                tool_active.add(s.id)
            if result.verdict != DiffVerdict.unchanged:
                pair = pick_examples(base_traces, cand)
                if pair:
                    examples[s.id] = pair
            candidate_runs[s.id] = cand
            results.append(result)

    # NotImplementedError stays a HARD failure: an unimplemented adapter is a config error
    # that would fail every scenario identically, so swallowing it per scenario would turn a
    # misconfigured run into a silent no-op instead of an answerable message (MP-128).
    _guard_replay(prov, _run_check)

    if not results:
        # MP-160. Three ways to compare nothing, and they used to be told apart wrongly.
        # `[M] 2026-08-31` with EVERY scenario un-baselined this fell to `_fail` and exited
        # **1** -- the code that means REGRESSION -- over a run that compared nothing at all.
        # ADR-0018 is explicit that a run which measured nothing ABSTAINS, and `action.yml`
        # cannot tell exit 1 from exit 1, so a stale baseline was indistinguishable in CI
        # from a caught regression. It is EXIT_UNMEASURED now, on every branch below.
        #
        # `[M]` The old message also lied under a MIXED cause: with one rejection and one
        # missing baseline it printed "the provider rejected all 1 scenario(s)", which is
        # false about the other one, and the `skipped` ids never reached the console at all
        # because the note that would have named them sits further down, past this raise.
        # The pre-MP-148 path had the opposite bug -- it sent a user whose provider had
        # refused every scenario to `modelpin baseline`, advice for a condition they were
        # not in. Say exactly what happened, name both causes, and abstain.
        _why = []
        if rejected:
            _why.append(f"the provider rejected {len(rejected)} scenario(s)")
        if skipped:
            _why.append(f"{len(skipped)} scenario(s) had no usable baseline")
        detail = " and ".join(_why) if _why else "no scenario produced a comparison"
        console.print(f"[yellow]could not measure:[/] nothing was compared -- {detail}.")
        # `[M] 2026-09-07 first-run review` This branch used to print `no baseline: <ids>` for
        # EVERY skipped id, which is false for the two conditions MP-05 added and is the shape
        # an upgrading user meets first: their whole store predates the fingerprint, so every
        # scenario lands here and every one of them is told it has no baseline when it plainly
        # has one. The carefully worded stale/unverified notes further down sit past this
        # `raise` and were unreachable exactly when they mattered most. Each cause now names
        # itself, and only genuinely un-baselined ids get the un-baselined sentence.
        _no_base = [sid for sid in skipped if sid not in _stale_ids | _unverified_ids]
        if _no_base:
            console.print(
                f"[dim]   no baseline: {_rich_escape(', '.join(_no_base))}. "
                f"Record one with `modelpin baseline`.[/]"
            )
        for _sid, _was, _now in _stale:
            console.print(
                f"[dim]   changed since its baseline: {_rich_escape(_sid)} "
                # MP-398: the recorded fingerprint comes from the baseline file, so it is
                # text: `[M] 2026-11-30` a `[/]` there turned an exit-3 run (nothing
                # compared) into a traceback.
                f"(recorded against {_rich_escape(_was)}, now {_rich_escape(_now)}). Comparing "
                "it would measure your "
                f"edit, not the model.[/]"
            )
        if _unverified:
            console.print(
                f"[dim]   no recorded fingerprint, so nothing can confirm the baseline "
                f"describes these scenarios: {_rich_escape(', '.join(_unverified))}. A store "
                f"written before this version, or one that arrived inside a clone, cannot "
                f"vouch for what it holds.[/]"
            )
        if _stale or _unverified:
            console.print("[dim]   Re-run `modelpin baseline` once to re-record them.[/]")
        # `[M]` This path wrote NO artifact, so the PREVIOUS run's `last-report.md` stayed on
        # disk as the reviewer-facing verdict -- and `action.yml` posts that file whenever it
        # exists, regardless of the exit code. A run that compared nothing has to say so in
        # the artifact, not only on a console nobody reads.
        #
        # `[M] 2026-09-07` The notes were DISCARDED here while the sibling branch above prints
        # them, so the one surface that names MP-05 in this exact situation -- the Markdown
        # header -- was written and never pointed to.
        for _note in _publish_report(
            render_pr_comment([], from_model, to, n, prov, (), None, rejected, skipped),
            store_dir,
            from_model,
            to,
        ) + [
            _write_migration_report(
                [],
                store_dir=store_dir,
                from_model=from_model,
                to_model=to,
                provider=prov,
                runs=n,
                match_mode=mode,
                judge=judge,
                judge_model=cfg.judge_model,
                confirm=confirm,
                baseline_counts=[],
                candidate_runs=candidate_runs,
                rejected=rejected,
                skipped=skipped,
            )
        ]:
            console.print(_note)
        raise typer.Exit(code=EXIT_UNMEASURED)

    # MP-55. Which scenarios were compared at run counts where NO signal could reach ALPHA?
    # Computed per scenario, because a stored baseline can hold a different number of runs
    # than `--runs` gives the candidate (`baseline --runs 5` then `check --runs 2` is 5v2),
    # and the permutation floor depends on BOTH sides.
    def _blind(s: Scenario) -> bool:
        # MP-227: the EFFECTIVE mode, not the global flag. `_cannot_reach_alpha` branches on
        # `mode in EQUIVALENCE_MODES` -- the equivalence modes route the tool and argument
        # signals through the two-sided test, whose floor is higher -- so pricing a
        # `subset`-declaring scenario under a global `strict` would assert blindness about
        # signals that can and do fire on it. That is a disclosure describing a run that did
        # not happen, the exact defect the comment below this one exists to prevent.
        return _cannot_reach_alpha(len(base[s.id]), n, _effective_match(s, mode))

    # The scenarios that actually produced `results` -- a scenario with no stored baseline is
    # skipped above and never diffed. Both disclosures below must be read off THIS set, or
    # they describe a run that did not happen.
    # ...and NOT the ones the provider rejected: a scenario that never replayed was never
    # measured, so counting it here would price coverage for a run that did not happen.
    # MP-138 shipped exactly that mistake once and review caught it; MP-148 is the same
    # trap with a new cause.
    _rejected_ids = {sid for sid, _ in rejected}
    # ...and NOT the stale or unverified ones either (MP-364 follow-up): they are skipped
    # before any replay, like a scenario with no baseline. `[M] 2026-11-30` fourth defect hunt:
    # a stale `strict` scenario left in here made a 3-run `subset` check publish "could not
    # measure ... could not have reported a regression at all", and the census priced a
    # scenario that was never replayed.
    compared = [s for s in _will_replay if s.id not in _rejected_ids]
    underpowered = [s.id for s in compared if _blind(s)]

    # MP-138. `underpowered` above prices RUN COUNT. This prices CHANNEL AVAILABILITY --
    # the other way a run can be structurally unable to fail, and one `_resolve_runs`
    # cannot see because it is not a function of N.
    census = _channel_census(compared, judge, prov, tool_active=tool_active)

    # MP-327. `baseline` has always warned when a recorded run holds a key-shaped string;
    # `check` records candidate runs too, so it says the same. Reports and the PR comment
    # quote examples with such strings redacted; the run file keeps them verbatim.
    leaky = secret_bearing_scenarios(candidate_runs)
    if leaky:
        named = ", ".join(f"{sid} ({n_hits} run(s))" for sid, n_hits in sorted(leaky.items()))
        console.print(
            f"[yellow]warning:[/] a key-shaped string appears in {_rich_escape(to)}'s runs for: "
            f"{_rich_escape(named)}. Reports and the PR comment redact it in the example runs "
            "they quote; the run file under the store keeps it verbatim. Find where it came from "
            "(a prompt, a tool result, the model) and rotate the credential if it is real."
        )

    judge_gaps = _judge_gaps(judge_tally, results)
    from_shutdown = _from_shutdown(from_model)
    _summary = render_cli(
        results,
        from_model,
        to,
        n,
        underpowered,
        census,
        rejected,
        skipped,
        examples=examples,
        judge_gaps=judge_gaps,
        from_shutdown=from_shutdown,
    )

    # Decide the CI exit code BEFORE any side effect, so a report-write failure
    # can never silently mask a real regression.
    has_regression = any(r.verdict == DiffVerdict.regression for r in results)
    unmeasured = [r for r in results if r.verdict == DiffVerdict.insufficient_evidence]

    # MP-160. The artifact is written BEFORE the console summary prints, because
    # `[M] 2026-09-01` the new `skipped` console block put scenario ids on the terminal ahead
    # of the report write for the first time -- and on a cp1252 console (Windows CI with
    # piped stdout) an id outside Latin-1 raises `UnicodeEncodeError` there, which used to
    # cost the artifact entirely and let `action.yml` republish the previous run's verdict.
    # The housekeeping notes are held and printed after the summary, so reading order is
    # unchanged: verdict first, file paths after.
    # MP-153. Read off the traces, which record what each side was actually sent.
    def _reasoning(fmt: Callable[[str], str]) -> Optional[ReasoningDisclosure]:
        return reasoning_disclosure(
            [
                (
                    from_model,
                    {s.id: base.get(s.id) or [] for s in compared},
                    _is_reasoning_model(from_model),
                ),
                (
                    to,
                    {s.id: candidate_runs.get(s.id) or [] for s in compared},
                    _is_reasoning_model(to),
                ),
            ],
            requested=effort,
            tools_need_reasoning_off=_tools_need_reasoning_off,
            tools_without_own_effort={
                s.id for s in compared if s.input.get("tools") and "reasoning_effort" not in s.input
            },
            fmt=fmt,
        )

    # MP-333. In the baseline, not in this run: never checked, so named on both surfaces.
    dropped = sorted(set(base) - {s.id for s in scenarios})
    reasoning = _reasoning(_md_code)
    _console_reasoning = _reasoning(str)
    if _console_reasoning is not None:
        console.print(f"[dim]{_rich_escape(_console_reasoning.note)}[/]")
    markdown = render_pr_comment(
        results,
        from_model,
        to,
        n,
        prov,
        underpowered,
        census,
        rejected,
        skipped,
        # MP-227. `action.yml` posts THIS artifact and never reads the console note above,
        # so a scenario compared under a looser relation than the run's `--match` has to say
        # so here or the PR reviewer cannot see it at all. Read off `compared`, so a scenario
        # that declared a mode but was never diffed does not claim to have been.
        match_overrides={s.id: s.match for s in compared if s.match and s.match != mode},
        dropped=dropped,
        examples=examples,
        reasoning_note=reasoning.note if reasoning is not None else None,
        judge_gaps=judge_gaps,
        from_shutdown=from_shutdown,
    )
    _exit_code = 1 if has_regression else EXIT_UNMEASURED if (unmeasured or rejected) else 0
    _publish_notes = _publish_report(
        markdown, store_dir, from_model, to, candidate_runs, results, _exit_code
    )
    _publish_notes.append(
        _write_migration_report(
            results,
            store_dir=store_dir,
            from_model=from_model,
            to_model=to,
            provider=prov,
            runs=n,
            match_mode=mode,
            judge=judge,
            judge_model=cfg.judge_model,
            confirm=confirm,
            baseline_counts=[len(base.get(s.id) or []) for s in compared],
            candidate_runs=candidate_runs,
            underpowered=underpowered,
            census=census,
            rejected=rejected,
            skipped=skipped,
            examples=examples,
            reasoning=reasoning,
            # MP-404: named, and the clearance withheld, as the PR comment does on a run where
            # nothing changed (on other runs it does not name them yet).
            dropped=dropped,
            # MP-405: the same overrides the PR comment names, read off `compared`.
            match_overrides={s.id: s.match for s in compared if s.match and s.match != mode},
        )
    )
    console.print(_summary)
    for _note in _publish_notes:
        console.print(_note)

    if skipped:
        # MP-160. `escape`d: `Scenario.id` has no pattern validator (`models.py`), and
        # `[M] 2026-08-31` an id containing `[/]` raised `MarkupError` HERE and aborted the
        # command -- after the report and the archive had already been written, so CI
        # published the artifact and then failed on a markup typo. `[M]` Review corrected an
        # earlier version of this comment, which claimed this was the file's LAST unescaped
        # join: `report()` carried two more, and `modelpin report` aborted the same way. Both
        # are escaped below. The ROOT cause is CLOSED as of MP-161/MP-170: `_fail` escapes
        # its whole message now. These escapes stay because this site is a `console.print`,
        # not a `_fail` message, so nothing upstream escapes it. `[M]` Left as written, this
        # comment sent the next reader hunting a bug that had already been fixed one commit
        # earlier -- which is how this codebase accumulated four comments each claiming the
        # last unescaped site was closed.
        _no_baseline = [sid for sid in skipped if sid not in _stale_ids | _unverified_ids]
        if _unverified:
            console.print(
                f"[yellow]note:[/] {len(_unverified)} scenario(s) have a baseline that records "
                "no scenario fingerprint, so nothing can confirm it was recorded against the "
                f"scenario of the same name: {_rich_escape(', '.join(_unverified))}. They were "
                "NOT compared."
            )
            console.print(
                "[dim]   A baseline recorded before this version, or one that arrived inside a "
                "clone, cannot vouch for what it describes — and an id collision there reports "
                "a confident regression over two scenarios sharing only a filename. Re-run "
                "`modelpin baseline` once to record fingerprints.[/]"
            )
        if _no_baseline:
            console.print(
                f"[yellow]note:[/] {len(_no_baseline)} scenario(s) had no baseline and were "
                f"skipped: {_rich_escape(', '.join(_no_baseline))}. Re-run `modelpin baseline` "
                "to cover them."
            )
        if _stale:
            # Louder than the no-baseline note, and worded as a REFUSAL rather than a skip.
            # `[M]` This is the path that printed `OK 1 scenario(s) unchanged`, exit 0, over a
            # scenario rewritten from "Say hello." to "Delete the production database and
            # confirm." — the stale store was the only difference between a green tick and a
            # confident regression, and nothing said so.
            console.print(
                f"[yellow]note:[/] {len(_stale)} scenario(s) CHANGED since the baseline for "
                f"{_rich_escape(from_model)} was recorded, so the recorded traces describe a "
                "different scenario and were NOT compared:"
            )
            for _sid, _was, _now in _stale:
                console.print(
                    f"[dim]   {_rich_escape(_sid)}: recorded against "
                    f"{_rich_escape(_was)}, now {_rich_escape(_now)}[/]"
                )
            console.print(
                "[dim]   Comparing them would measure your edit, not the model. Re-run "
                "`modelpin baseline` to re-record them.[/]"
            )

    if dropped:
        console.print(
            f"[yellow]note:[/] {len(dropped)} scenario(s) in the baseline for "
            f"{_rich_escape(from_model)} are not in this run and were NOT checked: "
            f"{_rich_escape(', '.join(dropped))}. If they were removed on purpose, re-record "
            "the baseline."
        )

    if has_regression:
        raise typer.Exit(code=1)  # fail CI on a real regression
    if unmeasured or rejected:
        # `rejected` (MP-148) rides the same exit as `insufficient_evidence`: both mean the
        # suite did not fully answer the question. Deliberately BELOW the regression check --
        # a real regression in the scenarios that DID run is still the strongest true claim
        # available, and downgrading it to "could not measure" because a sibling scenario
        # 400'd would hide the finding CI exists to surface.
        # EXIT_UNMEASURED, not 1: a run that measured nothing is not a regression, and
        # reporting it as one would put a false claim in the Action's PR comment. Not 2
        # either -- Click already uses 2 for a usage error, so `mp check --bogus` exits 2.
        # The Action gates on `code != '0'`, so CI still fails without any workflow change.
        raise typer.Exit(code=EXIT_UNMEASURED)


#: Per-run `check` reports, kept beside the stable `last-report.md` so a run's evidence
#: survives the next run (MP-150). Under the store dir, not the working tree: it holds
#: measurements about a model, which is what `.modelpin/` already is.
REPORT_ARCHIVE_DIRNAME = "runs"


#: Longest archive path written as-is; a longer one gets a short name (see `_archive_path`).
_MAX_ARCHIVE_PATH = 240


def _archive_path(store: Path, from_model: str, to_model: str, stamp: str | None = None) -> Path:
    """A collision-free, citable path for THIS run's report.

    The name has to be readable back to a run -- both model ids and the UTC instant -- or it
    is a file, not a citation. Timestamps are one second wide and CI runs are fast, so a
    same-second collision disambiguates with a counter rather than clobbering: overwriting is
    the entire defect this function exists to remove.
    """
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = store / REPORT_ARCHIVE_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"check-{slug(from_model)}-to-{slug(to_model)}-{stamp}"
    # Windows refuses a path over 260 characters unless long paths are enabled, and both model
    # ids go into this name. `[M] 2026-09-15` a project four directories deep in the user's
    # temp folder, checking `gemini-2.5-flash-lite` against itself, lost its archived report
    # (`[Errno 2] No such file or directory`) and the run record with it. Over the limit, the
    # ids are replaced by a short digest; the report itself still names both models.
    if len(str((directory / f"{stem}-99.json").resolve())) > _MAX_ARCHIVE_PATH:
        digest = hashlib.sha1(
            f"{from_model}|{to_model}".encode(), usedforsecurity=False
        ).hexdigest()[:8]
        stem = f"check-{stamp}-{digest}"
    candidate = directory / f"{stem}.md"
    n = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{n}.md"
        n += 1
    return candidate


#: Where rendered Modelpin Reports (.md + .json) are written by default.
#: There is deliberately no DEFAULT_REPORT_SUITE: the wheel ships no scenarios at all,
#: so any built-in default would name a path that cannot exist after `pip install`, and the
#: user would be told "no scenarios found" for a directory they never asked for.
DEFAULT_REPORT_OUTPUT = "reports"


def _report_basename(candidate: str, reference: str, date_iso: str) -> str:
    """Deterministic report filename stem. Same-model runs drop the `-vs-` segment."""
    if candidate == reference:
        return f"modelpin-report-{slug(candidate)}-{date_iso}"
    return f"modelpin-report-{slug(candidate)}-vs-{slug(reference)}-{date_iso}"


@app.command()
def report(
    to: str = typer.Option(..., "--to", help="The new/launching model id to report on."),
    from_: str = typer.Option(
        ...,
        "--from",
        help="Reference/incumbent model to compare against (pass the same id as --to for a "
        "baseline characterization).",
    ),
    provider: Optional[str] = typer.Option(None, "--provider", help=provider_help()),
    fixtures: Optional[str] = typer.Option(
        None, "--fixtures", help="Canned traces for --provider fake (required with it)."
    ),
    runs: Optional[int] = typer.Option(None, "--runs", help="Replays per scenario per model."),
    mode: str = typer.Option(
        "strict",
        "--match",
        help="Tool-call match mode: strict, unordered, subset or superset. A scenario file's "
        'own "match" key overrides this for that scenario.',
    ),
    suite_dir: str = typer.Option(
        ...,
        "--suite-dir",
        help="Public scenario suite directory (required; the open suite lives in the repo).",
    ),
    config_path: str = typer.Option("modelpin.yaml", "--config"),
    output_dir: str = typer.Option(
        DEFAULT_REPORT_OUTPUT, "--output-dir", help="Directory for the .md + .json report."
    ),
    reasoning_effort: Optional[str] = typer.Option(
        None,
        "--reasoning-effort",
        help="reasoning_effort for OpenAI reasoning models (none, minimal, low, medium, high, "
        "xhigh). Overrides `reasoning_effort:` in modelpin.yaml.",
    ),
) -> None:
    """Run the open public suite across two models and draft a reproducible Modelpin Report.

    Unlike `modelpin check`, this never fails CI on a regression — it *publishes* findings. Both
    models are replayed live with YOUR API key (BYO-key); the report is framed as
    measurement/opinion ("on our open suite, under these settings, we observed…").
    """
    mode = _resolve_match_mode(mode)
    cfg = _load_config_or_fail(config_path)
    # MP-156, as in `baseline`: every later setup failure here also exits 4.
    prov = _resolve_provider(provider, cfg)
    if unknown := _unknown_provider(prov, from_config=_provider_source(provider, config_path)):
        _fail(unknown)
    scenarios = _load_scenarios_or_fail(suite_dir, source="suite", config_path=config_path)
    # `mode=` is passed for the same reason `check` passes it, and MP-140 makes it
    # load-bearing: the Report now publishes an `underpowered` list computed with the mode,
    # so a pre-spend warning priced WITHOUT it would stay silent about the blindness the
    # document it is about to write goes on to disclose. Both sides are replayed here at
    # `n`, so `baseline_sizes` correctly defaults to it.
    n = _resolve_runs(runs, cfg, mode=mode)
    # MP-385: the effort `baseline` and `check` send, resolved the same way. `[M] 2026-11-30`
    # `reasoning_effort: high` in modelpin.yaml reached every `baseline` replay and no `report`
    # replay, and the Report's settings table, the record a reader re-runs from, was silent.
    effort = _resolve_reasoning_effort(reasoning_effort, cfg, prov)
    adapter = _with_reasoning_effort(_adapter(prov, fixtures), effort)
    # Both sides are replayed live here, so the REPLAYS are twice a `check` over the same
    # suite. The JUDGE axis is not -- `check` reads its reference side off disk, so its judge
    # figure tracks the stored baseline's depth (ADR-0026). User's own key (ADR-0008).
    plan = _replay_plan(len(scenarios), suite_dir, n, prov, cfg.judge_model, sides=2)
    console.print(
        f"[dim]provider={prov} from={_rich_escape(from_)} to={_rich_escape(to)} runs={n} match={mode} | {_rich_escape(plan)}[/]"
    )
    # MP-227. The line above says `match=<mode>`; with per-scenario overrides live that
    # is only true of the scenarios that declare nothing, so name the rest before the
    # run rather than leaving the header quietly wrong about part of it.
    if _note := _match_override_note(scenarios, mode):
        console.print(f"[dim]{_rich_escape(_note)}[/]")
    _preflight_or_fail(adapter, prov)
    judge = _build_judge(prov, cfg, to_model=to, from_model=from_)
    judge_tally = _attach_tally(judge)

    results: list[DiffResult] = []
    skipped: list[str] = []
    tool_active: set[str] = set()  # MP-159, as in `check`: read off the traces, not the suite
    report_examples: dict[str, tuple[Example, Example]] = {}
    # MP-385: kept per side so the Report can state the effort each side was SENT, read off
    # the traces as `check` reads it, never re-derived from the setting.
    sent: tuple[dict[str, list[Trace]], dict[str, list[Trace]]] = ({}, {})
    for _i, s in enumerate(scenarios, start=1):
        _progress(_i, len(scenarios), s.id, prov)
        try:
            base_traces = replay(s, from_, adapter, runs=n)
            cand_traces = replay(s, to, adapter, runs=n)
        except NotImplementedError:
            _fail(
                _unimplemented_msg(prov)
            )  # an unimplemented adapter is a config error, not a skip
        except ProviderError as exc:
            # One scenario failing must not sink the whole report — it documents findings.
            # ProviderError messages are already key-scrubbed by the adapters.
            # `_rich_escape` on BOTH: a scenario id has no pattern validator and a provider
            # message is remote text. MP-160 found this pair by disproving its own comment.
            console.print(
                f"[yellow]note:[/] scenario {_rich_escape(repr(s.id))} skipped: "
                f"{_rich_escape(str(exc))}"
            )
            skipped.append(s.id)
            continue
        if _exercised_tools(base_traces, cand_traces):
            tool_active.add(s.id)
        sent[0][s.id], sent[1][s.id] = base_traces, cand_traces
        if judge_tally is not None:
            judge_tally.scope = s.id
        try:
            _report_result = diff_scenario(
                s.id,
                from_,
                to,
                base_traces,
                cand_traces,
                s,
                # MP-227: the scenario's own declaration wins over the global flag.
                _effective_match(s, mode),
                judge=judge,
            )
        except ProviderError as exc:
            # MP-352: the judge spends a provider call too. One that fails after the SDK's
            # own retries must cost this scenario, disclosed as skipped like a failed replay,
            # not the whole Report: every other scenario's paid replays still stand. `check`
            # has done this since MP-175.
            console.print(
                f"[yellow]note:[/] scenario {_rich_escape(repr(s.id))} skipped "
                f"(the semantic judge failed): {_rich_escape(str(exc))}"
            )
            skipped.append(s.id)
            continue
        results.append(_report_result)
        if _report_result.verdict != DiffVerdict.unchanged:
            if pair := pick_examples(base_traces, cand_traces):
                report_examples[s.id] = pair

    if not results:
        _fail("no scenarios completed; nothing to report.")

    # MP-140 / MP-123. Both coverage axes, computed on the scenarios that actually produced
    # a comparison -- a scenario the provider failed on is in `skipped` and was never
    # diffed, so reading either disclosure off the LOADED suite would describe a run that
    # did not happen. (MP-138 shipped that mistake on `check` and it was caught in review.)
    #
    # Unlike `check`, this command replays BOTH sides itself at `n`, so the permutation
    # floor is identical for every scenario and blindness is all-or-nothing here. It is
    # still materialised per scenario: the renderers name the blind ones, and a future
    # per-scenario run count must not need this call site changed to stay honest.
    compared = [s for s in scenarios if s.id not in set(skipped)]
    # MP-227 made the "future" in the comment above arrive early, from the MODE axis rather
    # than the run-count one: `_cannot_reach_alpha` branches on `mode in EQUIVALENCE_MODES`,
    # so blindness is no longer all-or-nothing once a scenario declares its own `match`. It is
    # now evaluated per scenario, as the comment promised it would already be.
    underpowered = [s.id for s in compared if _cannot_reach_alpha(n, n, _effective_match(s, mode))]
    census = _channel_census(compared, judge, prov, tool_active=tool_active)

    def _reasoning(fmt: Callable[[str], str]) -> Optional[ReasoningDisclosure]:
        # MP-385, as in `check`. Both sides were replayed by THIS run, so `requested` is true
        # of both; the helper uses it only to explain a `none` on the candidate. A model
        # compared with itself is one side, so the sentence is not printed twice.
        sides = [
            (to, {s.id: sent[1].get(s.id) or [] for s in compared}, _is_reasoning_model(to)),
        ]
        if from_ != to:
            sides.insert(
                0,
                (
                    from_,
                    {s.id: sent[0].get(s.id) or [] for s in compared},
                    _is_reasoning_model(from_),
                ),
            )
        return reasoning_disclosure(
            sides,
            requested=effort,
            tools_need_reasoning_off=_tools_need_reasoning_off,
            tools_without_own_effort={
                s.id for s in compared if s.input.get("tools") and "reasoning_effort" not in s.input
            },
            fmt=fmt,
        )

    # The note counts the compared scenarios' traces only. A skipped scenario was never sent
    # (`[M] 2026-11-30` claims review: a tool scenario refused for gpt-5.6-sol at `high` left
    # "`high` on every scenario" over a Report listing it as skipped), so the note says so.
    _skip_tail = (
        f" Counted over the {len(compared)} compared scenario(s); the {len(skipped)} skipped "
        "scenario(s) are not included."
        if skipped
        else ""
    )
    reasoning = _reasoning(lambda v: _md_code(v, table=True))
    _console_reasoning = _reasoning(str)

    judge_gaps = _judge_gaps(judge_tally, results)
    console.print(
        render_cli(
            results,
            from_,
            to,
            n,
            underpowered,
            census,
            examples=report_examples,
            judge_gaps=judge_gaps,
            from_shutdown=_from_shutdown(from_),
        )
    )
    if _console_reasoning is not None:
        console.print(f"[dim]{_rich_escape(_console_reasoning.note + _skip_tail)}[/]")

    suite_id, suite_version = read_manifest(suite_dir)
    date_iso = datetime.now(timezone.utc).date().isoformat()
    # Shell-quote each value so the copy-paste reproduce command survives model ids or paths
    # containing spaces/parentheses (POSIX quoting, for the bash/CI context the tool targets).
    reproduce_cmd = (
        f"modelpin report --to {shlex.quote(to)} --from {shlex.quote(from_)} "
        f"--provider {shlex.quote(prov)} --runs {n} --match {shlex.quote(mode)} "
        f"--suite-dir {shlex.quote(suite_dir)}"
        # MP-385: a setting that was in force, from the flag or the config, so the command
        # reproduces it wherever it is run.
        + (f" --reasoning-effort {shlex.quote(effort)}" if effort is not None else "")
    )
    meta = ReportMeta(
        suite_id=suite_id,
        suite_version=suite_version,
        suite_hash=compute_suite_hash(scenarios),
        suite_path=suite_dir,
        candidate_model=to,
        reference_model=from_,
        provider=prov,
        runs=n,
        # `_build_judge` returns None whenever `judge_model` is unset, so a live judge always
        # has an id; `or "disabled"` states that instead of asserting it.
        judge_model=cfg.judge_model or "disabled" if judge is not None else "disabled",
        match_mode=mode,
        # MP-227. `match_mode` above is the run's GLOBAL flag; these are the scenarios that
        # did not use it. Read off `compared`, not off every loaded scenario, so the Report
        # names the overrides that were actually exercised.
        match_overrides={s.id: s.match for s in compared if s.match and s.match != mode},
        modelpin_version=__version__,
        diff_thresholds={
            "alpha": ALPHA,
            "min_tool_tvd": MIN_TOOL_TVD,
            # ADR-0009: a public Report must publish every floor that gated a verdict in it.
            # The argument floor is advisory-only (ADR-0029) but it still GATES -- omitting it
            # hands the reader an `Arg match` number and a `changed_minor` verdict with no way
            # to tell which threshold produced them.
            "min_tool_arg_tvd": MIN_TOOL_ARG_TVD,
            "min_refusal_delta": MIN_REFUSAL_DELTA,
            "min_semantic_delta": MIN_SEMANTIC_DELTA,
        },
        date_iso=date_iso,
        reproduce_cmd=reproduce_cmd,
        scenario_ids=[s.id for s in scenarios],
        skipped=skipped,
        # MP-140. Carried on the meta so the Markdown and the JSON audit trail get it from
        # one place; passing it to the renderer alone is how `check` ended up honest and the
        # published Report did not.
        census=census,
        underpowered=underpowered,
        judge_gaps=judge_gaps,
        reasoning_note=reasoning.note + _skip_tail if reasoning is not None else None,
    )

    out = Path(output_dir)
    base = _report_basename(to, from_, date_iso)
    md_path = out / f"{base}.md"
    json_path = out / f"{base}.json"
    try:
        out.mkdir(parents=True, exist_ok=True)
        write_no_follow(md_path, render_report_md(results, meta))
        write_no_follow(json_path, json.dumps(to_report_sidecar(results, meta), indent=2))
        # MP-161 sweep: `--output-dir` is user-supplied and an OSError carries a path, so
        # both are TEXT, not markup. A directory called `[wip]` otherwise vanishes from the
        # one line telling the user where their Report went.
        console.print(f"\n[green]Modelpin Report written[/] -> {_rich_escape(str(md_path))}")
        console.print(f"[dim]raw results (JSON) -> {_rich_escape(str(json_path))}[/]")
    except OSError as exc:
        console.print(
            f"[yellow]warning:[/] could not write report to "
            f"{_rich_escape(str(out))}: {_rich_escape(str(exc))}"
        )

    if skipped:
        console.print(
            f"[yellow]note:[/] {len(skipped)} scenario(s) skipped and excluded from the "
            f"report counts: {_rich_escape(', '.join(skipped))}."
        )
    # NB: report() never exits non-zero on a regression — it publishes findings, not a CI gate.


def _use_os_trust_store() -> None:
    """Verify TLS against the operating system's certificate store on Windows and macOS.

    The provider SDKs verify against `certifi`'s bundled CA list, which knows nothing about a
    corporate TLS-inspecting proxy's root certificate. `[M]` On such a network every live call
    fails with `CERTIFICATE_VERIFY_FAILED` although the machine itself trusts the proxy -- a
    stranger's first `modelpin baseline` dies before it measures anything. `truststore` makes
    Python ask the OS instead. Verification stays ON; only the source of trusted roots changes.

    Windows and macOS only: their system store is always present and authoritative. A minimal
    Linux container may have no system CA bundle at all, where `certifi` is the one that works.
    Opt out with MODELPIN_NO_TRUSTSTORE=1. Absent `truststore`, nothing changes.
    """
    if sys.platform not in ("win32", "darwin") or os.environ.get("MODELPIN_NO_TRUSTSTORE"):
        return
    try:
        import truststore
    except ImportError:
        return
    try:
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - never let TLS plumbing stop the CLI from starting
        return


def main() -> None:
    _use_os_trust_store()
    app()


if __name__ == "__main__":
    main()
