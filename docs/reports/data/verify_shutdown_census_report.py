"""Recompute the counts in docs/reports/modelpin-shutdown-census-1.md, and check that the page
says what the files say.

No API key, no network, no Modelpin import: the standard library and the files beside this one.
Run it from the repo root:  python docs/reports/data/verify_shutdown_census_report.py

Exit code 0 when every line is `ok`, 1 when any line is a MISMATCH.

Figures that need a column or a file this folder does not have (star counts, times, file
counts, the prompts and answers of the comparison, which are public elsewhere) cannot be
recounted here. They are in totals.json; this script checks that the page quotes them as that
file gives them, and marks those lines `carried`.

Nothing here reads a file that a release changes: the registry entries the page quotes are
frozen in registry_rows_v0.5.9.json, and the help of `modelpin watch` and the Python floor in
watch_help_v0.5.9.json, so a later release does not change the answer. Every day count is
computed from the writing date the page itself states.
"""

import ast
import datetime
import json
import pathlib
import re
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from math import comb

DATA = pathlib.Path(__file__).resolve().parent
BUNDLE = DATA / "shutdown-census-2026-12-25"
PAGE = DATA.parent / "modelpin-shutdown-census-1.md"
METHODS = BUNDLE / "METHODS.md"
REPO = DATA.parents[2]

IDS = {
    "gpt-4o",
    "gpt-4o-2024-08-06",
    "gpt-4o-2024-11-20",
    "gpt-4o-mini",
    "gpt-4o-mini-2024-07-18",
    "gpt-4.1",
    "gpt-4.1-2025-04-14",
    "gpt-4.1-mini",
    "gpt-4.1-mini-2025-04-14",
}
SHUTDOWN = datetime.date(2027, 1, 14)
CENSUS_DAY = datetime.date(2026, 12, 25)
REQUESTS_DAY = datetime.date(2026, 11, 29)
SAMPLING_DAY = datetime.date(2026, 12, 26)
PUSHED_AFTER = datetime.date(2026, 11, 25)
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
TOOLS_MESSAGE = (
    "Function tools with reasoning_effort are not supported for gpt-6-luna in "
    "/v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort "
    "to 'none'."
)
MAX_TOKENS_MESSAGE = (
    "Unsupported parameter: 'max_tokens' is not supported with this model. Use "
    "'max_completion_tokens' instead."
)
MINIMAL_MESSAGE = (
    "Unsupported value: 'reasoning_effort' does not support 'minimal' with this model. "
    "Supported values are: 'none', 'low', 'medium', 'high', and 'xhigh'."
)
TEMPERATURE_MESSAGE = (
    "Unsupported value: 'temperature' does not support {} with this model. Only the default (1) "
    "value is supported."
)
TOP_P_MESSAGE = (
    "With this reasoning effort, omit the listed fields to keep the model's defaults or use "
    "{\"top_p\": 1}. An explicit 'top_p' of 1 can differ from the model default."
)
HEADLINE = (
    "On 25 December 2026 our script scanned 800 public GitHub repositories: the most-starred of at most "
    "60 MB that carry one of five LLM-related topics and were pushed to in the last 30 days. "
    "In 222 of them (28%), at least one source file names a model id that OpenAI lists for "
    "shutdown on 14 January 2027. Naming an id is not calling it. In a random sample of 40 of "
    "those lines, labelled by an AI model, 4 set an id the code sends (95% interval 3% to 24%) and 23 were not a call "
    "at all."
)

MISMATCHES: list[str] = []
# Every percentage, every "k of n" and every "N days" the recount expects to find on the page.
# Section 8 compares these with what the page holds, so a number that is on the page and in no
# check, or in a check and no longer on the page, is a MISMATCH.
EXPECTED_PERCENT: Counter = Counter()
EXPECTED_K_OF_N: Counter = Counter()
EXPECTED_DAYS: Counter = Counter()
EXPECTED_P: Counter = Counter()


def section(title):
    print(f"\n{'=' * 74}\n{title}\n{'=' * 74}")


def check(what, got, want, tag="ok"):
    """One line per number: what it is, what the files give, and whether that is expected."""
    if got == want:
        print(f"  {tag:7s} {what}: {got}")
    else:
        print(f"  MISMATCH {what}: the files give {got!r}, expected {want!r}")
        MISMATCHES.append(what)


def plain(text):
    """Markdown with quote marks, emphasis and code ticks removed and white space collapsed."""
    lines = [re.sub(r"^\s*>\s?", "", line) for line in text.splitlines()]
    return " ".join(" ".join(lines).replace("*", "").replace("`", "").split())


PAGE_RAW = PAGE.read_text(encoding="utf-8")
PAGE_TEXT = plain(PAGE_RAW)
METHODS_RAW = METHODS.read_text(encoding="utf-8")
METHODS_TEXT = plain(METHODS_RAW)


def raw_part(heading):
    """The markdown of one `## ` section of the page."""
    pieces = re.split(r"(?m)^## ", PAGE_RAW)
    found = [p for p in pieces if p.startswith(heading)]
    if len(found) != 1:
        MISMATCHES.append(f"section {heading!r}")
        print(f"  MISMATCH the page has {len(found)} sections that start with {heading!r}")
        return ""
    return found[0]


def part(heading):
    """The plain text of one `## ` section of the page."""
    return plain(raw_part(heading))


def table_row(heading, label):
    """The plain text of the table row with this label, inside one `## ` section of the page."""
    pieces = [p for p in re.split(r"(?m)^## ", PAGE_RAW) if p.startswith(heading)]
    lines = pieces[0].splitlines() if len(pieces) == 1 else []
    return next((plain(x) for x in lines if plain(x).startswith(f"| {label} |")), "")


def bullet_leads(markdown):
    """The bold opening words of every `- ` bullet, in the order they stand."""
    return [plain(x) for x in re.findall(r"(?ms)^- \*\*(.+?)\*\*", markdown)]


def says(fragment, where=None, doc="page"):
    """The page (or one section of it, or METHODS.md) holds this sentence fragment."""
    text = PAGE_TEXT if where is None else where
    if plain(fragment) in text:
        print(f"  ok      {doc} says: {fragment}")
    else:
        print(f"  MISMATCH {doc} does not say: {fragment}")
        MISMATCHES.append(fragment)


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as fh:
        header = fh.readline().rstrip("\r\n").split("\t")
        return [dict(zip(header, line.rstrip("\r\n").split("\t"), strict=True)) for line in fh]


def pct(k, n, places=0):
    """A share as the page prints it: rounded half up, never by the binary float."""
    step = Decimal(1).scaleb(-places)
    return f"{(Decimal(100 * k) / Decimal(n)).quantize(step, rounding=ROUND_HALF_UP)}%"


def exact_interval(k, n, conf=0.95):
    """Clopper-Pearson two-sided interval, by bisection on the binomial tail."""
    alpha = 1 - conf

    def cdf(x, p):
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(x + 1))

    def solve(below):
        lo, hi = 0.0, 1.0
        for _ in range(200):
            mid = (lo + hi) / 2
            if below(mid):
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    low = 0.0 if k == 0 else solve(lambda p: 1 - cdf(k - 1, p) < alpha / 2)
    high = 1.0 if k == n else solve(lambda p: cdf(k, p) > alpha / 2)
    return low, high


def fisher_exact(k1, n1, k2, n2):
    """Fisher's exact test of k1 of n1 against k2 of n2, two-sided: the sum of every table with
    the same margins that is no more likely than the one seen."""
    k = k1 + k2
    ways = {i: comb(n1, i) * comb(n2, k - i) for i in range(max(0, k - n2), min(k, n1) + 1)}
    return sum(w for w in ways.values() if w <= ways[k1]) / comb(n1 + n2, k)


def p_value(k1, n1, k2, n2, places=2):
    """That test as the page prints it."""
    step = Decimal(1).scaleb(-places)
    return str(Decimal(str(fisher_exact(k1, n1, k2, n2))).quantize(step, rounding=ROUND_HALF_UP))


def bounds(k, n):
    """The two ends of the interval as the page prints them."""
    low, high = exact_interval(k, n)
    return [
        f"{Decimal(str(100 * x)).quantize(Decimal(1), rounding=ROUND_HALF_UP)}%"
        for x in (low, high)
    ]


def interval(k, n):
    low, high = bounds(k, n)
    return f"{low} to {high}"


def thousands(n):
    return f"{n:,}"


def long_date(day):
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def day_of(stamp):
    """The UTC day of a timestamp that is either ISO text or seconds since 1970."""
    if isinstance(stamp, (int, float)):
        return datetime.datetime.fromtimestamp(stamp, datetime.UTC).date().isoformat()
    return str(stamp)[:10]


def on_page(counter, *items):
    """Note numbers the page is expected to print, for the sweeps of section 8."""
    counter.update(items)


def of(k, n, times=1):
    EXPECTED_K_OF_N[(int(k), int(n))] += times


# --------------------------------------------------------------------------
section("0. The day the page was written")
stated = re.search(r"This page was written on (\d{1,2}) ([A-Z][a-z]+) (\d{4})\.", PAGE_TEXT)
if stated and stated.group(2) in MONTHS:
    WRITTEN = datetime.date(
        int(stated.group(3)), MONTHS.index(stated.group(2)) + 1, int(stated.group(1))
    )
    print(f"  ok      the page says it was written on {long_date(WRITTEN)}")
else:
    WRITTEN = CENSUS_DAY
    MISMATCHES.append("writing date")
    print("  MISMATCH the page does not say on which day it was written")
days_left = (SHUTDOWN - WRITTEN).days
age = (WRITTEN - REQUESTS_DAY).days
window = (CENSUS_DAY - PUSHED_AFTER).days
check("the page was written on or after the day of the census", WRITTEN >= CENSUS_DAY, True)
check("and before the shutdown date", WRITTEN < SHUTDOWN, True)
print(f"          days from the writing date to 14 January 2027: {days_left}")
print(f"          days from 29 November 2026 to the writing date: {age}")
check("days from the push cut-off to the census", window, 30)
on_page(EXPECTED_DAYS, days_left, age, age, window)

# --------------------------------------------------------------------------
section("1. OpenAI's page, the nine ids and the days left")
page = json.loads((BUNDLE / "openai_deprecations_2026-12-25.json").read_text(encoding="utf-8"))
rows = page["rows"]
listed = {x for r in rows for x in r["Affected model"].replace(",", " ").split()}
check("rows of the page that name one of the nine ids", len(rows), 4)
check("ids in those rows are exactly the nine", listed == IDS, True)
check("shutdown dates on those rows", sorted({r["Shutdown date"] for r in rows}), ["Jan 14, 2027"])
check(
    "replacements on those rows",
    sorted({r["Recommended replacement"] for r in rows}),
    ["gpt-6-luna"],
)
check("notice dates on those rows", sorted({r["Notice date"] for r in rows}), ["Oct 14, 2026"])
check("page address", page["source_url"], "https://developers.openai.com/api/docs/deprecations")
check("day the page was read", page["read_on"], CENSUS_DAY.isoformat())
says('lists nine model ids with the shutdown date "Jan 14, 2027"')
says('the recommended replacement gpt-6-luna and the notice date "Oct 14, 2026"')
says("<https://developers.openai.com/api/docs/deprecations>, read on 25 December 2026")
says(f"Counted from {long_date(WRITTEN)} that is {days_left} days.")
for r in rows:
    says(f"| {r['Affected model']} | {r['Shutdown date']} | {r['Recommended replacement']} |")
says("That page is about OpenAI's own API. [A] Azure OpenAI sets its own dates")
says("we read no Microsoft page for this Report")

# The registry entries the page quotes, frozen from data/models.json at tag v0.5.9. The live
# registry is not read: it changes with every release.
frozen = json.loads((BUNDLE / "registry_rows_v0.5.9.json").read_text(encoding="utf-8"))
by_id = {m["id"]: m for m in frozen["models"]}
entries = [by_id.get(frozen["resolves_to"].get(i), {}) for i in sorted(IDS)]
check(
    "registry copy: where it was taken from",
    (frozen["source_file"], frozen["source_tag"]),
    ("data/models.json", "v0.5.9"),
)
check("registry copy: the names it resolves", set(frozen["resolves_to"]) == IDS, True)
check("registry entries at that tag", frozen["entries_in_the_registry_at_that_tag"], 112)
check(
    "registry copy: the nine names resolve to an OpenAI entry retired 2027-01-14",
    all(e.get("provider") == "openai" and e.get("retired_at") == "2027-01-14" for e in entries),
    True,
)
check(
    "registry copy: replacement of the nine",
    sorted({e.get("replacement_id") for e in entries}),
    ["gpt-6-luna"],
)
check(
    "registry copy: fetched_at of the nine",
    sorted({e.get("fetched_at") for e in entries}),
    ["2026-12-03"],
)
says("all nine names carry fetched_at 2026-12-03")
says("(data/models.json at tag v0.5.9;")
says("registry_rows_v0.5.9.json")
says("Shutdown dates read on OpenAI's deprecations page on 25 December 2026.")

