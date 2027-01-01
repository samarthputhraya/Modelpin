"""Cut the public tables of this folder from the tables the run wrote.

The run's own tables name every repository, file and line. They are not published. This script
is the only step between them and what is published here, and it is in the folder so that every
column can be traced. It needs those tables, so a reader of this folder cannot run it; a reader
who runs `census.py` gets tables of the same shape and can.

    python -I make_public_tables.py <census dir> <repo check dir> <cells.json>
        <second draw dir> <chat runs dir> <actions run.log> <december dir> <page.html>
        <release dir> <out>

  <census dir>       population_union.tsv, population.tsv, repos.tsv, scan_log.tsv, handcheck.tsv
  <repo check dir>   merged.tsv: the 60 repositories an AI model read, one row each
  <cells.json>       what the reading notes say about single lines and repositories and the two
                     tables above do not: keyed by a row's place in its draw, so never published
  <second draw dir>  merged.tsv of the second draw of 60, which the Report does not use
  <chat runs dir>    of 29 November 2026: outputs_effort.jsonl, probe-results.json, scenarios/,
                     expected.json, parsed_effort.jsonl and parsed_rep.jsonl, and, for the count
                     of requests the Report leaves out, outputs.jsonl, outputs_rep.jsonl and
                     live-verify.txt
  <actions run.log>  the log of this repository's own check on GitHub Actions on that day:
                     gh run view 46219983485 --log
  <december dir>     of 26 December 2026: sampling.json, the ten requests of one run, six of which
                     are published; and, only to count what the Report leaves out, check.json,
                     the record of a run of `modelpin check`, pilot.json, the record of a trial of
                     that run just before it, and refused.json, three requests that got HTTP 429
  <page.html>        OpenAI's deprecations page as saved on 25 December 2026
  <release dir>      data/models.json, modelpin/cli.py and pyproject.toml as they are at tag
                     v0.5.9: git show v0.5.9:<path>
  <out>              where the public tables are written

The environment variable CENSUS_EXCLUDED_OWNERS must name our own account(s), as it does for
census.py: it is how a notice that we filed ourselves is told from someone else's.

What is removed: every owner, repository, file path, line number, line text, commit, star count,
size, date of the last push, note and link. Rows are sorted by the columns that are kept and then
numbered, so a row number says nothing about a repository's rank, and no table carries a key
that joins it to another. The 40 lines and the 60 repositories were drawn from lists in star
order with seeds that are published, so a row's place in its draw would give its place in the
star order. No such place is in a public table or in this script. That is not a promise that no
row can be traced: someone who reads the same repositories could match a row by its values.
Nothing is counted here that the Report
quotes without a table to recount it from: the few figures that cannot be recounted from the
public tables are listed in totals.json under "carried_from_unpublished_files",
"requests_the_report_does_not_count", "requests_of_26_december_the_report_does_not_count" and
"notice_search".
"""

import ast
import csv
import hashlib
import json
import os
import re
import sys
import tomllib
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

RUN_DATE = "2026-12-25"
SIZE_LIMIT_KB = 60000
SEED_LINE_SAMPLE = 20261225
SEED_REPO_CHECK = 20261226
PAGE_URL = "https://developers.openai.com/api/docs/deprecations"
RELEASE_TAG = "v0.5.9"
# git rev-parse v0.5.9:<path>
RELEASE_BLOBS = {
    "data/models.json": "aa1029b9ce35f8fe23c37e66ec5bb0618b507ddf",
    "modelpin/cli.py": "311f87cb2bc5c906abde1c826436b41d9b6d510d",
    "pyproject.toml": "8234f11d7adaa3a5e26f83db884cdcd81cd4b6d4",
}
IDS = [
    "gpt-4.1",
    "gpt-4.1-2025-04-14",
    "gpt-4.1-mini",
    "gpt-4.1-mini-2025-04-14",
    "gpt-4o",
    "gpt-4o-2024-08-06",
    "gpt-4o-2024-11-20",
    "gpt-4o-mini",
    "gpt-4o-mini-2024-07-18",
]

KIND_OF_B = "entry_in_a_list_enum_or_price_table"

# What a cell taken from the reading notes may say. The cells themselves are in the private
# <cells.json>, keyed by a row's place in its draw.
KINDS_OF_LINE = {
    "application_default",
    "benchmark_script",
    "code_sample_shown_on_a_web_page",
    "default_rewritten_to_another_id_before_the_request",
    "local_tokenizer_lookup",
    "main_block_of_a_module",
    "mapping_or_fallback",
    "name_on_another_host",
    "prose_inside_a_string",
    "sample_agent_in_a_collection",
    "saved_chat_file",
    "unit_test_inside_a_source_file",
}
TOOLS_CELLS = {
    # the tools go out only when the caller or the prompt file supplies them
    "yes_when_the_caller_or_prompt_file_supplies_them",
    # the request is built inside a dependency that was not read, so that it is a Chat
    # Completions request is inferred
    "yes_request_built_in_a_dependency_not_read",
    # in one caller of the default, the line that fills `tools` was not found; the yes rests on
    # other code of the same repository
    "yes_line_that_fills_tools_not_located_in_one_caller",
}
EFFORT_CELLS = {"no_unless_the_caller_supplies_one"}
WHERE_CELLS = {
    "shipped_code",
    "shipped_code_once_the_user_picks_openai",
    "demo_example_project_generator_or_helper",
}
OPENAI_FIRST_CELLS = {
    "opt_in_provider",
    "its_key_is_the_one_present_or_it_is_selected",
    "its_key_is_the_one_present_or_it_is_selected_which_provider_is_the_default_was_not_read",
}

