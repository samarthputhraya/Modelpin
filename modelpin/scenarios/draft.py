"""Draft scenarios from one source file of the user's app, using the user's own model.

Writing scenario JSON by hand is the slowest part of a first run: two independent first-run
reviews of 0.4.0 found no blockers and named the same bottleneck. `modelpin draft <file>` reads
the ONE file the user names, asks their configured model to find the prompts and tools in it,
and writes REVIEWABLE drafts.

The rules that keep a draft honest, each enforced here rather than hoped for in a prompt:

* **Drafts are invisible to `baseline` and `check`.** They are written to `scenarios/.drafts/`,
  a hidden folder the scenario loader skips. Moving a file out is the review step; nothing is
  recorded or billed until a human has done it.
* **Copied, never invented, where the source says it.** A system prompt is kept only if it
  appears in the file (compared with whitespace collapsed); a tool only if its name appears in
  the file. Anything the model made up -- the user messages, suggested assertions -- is listed
  under `_draft.invented`, and suggested assertions are NOT placed in the live `assertions`
  block, because an invented expectation would measure the model's guess rather than the app.
* **One named file, disclosed before sending, secrets redacted.** Key-shaped strings are
  replaced before the file leaves the machine, and the user is told how many.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from modelpin.models import Scenario
from modelpin.providers._common import contains_secret, scrub_secrets
from modelpin.providers.base import ProviderAdapter, ProviderError
from modelpin.storage import _refuse_linked_folders, write_no_follow

DRAFTS_DIRNAME = ".drafts"
#: Largest source file sent. A prompt module is small; past this it is a bundle or a dataset.
MAX_SOURCE_CHARS = 60_000
DRAFT_MAX_TOKENS = 8192

_INSTRUCTIONS = """You help a developer write regression-test scenarios for their LLM app.
Below is ONE source file from the app. Find the LLM calls in it: the system prompt(s), and any
tools/functions the model is offered. Then propose {count} realistic, distinct user requests
this app would receive, covering its main path, an edge case, and a request it should decline
(if the app has a policy).

Rules:
- "system_prompt" must be copied EXACTLY, character for character, from the file. If the file
  has no system prompt, use "".
- "tools" must only name tools/functions defined or passed to the model in the file, as OpenAI
  function specs: {{"type": "function", "function": {{"name", "description", "parameters"}}}}.
  Use [] if there are none.
- For each scenario give: "id" (snake_case), "name" (short), "user_message", "why" (one
  sentence), "suggested_must_contain" (0-2 short strings a correct answer must contain, only
  when the file makes the expected output unambiguous), and, when there are tools,
  "tool_results": an object mapping each tool name to a realistic JSON result that tool would
  return for THIS request (the test feeds it back to the model instead of running the tool).

Respond with ONLY a JSON object:
{{"system_prompt": "...", "tools": [...], "scenarios": [...]}}