# --------------------------------------------------------------------------
section("2. The requests of 29 November 2026")
probes = BUNDLE / "probes"
gpt6 = json.loads((probes / "probe_gpt6.json").read_text(encoding="utf-8"))
probe2 = json.loads((probes / "probe2.json").read_text(encoding="utf-8"))
probe5 = json.loads((probes / "probe5.json").read_text(encoding="utf-8"))
maxtok = json.loads((probes / "probe_max_tokens.json").read_text(encoding="utf-8"))
runs = read_tsv(probes / "chat_runs_120.tsv")
totals = json.loads((BUNDLE / "totals.json").read_text(encoding="utf-8"))
carried = totals["carried_from_unpublished_files"]
left_out = totals["requests_the_report_does_not_count"]

luna6 = {r["shape"]: r for r in gpt6 if r["model"] == "gpt-6-luna"}
luna2 = {r["shape"]: r for r in probe2 if r["model"] == "gpt-6-luna"}
check("probe_gpt6.json: requests in all", len(gpt6), 17)
check("probe2.json: requests in all", len(probe2), 12)
check("probe5.json: requests in all", len(probe5), 1)
check("probe_max_tokens.json: requests in all", len(maxtok), 3)
check(
    "probe_gpt6.json: shapes sent to gpt-6-luna",
    sorted(luna6),
    ["chat effort minimal", "chat tools", "chat tools effort none"],
)
check(
    "probe2.json: shapes sent to gpt-6-luna",
    sorted(luna2),
    ["chat tools effort low", "chat tools effort medium"],
)

tools_default = luna6["chat tools"]
check("tools, no reasoning_effort: status", tools_default["status"], 400)
check("tools, no reasoning_effort: message", tools_default["message"], TOOLS_MESSAGE)
tools_none = luna6["chat tools effort none"]
check(
    "tools, reasoning_effort none: status, finish reason, tool call",
    (tools_none["status"], tools_none["finish"], tools_none["tool_calls"], tools_none["served"]),
    (200, "tool_calls", True, "gpt-6-luna"),
)
for effort in ("low", "medium"):
    r = luna2[f"chat tools effort {effort}"]
    check(
        f"tools, reasoning_effort {effort}: status and message",
        (r["status"], r["message"]),
        (400, TOOLS_MESSAGE),
    )
minimal = luna6["chat effort minimal"]
check(
    "no tools, reasoning_effort minimal: status and message",
    (minimal["status"], minimal["message"]),
    (400, MINIMAL_MESSAGE),
)

# what each script put in the body, read from the script text itself
gpt6_py = (probes / "probe_gpt6.py").read_text(encoding="utf-8")
probe2_py = (probes / "probe2.py").read_text(encoding="utf-8")
probe5_py = (probes / "probe5.py").read_text(encoding="utf-8")
maxtok_py = (probes / "probe_max_tokens.py").read_text(encoding="utf-8")
luna_block = gpt6_py[gpt6_py.index('"gpt-6-luna",') : gpt6_py.index("resp_rows")]
bodies = re.findall(r'"gpt-6-luna",\s*"([^"]+)",\s*(\{.*?\}),\s*\),', luna_block, re.S)
shape = {label: " ".join(body.split()) for label, body in bodies}
check("probe_gpt6.py: gpt-6-luna request bodies found", len(shape), 3)
check(
    "probe_gpt6.py: the tools request has tools and no reasoning_effort",
    '"tools": TOOLS' in shape["chat tools"] and "reasoning_effort" not in shape["chat tools"],
    True,
)
check(
    'probe_gpt6.py: the second tools request sets reasoning_effort "none"',
    '"tools": TOOLS' in shape["chat tools effort none"]
    and '"reasoning_effort": "none"' in shape["chat tools effort none"],
    True,
)
check(
    'probe_gpt6.py: the "minimal" request has no tools',
    '"reasoning_effort": "minimal"' in shape["chat effort minimal"]
    and "tools" not in shape["chat effort minimal"],
    True,
)
check(
    "probe_gpt6.py: the first tools request sets no tool_choice (the low and medium ones do)",
    "tool_choice" not in shape["chat tools"],
    True,
)
tools_block = gpt6_py[gpt6_py.index("TOOLS = [") : gpt6_py.index("PLAIN = ")]
check("probe_gpt6.py: function tools in TOOLS", tools_block.count('"type": "function"'), 1)
check(
    "result files that also hold rows for other models",
    sum(any(r["model"] not in ("gpt-6-luna", "gpt-4o") for r in f) for f in (gpt6, probe2, probe5)),
    2,
)
check(
    'probe2.py: tools, tool_choice "auto", effort low and medium, sent to gpt-6-luna',
    all(
        s in probe2_py
        for s in (
            '"tools": TOOLS',
            '"tool_choice": "auto"',
            '"reasoning_effort": effort',
            'for effort in ("low", "medium")',
            '"gpt-6-luna"',
        )
    ),
    True,
)
check(
    "probe5.py: max_tokens 2000, temperature 0.1, top_p 0.1, no reasoning_effort",
    all(s in probe5_py for s in ('"max_tokens": 2000', '"temperature": 0.1', '"top_p": 0.1'))
    and "reasoning_effort" not in probe5_py,
    True,
)
check(
    "probe_max_tokens.py: three bodies with a limit of 16384",
    (maxtok_py.count('"max_tokens": 16384'), maxtok_py.count('"max_completion_tokens": 16384')),
    (2, 1),
)

p5 = probe5[0]
check(
    "max_tokens with temperature and top_p: status, param, message",
    (p5["model"], p5["status"], p5["param"], p5["message"]),
    ("gpt-6-luna", 400, "max_tokens", MAX_TOKENS_MESSAGE),
)
m_old, m_new, m_control = maxtok
check(
    "max_tokens, three keys, gpt-6-luna",
    (m_old["probe"], m_old["sent_keys"], m_old["status"], m_old["error"]["message"]),
    ("max_tokens/gpt-6-luna", ["max_tokens", "messages", "model"], 400, MAX_TOKENS_MESSAGE),
)
check(
    "max_completion_tokens, three keys, gpt-6-luna",
    (m_new["sent_keys"], m_new["status"], m_new["model"]),
    (["max_completion_tokens", "messages", "model"], 200, "gpt-6-luna"),
)
check(
    "max_tokens, three keys, gpt-4o (control)",
    (m_control["sent_keys"], m_control["status"], m_control["model"]),
    (["max_tokens", "messages", "model"], 200, "gpt-4o-2024-08-06"),
)
with_max_tokens = [p5["status"], m_old["status"]]
check("requests to gpt-6-luna that carried max_tokens: 400s", with_max_tokens.count(400), 2)
refusals = {
    *(r["message"] for r in [*luna6.values(), *luna2.values()] if r["status"] == 400),
    p5["message"],
    m_old["error"]["message"],
}
check("different HTTP 400 messages among the requests to gpt-6-luna", len(refusals), 3)
tools_no_effort_400 = [
    s
    for s, r in luna6.items()
    if r["status"] == 400 and "tools" in s.split() and "effort" not in s.split()
]
check("requests with tools and no reasoning_effort that returned 400", len(tools_no_effort_400), 1)
counted_shapes = [*luna6, *luna2]
check(
    "counted requests to gpt-6-luna: none to /v1/responses, none with high or xhigh",
    all(s.startswith("chat") and "high" not in s for s in counted_shapes),
    True,
)

check("chat_runs_120.tsv: rows", len(runs), 120)
by_setting = {
    s: [r for r in runs if r["setting"] == s]
    for s in ("gpt-4o", "gpt-6-luna:dft", "gpt-6-luna:none")
}
check("chat runs: rows per setting", [len(v) for v in by_setting.values()], [40, 40, 40])
prompts = len({r["prompt"] for r in runs})
check("chat runs: prompts", prompts, 8)
per_cell = set(Counter((r["prompt"], r["setting"]) for r in runs).values())
check("chat runs: runs per prompt and setting", per_cell, {5})
check("chat runs: finish reasons", sorted({r["finish_reason"] for r in runs}), ["stop"])
check("chat runs: answers with text", sum(r["has_text"] == "1" for r in runs), 120)
check(
    "chat runs: models that served",
    {s: sorted({r["served_model"] for r in v}) for s, v in by_setting.items()},
    {
        "gpt-4o": ["gpt-4o-2024-08-06"],
        "gpt-6-luna:dft": ["gpt-6-luna"],
        "gpt-6-luna:none": ["gpt-6-luna"],
    },
)
keys = {s: {k for r in v for k in r["sent_keys"].split(",")} for s, v in by_setting.items()}
check(
    "chat runs: body keys, gpt-6-luna with no reasoning_effort",
    sorted(keys["gpt-6-luna:dft"]),
    ["max_completion_tokens", "messages", "model", "response_format"],
)
check(
    "chat runs: body keys, gpt-6-luna with reasoning_effort none",
    sorted(keys["gpt-6-luna:none"]),
    [
        "max_completion_tokens",
        "messages",
        "model",
        "reasoning_effort",
        "response_format",
        "temperature",
    ],
)
check(
    "chat runs: body keys, gpt-4o",
    sorted(keys["gpt-4o"]),
    ["max_tokens", "messages", "model", "response_format", "temperature"],
)
with_temperature = [
    r for r in by_setting["gpt-6-luna:none"] if "temperature" in r["sent_keys"].split(",")
]
check("chat runs to gpt-6-luna that sent temperature", len(with_temperature), 40)
with_format = {r["prompt"] for r in runs if "response_format" in r["sent_keys"].split(",")}
check("chat runs: prompts that send response_format", len(with_format), 4)
reasoned = {s: sum(int(r["reasoning_tokens"]) > 0 for r in v) for s, v in by_setting.items()}
check(
    "chat runs: answers with reasoning tokens, no reasoning_effort", reasoned["gpt-6-luna:dft"], 40
)
check(
    "chat runs: answers with reasoning tokens, reasoning_effort none",
    reasoned["gpt-6-luna:none"],
    0,
)
check(
    "the one-word request with no reasoning_effort: reasoning tokens",
    m_new["usage"]["completion_tokens_details"]["reasoning_tokens"],
    0,
)
check("token limit of the 120 requests", carried["chat_runs_token_limit"], 16384, "carried")
check("temperature of the 80 that sent one", carried["chat_runs_temperature"], 0.7, "carried")

singles = len(luna6) + len(luna2) + 1 + 2
luna_all = singles + len(by_setting["gpt-6-luna:dft"]) + len(by_setting["gpt-6-luna:none"])
gpt4o_all = 1 + len(by_setting["gpt-4o"])
no_tools_no_effort_200 = 1 + len(by_setting["gpt-6-luna:dft"])
check("single requests to gpt-6-luna", singles, 8)
check("requests to gpt-6-luna that the page counts", luna_all, 88)
check("requests to gpt-4o that the page counts", gpt4o_all, 41)
check("no tools, max_completion_tokens, no reasoning_effort: 200s", no_tools_no_effort_200, 41)

# Requests of that day that the page does not count. The first set is in this repository; the
# others are not in this folder, so their counts are carried.
recorded = left_out["answers_in_that_recording"]
in_actions = left_out["actions_run_replays"]
in_comparison = (
    left_out["comparison_answers_collected_by_modelpin_check"]
    + left_out["comparison_further_runs_of_one_prompt"]
    + left_out["comparison_requests_through_a_java_client"]
)
reported = left_out["reported_in_two_earlier_comments_and_not_held"]
held = recorded + in_actions + in_comparison
check("not counted: answers in this repository's own recording", recorded, 40, "carried")
check(
    "not counted: the run of that check on GitHub Actions (run, start, replays)",
    (left_out["actions_run_id"], left_out["actions_run_first_line_utc"], in_actions),
    (46219983485, "2026-11-29T03:21", 40),
    "carried",
)
check(
    "that run: scenarios times runs each",
    left_out["actions_run_scenarios"] * left_out["actions_run_runs_each"],
    in_actions,
)
check(
    "that run: scenarios with tools, all sent with none, and scenarios unchanged",
    (
        left_out["actions_run_scenarios_with_tools_and_reasoning_effort_none"],
        left_out["actions_run_scenarios_unchanged"],
    ),
    (3, 8),
    "carried",
)
check(
    "not counted: in the comparison (modelpin check, further runs, Java client)",
    (
        left_out["comparison_answers_collected_by_modelpin_check"],
        left_out["comparison_further_runs_of_one_prompt"],
        left_out["comparison_requests_through_a_java_client"],
    ),
    (40, 40, 2),
    "carried",
)
check("not counted: reported in two earlier comments", reported, 34, "carried")
check("not counted, with a record: in all", held, 162)
check(
    "the further runs are 20 under each of the two settings",
    left_out["comparison_further_runs_of_one_prompt"],
    2 * carried["that_prompt_further_runs_per_setting"],
)
recording = REPO / left_out["recording_in_this_repository"]
if recording.exists():
    scenarios = json.loads(recording.read_text(encoding="utf-8"))["scenarios"]
    answers = [a for per_scenario in scenarios.values() for a in per_scenario]
    if {day_of(a["ts"]) for a in answers} == {REQUESTS_DAY.isoformat()}:
        tool_calls = [a for a in answers if a["tool_calls"]]
        check("the recording: answers, all of 29 November 2026", len(answers), recorded)
        check("the recording: models", sorted({a["model_id"] for a in answers}), ["gpt-6-luna"])
        check(
            "the recording: tool calls, and those sent with reasoning_effort none",
            (len(tool_calls), sum(a["reasoning_effort"] == "none" for a in tool_calls)),
            (
                left_out["of_them_tool_calls"],
                left_out["of_them_tool_calls_with_reasoning_effort_none"],
            ),
        )
    else:
        print(
            "  skipped the recount of the recording: it has been made again since "
            "29 November 2026, and the page quotes it as it is at tag v0.5.9"
        )