# The notice search used three words. GitHub's issue search matches whole words, so the third is
# close to useless. Checked on 26 December 2026 in two large public repositories with
#   gh api -X GET search/issues -f q="<word> repo:<owner>/<name>" --jq .total_count
NOTICE_SEARCH = {
    "words_that_are_whole_ids": ["gpt-4o", "gpt-4.1"],
    "word_that_is_a_stem": "deprecat",
    "checked_on": "2026-12-26",
    "results_for_the_stem_in_two_repositories": [0, 2],
    "results_for_deprecated_in_the_same_two": [96, 1506],
}


def read_tsv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as fh:
        header = fh.readline().rstrip("\r\n").split("\t")
        return [dict(zip(header, line.rstrip("\r\n").split("\t"), strict=False)) for line in fh]


def write_tsv(path: Path, header: list[str], rows: list[list]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(header) + "\n")
        for row in rows:
            fh.write("\t".join(str(c) for c in row) + "\n")
    print(f"wrote {path.name}: {len(rows)} rows")


def numbered(rows: list[list]) -> list[list]:
    """Sort by the published values alone, then number from 1."""
    return [[i, *row] for i, row in enumerate(sorted(rows), 1)]


def from_the_notes(cells: dict, allowed: set[str], what: str) -> dict:
    """One set of place-keyed cells of the private file, each of them one of the fixed words."""
    unknown = sorted(set(cells.values()) - allowed)
    if unknown:
        sys.exit(f"{what}: not one of the fixed words: {unknown}")
    return cells


# ---------------------------------------------------------------- population


def cut_union(census: Path, out: Path) -> dict:
    union = read_tsv(census / "population_union.tsv")
    population = read_tsv(census / "population.tsv")
    floor = min(int(r["stars"]) for r in population)
    rows = [
        [
            r["dropped_because"] or "kept",
            ",".join(sorted(r["queries"].split(","))),
            int(int(r["stars"]) >= floor),
        ]
        for r in union
    ]
    write_tsv(
        out / "union.tsv",
        ["row", "dropped_because", "topics", f"stars_at_least_{floor}"],
        numbered(rows),
    )
    ranked = sorted(union, key=lambda r: (-int(r["stars"]), r["full_name"].lower()))
    return {
        "stars_lowest_in_the_800": floor,
        "of_the_800_most_starred_with_no_size_limit_over_the_limit": sum(
            int(r["size_kb"]) > SIZE_LIMIT_KB for r in ranked[:800]
        ),
    }


