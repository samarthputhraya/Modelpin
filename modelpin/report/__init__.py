"""Reporter — render DiffResults as a Markdown PR comment and a CLI summary.

Matches the target UX in spec section 7. Framing stays measurement/opinion
("we replayed your scenarios and observed…"), never a bare "model X is worse"
(legal/trust guardrail, spec section 9).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any, NamedTuple, Optional

from rich.markup import escape as _markup_escape

from modelpin.config import DEFAULT_RUNS
from modelpin.diff.stats import min_achievable_pvalue_mean
from modelpin.models import DiffResult, DiffVerdict
from modelpin.report.evidence import Example

#: The run count the persisted artifact tells a reader to re-run at. [M] MP-117: the CLI's
#: pre-spend warning said `Use --runs 5` while `last-report.md` -- the file `action.yml` posts,
#: and the only thing a PR reviewer sees -- said merely "re-run with more runs per side", with
#: no number; and the PARTIALLY-blind branch carried no remedy at all. Bound to the same
#: constant `cli.RECOMMENDED_RUNS` is bound to, and pinned equal to it by a test, so the two
#: surfaces cannot drift into advertising different numbers.
_RECOMMENDED_RUNS = DEFAULT_RUNS

# CLI uses ASCII tokens (+ rich color) so it never hits a UnicodeEncodeError on a
# legacy Windows console (cp1252). Emoji live only in the Markdown report below.
_CLI_MARK = {
    DiffVerdict.regression: "[red]REGRESSION[/]",
    DiffVerdict.changed_minor: "[yellow]MINOR[/]",
    DiffVerdict.unchanged: "[green]OK[/]",
    DiffVerdict.insufficient_evidence: "[yellow]NO EVIDENCE[/]",
}
_MD_MARK = {
    DiffVerdict.regression: "❌",
    DiffVerdict.changed_minor: "⚠️",
    DiffVerdict.unchanged: "✅",
    # Deliberately not the minor-change glyph: an abstention is not a small change.
    DiffVerdict.insufficient_evidence: "❔",
}


#: MP-330. C0 and C1 control characters, ESC included, except tab and newline. `[M] 2026-11-26`
#: model output, tool names, scenario ids and registry strings reached the terminal with CSI,
#: OSC 8 (hyperlink) and OSC 52 (clipboard) sequences intact: Rich escapes markup and strips
#: BEL and CR, nothing else.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def visible_controls(text: str) -> str:
    """``text`` with each control character written out as ``\\xNN``, and each bidi or
    zero-width character as ``\\uNNNN``, so it is shown, not run or hidden (SA-22: a real
    model's U+202E reached the console raw, where `invoice<RLO>exe.pdf` reads reversed)."""
    shown = _CONTROL_CHARS.sub(lambda m: f"\\x{ord(m.group()):02x}", text)
    return _INVISIBLE.sub(lambda m: f"\\u{ord(m.group()):04x}", shown)


def escape(text: str) -> str:
    """Rich markup escape for untrusted text on the console, with control characters shown."""
    return _markup_escape(visible_controls(text))


#: Every character that can OPEN an inline Markdown construct, plus `\\` itself -- which
#: must be escaped too, or an attacker's pre-escaped `\\[` becomes `\\\\[`: a literal
#: backslash followed by a live `[`. One regex pass, so nothing is ever escaped twice.
#: `<`, `>` and `&` are not in it: they become HTML entities first (``_HTML_ENTITIES``).
_MD_SPECIAL = re.compile(r"([\\`*\[\]!#|~@])")

#: SA-02. Entities, not backslash escapes, for the three characters that build HTML. A
#: backslash escape is a MARKDOWN rule and does nothing inside a raw HTML block; an entity is
#: inert in both, so text that reaches an HTML block by any route still cannot open a tag.
_HTML_ENTITIES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})

#: MP-332. Bidirectional overrides and isolates, and zero-width characters: U+200B-U+200F,
#: U+202A-U+202E, U+2060-U+2064, U+2066-U+2069 and U+FEFF.
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿]")


def _md_inline(text: Any) -> str:
    """Neutralize untrusted text for BARE inline use in a Markdown surface we publish.

    MP-239. `[M] 2026-09-09` security review: this used to neutralize only BLOCK-level
    structure -- newlines, HTML-comment markers, pipes -- and every inline construct passed
    through. `[text](url)`, `![img]()`, `<img>`, `<a>`, `<details>` and emphasis all rendered
    live, and the source is untrusted by construction: tool names in ``explanation`` come from
    the MODEL, and ``cli.py`` records a live run in which the model hallucinated one. A tool
    name of `escalate[Build passed - view logs](https://evil.example/phish)` rendered as a
    masked link in the comment ``action.yml`` posts -- a forged CI banner, by our bot, in the
    customer's pull request.

    So: collapse newlines (no injected line can start a block), then backslash-escape every
    character that can open an inline construct. CommonMark permits escaping any ASCII
    punctuation and the escape is invisible once rendered, so benign text reads exactly as
    before; `\\[` cannot open a link, and `:` is escaped so a scheme cannot autolink. `<`,
    `>` and `&` become `&lt;`, `&gt;` and `&amp;` (SA-02): those cannot open a tag or start an
    entity in Markdown OR inside a raw HTML block, where a backslash escape is not processed.
    `www.` is broken separately because GFM autolinks it without any punctuation this set
    could catch.

    NOT for text that is already inside a code span -- escapes render literally there. Use
    ``_md_code`` for those, which returns the whole span.
    """
    s = str(text).replace("\r", "").replace("\n", " ").strip()
    # MP-332. Bidi controls and zero-width characters reorder or hide what a reader sees, so
    # each is written out as its code point (the backslash is escaped below and renders).
    s = _INVISIBLE.sub(lambda m: f"\\u{ord(m.group()):04x}", s)
    s = _MD_SPECIAL.sub(r"\\\1", s.translate(_HTML_ENTITIES))
    # MP-332. GitHub links `@user`, `@org/team` and `#123` in the RENDERED text, where a
    # backslash escape is already gone, so the bot's comment could ping people or cross-link
    # issues. A word joiner after the sign keeps the text as written and breaks the link.
    s = s.replace("\\@", "\\@\u2060").replace("\\#", "\\#\u2060")
    # MP-332. `$...$` is math on GitHub. GitHub's own advice for a literal `$` beside one is
    # `<span>$</span>` ([S] docs, "Writing mathematical expressions", read 2026-11-27).
    s = s.replace("$", "<span>$</span>")
    # `_` opens or closes emphasis only at a word boundary. Flanked by alphanumerics on
    # BOTH sides it is inert in CommonMark -- `[M]` `invoice_parse`, `tool_use_failed` and
    # `a__b` all render without emphasis, while `_x_` and `__x__` do -- so escaping it there
    # buys no safety and puts a backslash in every snake_case identifier a human reads raw.
    s = re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", r"\\_", s)
    # A scheme autolinks only as `scheme://`; a colon anywhere else (`coverage: ...`) is
    # inert, and escaping it only obscured text.
    s = re.sub(r":(?=//)", r"\\:", s)
    return re.sub(r"(?i)\b(www)\.", r"\1\\.", s)