else:
    print(f"  skipped the recount of the recording: {recording} is not in this checkout")
check("the recording: tool calls the page quotes", left_out["of_them_tool_calls"], 15, "carried")

# The one count of answers. The parsed answers are not in this folder.
wrong = carried["that_prompt_effort_none_wrong"]
none_runs = carried["that_prompt_effort_none_runs"]
plain_runs = carried["that_prompt_no_effort_set_runs"]
further = carried["that_prompt_further_runs_per_setting"]
check("wrong answers: prompts that got one", carried["prompts_with_a_wrong_answer"], 1, "carried")
check('wrong answers on that prompt with "none"', (wrong, none_runs), (5, 25), "carried")
check(
    "wrong answers on that prompt with the setting left out",
    (carried["that_prompt_no_effort_set_wrong"], plain_runs),
    (0, 25),
    "carried",
)
check(
    'wrong answers on the other prompts with "none"',
    (carried["other_prompts_effort_none_wrong"], carried["other_prompts_effort_none_runs"]),
    (0, 35),
    "carried",
)
check("runs of that prompt per setting: 5 among the 120 and 20 further", 5 + further, none_runs)
check("the other prompts' runs with none", (prompts - 1) * 5, 35)
early = carried["that_prompt_effort_none_wrong_within_the_120"]
plain_wrong = carried["that_prompt_no_effort_set_wrong"]
one_item = carried["wrong_answers_that_left_one_item_out_of_a_list_of_five"]
check("wrong answers in the first 5 runs with none", early, 2, "carried")
check("wrong answers that left one item out of a list of five", one_item, wrong, "carried")
low, high = exact_interval(wrong, none_runs)
print(
    f"          {wrong}/{none_runs} = {100 * wrong / none_runs:.2f}%, exact 95% {100 * low:.2f}% "
    f"to {100 * high:.2f}%"
)
low, high = exact_interval(plain_wrong, plain_runs)
print(f"          {plain_wrong}/{plain_runs}: exact 95% {100 * low:.2f}% to {100 * high:.2f}%")
p_all = p_value(wrong, none_runs, plain_wrong, plain_runs)
p_further = p_value(wrong - early, further, plain_wrong, further)
check("Fisher's exact test, two-sided, 5 of 25 against 0 of 25", p_all, "0.05")
check("Fisher's exact test, two-sided, 3 of 20 against 0 of 20", p_further, "0.23")
on_page(EXPECTED_P, p_all, p_further)

# The old ids and tools: an earlier Report's cache, in this repository.
drift = json.loads((DATA / "drift_cache_drift-suite.json").read_text(encoding="utf-8"))
old_with_tools = ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"]
all_tool_calls = [
    {
        scenario
        for scenario, traces in drift.get(model, {}).items()
        if len(traces) == 5 and all(t["tool_calls"] for t in traces)
    }
    for model in old_with_tools
]
shared = sorted(set.intersection(*all_tool_calls))
check(
    "drift cache: scenarios where each of the four answered with a tool call in 5 of 5",
    shared[:1] != [],
    True,
)
drift_days = sorted(
    {day_of(t["ts"]) for model in old_with_tools for s in shared[:1] for t in drift[model][s]}
)
check("drift cache: the day of those runs", drift_days, ["2026-06-24"])
check(
    "drift cache: which of the nine ids it holds",
    sorted(IDS & set(drift)),
    sorted(old_with_tools),
)

says("The census read its repositories on 25 December 2026.")
says(
    f"The requests to gpt-6-luna that this page counts were sent on {long_date(REQUESTS_DAY)}, and "
    f"six more on {long_date(SAMPLING_DAY)}."
)
says(
    f"OpenAI's deprecations page was read on {long_date(CENSUS_DAY)}. This page was written on "
    f"{long_date(WRITTEN)}."
)
opening = part("If you use OpenAI's API")
says(
    f"{WORDS[len(refusals) - 1].capitalize()} request shapes came back as HTTP 400 "
    "(a third is item 5 of the checklist).",
    opening,
)
says("Every count in this section is of the requests this page counts", opening)
check(
    "numbered items in the short version",
    len(re.findall(r"(?m)^\d+\. \*\*", raw_part("If you use OpenAI's API"))),
    2,
)
says("2 of 2 requests that carried max_tokens returned HTTP 400", opening)
says("The first of the two had three keys: model, messages and max_tokens.", opening)
says(MAX_TOKENS_MESSAGE, opening)
says("with max_completion_tokens in its place returned 200 (1 request)", opening)
says("with max_tokens returned 200 on gpt-4o (1 request, the control)", opening)
says("1 request with one function tool and no reasoning_effort returned HTTP 400", opening)
says(TOOLS_MESSAGE, opening)
says('with reasoning_effort: "none" returned 200 with a tool call (1 request)', opening)
says(
    'A near-identical request with "low" and with "medium" returned the same 400 (1 request each)',
    opening,
)
says("We hold no record of a tools request to any of the nine old ids that day.", opening)
says(
    "An older record in this repository: on 24 June 2026 gpt-4o, gpt-4o-mini, gpt-4.1 and "
    "gpt-4.1-mini each answered with a tool call in 5 of 5 runs of one scenario, on another "
    "prompt (docs/reports/data/drift_cache_drift-suite.json).",
    opening,
)
says(f"returned 200 in {no_tools_no_effort_200} of {no_tools_no_effort_200} requests", opening)
says(
    f"Of the requests of 29 November this page counts {luna_all} to gpt-6-luna ({singles} single "
    f"requests and two sets of 40) and {gpt4o_all} to gpt-4o, all sent {age} days before this page "
    "was written.",
    opening,
)
says(
    f"They are not all we sent that day: at least {held} more went to gpt-6-luna: {recorded} "
    f"replays in a recording for this repository's own check, {in_actions} replays in a run of "
    f"that check on GitHub the same day, and {in_comparison} requests in a comparison we posted "
    "on one project's public issue tracker. A replay that calls tools sends more than one "
    "request, so the true number is higher.",
    opening,
)
says(
    f"[A] Two earlier comments of ours on that tracker report {reported} beyond those; no "
    "record of them is in this repository",
    opening,
)
says("None of them contradicts an answer on this page.", opening)
says("lists the ones counted here", opening)
of(2, 2)
of(no_tools_no_effort_200, no_tools_no_effort_200)
of(5, 5)

checklist = part("What to check in your own code")
check(
    "numbered items in the checklist",
    len(re.findall(r"(?m)^\d+\. \*\*", raw_part("What to check in your own code"))),
    6,
)
says(
    "Items 2 to 6 are built from the requests this page counts; item 1 comes from the census. "
    "Item 4 also quotes runs it does not count, and says so.",
    checklist,
)
says(f"Each of the {wrong} left one item out of a list of five.", checklist)
says("2 of 2 requests on 29 November 2026", checklist)
says("max_completion_tokens, and 1 request with it returned 200", checklist)
says("1 of 1 request on 29 November 2026", checklist)
says('reasoning_effort: "none" returned 200 with a tool call (1 request)', checklist)
says('"low" and "medium" returned the 400 (1 request each)', checklist)
says("We hold no record of a tools request to /v1/responses on gpt-6-luna that day", checklist)
says("The single one-word request that left the setting out reported 0 as well.", checklist)
says("1 request that set it, with no tools, returned HTTP 400", checklist)
says(f"the API reported reasoning tokens on {reasoned['gpt-6-luna:dft']} of 40 answers", checklist)
says(f"it reported them on {reasoned['gpt-6-luna:none']} of 40", checklist)
says(MINIMAL_MESSAGE, checklist)
says("In our sample of 40 matching lines, labelled by an AI model, 4 were.", checklist)
check(
    "a search for gpt-4o and gpt-4.1 finds all nine",
    all("gpt-4o" in i or "gpt-4.1" in i for i in IDS),
    True,
)
check(
    "and misses an enum spelling such as Gpt4oMini",
    any(word in "Gpt4oMini".lower() for word in ("gpt-4o", "gpt-4.1")),
    False,
)
says("It misses a name spelled another way, such as an SDK enum like Gpt4oMini.", checklist)
says(
    f"In our own comparison that day, one of the {prompts} prompts gave a wrong answer in "
    f'{wrong} of {none_runs} runs with "none", against '
    f"{plain_wrong} of {plain_runs} with the setting left out ({pct(wrong, none_runs)}, 95% "
    f"interval {interval(wrong, none_runs)}; {plain_wrong} of {plain_runs} is "
    f"{interval(plain_wrong, plain_runs)}; Fisher's exact test, two-sided, p = {p_all}).",
    checklist,
)
says(
    f"We added the {further} further runs because the first {none_runs - further} showed {early} "
    f"wrong answers; on those {further} alone it was {wrong - early} against {plain_wrong} "
    f"(p = {p_further}).",
    checklist,
)
on_page(EXPECTED_PERCENT, pct(wrong, none_runs), *bounds(wrong, none_runs))
on_page(EXPECTED_PERCENT, *bounds(plain_wrong, plain_runs))
says(
    f'On the other {prompts - 1} prompts "none" gave no wrong answer in '
    f"{carried['other_prompts_effort_none_runs']} runs.",
    checklist,
)
says(
    f'The runs with "none" also set temperature {carried["chat_runs_temperature"]}, so this '
    "count does not separate the two settings",
    checklist,
)
says(
    f"{further} of each {none_runs} runs are among the requests this page does not count",
    checklist,
)
of(2, 2)
of(1, 1)
of(reasoned["gpt-6-luna:dft"], 40)
of(reasoned["gpt-6-luna:none"], 40)
of(wrong, none_runs)
of(plain_wrong, plain_runs, 2)
of(further, none_runs)