def cut_repos(census: Path, out: Path) -> dict:
    repos = read_tsv(census / "repos.tsv")
    by_size = sorted(repos, key=lambda r: int(r["size_kb"]))
    quartile = {r["full_name"]: 1 + i // (len(repos) // 4) for i, r in enumerate(by_size)}
    rows = [
        [
            r["status"],
            int(r["jan14_source_loose"] or 0),
            int(r["jan14_source_strict"] or 0),
            int(r["jan14_hits_loose"] or 0),
            int(r["jan14_hits_strict"] or 0),
            int(r["owner"].lower() == "openai"),
            quartile[r["full_name"]],
        ]
        for r in repos
    ]
    rows.sort(key=lambda r: (-r[3], -r[4], r))
    write_tsv(
        out / "repos.tsv",
        [
            "row",
            "status",
            "jan14_source_loose",
            "jan14_source_strict",
            "jan14_lines_loose",
            "jan14_lines_strict",
            "openai_owned",
            "size_quartile",
        ],
        [[i, *row] for i, row in enumerate(rows, 1)],
    )
    log = [r for r in read_tsv(census / "scan_log.tsv") if int(r["rank"]) <= len(repos)]
    done = [r for r in log if r["status"] == "ok"]
    return {
        "scan_first_result_utc": min(r["utc"] for r in log),
        "scan_last_result_utc": max(r["utc"] for r in log),
        "read_on_the_first_attempt": sum(r["attempts"] == "1" for r in done),
        "read_on_the_second_attempt": sum(r["attempts"] == "2" for r in done),
        "files_in_the_archives": sum(int(r["files_in_tarball"] or 0) for r in repos),
        "files_the_detector_opened": sum(int(r["files_scanned"] or 0) for r in repos),
        "files_over_5_mb_not_read": sum(int(r["oversize_not_read"] or 0) for r in repos),
        "repositories_with_a_file_over_5_mb": sum(
            int(r["oversize_not_read"] or 0) > 0 for r in repos
        ),
        "files_windows_could_not_write": sum(int(r["files_not_extracted"] or 0) for r in repos),
        "model_ids_the_detector_returned_in_all": sum(int(r["hits_all"] or 0) for r in repos),
    }


# ------------------------------------------------ the 40 lines and the 60 repositories


def cut_line_sample(census: Path, cells: dict, out: Path) -> None:
    """The 40 lines, in an order that says nothing about the draw.

    handcheck.tsv is in the order of the draw, and with the published seed a draw number gives a
    line's place in the 3,213, which are in star order. So the rows are sorted by what is
    published about them, and the repositories are numbered by what is published about their
    lines. The file that comes out depends on the published values and on nothing else.
    """
    kinds = from_the_notes(cells["kind_of_line"], KINDS_OF_LINE, "kind of line")
    after_audit = from_the_notes(cells["label_after_audit"], set("ABCD"), "label after the audit")
    by_repository: dict[str, list[list[str]]] = {}
    for r in read_tsv(census / "handcheck.tsv"):
        kind = kinds.get(r["n"]) or (KIND_OF_B if r["label"] == "B" else "")
        if not kind:
            sys.exit(f"line {r['n']} has no kind")
        by_repository.setdefault(r["full_name"], []).append(
            [after_audit.get(r["n"], r["label"]), kind, r["label"], r["strict"]]
        )
    rows = [
        [*line, number]
        for number, lines in enumerate(sorted(sorted(v) for v in by_repository.values()), 1)
        for line in lines
    ]
    write_tsv(
        out / "line_sample_40.tsv",
        ["row", "label_after_audit", "kind", "label_first_reading", "strict", "sample_repo"],
        numbered(rows),
    )


def cell(value: str, kind: str) -> str:
    """One fixed word for a free-text cell of the 60-repository check."""
    v = value.strip().lower()
    if v in ("", "n/a") or v.startswith("not checked"):
        return "not_recorded"
    if kind == "tools":
        if v == "yes":
            return "yes"
        if v.startswith("yes") and "opt-in" in v:
            return "yes_opt_in_only"
    elif kind == "effort":
        if v.startswith("no") and v != "no":
            return "no_unless_the_caller_supplies_one"
    elif kind == "notice" and v == "yes":
        return "yes"
    if v == "no":
        return "no"
    sys.exit(f"unexpected {kind} cell: {value[:40]!r}")


KIND_OF_REPOSITORY = {
    "application": "application",
    "library or sdk": "library_or_sdk",
    "gateway or proxy": "gateway_or_proxy",
    "tutorial or course": "tutorial_or_course",
}


def read_merged(folder: Path) -> list[dict[str, str]]:
    with open(folder / "merged.tsv", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        header = next(reader)
        return [dict(zip(header, r, strict=True)) for r in reader]


def cut_repo_check(repo_check: Path, cells: dict, second_draw: Path, out: Path) -> dict:
    # The accounts whose notices are our own, as in census.py: named in the environment so that
    # no account is written into a published file.
    ours = [a.strip().lower() for a in os.environ.get("CENSUS_EXCLUDED_OWNERS", "").split(",")]
    ours = [a for a in ours if a]
    if not ours:
        sys.exit("set CENSUS_EXCLUDED_OWNERS to the account(s) whose notices are our own")
    # Three things the one-word cells of merged.tsv had lost, and two that are only counted, put
    # back from the reading notes. A key is "batch,place in the batch".
    tools_cells = from_the_notes(cells["tools_from_the_notes"]["cells"], TOOLS_CELLS, "tools")
    effort_cells = from_the_notes(
        cells["reasoning_effort_from_the_notes"]["cells"], EFFORT_CELLS, "reasoning_effort"
    )
    where_cells = from_the_notes(
        cells["where_the_default_sits"]["cells"], WHERE_CELLS, "where the default sits"
    )
    openai_first = from_the_notes(
        cells["a_rows_of_batches_1_and_2_where_the_user_brings_openai_first"]["rows"],
        OPENAI_FIRST_CELLS,
        "OpenAI first",
    )
    slash_spelling = cells["a_rows_resting_on_an_openai_slash_spelling"]["rows"]
    merged = read_merged(repo_check)
    rows = []
    place_in_batch: Counter = Counter()
    notices_of_ours = 0
    used = set()
    for r in merged:
        batch = int(r["part"])
        place_in_batch[batch] += 1
        key = f"{batch},{place_in_batch[batch]}"
        tools = cell(r["tools_on_chat_completions"], "tools")
        effort = cell(r["sets_reasoning_effort"], "effort")
        notice = cell(r["existing_notice"], "notice")
        where = "not_recorded"
        if r["label"] == "A":
            if key in tools_cells:
                if tools != "yes":
                    sys.exit(f"row {key}: the tools cell is {tools!r}, not the plain yes expected")
                tools = tools_cells[key]
            if key in effort_cells:
                if effort != "no":
                    sys.exit(f"row {key}: the effort cell is {effort!r}, not the plain no expected")
                effort = effort_cells[key]
            where = where_cells.get(key, "not_recorded")
            if batch == 3 and where == "not_recorded":
                sys.exit(f"row {key}: an A row of batch 3 with no place for its default")
            used.add(key)
            # Whether one of the notices found is our own is counted and not published by row:
            # our public issues are few enough that a row marked so could be traced.
            if notice == "yes" and any(a in r["notice_refs"].lower() for a in ours):
                notices_of_ours += 1
        rows.append(
            [
                batch,
                r["label"],
                KIND_OF_REPOSITORY.get(r["kind"].strip().lower(), "other"),
                tools,
                effort,
                notice,
                where,
            ]
        )
    keyed = {*tools_cells, *effort_cells, *where_cells, *slash_spelling, *openai_first}
    if not keyed <= used:
        sys.exit(f"keys that are not A rows: {sorted(keyed - used)}")
    write_tsv(
        out / "repo_check_60.tsv",
        [
            "row",
            "batch",
            "label",
            "kind",
            "tools_on_chat_completions",
            "sets_reasoning_effort",
            "existing_notice",
            "where_the_default_sits",
        ],
        numbered(rows),
    )
    second = read_merged(second_draw)
    if {r["full_name"].lower() for r in second} & {r["full_name"].lower() for r in merged}:
        sys.exit("the second draw holds a repository of the first")
    if any(k.startswith("3,") for k in openai_first):
        sys.exit("batch 3 says this in the column for where the default sits")
    return {
        "repo_check_a_with_a_notice_of_our_own": notices_of_ours,
        "repo_check_a_resting_on_an_openai_slash_spelling": len(slash_spelling),
        "repo_check_a_where_the_user_brings_openai_first_batches_1_and_2": [
            sum(k.startswith(f"{b},") for k in openai_first) for b in (1, 2)
        ],
        "repo_check_a_of_those_where_the_default_provider_was_not_read": sum(
            v.endswith("_was_not_read") for v in openai_first.values()
        ),
        "second_draw_rows": len(second),
        "second_draw_labelled_a": sum(r["label"] == "A" for r in second),
    }


# ---------------------------------------------------------------- the requests of 29 November


def cut_chat_runs(chat_runs: Path, out: Path) -> dict:
    lines = (chat_runs / "outputs_effort.jsonl").read_text(encoding="utf-8").splitlines()
    answers = [json.loads(line) for line in lines]
    prompt_number = {
        p: i for i, p in enumerate(sorted({a["key"].split("|")[0] for a in answers}), 1)
    }
    rows = []
    for i, a in enumerate(answers, 1):
        prompt, setting, run = a["key"].split("|")
        rows.append(
            [
                i,
                int(run) + 1,
                prompt_number[prompt],
                setting,
                ",".join(a["sent_keys"]),
                a["model_id"],
                a["finish_reason"],
                int(bool(a["content"].strip())),
                a["reasoning_tokens"],
            ]
        )
    write_tsv(
        out / "probes" / "chat_runs_120.tsv",
        [
            "row",
            "run",
            "prompt",
            "setting",
            "sent_keys",
            "served_model",
            "finish_reason",
            "has_text",
            "reasoning_tokens",
        ],
        rows,
    )

    generic = {"gpt-6-luna": "max_tokens/gpt-6-luna", "gpt-4o": "max_tokens/gpt-4o (control)"}
    kept = []
    for rec in json.loads((chat_runs / "probe-results.json").read_text(encoding="utf-8")):
        if "sent_keys" not in rec:
            continue  # a row for another model that the published script did not write
        model = rec["probe"].split("/", 1)[1].split(" ")[0]
        label = generic[model] if "max_tokens" in rec["sent_keys"] else rec["probe"]
        kept.append({**rec, "probe": label})
    path = out / "probes" / "probe_max_tokens.json"
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}: {len(kept)} rows")

    # The values the 120 requests carried come from the 8 prompt files. They are not in this
    # folder: they are in the comparison we posted on one project's public issue tracker.
    inputs = [
        json.loads(f.read_text(encoding="utf-8"))["input"]
        for f in sorted((chat_runs / "scenarios").glob("*.json"))
    ]
    limits = {i["max_tokens"] for i in inputs}
    temperatures = {i["temperature"] for i in inputs}
    if len(inputs) != len(prompt_number) or len(limits) != 1 or len(temperatures) != 1:
        sys.exit("the prompt files do not all carry one token limit and one temperature")
    return {
        "chat_runs_prompts": len(inputs),
        "chat_runs_token_limit": limits.pop(),
        "chat_runs_temperature": temperatures.pop(),
        **count_wrong_answers(chat_runs),
    }


# Two comments from our account on that project's issue tracker, posted before the comparison,
# report further requests to gpt-6-luna on the same day: 4 rows of two tables, and 3 runs of each
# of 5 requests under each of 2 settings. Read on 26 December 2026. No record of those requests
# is in this repository, so the count is what the comments say.
REPORTED_IN_TWO_EARLIER_COMMENTS = 4 + 2 * 5 * 3
ACTIONS_RUN = 46219983485


def read_actions_run(log: Path) -> dict:
    """What this repository's own check sent on GitHub Actions on that day, from the run's log."""
    # each line of the log is: job, step, time and text
    lines = [x.split("\t")[-1].split(" ", 1) for x in log.read_text(encoding="utf-8").splitlines()]
    text = " ".join(" ".join(x[1] for x in lines if len(x) == 2).split())
    announced = re.search(
        r"to=(\S+) runs=(\d+) match=\S+ \| (\d+) scenario\(s\) from \S+ -> (\d+) replays", text
    )
    ended = re.search(r"\((\d+) scenario\(s\) x(\d+) runs\) OK (\d+) scenario\(s\) unchanged", text)
    no_effort = re.search(r"gpt-6-luna none on (\d+) scenarios, not sent \([^)]*\) on (\d+)", text)
    if not (announced and ended and no_effort) or announced.group(1) != "gpt-6-luna":
        sys.exit(f"{log} is not the log expected")
    runs, scenarios, replays = (int(n) for n in announced.groups()[1:])
    if (
        replays != runs * scenarios
        or [int(n) for n in ended.groups()] != [scenarios, runs, scenarios]
        or sum(int(n) for n in no_effort.groups()) != scenarios
    ):
        sys.exit(f"{log}: the counts at its start and at its end differ")
    return {
        "actions_run_id": ACTIONS_RUN,
        "actions_run_first_line_utc": min(x[0] for x in lines if x[0].startswith("2026-"))[:16],
        "actions_run_scenarios": scenarios,
        "actions_run_runs_each": runs,
        "actions_run_replays": replays,
        "actions_run_scenarios_with_tools_and_reasoning_effort_none": int(no_effort.group(1)),
        "actions_run_scenarios_unchanged": int(ended.group(3)),
    }


def count_requests_left_out(chat_runs: Path, actions_log: Path) -> dict:
    """Requests to gpt-6-luna on 29 November 2026 that the Report does not count.

    Four files hold a record of them. One is in this repository: the recording its own check is
    compared with. One is the log of that check's run on GitHub Actions. Two belong to the
    comparison and are not in this folder: the answers that `modelpin check` collected, and 20
    further runs of one prompt under each setting. A fifth file lists two requests made through
    a Java client.
    """
    repo_root = Path(__file__).resolve().parents[4]
    recording = ".modelpin/baseline-modelpin-dogfood.json"
    scenarios = json.loads((repo_root / recording).read_text(encoding="utf-8"))["scenarios"]
    answers = [a for runs in scenarios.values() for a in runs]
    if {a["model_id"] for a in answers} != {"gpt-6-luna"} or {
        str(a["ts"])[:10] for a in answers
    } != {"2026-11-29"}:
        sys.exit(f"{recording} is not the recording of 29 November 2026")
    tool_calls = [a for a in answers if a["tool_calls"]]

    def to_luna(name: str) -> int:
        lines = (chat_runs / name).read_text(encoding="utf-8").splitlines()
        return sum(json.loads(x)["key"].split("|")[1].startswith("gpt-6-luna") for x in lines)

    java = (chat_runs / "live-verify.txt").read_text(encoding="utf-8").splitlines()
    return {
        "what": "Requests to gpt-6-luna on 29 November 2026 that the Report does not count.",
        "recording_in_this_repository": recording,
        "answers_in_that_recording": len(answers),
        "of_them_tool_calls": len(tool_calls),
        "of_them_tool_calls_with_reasoning_effort_none": sum(
            a["reasoning_effort"] == "none" for a in tool_calls
        ),
        **read_actions_run(actions_log),
        "comparison_answers_collected_by_modelpin_check": to_luna("outputs.jsonl"),
        "comparison_further_runs_of_one_prompt": to_luna("outputs_rep.jsonl"),
        "comparison_requests_through_a_java_client": sum("gpt-6-luna" in x for x in java),
        "reported_in_two_earlier_comments_and_not_held": REPORTED_IN_TWO_EARLIER_COMMENTS,
        "read_on": "2026-12-26",
    }


# ---------------------------------------------------------------- the requests of 26 December


def cut_sampling(december: Path, out: Path) -> dict:
    """The six requests of 26 December 2026 with one sampling setting each, and a count of the rest.

    sampling.json holds the ten requests of one run. The six are published as they were recorded,
    without the text of the answer. The other four were sent for another question. check.json,
    pilot.json and refused.json hold the other requests to gpt-6-luna of that day that we have a
    record of.
    """

    def load(name: str):
        return json.loads((december / name).read_text(encoding="utf-8"))

    kept, others = [], 0
    for rec in load("sampling.json"):
        if rec["label"].startswith(("temperature ", "top_p ")):
            kept.append({k: v for k, v in rec.items() if k != "message"})
        else:
            others += 1
    path = out / "probes" / "probe_sampling.json"
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}: {len(kept)} rows")

    check = load("check.json")
    replays = [r for runs in check["candidate_runs"].values() for r in runs]
    trial = [r for runs in load("pilot.json")["candidate_runs"].values() for r in runs]
    refused = load("refused.json")
    both = replays + trial
    if (
        {r["model_id"] for r in both} | {r["sent"]["model"] for r in refused} != {"gpt-6-luna"}
        or {str(r["ts"])[:10] for r in both} | {r["at"][:10] for r in refused} != {"2026-12-26"}
        or {r["status"] for r in refused} != {429}
    ):
        sys.exit("check.json, pilot.json or refused.json is not the record of 26 December 2026")
    return {
        "what": "Requests to gpt-6-luna on 26 December 2026 that the Report does not count.",
        "others_in_the_run_of_the_six": others,
        "replays_in_a_run_of_modelpin_check": len(replays),
        "scenarios_that_run_reported_unchanged": sum(
            r["verdict"] == "unchanged" for r in check["results"]
        ),
        "replays_in_a_trial_before_it": len(trial),
        "answered_with_http_429": len(refused),
        "read_on": "2026-12-26",
    }


