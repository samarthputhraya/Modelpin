# Methods: census of model ids in public repositories, 25 December 2026

This folder holds what is needed to check
[The Modelpin Shutdown Census #1](../../modelpin-shutdown-census-1.md) and to run the census
again: the script, the five search queries, the path rules, the seeds, the totals, and the
tables with every repository's name, owner, paths and links removed.

`[M]` = measured (the file or command is named), `[S]` = sourced (address and the day it was
read), `[A]` = assumption.

The census read public data only. Nothing was posted, commented, forked or pushed, and no
account was made. **No model was called to find the matches:** the census finds strings in
files. An AI model labelled the 40 lines and the 60 repositories (sections 6 and 7); no other
judge was used. The requests to `gpt-6-luna` in section 8 are a separate measurement, made on
29 November and 26 December 2026 with our own API key.

**No repository or person is named in this folder.** One owner is: OpenAI, for three
repositories (section 5). The tables the run wrote name every repository, file and line; they
stay private. Section 9 says what was removed and how.

## 1. What is counted

- **A match** is one row returned by Modelpin 0.5.9's own detector,
  `modelpin.detector.scan_repo`: a model id, a file, a line, and a context of `code` or
  `comment`. `census.py` does not find ids itself.
- **A date** comes from Modelpin 0.5.9's own registry, looked up the way `modelpin watch` does
  it: `modelpin.watcher.get_model(name)` (the id itself, else an alias), then
  `effective_status(model, 2026-12-25)`. At tag `v0.5.9` the registry has 112 entries
  `[M: registry_rows_v0.5.9.json]`.
- **A 14 January id** is a name that resolves to an OpenAI entry whose `retired_at` is
  2027-01-14. There are nine `[M: census.py aggregate prints them; detector_check.tsv]`:
  `gpt-4o`, `gpt-4o-2024-08-06`, `gpt-4o-2024-11-20`, `gpt-4o-mini`, `gpt-4o-mini-2024-07-18`,
  `gpt-4.1`, `gpt-4.1-2025-04-14`, `gpt-4.1-mini`, `gpt-4.1-mini-2025-04-14`. The four plain
  names are registry aliases of dated snapshots. In the registry all nine carry `fetched_at`
  2026-12-03 `[M: registry_rows_v0.5.9.json]`. That file is a copy of the five entries the
  nine names resolve to, taken unchanged from `data/models.json` as it is at tag `v0.5.9`
  (`git show v0.5.9:data/models.json`; the file's git blob id is in the copy). It is frozen
  here because the registry changes with every release. The shutdown dates were read again
  on OpenAI's deprecations page on 25 December 2026 `[S]`
  https://developers.openai.com/api/docs/deprecations; the four rows of that page are in
  `openai_deprecations_2026-12-25.json`.
- **In a source file** means the match's path class is `source` (section 4.1) and the
  detector's context is `code`. The files call this **loose**. It means "in a file that is not
  a test, example, docs, data or vendored file by its path". It does not mean the line is a
  call.
- **Strict** is loose minus four kinds of line (section 4.3). Both counts are reported;
  neither replaces the other.

## 2. Population

Rule: GitHub repository search, five queries, each
`topic:<T> pushed:>2026-11-25 fork:false archived:false stars:>=20`, sorted by stars
descending, 100 rows a page, up to the search API's 1,000 rows a query. Union, with duplicates
removed by `owner/name` (case ignored). Drop the Modelpin maintainer's own account (no row
matched). Drop a repository whose `size` is over 60,000 KB. Sort by stars descending, then
name, and keep the most-starred.

Fetched on 2026-12-25 between 07:48 and 07:53 UTC `[M: population_queries.json]`:

| query | total_count | rows returned | stars of last row | cut at 1,000 |
|---|---|---|---|---|
| `topic:openai` | 1,366 | 1,000 | 47 | yes |
| `topic:llm` | 5,518 | 1,000 | 809 | yes |
| `topic:chatgpt` | 919 | 919 | 20 | no |
| `topic:langchain` | 381 | 381 | 20 | no |
| `topic:ai-agents` | 6,152 | 1,000 | 615 | yes |

`incomplete_results` was false on every page, `total_count` did not change between pages, and
no query returned a repository twice `[M: population_queries.json]`.

- Union: 3,514 repositories `[M: union.tsv]`.
- Over 60,000 KB: 1,178 dropped `[M: union.tsv, dropped_because]`. The limit exists so that
  800 repositories could be downloaded and read in one sitting. It is the largest bias in the
  census: among the repositories with 1,110 stars or more, the only ones that could have been
  in the 800, it removed 777 of 1,577 `[M: union.tsv]`. Of the 800 most-starred with no size
  limit, 464 are over it `[M: totals.json, carried]`.
- The 1,200 most-starred of the rest were selected first.
- **Time cut to 800.** The plan, written before the run, was to cut to the 800 most-starred if
  the full run would pass about three hours. At 09:23 UTC, 89 minutes after the first
  download, the projection for 1,200 was 3 h 20 min; the cut was made at 09:55 UTC with
  `census.py population-cut` `[M: the run's own log, which is not published]`. The cut is by
  star rank: the kept rows are ranks 1 to 800, down to 1,110 stars
  `[M: totals.json, carried]`. Ranks 801 to 1,200 are in `union.tsv` as `time_cut_to_800`.
- **The 1,000-row cap does not touch the 800.** A cut query misses only repositories with
  fewer stars than its last row (809, 615, 47). Every repository in the population has 1,110
  stars or more, so each of the five queries is complete over the population's star range.

The population is "the 800 most-starred public repositories of at most 60 MB that carry one of
five topics (openai, llm, chatgpt, langchain, ai-agents) and were pushed to in the last 30
days". It is not "repositories that use OpenAI models" and it is not "LLM repositories".

## 3. Reading a repository

For each row, in rank order, at most four at a time:

1. **Download** the default-branch tarball with `gh api repos/OWNER/REPO/tarball/BRANCH` into a
   new empty folder under a scratch directory. The commit is the one GitHub writes into the
   archive's header. Rate-limit answers back off 60, 120, 180 s; a network error, a 5xx or a
   broken archive is retried after 15, 30, 45 s. All 800 were read: 790 on the first attempt
   and 10 on the second `[M: totals.json, carried]`. For nine of those ten the kind of the
   first error was not written down.
2. **Extract** with Python `tarfile`, `filter="data"`, member by member. Only what the detector
   can read is written: regular files with one of its extensions (`.py .yaml .yml .json .toml
   .js .ts .jsx .tsx .mjs .cjs .mts .cts .go .rb .java .kt .cs .php .rs .swift .md .markdown
   .rst`), its three env-template names, and every `pyvenv.cfg`. Links are never created. A
   file over the detector's 5 MB cap is not written. Names Windows cannot write and second
   files that differ only by case are skipped and counted. `census.py selftest` builds a
   hostile tarball (a `..` member, a link out of the tree, a 476-character path, a 5 MB file, a
   virtualenv, `node_modules`) and shows that nothing escapes `[M]`.
3. **Scan** with `scan_repo(tree)`. For each match the script re-reads the line and keeps the
   text around the id.
4. **Delete** the folder. Nothing from a tree is ever executed; Python runs with `-I`.

The first result was written at 07:55 UTC and the last at 10:36 UTC. The detector opened
529,732 files and returned 311,606 model ids of every kind; 23 files over 5 MB in 18
repositories and 5 files Windows could not write were not read `[M: totals.json, carried]`.

## 4. Classifying a match

### 4.1 Path class

A path can match several classes. The class used is the first match in this order: `vendored`,
`test`, `example`, `docs`, `data`. No match is `source`. Matching is on lower-cased folder
names and file names. The second column is the rule as planned before any repository was read;
the third is what the pilot added (section 4.2).

| class | planned | added after the pilot |
|---|---|---|
| vendored | folder `node_modules`, `vendor`, `third_party`, `dist`, `build`, `site-packages`; file `*.min.*` | file `*.generated.*`, `*.d.ts`, `*.pb.go`; folder `third-party`; a JS-family file with an id on a line of 2,000 characters or more |
| test | folder `test`, `tests`, `__tests__`, `spec`, `e2e`, `fixtures`, `mocks`; file `test_*`, `*_test.*`, `*.test.*`, `*.spec.*` | folder `testdata`, `benchmark`, `benchmarks`, `eval`, `evals`, `evaluation`, `evaluations`, `__mocks__`, `__fixtures__`, `__snapshots__`; file `fixtures.*`, `fixture.*`, `*_fixtures.*`, `*.fixture.*`, `*.fixtures.*`, `conftest.py`, `*_tests.*`, `*_spec.rb`; and, with their capitals as written, `*Test.java`, `*Tests.java`, `*Tests.cs` |
| example | folder `example`, `examples`, `demo`, `samples`, `cookbook`, `notebooks`; file `*.ipynb` | folder `recipes`, `demos`, `sample`, `tutorial`, `tutorials`, `quickstart`; file `recipes.*` |
| docs | folder `docs`, `doc`; file `*.md`, `*.mdx`, `*.rst` | folder `issue_template`, `pull_request_template`, `discussion_template`, `i18n`, `locales`; file `*.markdown` |
| data | `*.json`, `*.yaml`, `*.yml`, `*.toml`, `*.csv` that look like price or model tables | see below |

**How `data` is decided.** A `.json`, `.yaml`, `.yml`, `.toml` or `.csv` file is `data` when
(a) it holds five or more distinct model ids in code context, or (b) its file name, or the name
of the folder it sits in, contains `pric`, `cost`, `catalog`, `model_list`, `model_info`,
`model_map`, `model_table` or `model_prices` (with `_`, `-` or nothing between the words), or
the file is `model.*` / `models.*`, or the folder is called `model` or `models`. A config file
that names one to four models and has none of those names stays `source`: that is where a live
default lives.

Two facts about the detector shape these classes. It prunes `node_modules`, `dist`, `build`,
`site-packages`, virtualenvs and similar folders and skips minified files, bundles and
lockfiles before any match exists. It does not read `.ipynb`, `.mdx` or `.csv`, so those rules
never fire; and every id in a `.md`, `.markdown` or `.rst` file has context `comment`, so it is
never "in a source file" whatever its folder.

### 4.2 What the pilot changed

The pilot was ranks 1 to 25. They were classified first with the planned rules alone. Then
an AI model read every 14 January match in `source`, the folder names holding them, and every
source file holding a dated id. What that showed, by kind of file:

- `benchmarks/` and `eval/` folders are measurement harnesses, not the application. Now
  `test`. The cost: an evaluation script does send its default model; it is left out because
  the question is about code that is not a test.
- Go's `testdata/` folders, and a fixture named by its file and not by its folder. Now `test`.
- Issue templates that hold sample code. Now `docs`. Workflow files stay `source`.
- Copy-paste integration snippets under a `recipes/` folder. Now `example`.
- Generated files (`*.generated.*`). Now `vendored`.
- A dated model catalog that held two ids stayed `source` while its siblings were `data`, so
  the name rule gained `catalog` and now also reads the folder name. The five-id count was
  changed to count ids in code context only, so that a config with one live model and several
  commented-out alternatives is not pushed out of `source`.

The other additions in the table were not seen in the 25 and were added because the
convention has one meaning. **The rules were frozen after the pilot**, before the other 775
repositories were read. After the rules changed, the pilot's matches were not read a
second time, and the other 775 repositories were never reviewed path by path.

### 4.3 The four kinds of line kept out of the strict count

| rule | what it catches |
|---|---|
| the id is glued to a prefix of letters, digits and `_ . - / : @`, other than `openai:` | `azure/gpt-4o` reads as `gpt-4o` to the detector; so does the end of `split("-gpt-4o")` |
| the line names another host, a proxy or a deployment: `azure`, `openrouter`, `open_router`, `bedrock`, `vertex`, `deployment`, `copilot`, `github_models`, `litellm_proxy`, `portkey`, `helicone`, `cloudflare`, `databricks`, `foundry`, `one_api`, `new_api`, `aihubmix`, `ai_gateway` (any case; the `_` may be `-` or missing) | the default of an Azure deployment variable |
| the line starts with `assert`, `assert_eq!`, `assert_ne!`, `assert!`, `expect(` or `self.assert` | a unit test written inside a source file |
| the line says `e.g.`, `i.e.`, `for example` or `such as` | a docstring, which the detector reads as code |

`openai:<id>` is kept: several agent frameworks and eval tools use that spelling for OpenAI's
own API. `openai/<id>` is a different token to the detector and the registry does not know it,
so it is in neither count: one widely used library uses that spelling for OpenAI's own API and
one widely used router uses it for its own host, so it cannot be assigned.
`detector_check.tsv` `[M: census.py detector-check]` shows what the detector returns for every
registry name and for each look-alike, and what the census then counts.

## 5. Result

`[M: repos.tsv, union.tsv; recounted by ../verify_shutdown_census_report.py]`

- 800 repositories read, 0 not read.
- 222 (27.75%) have at least one loose match on a 14 January id; 210 (26.25%) have at least
  one strict match.
- The 222 hold 3,213 loose matching lines; 2,912 of them are strict.
- One repository holds 645 of the 3,213 lines. It is one of three repositories among the 222
  that belong to OpenAI: its own SDKs name the ids in typed lists and docstrings.
- By size quartile of the 800, smallest first, the loose share is 17.0%, 20.5%, 35.0% and
  38.5%. The share rises with size, so the size limit probably lowers it `[A]`; reading a
  sample of the 777 removed repositories would settle that.

## 6. The 40 lines

`census.py handcheck-draw` takes every loose match on a 14 January id, sorts by its id, and
draws 40 with `random.Random(20261225).sample`. For each it fetches the file at the recorded
commit and shows the line with 10 lines before and 10 after. Each was read by an AI model and
given one label:

- A: a live default or constant the code would send
- B: one option in a list or price table
- C: a fallback or mapping
- D: not a call (another host, dead code, a string in a prompt, a test)

The sample is of lines, not repositories: a repository with 300 matching lines is 300 times as
likely to be drawn as one with a single line. The 40 landed in 27 repositories
`[M: line_sample_40.tsv]`.

Result `[M: line_sample_40.tsv]`: as first read, **A 5, B 11, C 1, D 23**. A claims review,
also by an AI model, read the 40 contexts again on the same day and changed one label: the line
in row 16 sets a default that the same code rewrites to another, already retired, id before the
request is made, so it is C and not A. After that review: **A 4, B 11, C 2, D 23**.

How the labels were applied where they did not fit cleanly:

- A unit test written inside a source file is D: the line never runs in the shipped program.
  Seven of the 40.
- Prose inside a string (a docstring, help text, an error message, a form placeholder) is D.
  Ten of the 40.
- A typed list of accepted model names in a vendor SDK, an enum of model names, a
  context-window or price table and a list of choices in a setup wizard are B.
- A hard-coded model in a module's `__main__` block (row 3) and in a benchmark script (row 2)
  are A: the constant is sent when that entry point is run. Neither is the product's default
  for its users. Row 4 is a sample agent in a collection. Only row 1 is an application's own
  default.
- A local tokenizer lookup (row 19) is D: nothing is sent. It could be read as C.
- **One reading, by an AI model, one pass.** The second reading, by the claims review, saw the
  first labels and is not a blind one. No person has re-read the labels.

`line_sample_40.tsv` has one row per line: a row number, the label after the review, the kind
of line in a few fixed words, the label as first read, whether the line is strict, and an
opaque number for its repository. **The order is not the order of the draw.** The rows are
sorted by the published columns and then numbered, and the repositories are numbered by the
published values of their lines, so neither number says where in the draw a line stood
(section 9 says why that matters).

## 7. The 60 repositories

The 40 lines say what a matching line is. They do not say in how many repositories the code
sends one of the nine ids. For that, 60 of the 210 repositories with a strict match were drawn
with `random.Random(20261226).sample` from those 210 in the order `census.py aggregate` writes
them. In each, an AI model read the matching lines and the code around them at the commit the
census scanned. Where the request is built somewhere else it read on: for a few callers and
one library that meant the default branch and not a fixed commit.

Each repository got exactly one label:

- **A**: in at least one place a 14 January id is what the code sends to OpenAI's own API when
  the user changes nothing: a default, a constant or a hard-coded call. Calls through the
  official SDK or a framework count when the provider is OpenAI itself. As applied, it also
  covers code where the user first has to pick OpenAI as the provider; see the limits below.
- **B**: the id is only one choice the user has to pick (a model list, a price or context
  table, a dropdown, a catalog), and the default is another model or there is none.
- **C**: the id is only in a mapping, alias, fallback or migration table, or the code already
  rewrites it to a newer model.
- **D**: no real call: prose or help text, tests written inside a source file, another host, a
  tokenizer lookup, sample data.
- **U**: not decided. The written definition was "not decided in 15 minutes". The one U was
  not short of time: the code does not say which host the request goes to.

Where A and B were both arguable, the rule was to choose B. For an A repository two more
things were recorded about the request that uses that default: whether it sends function tools
on Chat Completions, and whether the code sets `reasoning_effort` for it. And one thing about
the repository: whether it has an issue or pull request, open or closed, created on or after
14 October 2026, about the shutdown of these ids or about moving off them. That was found on 25 December 2026 by
searching its issues and pull requests for `gpt-4o`, `gpt-4.1` and `deprecat`; discussions
were not searched.

**The third search word finds next to nothing.** GitHub's issue search matches whole words,
and `deprecat` is a stem. Checked on 26 December 2026 in two large public repositories with
`gh api -X GET search/issues -f q="<word> repo:<owner>/<name>" --jq .total_count` `[M]`:
`deprecat` returned 0 and 2 results where `deprecated` returned 96 and 1,506 (`totals.json`,
`notice_search`). So the search had two working words, and a notice that names neither id
would not have been found.

Limits of this check, all of which the Report repeats:

- It covers the 210 strict repositories only.
- **An AI model did the reading, not a person.** It worked in three batches of 20
  repositories, from the definitions above. No person has re-read a label. The count of A
  differs by batch: 7, 10 and 11 of 20 `[M: repo_check_60.tsv]`. The intervals cover the draw
  of 60; they do not cover labelling mistakes.
- **The labels have not been checked against the code.** A claims review, also done by an AI
  model, compared the table with the reading notes on 26 December 2026. It did not open the
  repositories again. What changed after it is listed at the end of this section.
- Label A is wide. It includes repositories where the user must first choose OpenAI as the
  provider, and demos, examples and helper scripts. Only the notes of batch 3 sort every A row
  by where the default sits: of its 11, 6 are a default in shipped code, 1 needs the user to
  pick OpenAI first, and 4 are a demo, an example, a project generator or a helper
  `[M: repo_check_60.tsv]`. One of the 11 rests on an id spelled `openai/<id>`, which the
  census does not count `[M: totals.json, carried]`.
- **At least 9 of the 28 A need the user to bring OpenAI first.** The notes of batches 1 and 2
  do not sort their A rows as batch 3 does, but they name those where the default applies only
  once the user picks OpenAI or OpenAI's is the key present: 3 in batch 1, where OpenAI is an
  opt-in provider, and 5 in batch 2 `[M: totals.json, carried]`. With the 1 of batch 3 that is
  9. For one of the 5, the notes say that which provider is the default was not read. The 9 is
  a lower bound: the notes of batch 2 also say of one more row that a setting has to turn
  OpenAI on, and count it with the rows where OpenAI is the stock provider or the only one.
- **A second draw exists and is not used.** On 26 December 2026 a second 60 were drawn from
  the other 150 of the 210 (seed 20261227) and labelled by a smaller AI model: 27 A
  `[M: totals.json, carried]`. It has not been reviewed, and nothing in the Report rests on
  it.

`repo_check_60.tsv` has one row per repository: an opaque row number, the batch (1 to 3), the
label, the kind of repository, and, for A rows, the tools, `reasoning_effort` and notice
cells reduced to fixed words, and where the default sits.

- **Tools:** `yes`; `yes_opt_in_only`, a mode the user switches on;
  `yes_when_the_caller_or_prompt_file_supplies_them`;
  `yes_request_built_in_a_dependency_not_read`, where the notes infer Chat Completions and
  the dependency that builds the request was not read `[A]`;
  `yes_line_that_fills_tools_not_located_in_one_caller`, where the notes say that in one caller
  of the default the line that fills `tools` was not located, and the yes rests on two agents
  in the same repository and on a code comment `[A]`; `no`.
- **`reasoning_effort`:** `no_unless_the_caller_supplies_one` means the code does not set it
  itself and passes one through when the caller or a config supplies it. The count of these
  is a lower bound: the notes were written to say whether the code sets it, not whether it
  passes one through.
- **Where the default sits:** `shipped_code`, `shipped_code_once_the_user_picks_openai` or
  `demo_example_project_generator_or_helper` for the A rows of batch 3; `not_recorded` for
  every other row.

**What changed after two claims reviews of 26 December 2026,** from the reading notes and
without opening a repository again: 2 `reasoning_effort` cells went from `no` to
`no_unless_the_caller_supplies_one`, so 3 rows became 5; 6 tools cells went from `yes` to one
of the three longer answers above; the column for where the default sits was added; and the
column that said whether a notice was one we filed was taken out. Our own public issues about
these ids are few, so a row marked that way could have been traced to its repository. Only
its total is kept: 2 of the 11 `[M: totals.json, carried]`.

## 8. The requests to `gpt-6-luna`, 29 November and 26 December 2026

A separate measurement, in `probes/`. Every request in these files to `gpt-6-luna` and to
`gpt-4o` went to `https://api.openai.com/v1/chat/completions` with our own key. The files in this
first table are of 29 November 2026. They carry no timestamp; the date is the one written in the
run notes that were saved with them. The six requests of 26 December 2026 are at the end of this
section.

| file | made by | what it holds |
|---|---|---|
| `probe_gpt6.json` | `probe_gpt6.py` | 17 requests to four models (one of them, to another model, on `/v1/responses`); three are to `gpt-6-luna` |
| `probe2.json` | `probe2.py` | 12 requests to six models; two are to `gpt-6-luna` |
| `probe5.json` | `probe5.py` | 1 request to `gpt-6-luna` |
| `probe_max_tokens.json` | `probe_max_tokens.py` | 3 requests: two to `gpt-6-luna`, one to `gpt-4o` |
| `chat_runs_120.tsv` | `chat_runs.py` | 120 requests: 8 prompts, 5 runs, 3 settings |

The Report quotes only the rows for `gpt-6-luna` and for `gpt-4o`. The rows for other models
are left in the two files because the files are published as they were written.

What was changed before publishing, and nothing else:

- `probe_gpt6.py` and `probe2.py`: one lint comment on the `import httpx` line, and line
  wrapping. No request body was touched.
- `probe5.py` and `probe5.json`: the script was a few semicolon-joined lines and was laid out
  again; its label and docstring named another open-source project and now describe the request
  instead ("max_tokens 2000 + temperature 0.1 + top_p 0.1"). The request body is the same.
- `probe_max_tokens.py` and `probe_max_tokens.json`: the labels of its three requests named
  another open-source project and are now generic. One more row that was in the result file,
  for a different model and not written by this script, is left out.
- `chat_runs.py` is the script that made the 120 requests, with its docstring rewritten. It is
  the record of how each body was built and cannot be run from this folder: its 8 prompts were
  rendered from the code of one open-source data-integration project (2 with a request from
  that project's test classes, 6 with text we wrote). This folder leaves out
  the prompts and the answers; both are in the comparison we posted on that project's public
  issue tracker on 29 November 2026.
  `chat_runs_120.tsv` keeps one row per answer without the prompt and without the answer text:
  the run, an opaque prompt number, the setting, the keys of the request body, the model that
  served it, the finish reason, whether there was any text, and the reasoning tokens the API
  reported. The script stops at the first answer that is not HTTP 200 and writes its file only
  at the end, so 120 rows are 120 answers with status 200.

Every probe script in that table imports `truststore` before `httpx`. That is a workaround for
the machine the requests were sent from and has no effect on the request.

**Requests the Report does not count**
`[M: totals.json, requests_the_report_does_not_count]`. The 88 requests of 29 November to
`gpt-6-luna` that the Report counts are the ones in the files above. They are not every request
we sent to that model on 29 November 2026. What we found on 26 December 2026:

- 40 replays in `.modelpin/baseline-modelpin-dogfood.json` at the repository root as it is at
  tag `v0.5.9`, the recording this repository's own check is compared with, made between 03:13
  and 03:14 UTC.
  In 15 the model called a tool, each sent with `reasoning_effort: "none"`. The other 25
  called none and record no `reasoning_effort`.
- 40 replays in the run of that check on GitHub Actions, run 46219983485 of this repository's
  `Modelpin` workflow, which started at 03:21 UTC. The run's log is public for as long as
  GitHub keeps it. It says `to=gpt-6-luna runs=5` and `40 replays` (8 scenarios, 5 runs each),
  that `"none"` was sent on the 3 scenarios that send tools and nothing on the other 5, and
  `OK 8 scenario(s) unchanged`. The judge calls of that run went to another model.
- 82 in the comparison: 40 answers collected by `modelpin check` (8 prompts, 5 runs), 40
  further runs of one prompt (20 with no `reasoning_effort`, 20 with `"none"`), and 2 requests
  through a Java client, one with `max_tokens` (refused) and one with `max_completion_tokens`
  (accepted).
- 34 that two earlier comments from our account on that tracker report: 4 single requests,
  and 3 runs of each of 5 requests under each of 2 settings. No record of them is in this
  repository, so this count is what the comments say `[A]`.

The first three have a record that we counted: 80 replays and 82 requests; a replay that
calls tools sends more than one request. None of these, and nothing the two comments say,
contradicts an answer the Report gives: those that carried `max_tokens` were
refused with the same message, the others were accepted, and tools went out only with `"none"`.
This is not a log of that day; there may be others.

**One count of answers** `[M: totals.json, carried]`. The comparison saved, for each of the 8
prompts, the values a right answer holds, and compared the checked fields of every answer with
them; free-text fields were not checked. Under
`reasoning_effort: "none"` one prompt got a wrong answer in 5 of 25 runs: in 2 of its 5 runs
among the 120, and in 3 of the 20 further runs made after those two. Each of the 5 left one
item out of a list of five. With the setting left out, the same prompt got 0 wrong in 25 runs,
and on the other 7 prompts `"none"` got 0 wrong in 35 runs. The runs with `"none"` also set
`temperature` 0.7 and the runs without it set no `temperature`, so the two settings are not
separated.

5 of 25 is 20%, exact 95% interval 7% to 41%; 0 of 25 is 0%, interval 0% to 14%. Fisher's exact
test on the two, two-sided, gives p = 0.0502. The 20 further runs under each setting were added
because the first 5 with `"none"` showed 2 wrong answers, so the 25 are not a sample whose size
was fixed before looking. On those 20 alone the count is 3 against 0, and the same test gives
p = 0.2308. The prompt is also the one of 8 that showed a difference. The p-value on all 25
allows for neither that nor the added runs. The one on the 20 needs no such allowance: those
runs were made after the prompt was chosen. The verifier works out the intervals and both
p-values from the counts.
`make_public_tables.py` recounts the answers from the parsed files. They are not in this folder,
so for the counts themselves the verifier can only check that the Report quotes these totals.

**The six requests of 26 December 2026** `[M: probes/probe_sampling.json]`. A second set, kept
apart from the 88. Each has the same message, `max_completion_tokens` 64, no `reasoning_effort`
and one sampling setting. `temperature` 0, 0.1, 0.3 and 0.7 and `top_p` 0.1 returned HTTP 400;
`temperature` 1 returned 200. That is one request for each value, all six at 07:45 UTC.

- `probe_sampling.json` holds, for each, the time in UTC, what was sent, the status, the error's
  type, code, parameter and message, the finish reason, the model that served it and the usage.
  It is cut from the record of a run of ten requests: the other four, sent for another question,
  are left out, and so is the text of the one answer. Nothing else was changed.
- `probe_sampling.py` is not the script that sent them. That one also sent the other four and is
  not published. It imported `truststore`, like the scripts in the table above, and looked at the
  server's certificate on a separate connection just before it sent, not on the one that carried
  the requests. The script here checks the connection it sends on. It was written for this folder and sends the same six bodies. It has not
  been run with a key. `python probe_sampling.py selftest` tests, with no key and no network,
  what it takes out of error text. The verifier compares the bodies the script holds with the
  ones in the file.

Not counted by the Report
`[M: totals.json, requests_of_26_december_the_report_does_not_count]`: at least 59 more requests
to `gpt-6-luna` on that day.

- 4 are the others of that run. One sent `temperature` 0.1 and `max_completion_tokens` 64 with no
  `reasoning_effort`, on another prompt, and got the same error as the row for 0.1. One sent
  `max_tokens` and got the same message as on 29 November. One was refused for a field this
  Report does not discuss. One sent neither sampling setting and returned 200.
- 48 are replays in a run of `modelpin check` from `gpt-4o` on `examples/suite` (8 scenarios, 6
  runs each), with Modelpin 0.5.10 before its release and `gpt-6.1-terra` as the judge. It printed
  `OK 8 scenario(s) unchanged`. 6 runs a side can miss a change that shows only in some answers.
- 4 are replays in a trial of that run just before it (2 of the scenarios, 2 runs each). Its
  report says that it could not have reported a regression at that run count.
- 3 got HTTP 429 because our own project had reached its spending limit, so they say nothing
  about what was sent.

All 52 replays have an answer on record. The scenarios set `temperature` 0. The adapter
(`_build_request` in `modelpin/providers/openai.py`) sends this model no `temperature` and no
`top_p`, and `reasoning_effort: "none"` only with tools. The run records hold the effort of each
replay (`"none"` on 20, none sent on 32) and not the request body, so the missing `temperature`
is read from the code. A replay that calls tools sends more than one request. None of the answers
on record contradicts one the Report gives. This is not a log of that day; there may be others.

`[A]` On 20 December 2026 we posted, on another project's pull request, that 12 calls to
`gpt-6-luna` with `temperature` 0 succeeded. They went through that project's SDK, on a branch that
sets `reasoning_effort` to `"none"` for such a call. No output was kept, so this rests on the
comment and on that branch's code. The Report does not count them.

## 9. How the public tables were cut

`make_public_tables.py` is the only step between the run's tables and the ones here. It
removes every owner (`repos.tsv` keeps one column that says whether the owner is OpenAI),
repository, file path, line number, line text, commit, star count, size,
push date, note and link; sorts the rows by the columns that are left; and numbers them. A row
number therefore says nothing about rank, and no table carries a key that joins it to another.

The 40 lines and the 60 repositories were drawn, with the seeds given above, from lists in star
order. A row's place in its draw would therefore give its place in the star order, and someone
who runs the census again would be close to its name. So no file here holds such a place:
neither table of labels is in the order of its draw, and the script takes what the reading
notes say about single rows, which is keyed by place, from a private file. The batch column
says one thing about the draw: the 60 were dealt into the three batches in turn, so it gives a
repository's place in the draw modulo 3, and nothing more.

That is not a promise that no row can be traced: someone who reads the same repositories could
match a row by the values that are left. One column was taken out for that reason (section 7).

| file | rows | columns |
|---|---|---|
| `union.tsv` | 3,514 search results | why the row was dropped or `kept`; which of the five topics returned it; whether it has 1,110 stars or more |
| `repos.tsv` | the 800 | read or not; loose and strict flags; loose and strict line counts; owned by OpenAI or not; size quartile within the 800 |
| `line_sample_40.tsv` | the 40 lines | section 6 |
| `repo_check_60.tsv` | the 60 repositories | section 7 |
| `totals.json` | | the totals, and the figures that cannot be recounted from the public tables. Under `carried_from_unpublished_files`: the star floor, attempts, file counts, times, the token limit and temperature of the 120 requests, the notices we filed, the `openai/<id>` row, the A rows of batches 1 and 2 where the user has to bring OpenAI first, the second draw and the count of answers. Under `requests_the_report_does_not_count` and `requests_of_26_december_the_report_does_not_count`: section 8. Under `notice_search`: section 7 |
| `openai_deprecations_2026-12-25.json` | 4 | the rows of OpenAI's page that name the nine ids, with the address, the day and the SHA-256 of the saved page |
| `registry_rows_v0.5.9.json` | 5 | the registry entries the nine names resolve to, copied unchanged from `data/models.json` at tag `v0.5.9`, with that file's git blob id and its count of entries |
| `watch_help_v0.5.9.json` | | what `modelpin watch` says about itself (its docstring, with the exit codes, and the help of its options) and the Python version the package asks for, copied unchanged from `modelpin/cli.py` and `pyproject.toml` at tag `v0.5.9`, with the git blob ids of both |

Not published: the list of repositories, the matching lines, the 21-line contexts, the
per-repository result files, and the reading notes. They contain other people's code and
names.

## 10. Limits

1. **A match is a string, not a call.** The detector reads a docstring or any multi-line
   string as code; it cannot see that a file is a test when the path does not say so; a rename
   table or an application's own list of retired names counts the same as a default.
   Section 6 measures this for lines: 4 of 40 set an id the code sends and 23 of 40 were not a
   call. The strict rules catch little of it: 18 of the 23 were strict.
2. **Topics are self-assigned.** The population holds prompt collections, courses, lists and
   tools that never call a model, and misses every application that set no topic.
3. **Size limit.** Section 2. It removed 777 of the 1,577 repositories with 1,110 stars or
   more.
4. **The popular end only**: 1,110 stars or more.
5. **One commit, one day.** The default branch at the time of download.
6. **What the detector does not read.** Notebooks, `.txt`, `.sh`, `.env`, Dockerfiles, C, C++,
   Dart, Scala, Elixir and every other extension not listed in section 3; files over 5 MB;
   ids only in comments or Markdown (by design). These can only push the count down.
7. **Spellings.** `openai/<id>` is not counted (section 4.3), so a repository that reaches
   OpenAI only through that spelling is missed.
8. **Other hosts.** An Azure deployment named `gpt-4o`, or any OpenAI-compatible proxy, looks
   the same as OpenAI unless the line says otherwise. Strict removes the lines that say so.
9. **Windows.** Files whose names Windows cannot write and case-only duplicates were not read;
   links were not followed.
10. **Search.** Stars move while pages are fetched; a row can slip between pages. No duplicate
    came back, which is the only sign available.
11. **No de-duplication of code.** A copied project under another owner counts again.
12. **Who read.** An AI model labelled the 40 lines and the 60 repositories. No person has
    re-read a label, and the 60 have not been checked against the code (sections 6 and 7).
13. **Misreads.** The check of 60 found a pattern for a speech model counted as `gpt-4o`, and
    two documentation-comment lines counted as code. Neither changes the count of
    repositories: each of the two repositories has other strict matches.

## 11. Run it again

Check the Report's counts against this folder, with no network and no key, from the repository
root:

```
python docs/reports/data/verify_shutdown_census_report.py
```

It adds up our own rows. No repository is named, so nobody can check from these files whether a
row or a label is right. It reads this folder and two files outside it that the Report quotes:
`docs/reports/data/drift_cache_drift-suite.json` and
`.modelpin/baseline-modelpin-dogfood.json`. If the second has been recorded again since, the
script says so and skips the recount of it. It reads no file that a release changes: the
registry rows, the help of `modelpin watch` and the Python version are the copies in this
folder, taken at tag `v0.5.9`. So it gives the same answer after a later release.

Run the census itself. It needs Python 3.11 or newer, `pip install "modelpin==0.5.9"`, and the
`gh` CLI signed in to any GitHub account (it makes read-only calls):

```
python -I census.py selftest --scratch <scratch>
python -I census.py --dir <work> detector-check
python -I census.py --dir <work> population
python -I census.py --dir <work> population-cut
python -I census.py --dir <work> scan --scratch <scratch> --limit 25
python -I census.py --dir <work> scan --scratch <scratch>
python -I census.py --dir <work> scan --scratch <scratch> --retry-failed
python -I census.py --dir <work> aggregate
python -I census.py --dir <work> handcheck-draw
python -I census.py --dir <work> summary
```

`<work>` and `<scratch>` are two folders of your own; never point `--dir` at this one; the
script does not stop you. `aggregate` and `summary` need no network. A new `population` run will not return the same
rows (stars and pushes move) and a new `scan` will read newer commits, so expect counts near
these and not equal to them. `handcheck-draw` fetches 40 files and, with the same matches,
draws the same 40.

What was checked on this public copy of `census.py` before it was published `[M]`: run against
a copy of the run's own per-repository result files, `detector-check`, `aggregate`,
`handcheck-merge` and `summary` wrote tables byte for byte equal to the run's, and `selftest`
passed. `population`, `scan` and `handcheck-draw` call GitHub and were not run again.