ran = part("What we ran, so you can check it")
says("gpt-4o as the control, served as gpt-4o-2024-08-06", ran)
says(
    f"[M] The {luna_all} requests of that day to gpt-6-luna that this page counts, with their "
    "file under probes/:",
    ran,
)
says(
    "| one function tool, max_completion_tokens | 1 | 400, the function-tools message | "
    "probe_gpt6.json |",
    ran,
)
says(
    '| the same, with reasoning_effort: "none" | 1 | 200, finish reason tool_calls | '
    "probe_gpt6.json |",
    ran,
)
says(
    '| one function tool, tool_choice: "auto", max_completion_tokens, reasoning_effort: "low" '
    "| 1 | 400, the function-tools message | probe2.json |",
    ran,
)
says(
    '| the same, with reasoning_effort: "medium" | 1 | 400, the function-tools message | '
    "probe2.json |",
    ran,
)
says(
    '| no tools, max_completion_tokens, reasoning_effort: "minimal" | 1 | 400, unsupported '
    "value | probe_gpt6.json |",
    ran,
)
says("Two of the result files also hold rows for other models", ran)
says(
    f"| 8 prompts, 5 runs each: max_completion_tokens {carried['chat_runs_token_limit']} | 40 | 200, 40 of 40 |",
    ran,
)
says(
    f"max_completion_tokens {carried['chat_runs_token_limit']}, temperature "
    f"{carried['chat_runs_temperature']}, reasoning_effort: \"none\" | 40 | 200, 40 of 40 |",
    ran,
)
says(
    f"with max_tokens 16384 and temperature {carried['chat_runs_temperature']} (40 requests, 200 on 40 of 40",
    ran,
)
says(
    "| max_tokens 2000, temperature 0.1, top_p 0.1 | 1 | 400, the max_tokens message | probe5.json |",
    ran,
)
says("| max_tokens 16384 | 1 | 400, the max_tokens message | probe_max_tokens.json |", ran)
says("| max_completion_tokens 16384 | 1 | 200 | probe_max_tokens.json |", ran)
says(f"{len(with_format)} of the 8 prompts also send response_format", ran)
says("its 120 rows are 120 answers with status 200", ran)
says(
    "This folder leaves out the prompts and the answers; both are in the comparison we posted "
    "on that project's public issue tracker on 29 November 2026.",
    ran,
)
says("[M] Not counted on this page, all to gpt-6-luna on the same day:", ran)
says(
    f"- {recorded} replays recorded for this repository's own check, in "
    f"{left_out['recording_in_this_repository']} at the repository root, as it is at tag "
    f"v0.5.9. In {left_out['of_them_tool_calls']} of them the model called a tool, each sent with "
    'reasoning_effort: "none".',
    ran,
)
says(
    f"- {in_actions} replays in the run of that check on GitHub Actions, run "
    f"{left_out['actions_run_id']}, at "
    f"{left_out['actions_run_first_line_utc'][-5:]} UTC ({left_out['actions_run_scenarios']} "
    f"scenarios, {left_out['actions_run_runs_each']} runs each).",
    ran,
)
check(
    "requests listed as not counted: lines of the list",
    len(re.findall(r"(?m)^- (?:`\[A\]` )?\d+ ", raw_part("What we ran, so you can check it"))),
    4,
)
says(
    f"- {in_comparison} in that comparison: "
    f"{left_out['comparison_answers_collected_by_modelpin_check']} answers collected by "
    f"modelpin check, {left_out['comparison_further_runs_of_one_prompt']} further runs of one "
    f'prompt ({further} with no reasoning_effort and {further} with "none"), and '
    f"{left_out['comparison_requests_through_a_java_client']} requests through a Java client.",
    ran,
)
says(f"- [A] {reported} that two earlier comments of ours on that tracker report.", ran)
says("not a log of that day: there may be others", ran)
of(40, 40, 3)
of(len(with_format), 8)

limits = part("What this does not show")
says(
    f"This page counts {len(with_temperature)} requests to gpt-6-luna with temperature "
    f"{carried['chat_runs_temperature']} that returned 200, and every one of them also set "
    'reasoning_effort: "none".',
    limits,
)
says(
    "The only request of 29 November counted here that sent temperature with no reasoning_effort "
    "also carried max_tokens and was refused for that",
    limits,
)
says(f"The requests of 29 November are {age} days old, and few.", limits)
says("On this page each 400 of that day rests on 1 or 2 requests.", limits)
says(
    "The tools finding has no same-day control. We hold no record of a tools request to any of "
    "the nine old ids that day. This page counts none to /v1/responses on gpt-6-luna, and none "
    'with "high" '
    'or "xhigh".',
    limits,
)
says(
    f"This page compares answers in one place only, item 4 of the checklist, and there on "
    f"{prompts} prompts rendered by one project's code. We wrote the request text in 6 of the "
    f"{prompts}, including the one that gave wrong answers.",
    limits,
)
# Who wrote the request text of each prompt is said in the comparison we posted, not in a file
# of this folder, so this count is quoted and not recounted.
of(6, prompts)
check(
    "limits listed under 'What this does not show', in order",
    bullet_leads(raw_part("What this does not show")),
    [
        "Naming is not calling.",
        "No breakage was measured in anyone's repository.",
        "One day, one commit.",
        "The size limit, and what it removed.",
        'Not "LLM repositories".',
        "OpenAI's own SDKs are counted.",
        "One reading of the 40 lines, by an AI model,",
        "The check of 60 was read by an AI model",
        "What the detector does not read can only push the count down:",
        "Azure is not covered.",
        "Each answer about temperature and top_p alone rests on one request.",
        f"The requests of 29 November are {age} days old, and few.",
        "The tools finding has no same-day control.",
        "Accepted is not the same as unchanged.",
        "One endpoint, one key.",
    ],
)

# --------------------------------------------------------------------------
section("2b. The six requests of 26 December 2026")
sampling_raw = (probes / "probe_sampling.json").read_text(encoding="utf-8")
sampling = json.loads(sampling_raw)
same_in_all = {
    "model": "gpt-6-luna",
    "messages": [{"role": "user", "content": "Reply with the word ok."}],
    "max_completion_tokens": 64,
}
settings = [
    (name, value) for r in sampling for name, value in r["sent"].items() if name not in same_in_all
]
check("probe_sampling.json: requests in all", len(sampling), 6)
check(
    "the one setting of each request",
    settings,
    [
        ("temperature", 0),
        ("temperature", 0.1),
        ("temperature", 0.3),
        ("temperature", 0.7),
        ("temperature", 1),
        ("top_p", 0.1),
    ],
)
check(
    "the rest of every body: model, message, a limit of 64, and so no reasoning_effort or tools",
    [r["sent"] for r in sampling] == [{**same_in_all, n: v} for n, v in settings],
    True,
)
check(
    "labels name the setting",
    [r["label"] for r in sampling] == [f"{n} {v}" for n, v in settings],
    True,
)
check(
    "time of each (UTC): one day, one minute",
    [r["at"] for r in sampling],
    [f"{SAMPLING_DAY.isoformat()}T07:45:{s}+00:00" for s in ("05", "06", "06", "07", "08", "09")],
)
check("statuses", [r["status"] for r in sampling], [400, 400, 400, 400, 200, 400])
check(
    "columns of every row, with no text of an answer",
    {tuple(r) for r in sampling},
    {("at", "label", "sent", "status", "error", "finish_reason", "served", "usage")},
)
check(
    "nothing in the file is shaped like a key or a project or organisation id",
    re.findall(r"\bsk-|\b(?:proj|org)[_-]", sampling_raw),
    [],
)
for (name, value), r in zip(settings, sampling, strict=True):
    if r["status"] == 200:
        check(
            f"{name} {value}: error, finish reason and served model",
            (r["error"], r["finish_reason"], r["served"]),
            (None, "stop", "gpt-6-luna"),
        )
        no_reasoning = {
            "reasoning_tokens": 0,
            "audio_tokens": 0,
            "accepted_prediction_tokens": 0,
            "rejected_prediction_tokens": 0,
        }
        check(
            f"{name} {value}: usage",
            r["usage"],
            {
                "prompt_tokens": 12,
                "completion_tokens": 4,
                "total_tokens": 16,
                "prompt_tokens_details": {
                    "cached_tokens": 0,
                    "cache_write_tokens": 0,
                    "audio_tokens": 0,
                },
                "completion_tokens_details": no_reasoning,
            },
        )
        continue
    want = {
        "type": "invalid_request_error",
        "code": "unsupported_value" if name == "temperature" else "unsupported_parameter",
        "param": name,
        "message": (TEMPERATURE_MESSAGE.format(value) if name == "temperature" else TOP_P_MESSAGE),
    }
    check(f"{name} {value}: the error", r["error"], want)
    check(
        f"{name} {value}: no finish reason, served model or usage",
        (r["finish_reason"], r["served"], r["usage"]),
        (None, None, None),
    )
# the public script is read as text and never run: its constants must give the six bodies above
sampling_py = (probes / "probe_sampling.py").read_text(encoding="utf-8")
fixed = {
    node.targets[0].id: ast.literal_eval(node.value)
    for node in ast.parse(sampling_py).body
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
}
check(
    "probe_sampling.py: address, and the six bodies equal the ones in the file",
    (
        fixed["URL"],
        [
            {
                "model": fixed["MODEL"],
                "messages": fixed["MESSAGES"],
                "max_completion_tokens": fixed["MAX_COMPLETION_TOKENS"],
                name: value,
            }
            for name, value in fixed["SETTINGS"]
        ]
        == [r["sent"] for r in sampling],
        '"reasoning_effort"' in sampling_py,
    ),
    ("https://api.openai.com/v1/chat/completions", True, False),
)

answers_by_setting = {s: r["status"] for s, r in zip(settings, sampling, strict=True)}
refused_t = [
    str(v) for (n, v), code in answers_by_setting.items() if (n, code) == ("temperature", 400)
]
accepted_t = [
    str(v) for (n, v), code in answers_by_setting.items() if (n, code) == ("temperature", 200)
]
refused_p = [str(v) for (n, v), code in answers_by_setting.items() if (n, code) == ("top_p", 400)]
refused_list = f"{', '.join(refused_t[:-1])} and {''.join(refused_t[-1:])}"
accepted_list, refused_p_list = " and ".join(accepted_t), " and ".join(refused_p)
values_t, values_p = (sum(n == name for n, _ in settings) for name in ("temperature", "top_p"))
refusals_26 = len(refused_t) + len(refused_p)
check("every setting was sent once", len(answers_by_setting), len(sampling))
check("refused and accepted", (refusals_26, len(accepted_t)), (5, 1))

december = totals["requests_of_26_december_the_report_does_not_count"]
others_26 = december["others_in_the_run_of_the_six"]
replays_26 = december["replays_in_a_run_of_modelpin_check"]
trial_26 = december["replays_in_a_trial_before_it"]
unchanged_26 = december["scenarios_that_run_reported_unchanged"]
limited_26 = december["answered_with_http_429"]
left_out_26 = others_26 + replays_26 + trial_26 + limited_26
check(
    "not counted: others of that run, replays of modelpin check, of its trial, HTTP 429",
    (others_26, replays_26, trial_26, limited_26),
    (4, 48, 4, 3),
    "carried",
)
check("scenarios the run of modelpin check reported unchanged", unchanged_26, 8, "carried")
check("not counted on 26 December: in all", left_out_26, 59)

gpt4o_with_temperature = [
    r for r in by_setting["gpt-4o"] if "temperature" in r["sent_keys"].split(",")
]
check("29 November: chat runs to gpt-4o that sent temperature", len(gpt4o_with_temperature), 40)
check(
    "29 November: the 41 with no tools and no reasoning_effort sent neither setting",
    {"temperature", "top_p"} & (keys["gpt-6-luna:dft"] | set(m_new["sent_keys"])),
    set(),
)
check(
    "29 November: a request other than the one of probe5.py that sent top_p",
    any("top_p" in k for k in keys.values())
    or any('"top_p"' in s for s in (gpt6_py, probe2_py, maxtok_py)),
    False,
)