MISSING = object()


def at(answer: dict, dotted: str):
    """The value at a dotted path of a parsed answer, or MISSING."""
    node = answer
    for key in dotted.split("."):
        if not isinstance(node, dict) or key not in node:
            return MISSING
        node = node[key]
    return node


def as_expected(expected: dict, checked: list[str], parsed: dict) -> bool:
    """Whether one parsed answer holds the values saved with its prompt.

    A list is compared without order and without case; any other value must be equal. A value
    saved as null is one the prompt leaves open, and is not compared.
    """
    if not parsed["ok"]:
        return False
    answer = parsed.get("parsed") or {}
    for path in checked:
        want, got = expected[path], at(answer, path)
        if want is None:
            continue
        if isinstance(want, list):
            if not isinstance(got, list) or sorted(str(x).lower() for x in got) != sorted(
                str(x).lower() for x in want
            ):
                return False
        elif got != want:
            return False
    return True


def count_wrong_answers(chat_runs: Path) -> dict:
    """How often each setting gave an answer that differs from the value saved with its prompt.

    expected.json holds, for each prompt, the values a right answer has. parsed_effort.jsonl
    holds the 120 answers of chat_runs_120.tsv as parsed JSON. parsed_rep.jsonl holds 60 more:
    one prompt, 20 further runs under each of the three settings, sent after the first pass
    showed two wrong answers on it. None of the three is in this folder: they hold the prompts'
    inputs and the answers.
    """
    expected = json.loads((chat_runs / "expected.json").read_text(encoding="utf-8"))
    answers = []
    for name in ("parsed_effort.jsonl", "parsed_rep.jsonl"):
        for line in (chat_runs / name).read_text(encoding="utf-8").splitlines():
            parsed = json.loads(line)
            prompt, setting, _ = parsed["key"].split("|")
            answers.append((name, prompt, setting, parsed))
    # What is compared for a prompt: every saved value that some answer to it has a place for.
    # The other saved entries describe the prompt, not the answer.
    checked = {
        prompt: [
            path
            for path in saved
            if any(
                p == prompt and at(a.get("parsed") or {}, path) is not MISSING
                for _, p, _, a in answers
            )
        ]
        for prompt, saved in expected.items()
    }
    if not all(checked.values()):
        sys.exit("a prompt with nothing to compare")
    runs: Counter = Counter()
    wrong: Counter = Counter()
    for name, prompt, setting, parsed in answers:
        runs[(name, prompt, setting)] += 1
        wrong[(name, prompt, setting)] += not as_expected(expected[prompt], checked[prompt], parsed)
    # How the wrong answers were wrong: a list of five with one item gone and nothing added.
    one_of_five_left_out = 0
    for _, prompt, _, parsed in answers:
        for path in checked[prompt]:
            want, got = expected[prompt][path], at(parsed.get("parsed") or {}, path)
            if isinstance(want, list) and isinstance(got, list) and len(want) == 5:
                left = Counter(str(x).lower() for x in want)
                left.subtract(str(x).lower() for x in got)
                one_of_five_left_out += sorted(n for n in left.values() if n) == [1]
    prompts_with_a_wrong_answer = {p for (_, p, _), n in wrong.items() if n}
    settings_with_a_wrong_answer = {s for (_, _, s), n in wrong.items() if n}
    if len(prompts_with_a_wrong_answer) != 1 or settings_with_a_wrong_answer != {"gpt-6-luna:none"}:
        sys.exit("wrong answers are not confined to one prompt under one setting")
    prompt = prompts_with_a_wrong_answer.pop()

    def total(counter: Counter, setting: str, name: str | None = None) -> int:
        return sum(
            n
            for (f, p, s), n in counter.items()
            if p == prompt and s == setting and name in (None, f)
        )

    def others(counter: Counter, setting: str) -> int:
        return sum(n for (_, p, s), n in counter.items() if p != prompt and s == setting)

    return {
        "prompts_with_a_wrong_answer": 1,
        "that_prompt_effort_none_runs": total(runs, "gpt-6-luna:none"),
        "that_prompt_effort_none_wrong": total(wrong, "gpt-6-luna:none"),
        "that_prompt_effort_none_wrong_within_the_120": total(
            wrong, "gpt-6-luna:none", "parsed_effort.jsonl"
        ),
        "wrong_answers_that_left_one_item_out_of_a_list_of_five": one_of_five_left_out,
        "that_prompt_no_effort_set_runs": total(runs, "gpt-6-luna:dft"),
        "that_prompt_no_effort_set_wrong": total(wrong, "gpt-6-luna:dft"),
        "that_prompt_further_runs_per_setting": total(runs, "gpt-6-luna:none", "parsed_rep.jsonl"),
        "other_prompts_effort_none_runs": others(runs, "gpt-6-luna:none"),
        "other_prompts_effort_none_wrong": others(wrong, "gpt-6-luna:none"),
    }