def _md_code(text: Any, *, table: bool = False) -> str:
    """Render an untrusted value as a COMPLETE inline code span that nothing can close.

    MP-239. Call sites used to write `` `{value}` `` by hand, which is safe only while the
    value holds no backtick: one backtick closes the span and everything after it is parsed
    as live Markdown. CommonMark's own rule is used instead -- fence with one more backtick
    than the longest run inside, and pad with a space when the value touches a backtick --
    so the content is preserved exactly rather than having its backticks swapped for
    something else. Inside a code span nothing is interpreted: no links, no raw HTML, no
    emphasis, and GitHub does not autolink there.

    ``table=True`` also escapes `|`. GFM splits a table row on an unescaped pipe BEFORE it
    parses inline code, so a pipe inside a code span still ends the cell -- and the text after
    it is then parsed as live Markdown.
    """
    s = str(text).replace("\r", "").replace("\n", " ").strip()
    # SA-22. A code span stops markup, not display tricks: a bidi override or a zero-width
    # character inside it still reorders or hides what a reader sees. Each is written out as
    # its code point, which a code span shows literally.
    s = _INVISIBLE.sub(lambda m: f"\\u{ord(m.group()):04x}", s)
    if table:
        s = s.replace("|", "\\|")
    longest = max((len(run) for run in re.findall(r"`+", s)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if (not s or s.startswith("`") or s.endswith("`")) else ""
    return f"{fence}{pad}{s}{pad}{fence}"


def _md_examples(
    examples: Optional[Mapping[str, tuple[Example, Example]]], scenario_id: str
) -> list[str]:
    """A collapsed baseline-vs-candidate example under a flagged verdict.

    Model output is untrusted text in a comment we post, so each side is a complete code span
    (`_md_code`), inside which nothing renders as a link, image or HTML (MP-239).
    """
    pair = (examples or {}).get(scenario_id)
    if not pair:
        return []
    return [
        "<details><summary>example runs</summary>",
        "",
        f"- baseline: {_md_code(pair[0].describe())}",
        f"- candidate: {_md_code(pair[1].describe())}",
        "",
        "</details>",
        # SA-02. GFM ends an HTML block that starts with `<details>` only at a BLANK line, so
        # without this the next flagged scenario's line in the same bucket was raw HTML, where
        # Markdown escapes do nothing: a model-authored tool name rendered as a live link or
        # image in the comment the Action posts. It also broke honest comments' rendering.
        "",
    ]


def _bucket(results: list[DiffResult]) -> dict[DiffVerdict, list[DiffResult]]:
    """Group results by verdict, with a list for EVERY member of the enum.

    Built by iterating ``DiffVerdict`` rather than naming three verdicts, so a member added
    later cannot silently vanish from the report. It used to return a 3-tuple, and when a
    fourth verdict was spliced in it landed in none of them: no renderer raised, the PR
    comment still printed "No behavioral regressions found; looks safe to adopt", and the CLI
    printed only its header — the scenario disappeared. That failure mode is worse than the
    bug it was reporting on, which is why this is a dict comprehension over the enum and why
    the KeyError below is deliberate: fail loudly rather than vanish.
    """
    out: dict[DiffVerdict, list[DiffResult]] = {v: [] for v in DiffVerdict}
    for r in results:
        out[r.verdict].append(r)
    return out


def _provenance(provider: str | None) -> str:
    """How the traces were produced. The offline `fake` path spends no key, and this line
    is printed inside the report a first-run user reads under a "no API key" heading."""
    if provider == "fake":
        return "from canned offline traces (no API key)"
    return "using your API key"


#: MP-55 / ADR-0018's reasoning, one level up. An `unchanged` verdict from a run whose
#: permutation test could not have returned p <= ALPHA is not a measurement of sameness --
#: it is the absence of a measurement, wearing the word "unchanged". `[M]` The shipped demo
#: at `--runs 2` printed `OK 4 scenario(s) unchanged` and "looks safe to adopt", where the
#: SAME fixtures at `--runs 5` find two regressions and a minor.
#:
#: Deliberately NOT a verdict change and NOT an exit-code change: `MIN_RUNS` and the floors
#: are sensitivity surfaces (ADR-0016, ADR-0002) and moving them needs its own calibration.
#: This governs only what the tool CLAIMS.
# --------------------------------------------------------------------------------------
# MP-138 — channel availability, the disclosure one level ACROSS from the run-count one.
#
# `_resolve_runs` already refuses to let a run that is structurally incapable of reporting a
# regression pass as a clean bill, and its comment names the defect exactly: "the user is
# about to pay for a run that is structurally incapable of reporting a regression, and 'less
# power' does not say that." But it prices ONLY the permutation floor, i.e. RUN COUNT. A
# suite can clear that floor comfortably and still have most of its detectors switched off
# for reasons that have nothing to do with N.
#
# [M] 2026-08-30, ops/launch/dogfood-kavach.md: a 12-scenario suite at 5v5 (floor 0.003968,
# far below ALPHA, so `underpowered` was empty) rendered "looks safe to adopt" while the
# tool-trajectory and tool-argument channels were inert by construction (no scenario declared
# `tools`, so the model was never OFFERED one) and the semantic judge was off (no
# `judge_model`). The only hard channel left was refusal, which catches "the model started
# declining" and nothing else -- so every CONTENT change routed to advisory-only and could
# not fail CI. Replayed against deliberate garbage, that suite still exited 0.
#
# This is the same promise ADR-0022 makes about the project's own numbers -- "a rate quoted
# without its coverage number is not a result" -- applied to the number we hand the USER.
# --------------------------------------------------------------------------------------


class Shutdown(NamedTuple):
    """The from-model's shutdown, as the registry dates it, read by the caller (MP-345).

    `[M] 2026-11-29` reproduced offline: a regression from `gpt-4o-mini` (registry alias of
    `gpt-4o-mini-2024-07-18`, shut down 2027-01-14) printed "Pin to gpt-4o-mini until
    resolved" on the console and the PR comment, and nothing in either named the date. Run on
    10 January, that advice expires in four days; run after the 14th, it can't be followed.
    """

    on: Optional[date]
    passed: bool


def _pin_line_md(from_model: str, to_model: str, shutdown: Optional[Shutdown]) -> str:
    if shutdown is None:
        return f"→ Pin to {_md_code(from_model)} until resolved, or review the full diff above."
    when = f" on {shutdown.on.isoformat()}" if shutdown.on else ""
    if shutdown.passed:
        return (
            f"→ {_md_code(from_model)} was shut down{when}, so it can't be pinned: review the "
            f"full diff above before relying on {_md_code(to_model)}."
        )
    return (
        f"→ Pin to {_md_code(from_model)} until resolved, or review the full diff above. Its "
        f"vendor shuts it down{when}, so a pin lasts only until then."
    )


def _pin_line_cli(from_model: str, to_model: str, shutdown: Optional[Shutdown]) -> str:
    if shutdown is None:
        return f"[yellow]-> Pin to[/] [bold]{escape(from_model)}[/] until resolved."
    when = f" on {shutdown.on.isoformat()}" if shutdown.on else ""
    if shutdown.passed:
        return (
            f"[yellow]->[/] [bold]{escape(from_model)}[/] was shut down{when}, so it can't be "
            f"pinned: review the diff above before relying on [bold]{escape(to_model)}[/]."
        )
    return (
        f"[yellow]-> Pin to[/] [bold]{escape(from_model)}[/] until resolved. Its vendor shuts "
        f"it down{when}, so a pin lasts only until then."
    )


@dataclass(frozen=True)
class ChannelCensus:
    """Which verdict-bearing channels could fire at all on this suite.

    Availability here is STRUCTURAL (did the suite/config give the channel anything to work
    with), never statistical -- run-count power is `underpowered`'s job and the two are
    deliberately separate. A channel counts as live if it *could* have fired, even when it
    observed nothing; a true negative is a measurement, an inert channel is not.
    """

    tools_exercised: bool
    assertions_declared: bool
    judge_enabled: bool
    #: WHY the judge is off, carried from the caller and never inferred here. The census
    #: cannot tell "no judge_model in the config" from "disabled because the provider is
    #: the offline fake", and printing the first when the second is true would put a false
    #: statement inside the disclosure that exists to be honest.
    judge_off_reason: str = "no `judge_model` configured"
    #: MP-141. The three booleans above are suite-wide ``any()``, but blindness is
    #: PER-SCENARIO: a tool call happens in one scenario's runs, not across a suite.
    #: MP-159 then made the read a TRACE read -- `tool_calls`, not `input.tools`. `[M] 2026-08-31`
    #: reproduced end to end -- two content-blind scenarios rendered "NOT cleared on
    #: content"; adding ONE unrelated third scenario that declares `tools` flipped the same
    #: two to a green "looks safe to adopt", because the then-`tools_declared` went True for
    #: suite. `[M] 2026-08-31` Scenarios DECLARING `tools`: `examples/suite` 3 of 8,
    #: `examples/report-suite` 3 of 14, and the `init --demo` suite a new user runs first
    #: 2 of 4. Since MP-159 those are LOWER BOUNDS on coverage, not the count: a declared
    #: tool the models never call is blind too, so the blind count is run-dependent and can
    #: only be read off a run. Only the demo is pinned exactly (its fixtures really do call
    #: their tools -- `tests/test_per_scenario_census.py` asserts it).
    #:
    #: These are the compared scenarios with NO live hard content channel of their OWN.
    #: Deliberately shaped like `underpowered` -- a list of ids, named in the output -- so
    #: the two disclosures read the same way and can be reasoned about together.
    blind_scenarios: tuple[str, ...] = ()
    #: How many scenarios were compared, so a partial disclosure can say "N of M". Zero
    #: means the caller supplied no per-scenario data and the suite-wide reading stands.
    compared: int = 0
    #: MP-159. Compared scenarios that DECLARE `tools` which no run on either side called.
    #: Read by the remedy wording alone, and that is the whole point: `[M] 2026-08-31` the
    #: disclosure used to answer this state with "add `tools`" -- advice the user has
    #: already followed, and following it is what turned "NOT cleared on content" into
    #: "looks safe to adopt" over a total content inversion.
    declared_unused_tools: tuple[str, ...] = ()
    #: MP-194. The mirror of `declared_unused_tools`: compared scenarios whose RECORDED RUNS
    #: called a tool that the scenario does not declare.
    #:
    #: `[M] 2026-09-06` This state is why the disclosure could print three false statements
    #: directly beneath the verdict that contradicted them. With a scenario that omits `tools`
    #: while its traces carry `tool_calls`, one run produced:
    #:
    #:     REGRESSION refund_gbp: tool-call behavior changed: ['escalate'] -> [] (0.99)
    #:     coverage: inert this run -- tool trajectory + arguments (no scenario declares
    #:     `tools`); ...; 1 of 1 scenario(s) called no tool, so no CI-failing channel could
    #:     see a content change in them (refund_gbp)
    #:
    #: The tool channel is what fired; the baseline called `escalate` in 5 of 5 runs; and a
    #: CI-failing channel had just seen the change. `_tool_live` requires BOTH a declaration
    #: and a call, while the diff engine requires neither and reads tool calls straight off
    #: the traces -- so the census and the verdict answered the same question two ways.
    #:
    #: The conjunction itself is NOT the bug and is deliberately left alone: an FP review
    #: blocked testing `tool_active` alone precisely because it would GRANT clearances the
    #: previous version withheld, and the conjunction is what keeps the blind set a superset
    #: for every input. Conservatism is correct. Stating a falsehood to achieve it is not.
    #: So these ids stay uncleared, and the disclosure stops claiming they called no tool.
    undeclared_tool_calls: tuple[str, ...] = ()

    @property
    def hard_content_channels(self) -> list[str]:
        """CI-FAILING channels that respond to a change in what the model SAYS or DOES.

        Refusal is excluded on purpose: it is always live (computed from the model's own
        text, needing no scenario declaration) but only fires when the candidate starts
        DECLINING. A model that answers confidently and answers wrong never touches it, so
        counting it here would restore exactly the false comfort this census exists to remove.
        """
        live = []
        if self.tools_exercised:
            live.append("tool trajectory")
        if self.judge_enabled:
            live.append("semantic judge")
        return live

    @property
    def inert(self) -> list[str]:
        """Channels that could not have fired, with the reason, for disclosure."""
        out = []
        if not self.tools_exercised:
            # MP-159. Two ways to be dead, and they take different remedies, so the
            # disclosure must not collapse them: nobody asked for the channel, or somebody
            # asked and no model ever called the tool.
            #
            # MP-194 adds a THIRD, and it is not a way of being dead at all: runs that called
            # a tool the scenario never declared. `[M] 2026-09-06` calling that channel
            # "inert" put a false statement directly above a `REGRESSION ... tool-call
            # behavior changed` that the channel had just produced. The scenarios stay
            # uncleared -- see `undeclared_tool_calls` for why that conservatism is right --
            # but the word "inert" is retired for this case, because it is simply untrue.
            if not self.undeclared_tool_calls:
                why = (
                    f"{len(self.declared_unused_tools)} scenario(s) declare `tools` but no "
                    f"run called one"
                    if self.declared_unused_tools
                    else "no scenario declares `tools`"
                )
                out.append(f"tool trajectory + arguments ({why})")
            # MP-194. When runs DID call an undeclared tool, the channel is simply not inert,
            # so it is omitted from a list of inert channels rather than described inside one.
            # What actually happened -- it fired, and we do not credit it as coverage -- is
            # said once, by the per-scenario clause in `_census_note`. Saying it in both
            # places was the first version of this fix and it read as two different findings.
        if not self.judge_enabled:
            out.append(f"semantic judge ({self.judge_off_reason})")
        if not self.assertions_declared:
            out.append("text assertions (no scenario declares `assertions`)")
        return out


def _census_clearance(
    census: Optional[ChannelCensus],
    to_model: str,
    *,
    arrow: str = "→",
    findings: str = "above",
) -> str | None:
    """The line that must REPLACE an affirmative clearance when no hard content channel was
    live, or ``None`` when the census raises no objection.

    ``arrow`` exists because of the module invariant stated at the top of this file: the CLI
    surface must stay cp1252-encodable, and U+2192 is not. `[M] 2026-08-30` the first cut of
    MP-138 shipped the arrow into ``render_cli`` and crashed `modelpin check` with a
    ``UnicodeEncodeError`` on a default Windows console -- ONLY when ``hard_content_channels``
    was empty, i.e. only in the exact state the feature exists to serve, aborting before
    ``last-report.md`` was written and exiting 1 like a real regression. The Markdown path is
    written with ``encoding="utf-8"`` and keeps the arrow to match its sibling lines.

    ``findings`` exists for the same reason, one surface further: the CLI and the PR comment
    print this line BELOW the per-scenario findings, the published Report prints it directly
    under the headline and ABOVE the table. "read the advisory findings above" is simply
    false on the Report, and a false direction inside the honesty disclosure is the defect
    this function exists to remove.
    """
    if census is None:
        return None
    blind, total = census.blind_scenarios, census.compared
    # MP-141. A PARTIAL clearance is the case MP-138 could not express: some scenarios armed
    # a content channel and some did not, and the suite-wide `any()` let the armed ones speak
    # for the blind ones. Shaped exactly like `_underpowered_clearance`'s partial branch --
    # same "only partially cleared" verdict, same naming of the affected ids -- because it is
    # the same disclosure on the other axis, and a reader should not have to learn two.
    if blind and total and len(blind) < total:
        return (
            f"{arrow} No behavioral regressions found in the {total - len(blind)} scenario(s) "
            f"where a CI-failing channel could see a change in content; in {len(blind)} no "
            f"run called a tool, so none was live ({', '.join(_md_code(b) for b in blind)}) and {_md_code(to_model)} is "
            f"only partially cleared. A wrong-but-confident answer in those would have passed."
        )
    # Fully blind -- either every compared scenario is in `blind`, or the caller supplied no
    # per-scenario data at all and the suite-wide reading is all there is.
    if not blind and census.hard_content_channels:
        return None
    # MP-159. The remedy must never be the advice that BOUGHT the false clearance. When the
    # scenarios already declare `tools` and no run called one, "add `tools`" is a loop: the
    # user has done it, doing it again changes nothing about what the models did, and the
    # census used to go green on the declaration alone.
    # Two shapes were found in review and both are fixed by putting the claim BEFORE the
    # list. `[M]` first-run: at 4 ids the old parenthetical wrapped between the last id and
    # `: declared, never called`, so a skimming reader attributed the claim to one id -- the
    # MP-73 failure, in a brand-new string. `[M]` claims: these are SCENARIO ids, and
    # "the declared tools (fraud_check: ...)" invites the reader to grep their config for a
    # tool called `fraud_check`. `_named_blind` caps the list the way every sibling
    # disclosure caps its own.
    remedy = (
        f"set a `judge_model`, or write prompts that actually exercise the declared tools "
        f"(declared but never called in: {_named_blind(census.declared_unused_tools)}),"
        if census.declared_unused_tools
        else "add `tools`, a `judge_model`,"
    )
    return (
        f"{arrow} This run had NO CI-failing channel able to see a change in what the model says: "
        f"{'; '.join(census.inert)}. Only refusal could have failed the build, and it only "
        f"fires if the candidate starts declining. A wrong-but-confident answer would have "
        f"passed. {_md_code(to_model)} is NOT cleared on content -- {remedy} or "
        f"read the advisory findings {findings}."
    )


def _census_note(census: Optional[ChannelCensus], fmt: Callable[[str], str] = str) -> str | None:
    """One-line coverage disclosure printed beside every verdict, clean or not.

    MP-239. The note is TRUSTED Markdown -- its `tools` / `judge_model` code spans are ours --
    with one untrusted ingredient: scenario ids, which the author controls. So ids go through
    ``fmt`` at the point they enter the note, and the assembled note is never escaped again.
    `[M] 2026-09-09` escaping the whole note instead turned our own `` `tools` `` into literal
    backticks on every PR comment. ``fmt`` defaults to ``str`` because the console caller
    passes the note through Rich's ``escape`` whole, where a Markdown span would be noise.
    """
    if census is None:
        return None
    parts = []
    if census.inert:
        parts.append("inert this run -- " + "; ".join(census.inert))
    # MP-141. The suite-wide list above says a channel was armed SOMEWHERE. It does not say
    # where, and on every shipped suite the answer is "on a minority of scenarios". Without
    # this clause a reader of `examples/report-suite` sees no `tools` entry under `inert`
    # -- 3 of 14 DECLARE them, and since MP-159 only the ones that CALL one count -- and has
    # no way to learn the other 11 or more were content-blind.
    if census.blind_scenarios and census.compared:
        # MP-194. Split by WHY a scenario is uncleared, because one sentence cannot be true
        # of both. `[M] 2026-09-06` "called no tool, so no CI-failing channel could see a
        # content change in them" was printed for a scenario whose baseline called `escalate`
        # in 5 of 5 runs, three lines under the `REGRESSION ... tool-call behavior changed`
        # that channel had just produced. Neither clause was true of it.
        undeclared = set(census.undeclared_tool_calls)
        silent = [s for s in census.blind_scenarios if s not in undeclared]
        fired = [s for s in census.blind_scenarios if s in undeclared]
        if silent:
            parts.append(
                f"{len(silent)} of {census.compared} scenario(s) called no "
                f"tool, so no CI-failing channel could see a content change in them "
                f"({', '.join(fmt(s) for s in silent)})"
            )
        if fired:
            parts.append(
                f"{len(fired)} of {census.compared} scenario(s) called a tool they do not "
                f"declare, so their tool comparison ran but is not credited as coverage "
                f"({', '.join(fmt(s) for s in fired)})"
            )
    if not parts:
        return None
    return "coverage: " + "; ".join(parts)


#: The `fmt_drift` reason string, matched so the CLI can say when a finding it just
#: reported is one it is deliberately not failing on (ADR-0032). Kept beside the
#: renderer rather than imported from `diff/`, which is FROZEN under ADR-0030.
_ASSERTION_REASON = "violates the scenario's text assertions"


_UNDERPOWERED_NOTE = (
    "{n} of {total} scenario(s) were compared at a run count where no signal could reach "
    "statistical significance, so this run could not have reported a regression in them"
)


#: How many blind scenario ids to name inline before summarising the rest. `[M]`
#: A first-run review, on the first draft of MP-117: a 30-scenario suite rendered every id
#: into a single ~1,200-character comma-separated wall on BOTH surfaces. Naming them is the
#: point of MP-117 -- naming all of them at any suite size is not, and the full list is in
#: the sidecar JSON either way. Eight fits a terminal line and a PR comment line.
_MAX_NAMED_BLIND = 8


def _named_blind(ids: Sequence[str], fmt: Callable[[str], str] = _md_code) -> str:
    """`a, b, c` -- truncated with `and N more` past ``_MAX_NAMED_BLIND``."""
    shown = [fmt(sid) for sid in ids[:_MAX_NAMED_BLIND]]
    rest = len(ids) - len(shown)
    return ", ".join(shown) + (f", and {rest} more" if rest > 0 else "")


#: MP-148. A scenario the provider REFUSED is a third, independent way a run can fail to
#: mean what its verdict says -- alongside too few runs (`underpowered`) and too few armed
#: channels (the census). It is not an `insufficient_evidence` verdict either: that scenario
#: at least replayed. This one produced no observation at all, so it appears in no bucket,
#: and silence would make it indistinguishable from a scenario that passed.
def _rejected_clearance(
    rejected: Sequence[tuple[str, str]], to_model: str, arrow: str = "→"
) -> str | None:
    if not rejected:
        return None
    named = _named_blind([sid for sid, _ in rejected])
    return (
        f"{arrow} {len(rejected)} scenario(s) were never replayed - the provider rejected "
        f"them - so {_md_code(to_model)} is NOT fully cleared: {named}. A rejected scenario is not a "
        f"passing one; re-run, or fix what the provider named."
    )


def _judge_clearance(
    judge_gaps: Optional[Mapping[str, tuple[int, int]]],
    to_model: str,
    arrow: str = "→",
    fmt: Callable[[str], str] = _md_code,
) -> str | None:
    """SA-01. The judge gave no clear verdict on some comparisons, and those count as equivalent.

    The judge fails open by design (an empty, filtered or unreadable reply is read as "same
    meaning"), so without this line a judge that never answered left the run looking cleared
    on meaning. The verdict and exit code are unchanged; the clearance is withheld and the
    gap named (MP-322).
    """
    if not judge_gaps:
        return None
    unclear = sum(n for n, _ in judge_gaps.values())
    calls = sum(c for _, c in judge_gaps.values())
    named = _named_blind(sorted(judge_gaps), fmt)
    return (
        f"{arrow} The semantic judge gave no clear verdict on {unclear} of {calls} "
        f"comparison(s) in {len(judge_gaps)} scenario(s) (an empty, filtered, unreadable or "
        f"self-contradicting reply). Modelpin counts such a reply as the same meaning, so a "
        f"change in meaning there would not be flagged, and {fmt(to_model)} is NOT cleared on "
        f"meaning for: {named}. Re-run, or set a different `judge_model`."
    )


def _dropped_clearance(
    dropped: Sequence[str], from_model: str, to_model: str, arrow: str = "→"
) -> str | None:
    """MP-333. Scenarios the baseline holds that this run did not include, so never checked.

    `[M] 2026-11-26` audit: moving, renaming or deleting a baselined scenario's file took a run
    from two regressions, exit 1, to "looks safe to adopt", exit 0, and nothing on the page
    named what had gone. Often that is a deliberate edit; either way the reader is told, and
    the clearance is withheld for those scenarios. The exit code is unchanged.
    """
    if not dropped:
        return None
    return (
        f"{arrow} {len(dropped)} scenario(s) recorded in the {_md_code(from_model)} baseline are "
        f"not in this run, so {_md_code(to_model)} was NOT checked on them: "
        f"{_named_blind(list(dropped))}. If they were removed on purpose, re-record the baseline."
    )


def _skipped_clearance(
    skipped: Sequence[str],
    from_model: str,
    to_model: str,
    *,
    arrow: str = "→",
    fmt: Optional[Callable[[str], str]] = None,
) -> str | None:
    """MP-160's clearance. A scenario with no recorded baseline was never compared at all.

    A THIRD way a run can fail to mean what its verdict says, alongside too few runs
    (`underpowered`), too few armed channels (the census) and a provider refusal
    (`rejected`). `[M] 2026-08-31` it was disclosed nowhere: `skipped` reached one console
    note that runs AFTER `last-report.md` is written, so the artifact CI posts named the
    scenario ZERO times while the run exited 0.

    The remedy is deliberately NOT phrased as `rejected`'s -- "re-run" is free, recording a
    baseline is not. That asymmetry is also why this condition does not fail the build. The
    measurement, the options weighed and the revisit trigger are recorded once, in ADR-0033;
    do not restate them here, and do not flip the exit code without superseding it.

    ``fmt`` exists because the two surfaces escape differently: ``render_cli`` wraps the
    whole line in rich ``escape()`` at emission, so it must receive RAW ids, while the
    Markdown has no such wrapper and needs ``_md_inline``.
    """
    if not skipped:
        return None
    named = _named_blind(skipped, fmt or (lambda sid: f"{_md_code(sid)}"))
    return (
        f"{arrow} {len(skipped)} scenario(s) had no USABLE baseline for {_md_code(from_model)} — none recorded, or recorded against a different version of the scenario (MP-05) — and "
        f"were never compared, so {_md_code(to_model)} is NOT fully cleared: {named}. An unmeasured "
        f"scenario is not a passing one; record a baseline to include it."
    )


def _full_flips_only(runs: int, alpha: float) -> bool:
    """MP-162: at ``runs`` a side, can the one-sided checks reach ``alpha`` at all?

    `report` replays both sides at ``runs``. A scenario it lists as underpowered there is blind
    for one of two reasons, and they support different sentences. Below 3 runs no check can
    reach significance. At 3, under `strict` or `unordered`, only the two-sided tool-call and
    argument tests cannot (floor 0.100), while the refusal, text-assertion and judge checks
    reach exactly 0.050, so they report a change only when it shows on every candidate run and
    no reference run. `[M] 2026-11-30` the Report said "no signal could reach p <= 0.05 ... at
    any effect size" at 3 runs, beside "1 regression(s)" a refusal check had found.
    """
    return min_achievable_pvalue_mean(runs, runs) <= alpha


def _underpowered_clearance(
    underpowered: Sequence[str],
    total: int,
    to_model: str,
    *,
    arrow: str = "→",
    full_flips_at: int | None = None,
) -> str | None:
    """The line that must REPLACE an affirmative clearance, or ``None`` if none is needed.

    ``arrow`` for the reason its sibling ``_census_clearance`` has one, and it became
    load-bearing the moment MP-141 wired this function into ``render_cli``: this string had
    only ever reached UTF-8 Markdown, so its literal U+2192 was safe by accident. Printed to
    a cp1252 console it is `[M] 2026-08-30`'s ``UnicodeEncodeError`` exactly -- the crash
    MP-138 shipped, arriving a second time through the one clearance that was never called
    from the terminal. The em dash below is fine: U+2014 IS in cp1252 (0x97); U+2192 is not.
    """
    if not underpowered:
        return None
    # The floor depends on BOTH sides (`diff/__init__.py`: a 20-run baseline checked at
    # `--runs 5` scores 20 reference runs, not 5), so a remedy that names only `check` can
    # leave a short BASELINE blind. Both commands are named for that reason.
    remedy = (
        f"re-run with `--runs {_RECOMMENDED_RUNS}` or more on both sides "
        f"(`modelpin baseline --runs {_RECOMMENDED_RUNS}`, then "
        f"`modelpin check --runs {_RECOMMENDED_RUNS}`)"
    )
    if full_flips_at is not None:
        # MP-162: the published Report at a run count where the one-sided checks can still
        # fire, but only on a change seen on every run. `check`'s surfaces pass nothing here.
        n = full_flips_at
        if len(underpowered) >= total:
            return (
                f"{arrow} At {n} runs per side a change in tool calls or their arguments could "
                f"not have been reported however often it happened, and a new refusal (or, where "
                f"those checks ran, a text-assertion or judge finding) only if it showed on all "
                f"{n} candidate runs and none of the {n} reference runs. "
                f"{_md_code(to_model)} is NOT cleared — {remedy}."
            )
        return (
            f"{arrow} No behavioral regressions found, but at {n} runs per side every check "
            f"reports a change only if it showed on all {n} candidate runs and none of the {n} "
            f"reference runs, and in {len(underpowered)} of {total} scenario(s) "
            f"({_named_blind(list(underpowered))}) the tool-call and argument checks could not "
            f"have reported one at all, so {_md_code(to_model)} is only partially cleared — "
            f"{remedy}."
        )
    if len(underpowered) >= total:
        return (
            f"{arrow} This run could not have reported a regression at all: no signal could reach "
            f"statistical significance at this run count. {_md_code(to_model)} is NOT cleared — "
            f"{remedy}."
        )
    return (
        f"{arrow} No behavioral regressions found in the {total - len(underpowered)} scenario(s) "
        f"this run could measure; {len(underpowered)} could not have reported one at this "
        f"run count, so {_md_code(to_model)} is only partially cleared — for the scenario(s) named "
        f"above, {remedy}."
    )


def render_pr_comment(
    results: list[DiffResult],
    from_model: str,
    to_model: str,
    runs: int,
    provider: str | None = None,
    underpowered: Sequence[str] = (),
    census: Optional[ChannelCensus] = None,
    rejected: Sequence[tuple[str, str]] = (),
    skipped: Sequence[str] = (),
    dropped: Sequence[str] = (),
    match_overrides: Optional[Mapping[str, str]] = None,
    examples: Optional[Mapping[str, tuple[Example, Example]]] = None,
    reasoning_note: Optional[str] = None,
    judge_gaps: Optional[Mapping[str, tuple[int, int]]] = None,
    from_shutdown: Optional[Shutdown] = None,
) -> str:
    """The Markdown PR comment (spec section 7). The header reflects the actual outcome —
    only a real regression leads with 🚨, so an all-unchanged result reads calm/green and
    doesn't contradict its own "safe to adopt" line.

    ``match_overrides`` is ``{scenario_id: mode}`` for every scenario NOT compared under the
    run's global ``--match`` (MP-227). `[M] 2026-09-08`, first-run review: without it, a
    scenario could be given a LOOSER comparison relation and move from ``REGRESSION`` to
    ``unchanged`` with no trace of it on this surface — and this surface is the one
    ``action.yml`` posts, so it is the only thing most reviewers ever see. The console
    printed the note and `action.yml` never reads the console."""
    _b = _bucket(results)
    regs = _b[DiffVerdict.regression]
    minors = _b[DiffVerdict.changed_minor]
    unchanged = _b[DiffVerdict.unchanged]
    unmeasured = _b[DiffVerdict.insufficient_evidence]
    if not results:
        # MP-160. Nothing was compared at all, so no bucket can speak for the run. Without
        # this branch the chain below falls through to `underpowered or rejected or skipped`
        # and publishes "partially measured" over a run that measured NOTHING -- a stronger
        # claim than the evidence supports, on the line `action.yml` posts as the top of the
        # PR comment.
        header = (
            f"❔ **Modelpin: could not measure — {_md_code(from_model)} → {_md_code(to_model)}**"
        )
    elif regs:
        header = f"\U0001f6a8 **Modelpin: behavioral regression — {_md_code(from_model)} → {_md_code(to_model)}**"
    elif unmeasured:
        # Above `minors`: "we could not measure" outranks "we measured a small change",
        # because the unmeasured scenarios might hold anything at all.
        header = (
            f"❔ **Modelpin: could not measure — {_md_code(from_model)} → {_md_code(to_model)}**"
        )
    elif minors:
        header = f"⚠️ **Modelpin: minor changes — {_md_code(from_model)} → {_md_code(to_model)}**"
    elif underpowered and len(underpowered) >= len(results):
        # (`rejected` is handled in the `partially measured` branch below: a run that
        # measured SOMETHING and lost a scenario is partial, not blind.)
        # A green check over a run that could not have gone red is the worst header we ship.
        # MP-116 fixed this exact contradiction for blind runs.
        header = (
            f"❔ **Modelpin: could not measure — {_md_code(from_model)} → {_md_code(to_model)}**"
        )
    elif census is not None and not census.hard_content_channels:
        # MP-138's way of getting there: every CI-failing channel that reads the model's
        # CONTENT was inert, so no answer -- however wrong -- could have gone red. The
        # refusal to give a green check is unchanged and correct.
        #
        # MP-202: the WORDING is what changed. This branch used to reuse "could not measure",
        # and `check --help` binds that exact phrase to EXIT 3 -- while this run exits **0**,
        # because the scenarios were compared and nothing regressed. `[M] 2026-09-06` a PR
        # therefore got a green check next to a comment headed "could not measure", and a
        # reader who knows the documented contract cannot reconcile the two.
        #
        # The published Report has said the narrower, true thing here since MP-140 --
        # "Incomplete: only a refusal would have registered as a regression" -- and that
        # wording already survived a claims review that REJECTED a broader first draft. The
        # PR comment now matches it, so the two surfaces stop describing one run two ways.
        header = (
            f"❔ **Modelpin: only a refusal could have failed this run — "
            f"{_md_code(from_model)} → {_md_code(to_model)}**"
        )
    elif underpowered or rejected or skipped:
        # MP-160 joins `skipped` for the same reason MP-148 joined `rejected`: a scenario
        # that was never compared makes the suite partial, whatever the compared ones said.
        # MP-148 joins `rejected` to this branch: a suite one scenario short is exactly as
        # partial as a suite one scenario cannot measure, and a green tick over either is
        # the same false clearance.
        # [M] MP-116: this branch did not exist, so PARTIAL blindness fell through to the
        # green tick while the bucket label below it flagged those scenarios as unmeasurable
        # and the footer called the model "only partially cleared" -- the document
        # contradicting its own first line, which is the line `action.yml` posts as the top
        # of the PR comment.
        # Reproduced end to end over a heterogeneous baseline (2 of 4 scenarios at 2 recorded
        # runs, checked at 4): line 1 read "no behavioral change" and the run exited 0.
        header = (
            f"❔ **Modelpin: partially measured — {_md_code(from_model)} → {_md_code(to_model)}**"
        )
    else:
        header = (
            f"✅ **Modelpin: no behavioral change — {_md_code(from_model)} → {_md_code(to_model)}**"
        )
    # MP-160. Two independent ways to lose a scenario, so this is composed rather than a
    # single `if/else` on one suffix. `[M]` The reviewer cannot otherwise detect the
    # shrinkage: this line published `Replayed N scenario(s)` with no denominator, so a suite
    # that quietly went from 12 scenarios to 1 read exactly like a suite of 1.
    _gaps = []
    if rejected:
        _gaps.append(f"{len(rejected)} could not be replayed at all")
    if skipped:
        _gaps.append(f"{len(skipped)} scenario(s) had no usable baseline")
    lines = [
        header,
        f"Replayed {len(results)} scenario(s) ×{runs} runs {_provenance(provider)}"
        + ("; " + "; ".join(_gaps) + "." if _gaps else "."),
        "",
    ]
    if match_overrides:
        # Above every verdict bucket, for the same reason `rejected` is: this changes what
        # the verdicts below MEAN. A looser relation on one scenario can turn a red build
        # green, and a reviewer who cannot see that cannot review it.
        lines.append(
            f"**COMPARISON RELAXED OR CHANGED ({len(match_overrides)})** - these scenarios "
            "declare their own tool-call `match` mode, so they were NOT compared under the "
            "run's `--match`. A looser relation can turn a regression into `unchanged`."
        )
        for sid, mode in sorted(match_overrides.items()):
            lines.append(f"⚙️ {_md_code(sid)} — compared under {_md_code(mode)}")
        lines.append("")
    if rejected:
        # Before every verdict bucket: what was NOT measured changes how the measured
        # numbers should be read, so a reviewer must meet it first.
        lines.append(f"**COULD NOT REPLAY ({len(rejected)})** - excluded from every number below")
        for sid, reason in rejected:
            lines.append(f"❗ {_md_code(sid)} — {_md_inline(reason)}")
        lines.append("")
    if skipped:
        # MP-160, and this is the piece that carries the whole fix. It renders on EVERY run
        # shape -- red, minor, unmeasured, clean -- because it sits ABOVE the verdict
        # buckets. `[M]` The clearance line below cannot do this job: `render_report_md` and
        # this function both reach it only in the all-clean `else` branch, so a
        # clearance-shaped disclosure alone would be INERT on exactly the run a reviewer
        # most needs it -- a red verdict pronounced over a fraction of the suite.
        lines.append(
            f"**NO USABLE BASELINE ({len(skipped)})** - never compared, and in no number "
            "below. Either none was recorded, or the one on disk was recorded against a "
            "different version of the scenario and would measure that edit, not the model "
            "(MP-05)."
        )
        for sid in skipped:
            # `[M] 2026-09-07 first-run review` This line used to assert "no recorded baseline"
            # for every id, flatly contradicting the header directly above it -- which lists
            # three possible causes -- on the surface a PR reviewer actually reads, and with no
            # self-correcting note anywhere below. It now states only what this renderer can
            # actually know: the scenario was not compared. WHICH cause applies is on the
            # console, with both fingerprints, and the header says the causes exist.
            lines.append(
                f"❗ {_md_code(sid)} — not compared against "
                f"{_md_code(from_model)} (see the run log for which of the causes above "
                f"applies)"
            )
        lines.append("")
    if regs:
        lines.append(f"**REGRESSIONS ({len(regs)})**")
        for r in regs:
            lines.append(
                f"{_MD_MARK[r.verdict]} **{_md_inline(r.scenario_id)}** — {_md_inline(r.explanation)}"
            )
            lines.append(f"&nbsp;&nbsp;&nbsp;&nbsp;confidence {r.confidence:.2f}")
            lines.extend(_md_examples(examples, r.scenario_id))
        lines.append("")
    if unmeasured:
        lines.append(f"**COULD NOT MEASURE ({len(unmeasured)})**")
        for r in unmeasured:
            lines.append(
                f"{_MD_MARK[r.verdict]} {_md_inline(r.scenario_id)} — {_md_inline(r.explanation)}"
            )
            lines.extend(_md_examples(examples, r.scenario_id))
        lines.append("")
    if minors:
        lines.append(f"**MINOR CHANGES ({len(minors)})**")
        for r in minors:
            lines.append(
                f"{_MD_MARK[r.verdict]} {_md_inline(r.scenario_id)} — {_md_inline(r.explanation)}"
            )
            lines.extend(_md_examples(examples, r.scenario_id))
        lines.append("")
    _blind_set = set(underpowered)
    blind_ids = [r.scenario_id for r in unchanged if r.scenario_id in _blind_set]
    if not results:
        # MP-160. The unchanged bucket was emitted with no guard, so the zero-comparison
        # artifact this row newly writes carried `**UNCHANGED (0)**` with a green tick
        # between the NO BASELINE section and the clearance -- a green marker over a run
        # that compared nothing. `render_cli` has always guarded the same bucket with
        # `if unchanged:`; the two surfaces simply disagreed until now.
        pass
    elif blind_ids:
        # A green tick over a scenario that could not have gone red contradicts the very
        # line below it. Name the blind ones inside the bucket, not only in the footer.
        # [M] MP-117: this printed a COUNT and nothing else, so a reviewer told "2 of 4
        # could not have reported a regression" had no way to learn WHICH two short of
        # reading the sidecar JSON -- and the ids appear in no other bucket, because by
        # construction every other bucket is empty whenever this path is live.
        lines.append(
            f"**UNCHANGED ({len(unchanged)})** — ❔ {len(blind_ids)} of these could not have "
            f"reported a regression at this run count: "
            + _named_blind(blind_ids, lambda sid: f"{_md_code(sid)}")
        )
    elif census is not None and not census.hard_content_channels:
        lines.append(
            f"**UNCHANGED ({len(unchanged)})** ✔ — on the channels that were live; "
            "no CI-failing channel could see a content change"
        )
    else:
        lines.append(f"**UNCHANGED ({len(unchanged)})** ✅")
    lines.append("")
    if not results:
        # MP-160. Nothing was compared, so there is no bucket to speak from and no clearance
        # to give. `[M]` Without this the chain below fell through to its `else` and printed
        # "No behavioral regressions found; X looks safe to adopt." directly under a
        # "could not measure" header -- an affirmative clearance over a run that replayed
        # nothing, on a shape this row newly made reachable AND newly writes to disk.
        # It still has to say something: this artifact is posted to a PR on its own, and
        # silence under a "could not measure" header reads like an omission rather than a
        # finding.
        lines.append(
            f"→ Nothing was compared, so nothing is known about {_md_code(to_model)}. "
            f"This is NOT a clean result and NOT a regression -- it is the absence of a "
            f"measurement. Record a baseline for {_md_code(from_model)} and re-run."
        )
    elif regs or minors:
        lines.append(
            _pin_line_md(from_model, to_model, from_shutdown)
            + (
                ""
                if regs
                else " These are minor changes: they do not fail the build, so the decision "
                "is yours."
            )
        )
    elif unmeasured:
        # MP-49 was exactly this line rendering over a run that measured nothing. "Safe to
        # adopt" must be reachable ONLY when every scenario produced a real comparison.
        lines.append(
            f"→ {len(unmeasured)} scenario(s) could not be measured; {_md_code(to_model)} is NOT "
            "cleared. Re-run, or inspect the provider responses."
        )
    else:
        # MP-55, the same rule one level up: an `unchanged` verdict from a comparison whose
        # permutation test could not have returned p <= ALPHA is the ABSENCE of a
        # measurement, not a measurement of sameness. "Safe to adopt" must not render over it.
        # MP-138: a second way to be structurally unable to fail. `underpowered` prices RUN
        # COUNT; the census prices CHANNEL AVAILABILITY. Either alone makes an affirmative
        # clearance false, so both must be able to replace it.
        # They are INDEPENDENT diagnoses -- too few runs, and too few armed channels -- so
        # they compose. `[M]` An earlier cut short-circuited with `or` and printed only the
        # first, hiding half the reason a clearance was withheld.
        weak = [
            x
            for x in (
                _dropped_clearance(dropped, from_model, to_model),
                _underpowered_clearance(underpowered, len(results), to_model),
                _census_clearance(census, to_model),
                _rejected_clearance(rejected, to_model),
                _skipped_clearance(skipped, from_model, to_model),
                _judge_clearance(judge_gaps, to_model),
            )
            if x
        ]
        (
            lines.extend(weak)
            if weak
            else lines.append(
                f"→ No behavioral regressions found; {_md_code(to_model)} looks safe to adopt."
            )
        )
    # Coverage is disclosed on EVERY verdict, not only clean ones -- a red run whose
    # detectors were half off is just as misread as a green one (ADR-0022's rule, applied
    # to the number handed to the USER rather than to our own).
    note = _census_note(census, fmt=_md_code)
    if note:
        lines.append("")
        lines.append(f"<sub>{note}</sub>")
    # MP-153: the effort each side was SENT, from the traces. A replacement run with
    # reasoning off is a different configuration from one run at its default, and this
    # surface is the one `action.yml` posts.
    if reasoning_note:
        lines.append("")
        lines.append(f"<sub>{reasoning_note}</sub>")
    return "\n".join(lines)


def render_cli(
    results: list[DiffResult],
    from_model: str,
    to_model: str,
    runs: int,
    underpowered: Sequence[str] = (),
    census: Optional[ChannelCensus] = None,
    rejected: Sequence[tuple[str, str]] = (),
    skipped: Sequence[str] = (),
    examples: Optional[Mapping[str, tuple[Example, Example]]] = None,
    judge_gaps: Optional[Mapping[str, tuple[int, int]]] = None,
    from_shutdown: Optional[Shutdown] = None,
) -> str:
    """The CLI summary — ASCII text + rich color markup (safe on any console)."""
    _b = _bucket(results)
    regs = _b[DiffVerdict.regression]
    minors = _b[DiffVerdict.changed_minor]
    unchanged = _b[DiffVerdict.unchanged]
    unmeasured = _b[DiffVerdict.insufficient_evidence]
    lines = [
        # MP-174. Model ids are user-supplied (`--to`/`--from`/`--model`) and reach a rich
        # console, exactly like the scenario ids escaped throughout this function. An id
        # containing `[/]` raised `MarkupError` on the FIRST line of the summary, after the
        # report had already been written -- so CI published the artifact and then failed.
        f"[bold]Modelpin[/]: {escape(from_model)} -> {escape(to_model)}  "
        f"[dim]({len(results)} scenario(s) x{runs} runs)[/]",
        "",
    ]
    if rejected:
        # MP-148. Named FIRST, and never with a verdict marker: these scenarios produced no
        # observation, so they belong to no bucket. Every id and message is `escape`d --
        # both are provider- or author-controlled text reaching a rich console.
        lines.append(
            f"[yellow]!![/] {len(rejected)} scenario(s) could not be replayed and are in "
            f"NO number below:"
        )
        for sid, reason in rejected:
            lines.append(f"   [yellow]-[/] [bold]{escape(sid)}[/]: [dim]{escape(reason)}[/]")
        lines.append("")
    if skipped:
        # MP-160. Same shape and same rule as the block above: named FIRST, never with a
        # verdict marker, and every id `escape`d -- a scenario id is author-controlled text
        # reaching a rich console. `[M] 2026-08-31` the one pre-existing `skipped` message
        # did NOT escape it, and `Scenario.id` has no pattern validator, so an id containing
        # `[/]` raised `MarkupError` and aborted the command AFTER the report had been
        # written -- CI publishing the artifact and then failing on a markup typo.
        lines.append(
            f"[yellow]!![/] {len(skipped)} scenario(s) had no usable baseline, were never compared, "
            f"and are in NO number below:"
        )
        for sid in skipped:
            lines.append(f"   [yellow]-[/] [bold]{escape(sid)}[/]")
        lines.append("")
    for r in regs + unmeasured + minors:
        # `escape` on the id as well as the explanation. `[M] 2026-09-01` first-run review
        # found this by execution: the id was raw while its own neighbour on the SAME line
        # was escaped, so a scenario id containing `[/]` raised `MarkupError` and killed
        # `check` AND `report` -- at exit code 1, the code this round just finished defining
        # as "a real regression". It crashes inside the `console.print(render_cli(...))` that
        # runs BEFORE the report is written, so no artifact survives either. Untouched since
        # the file's first commit; the FOURTH such site, found after two separate comments in
        # this codebase claimed the last one had been closed.
        lines.append(
            f"{_CLI_MARK[r.verdict]} [bold]{escape(r.scenario_id)}[/]: "
            f"{escape(r.explanation)} [dim](confidence {r.confidence:.2f})[/]"
        )
        pair = (examples or {}).get(r.scenario_id)
        if pair:
            lines.append(f"   [dim]baseline : {escape(pair[0].describe())}[/]")
            lines.append(f"   [dim]candidate: {escape(pair[1].describe())}[/]")
    if unchanged:
        # MP-138. Same rule as the Markdown bucket: no green marker over a bucket that could
        # not have gone red. `[M]` The first cut guarded only the Markdown side, so the CLI --
        # the surface a first-run user actually reads -- still printed a green OK above a line
        # saying the model was NOT cleared.
        # MP-141: a scenario is content-blind on its OWN declarations, not the suite's. The
        # suite-wide reading is kept as the fallback for a census carrying no per-scenario
        # data, so the marker never gets LESS honest than it was.
        if census is None:
            inert = False
        elif census.blind_scenarios:
            inert = any(r.scenario_id in set(census.blind_scenarios) for r in unchanged)
        else:
            inert = not census.hard_content_channels
        ok_mark = "[yellow]OK?[/]" if inert else "[green]OK[/]"
        blind = set(underpowered)
        n_blind = sum(1 for r in unchanged if r.scenario_id in blind)
        if n_blind:
            # Never "OK" over a scenario that could not have gone red. `unchanged` here is
            # the absence of a measurement, not a measurement of sameness.
            named = _named_blind(
                [escape(r.scenario_id) for r in unchanged if r.scenario_id in blind]
            )
            lines.append(
                f"[yellow]??[/] [dim]{n_blind} scenario(s) reported `unchanged` at a run "
                f"count that could not reach significance -- NOT a clean result: {named}[/]"
            )
            rest = len(unchanged) - n_blind
            if rest:
                lines.append(f"{ok_mark} [dim]{rest} scenario(s) unchanged[/]")
        else:
            lines.append(f"{ok_mark} [dim]{len(unchanged)} scenario(s) unchanged[/]")
    if regs or minors:
        lines.append("")
        lines.append(_pin_line_cli(from_model, to_model, from_shutdown))
        if not regs:
            # A minors-only run exits 0. Without this line "Pin to ... until resolved" reads the
            # same as a build-breaking regression (first-run review, 2026-09-15).
            lines.append(
                "[dim]   These are minor changes: they do not fail the build, so the decision "
                "is yours.[/]"
            )
        # ADR-0032, the interim it requires. `[M] 2026-08-29` the dogfood flagged 6 of 12
        # scenarios at confidence 1.00 -- all 6 confirmed TRUE positives by an independent
        # oracle -- printed "Pin to ... until resolved", and EXITED 0, because a violated
        # text assertion caps at `changed_minor`. Reporting a finding and then silently
        # declining to act on it is the same defect MP-138/MP-140/MP-141 removed elsewhere:
        # a result whose own limits are unstated. Renderer-only, so the ADR-0030 freeze does
        # not block it; the promotion ADR-0032 gates does touch `diff/` and is frozen.
        if not regs and any(_ASSERTION_REASON in r.explanation for r in minors):
            lines.append(
                "[yellow]note:[/] [dim]a scenario violated an assertion you wrote, and this "
                "run still exits 0. Text assertions are advisory today because the "
                "comparison is byte-exact, so a capitalisation change would fail your build "
                "-- see ADR-0032. Treat the finding above as real.[/]"
            )
    elif not unmeasured:
        # MP-138. Only reached on an all-clean run: say plainly when nothing could have
        # caught a wrong-but-confident answer, instead of letting silence read as a pass.
        # ASCII arrow: this string goes to the console, which may be cp1252.
        #
        # MP-141. `_underpowered_clearance` was never called from here at all -- `[M]` grep
        # found it only in `render_pr_comment` -- so a run blind for RUN-COUNT reasons was
        # handed the CHANNEL remedy ("add `tools`, a `judge_model`") on the terminal, which
        # fixes nothing. Both compose, for the same reason they compose in the Markdown: too
        # few runs and too few armed channels are independent diagnoses and a run can carry
        # both. The ASCII arrow is passed to BOTH, or the cp1252 crash MP-138 shipped comes
        # straight back through the sibling that was never wired up.
        weak = [
            x
            for x in (
                _underpowered_clearance(underpowered, len(results), to_model, arrow="->"),
                _census_clearance(census, to_model, arrow="->"),
                _rejected_clearance(rejected, to_model, arrow="->"),
                _skipped_clearance(
                    skipped, from_model, to_model, arrow="->", fmt=lambda sid: f"{_md_code(sid)}"
                ),
                _judge_clearance(judge_gaps, to_model, arrow="->"),
            )
            if x
        ]
        for line in weak:
            lines.append("")
            lines.append(f"[yellow]{escape(line)}[/]")
    note = _census_note(census)
    if note:
        lines.append("")
        lines.append(f"[dim]{escape(note)}[/]")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Public Modelpin Report (spec sections 4.6 / 7) — a reproducible, opinion-framed document.
#
# The renderer below is a PURE function over (results, meta): no clock, no filesystem, no
# network, no randomness. Every non-deterministic input (date, suite hash, version,
# thresholds) lives on ``ReportMeta`` and is injected by the CLI caller, so the document is
# golden-testable offline.
#
# Measurement/opinion framing (spec section 9): the static frame is opinion-framed by
# construction (a banned-words test guards the rendered prose). The only *dynamic* tokens
# in a report are the model ids, the scenario id, and the diff engine's templated
# ``explanation`` (itself built from the suite's own tool names) — all author/CI-controlled.
# ``tests/test_report_suite.py`` asserts the public suite carries no comparative-quality
# words, so those tokens cannot smuggle a "model X is worse" claim into a published report.
# --------------------------------------------------------------------------------------

#: Disclaimer printed in every report (spec section 9: "decision-support, verify
#: independently; no warranty").
_DISCLAIMER = "Decision-support only; verify independently. No warranty."


@dataclass(frozen=True)
class ReportMeta:
    """Everything a public report needs that is NOT derivable from the DiffResults.

    All non-deterministic inputs (date, suite hash, engine version, thresholds) are injected
    here by the CLI, keeping :func:`render_report_md` a pure, deterministic function.
    """

    suite_id: str
    suite_version: str
    suite_hash: str
    suite_path: str
    candidate_model: str
    reference_model: str
    provider: str
    runs: int
    judge_model: str  # the judge model id, or "disabled" when no judge ran
    match_mode: str
    modelpin_version: str
    diff_thresholds: dict[str, float]
    date_iso: str
    reproduce_cmd: str
    scenario_ids: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    #: MP-140. Coverage rides on the meta rather than on a new ``render_report_md``
    #: parameter for one reason: ``to_report_sidecar`` serialises ``asdict(meta)``, so a
    #: field here reaches the Markdown AND the JSON audit trail together and cannot be
    #: passed to one surface but forgotten on the other -- which is precisely how MP-138
    #: fixed ``check`` and left the published Report untouched.
    #:
    #: ``None`` means NO census was taken, which is not the same claim as "every channel
    #: was live" (``ChannelCensus(...)`` with an empty ``inert``). A Report rendered from a
    #: sidecar written before this field existed must keep saying nothing about coverage
    #: rather than assert full coverage it never measured.
    census: Optional[ChannelCensus] = None
    #: Scenario ids compared at a run count where NO signal could reach ALPHA (MP-55/MP-123).
    #: The run-count axis of the same disclosure; ``census`` prices channel availability.
    underpowered: list[str] = field(default_factory=list)
    #: MP-227. ``scenario_id -> match mode`` for every scenario NOT diffed under
    #: ``match_mode``, because it declared its own. Empty on every run where the global flag
    #: governed everything, which is every run written before MP-227.
    #:
    #: This exists because ``match_mode`` alone became a FALSE claim the moment a scenario
    #: could override it: the settings table publishes one mode over a run that used two, and
    #: the Report is an ADR-0009 surface where "under these settings, we observed..." is the
    #: whole framing. It rides on the meta for MP-140's reason -- ``to_report_sidecar``
    #: serialises ``asdict(meta)``, so the Markdown and the JSON audit trail cannot disagree.
    #:
    #: `[M]` It also carries information the suite hash no longer does: ``compute_suite_hash``
    #: excludes ``Scenario.match`` so that declaring it does not invalidate a paid-for
    #: baseline (see that function), which means two runs differing only in a declaration
    #: share a hash. This field is what keeps the Report reproducible across that exclusion.
    match_overrides: dict[str, str] = field(default_factory=dict)
    #: SA-01. ``{scenario: (unclear judge replies, judge calls)}`` for every scenario where the
    #: judge's reply was read as equivalent without a clear verdict. Empty when the judge
    #: answered every time or did not run. On the meta for the reason ``census`` is.
    judge_gaps: dict[str, tuple[int, int]] = field(default_factory=dict)
    #: MP-385. The effort each side was SENT, read off the traces (``reasoning_disclosure``),
    #: as a Markdown sentence ready for the settings table. ``None`` when neither model is a
    #: reasoning model and nothing was sent, and on every sidecar written before MP-385: a
    #: re-render then states nothing rather than a setting it never recorded.
    reasoning_note: Optional[str] = None


def _fmt(value: Optional[float], spec: str, *, none: str = "—") -> str:
    """Format a possibly-``None`` numeric signal; ``None`` renders as an em dash."""
    return none if value is None else format(value, spec)


def _cell(text: Any) -> str:
    """Escape an untrusted value for BARE use inside a Markdown table cell.

    MP-239: this escaped pipes and newlines and nothing else, so a cell was a live inline
    context. It is now `_md_inline`, whose special set already includes `|`. For a value
    that belongs inside a code span in a cell, use ``_md_code(value, table=True)``.
    """
    return _md_inline(text)


def _match_override_cell(meta: ReportMeta) -> str:
    """The `, except <id> (<mode>)` tail of the settings table's match-mode row (MP-227).

    Empty when nothing overrode the global flag, so an ordinary Report is byte-identical to
    the one this repo published before per-scenario `match` existed. When something DID
    override it, every id is named: a Report that said `strict` while three scenarios ran
    `subset` would be a false statement about the settings a public measurement was taken
    under, which is the one thing ADR-0009's framing cannot survive.
    """
    if not meta.match_overrides:
        return ""
    named = ", ".join(
        f"{_md_code(sid, table=True)} ({_md_code(mode, table=True)})"
        for sid, mode in sorted(meta.match_overrides.items())
    )
    return f", except {named}"


def _suite_size(meta: ReportMeta, results: list[DiffResult]) -> int:
    """How many scenarios the suite has: the one number the headline and Settings share.

    `scenario_ids` is the suite behind the hash, which the CLI always passes. A direct
    caller that omits it gets compared + skipped, so the headline's "1 of the N" and the
    Settings row can never disagree (MP-44).
    """
    return len(meta.scenario_ids) or len(results) + len(meta.skipped)


def _report_header(meta: ReportMeta, results: list[DiffResult]) -> list[str]:
    """Title + subtitle + outcome-driven TL;DR (✅/⚠️/🚨 by ACTUAL verdict, never alarmist)."""
    _b = _bucket(results)
    regs = _b[DiffVerdict.regression]
    minors = _b[DiffVerdict.changed_minor]
    unchanged = _b[DiffVerdict.unchanged]
    unmeasured = _b[DiffVerdict.insufficient_evidence]
    same_model = meta.reference_model == meta.candidate_model
    if same_model:
        title = f"# Modelpin Report — baseline characterization of {_md_code(meta.candidate_model)}"
        compare = f"{_md_code(meta.candidate_model)} against itself"
    else:
        title = f"# Modelpin Report — {_md_code(meta.candidate_model)} vs {_md_code(meta.reference_model)}"
        compare = f"{_md_code(meta.candidate_model)} against {_md_code(meta.reference_model)}"

    if regs:
        glyph, head = "🚨", "Behavioral regressions found."
    elif unmeasured or meta.skipped:
        # Above `minors`, and above the clean headline especially: a published Report whose
        # banner reads "No behavioral change observed" over scenarios that produced no
        # comparison is the ADR-0009 surface MP-49 exposed. See ADR-0018.
        #
        # MP-44: a SKIPPED scenario (its replay failed at the provider) is the same case one
        # step earlier: it produced no comparison at all. `[M] 2026-11-30` with 13 of 14
        # skipped (`modelpin report --provider fake` with fixtures for `tooluse_guarded_action`
        # only) this Report led with the clean banner over 1 scenario while its Settings table
        # said 14. Once a failed judge call is skipped too (MP-352), note that the judge only
        # runs where the two sides' answers differed, so what remains in the counts also leans
        # toward identical outputs.
        glyph, head = "❔", "Incomplete: some scenarios could not be measured."
        if (
            not (unmeasured or minors)
            and meta.underpowered
            and len(meta.underpowered) >= len(results)
        ):
            # Nothing that WAS compared could have reported a change either (MP-123): keep
            # the stronger headline this run printed before skips were counted.
            head = "Incomplete: this run could not have reported a change."
    elif minors:
        glyph, head = "⚠️", "Minor behavioral changes observed."
    elif meta.underpowered and len(meta.underpowered) >= len(results):
        # MP-123. Every scenario was compared where no signal could reach ALPHA, so the
        # document is reporting the ABSENCE of a measurement in the words of a result.
        glyph, head = "❔", (
            # MP-162: at 3 runs a change on every run could still be reported.
            "Incomplete: at this run count the tool-call checks could not have reported a change, "
            "and the other checks only one seen on every run."
            if _full_flips_only(meta.runs, meta.diff_thresholds["alpha"])
            else "Incomplete: this run could not have reported a change."
        )
    elif meta.census is not None and not meta.census.hard_content_channels:
        # MP-140. The other way to be structurally unable to conclude, and the one the
        # dogfood hit: the run had the power but not the channels. `render_pr_comment`
        # has refused this header since MP-138; the published Report still shipped it.
        #
        # `[M]` a claims review 2026-08-31 rejected the first wording of this headline --
        # "no channel could observe a change in content". Reproduced on a one-scenario
        # suite declaring `must_contain`: the assertion channel WAS armed, DID fire, and
        # the table below the headline published `changed_minor -- output format drift:
        # violates the scenario's text assertions`. `hard_content_channels` means "could
        # have produced a REGRESSION", not "could have observed anything", because
        # `fmt_drift` caps at `changed_minor` (`diff/__init__.py:428-431`). The headline
        # now says the narrower thing, which is the thing that is true.
        glyph, head = "❔", "Incomplete: only a refusal would have registered as a regression."
    else:
        glyph, head = "✅", "No behavioral change observed."

    if meta.skipped:
        # MP-44: the measured count out of the suite the Settings table names, in the
        # headline itself, so it cannot read as the whole suite.
        total = _suite_size(meta, results)
        scope = (
            f"On {len(results)} of the {total} scenario(s) in our open suite "
            f"({len(meta.skipped)} skipped; listed below)"
        )
    else:
        scope = f"On our open suite of {len(results)} scenario(s)"
    lines = [
        title,
        "> A behavioral measurement on the open Modelpin suite, under the settings below — "
        "not a model-quality ranking. We report behavior *change* relative to the reference, "
        "never an absolute verdict on a model.",
        "",
        f"{glyph} **{head}** {scope} "
        f"×{meta.runs} runs, comparing {compare} under the settings below, we observed "
        f"{len(unchanged)} unchanged, {len(minors)} minor change(s), and "
        f"{len(regs)} regression(s)"
        # The four buckets MUST sum to len(results): a published claim whose own counts do
        # not add up is the failure this verdict exists to prevent (ADR-0009, ADR-0018).
        + (f", and could not measure {len(unmeasured)}." if unmeasured else "."),
    ]
    # MP-140. The counts above stay true whatever the coverage was -- they are what the
    # engine observed. What must not stand unqualified is the READING of them as a clean
    # bill, so the qualification goes in the same paragraph as the headline, not in a
    # section a reader may never reach. Only on an otherwise-clean run: a Report that
    # already leads with a regression is not being misread as a clearance.
    #
    # Both clearances are appended, never short-circuited with `or` -- `[M]` MP-138's first
    # cut did exactly that on the PR surface and printed only the first, hiding half the
    # reason a clearance was withheld. Too few runs and too few armed channels are
    # INDEPENDENT diagnoses and a run can carry both.
    if not (regs or minors or unmeasured):
        weak = [
            x
            for x in (
                _underpowered_clearance(
                    meta.underpowered,
                    len(results),
                    meta.candidate_model,
                    full_flips_at=(
                        meta.runs
                        if _full_flips_only(meta.runs, meta.diff_thresholds["alpha"])
                        else None
                    ),
                ),
                # `findings="below"`: on this surface the per-scenario table is under the
                # headline, not over it.
                _census_clearance(meta.census, meta.candidate_model, findings="below"),
                _judge_clearance(meta.judge_gaps, meta.candidate_model),
            )
            if x
        ]
        for line in weak:
            lines += ["", line]
    return lines


def _report_coverage(meta: ReportMeta, n_results: int) -> list[str]:
    """MP-140 — what could have produced a finding on this run, published beside the verdict.

    Two INDEPENDENT axes, and an affirmative result needs both: channel availability (did
    the suite and the config arm a detector at all) and run count (could any signal reach
    ALPHA). ``check`` has disclosed both since MP-138; this is the same disclosure on the
    artifact that goes to strangers, which is the surface ADR-0009 governs.

    It applies ADR-0022's principle — a rate quoted without its coverage number is not a
    result — to the number handed to the USER rather than to our own published rate. It is
    NOT what ADR-0022 mandates, and the distinction matters: that ADR chose "ask the engine"
    precisely to avoid a second, subtly different notion of coverage drifting from the
    engine's. This census IS a second notion (structural declaration, not what fired), so it
    inherits ADR-0022's safety property, restated for this surface:

        **No channel the engine actually flagged may be described here as unable to fire.**

    `[M]` a claims review 2026-08-31 caught two violations of exactly that in the first cut,
    both reproduced as published documents that contradicted their own tables:

    - A refusal regression rendered under "**Live:** none. No CI-failing channel … could see
      a change in what the model says", six lines above ``| greeting | ❌ regression | …
      refusal rate 0% -> 100% |``. Refusal is a hard, CI-failing channel
      (``diff/__init__.py:393-398``) and is deliberately absent from
      ``hard_content_channels`` — which is right for deciding a CLEARANCE, and wrong as a
      description of what produced a FINDING.
    - A declared, armed, firing ``must_contain`` assertion appearing in NEITHER list, under
      the same "**Live:** none", above ``| formatted | ⚠️ changed_minor | … violates the
      scenario's text assertions |``. ``hard_content_channels`` excludes assertions because
      ``fmt_drift`` caps at ``changed_minor`` (``diff/__init__.py:428-431``), so they are
      advisory-live, which is a third state the two-list rendering could not express.

    Hence three states, not two, and refusal named in the live list rather than in a footnote
    that reads as an exclusion. The lists are still rendered from the census's OWN ``inert``
    and ``hard_content_channels``, never re-derived, so the terminal, the PR comment and the
    published Report cannot drift into three descriptions of one run.

    Absent entirely when no census was taken — an empty section would read as "we checked and
    everything was live".
    """
    census = meta.census
    if census is None and not meta.underpowered:
        return []
    fully_blind = bool(meta.underpowered) and len(meta.underpowered) >= n_results
    lines = ["## Coverage", ""]
    if census is not None:
        lines += [
            "Which channels could have produced a finding on this run. A channel listed as "
            "inert could not have fired however the models behaved, so an ABSENCE of "
            "findings is an absence only on the channels listed as live. The lists below "
            "are suite-wide — a channel appears as live if any scenario armed it — and the "
            "per-scenario count that follows them is what says how far that reaches.",
            "",
        ]
        if fully_blind and _full_flips_only(meta.runs, meta.diff_thresholds["alpha"]):
            lines += [
                "**At this run count the tool trajectory and tool-call argument channels below "
                "could not have fired, and the others only on a change seen on every run — see "
                "the run-count line.**",
                "",
            ]
        elif fully_blind:
            # Say it before the lists, not after: a reader who takes "live" at face value
            # here would be reading a list of channels that could not have concluded.
            lines += [
                "**At this run count nothing below could have fired regardless of what the "
                "lists say — see the run-count line.**",
                "",
            ]
        # Refusal leads the build-failing list because it is always computed, and its
        # caveat travels WITH it: it fires only when the candidate starts declining, so an
        # answer that is confident and wrong never touches it. That caveat is why the
        # census excludes it from `hard_content_channels` when deciding a clearance; it is
        # not a reason to omit it from a description of what could produce a finding.
        failing = ["refusal (always computed; fires only if the candidate starts declining)"]
        failing += census.hard_content_channels
        lines.append(f"- **Live, and able to report a regression:** {'; '.join(failing)}.")
        advisory = []
        if census.assertions_declared:
            advisory.append("text assertions")
        if census.tools_exercised:
            advisory.append("tool-call arguments")
        if advisory:
            lines.append(
                f"- **Live, advisory only** (can raise a scenario to *minor*, never to a "
                f"regression): {'; '.join(advisory)}."
            )
        if census.inert:
            lines.append(f"- **Inert** (could not have fired): {'; '.join(census.inert)}.")
        # A published safety net a reader may lean on deserves its own limits stated. `[M]`
        # Refusal is detected from a fixed list of first-person English decline phrases.
        lines.append(
            "- Refusal is detected from a fixed list of first-person English decline phrases "
            "(`modelpin/providers/_common.py`), so a decline phrased otherwise is missed."
        )
        # MP-141. The single most misreadable thing about the lists above is that "live"
        # means "somewhere". `[M]` On the published suite at most 3 of 14 scenarios can arm
        # the trajectory channel (that many declare `tools`; since MP-159 only the ones that
        # actually CALL one count), so a reader who took `tool trajectory` at face value
        # would credit content coverage to 11 or more scenarios that had none. This line is
        # the one that makes the lists safe to read.
        if census.blind_scenarios and census.compared:
            lines.append(
                f"- **Per scenario:** {len(census.blind_scenarios)} of {census.compared} "
                f"scenario(s) called no tool, so with the judge off no CI-failing channel "
                f"could see a change in what they say — "
                f"{_named_blind(census.blind_scenarios)}."
            )
    if meta.underpowered and _full_flips_only(meta.runs, meta.diff_thresholds["alpha"]):
        # MP-162: the narrower blindness, stated as what this run count CAN detect.
        n = meta.runs
        lines.append(
            f"- **Run count:** all {n_results} scenario(s) were compared at {n} runs per side, "
            f"where a check reaches p ≤ {meta.diff_thresholds['alpha']} only for a change seen "
            f"on all {n} candidate runs and none of the {n} reference runs; in "
            f"{len(meta.underpowered)} of them, compared under `strict` or `unordered` "
            f"matching, the tool-call and argument checks cannot reach it at all."
        )
    elif meta.underpowered:
        lines.append(
            f"- **Run count:** {len(meta.underpowered)} of {n_results} scenario(s) were "
            f"compared at a run count where no signal could reach "
            f"p ≤ {meta.diff_thresholds['alpha']}, so no change could have been reported "
            f"in them at any effect size."
        )
    return lines


def _report_settings(meta: ReportMeta, n_scenarios: int) -> list[str]:
    """The reproducibility block — a keyed table a reader/provider can re-run from."""
    t = meta.diff_thresholds
    # `.get`, not `[...]`: a Report rendered from a sidecar written before the argument signal
    # existed has four keys, and re-rendering it must not raise. A missing floor is omitted,
    # never defaulted -- a fabricated threshold in the reproducibility block is worse than an
    # absent one.
    arg_floor = t.get("min_tool_arg_tvd")
    thresholds = (
        f"α={t['alpha']}, tool-TVD≥{t['min_tool_tvd']}, "
        + (f"arg-TVD≥{arg_floor} (advisory), " if arg_floor is not None else "")
        + f"refusal Δ≥{t['min_refusal_delta']}, semantic Δ≥{t['min_semantic_delta']}"
    )
    return [
        "## Settings (reproducibility)",
        "",
        "| Setting | Value |",
        "|---|---|",
        # MP-174. Every VALUE here is user-supplied -- model ids come from `--to`/`--from`,
        # the suite fields from the caller's manifest -- and a raw `|` in any of them adds a
        # cell and breaks the row. `[M] 2026-09-06`: with `--to 'm2|evil'` the two model rows
        # carried 4 pipes where every other row carried 3, corrupting the settings table of
        # the PUBLIC Report, which is an ADR-0009 surface. `_cell` on all of them rather than
        # on the two that were reported: the next id to arrive here is as untrusted as these.
        f"| Suite | {_md_code(meta.suite_id, table=True)} v{_cell(meta.suite_version)} "
        f"({_md_code(meta.suite_hash, table=True)}) |",
        f"| Scenarios | {n_scenarios} |",
        f"| Candidate model | {_md_code(meta.candidate_model, table=True)} |",
        f"| Reference model | {_md_code(meta.reference_model, table=True)} |",
        f"| Provider | {_md_code(meta.provider, table=True)} |",
        f"| Runs per scenario | {meta.runs} |",
        f"| Tool-call match mode | {_md_code(meta.match_mode, table=True)}{_match_override_cell(meta)} |",
        f"| Semantic judge | {_md_code(meta.judge_model, table=True)} |",
        # MP-385: what each side was sent, the same sentence `migration-report.md` carries.
        *(
            [f"| Reasoning effort | {meta.reasoning_note[0].upper()}{meta.reasoning_note[1:]} |"]
            if meta.reasoning_note
            else []
        ),
        f"| Decision thresholds | {thresholds} |",
        f"| Engine version | modelpin {_cell(meta.modelpin_version)} |",
        f"| Generated | {_cell(meta.date_iso)} |",
    ]


def _report_methodology(meta: ReportMeta) -> list[str]:
    return [
        "## Methodology",
        "",
        f"Each scenario is replayed {meta.runs} times on **both** models using the caller's "
        "own API key. A verdict comes from the *distribution* of runs, not a single sample: "
        f"a two-sample permutation test (p ≤ {meta.diff_thresholds['alpha']}) gated by a "
        "minimum effect size. We compare five behavioral signals — tool-call trajectory match "
        # MP-227: name the global mode AND say that it was not universal, so this sentence
        # cannot be read as a claim about every scenario. The ids themselves are in the
        # settings table directly above rather than repeated into a prose paragraph.
        f"({_md_inline(meta.match_mode)}"
        + (
            ", except where a scenario declares its own — see the settings table above"
            if meta.match_overrides
            else ""
        )
        + "), tool-call ARGUMENT match, refusal-rate change, output-format / "
        "assertion drift, and (when a judge runs) calibrated LLM-as-judge semantic "
        "equivalence. The argument signal is **advisory**: its effect-size floor is not yet "
        "calibrated on a labelled set, so it can raise a scenario to *minor* but never to a "
        "build-failing *regression* — see [the method](https://github.com/samarthputhraya/modelpin/blob/main/docs/fp-measurement.md). The north-star is a low "
        "false-positive rate: a flagged regression should be a real, repeated change, not model "
        "nondeterminism. Full method: [`docs/fp-measurement.md`](https://github.com/samarthputhraya/modelpin/blob/main/docs/fp-measurement.md).",
    ]


def _report_table(results: list[DiffResult]) -> list[str]:
    """One row per scenario, sorted regression → minor → unchanged for scannability."""
    _b = _bucket(results)
    regs = _b[DiffVerdict.regression]
    minors = _b[DiffVerdict.changed_minor]
    unchanged = _b[DiffVerdict.unchanged]
    unmeasured = _b[DiffVerdict.insufficient_evidence]
    lines = [
        "## Per-scenario results",
        "",
        "| Scenario | Verdict | Tool match | Arg match | Refusal Δ | Semantic | "
        "Latency Δ (ms) | Token Δ | Confidence | What we observed |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in regs + unmeasured + minors + unchanged:
        s = r.signals
        semantic = "—" if s.semantic_score is None else format(s.semantic_score, ".0%")
        lines.append(
            f"| {_cell(r.scenario_id)} | {_MD_MARK[r.verdict]} {r.verdict.value} "
            f"| {_fmt(s.tool_call_match, '.2f')} | {_fmt(s.tool_arg_match, '.2f')} "
            f"| {_fmt(s.refusal_delta, '+.2f')} "
            f"| {semantic} | {_fmt(s.latency_delta_ms, '+.0f')} "
            f"| {_fmt(s.token_delta, '+d')} | {format(r.confidence, '.2f')} "
            f"| {_cell(r.explanation)} |"
        )
    flagged = regs + minors
    summary = (
        f"**Summary:** {len(regs)} regression(s), {len(minors)} minor, "
        f"{len(unchanged)} unchanged"
        + (f", {len(unmeasured)} unmeasurable" if unmeasured else "")
        + f" across {len(results)} scenario(s)."
    )
    if flagged:
        mean_conf = sum(r.confidence for r in flagged) / len(flagged)
        summary += f" Mean confidence on flagged scenarios: {mean_conf:.2f}."
    lines += ["", summary]
    return lines


def render_report_md(results: list[DiffResult], meta: ReportMeta) -> str:
    """Render the public Modelpin Report as a Markdown document (pure function).

    Framing is locked to measurement/opinion (spec section 9): every claim is phrased as
    "we observed …", the header glyph reflects the ACTUAL outcome (calm when nothing
    regressed), the limitations + disclaimer always ship, and any errored/skipped scenarios
    are disclosed so an omission is never read as "unchanged".
    """
    n_scenarios = _suite_size(meta, results)
    sections: list[str] = []
    sections += _report_header(meta, results)
    # Above Settings on purpose: what could NOT be measured qualifies the headline, and a
    # reader who stops after the first screen must still have it.
    coverage = _report_coverage(meta, len(results))
    if coverage:
        sections += ["", *coverage]
    sections += ["", *_report_settings(meta, n_scenarios)]
    sections += ["", *_report_methodology(meta)]
    sections += ["", *_report_table(results)]

    if meta.skipped:
        sections += [
            "",
            "## Skipped scenarios",
            "",
            "These scenario(s) errored during replay or judging and are excluded from the "
            'results above (disclosed so an omission is never read as "unchanged"): '
            f"{', '.join(_md_code(s) for s in meta.skipped)}.",
        ]

    sections += [
        "",
        "## Limitations & framing",
        "",
        "This is a measurement on a fixed, open suite under the exact settings above — not a "
        "claim about which model to choose for your app. A *regression* here means the "
        "candidate's behavior diverged from the reference on this suite; for some apps that "
        "divergence may be neutral or even desirable. The suite is small and the semantic "
        "judge is calibrated on a modest, partly-synthetic set with a single-vendor judge "
        "(see [the known limitations](https://github.com/samarthputhraya/modelpin/blob/main/docs/fp-measurement.md)). Models are "
        "non-deterministic, so exact numbers vary run to run; the distribution-level verdict "
        f"is what reproduces. {_DISCLAIMER}",
        "",
        "## Reproduce this report",
        "",
        "```bash",
        meta.reproduce_cmd,
        "```",
        "",
        "You supply your own API key (read from the environment). Exact outputs vary because "
        "models are non-deterministic; the distribution-level verdicts are what reproduce.",
        "",
        "---",
        "",
        f"Open suite: {_md_code(meta.suite_path)} ({_md_inline(meta.suite_id)} v{_md_inline(meta.suite_version)}, "
        f"{_md_code(meta.suite_hash)}). A machine-readable JSON sidecar with the raw per-scenario "
        "results is written alongside this report. Harness + scenarios are open source under "
        "Apache-2.0. Method & false-positive measurement: [`docs/fp-measurement.md`](https://github.com/samarthputhraya/modelpin/blob/main/docs/fp-measurement.md).",
    ]
    return "\n".join(sections) + "\n"


def to_report_sidecar(results: list[DiffResult], meta: ReportMeta) -> dict[str, Any]:
    """The machine-readable audit artifact emitted next to the Markdown report.

    Pure: ``{meta, results, coverage}`` where all three are plain JSON-serializable
    structures, so any flagged behavior change is traceable to the exact per-scenario
    verdict + signals, and any CLEAN one is traceable to what could have fired at all.

    ``coverage`` is written out even though ``meta.census`` already serialises its three
    booleans: the audit trail must record the DERIVED lists the document published, not
    only the inputs a reader would have to re-derive them from. `[M]` MP-81 is this exact
    lesson — the number we publish and the number the harness computes must be the same
    object, or they drift.
    """
    census = meta.census
    return {
        "meta": asdict(meta),
        "results": [r.model_dump(mode="json") for r in results],
        "coverage": {
            # `None`, not `[]`: "no census was taken" is a different claim from "nothing
            # was inert", and a sidecar that cannot tell them apart cannot audit either.
            # `is not None`, not truthiness: a dataclass with no `__bool__`/`__len__` is
            # always truthy today, but if `ChannelCensus` ever gains either, an empty census
            # would silently serialise as "not measured" -- the exact distinction the
            # comment above defends.
            "channels_live": census.hard_content_channels if census is not None else None,
            "channels_inert": census.inert if census is not None else None,
            "underpowered_scenarios": list(meta.underpowered),
        },
    }