six = WORDS.get(len(sampling))
says(
    f"On {long_date(SAMPLING_DAY)} we sent {six} more requests of that kind, each with one sampling "
    f"setting added: temperature {refused_list} and top_p {refused_p_list} returned HTTP 400, and "
    f"temperature {accepted_list} returned 200 (1 request each; item 6 of the checklist).",
    opening,
)
says(
    f"The {six} of 26 December are counted apart from the {luna_all}; at least {left_out_26} more "
    "went to gpt-6-luna that day.",
    opening,
)
says(
    "6. temperature and top_p. If a request to gpt-6-luna on Chat Completions sends one of them "
    f"and no reasoning_effort, look for a 400. On {long_date(SAMPLING_DAY)} we sent "
    f"{len(sampling)} such requests, with one setting in each. temperature {refused_list} returned "
    "HTTP 400 (1 request each). The message for 0 was "
    f'"{TEMPERATURE_MESSAGE.format(settings[0][1])}"; for the other '
    f"{WORDS.get(len(refused_t) - 1)} it is the same with their own value. temperature "
    f"{accepted_list} returned 200 (1 request). top_p {refused_p_list} "
    f'returned HTTP 400 (1 request): "{TOP_P_MESSAGE}" So each of the {refusals_26} refusals '
    "rests on one request.",
    checklist,
)
says(
    "Two other ways returned 200 on 29 November 2026, on other prompts: a request with neither "
    f"setting and no reasoning_effort ({no_tools_no_effort_200} of {no_tools_no_effort_200}), and one with "
    f"temperature {carried['chat_runs_temperature']} and reasoning_effort: \"none\" "
    f"({len(with_temperature)} of {len(by_setting['gpt-6-luna:none'])}). The second is a change of "
    "its own: see item 4. This page counts no request with top_p 1, and none with top_p and "
    '"none".',
    checklist,
)
check(
    "the section on them is headed by their day",
    f"\n### The requests of {long_date(SAMPLING_DAY)}\n" in PAGE_RAW,
    True,
)
says(
    f"- Model and endpoint: {same_in_all['model']} on {fixed['URL']}, plain HTTPS requests with our "
    "own key.",
    ran,
)
says(
    f"- Date: {long_date(SAMPLING_DAY)}, all {six} at {sampling[0]['at'][11:16]} UTC. Each row of "
    "the file has its time.",
    ran,
)
says(
    f'- Body: the message "{same_in_all["messages"][0]["content"]}", max_completion_tokens '
    f"{same_in_all['max_completion_tokens']}, no reasoning_effort, and one sampling setting.",
    ran,
)
says(f"The {six} requests, with their answers in probes/probe_sampling.json:", ran)
table_26 = " ".join(
    f"| {name} {value} | 1 | {r['status']}"
    + (f", {r['error']['code'].replace('_', ' ')}" if isinstance(r["error"], dict) else "")
    + " |"
    for (name, value), r in zip(settings, sampling, strict=True)
)
says(f"| Sampling setting | Requests | Answer | |---|---|---| {table_26} [M] Not counted", ran)
says(
    f"Not counted on this page, to gpt-6-luna on the same day: at least {left_out_26}. Of these, "
    f"{others_26} were sent in the same run for another question; one of the {others_26} sent "
    "temperature 0.1 with no reasoning_effort, on another prompt, and got the same 400 as in the "
    f"table. {replays_26 + trial_26} are replays in two runs of modelpin check from gpt-4o on this "
    f"repository's example scenarios: {replays_26} in one run (8 scenarios, 6 runs each) and "
    f"{trial_26} in a trial just before it (2 scenarios, 2 runs each). The run of {replays_26} "
    f"reported no change on the {unchanged_26} scenarios.",
    ran,
)
says(
    "A run of that size can miss a change that shows only in some answers, and this page draws "
    "nothing from it. The trial was too small to report a change. Those scenarios set temperature "
    "0; Modelpin's code leaves that out for this model, and the run records do not hold the "
    f"request bodies, so that is read from the code. {limited_26} got HTTP 429 because our own "
    "project had reached its spending limit, and measured nothing. A replay that calls tools sends "
    "more than one request, so the true number is higher. None of the answers on record "
    "contradicts one on this page. There may be others.",
    ran,
)
says(
    f"Each answer about temperature and top_p alone rests on one request. The {six} of "
    f"{long_date(SAMPLING_DAY)} were sent in one minute, with one short prompt. They cover "
    f"{WORDS.get(values_t)} values of temperature and {WORDS.get(values_p)} of top_p; this page does "
    f"not say what another value gets. None of the {six} went to one of the nine old ids. On "
    f"29 November 2026 gpt-4o took temperature {carried['chat_runs_temperature']} in "
    f"{len(gpt4o_with_temperature)} of {len(by_setting['gpt-4o'])} requests, on other prompts.",
    limits,
)
of(no_tools_no_effort_200, no_tools_no_effort_200)
of(len(with_temperature), len(by_setting["gpt-6-luna:none"]))
of(len(gpt4o_with_temperature), len(by_setting["gpt-4o"]))

# --------------------------------------------------------------------------
section("3. The 60 repositories")
sixty = read_tsv(BUNDLE / "repo_check_60.tsv")
labels = Counter(r["label"] for r in sixty)
a_rows = [r for r in sixty if r["label"] == "A"]
tools_cells = Counter(r["tools_on_chat_completions"] for r in a_rows)
tools = [r for r in a_rows if r["tools_on_chat_completions"].startswith("yes")]
opt_in = tools_cells["yes_opt_in_only"]
caller_supplies = tools_cells["yes_when_the_caller_or_prompt_file_supplies_them"]
in_dependency = tools_cells["yes_request_built_in_a_dependency_not_read"]
not_located = tools_cells["yes_line_that_fills_tools_not_located_in_one_caller"]
sets_effort = [r for r in a_rows if r["sets_reasoning_effort"] == "yes"]
passes_effort = [r for r in a_rows if r["sets_reasoning_effort"].startswith("no_unless")]
notice = [r for r in a_rows if r["existing_notice"] == "yes"]
ours = carried["repo_check_a_with_a_notice_of_our_own"]
shape_400 = [r for r in tools if r["sets_reasoning_effort"] != "yes"]
kinds = Counter(r["kind"] for r in a_rows)
other_kinds = len(a_rows) - kinds["application"] - kinds["library_or_sdk"]
batches = sorted(Counter(r["batch"] for r in sixty).items())
by_batch = [sum(r["batch"] == str(n) and r["label"] == "A" for r in sixty) for n in (1, 2, 3)]
sorted_batches = sorted(
    {r["batch"] for r in a_rows if r["where_the_default_sits"] != "not_recorded"}
)
where = Counter(r["where_the_default_sits"] for r in a_rows if r["batch"] == "3")
slash = carried["repo_check_a_resting_on_an_openai_slash_spelling"]
first_1, first_2 = carried["repo_check_a_where_the_user_brings_openai_first_batches_1_and_2"]
first_unread = carried["repo_check_a_of_those_where_the_default_provider_was_not_read"]
first_3 = where["shipped_code_once_the_user_picks_openai"]
openai_first = first_1 + first_2 + first_3
second_rows = carried["second_draw_rows"]
second_a = carried["second_draw_labelled_a"]
search = totals["notice_search"]
# section 4 recounts this from repos.tsv and section 6 checks totals.json against that recount
strict_in_totals = totals["recounted_from_the_public_tables"]["the_same_under_the_strict_rules"]
check("repositories read", len(sixty), 60)
check(
    "columns of the table",
    list(sixty[0]),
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
)
check("batches, and repositories each", batches, [("1", 20), ("2", 20), ("3", 20)])
check("labels", dict(sorted(labels.items())), {"A": 28, "B": 17, "C": 1, "D": 13, "U": 1})
check("A by batch", by_batch, [7, 10, 11])
check("of the A: can send tools on Chat Completions", len(tools), 10)
check(
    "of the A: the tools cells",
    dict(sorted(tools_cells.items())),
    {
        "no": 18,
        "yes": 3,
        "yes_line_that_fills_tools_not_located_in_one_caller": 1,
        "yes_opt_in_only": 1,
        "yes_request_built_in_a_dependency_not_read": 3,
        "yes_when_the_caller_or_prompt_file_supplies_them": 2,
    },
)
check("of the A: set reasoning_effort", len(sets_effort), 0)
check("of the A: pass one through if the caller supplies it", len(passes_effort), 5)
check("of the A: already had a notice", len(notice), 11)
check("of those: one of the notices is ours", ours, 2, "carried")
check("A with tools and no reasoning_effort set", len(shape_400), 10)
check(
    "A by kind",
    dict(sorted(kinds.items())),
    {
        "application": 15,
        "gateway_or_proxy": 1,
        "library_or_sdk": 9,
        "other": 2,
        "tutorial_or_course": 1,
    },
)
check("batches that sorted their A rows by where the default sits", sorted_batches, ["3"])
check(
    "A of batch 3 by where the default sits",
    dict(sorted(where.items())),
    {
        "demo_example_project_generator_or_helper": 4,
        "shipped_code": 6,
        "shipped_code_once_the_user_picks_openai": 1,
    },
)
check("A that rest on an openai/<id> spelling", slash, 1, "carried")
check(
    "A where the user brings OpenAI first: batch 1, batch 2 and the two together",
    (first_1, first_2, first_1 + first_2),
    (3, 5, 8),
    "carried",
)
check("the same with the one of batch 3", openai_first, 9, "carried")
check("of those: which provider is the default was not read", first_unread, 1, "carried")
check(
    "no batch has more of them than it has A",
    first_1 <= by_batch[0] and first_2 <= by_batch[1] and first_3 <= by_batch[2],
    True,
)
check("the second draw: rows and A", (second_rows, second_a), (60, 27), "carried")
check(
    "rows that are not A carry no tools, effort or notice answer, except the undecided one",
    Counter(
        r["label"]
        for r in sixty
        if r["label"] != "A" and r["tools_on_chat_completions"] != "not_recorded"
    ),
    Counter({"U": 1}),
)
check(
    "notice search: the two words that are whole ids, and the stem",
    (search["words_that_are_whole_ids"], search["word_that_is_a_stem"]),
    (["gpt-4o", "gpt-4.1"], "deprecat"),
)
check(
    "notice search: results for the stem and for the whole word in two repositories",
    (
        search["results_for_the_stem_in_two_repositories"],
        search["results_for_deprecated_in_the_same_two"],
    ),
    ([0, 2], [96, 1506]),
    "carried",
)
for name, k, n in (
    ("A", labels["A"], 60),
    ("B", labels["B"], 60),
    ("C", labels["C"], 60),
    ("D", labels["D"], 60),
    ("U", labels["U"], 60),
    ("tools, of the A", len(tools), len(a_rows)),
    ("reasoning_effort, of the A", len(sets_effort), len(a_rows)),
    ("notice, of the A", len(notice), len(a_rows)),
    ("the 400 shape, of 60", len(shape_400), 60),
):
    low, high = exact_interval(k, n)
    print(
        f"          {name}: {k}/{n} = {100 * k / n:.2f}%, exact 95% {100 * low:.2f}% to {100 * high:.2f}%"
    )

sixty_part = part("Sixty repositories")
says(
    "60 of the 210 repositories that the census flags under its stricter rules were drawn at random (seed 20261226)",
    sixty_part,
)
says(
    "In each, the matching lines and the code around them were read at the commit the census "
    "had scanned (a few callers and one library on their default branch)",
    sixty_part,
)
for label in "ABCDU":
    k = labels[label]
    tail = f"| {k} | {pct(k, 60)} | {interval(k, 60)} |"
    check(
        f"table row {label} ends with {tail}",
        table_row("Sixty repositories", label).endswith(tail),
        True,
    )
    on_page(EXPECTED_PERCENT, pct(k, 60), *bounds(k, 60))
check(
    "table row U says why it was not decided",
    "| not decided: the code does not say which host the request goes to |"
    in table_row("Sixty repositories", "U"),
    True,
)
says("exact (Clopper-Pearson) binomial interval, two-sided, 95%", sixty_part)
says("they were drawn without replacement from 210", sixty_part)
says(f"For the {len(a_rows)} labelled A, three more things were recorded", sixty_part)
says(
    f"The labels record {len(tools)} of the {len(a_rows)} as able to send function tools with it "
    f"({pct(len(tools), len(a_rows))}, interval {interval(len(tools), len(a_rows))}). In "
    f"{opt_in} of the {len(tools)} that needs a mode the user switches on; in "
    f"{caller_supplies} the caller or the prompt file has to supply the tools; in "
    f"{in_dependency} the request is built inside a dependency that this check did not read, so in the labels Chat "
    f"Completions is inferred [A]; in {not_located} the line that fills tools was not located in "
    "one of the callers, and the yes rests on two agents in the same repository and on a code "
    "comment [A].",
    sixty_part,
)
says(
    f"None of the {len(a_rows)} sets it for that request ({len(sets_effort)} of {len(a_rows)}, "
    f"interval {interval(len(sets_effort), len(a_rows))}). At least {len(passes_effort)} of the "
    f"{len(a_rows)} pass one through",
    sixty_part,
)
says(
    f"{len(notice)} of the {len(a_rows)} already had an issue or pull request about the "
    f"shutdown, created on or after 14 October 2026 ({pct(len(notice), len(a_rows))}, interval "
    f"{interval(len(notice), len(a_rows))}). In {ours} of the {len(notice)}, one of those "
    f"notices is an issue we filed ourselves; in the other {len(notice) - ours}, every "
    f"notice found came from someone else. In the other {len(a_rows) - len(notice)} the search "
    "found none.",
    sixty_part,
)
says(
    f"in {len(shape_400)} of the 60 repositories ({pct(len(shape_400), 60)}, interval "
    f"{interval(len(shape_400), 60)}) the labels record a 14 January id sent by default, "
    "function tools that can go out on Chat Completions, and no reasoning_effort set.",
    sixty_part,
)
says(
    f"in the {len(tools_no_effort_400)} such request this page counts (item 2 above)",
    sixty_part,
)
says("We ran none of these repositories.", sixty_part)
says("An AI model read them, not a person, and no person has re-read a label.", sixty_part)
says("on code that was not traced", sixty_part)
says(
    f"Of the {len(a_rows)}, {kinds['application']} are applications, {kinds['library_or_sdk']} "
    f"are libraries or SDKs, and {other_kinds} are something else.",
    sixty_part,
)
says(f"quoting the {pct(labels['A'], 60)}", sixty_part)
says(f"we do not multiply the {pct(labels['A'], 60)} by 210 or by 800", sixty_part)
says("It covers the 210 only.", sixty_part)
says(
    f"An AI model did the reading, not a person. It worked in {WORDS[len(batches)]} batches of "
    "20 repositories, each a separate run, from one written set of label definitions. No person "
    "has re-read a label.",
    sixty_part,
)
says(
    f"The count of A differs by batch: {by_batch[0]}, {by_batch[1]} and {by_batch[2]} of 20.",
    sixty_part,
)
says("The intervals cover the draw of 60; they do not cover labelling mistakes.", sixty_part)
says(
    "The labels have not been checked against the code. A claims review, also done by an AI "
    "model, compared this table with the reading notes on 26 December 2026. It did not "
    "open the repositories again.",
    sixty_part,
)
says(
    f"In one batch, {where['shipped_code']} of its {by_batch[2]} A are a default in shipped "
    f"code; {where['shipped_code_once_the_user_picks_openai']} needs the user to pick OpenAI "
    f"first; {where['demo_example_project_generator_or_helper']} are a demo, an example, a "
    f"project generator or a helper. {WORDS[slash].capitalize()} A rests on an openai/<id> "
    "spelling that the census does not count.",
    sixty_part,
)
says(
    f"The notes of the other two batches name {first_1 + first_2} more ({first_1} and {first_2}) "
    "where the default applies only once the user picks OpenAI or OpenAI's is the key present. "
    f"So in at least {openai_first} of the {len(a_rows)} the user has to bring OpenAI first; for "
    f"{WORDS[first_unread]} of the {openai_first}, which provider is the default was not read.",
    sixty_part,
)
says("Where A and B were both arguable, the rule was to choose B.", sixty_part)
says(
    f"{WORDS[len(search['words_that_are_whole_ids'])]} working search words "
    f"({', '.join(search['words_that_are_whole_ids'])}) over issues and pull requests; a "
    f"third, {search['word_that_is_a_stem']}, is a stem",
    sixty_part,
)
says("Discussions were not searched.", sixty_part)
says(
    f"A second draw of {second_rows} from the other {strict_in_totals - len(sixty)}, "
    f"labelled on 26 December by a smaller AI model, gave {second_a} A. It has not been "
    "reviewed and is not used here.",
    sixty_part,
)
check(
    "bullets of the section, in order",
    bullet_leads(raw_part("Sixty repositories")),
    [
        "Tools.",
        "reasoning_effort.",
        "A notice already there.",
        "It covers the 210 only.",
        "An AI model did the reading, not a person.",
        "The labels have not been checked against the code.",
        "Label A is wide.",
        "The notice search was narrow",
        "One commit.",
        "A second draw is not used.",
    ],
)
on_page(EXPECTED_PERCENT, pct(len(tools), len(a_rows)), *bounds(len(tools), len(a_rows)))
on_page(EXPECTED_PERCENT, *bounds(len(sets_effort), len(a_rows)))
on_page(EXPECTED_PERCENT, pct(len(notice), len(a_rows)), *bounds(len(notice), len(a_rows)))
on_page(EXPECTED_PERCENT, pct(len(shape_400), 60), *bounds(len(shape_400), 60))
on_page(EXPECTED_PERCENT, pct(labels["A"], 60), pct(labels["A"], 60))
of(60, 210)
of(len(tools), len(a_rows))
of(opt_in, len(tools))
of(len(sets_effort), len(a_rows))
of(len(passes_effort), len(a_rows))
of(len(notice), len(a_rows))
of(ours, len(notice))
of(len(shape_400), 60)
of(by_batch[2], 20)
of(where["shipped_code"], by_batch[2])
of(openai_first, len(a_rows))