SOURCE FILE ({name}):
{source}
"""


@dataclass
class DraftResult:
    written: list[Path] = field(default_factory=list)
    dropped_system_prompt: bool = False
    dropped_tools: list[str] = field(default_factory=list)
    #: Tools the model named without a definition, kept by name only (MP-365).
    name_only_tools: list[str] = field(default_factory=list)
    redacted_secrets: bool = False


def _string_list(value: Any) -> list[str]:
    """A model-written list of strings, whatever shape it arrived in (MP-365).

    `[M] 2026-11-30` an int raised TypeError after the paid call, and a bare string was
    written as its characters (`"abc"` -> `["a", "b", "c"]`).
    """
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(s) for s in value if str(s).strip()]


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


#: Escape sequences that stand where a real whitespace character stands in the VALUE.
_SOURCE_ESCAPE = re.compile(r"\\[nrt]")
#: Every character a language can put BETWEEN two halves of one prompt string.
_SOURCE_GLUE = re.compile(r"[\"'`\\]|\+(?=\s)")


def _loose(text: str) -> str:
    """Collapse `text` so a source literal and the VALUE it evaluates to compare equal.

    `[M] 2026-09-16`, live `modelpin draft support.py`: a system prompt written the
    ordinary Python way -- implicit concatenation, one `"...\\n"` fragment per line -- was
    reported as "did not appear in the file word for word" and dropped, because the raw
    source carries `\\n"` and `"` between fragments that the model's reply does not. The
    same is true of a JS template literal, a `+`-joined string, and a triple-quoted block.
    Dropping the system prompt costs the user the single most important part of a scenario,
    so the exact-match test was rejecting the common case, not the dishonest one.

    Quotes, backslashes and joining `+` are removed from BOTH sides and escapes become
    spaces, so the check still refuses anything the model invented: every word must be
    present, in order, in the file. It only stops caring how the file quoted them.
    """
    return _collapse(_SOURCE_GLUE.sub("", _SOURCE_ESCAPE.sub(" ", text)))


def _in_source(value: str, raw: str) -> bool:
    """Is `value` actually written in `raw`, ignoring how the language quoted it?"""
    return _collapse(value) in _collapse(raw) or _loose(value) in _loose(raw)


def _last_json_object(text: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    found: dict[str, Any] | None = None
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("scenarios"), list):
            found = obj
    return found


def _ids_in(paths: list[Path]) -> set[str]:
    """The `id` of every readable scenario file among `paths`; an unreadable one is skipped,
    since `load_scenarios` reports it when it matters."""
    ids: set[str] = set()
    for f in paths:
        try:
            doc = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("id"), str):
            ids.add(doc["id"])
    return ids


def _taken_ids(scenarios_dir: Path, out_dir: Path) -> set[str]:
    """MP-407: the ids a new draft must not reuse: every live scenario's and every draft's.

    `[M] 2026-11-30` (fourth defect hunt): two drafts named `refund` were written as
    `refund.json` and `refund_2.json`, both with `"id": "refund"`; moved into `scenarios/` as
    the CLI says, they stopped `modelpin baseline` with "two scenarios share the id", exit 4.
    """
    from modelpin.scenarios import _is_scenario_file, _scenario_files

    live = [f for f in _scenario_files(scenarios_dir) if _is_scenario_file(f, scenarios_dir)]
    return _ids_in(live) | _ids_in(sorted(out_dir.glob("*.json")))


def _unique_id(sid: str, taken: set[str], out_dir: Path) -> str:
    """`sid`, or `sid_2`, `sid_3`, ...: the first id no scenario or draft has, whose file name is
    free in `.drafts/` and in the folder a draft is moved into (Windows ignores case there), and
    is not a file name the loader skips (`labels.json` would be read as labels, not a scenario).
    `[M] 2026-11-30` claims review: a live `scenarios/refund.json` with another id made the
    draft `refund.json`, and moving it in hit FileExistsError (POSIX `mv` overwrites)."""
    from modelpin.scenarios import _RESERVED_FILES

    candidate, n = sid, 2
    while (
        candidate in taken
        or f"{candidate}.json" in _RESERVED_FILES
        or _occupied(out_dir / f"{candidate}.json")
        or _occupied(out_dir.parent / f"{candidate}.json")
    ):
        candidate = f"{sid}_{n}"
        n += 1
    return candidate


def _occupied(path: Path) -> bool:
    """A file is there, or a link is, even one whose target is missing (`exists()` follows the
    link and calls a dangling one free). MP-445: a name a link holds is never picked, so a
    draft never replaces a link someone committed. A Windows junction counts as a link:
    `[M] 2026-12-15` claims review, a dangling junction named `refund.json` was picked and the
    write failed after the paid call."""
    from modelpin.storage import _is_link

    return path.exists() or _is_link(path)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")[:60] or "draft"


def request_scenario(source_name: str, source: str, count: int) -> Scenario:
    """The one call `draft` makes, as a Scenario so every provider adapter can run it."""
    prompt = _INSTRUCTIONS.format(count=count, name=source_name, source=source)
    return Scenario(
        id="modelpin_draft",
        name="draft scenarios",
        input={
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": DRAFT_MAX_TOKENS,
        },
    )


def draft_scenarios(
    source_path: Path,
    scenarios_dir: Path,
    adapter: ProviderAdapter,
    model_id: str,
    count: int = 3,
) -> DraftResult:
    raw = source_path.read_text(encoding="utf-8", errors="replace")
    if len(raw) > MAX_SOURCE_CHARS:
        raise ValueError(
            f"{source_path} is {len(raw):,} characters; draft reads at most {MAX_SOURCE_CHARS:,}. "
            "Point it at the module that builds your prompts, not a bundle or dataset."
        )
    result = DraftResult(redacted_secrets=contains_secret(raw))
    source = scrub_secrets(raw)
    out_dir = scenarios_dir / DRAFTS_DIRNAME
    # MP-445. Drafts are written the way store files are (SA-05, SA-21): never through a link.
    # `[M] 2026-12-05` a `.drafts/` folder that was a link (or a link inside it) sent the draft
    # files outside the repository on Linux. Checked before the paid call, so a refusal is free.
    _refuse_linked_folders(out_dir)

    trace = adapter.run(request_scenario(source_path.name, source, count), model_id)
    reply = _last_json_object(trace.final_output or "")
    if reply is None:
        raise ProviderError(
            f"{model_id} did not return the JSON draft format. Nothing was written; try again, "
            "or use a larger model."
        )

    system = str(reply.get("system_prompt") or "")
    if system and not _in_source(system, raw):
        result.dropped_system_prompt = True
        system = ""

    # name -> the tool as written into the draft: a full spec, or a bare name (a form
    # `input.tools` accepts, docs/writing-scenarios.md). A full spec wins over a bare name.
    by_name: dict[str, dict[str, Any] | str] = {}
    offered = reply.get("tools")
    for tool in offered if isinstance(offered, list) else []:
        fn = tool.get("function", tool) if isinstance(tool, dict) else tool
        # MP-365: a NAME where the definition belongs (`"function": "lookup_order"`, or a bare
        # string). `[M] 2026-11-30` this raised AttributeError after the paid call. It is kept
        # by name, which is enough to run; the model just cannot send arguments to it.
        spec: dict[str, Any] | str
        if isinstance(fn, str):
            name, spec = fn.strip(), fn.strip()
        elif isinstance(fn, dict) and isinstance(fn.get("name"), str):
            name, spec = fn["name"], {"type": "function", "function": fn}
        else:
            continue  # no usable name: nothing to check against the file
        if not name:
            continue
        if not re.search(rf"\b{re.escape(name)}\b", raw):
            result.dropped_tools.append(name)
        elif name not in by_name or isinstance(by_name[name], str):
            by_name[name] = spec
    tools = list(by_name.values())
    result.name_only_tools = [n for n, t in by_name.items() if isinstance(t, str)]

    out_dir.mkdir(parents=True, exist_ok=True)
    taken = _taken_ids(scenarios_dir, out_dir)
    for item in reply["scenarios"][:count]:
        if not isinstance(item, dict) or not item.get("user_message"):
            continue
        sid = _unique_id(_slug(str(item.get("id") or item.get("name") or "draft")), taken, out_dir)
        taken.add(sid)
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": str(item["user_message"])}
        ]
        scenario_input: dict[str, Any] = {"messages": messages, "temperature": 0}
        invented = ["user message", "suggested_must_contain"]
        if tools:
            scenario_input["tools"] = tools
            # Canned tool output is what makes an agent scenario runnable: without it every
            # call gets `{"status": "ok"}`, and `[M] 2026-09-15` gemini-3.1-flash-lite then
            # called `get_order` six times in a row looking for data that never came.
            names = set(by_name)
            results = item.get("tool_results")
            if isinstance(results, dict):
                kept = {k: v for k, v in results.items() if k in names}
                if kept:
                    scenario_input["tool_results"] = kept
                    invented.append("tool_results")
        doc: dict[str, Any] = {
            "id": sid,
            "name": str(item.get("name") or sid),
            "input": scenario_input,
            "_draft": {
                "source": str(source_path),
                "review": (
                    "DRAFT written by `modelpin draft`. Replace the user message with a real "
                    "request from your app, check `tool_results` match what your tools really "
                    "return, add `assertions` you actually expect, then move this file out of "
                    ".drafts/ to use it."
                ),
                "copied_from_source": (["system prompt"] if system else [])
                + [f"tool {n}" for n in by_name],
                "invented": invented,
                "why": str(item.get("why") or ""),
                "suggested_must_contain": _string_list(item.get("suggested_must_contain")),
            },
        }
        Scenario.model_validate({k: v for k, v in doc.items() if not k.startswith("_")})
        path = out_dir / f"{sid}.json"  # free: `_unique_id` checked it
        write_no_follow(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        result.written.append(path)
    return result
