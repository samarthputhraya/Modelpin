"""Census of model ids named in public repositories, read on 2026-12-25.

The whole pipeline, re-runnable and resumable. It reads public data only: GitHub repository
search and default-branch tarballs, through the `gh` CLI that is already signed in. It never
posts, comments, forks or pushes, and it holds no secret: `gh` keeps its own credential and
this file never asks for it.

This is the public copy of the script that made the census. Two things differ from the copy
that ran: every table is read from and written to a work folder you name (`--dir`, or the
environment variable CENSUS_DIR) and never the folder this file sits in, and the one account
the run left out (the Modelpin maintainer's own) is read from CENSUS_EXCLUDED_OWNERS. No rule,
pattern or number was changed.

Run it with Modelpin 0.5.9 installed (`pip install "modelpin==0.5.9"`), isolated (`-I`), from
any folder that is not an extracted tree:

    python -I census.py selftest --scratch <dir>          # extraction + scan on a synthetic tarball
    python -I census.py --dir <work> detector-check       # detector_check.tsv: registry names, look-alikes
    python -I census.py --dir <work> population           # population_union.tsv, population.tsv
    python -I census.py --dir <work> population-gap       # what the 1,000-row search cap kept out
    python -I census.py --dir <work> population-cut       # the time rule: keep ranks 1..800
    python -I census.py --dir <work> scan --scratch <dir> --limit 25   # pilot: ranks 1..25
    python -I census.py --dir <work> scan --scratch <dir>  # the rest (skips what raw/ already holds)
    python -I census.py --dir <work> scan --scratch <dir> --retry-failed
    python -I census.py --dir <work> aggregate            # hits.tsv, hits_all.tsv.gz, repos.tsv, leads.tsv
    python -I census.py --dir <work> handcheck-draw       # handcheck_sample.tsv + handcheck_context.txt
    python -I census.py --dir <work> handcheck-merge      # handcheck.tsv from handcheck_labels.tsv
    python -I census.py --dir <work> summary              # every headline number, from the TSVs only

`--scratch` may also come from the environment variable CENSUS_SCRATCH. Tarballs and extracted
trees live only there, one new empty folder per repository, deleted after the scan.

`handcheck` is only a command name: in the run of 2026-12-25 an AI model wrote the labels, not a
person.

The tables this writes name repositories, files and lines of other people's code. The copies
published beside this file have those columns removed; see METHODS.md.

The detector and the registry are Modelpin's own, imported from the installed package:
`scan_repo` decides what a hit is, `get_model` + `effective_status` decide what its date is. This
file adds only the population, the download, the path classes and the per-repository arithmetic.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import gzip
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

#: The work folder: every table is read from and written to it. `main()` sets both from
#: `--dir` or CENSUS_DIR before any command that touches a table runs.
HERE = Path.cwd()
RAW = HERE / "raw"

# ----------------------------------------------------------------------------- the rules
TODAY = dt.date(2026, 12, 25)  # "already retired" is read against this day
WAVE = dt.date(2027, 1, 14)  # the OpenAI shutdown date this census is about
PUSHED_AFTER = "2026-11-25"
MIN_STARS = 20
TOPICS = ["openai", "llm", "chatgpt", "langchain", "ai-agents"]
#: Owner logins left out of the population, lower case, comma-separated in the environment.
#: The census run named one: the Modelpin maintainer's own account. No row of its union
#: matched, so the rule removed nothing.
EXCLUDED_OWNERS = {
    name.strip().lower()
    for name in os.environ.get("CENSUS_EXCLUDED_OWNERS", "").split(",")
    if name.strip()
}
SIZE_MAX_KB = 60_000
KEEP = 1200
SEARCH_PAUSE_S = 2.6  # 30 search requests a minute is the limit; this is 23
TARBALL_CAP = 600 * 1024 * 1024
CHILD_TIMEOUT_S = 1500
HANDCHECK_SEED = 20261225
HANDCHECK_N = 40
CONTEXT_EACH_SIDE = 10  # 10 lines before + the line + 10 after = "20 lines around it"

# Path classes. A path can match several; `path_class` is the first match in this order and
# `path_class_all` lists every match. Anything that matches none is `source`.
# The `_V1` sets are the rules as planned before any repository was read. The `_PILOT` sets are
# what the 25-repository pilot showed was missing; METHODS.md, "What the pilot changed", says
# what kind of file motivated each.
CLASS_ORDER = ["vendored", "test", "example", "docs", "data"]
TEST_SEGS_V1 = {"test", "tests", "__tests__", "spec", "e2e", "fixtures", "mocks"}
TEST_GLOBS_V1 = ["test_*", "*_test.*", "*.test.*", "*.spec.*"]
EXAMPLE_SEGS_V1 = {"example", "examples", "demo", "samples", "cookbook", "notebooks"}
EXAMPLE_GLOBS_V1 = ["*.ipynb"]
DOCS_SEGS_V1 = {"docs", "doc"}
DOCS_GLOBS_V1 = ["*.md", "*.mdx", "*.rst"]
VENDORED_SEGS_V1 = {
    "node_modules",
    "vendor",
    "third_party",
    "dist",
    "build",
    "site-packages",
}
VENDORED_GLOBS_V1 = ["*.min.*"]

# Seen in the pilot (METHODS.md says what kind of file showed each one):
TEST_SEGS_PILOT = {
    "testdata", "benchmark", "benchmarks", "eval", "evals", "evaluation", "evaluations",
}  # fmt: skip
TEST_GLOBS_PILOT = [
    "fixtures.*",
    "fixture.*",
    "*_fixtures.*",
    "*.fixture.*",
    "*.fixtures.*",
]
EXAMPLE_SEGS_PILOT = {"recipes"}
EXAMPLE_GLOBS_PILOT = ["recipes.*"]
DOCS_SEGS_PILOT = {"issue_template", "pull_request_template", "discussion_template"}
DOCS_GLOBS_PILOT = ["*.markdown"]
VENDORED_SEGS_PILOT: set[str] = set()
VENDORED_GLOBS_PILOT = ["*.generated.*"]
# Not seen in the 25 pilot repositories; added because the convention is unambiguous.
TEST_SEGS_PILOT |= {"__mocks__", "__fixtures__", "__snapshots__"}
TEST_GLOBS_PILOT += ["conftest.py", "*_tests.*", "*_spec.rb"]
#: Matched on the name as written, capitals included: `FooTest.java`, never `latest.java`.
TEST_GLOBS_CASED = ["*Test.java", "*Tests.java", "*Tests.cs"]
EXAMPLE_SEGS_PILOT |= {"demos", "sample", "tutorial", "tutorials", "quickstart"}
DOCS_SEGS_PILOT |= {"i18n", "locales"}
VENDORED_SEGS_PILOT |= {"third-party"}
VENDORED_GLOBS_PILOT += ["*.d.ts", "*.pb.go"]

TEST_SEGS = TEST_SEGS_V1 | TEST_SEGS_PILOT
TEST_GLOBS = TEST_GLOBS_V1 + TEST_GLOBS_PILOT
EXAMPLE_SEGS = EXAMPLE_SEGS_V1 | EXAMPLE_SEGS_PILOT
EXAMPLE_GLOBS = EXAMPLE_GLOBS_V1 + EXAMPLE_GLOBS_PILOT
DOCS_SEGS = DOCS_SEGS_V1 | DOCS_SEGS_PILOT
DOCS_GLOBS = DOCS_GLOBS_V1 + DOCS_GLOBS_PILOT
VENDORED_SEGS = VENDORED_SEGS_V1 | VENDORED_SEGS_PILOT
VENDORED_GLOBS = VENDORED_GLOBS_V1 + VENDORED_GLOBS_PILOT
#: A JS-family file with a model id on a line this long is treated as minified or bundled.
MINIFIED_LINE_LEN = 2000
JS_EXTS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts"}
DATA_EXTS = {".json", ".yaml", ".yml", ".toml", ".csv"}
#: A data-format file is a model or price table when it holds at least this many distinct
#: model ids, or when its name says so.
DATA_MIN_DISTINCT = 5
DATA_NAME = re.compile(r"(pric|cost|catalog|model[_-]?(list|info|map|table|prices)|^models?[.])")
#: Line-level reasons a hit in a `source` path is kept out of the strict count.
ASSERT_LINE = re.compile(r"^\s*'?(?:assert\b|assert(?:_eq|_ne)?!|expect\(|self\.assert)")
EG_WORDING = re.compile(r"(?i)\be\.g\.|\bfor example\b|\bsuch as\b|\bi\.e\.")

#: The id runs a token can be glued to. `azure/gpt-4o` is the token `gpt-4o` glued to `azure/`.
GLUE = re.compile(r"[A-Za-z0-9_.\-/:@]+$")
#: The one glued prefix that still means OpenAI's own API: the `openai:<id>` spelling that
#: several agent frameworks and eval tools use for it.
OPENAI_GLUE = re.compile(r"(?i)^openai:$")
#: Words on the line that say another host, a proxy or a deployment name is in play.
HOST_WORDS = re.compile(
    r"(?i)(azure|openrouter|open_router|bedrock|vertex|deployment|copilot|github[_-]?models|"
    r"litellm[_-]?proxy|portkey|helicone|cloudflare|databricks|foundry|one[_-]?api|"
    r"new[_-]?api|aihubmix|ai[_-]?gateway)"
)
#: The vendor prefixes the detector itself prepends to a match (`_VENDOR_PREFIX` in 0.5.9).
DETECTOR_VENDOR = re.compile(
    r"(?i)^(?:anthropic|google|openai|meta-llama|mistralai|deepseek-ai|deepseek|qwen|"
    r"moonshotai|x-ai|nvidia|microsoft|cohere|z-ai)/"
)
OPENAI_FAMILY = re.compile(r"^(?:gpt-[0-9]|o[134](?:-|$))")

GH = shutil.which("gh") or "gh"


# ----------------------------------------------------------------------------- small helpers
def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def clean(value: object) -> str:
    """One TSV cell: control characters (tab and newline included) become a space."""
    return _CTRL.sub(" ", "" if value is None else str(value))


def cell_text(value: str) -> str:
    """Source text for a TSV cell. A cell that begins with = + - @ is prefixed with a single
    quote so a spreadsheet shows it as text instead of evaluating it."""
    s = clean(value)
    return "'" + s if s[:1] in "=+-@" else s


def write_tsv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(header) + "\n")
        for row in rows:
            f.write("\t".join(clean(c) for c in row) + "\n")
    os.replace(tmp, path)


def read_tsv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as f:
        header = f.readline().rstrip("\n").split("\t")
        out = []
        for line in f:
            cells = line.rstrip("\n").split("\t")
            out.append(dict(zip(header, cells, strict=False)))
        return out


def lp(path: Path | str) -> str:
    """The extended-length spelling of an absolute Windows path, so a deep tree extracts and
    scans on a machine where long paths are off. Unchanged elsewhere."""
    s = os.path.abspath(str(path))
    if os.name == "nt" and not s.startswith("\\\\?\\"):
        return "\\\\?\\" + s
    return s


def scratch_root(args: argparse.Namespace) -> Path:
    raw = getattr(args, "scratch", None) or os.environ.get("CENSUS_SCRATCH")
    if not raw:
        sys.exit("give --scratch <dir> or set CENSUS_SCRATCH: tarballs and trees go only there")
    root = Path(raw).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def remove_tree(path: Path, root: Path) -> None:
    """Delete a work folder. Refuses anything that is not strictly inside the scratch root."""
    p, r = Path(path).resolve(), Path(root).resolve()
    if r not in p.parents:
        raise RuntimeError(f"refusing to delete {p}: not inside {r}")

    def _retry(func, target, _exc):  # read-only bit on Windows
        try:
            os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    if os.path.lexists(lp(p)):
        shutil.rmtree(lp(p), onexc=_retry)


def classify_gh_error(stderr: str) -> str:
    s = stderr or ""
    if re.search(r"(?i)secondary rate limit|abuse", s):
        return "secondary_rate_limit"
    if re.search(r"(?i)rate limit exceeded", s):
        return "rate_limit"
    m = re.search(r"HTTP (\d{3})", s)
    if m:
        return f"http_{m.group(1)}"
    if re.search(r"(?i)timeout|connection|dial tcp|EOF|reset|TLS|no such host", s):
        return "network"
    return "gh_error"


# ----------------------------------------------------------------------------- population
def search_query(topic: str) -> str:
    return f"topic:{topic} pushed:>{PUSHED_AFTER} fork:false archived:false stars:>={MIN_STARS}"


def gh_search(q: str, page: int) -> tuple[dict | None, str]:
    """One search page. Returns (json, error_kind)."""
    for attempt in range(4):
        p = subprocess.run(  # noqa: S603 - `gh` with a fixed argument list; no shell
            [GH, "api", "-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "sort=stars",
             "-f", "order=desc", "-f", "per_page=100", "-f", f"page={page}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )  # fmt: skip
        time.sleep(SEARCH_PAUSE_S)
        if p.returncode == 0:
            return json.loads(p.stdout), ""
        kind = classify_gh_error(p.stderr)
        print(f"  search page {page} failed: {kind}: {p.stderr.strip()[:200]}", flush=True)
        if kind in {
            "rate_limit",
            "secondary_rate_limit",
            "http_403",
            "http_429",
            "network",
        }:
            time.sleep(65 * (attempt + 1))
            continue
        return None, kind
    return None, kind


def cmd_population(args: argparse.Namespace) -> None:
    union: dict[str, dict] = {}
    queries = []
    for topic in TOPICS:
        q = search_query(topic)
        rows: list[dict] = []
        total = None
        totals_seen = []
        incomplete = False
        error = ""
        for page in range(1, 11):
            data, error = gh_search(q, page)
            if data is None:
                break
            totals_seen.append(data.get("total_count"))
            total = data.get("total_count") if total is None else total
            incomplete = incomplete or bool(data.get("incomplete_results"))
            items = data.get("items") or []
            rows.extend(items)
            print(
                f"{topic}: page {page}: {len(items)} rows (total_count {total})",
                flush=True,
            )
            if len(items) < 100:
                break
        names = [it["full_name"] for it in rows]
        allowed = min(total or 0, 1000)
        queries.append(
            {
                "topic": topic,
                "query": q,
                "sort": "stars desc",
                "fetched_at_utc": utcnow(),
                "total_count_first_page": total,
                "total_count_all_pages": totals_seen,
                "incomplete_results": incomplete,
                "rows_returned": len(rows),
                "distinct_rows": len(set(names)),
                "rows_allowed_by_api": allowed,
                "fewer_than_allowed": len(set(names)) < allowed,
                "truncated_at_1000": (total or 0) > 1000,
                "stars_of_last_row": rows[-1]["stargazers_count"] if rows else None,
                "error": error,
            }
        )
        for it in rows:
            key = it["full_name"].lower()
            row = union.get(key)
            if row is None:
                union[key] = {
                    "full_name": it["full_name"],
                    "owner": it["owner"]["login"],
                    "repo": it["name"],
                    "owner_type": it["owner"]["type"],
                    "stars": it["stargazers_count"],
                    "pushed_at": it["pushed_at"],
                    "default_branch": it["default_branch"],
                    "size_kb": it["size"],
                    "language": it.get("language") or "",
                    "queries": [topic],
                }
            elif topic not in row["queries"]:
                row["queries"].append(topic)
    (HERE / "population_queries.json").write_text(
        json.dumps(queries, indent=2) + "\n", encoding="utf-8"
    )

    rows = sorted(union.values(), key=lambda r: (-r["stars"], r["full_name"].lower()))
    rank = 0
    out_union, out_pop = [], []
    header = ["rank", "full_name", "owner", "repo", "owner_type", "stars", "pushed_at",
              "default_branch", "size_kb", "language", "queries"]  # fmt: skip
    for r in rows:
        if r["owner"].lower() in EXCLUDED_OWNERS:
            drop = "excluded_owner"
        elif r["size_kb"] > SIZE_MAX_KB:
            drop = "size_over_60000_kb"
        elif rank >= KEEP:
            drop = "below_top_1200"
        else:
            drop = ""
            rank += 1
        cells = [r["full_name"], r["owner"], r["repo"], r["owner_type"], r["stars"],
                 r["pushed_at"], r["default_branch"], r["size_kb"], r["language"],
                 ",".join(r["queries"])]  # fmt: skip
        out_union.append([rank if not drop else "", *cells, drop])
        if not drop:
            out_pop.append([rank, *cells])
    write_tsv(HERE / "population_union.tsv", [*header, "dropped_because"], out_union)
    write_tsv(HERE / "population.tsv", header, out_pop)
    print(f"union {len(rows)}; population {len(out_pop)}")
    print(Counter(r[-1] or "kept" for r in out_union))


def cmd_population_gap(args: argparse.Namespace) -> None:
    """What the 1,000-row cap cost. A query cut at 1,000 rows ends at some star count (its
    floor). If the population reaches below that floor, repositories with that topic and fewer
    stars were never returned. This asks for exactly that band and counts how many of its rows
    would have ranked inside the 1,200. It changes nothing in population.tsv."""
    queries = json.loads((HERE / "population_queries.json").read_text(encoding="utf-8"))
    union = read_tsv(HERE / "population_union.tsv")
    pop = read_tsv(HERE / "population.tsv")
    in_union = {r["full_name"].lower() for r in union}
    last = pop[-1]
    last_key = (-int(last["stars"]), last["full_name"].lower())
    low = int(last["stars"])
    report = []
    missed: dict[str, list[object]] = {}
    for q in queries:
        floor = q["stars_of_last_row"]
        if not q["truncated_at_1000"] or floor < low:
            report.append({"topic": q["topic"], "band": None, "why": "not cut above the "
                           "population's lowest star count"})  # fmt: skip
            continue
        band = f"{low}..{floor}"
        qs = f"topic:{q['topic']} pushed:>{PUSHED_AFTER} fork:false archived:false stars:{band}"
        rows: list[dict] = []
        total = None
        for page in range(1, 11):
            data, error = gh_search(qs, page)
            if data is None:
                break
            total = data.get("total_count") if total is None else total
            items = data.get("items") or []
            rows.extend(items)
            if len(items) < 100:
                break
        not_in_union = [it for it in rows if it["full_name"].lower() not in in_union]
        would_enter = []
        for it in not_in_union:
            key = (-it["stargazers_count"], it["full_name"].lower())
            if (
                it["owner"]["login"].lower() not in EXCLUDED_OWNERS
                and it["size"] <= SIZE_MAX_KB
                and key < last_key
            ):
                would_enter.append(it)
                row = missed.setdefault(
                    it["full_name"].lower(),
                    [it["full_name"], it["owner"]["type"], it["stargazers_count"],
                     it["pushed_at"], it["default_branch"], it["size"],
                     it.get("language") or "", []],
                )  # fmt: skip
                row[-1].append(q["topic"])
        report.append(
            {"topic": q["topic"], "band": band, "query": qs, "fetched_at_utc": utcnow(),
             "total_count": total, "rows_returned": len(rows),
             "not_in_union": len(not_in_union),
             "would_rank_inside_1200": len(would_enter)}
        )  # fmt: skip
        print(report[-1], flush=True)
    out = sorted(missed.values(), key=lambda r: (-r[2], r[0].lower()))
    write_tsv(
        HERE / "population_gap.tsv",
        ["full_name", "owner_type", "stars", "pushed_at", "default_branch", "size_kb",
         "language", "topics_that_would_have_found_it"],
        [[*r[:-1], ",".join(r[-1])] for r in out],
    )  # fmt: skip
    summary = {"lowest_stars_in_population": low, "bands": report,
               "distinct_repositories_missed": len(out)}  # fmt: skip
    (HERE / "population_gap.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print("distinct repositories the cap kept out of the 1,200:", len(out))


TIME_CUT = 800


def cmd_population_cut(args: argparse.Namespace) -> None:
    """The time rule, set before the run: when the full run would pass about three hours, keep
    the 800 most-starred. Rewrites population.tsv to ranks 1..800. The 1,200-row selection is
    kept as population_before_time_cut.tsv, the rows cut are marked in population_union.tsv, and
    the cap measurement made against the 1,200 rows is renamed population_gap_at_1200.*."""
    pop = read_tsv(HERE / "population.tsv")
    if len(pop) <= TIME_CUT:
        print("population.tsv already holds", len(pop), "rows; nothing to cut")
        return
    shutil.copyfile(HERE / "population.tsv", HERE / "population_before_time_cut.tsv")
    header = list(pop[0].keys())
    write_tsv(
        HERE / "population.tsv",
        header,
        [[r[c] for c in header] for r in pop[:TIME_CUT]],
    )
    union = read_tsv(HERE / "population_union.tsv")
    uheader = list(union[0].keys())
    cut = 0
    for r in union:
        if r["rank"] and int(r["rank"]) > TIME_CUT:
            r["dropped_because"] = f"time_cut_to_{TIME_CUT}"
            cut += 1
    write_tsv(HERE / "population_union.tsv", uheader, [[r[c] for c in uheader] for r in union])
    for suffix in ("tsv", "json"):
        old = HERE / f"population_gap.{suffix}"
        if old.exists():
            os.replace(old, HERE / f"population_gap_at_1200.{suffix}")
    print(f"population cut to {TIME_CUT}; {cut} rows marked time_cut_to_{TIME_CUT}; lowest "
          f"stars now {pop[TIME_CUT - 1]['stars']}")  # fmt: skip


# ----------------------------------------------------------------------------- one repository
_WIN_BAD = re.compile(r'[<>:"|?*\\\x00-\x1f]')
_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                 *(f"lpt{i}" for i in range(1, 10))}  # fmt: skip


def windows_ok(parts: list[str]) -> bool:
    for part in parts:
        if not part or part in {".", ".."} or _WIN_BAD.search(part) or part[-1] in " .":
            return False
        if part.split(".")[0].lower() in _WIN_RESERVED:
            return False
    return True


def download_tarball(owner: str, repo: str, ref: str, dest: Path, errlog: Path) -> dict:
    endpoint = f"repos/{owner}/{repo}/tarball"
    if ref:
        endpoint += "/" + urllib.parse.quote(ref, safe="/")
    n = 0
    with open(errlog, "wb") as err, open(dest, "wb") as out:
        # `gh` with a fixed argument list; owner, repository and branch come from the search.
        proc = subprocess.Popen(  # noqa: S603
            [GH, "api", endpoint], stdout=subprocess.PIPE, stderr=err
        )
        assert proc.stdout is not None  # noqa: S101 - narrows the type; PIPE was asked for
        while True:
            chunk = proc.stdout.read(1 << 20)
            if not chunk:
                break
            n += len(chunk)
            if n > TARBALL_CAP:
                proc.kill()
                proc.wait()
                return {
                    "error_kind": "tarball_over_cap",
                    "error": f"more than {TARBALL_CAP} bytes",
                }
            out.write(chunk)
        rc = proc.wait()
    stderr = errlog.read_text(encoding="utf-8", errors="replace").strip()
    if rc != 0:
        return {"error_kind": classify_gh_error(stderr), "error": stderr[:300]}
    return {"tarball_bytes": n}


def extract_selected(tgz: Path, tree: str) -> dict:
    """Extract, with `filter="data"`, only what the detector can read: regular files with one of
    its extensions or env-template names, plus every `pyvenv.cfg` (its virtualenv test). The
    archive's single top folder is dropped so paths are repository-relative. Links are never
    created. Everything not extracted is counted."""
    from modelpin.detector import DEFAULT_EXTS, ENV_TEMPLATE_NAMES, MAX_SCAN_BYTES

    stats = Counter()
    examples: dict[str, list[str]] = defaultdict(list)

    def note(kind: str, name: str) -> None:
        stats[kind] += 1
        if len(examples[kind]) < 5:
            examples[kind].append(name[:200])

    seen_lower: set[str] = set()
    with tarfile.open(tgz, "r:gz") as tar:
        sha = (tar.pax_headers or {}).get("comment", "")
        top = ""
        for member in tar:
            if not sha:
                sha = (tar.pax_headers or {}).get("comment", "")
            stats["members"] += 1
            name = member.name
            head, _, rel = name.partition("/")
            top = top or head
            if not member.isfile():
                if member.issym() or member.islnk():
                    stats["links_not_created"] += 1
                elif not member.isdir():
                    stats["special_members"] += 1
                continue
            stats["files_in_tarball"] += 1
            if not rel:
                continue
            base = rel.rsplit("/", 1)[-1]
            suffix = PurePosixPath(base).suffix.lower()
            wanted = (
                suffix in DEFAULT_EXTS or base.lower() in ENV_TEMPLATE_NAMES or base == "pyvenv.cfg"
            )
            if not wanted:
                continue
            stats["files_detector_could_read"] += 1
            if member.size > MAX_SCAN_BYTES and base != "pyvenv.cfg":
                note("oversize_not_read", rel)
                continue
            if not windows_ok(rel.split("/")):
                note("name_not_writable_on_windows", rel)
                continue
            if rel.lower() in seen_lower:
                note("case_collision_skipped", rel)
                continue
            seen_lower.add(rel.lower())
            try:
                tar.extract(member.replace(name=rel, deep=False), path=tree, set_attrs=False,
                            filter="data")  # fmt: skip
                stats["files_extracted"] += 1
            except (tarfile.TarError, OSError, ValueError) as exc:
                note("extract_error", f"{rel}: {type(exc).__name__}")
    return {
        "sha": sha,
        "top_folder": top,
        "extract": dict(stats),
        "extract_examples": dict(examples),
    }


def scan_tree(tree: str) -> dict:
    from modelpin.detector import _models_in, scan_repo

    skipped: list[str] = []
    scanned: list[str] = []
    root = Path(tree)
    hits = scan_repo(root, skipped=skipped, scanned=scanned)
    by_file: dict[str, list[dict]] = defaultdict(list)
    for h in hits:
        by_file[h["file"]].append(h)
    out = []
    offset_missing = 0
    for rel, file_hits in by_file.items():
        lines = (root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()
        starts: dict[int, dict[str, int]] = {}
        for h in file_hits:
            line = lines[h["line"] - 1]
            if h["line"] not in starts:
                starts[h["line"]] = dict(_models_in(line))
            token = h["model"]
            start = starts[h["line"]].get(token, -1)
            if start < 0:
                offset_missing += 1
                start = max(line.find(token), 0)
            end = start + len(token)
            stripped = line.strip()
            if len(stripped) <= 200:
                text = stripped
            else:
                a = max(0, start - 80)
                text = line[a : a + 200]
            out.append(
                [rel.replace("\\", "/"), h["line"], token, h["context"], start, len(line),
                 line[max(0, start - 48) : start], line[end : end + 16], text]
            )  # fmt: skip
    return {
        "files_scanned": len(scanned),
        "detector_skipped_oversize": len(skipped),
        "offset_missing": offset_missing,
        "hits": out,
    }


def process_spec(spec: dict) -> None:
    """One repository, in its own new empty folder, deleted at the end. Writes spec["out"]."""
    scratch = Path(spec["scratch"])
    work = Path(spec["workdir"])
    res: dict = {
        "rank": spec["rank"], "full_name": spec["full_name"], "ref": spec["ref"],
        "status": "failed", "started_utc": utcnow(),
    }  # fmt: skip
    t0 = time.time()
    try:
        remove_tree(work, scratch)
        os.makedirs(lp(work))
        tgz = work / "r.tgz"
        owner, repo = spec["full_name"].split("/", 1)
        res.update(download_tarball(owner, repo, spec["ref"], tgz, work / "gh.err"))
        res["download_s"] = round(time.time() - t0, 1)
        if "error_kind" not in res:
            tree = lp(work / "t")
            os.makedirs(tree)
            t1 = time.time()
            try:
                res.update(extract_selected(tgz, tree))
            except (tarfile.TarError, EOFError, OSError) as exc:
                res.update(error_kind="bad_tarball", error=f"{type(exc).__name__}: {exc}"[:300])
            res["extract_s"] = round(time.time() - t1, 1)
            if "error_kind" not in res:
                tgz.unlink()
                t2 = time.time()
                res.update(scan_tree(tree))
                res["scan_s"] = round(time.time() - t2, 1)
                res["status"] = "ok"
    except Exception as exc:  # recorded, never silent
        res.update(error_kind="exception", error=f"{type(exc).__name__}: {exc}"[:300],
                   traceback=traceback.format_exc()[-1500:])  # fmt: skip
    finally:
        try:
            remove_tree(work, scratch)
        except Exception as exc:
            res["cleanup_error"] = f"{type(exc).__name__}: {exc}"[:200]
    res["seconds"] = round(time.time() - t0, 1)
    tmp = Path(spec["out"] + ".tmp")
    tmp.write_text(json.dumps(res), encoding="utf-8")
    os.replace(tmp, spec["out"])


def cmd_one(args: argparse.Namespace) -> None:
    """Child process: the repositories of one spec file, one after another. A spec file holds
    one spec or a list of them; each repository still gets its own new empty folder."""
    specs = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    for spec in specs if isinstance(specs, list) else [specs]:
        process_spec(spec)


# ----------------------------------------------------------------------------- the run
def raw_path(rank: int) -> Path:
    return RAW / f"{rank:04d}.json.gz"


def load_raw(rank: int) -> dict | None:
    p = raw_path(rank)
    if not p.exists():
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def save_raw(res: dict) -> None:
    RAW.mkdir(exist_ok=True)
    p = raw_path(res["rank"])
    tmp = p.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(res, f)
    os.replace(tmp, p)


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        # Windows' own taskkill, by name, on a process id this script started.
        subprocess.run(  # noqa: S603
            ["taskkill", "/PID", str(pid), "/T", "/F"],  # noqa: S607
            capture_output=True,
        )


#: Repositories one child process reads before it exits. Starting a process on the census
#: machine took 3 to 16 seconds during the run, so one process per repository spent more time
#: starting than reading. Still one download at a time per child, four children at most.
BATCH = 8
#: A child that writes no result for this long is killed; the repository it was on is recorded
#: as a timeout and the rest of its batch goes back in the queue.
STALL_TIMEOUT_S = 900


def cmd_scan(args: argparse.Namespace) -> None:
    scratch = scratch_root(args)
    if args.gap:
        rows = gap_rows()
    else:
        pop = read_tsv(HERE / "population.tsv")
        rows = [r for r in pop if not args.limit or int(r["rank"]) <= args.limit]
    todo = []
    for r in rows:
        prior = load_raw(int(r["rank"]))
        if prior is None or (args.retry_failed and prior["status"] != "ok"):
            todo.append(r)
    print(
        f"{len(rows)} in scope, {len(todo)} to read, {args.workers} at a time",
        flush=True,
    )
    stop = threading.Event()
    lock = threading.Lock()
    queue: list[dict] = list(todo)
    state = {
        "secondary_in_a_row": 0,
        "done": 0,
        "ok": 0,
        "failed": 0,
        "why_stopped": "",
    }
    log_path = HERE / "scan_log.tsv"
    if not log_path.exists():
        log_path.write_text(
            "utc\trank\tfull_name\tstatus\terror_kind\tattempts\tseconds\ttarball_bytes\thits\n",
            encoding="utf-8",
        )
    wdir = scratch / "w"
    wdir.mkdir(exist_ok=True)

    def spec_for(r: dict, ref: str) -> dict:
        rank = int(r["rank"])
        return {"rank": rank, "full_name": r["full_name"], "ref": ref, "scratch": str(scratch),
                "workdir": str(wdir / f"{rank:04d}"),
                "out": str(wdir / f"{rank:04d}.result.json")}  # fmt: skip

    def failed(r: dict, ref: str, kind: str, why: str) -> dict:
        return {"rank": int(r["rank"]), "full_name": r["full_name"], "ref": ref,
                "status": "failed", "error_kind": kind, "error": why}  # fmt: skip

    def run_child(batch: list[tuple[dict, str]], slot: int) -> list[dict | None]:
        """Run one child over a batch. Returns one result per batch entry, None where the
        child never got to it."""
        specs = [spec_for(r, ref) for r, ref in batch]
        for s in specs:
            Path(s["out"]).unlink(missing_ok=True)
        spec_file = wdir / f"batch{slot}.spec.json"
        spec_file.write_text(json.dumps(specs), encoding="utf-8")
        proc = subprocess.Popen(  # noqa: S603 - this same file, under this same interpreter
            [sys.executable, "-I", str(Path(__file__).resolve()), "_one", str(spec_file)],
            cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        results: list[dict | None] = [None] * len(specs)
        last_progress = time.time()
        killed = False
        while True:
            exited = proc.poll() is not None
            for i, s in enumerate(specs):
                if results[i] is None and os.path.exists(s["out"]):
                    results[i] = json.loads(Path(s["out"]).read_text(encoding="utf-8"))
                    Path(s["out"]).unlink(missing_ok=True)
                    last_progress = time.time()
            if exited or all(x is not None for x in results):
                break
            if time.time() - last_progress > STALL_TIMEOUT_S:
                kill_tree(proc.pid)
                proc.kill()
                killed = True
                break
            time.sleep(0.5)
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            kill_tree(proc.pid)
        first_missing = next((i for i, x in enumerate(results) if x is None), None)
        if first_missing is not None:
            r, ref = batch[first_missing]
            kind = "timeout" if killed else "child_died"
            why = f"no result for {STALL_TIMEOUT_S} s" if killed else f"exit {proc.returncode}"
            results[first_missing] = failed(r, ref, kind, why)
            try:
                remove_tree(Path(specs[first_missing]["workdir"]), scratch)
            except Exception:  # noqa: S110 - the result is already recorded as failed
                pass
        spec_file.unlink(missing_ok=True)
        return results

    def record(r: dict, res: dict, attempts: int) -> None:
        res["attempts"] = attempts
        res["population_ref"] = r["default_branch"]
        save_raw(res)
        with lock:
            state["done"] += 1
            state["ok" if res["status"] == "ok" else "failed"] += 1
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(
                    "\t".join(
                        clean(c)
                        for c in [utcnow(), r["rank"], r["full_name"], res["status"],
                                  res.get("error_kind", ""), attempts, res.get("seconds", ""),
                                  res.get("tarball_bytes", ""), len(res.get("hits", []))]
                    )
                    + "\n"
                )  # fmt: skip
            if state["done"] % 10 == 0 or res["status"] != "ok":
                print(f"[{utcnow()}] {state['done']}/{len(todo)} ok={state['ok']} "
                      f"failed={state['failed']} last={r['full_name']} "
                      f"{res.get('error_kind', '')}", flush=True)  # fmt: skip

    def note(res: dict) -> None:
        kind = res.get("error_kind", "")
        with lock:
            if kind == "secondary_rate_limit":
                state["secondary_in_a_row"] += 1
                if state["secondary_in_a_row"] > 2:
                    state["why_stopped"] = "secondary rate limit more than twice in a row"
                    stop.set()
            elif res.get("status") == "ok" or kind == "http_404":
                state["secondary_in_a_row"] = 0

    def settle(r: dict, res: dict, slot: int) -> None:
        """Record a result; a failure that may pass on a second try is tried again, alone."""
        ref = r["default_branch"]
        attempts = 1
        earlier: list[str] = []  # the error kind of every attempt that was tried again
        note(res)
        while res.get("status") != "ok" and attempts < 4 and not stop.is_set():
            kind = res.get("error_kind", "")
            earlier.append(kind)
            if kind in {"secondary_rate_limit", "rate_limit", "http_403", "http_429"}:
                time.sleep(60 * attempts)
            elif kind in {"network", "http_500", "http_502", "http_503", "http_504",
                          "bad_tarball", "gh_error", "child_died"}:  # fmt: skip
                time.sleep(15 * attempts)
            elif kind == "http_404" and ref:
                ref = ""  # the default branch may have been renamed since the search
            elif kind == "http_300" and not ref.startswith("refs/"):
                ref = "refs/heads/" + r["default_branch"]  # a tag shares the branch's name
            else:
                earlier.pop()  # not tried again: it is this result's own error_kind
                break
            attempts += 1
            res = run_child([(r, ref)], slot)[0] or failed(r, ref, "child_died", "no result")
            note(res)
        if stop.is_set() and res.get("status") != "ok":
            return  # stopped mid-way: leave no raw file, so a resume reads it again
        res["earlier_errors"] = earlier
        record(r, res, attempts)

    def worker(slot: int) -> None:
        while not stop.is_set():
            with lock:
                batch_rows = queue[:BATCH]
                del queue[:BATCH]
            if not batch_rows:
                return
            results = run_child([(r, r["default_branch"]) for r in batch_rows], slot)
            leftover = []
            for r, res in zip(batch_rows, results, strict=False):
                if res is None:
                    leftover.append(r)
                else:
                    settle(r, res, slot)
            if leftover:
                with lock:
                    queue[:0] = leftover

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(worker, range(args.workers)))
    print(f"finished: {state}", flush=True)
    if stop.is_set():
        (HERE / "scan_stopped.txt").write_text(
            f"{utcnow()} stopped: {state['why_stopped']}\n", encoding="utf-8"
        )
        sys.exit(2)


# ----------------------------------------------------------------------------- classification
def _globs(base: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(base, g) for g in globs)


def path_classes(path: str, distinct_ids_in_file: int, max_line_len: int) -> list[str]:
    """Every class a path matches, in CLASS_ORDER. Empty means `source`."""
    low = path.lower()
    parts = low.split("/")
    dirs, base = set(parts[:-1]), parts[-1]
    suffix = PurePosixPath(base).suffix
    found = []
    if (
        dirs & VENDORED_SEGS
        or _globs(base, VENDORED_GLOBS)
        or (suffix in JS_EXTS and max_line_len >= MINIFIED_LINE_LEN)
    ):
        found.append("vendored")
    if (
        dirs & TEST_SEGS
        or _globs(base, TEST_GLOBS)
        or _globs(path.rsplit("/", 1)[-1], TEST_GLOBS_CASED)
    ):
        found.append("test")
    if dirs & EXAMPLE_SEGS or _globs(base, EXAMPLE_GLOBS):
        found.append("example")
    if dirs & DOCS_SEGS or _globs(base, DOCS_GLOBS):
        found.append("docs")
    parent = parts[-2] if len(parts) > 1 else ""
    if suffix in DATA_EXTS and (
        distinct_ids_in_file >= DATA_MIN_DISTINCT
        or DATA_NAME.search(base)
        or DATA_NAME.search(parent + ".")
    ):
        found.append("data")
    return found


def registry_index() -> tuple[dict[str, dict], list[str]]:
    """Every name the registry answers to -> its entry, exactly as `modelpin watch` resolves it
    (`get_model`: the id itself, else an alias), with the status read against TODAY."""
    from modelpin.watcher import effective_status, get_model, load_registry

    reg = load_registry()
    index: dict[str, dict] = {}
    wave_names: list[str] = []
    for entry in reg:
        for name in dict.fromkeys((entry.id, *entry.aliases)):
            m = get_model(name, reg)
            assert m is not None  # noqa: S101 - every name here came from the registry itself
            eff = effective_status(m, TODAY).value
            if m.provider == "openai" and m.retired_at == WAVE:
                date_class = "jan14"
                wave_names.append(name)
            elif eff == "retired":
                date_class = "retired"
            elif m.retired_at is not None and m.retired_at > TODAY:
                date_class = "future_other"
            elif eff == "deprecated":
                date_class = "deprecated_no_date"
            else:
                date_class = "active_no_date"
            index[name] = {
                "id": m.id,
                "provider": m.provider,
                "retired_at": m.retired_at.isoformat() if m.retired_at else "",
                "date_class": date_class,
            }
    return index, wave_names


HITS_HEADER = [
    "hit_id", "rank", "full_name", "sha", "file", "line", "col", "token", "context",
    "path_class", "path_class_all", "registry_id", "provider", "retired_at", "date_class",
    "bare_token", "bare_date_class", "glued_prefix", "glue_class", "line_host_word",
    "assert_line", "eg_wording", "strict", "text",
]  # fmt: skip
REPOS_HEADER = [
    "rank", "set", "full_name", "owner", "repo", "owner_type", "stars", "pushed_at",
    "default_branch", "size_kb", "language", "queries", "status", "fail_reason", "sha",
    "tarball_bytes", "files_in_tarball", "files_detector_could_read", "files_extracted",
    "files_scanned", "oversize_not_read", "links_not_created", "files_not_extracted",
    "hits_all", "hits_source_code", "names_openai_family_in_source", "class",
    "jan14_source_strict", "jan14_source_loose", "jan14_ids_strict", "jan14_ids_loose",
    "jan14_hits_strict", "jan14_hits_loose", "jan14_openai_slash_ids",
    "jan14_outside_source",
    "retired_source_strict", "retired_source_loose", "retired_ids_loose",
    "retired_openai_source_strict", "retired_openai_source_loose",
    "other_future_source_strict", "other_future_source_loose", "other_future_ids_loose",
    "hits_by_class_context",
]  # fmt: skip
N_RESULT_COLS = len(REPOS_HEADER) - 14


def classify_hit(index: dict[str, dict], pclass: str, hit: list) -> dict:
    """Everything the census says about one detector hit, given its path class."""
    _file, _line, token, ctx, _start, _len, pre, _post, text = hit
    reg = index.get(token)
    bare = DETECTOR_VENDOR.sub("", token)
    bare_reg = index.get(bare) if bare != token else None
    glue_m = GLUE.search(pre)
    glued = glue_m.group(0) if glue_m else ""
    if not glued:
        glue_class = "none"
    elif OPENAI_GLUE.match(glued):
        glue_class = "openai"
    else:
        glue_class = "other"
    host_m = HOST_WORDS.search(text)
    host_word = host_m.group(0).lower() if host_m else ""
    assert_line = int(bool(ASSERT_LINE.match(text)))
    eg_wording = int(bool(EG_WORDING.search(text)))
    in_source = pclass == "source" and ctx == "code"
    strict = int(
        in_source
        and reg is not None
        and glue_class != "other"
        and not host_word
        and not assert_line
        and not eg_wording
    )
    return {
        "reg": reg, "bare": bare, "bare_reg": bare_reg, "glued": glued,
        "glue_class": glue_class, "host_word": host_word, "assert_line": assert_line,
        "eg_wording": eg_wording, "in_source": in_source, "strict": strict,
        "date_class": reg["date_class"] if reg else "unknown",
    }  # fmt: skip


GAP_RANK_BASE = 2000


def gap_rows() -> list[dict[str, str]]:
    """The repositories of population_gap.tsv as scan rows. They are not in the population;
    their `rank` is 2000 + their position in that file, only so they have a raw file name.
    """
    path = HERE / "population_gap.tsv"
    if not path.exists():
        return []
    out = []
    for i, g in enumerate(read_tsv(path), start=1):
        owner, repo = g["full_name"].split("/", 1)
        out.append(
            {"rank": str(GAP_RANK_BASE + i), "set": "gap", "full_name": g["full_name"],
             "owner": owner, "repo": repo, "owner_type": g["owner_type"], "stars": g["stars"],
             "pushed_at": g["pushed_at"], "default_branch": g["default_branch"],
             "size_kb": g["size_kb"], "language": g["language"],
             "queries": g["topics_that_would_have_found_it"]}
        )  # fmt: skip
    return out


def cmd_aggregate(args: argparse.Namespace) -> None:
    index, wave_names = registry_index()
    print("14-Jan names:", sorted(wave_names))
    pop = [dict(r, set="population") for r in read_tsv(HERE / "population.tsv")]
    if args.limit:
        pop = [r for r in pop if int(r["rank"]) <= args.limit]
    else:
        gap = gap_rows()
        if any(raw_path(int(r["rank"])).exists() for r in gap):
            pop += gap
    repo_rows: list[list[object]] = []
    lead_rows: list[list[object]] = []
    n_hits = n_kept = 0
    hits_tmp = HERE / "hits.tsv.tmp"
    all_tmp = HERE / "hits_all.tsv.gz.tmp"
    with (
        open(hits_tmp, "w", encoding="utf-8", newline="") as f_hits,
        gzip.open(all_tmp, "wt", encoding="utf-8", newline="") as f_all,
    ):
        for f in (f_hits, f_all):
            f.write("\t".join(HITS_HEADER) + "\n")
        for r in pop:
            rank = int(r["rank"])
            res = load_raw(rank)
            base = [rank, r["set"], r["full_name"], r["owner"], r["repo"], r["owner_type"],
                    r["stars"],
                    r["pushed_at"], r["default_branch"], r["size_kb"], r["language"],
                    r["queries"]]  # fmt: skip
            if res is None:
                repo_rows.append(
                    [
                        *base,
                        "not_read",
                        "not reached in this run",
                        *[""] * N_RESULT_COLS,
                    ]
                )
                continue
            if res["status"] != "ok":
                why = f"{res.get('error_kind', '')}: {res.get('error', '')}"
                repo_rows.append([*base, "failed", why, *[""] * N_RESULT_COLS])
                continue
            hits = res["hits"]
            code_ids_per_file: dict[str, set[str]] = defaultdict(set)
            maxlen_per_file: dict[str, int] = defaultdict(int)
            for file, _line, token, ctx, _start, line_len, *_ in hits:
                if ctx == "code":
                    code_ids_per_file[file].add(token)
                maxlen_per_file[file] = max(maxlen_per_file[file], line_len)
            per_repo: dict[str, set[str]] = defaultdict(set)
            n_src_code = 0
            counts: Counter = Counter()
            wave_strict: list[tuple] = []
            wave_loose: list[tuple] = []
            for n, hit in enumerate(sorted(hits, key=lambda h: (h[0], h[1], h[4])), start=1):
                file, line, token, ctx, start, _len, _pre, _post, text = hit
                classes = path_classes(file, len(code_ids_per_file[file]), maxlen_per_file[file])
                pclass = classes[0] if classes else "source"
                c = classify_hit(index, pclass, hit)
                reg, bare, bare_reg, date_class = (
                    c["reg"],
                    c["bare"],
                    c["bare_reg"],
                    c["date_class"],
                )
                strict = c["strict"]
                hit_id = f"{rank:04d}-{n:05d}"
                counts[f"{pclass}/{ctx}"] += 1
                if c["in_source"]:
                    n_src_code += 1
                    if OPENAI_FAMILY.match(bare):
                        per_repo["openai_family"].add(bare)
                    if reg:
                        per_repo[date_class + "_loose"].add(token)
                        if strict:
                            per_repo[date_class + "_strict"].add(token)
                        if reg["provider"] == "openai" and date_class == "retired":
                            per_repo["retired_openai_loose"].add(token)
                            if strict:
                                per_repo["retired_openai_strict"].add(token)
                        if date_class == "jan14":
                            wave_loose.append((file, line, token, hit_id))
                            if strict:
                                wave_strict.append((file, line, token, hit_id))
                    elif bare_reg and bare_reg["date_class"] == "jan14":
                        per_repo["jan14_vendor_spelling"].add(token)
                elif reg and date_class == "jan14":
                    per_repo["jan14_outside_source"].add(f"{pclass}/{ctx}")
                row = [hit_id, rank, r["full_name"], res.get("sha", ""), file, line, start + 1,
                       token, ctx, pclass, "|".join(classes) or "source",
                       reg["id"] if reg else "", reg["provider"] if reg else "",
                       reg["retired_at"] if reg else "", date_class,
                       bare if bare != token else "",
                       bare_reg["date_class"] if bare_reg else "", c["glued"], c["glue_class"],
                       c["host_word"], c["assert_line"], c["eg_wording"], strict,
                       cell_text(text)]  # fmt: skip
                out_line = "\t".join(clean(x) for x in row) + "\n"
                f_all.write(out_line)
                n_hits += 1
                # hits.tsv: what any figure can depend on -- an id the registry knows, under
                # its own or its `vendor/` spelling, or any OpenAI-family id.
                if reg or bare_reg or OPENAI_FAMILY.match(bare):
                    f_hits.write(out_line)
                    n_kept += 1

            # Both helpers are called only inside this iteration, so the loop variable is right.
            def flag(key: str) -> int:
                return int(bool(per_repo[key]))  # noqa: B023

            def ids(key: str) -> str:
                return ",".join(sorted(per_repo[key]))  # noqa: B023

            if flag("jan14_strict"):
                klass = "jan14"
            elif flag("jan14_loose"):
                klass = "jan14_loose_only"
            elif flag("retired_loose"):
                klass = "retired_only"
            elif flag("future_other_loose"):
                klass = "other_future_only"
            else:
                klass = "none"
            ex = res.get("extract", {})
            repo_rows.append(
                [*base, "ok", "", res.get("sha", ""), res.get("tarball_bytes", ""),
                 ex.get("files_in_tarball", 0), ex.get("files_detector_could_read", 0),
                 ex.get("files_extracted", 0), res.get("files_scanned", 0),
                 ex.get("oversize_not_read", 0), ex.get("links_not_created", 0),
                 ex.get("name_not_writable_on_windows", 0) + ex.get("case_collision_skipped", 0)
                 + ex.get("extract_error", 0),
                 len(hits), n_src_code, flag("openai_family"), klass,
                 flag("jan14_strict"), flag("jan14_loose"), ids("jan14_strict"),
                 ids("jan14_loose"), len(wave_strict), len(wave_loose),
                 ids("jan14_vendor_spelling"), ids("jan14_outside_source"),
                 flag("retired_strict"), flag("retired_loose"), ids("retired_loose"),
                 flag("retired_openai_strict"), flag("retired_openai_loose"),
                 flag("future_other_strict"), flag("future_other_loose"),
                 ids("future_other_loose"),
                 json.dumps(dict(sorted(counts.items())), separators=(",", ":"))]
            )  # fmt: skip
            if wave_loose:
                pool = wave_strict or wave_loose
                file, line, token, hit_id = sorted(
                    pool, key=lambda h: (h[0].count("/"), h[0], h[1])
                )[0]
                lead_rows.append(
                    [r["owner"], r["repo"], r["stars"], r["pushed_at"], file, line, token,
                     r["owner_type"], int(bool(wave_strict)), len(wave_strict),
                     len(wave_loose), len({h[0] for h in wave_loose}), hit_id, r["set"]]
                )  # fmt: skip
    os.replace(hits_tmp, HERE / "hits.tsv")
    os.replace(all_tmp, HERE / "hits_all.tsv.gz")
    write_tsv(HERE / "repos.tsv", REPOS_HEADER, repo_rows)
    write_tsv(
        HERE / "leads.tsv",
        ["owner_login", "repository", "stars", "pushed_at", "file", "line", "matched_id",
         "owner_type", "strict", "jan14_hits_strict", "jan14_hits_loose", "jan14_files",
         "hit_id", "set"],
        lead_rows,
    )  # fmt: skip
    print(
        f"repos {len(repo_rows)}  hits {n_hits} (hits.tsv keeps {n_kept})  leads {len(lead_rows)}"
    )


# ----------------------------------------------------------------------------- hand check
def fetch_file(full_name: str, sha: str, path: str) -> tuple[str | None, str]:
    endpoint = f"repos/{full_name}/contents/{urllib.parse.quote(path)}?ref={sha}"
    p = subprocess.run(  # noqa: S603 - `gh` with a fixed argument list; no shell
        [GH, "api", "-H", "Accept: application/vnd.github.raw+json", endpoint],
        capture_output=True,
    )
    if p.returncode != 0:
        return None, classify_gh_error(p.stderr.decode("utf-8", "replace"))
    return p.stdout.decode("utf-8", errors="ignore"), ""


def cmd_handcheck_draw(args: argparse.Namespace) -> None:
    hits = read_tsv(HERE / "hits.tsv")
    universe = [
        h for h in hits
        if h["date_class"] == "jan14" and h["path_class"] == "source" and h["context"] == "code"
        and int(h["rank"]) <= GAP_RANK_BASE  # the population only, never the gap set
    ]  # fmt: skip
    universe.sort(key=lambda h: h["hit_id"])
    rng = random.Random(HANDCHECK_SEED)  # noqa: S311 - a seeded draw that must repeat
    sample = rng.sample(universe, min(HANDCHECK_N, len(universe)))
    print(f"universe {len(universe)} hits in {len({h['full_name'] for h in universe})} "
          f"repositories; drew {len(sample)} with seed {HANDCHECK_SEED}")  # fmt: skip
    out = io.StringIO()
    rows = []
    for n, h in enumerate(sample, start=1):
        body, err = fetch_file(h["full_name"], h["sha"], h["file"])
        time.sleep(0.5)
        line_no = int(h["line"])
        status = "ok"
        if body is None:
            status = f"fetch_failed:{err}"
            lines = []
        else:
            lines = body.splitlines()
            if line_no > len(lines) or h["token"] not in lines[line_no - 1]:
                status = "line_does_not_match"
        out.write(f"\n===== {n:02d}  {h['hit_id']}  {h['full_name']}@{h['sha'][:12]}  "
                  f"{h['file']}:{line_no}  token={h['token']}  fetch={status}\n")  # fmt: skip
        lo, hi = max(1, line_no - CONTEXT_EACH_SIDE), min(len(lines), line_no + CONTEXT_EACH_SIDE)
        for i in range(lo, hi + 1):
            mark = ">>" if i == line_no else "  "
            out.write(f"{mark}{i:6d}| {clean(lines[i - 1])[:240]}\n")
        rows.append([n, *[h[c] for c in HITS_HEADER], status])
    (HERE / "handcheck_context.txt").write_text(out.getvalue(), encoding="utf-8")
    write_tsv(HERE / "handcheck_sample.tsv", ["n", *HITS_HEADER, "context_fetch"], rows)


LABELS = {
    "A": "live default or constant the app would send",
    "B": "one option in a list or price table the app supports",
    "C": "fallback or mapping",
    "D": "not really an OpenAI API call (other host, dead code, string in a prompt)",
}


def cmd_handcheck_merge(args: argparse.Namespace) -> None:
    sample = read_tsv(HERE / "handcheck_sample.tsv")
    labels = {r["hit_id"]: r for r in read_tsv(HERE / "handcheck_labels.tsv")}
    rows = []
    for s in sample:
        lab = labels.get(s["hit_id"])
        if lab is None or lab["label"] not in LABELS:
            sys.exit(f"no valid label for {s['hit_id']}")
        rows.append([s["n"], s["hit_id"], s["full_name"], s["sha"], s["file"], s["line"],
                     s["token"], s["glue_class"], s["line_host_word"], s["strict"], lab["label"],
                     LABELS[lab["label"]], lab["note"], s["text"]])  # fmt: skip
    write_tsv(
        HERE / "handcheck.tsv",
        ["n", "hit_id", "full_name", "sha", "file", "line", "token", "glue_class",
         "line_host_word", "strict", "label", "label_text", "note", "text"],
        rows,
    )  # fmt: skip
    print(Counter(r[10] for r in rows))


# ----------------------------------------------------------------------------- summary
def iter_tsv(path: Path):
    """Rows of a TSV as dicts, one at a time (hits.tsv is large)."""
    with open(path, encoding="utf-8", newline="") as f:
        header = f.readline().rstrip("\n").split("\t")
        for line in f:
            yield dict(zip(header, line.rstrip("\n").split("\t"), strict=False))


def cmd_summary(args: argparse.Namespace) -> None:
    """Every headline number, from the TSVs alone."""
    union = read_tsv(HERE / "population_union.tsv")
    pop = read_tsv(HERE / "population.tsv")
    every = read_tsv(HERE / "repos.tsv")
    repos = [r for r in every if r["set"] == "population"]
    print("== population")
    print("union of the five queries:", len(union))
    print("dropped:", dict(Counter(r["dropped_because"] or "kept" for r in union)))
    print(
        "population:",
        len(pop),
        "stars from",
        pop[0]["stars"],
        "down to",
        pop[-1]["stars"],
    )
    print("owner types:", dict(Counter(r["owner_type"] for r in pop)))
    low = int(pop[-1]["stars"])
    for q in json.loads((HERE / "population_queries.json").read_text(encoding="utf-8")):
        print(f"  topic:{q['topic']}: total_count {q['total_count_first_page']}, rows "
              f"{q['distinct_rows']}, last row stars {q['stars_of_last_row']}, "
              f"incomplete_results {q['incomplete_results']}")  # fmt: skip
        if q["truncated_at_1000"]:
            floor = q["stars_of_last_row"]
            verdict = (
                "below every star count in the population, so the cap removed no row from it"
                if floor < low
                else "INSIDE the population's star range, so rows are missing from it"
            )
            print(f"    cut at 1,000 rows; its last row has {floor} stars: {verdict}")
    gap = HERE / "population_gap_at_1200.json"
    if gap.exists():
        g = json.loads(gap.read_text(encoding="utf-8"))
        print("before the time cut, at 1,200 rows down to", g["lowest_stars_in_population"],
              "stars, the cap kept out:", g["distinct_repositories_missed"],
              "repositories  [population_gap_at_1200.tsv]")  # fmt: skip
        for b in g["bands"]:
            if b.get("band"):
                print(f"  topic:{b['topic']} stars:{b['band']}: total_count {b['total_count']}, "
                      f"not in the union {b['not_in_union']}, would rank inside "
                      f"{b['would_rank_inside_1200']}")  # fmt: skip
    print("== read")
    print("status:", dict(Counter(r["status"] for r in repos)))
    print("failures:", dict(Counter(r["fail_reason"].split(":")[0] for r in repos
                                    if r["status"] != "ok")))  # fmt: skip
    ok = [r for r in repos if r["status"] == "ok"]
    in_population = {r["full_name"] for r in ok}

    def table(title: str, col: str, base_ok: list | None = None) -> None:
        print(f"== {title}  [repos.tsv: {col} == 1]")
        all_ok = ok if base_ok is None else base_ok
        all_oa = [r for r in all_ok if r["names_openai_family_in_source"] == "1"]
        for label, base in (("all repositories read", all_ok),
                            ("repositories naming an OpenAI-family id in source", all_oa)):  # fmt: skip
            for who in ("all", "Organization", "User"):
                den = [r for r in base if who == "all" or r["owner_type"] == who]
                num = [r for r in den if r[col] == "1"]
                pct = 100 * len(num) / len(den) if den else 0
                print(f"  {label:52s} {who:12s} {len(num):5d} / {len(den):5d} = {pct:5.1f}%")

    table("names a 14-Jan-2027 id in source, as specified (loose)", "jan14_source_loose")
    table("names a 14-Jan-2027 id in source, strict", "jan14_source_strict")
    table(
        "names an already-retired id (any vendor) in source, loose",
        "retired_source_loose",
    )
    table(
        "names an already-retired id (any vendor) in source, strict",
        "retired_source_strict",
    )
    table(
        "names an already-retired OpenAI id in source, loose",
        "retired_openai_source_loose",
    )
    table(
        "names an already-retired OpenAI id in source, strict",
        "retired_openai_source_strict",
    )
    table(
        "names another registry id with a future date, loose",
        "other_future_source_loose",
    )
    table(
        "names another registry id with a future date, strict",
        "other_future_source_strict",
    )
    print("== class (one per repository; jan14 > jan14_loose_only > retired_only > "
          "other_future_only > none)")  # fmt: skip
    for who in ("all", "Organization", "User"):
        den = [r for r in ok if who == "all" or r["owner_type"] == who]
        print(f"  {who}: {dict(sorted(Counter(r['class'] for r in den).items()))}")
    none = [r for r in ok if r["class"] == "none"]
    print("  of class none: no model id at all in source (code context):",
          sum(1 for r in none if r["hits_source_code"] == "0"), "of", len(none))  # fmt: skip
    only_out = [r for r in ok if r["jan14_source_loose"] != "1" and r["jan14_outside_source"]]
    print("== a 14-Jan id only outside source (tests, examples, docs, data, vendored, or a "
          "comment):", len(only_out), "repositories")  # fmt: skip
    only_vendor = [r for r in ok if r["jan14_source_loose"] != "1"
                   and r["jan14_openai_slash_ids"]]  # fmt: skip
    print("== no bare 14-Jan id in source, but an `openai/<id>` spelling of one:",
          len(only_vendor), "repositories")  # fmt: skip

    by_id: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    wave_cells: dict[str, list] = defaultdict(lambda: [0, set()])
    not_strict = Counter()
    seg_repos: dict[str, set[str]] = defaultdict(set)
    n_wave_loose = n_wave_strict = 0
    for h in iter_tsv(HERE / "hits.tsv"):
        if h["full_name"] not in in_population:
            continue
        dc = h["date_class"]
        if dc == "jan14":
            cell = wave_cells[f"{h['path_class']}/{h['context']}"]
            cell[0] += 1
            cell[1].add(h["full_name"])
        if h["path_class"] != "source" or h["context"] != "code" or dc == "unknown":
            continue
        key = f"{dc}|{h['provider']}|{h['token']}"
        by_id[key]["loose"].add(h["full_name"])
        if h["strict"] == "1":
            by_id[key]["strict"].add(h["full_name"])
        if dc == "jan14":
            n_wave_loose += 1
            if h["strict"] == "1":
                n_wave_strict += 1
                for d in set(h["file"].lower().split("/")[:-1]):
                    seg_repos[d].add(h["full_name"])
            else:
                if h["glue_class"] == "other":
                    not_strict["glued to another prefix"] += 1
                if h["line_host_word"]:
                    not_strict["another host or a deployment named on the line"] += 1
                if h["assert_line"] == "1":
                    not_strict["assertion line"] += 1
                if h["eg_wording"] == "1":
                    not_strict["e.g. / for example / such as on the line"] += 1
    print("== 14-Jan hits by path class and context (hits, repositories)  [hits.tsv]")
    for k, (n, who) in sorted(wave_cells.items()):
        print(f"  {k:18s} {n:7d} hits in {len(who):5d} repositories")
    print(f"== 14-Jan hits in source, code context: {n_wave_loose} loose, {n_wave_strict} strict")
    print(
        "  why a loose hit is not strict (a hit can have several reasons):",
        dict(not_strict),
    )
    for dc, title in (("jan14", "14-Jan ids"), ("retired", "already-retired ids"),
                      ("future_other", "other ids with a future date")):  # fmt: skip
        print(f"== repositories naming each id in source: {title}  (loose / strict)")
        rows = [(k.split("|"), v) for k, v in by_id.items() if k.startswith(dc + "|")]
        for (_dc, prov, token), v in sorted(rows, key=lambda kv: -len(kv[1]["loose"]))[:30]:
            print(f"  {token:34s} {prov:10s} {len(v['loose']):5d} / {len(v['strict']):5d}")
    print("== where the strict 14-Jan hits live: folder names by repositories (top 40)")
    for d, who in sorted(seg_repos.items(), key=lambda kv: -len(kv[1]))[:40]:
        print(f"  {d:28s} {len(who)}")
    per_repo = sorted(
        ((int(r["jan14_hits_loose"] or 0), int(r["jan14_hits_strict"] or 0), r["full_name"])
         for r in ok if r["jan14_source_loose"] == "1"), reverse=True)  # fmt: skip
    counts = sorted(n for n, _s, _name in per_repo)
    print("== how the 14-Jan source hits are spread over repositories  "
          "[repos.tsv: jan14_hits_loose, jan14_hits_strict]")  # fmt: skip
    if counts:
        total = sum(counts)
        print(f"  repositories {len(counts)}, hits {total}, median per repository "
              f"{counts[len(counts) // 2]}, with one hit only "
              f"{sum(1 for n in counts if n == 1)}, with five or fewer "
              f"{sum(1 for n in counts if n <= 5)}")  # fmt: skip
        for top in (1, 5, 10, 20):
            share = 100 * sum(n for n, _s, _name in per_repo[:top]) / total
            print(f"  the {top} repositories with most hits hold {share:.1f}% of the hits")
        for n, s, name in per_repo[:10]:
            print(f"  {name:44s} {n:5d} loose / {s:5d} strict")
    print("== coverage  [repos.tsv, summed over repositories read]")
    for col in ("files_in_tarball", "files_detector_could_read", "files_extracted",
                "files_scanned", "oversize_not_read", "links_not_created",
                "files_not_extracted", "hits_all", "hits_source_code"):  # fmt: skip
        print(f"  {col}: {sum(int(r[col] or 0) for r in ok)}")
    print("  repositories with a file not extracted:",
          sum(1 for r in ok if int(r["files_not_extracted"] or 0) > 0),
          " with an oversize file not read:",
          sum(1 for r in ok if int(r["oversize_not_read"] or 0) > 0))  # fmt: skip
    hc = HERE / "handcheck.tsv"
    if hc.exists():
        rows = read_tsv(hc)
        print("== hand check:", len(rows), "hits in",
              len({r["full_name"] for r in rows}), "repositories  [handcheck.tsv]")  # fmt: skip
        for key, text in LABELS.items():
            n_all = sum(1 for r in rows if r["label"] == key)
            n_strict = sum(1 for r in rows if r["label"] == key and r["strict"] == "1")
            print(f"  {key} {text}: {n_all}  (strict hits only: {n_strict})")
        print("  strict hits in the sample:", sum(1 for r in rows if r["strict"] == "1"))
        by_repo: dict[str, list[str]] = defaultdict(list)
        for r in rows:
            by_repo[r["full_name"]].append(r["label"])
        print("  sample by repository (labels):")
        for name, labs in sorted(by_repo.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print(f"    {name:44s} {''.join(sorted(labs))}")
        print("  repositories in the sample with at least one A:",
              sum(1 for labs in by_repo.values() if "A" in labs), "of", len(by_repo))  # fmt: skip
    if any(r["set"] == "gap" for r in every):
        ranked = sorted(every, key=lambda r: (-int(r["stars"]), r["full_name"].lower()))[:KEEP]
        print("== sensitivity: the 1,200 most-starred once the rows the cap kept out are added")
        print("  from the population:", sum(1 for r in ranked if r["set"] == "population"),
              " from population_gap.tsv:", sum(1 for r in ranked if r["set"] == "gap"),
              " lowest stars:", ranked[-1]["stars"])  # fmt: skip
        print("  status:", dict(Counter(r["status"] for r in ranked)))
        ranked_ok = [r for r in ranked if r["status"] == "ok"]
        table("sensitivity: 14-Jan id in source, loose", "jan14_source_loose", ranked_ok)
        table("sensitivity: 14-Jan id in source, strict", "jan14_source_strict", ranked_ok)
        table("sensitivity: already-retired id in source, loose", "retired_source_loose",
              ranked_ok)  # fmt: skip
        table("sensitivity: already-retired id in source, strict", "retired_source_strict",
              ranked_ok)  # fmt: skip


# ----------------------------------------------------------------------------- detector check
TRAPS = [
    "gpt-4o-mini-tts", "gpt-4o-transcribe", "gpt-4o-realtime-preview", "gpt-4.1-nano",
    "chatgpt-4o-latest", "azure/gpt-4o", "openai/gpt-4o", "openrouter/openai/gpt-4o",
    "bedrock/gpt-4o", "my-gpt-4o-deployment", "openai:gpt-4o", "gpt-4o-audio-preview",
    "gpt-4o-search-preview", "gpt-4o-mini-transcribe", "gpt-4.1-mini-custom",
]  # fmt: skip


def cmd_detector_check(args: argparse.Namespace) -> None:
    """What the 0.5.9 detector returns for every name the registry answers to, and for the
    look-alike strings. A registry name the detector cannot return can never be counted.
    """
    from modelpin.detector import _models_in
    from modelpin.watcher import load_registry

    index, _wave = registry_index()
    rows = []
    blind = []
    names = [(n, "registry") for e in load_registry() for n in dict.fromkeys((e.id, *e.aliases))]
    for name, kind in names + [(t, "look-alike") for t in TRAPS]:
        found = [tok for tok, _start in _models_in(f'MODEL = "{name}"')]
        counted_as = [f"{t}={index[t]['date_class']}" for t in found if t in index]
        exact = name in found
        if kind == "registry" and not exact:
            blind.append(name)
        rows.append([kind, name, index.get(name, {}).get("date_class", ""), ",".join(found),
                     int(exact), ",".join(counted_as)])  # fmt: skip
    write_tsv(
        HERE / "detector_check.tsv",
        ["kind", "name", "registry_date_class", "detector_returns", "returns_the_name_itself",
         "what_the_census_counts"],
        rows,
    )  # fmt: skip
    print(len(names), "registry names;", len(blind), "the detector cannot return:", blind)
    for r in rows:
        if r[0] == "look-alike":
            print(f"  {r[1]:28s} -> {r[3]:28s} counted as: {r[5] or 'nothing'}")


# ----------------------------------------------------------------------------- self-test
def cmd_selftest(args: argparse.Namespace) -> None:
    """Build a hostile tarball, extract it the way the census does, scan it, and compare the
    scan under the extended-length path with a scan under the plain path."""
    from modelpin.detector import scan_repo

    scratch = scratch_root(args)
    work = scratch / "selftest"
    remove_tree(work, scratch)
    work.mkdir(parents=True)
    tgz = work / "s.tgz"
    deep = "/".join(["a_rather_long_directory_name_%02d" % i for i in range(12)])
    files = {
        "top/app.py": b'MODEL = "gpt-4o"\n# gpt-4.1 in a comment\n',
        "top/README.md": b"We use gpt-4o-mini.\n",
        f"top/{deep}/deep.py": b'M = "gpt-4.1-mini"\n',
        "top/bad:name.py": b'M = "gpt-4o"\n',
        "top/aux.py": b'M = "gpt-4o"\n',
        "top/../escape.py": b'M = "gpt-4o"\n',
        "top/Case.py": b'M = "gpt-4o"\n',
        "top/case.py": b'M = "gpt-4.1"\n',
        "top/venv312/pyvenv.cfg": b"home = x\n",
        "top/venv312/lib/x.py": b'M = "gpt-4o"\n',
        "top/node_modules/x/index.js": b'const m = "gpt-4o";\n',
        "top/image.png": b"gpt-4o",
        "top/big.json": b'{"m": "gpt-4o"}' + b" " * (5 * 1024 * 1024 + 10),
        "top/traps.py": (
            b'A = ["gpt-4o-mini-tts", "gpt-4o-transcribe", "gpt-4o-realtime-preview",\n'
            b'     "gpt-4.1-nano", "chatgpt-4o-latest", "azure/gpt-4o", "openai/gpt-4o",\n'
            b'     "openrouter/openai/gpt-4o-mini", "my-gpt-4o-deployment", "openai:gpt-4.1"]\n'
        ),
    }
    with tarfile.open(tgz, "w:gz", format=tarfile.PAX_FORMAT,
                      pax_headers={"comment": "0" * 40}) as tar:  # fmt: skip
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("top/link.py")
        link.type = tarfile.SYMTYPE
        link.linkname = "../../outside.py"
        tar.addfile(link)
    tree = lp(work / "t")
    os.makedirs(tree)
    info = extract_selected(tgz, tree)
    print(json.dumps(info, indent=1))
    long = scan_tree(tree)
    print(
        "files scanned:",
        long["files_scanned"],
        " offset_missing:",
        long["offset_missing"],
    )
    for h in long["hits"]:
        print("  ", h[:6], "| pre:", repr(h[6][-14:]))
    plain = sorted((h["file"], h["line"], h["model"], h["context"])
                   for h in scan_repo(Path(str(work / "t"))))  # fmt: skip
    ext = sorted((h[0].replace("/", os.sep), h[1], h[2], h[3]) for h in long["hits"])
    deep_rel = (deep + "/deep.py").replace("/", os.sep)
    print("deepest path length:", len(str(work / "t" / deep_rel)))
    print("hits under the plain path:", len(plain), " under the extended path:", len(ext))
    print("only under the extended path:", [h for h in ext if h not in plain])
    print("only under the plain path:", [h for h in plain if h not in ext])
    escaped = os.path.exists(work.parent / "escape.py") or os.path.exists(work / "escape.py")
    assert not escaped  # noqa: S101 - the self-test's own check that nothing left the tree
    remove_tree(work, scratch)
    print("selftest folder removed:", not work.exists())


def use_work_dir(given: str | None) -> None:
    """Point HERE and RAW at the work folder. There is no default: the folder this file sits in
    holds the published tables, and a run must never write over them."""
    global HERE, RAW
    raw = given or os.environ.get("CENSUS_DIR")
    if not raw:
        sys.exit("give --dir <dir> before the command, or set CENSUS_DIR: tables go only there")
    HERE = Path(raw).resolve()
    HERE.mkdir(parents=True, exist_ok=True)
    RAW = HERE / "raw"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", help="work folder for every table (or CENSUS_DIR)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("population").set_defaults(func=cmd_population)
    sub.add_parser("population-gap").set_defaults(func=cmd_population_gap)
    sub.add_parser("population-cut").set_defaults(func=cmd_population_cut)
    s = sub.add_parser("scan")
    s.add_argument("--scratch")
    s.add_argument("--limit", type=int, default=0, help="only ranks 1..N")
    s.add_argument("--workers", type=int, default=4, choices=[1, 2, 3, 4])
    s.add_argument("--retry-failed", action="store_true")
    s.add_argument(
        "--gap",
        action="store_true",
        help="read the repositories of population_gap.tsv instead (sensitivity check)",
    )
    s.set_defaults(func=cmd_scan)
    o = sub.add_parser("_one")
    o.add_argument("spec")
    o.set_defaults(func=cmd_one)
    a = sub.add_parser("aggregate")
    a.add_argument("--limit", type=int, default=0)
    a.set_defaults(func=cmd_aggregate)
    sub.add_parser("handcheck-draw").set_defaults(func=cmd_handcheck_draw)
    sub.add_parser("handcheck-merge").set_defaults(func=cmd_handcheck_merge)
    sub.add_parser("summary").set_defaults(func=cmd_summary)
    sub.add_parser("detector-check").set_defaults(func=cmd_detector_check)
    t = sub.add_parser("selftest")
    t.add_argument("--scratch")
    t.set_defaults(func=cmd_selftest)
    args = ap.parse_args()
    if args.cmd not in {"selftest", "_one"}:  # those two read and write no table
        use_work_dir(args.dir)
    args.func(args)


if __name__ == "__main__":
    main()