# --------------------------------------------------------------------------
section("4. The census: population and the 800")
queries = json.loads((BUNDLE / "population_queries.json").read_text(encoding="utf-8"))
union = read_tsv(BUNDLE / "union.tsv")
repos = read_tsv(BUNDLE / "repos.tsv")
recounted = totals["recounted_from_the_public_tables"]
check(
    "queries", [q["topic"] for q in queries], ["openai", "llm", "chatgpt", "langchain", "ai-agents"]
)
check(
    "every query has the one form",
    all(
        q["query"]
        == f"topic:{q['topic']} pushed:>{PUSHED_AFTER.isoformat()} fork:false archived:false stars:>=20"
        and q["sort"] == "stars desc"
        for q in queries
    ),
    True,
)
times = sorted(q["fetched_at_utc"] for q in queries)
check(
    "searches, first and last (UTC)",
    (times[0][:16], times[-1][:16]),
    ("2026-12-25T07:48", "2026-12-25T07:53"),
)
check(
    "no query was incomplete, failed or returned a repository twice",
    all(
        not q["incomplete_results"] and not q["error"] and q["rows_returned"] == q["distinct_rows"]
        for q in queries
    ),
    True,
)
per_topic = Counter(t for r in union for t in r["topics"].split(","))
check(
    "union rows per topic equal the rows each query returned",
    {q["topic"]: per_topic[q["topic"]] for q in queries},
    {q["topic"]: q["distinct_rows"] for q in queries},
)
floor = carried["stars_lowest_in_the_800"]
floor_column = f"stars_at_least_{floor}"
outcome = Counter(r["dropped_because"] for r in union)
eligible = [r for r in union if r[floor_column] == "1"]
eligible_dropped = sum(r["dropped_because"] == "size_over_60000_kb" for r in eligible)
check("union", len(union), 3514)
check(
    "union by outcome",
    dict(sorted(outcome.items())),
    {"below_top_1200": 1136, "kept": 800, "size_over_60000_kb": 1178, "time_cut_to_800": 400},
)
check(f"union rows with {floor} stars or more", len(eligible), 1577)
check("of those: dropped for size", eligible_dropped, 777)
check("of those: kept", sum(r["dropped_because"] == "kept" for r in eligible), 800)
check(
    "every kept row has that many stars",
    all(r[floor_column] == "1" for r in union if r["dropped_because"] == "kept"),
    True,
)
check(
    "share of the eligible that the size limit removed", pct(eligible_dropped, len(eligible)), "49%"
)