# ---------------------------------------------------------------- the vendor's page


class Tables(HTMLParser):
    """Every table of a page as rows of cell text, with the nearest heading above it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.heading = ""
        self.in_heading = False
        self.table: dict | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.tables: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = True
            self.heading = ""
        elif tag == "table":
            self.table = {"heading": self.heading.strip(), "rows": []}
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_heading = False
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            self.table["rows"].append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None

    def handle_data(self, data):
        if self.in_heading:
            self.heading += data
        if self.cell is not None:
            self.cell.append(data)


def cut_page(page: Path, out: Path) -> None:
    raw = page.read_bytes()
    parser = Tables()
    parser.feed(raw.decode("utf-8", errors="replace"))
    found = []
    for table in parser.tables:
        header = table["rows"][0]
        affected = next((i for i, h in enumerate(header) if h.startswith("Affected model")), None)
        if affected is None:
            continue
        for row in table["rows"][1:]:
            # only the cell that says which model is shut down: an id that is merely named as
            # the replacement of an older model does not make a row
            if set(row[affected].replace(",", " ").split()) & set(IDS):
                found.append(
                    {
                        "heading_above_the_table": table["heading"],
                        **dict(zip(table["rows"][0], row, strict=True)),
                    }
                )
    record = {
        "source_url": PAGE_URL,
        "read_on": RUN_DATE,
        "covers": "OpenAI's API. Nothing in this folder gives a date for Azure OpenAI.",
        "saved_page_sha256": hashlib.sha256(raw).hexdigest(),
        "saved_page_bytes": len(raw),
        "note": "Every table row of the page whose 'Affected model' cell names one of the nine "
        "ids, cell text as served. The saved page itself is OpenAI's text and is not copied here.",
        "rows": found,
    }
    path = out / "openai_deprecations_2026-12-25.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}: {len(found)} rows")


# ---------------------------------------------------------------- the release


def release_file(release: Path, name: str) -> bytes:
    """One file as it is at the release tag, or stop."""
    raw = (release / name).read_bytes()
    # the id git gives the file: `git rev-parse v0.5.9:<name>` prints the same
    blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()  # noqa: S324 - git's own id
    if blob != RELEASE_BLOBS[name]:
        sys.exit(f"{release / name} is not {name} at {RELEASE_TAG}: git blob {blob}")
    return raw


def cut_help(release: Path, out: Path) -> None:
    """Freeze what `modelpin watch` says about itself, and the Python floor, at the release tag.

    The Report quotes both. The files change with every release, so the Report's verifier reads
    this copy and not the live files.
    """
    tree = ast.parse(release_file(release, "modelpin/cli.py").decode("utf-8"))
    watch = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "watch")
    options = {}
    for default in watch.args.defaults:
        if isinstance(default, ast.Call):
            help_text = [k.value for k in default.keywords if k.arg == "help"]
            if help_text:
                options[ast.literal_eval(default.args[1])] = ast.literal_eval(help_text[0])
    project = tomllib.loads(release_file(release, "pyproject.toml").decode("utf-8"))["project"]
    record = {
        "what": "What `modelpin watch` says about itself and the Python version the package asks "
        f"for, copied unchanged from two files as they are at tag {RELEASE_TAG}.",
        "source_tag": RELEASE_TAG,
        "source_git_blobs": {k: RELEASE_BLOBS[k] for k in ("modelpin/cli.py", "pyproject.toml")},
        "version": project["version"],
        "requires_python": project["requires-python"],
        "watch_docstring": ast.get_docstring(watch).splitlines(),
        "watch_option_help": options,
    }
    path = out / "watch_help_v0.5.9.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}: {len(options)} options")


def cut_registry(release: Path, out: Path) -> None:
    """Freeze the registry entries the nine ids resolve to, as they are at the release tag.

    The Report quotes these entries. The registry file itself changes with every release, so the
    Report's verifier reads this copy and not the live file.
    """
    raw = release_file(release, "data/models.json")
    models = json.loads(raw.decode("utf-8"))["models"]
    by_name = {}
    for m in models:
        for name in [m["id"], *m.get("aliases", [])]:
            by_name[name] = m
    entries = []
    for name in IDS:
        if by_name[name] not in entries:
            entries.append(by_name[name])
    record = {
        "what": "The entries of Modelpin's registry that the nine ids resolve to, copied "
        "unchanged from data/models.json as it is at tag " + RELEASE_TAG + ".",
        "source_file": "data/models.json",
        "source_tag": RELEASE_TAG,
        "source_git_blob": RELEASE_BLOBS["data/models.json"],
        "entries_in_the_registry_at_that_tag": len(models),
        "resolves_to": {name: by_name[name]["id"] for name in IDS},
        "models": entries,
    }
    path = out / "registry_rows_v0.5.9.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}: {len(entries)} entries for {len(IDS)} names")


# ---------------------------------------------------------------- totals


def totals(out: Path, carried: dict, left_out: dict, left_out_december: dict) -> None:
    sampling = json.loads((out / "probes" / "probe_sampling.json").read_text(encoding="utf-8"))
    union = read_tsv(out / "union.tsv")
    repos = read_tsv(out / "repos.tsv")
    sample = read_tsv(out / "line_sample_40.tsv")
    check = read_tsv(out / "repo_check_60.tsv")
    floor_column = next(c for c in union[0] if c.startswith("stars_at_least_"))
    eligible = [r for r in union if r[floor_column] == "1"]
    loose = [r for r in repos if r["jan14_source_loose"] == "1"]
    lines = sorted((int(r["jan14_lines_loose"]) for r in loose), reverse=True)
    a_rows = [r for r in check if r["label"] == "A"]
    record = {
        "what": "Totals of the census of 25 December 2026, of the 40 lines and the 60 "
        "repositories that were read, and of the requests of 29 November and 26 December 2026.",
        "run_date": RUN_DATE,
        "modelpin_version": "0.5.9",
        "ids": IDS,
        "shutdown_date": "2027-01-14",
        "replacement": "gpt-6-luna",
        "size_limit_kb": SIZE_LIMIT_KB,
        "seed_of_the_40_lines": SEED_LINE_SAMPLE,
        "seed_of_the_60_repositories": SEED_REPO_CHECK,
        "recounted_from_the_public_tables": {
            "union_rows": len(union),
            "union_by_outcome": dict(sorted(Counter(r["dropped_because"] for r in union).items())),
            "eligible_by_stars": len(eligible),
            "eligible_by_stars_dropped_for_size": sum(
                r["dropped_because"] == "size_over_60000_kb" for r in eligible
            ),
            "repositories_read": sum(r["status"] == "ok" for r in repos),
            "repositories_not_read": sum(r["status"] != "ok" for r in repos),
            "name_a_14_january_id_in_a_source_file": len(loose),
            "the_same_under_the_strict_rules": sum(r["jan14_source_strict"] == "1" for r in repos),
            "openai_owned_among_them": sum(r["openai_owned"] == "1" for r in loose),
            "matching_lines": sum(lines),
            "matching_lines_strict": sum(int(r["jan14_lines_strict"]) for r in repos),
            "most_lines_in_one_repository": lines[0],
            "line_sample_first_reading": dict(
                sorted(Counter(r["label_first_reading"] for r in sample).items())
            ),
            "line_sample_after_audit": dict(
                sorted(Counter(r["label_after_audit"] for r in sample).items())
            ),
            "line_sample_repositories": len({r["sample_repo"] for r in sample}),
            "repo_check_rows": len(check),
            "repo_check_labels": dict(sorted(Counter(r["label"] for r in check).items())),
            "repo_check_a_by_batch": [sum(r["batch"] == str(n) for r in a_rows) for n in (1, 2, 3)],
            "repo_check_a_with_tools_on_chat_completions": sum(
                r["tools_on_chat_completions"].startswith("yes") for r in a_rows
            ),
            "repo_check_a_tools_by_cell": dict(
                sorted(Counter(r["tools_on_chat_completions"] for r in a_rows).items())
            ),
            "repo_check_a_that_set_reasoning_effort": sum(
                r["sets_reasoning_effort"] == "yes" for r in a_rows
            ),
            "repo_check_a_that_pass_one_through": sum(
                r["sets_reasoning_effort"] == "no_unless_the_caller_supplies_one" for r in a_rows
            ),
            "repo_check_a_with_an_existing_notice": sum(
                r["existing_notice"] == "yes" for r in a_rows
            ),
            "repo_check_a_by_kind": dict(sorted(Counter(r["kind"] for r in a_rows).items())),
            "repo_check_a_of_batch_3_by_where_the_default_sits": dict(
                sorted(
                    Counter(
                        r["where_the_default_sits"] for r in a_rows if r["batch"] == "3"
                    ).items()
                )
            ),
            "requests_of_26_december": len(sampling),
            "requests_of_26_december_by_status": dict(
                sorted(Counter(str(r["status"]) for r in sampling).items())
            ),
        },
        "carried_from_unpublished_files": carried,
        "requests_the_report_does_not_count": left_out,
        "requests_of_26_december_the_report_does_not_count": left_out_december,
        "notice_search": NOTICE_SEARCH,
    }
    path = out / "totals.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}")


def main() -> None:
    if len(sys.argv) != 11:
        sys.exit(__doc__)
    census, repo_check, cells_json, second_draw, chat_runs, actions_log, *rest = (
        Path(a) for a in sys.argv[1:]
    )
    december, page, release, out = rest
    cells = json.loads(cells_json.read_text(encoding="utf-8"))
    (out / "probes").mkdir(parents=True, exist_ok=True)
    carried = cut_union(census, out)
    carried.update(cut_repos(census, out))
    cut_line_sample(census, cells["the_40_lines"], out)
    carried.update(cut_repo_check(repo_check, cells["the_60_repositories"], second_draw, out))
    carried.update(cut_chat_runs(chat_runs, out))
    cut_page(page, out)
    cut_registry(release, out)
    cut_help(release, out)
    left_out_december = cut_sampling(december, out)
    left_out = count_requests_left_out(chat_runs, actions_log)
    totals(out, carried, left_out, left_out_december)


if __name__ == "__main__":
    main()