loose = [r for r in repos if r["jan14_source_loose"] == "1"]
strict = [r for r in repos if r["jan14_source_strict"] == "1"]
lines = sorted((int(r["jan14_lines_loose"]) for r in loose), reverse=True)
strict_lines = sum(int(r["jan14_lines_strict"]) for r in repos)
openai_owned = [r for r in loose if r["openai_owned"] == "1"]
top = max(loose, key=lambda r: int(r["jan14_lines_loose"]))
quartiles = [
    pct(
        sum(r["jan14_source_loose"] == "1" for r in repos if r["size_quartile"] == str(q)),
        sum(r["size_quartile"] == str(q) for r in repos),
        1,
    )
    for q in (1, 2, 3, 4)
]
check("repositories", len(repos), 800)
check("read", sum(r["status"] == "ok" for r in repos), 800)
check("not read", sum(r["status"] != "ok" for r in repos), 0)
check("name one of the nine ids in a source file", len(loose), 222)
check("that share of 800", (pct(len(loose), 800, 2), pct(len(loose), 800)), ("27.75%", "28%"))
check("the same under the strict rules", len(strict), 210)
check(
    "that share of 800", (pct(len(strict), 800, 2), pct(len(strict), 800, 1)), ("26.25%", "26.3%")
)
check(
    "every strict repository is also loose",
    all(r["jan14_source_loose"] == "1" for r in strict),
    True,
)
check("matching lines", sum(lines), 3213)
check("matching lines, strict", strict_lines, 2912)
check("most lines in one repository", lines[0], 645)
check("that share of the lines", pct(lines[0], sum(lines)), "20%")
check("that repository is owned by OpenAI", top["openai_owned"], "1")
check("repositories owned by OpenAI among the 222", len(openai_owned), 3)
check("share by size quartile, smallest first", quartiles, ["17.0%", "20.5%", "35.0%", "38.5%"])
check("repositories outside the 210", len(repos) - len(strict), 590)
check("strict repositories outside the first draw of 60", len(strict) - len(sixty), 150)
check("lowest star count in the 800", floor, 1110, "carried")
first = datetime.datetime.fromisoformat(carried["scan_first_result_utc"].replace("Z", "+00:00"))
last = datetime.datetime.fromisoformat(carried["scan_last_result_utc"].replace("Z", "+00:00"))
minutes = int((last - first).total_seconds() // 60)
took = f"{minutes // 60} h {minutes % 60} min"
check("first repository to last", took, "2 h 41 min", "carried")

census = part("The census: 800 repositories")
check("the headline is on the page, word for word", HEADLINE in census, True)
check("the 222 share is printed once, inside the headline", PAGE_TEXT.count("In 222 of them"), 1)
says(
    "Found with the detector in Modelpin 0.5.9. No model was called to find the matches. An AI "
    "model labelled the 40 lines below and the 60 repositories above; no other judge was used.",
    census,
)
says("The five topics are openai, llm, chatgpt, langchain and ai-agents.", census)
says(f"Every one of the 800 has {thousands(floor)} stars or more.", census)
says("a file that is not a test, example, docs, data or vendored file by its path", census)
says(
    f"The {len(loose)} repositories hold {thousands(sum(lines))} matching lines. The 40 were drawn from them with seed 20261225.",
    census,
)
says(f"Under them the count is {len(strict)} of 800 ({pct(len(strict), 800, 1)}).", census)
says(
    f"{lines[0]} of the {thousands(sum(lines))} lines ({pct(lines[0], sum(lines))}) are in one repository, one of OpenAI's own SDKs",
    census,
)
says(
    f"the union of the five result lists is {thousands(len(union))} repositories. {thousands(outcome['size_over_60000_kb'])} of them are over 60,000 KB and were dropped.",
    ran,
)
says("800 read, 0 failed.", ran)
says("The searches ran from 07:48 to 07:53 UTC.", ran)
says(f"topic:<T> pushed:>{PUSHED_AFTER.isoformat()} fork:false archived:false stars:>=20", ran)
says(
    "random.Random(20261225) for the 40 lines, random.Random(20261226) for the 60 repositories", ran
)
says(
    "No model was called to find the matches. The census reads files and matches strings. An AI "
    "model labelled the 40 lines and the 60 repositories, as said above; no other judge was used.",
    ran,
)
says(
    "The script, the tables and the request records named here are in "
    "[data/shutdown-census-2026-12-25/](data/shutdown-census-2026-12-25/). What is left out is "
    "said where it comes up.",
    ran,
)
says(
    "This page does not name that model, so the labelling cannot be repeated exactly. Suite hash, run count and thresholds, which our other Reports carry, do not apply here",
    ran,
)
says(
    f"The size limit removed {eligible_dropped} of the {thousands(len(eligible))} repositories with {thousands(floor)} stars or more.",
    limits,
)
says(
    f"That is {pct(eligible_dropped, len(eligible))} of the repositories that could have been in the 800",
    limits,
)
says(
    f"{quartiles[0]}, {quartiles[1]}, {quartiles[2]} and {quartiles[3]} by size quartile, smallest first",
    limits,
)
says(f"So the limit probably lowers the {pct(len(loose), 800)} [A]", limits)
says(f"so the {pct(len(loose), 800)} has no sampling error for these 800", limits)
says(
    f"{len(openai_owned)} of the {len(loose)} repositories belong to OpenAI, and one of them holds {lines[0]} of the {thousands(sum(lines))} matching lines.",
    limits,
)
says(f"It says nothing about the other {len(repos) - len(strict)} of the 800", sixty_part)
says(f"Our run took {took} from the first repository to the last.")
says("files over 5 MB", limits)
on_page(EXPECTED_PERCENT, pct(len(loose), 800), pct(len(loose), 800), pct(len(loose), 800))
on_page(EXPECTED_PERCENT, pct(len(strict), 800, 1), pct(lines[0], sum(lines)))
on_page(EXPECTED_PERCENT, pct(eligible_dropped, len(eligible)), *quartiles)
of(len(repos) - len(strict), 800)
of(len(strict), 800)
of(lines[0], sum(lines), 2)
of(eligible_dropped, len(eligible))
of(len(openai_owned), len(loose))

# --------------------------------------------------------------------------
section("5. The 40 lines")
forty = read_tsv(BUNDLE / "line_sample_40.tsv")
first_reading = Counter(r["label_first_reading"] for r in forty)
after = Counter(r["label_after_audit"] for r in forty)
changed = [
    (r["row"], r["label_first_reading"], r["label_after_audit"])
    for r in forty
    if r["label_first_reading"] != r["label_after_audit"]
]
kind = Counter((r["label_after_audit"], r["kind"]) for r in forty)
d_kinds = {k: v for (label, k), v in kind.items() if label == "D"}
a_kinds = sorted(k for (label, k), v in kind.items() if label == "A")
check("lines", len(forty), 40)
check(
    "columns of the table",
    list(forty[0]),
    ["row", "label_after_audit", "kind", "label_first_reading", "strict", "sample_repo"],
)


def in_order_of_their_cells(table):
    """Rows sorted by the published values and numbered from 1, as METHODS section 9 says."""
    values = [[int(c) if c.isdigit() else c for c in list(r.values())[1:]] for r in table]
    numbers = [int(r["row"]) for r in table]
    return values == sorted(values) and numbers == list(range(1, len(table) + 1))


check(
    "the 40 lines and the 60 repositories stand in the order of their own cells",
    (in_order_of_their_cells(forty), in_order_of_their_cells(sixty)),
    (True, True),
)
signature = {}
for r in forty:
    signature.setdefault(int(r["sample_repo"]), []).append(
        (r["label_after_audit"], r["kind"], r["label_first_reading"], r["strict"])
    )
check(
    "the repositories of the 40 lines are numbered in the order of their lines' cells",
    [sorted(signature[k]) for k in sorted(signature)]
    == sorted(sorted(v) for v in signature.values()),
    True,
)
check(
    "labels as first read", dict(sorted(first_reading.items())), {"A": 5, "B": 11, "C": 1, "D": 23}
)
check(
    "labels after the claims review",
    dict(sorted(after.items())),
    {"A": 4, "B": 11, "C": 2, "D": 23},
)
check("lines whose label changed", changed, [("16", "A", "C")])
check("repositories the 40 lines sit in", len({r["sample_repo"] for r in forty}), 27)
check(
    "kinds of the 4 A",
    a_kinds,
    [
        "application_default",
        "benchmark_script",
        "main_block_of_a_module",
        "sample_agent_in_a_collection",
    ],
)
check(
    "kinds of the 23 D",
    dict(sorted(d_kinds.items())),
    {
        "code_sample_shown_on_a_web_page": 1,
        "local_tokenizer_lookup": 1,
        "name_on_another_host": 2,
        "prose_inside_a_string": 10,
        "saved_chat_file": 2,
        "unit_test_inside_a_source_file": 7,
    },
)
strict_d = sum(r["label_after_audit"] == "D" and r["strict"] == "1" for r in forty)
check("strict lines in the sample", sum(r["strict"] == "1" for r in forty), 35)
check("of the 23 D: strict", strict_d, 18)
for label in "ABCD":
    k = after[label]
    low, high = exact_interval(k, 40)
    print(
        f"          {label}: {k}/40 = {100 * k / 40:.2f}%, exact 95% {100 * low:.2f}% to {100 * high:.2f}%"
    )
    tail = f"| {k} | {pct(k, 40)} | {interval(k, 40)} |"
    check(
        f"table row {label} ends with {tail}",
        table_row("The census: 800 repositories", label).endswith(tail),
        True,
    )
    on_page(EXPECTED_PERCENT, pct(k, 40), *bounds(k, 40))
check("the headline's interval for 4 of 40", interval(4, 40), "3% to 24%")
on_page(EXPECTED_PERCENT, *bounds(after["A"], 40))
says(
    "Of the 4 labelled A, 1 is an application's own default. The other 3 are a module's __main__ block, a benchmark script and a sample agent in a collection.",
    census,
)
says(
    f"Of the 23 labelled D, {d_kinds['unit_test_inside_a_source_file']} are unit tests written inside a source file and "
    f"{d_kinds['prose_inside_a_string']} are prose inside a string",
    census,
)
says(
    "The other 6 are 2 saved chat files, 2 names on another host, 1 local tokenizer lookup and 1 code sample shown on a web page.",
    census,
)
says(f"The 40 lines sit in {len({r['sample_repo'] for r in forty})} repositories", census)
says(
    f"{after['D']} of the 40 sampled lines were not a call at all, and {after['A']} set an id the code sends.",
    limits,
)
says(f"That is why the count is {after['A']} and not {first_reading['A']}.", limits)
says("a line first labelled A became C", limits)
says("The second reading was not a blind one.", limits)
says(
    "One reading of the 40 lines, by an AI model, one pass. A claims review, also by an AI "
    "model, then read the same 40 with the labels in view and corrected one",
    limits,
)
says("No person has re-read the labels.", limits)
says(
    f"The check of 60 was read by an AI model in {WORDS[len(batches)]} batches, has not been "
    "checked against the code, and covers the 210 strict repositories only.",
    limits,
)
says(
    "It also misreads: the check of 60 found a pattern for a speech model counted as gpt-4o, "
    "and two documentation-comment lines counted as code. Neither changes the count of "
    "repositories.",
    limits,
)
says("OpenAI's own SDKs are counted.", limits)
says("Azure is not covered.", limits)
says("No breakage was measured in anyone's repository.", limits)
says("Naming is not calling.", limits)
of(after["D"], 40)

# --------------------------------------------------------------------------
section("6. totals.json and METHODS.md agree with the tables")
mine = {
    "union_rows": len(union),
    "union_by_outcome": dict(sorted(outcome.items())),
    "eligible_by_stars": len(eligible),
    "eligible_by_stars_dropped_for_size": eligible_dropped,
    "repositories_read": sum(r["status"] == "ok" for r in repos),
    "repositories_not_read": sum(r["status"] != "ok" for r in repos),
    "name_a_14_january_id_in_a_source_file": len(loose),
    "the_same_under_the_strict_rules": len(strict),
    "openai_owned_among_them": len(openai_owned),
    "matching_lines": sum(lines),
    "matching_lines_strict": strict_lines,
    "most_lines_in_one_repository": lines[0],
    "line_sample_first_reading": dict(sorted(first_reading.items())),
    "line_sample_after_audit": dict(sorted(after.items())),
    "line_sample_repositories": len({r["sample_repo"] for r in forty}),
    "repo_check_rows": len(sixty),
    "repo_check_labels": dict(sorted(labels.items())),
    "repo_check_a_by_batch": by_batch,
    "repo_check_a_with_tools_on_chat_completions": len(tools),
    "repo_check_a_tools_by_cell": dict(sorted(tools_cells.items())),
    "repo_check_a_that_set_reasoning_effort": len(sets_effort),
    "repo_check_a_that_pass_one_through": len(passes_effort),
    "repo_check_a_with_an_existing_notice": len(notice),
    "repo_check_a_by_kind": dict(sorted(kinds.items())),
    "repo_check_a_of_batch_3_by_where_the_default_sits": dict(sorted(where.items())),
    "requests_of_26_december": len(sampling),
    "requests_of_26_december_by_status": dict(
        sorted(Counter(str(r["status"]) for r in sampling).items())
    ),
}
check("totals.json: every recounted figure equals this recount", recounted == mine, True)
check(
    "totals.json: ids, date, replacement, version",
    (
        set(totals["ids"]) == IDS,
        totals["shutdown_date"],
        totals["replacement"],
        totals["modelpin_version"],
        totals["run_date"],
    ),
    (True, "2027-01-14", "gpt-6-luna", "0.5.9", "2026-12-25"),
)
check(
    "totals.json: seeds and size limit",
    (
        totals["seed_of_the_40_lines"],
        totals["seed_of_the_60_repositories"],
        totals["size_limit_kb"],
    ),
    (20261225, 20261226, 60000),
)
census_py = (BUNDLE / "census.py").read_text(encoding="utf-8")
check(
    "census.py: seed, sample size, size limit, topics, push date",
    all(
        s in census_py
        for s in (
            "HANDCHECK_SEED = 20261225",
            "HANDCHECK_N = 40",
            "SIZE_MAX_KB = 60_000",
            'TOPICS = ["openai", "llm", "chatgpt", "langchain", "ai-agents"]',
            f'PUSHED_AFTER = "{PUSHED_AFTER.isoformat()}"',
            "MIN_STARS = 20",
        )
    ),
    True,
)
check(
    "census.py: the five path classes, in the order they are tried",
    'CLASS_ORDER = ["vendored", "test", "example", "docs", "data"]' in census_py,
    True,
)
check(
    "census.py: lines shown on each side of a sampled line",
    "CONTEXT_EACH_SIDE = 10" in census_py,
    True,
)
check(
    "census.py: the pilot is ranks 1 to 25", "--limit 25   # pilot: ranks 1..25" in census_py, True
)
check("repositories read after the pilot", len(repos) - 25, 775)
says("the detector and the registry of Modelpin 0.5.9", ran)
says("none of five classes, tried in this order: vendored, test, example, docs, data", ran)
says("a pilot of 25 repositories, before the other 775 were read", ran)
says("each read with the 10 lines before it and the 10 after, by an AI model", census)
row_of_kind = {r["kind"]: r["row"] for r in forty if d_kinds.get(r["kind"], 1) == 1}
rewritten = [r["row"] for r in forty if r["kind"].startswith("default_rewritten")]
check("sampled lines whose default the code rewrites before the request", rewritten, ["16"])
says("One of the 40 sampled lines sets a default that the same code rewrites", limits)
reproduce = part("Reproduce it")
says("Check the counts on this page, with no network and no API key.", reproduce)
says("compares the figures it recounts with the sentences that quote them", reproduce)
says(f"- the floor of {thousands(floor)} stars, and the {took} below;", reproduce)
says(
    f"- the token limit {carried['chat_runs_token_limit']} and the temperature "
    f"{carried['chat_runs_temperature']} of the 120 requests;",
    reproduce,
)
says(
    f"- the {ours} notices we filed ourselves, and the {WORDS[slash]} A that rests on an "
    "openai/<id> spelling;",
    reproduce,
)
says(
    f"- the {first_1 + first_2} A ({first_1} and {first_2}) in two batches where the user has to "
    f"bring OpenAI first, and the {WORDS[first_unread]} of them whose default provider was not "
    "read;",
    reproduce,
)
says(f"- the {second_a} A of the second draw;", reproduce)
says(
    f"- the {wrong} of {none_runs}, {carried['that_prompt_no_effort_set_wrong']} of "
    f"{plain_runs} and {carried['other_prompts_effort_none_runs']} runs in item 4 of the "
    f"checklist, the {further} further runs, and what the {one_item} wrong answers left out;",
    reproduce,
)
says(
    f"- the {in_actions} replays of the run on GitHub Actions, and the {in_comparison} and the "
    f"{reported}, that this page does not count;",
    reproduce,
)
says(
    f"- the {others_26}, the {replays_26 + trial_26} and the {limited_26} requests of 26 December "
    f"that this page does not count, and what the run of {replays_26} reported.",
    reproduce,
)
says(
    "The recount adds up our own rows. No repository is named, so you cannot check from these "
    "files whether a row or a label is right.",
    reproduce,
)
says(
    "the script checks only that the page quotes them as that file gives them; from the counts in "
    "item 4 it works out the intervals and the p-values again.",
    reproduce,
)
check(
    "figures listed as carried: lines of the list",
    len(re.findall(r"(?m)^- the ", raw_part("Reproduce it"))),
    8,
)
says(
    f"send {len(maxtok)}, {len(gpt6)}, {len(probe2)}, {len(probe5)} and {len(sampling)} small "
    "requests",
    reproduce,
)
says(
    f"probe_sampling.py sends the {six} bodies of 26 December. We wrote it for this folder and have "
    "not run it with a key.",
    reproduce,
)
for script in (
    "probe_max_tokens.py",
    "probe_gpt6.py",
    "probe2.py",
    "probe5.py",
    "probe_sampling.py",
):
    check(f"probes/{script} is in the folder", (probes / script).exists(), True)
    says(f"python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/{script}", reproduce)
of(wrong, none_runs)
of(carried["that_prompt_no_effort_set_wrong"], plain_runs)
check(
    "METHODS.md has the sections the page points to (4, 4.3, 7 and 8)",
    all(
        h in METHODS_RAW
        for h in (
            "\n## 4. Classifying a match\n",
            "\n### 4.3 The four kinds of line kept out of the strict count\n",
            "\n## 7. The 60 repositories\n",
            "\n## 8. The requests to `gpt-6-luna`, 29 November and 26 December 2026\n",
        )
    ),
    True,
)
# What `modelpin watch` says about itself, frozen from two files at tag v0.5.9. The live files
# are not read: they change with every release.
release = json.loads((BUNDLE / "watch_help_v0.5.9.json").read_text(encoding="utf-8"))
watch_text = " ".join(" ".join(release["watch_docstring"]).split())
check(
    "watch help copy: where it was taken from",
    (release["source_tag"], release["version"], sorted(release["source_git_blobs"])),
    ("v0.5.9", "0.5.9", ["modelpin/cli.py", "pyproject.toml"]),
)
check(
    "modelpin watch: reads the shipped registry, never the network; --scan reads the source",
    "Reads the sourced registry shipped with this version (or --registry); never the network."
    in watch_text
    and "Also read model ids from this repository's source"
    in release["watch_option_help"]["--scan"],
    True,
)
check(
    "modelpin watch: what exit code 1 means",
    "1 a declared model is inside its notice window or already retired" in watch_text,
    True,
)
check(
    "modelpin watch: what exit codes 3 and 4 mean",
    "3 a declared model is unknown to the registry" in watch_text
    and "4 nothing is declared, or the registry could not be read" in watch_text,
    True,
)
check("the Python floor of that version", release["requires_python"], ">=3.11")
says("To see which ids your own repository names:", checklist)
says("It uses the same detector without this page's path and line rules", checklist)
says("an id in a test, a mapping or an Azure name counts like a live default", checklist)
says("no network call, no API key", checklist)
says("It prints no file or line.", checklist)
says(
    "It exits 1 when one of them is inside its notice window or already retired, 3 when it "
    "finds an id the registry does not know, and 4 when it finds none.",
    checklist,
)
says(
    "For a weekly job, list the ids your code sends in modelpin.yaml and run modelpin watch.",
    checklist,
)
says("The registry is only as current as the release you installed.", checklist)
says("It needs Python 3.11 or newer", reproduce)
detector = read_tsv(BUNDLE / "detector_check.tsv")
check(
    "detector_check.tsv: the names with the 14 January date",
    {r["name"] for r in detector if r["registry_date_class"] == "jan14"} == IDS,
    True,
)
stem_results = search["results_for_the_stem_in_two_repositories"]
word_results = search["results_for_deprecated_in_the_same_two"]
for fragment in (
    f"Union: {thousands(len(union))} repositories",
    f"Over 60,000 KB: {thousands(outcome['size_over_60000_kb'])} dropped",
    f"it removed {eligible_dropped} of {thousands(len(eligible))}",
    "464 are over it",
    "790 on the first attempt and 10 on the second",
    f"{len(loose)} ({pct(len(loose), 800, 2)}) have at least one loose match on a 14 January id; {len(strict)} ({pct(len(strict), 800, 2)}) have at least one strict match.",
    f"The {len(loose)} hold {thousands(sum(lines))} loose matching lines; {thousands(strict_lines)} of them are strict.",
    f"One repository holds {lines[0]} of the {thousands(sum(lines))} lines.",
    f"the loose share is {quartiles[0]}, {quartiles[1]}, {quartiles[2]} and {quartiles[3]}",
    "as first read, A 5, B 11, C 1, D 23",
    "After that review: A 4, B 11, C 2, D 23",
    f"The 40 landed in {len({r['sample_repo'] for r in forty})} repositories",
    f"the line in row {rewritten[0]} sets a default that the same code rewrites",
    f"in a module's __main__ block (row {row_of_kind['main_block_of_a_module']}) and in a "
    f"benchmark script (row {row_of_kind['benchmark_script']}) are A",
    f"Row {row_of_kind['sample_agent_in_a_collection']} is a sample agent in a collection. Only "
    f"row {row_of_kind['application_default']} is an application's own default.",
    f"A local tokenizer lookup (row {row_of_kind['local_tokenizer_lookup']}) is D",
    "The order is not the order of the draw.",
    "neither table of labels is in the order of its draw",
    "It reads no file that a release changes",
    f"4 of 40 set an id the code sends and 23 of 40 were not a call. The strict rules catch little of it: {strict_d} of the 23 were strict.",
    f"The count of A differs by batch: {by_batch[0]}, {by_batch[1]} and {by_batch[2]} of 20",
    "The detector opened 529,732 files and returned 311,606 model ids of every kind; 23 files over 5 MB in 18 repositories and 5 files Windows could not write were not read",
    f"At tag v0.5.9 the registry has {frozen['entries_in_the_registry_at_that_tag']} entries",
    "taken unchanged from data/models.json as it is at tag v0.5.9",
    "An AI model did the reading, not a person.",
    "No person has re-read a label.",
    "Each was read by an AI model and given one label",
    "One reading, by an AI model, one pass.",
    "The labels have not been checked against the code.",
    "Where A and B were both arguable, the rule was to choose B.",
    'The written definition was "not decided in 15 minutes".',
    "the code does not say which host the request goes to",
    f"of its {by_batch[2]}, {where['shipped_code']} are a default in shipped code, "
    f"{where['shipped_code_once_the_user_picks_openai']} needs the user to pick OpenAI first, "
    f"and {where['demo_example_project_generator_or_helper']} are a demo, an example, a project "
    "generator or a helper",
    f"At least {openai_first} of the {len(a_rows)} A need the user to bring OpenAI first.",
    f"{first_1} in batch 1, where OpenAI is an opt-in provider, and {first_2} in batch 2",
    f"With the {first_3} of batch 3 that is {openai_first}.",
    f"a second {second_rows} were drawn from the other {len(strict) - len(sixty)} of the "
    f"{len(strict)} (seed 20261227) and labelled by a smaller AI model: {second_a} A",
    f"{search['word_that_is_a_stem']} returned {stem_results[0]} and {stem_results[1]} results "
    f"where deprecated returned {word_results[0]} and {thousands(word_results[1])}",
    f"so 3 rows became {len(passes_effort)}; {caller_supplies + in_dependency + not_located} "
    "tools cells went from yes to one of the three longer answers above",
    f"Only its total is kept: {ours} of the {len(notice)}",
    "no table carries a key that joins it to another",
    "This folder leaves out the prompts and the answers; both are in the comparison we posted "
    "on that project's public issue tracker on 29 November 2026.",
    f"{recorded} replays in {left_out['recording_in_this_repository']}",
    f"{in_actions} replays in the run of that check on GitHub Actions, run "
    f"{left_out['actions_run_id']} "
    f"of this repository's Modelpin workflow, which started at "
    f"{left_out['actions_run_first_line_utc'][-5:]} UTC",
    f"It says to=gpt-6-luna runs={left_out['actions_run_runs_each']} and {in_actions} replays "
    f"({left_out['actions_run_scenarios']} scenarios, {left_out['actions_run_runs_each']} runs "
    f'each), that "none" was sent on the '
    f"{left_out['actions_run_scenarios_with_tools_and_reasoning_effort_none']} scenarios that "
    "send tools",
    f"OK {left_out['actions_run_scenarios_unchanged']} scenario(s) unchanged",
    f"The first three have a record that we counted: {recorded + in_actions} replays and "
    f"{in_comparison} requests; a replay that calls tools sends more than one request.",
    f"{in_comparison} in the comparison: "
    f"{left_out['comparison_answers_collected_by_modelpin_check']} answers collected by "
    f"modelpin check ({prompts} prompts, 5 runs), "
    f"{left_out['comparison_further_runs_of_one_prompt']} further runs of one prompt "
    f'({further} with no reasoning_effort, {further} with "none"), and '
    f"{left_out['comparison_requests_through_a_java_client']} requests through a Java client",
    f"{reported} that two earlier comments from our account on that tracker report",
    f"one prompt got a wrong answer in {wrong} of {none_runs} runs: in "
    f"{carried['that_prompt_effort_none_wrong_within_the_120']} of its 5 runs among the 120, "
    f"and in {wrong - carried['that_prompt_effort_none_wrong_within_the_120']} of the "
    f"{further} further runs",
    f"the same prompt got {carried['that_prompt_no_effort_set_wrong']} wrong in {plain_runs} "
    f'runs, and on the other {prompts - 1} prompts "none" got '
    f"{carried['other_prompts_effort_none_wrong']} wrong in "
    f"{carried['other_prompts_effort_none_runs']} runs",
    f"{wrong} of {none_runs} is {pct(wrong, none_runs)}, exact 95% interval "
    f"{interval(wrong, none_runs)}; {plain_wrong} of {plain_runs} is {pct(plain_wrong, plain_runs)}, "
    f"interval {interval(plain_wrong, plain_runs)}.",
    f"gives p = {p_value(wrong, none_runs, plain_wrong, plain_runs, 4)}.",
    f"On those {further} alone the count is {wrong - early} against {plain_wrong}, and the same "
    f"test gives p = {p_value(wrong - early, further, plain_wrong, further, 4)}.",
    f"no reasoning_effort and one sampling setting. temperature {refused_list} and top_p "
    f"{refused_p_list} returned HTTP 400; temperature {accepted_list} returned 200. That is one "
    f"request for each value, all {six} at {sampling[0]['at'][11:16]} UTC.",
    f"at least {left_out_26} more requests to gpt-6-luna on that day. - {others_26} are the others "
    "of that run.",
    f"- {replays_26} are replays in a run of modelpin check from gpt-4o on examples/suite (8 "
    "scenarios, 6 runs each)",
    f"It printed OK {unchanged_26} scenario(s) unchanged.",
    f"- {trial_26} are replays in a trial of that run just before it (2 of the scenarios, 2 runs "
    "each).",
    f"- {limited_26} got HTTP 429 because our own project had reached its spending limit, so they "
    "say nothing about what was sent.",
    "No model was called to find the matches:",
    "An AI model labelled the 40 lines and the 60 repositories (sections 6 and 7); no other judge "
    "was used.",
    "nobody can check from these files whether a row or a label is right",
    "never point --dir at this one; the script does not stop you",
):
    says(fragment, METHODS_TEXT, "METHODS.md")
check(
    "of the 800 most-starred with no size limit, over the limit",
    carried["of_the_800_most_starred_with_no_size_limit_over_the_limit"],
    464,
    "carried",
)
check(
    "read on the first and on the second attempt",
    (carried["read_on_the_first_attempt"], carried["read_on_the_second_attempt"]),
    (790, 10),
    "carried",
)
check(
    "files opened, ids returned, files over 5 MB, repositories with one, files not written",
    (
        carried["files_the_detector_opened"],
        carried["model_ids_the_detector_returned_in_all"],
        carried["files_over_5_mb_not_read"],
        carried["repositories_with_a_file_over_5_mb"],
        carried["files_windows_could_not_write"],
    ),
    (529732, 311606, 23, 18, 5),
    "carried",
)

# --------------------------------------------------------------------------
section("7. Words the page must not use, and names it must not hold")
for name, text in (("page", PAGE_RAW), ("METHODS.md", METHODS_RAW)):
    low_text = " ".join(text.lower().split())
    for banned in (
        "will break",
        "calls openai",
        "small repositories",
        "dependabot",
        "opens a pull request",
        "opens the pull request",
        "opens a pr",
        "a red build means",
        "5 of 40",
        "about 1,200",
        "github.com/",
        "three readers",
        "the readers",
        "nobody has audited",
        "unaudited",
        "we kept no tools request",
        "every request to",
        "lists every one",
        "the same check",
        "refuses to write",
        "identity removed",
        "anonymised",
        "common request shapes",
        "we sent no tools request",
        "everything named here",
        "did not sort their a rows this way",
        "no model was called.",
        "nothing was judged",
    ):
        check(f"{name}: times it says {banned!r}", low_text.count(banned), 0)
    check(f"{name}: times a ~ stands before a number", len(re.findall(r"~\s?\d", text)), 0)

# --------------------------------------------------------------------------
section("8. Every percentage, every 'k of n' and every day count on the page")


def sweep(what, found, expected):
    """The page holds these numbers exactly as often as the recount expects them."""
    extra = found - expected
    missing = expected - found
    if not extra and not missing:
        print(f"  ok      {what}: {sum(found.values())} on the page, each one recounted above")
        return
    for token, n in sorted(extra.items(), key=str):
        print(
            f"  MISMATCH {what}: the page prints {token!r} {n} more time(s) than any check expects"
        )
    for token, n in sorted(missing.items(), key=str):
        print(
            f"  MISMATCH {what}: a check expects {token!r} {n} more time(s) than the page prints it"
        )
    MISMATCHES.append(what)


confidence = [m for m in re.findall(r"\d+(?:\.\d+)?%", PAGE_TEXT) if m == "95%"]
check("times the page names the 95% level", len(confidence), 5)
on_page(EXPECTED_PERCENT, *confidence[:5])
sweep("percentages", Counter(re.findall(r"\d+(?:\.\d+)?%", PAGE_TEXT)), EXPECTED_PERCENT)
pairs = re.findall(r"(?<![\d,.])(\d[\d,]*) of (?:the |its |each )?(\d[\d,]*)(?![\d%])", PAGE_TEXT)
sweep(
    "'k of n' counts",
    Counter((int(k.replace(",", "")), int(n.replace(",", ""))) for k, n in pairs),
    EXPECTED_K_OF_N,
)
sweep("p-values", Counter(re.findall(r"\bp = (\d\.\d+)", PAGE_TEXT)), EXPECTED_P)
sweep(
    "day counts",
    Counter(int(n) for n in re.findall(r"(?<![\d,.])(\d+) days\b", PAGE_TEXT)),
    EXPECTED_DAYS,
)

print()
if MISMATCHES:
    print(f"{len(MISMATCHES)} MISMATCH(ES). The page and the files disagree:")
    for m in MISMATCHES:
        print(f"  - {m}")
    sys.exit(1)
print(
    "Every number this script recounts matches the page, and every carried figure is quoted as totals.json gives it."
)
