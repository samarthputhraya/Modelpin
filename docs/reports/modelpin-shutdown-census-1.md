# The Modelpin Shutdown Census #1: Nine OpenAI Model Ids Before 14 January 2027

**Dates.** `[M]` The census read its repositories on **25 December 2026**. The requests to
`gpt-6-luna` that this page counts were sent on **29 November 2026**, and six more on
**26 December 2026**. `[S]`
OpenAI's deprecations page was read on 25 December 2026. This page was written on
26 December 2026. Those dates are load-bearing: read every number here as *"on these
repositories, under these rules, on that day."*

> **Framing.** This is measurement and opinion, not a leaderboard. Every statement here has the
> form *"on these repositories, under these rules, we observed…"* or *"this request, sent on
> this day, got this answer."* It is **not** a claim that any model is better or worse than
> another, and it is **not** a claim that anyone's application stops working on 14 January: we
> ran nobody's application.

`[M]` is measured, with the file it can be recounted from. `[S]` is sourced, with the address
and the day it was read. `[A]` is an assumption, with what would settle it.

---

## If you use OpenAI's API: the short version

`[S]` OpenAI's deprecations page lists nine model ids with the shutdown date **"Jan 14, 2027"**,
the recommended replacement **`gpt-6-luna`** and the notice date "Oct 14, 2026":
<https://developers.openai.com/api/docs/deprecations>, read on 25 December 2026. Counted from
26 December 2026 that is **19 days**.

| Affected model, as the page's four rows give it | Shutdown date | Recommended replacement |
|---|---|---|
| `gpt-4o`, `gpt-4o-2024-08-06`, `gpt-4o-2024-11-20` | Jan 14, 2027 | `gpt-6-luna` |
| `gpt-4o-mini`, `gpt-4o-mini-2024-07-18` | Jan 14, 2027 | `gpt-6-luna` |
| `gpt-4.1`, `gpt-4.1-2025-04-14` | Jan 14, 2027 | `gpt-6-luna` |
| `gpt-4.1-mini`, `gpt-4.1-mini-2025-04-14` | Jan 14, 2027 | `gpt-6-luna` |

That page is about OpenAI's own API. `[A]` Azure OpenAI sets its own dates: we read no
Microsoft page for this Report, and Microsoft's own retirement page would settle it. Nothing
here covers Azure.

**In what we measured, changing the model name was not the whole change.** `[M]` On
29 November 2026 we sent small requests to `gpt-6-luna` on Chat Completions
(`https://api.openai.com/v1/chat/completions`). Two request shapes came back as HTTP 400 (a
third is item 5 of the checklist). Every count in this section is of the requests this page
counts; the last paragraph of the section says which those are.

1. **`max_tokens`.** 2 of 2 requests that carried `max_tokens` returned HTTP 400:
   *"Unsupported parameter: 'max_tokens' is not supported with this model. Use
   'max_completion_tokens' instead."* The first of the two had three keys: model, messages and
   `max_tokens`. The same three-key body with `max_completion_tokens` in its place returned 200
   (1 request). The same three-key body with `max_tokens` returned 200 on `gpt-4o` (1 request,
   the control).
2. **Function tools with no `reasoning_effort`.** 1 request with one function tool and no
   `reasoning_effort` returned HTTP 400: *"Function tools with reasoning_effort are not
   supported for gpt-6-luna in /v1/chat/completions. To use function tools, use /v1/responses
   or set reasoning_effort to 'none'."* The same request with `reasoning_effort: "none"`
   returned 200 with a tool call (1 request). A near-identical request with `"low"` and with
   `"medium"` returned the same 400 (1 request each). We hold no record of a tools request to
   any of the nine old ids that day. An older record in this repository: on 24 June 2026
   `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` each answered with a tool call in 5
   of 5 runs of one scenario, on another prompt
   (`docs/reports/data/drift_cache_drift-suite.json`).

A chat request with no tools, with `max_completion_tokens` and with no `reasoning_effort`
returned 200 in 41 of 41 requests on the same day.

`[M]` On 26 December 2026 we sent six more requests of that kind, each with one sampling setting
added: `temperature` 0, 0.1, 0.3 and 0.7 and `top_p` 0.1 returned HTTP 400, and `temperature` 1
returned 200 (1 request each; item 6 of the checklist).

Of the requests of 29 November this page counts 88 to `gpt-6-luna` (8 single requests and two sets of
40) and 41 to `gpt-4o`, all sent 27 days before this page was written. They are not all we sent
that day: at least 162 more went to `gpt-6-luna`: 40 replays in a recording for this repository's own
check, 40 replays in a run of that check on GitHub the same day, and 82 requests in a
comparison we posted on one project's public issue tracker. A replay that calls tools sends
more than one request, so the true number is higher. `[A]` Two earlier comments of ours on that tracker report 34
beyond those; no record of them is in this repository, so that count rests on the comments'
own words. None of them contradicts an answer on this page. The six of 26 December are counted
apart from the 88; at least 59 more went to `gpt-6-luna` that day.
[What we ran](#what-we-ran-so-you-can-check-it) lists the ones counted here, and
[the checklist](#what-to-check-in-your-own-code) turns them into things to look for.

---

## Sixty repositories, read one at a time by an AI model

The census in the next section counts strings, and a string is not a request. So 60 of the 210
repositories that the census flags under its stricter rules were drawn at random (seed
20261226). **An AI model read them, not a person, and no person has re-read a label.** In each,
the matching lines and the code around them were read at the commit the census had scanned (a
few callers and one library on their default branch), once, to answer one question: **when this code sends a request to OpenAI's own API and the user has named no
model, is the id it sends one of the nine?** The written definition of label A said "when the
user changes nothing"; as it was applied, the user may first have to pick OpenAI as the
provider.

`[M]` The AI model gave each repository one label
([`repo_check_60.tsv`](data/shutdown-census-2026-12-25/repo_check_60.tsv)):

| Label | What it means | Repositories | Of 60 | 95% interval |
|---|---|---|---|---|
| **A** | in at least one place, a 14 January id is what the code sends to OpenAI's own API by default | 28 | 47% | 34% to 60% |
| B | the id is only a choice the user has to pick; the default is another model, or there is none | 17 | 28% | 17% to 41% |
| C | the id is only in a mapping, alias or fallback, or the code already rewrites it | 1 | 2% | 0% to 9% |
| D | no real call: prose, a test inside a source file, another host, a tokenizer lookup, sample data | 13 | 22% | 12% to 34% |
| U | not decided: the code does not say which host the request goes to | 1 | 2% | 0% to 9% |

Every interval on this page is an exact (Clopper-Pearson) binomial interval, two-sided, 95%.
For this table that treats the 60 as draws from an unlimited pool; they were drawn without
replacement from 210, so these intervals are a little wider than they need to be.

`[M]` For the 28 labelled A, three more things were recorded about the request that uses that
default:

- **Tools.** The labels record 10 of the 28 as able to send function tools with it (36%, interval 19% to 56%). In 1 of
  the 10 that needs a mode the user switches on; in 2 the caller or the prompt file has to
  supply the tools; in 3 the request is built inside a dependency that this check did not
  read, so in the labels Chat Completions is inferred `[A]`; in 1 the line that fills `tools` was not located in one of the
  callers, and the yes rests on two agents in the same repository and on a code comment `[A]`.
- **`reasoning_effort`.** None of the 28 sets it for that request (0 of 28, interval 0% to
  12%). At least 5 of the 28 pass one through when the caller or a config file supplies it.
- **A notice already there.** On 25 December 2026, 11 of the 28 already had an issue or pull request about the
  shutdown, created on or after 14 October 2026 (39%, interval 22% to 59%). In 2 of the 11,
  one of those notices is an issue we filed ourselves; in the other 9, every notice found came
  from someone else. In the other 17 the search found none.

Put together: in 10 of the 60 repositories (17%, interval 8% to 29%) the labels record a
14 January id sent by default, function tools that can go out on Chat Completions, and no
`reasoning_effort` set. That is the request shape that returned HTTP 400 on `gpt-6-luna` in
the 1 such request this page counts (item 2 above). **We ran none of these repositories.**
Whether any one of them would meet that 400 depends on which model name it moves to, on code
that was not traced, and on whether OpenAI's API still answers as it did on 29 November 2026.

Of the 28, 15 are applications, 9 are libraries or SDKs, and 4 are something else.

**What limits this check.** Read these before quoting the 47%.

- **It covers the 210 only.** The 60 were drawn from the 210 repositories with a match under
  the strict rules. It says nothing about the other 590 of the 800, and we do not multiply the
  47% by 210 or by 800.
- **An AI model did the reading, not a person.** It worked in three batches of 20
  repositories, each a separate run, from one written set of label definitions. No person has
  re-read a label. The count of A differs by batch: 7, 10 and 11 of 20. The intervals cover the draw of 60; they do
  not cover labelling mistakes.
- **The labels have not been checked against the code.** A claims review, also done by an AI
  model, compared this table with the reading notes on 26 December 2026. It did not open the
  repositories again. The cells that changed after it are listed in `METHODS.md` section 7.
- **Label A is wide.** "In at least one place" takes in a demo, a helper script or an example
  inside a repository, and repositories where the user first has to choose OpenAI as the
  provider. In one batch, 6 of its 11 A are a default in shipped code; 1 needs the user to
  pick OpenAI first; 4 are a demo, an example, a project generator or a helper. One A rests on
  an `openai/<id>` spelling that the census does not count. The notes of the other two batches
  name 8 more (3 and 5) where the default applies only once the user picks OpenAI or OpenAI's
  is the key present. So in at least 9 of the 28 the user has to bring OpenAI first; for one
  of the 9, which provider is the default was not read. Where A and B were both arguable, the
  rule was to choose B.
- **The notice search was narrow**: two working search words (`gpt-4o`, `gpt-4.1`) over issues
  and pull requests; a third, `deprecat`, is a stem, and GitHub's issue search matches whole
  words, so it finds next to nothing (`METHODS.md` section 7 has the check). Discussions were
  not searched.
- **One commit.** Each repository was read as it stood when the census scanned it on
  25 December 2026, apart from the few callers and the one library read on their default
  branch.
- **A second draw is not used.** A second draw of 60 from the other 150, labelled on
  26 December by a smaller AI model, gave 27 A. It has not been reviewed and is not used here.

---

## The census: 800 repositories

> On 25 December 2026 our script scanned 800 public GitHub repositories: the most-starred of at
> most 60 MB that carry one of five LLM-related topics and were pushed to in the last 30 days. In 222 of them
> (28%), at least one source file names a model id that OpenAI lists for shutdown on 14 January
> 2027. Naming an id is not calling it. In a random sample of 40 of those lines,
> labelled by an AI model, 4 set an id the code sends (95% interval 3% to 24%) and 23 were not a call at all.

`[M]` Found with the detector in Modelpin 0.5.9. No model was called to find the matches. An AI
model labelled the 40 lines below and the 60 repositories above; no other judge was used. What
the words in that paragraph mean here:

- **The five topics** are `openai`, `llm`, `chatgpt`, `langchain` and `ai-agents`. Every one of
  the 800 has 1,110 stars or more.
- **"Source file"** means a file that is not a test, example, docs, data or vendored file *by
  its path*. It does not mean the line runs.
- **"Those lines."** The 222 repositories hold 3,213 matching lines. The 40 were drawn from
  them with seed 20261225.
- **A stricter count.** Four line rules drop an id glued to another prefix, a line that names
  another host, an assertion line and "e.g." wording. Under them the count is 210 of 800
  (26.3%).

`[M]` The 40 lines, each read with the 10 lines before it and the 10 after, by an AI model
([`line_sample_40.tsv`](data/shutdown-census-2026-12-25/line_sample_40.tsv)):

| Label | What the line is | Lines | Of 40 | 95% interval |
|---|---|---|---|---|
| **A** | sets an id the code sends | 4 | 10% | 3% to 24% |
| B | an entry in a model list, enum or price table | 11 | 28% | 15% to 44% |
| C | a mapping or fallback | 2 | 5% | 1% to 17% |
| D | not a call | 23 | 58% | 41% to 73% |

- Of the 4 labelled A, 1 is an application's own default. The other 3 are a module's
  `__main__` block, a benchmark script and a sample agent in a collection.
- Of the 23 labelled D, 7 are unit tests written inside a source file and 10 are prose inside
  a string: a docstring, help text, an error message, a form placeholder. The other 6 are 2
  saved chat files, 2 names on another host, 1 local tokenizer lookup and 1 code sample shown
  on a web page.
- **This sample is about lines, not repositories.** The 40 lines sit in 27 repositories, and
  645 of the 3,213 lines (20%) are in one repository, one of OpenAI's own SDKs. That is why
  the 60 repositories above were read.

---

## What to check in your own code

Items 2 to 6 are built from the requests this page counts; item 1 comes from the census. Item 4
also quotes runs it does not count, and says so. Each item says what we saw and how many times.

1. **Find where you name one of the nine ids.** Search your code and your configuration for
   `gpt-4o` and `gpt-4.1`: that finds all nine, and some ids that are not among them. It
   misses a name spelled another way, such as an SDK enum like `Gpt4oMini`. Then ask of each
   match what the census could not: is this a value the code sends? In our sample of 40
   matching lines, labelled by an AI model, 4 were.
2. **`max_tokens`.** If a request to `gpt-6-luna` on Chat Completions carries `max_tokens`,
   look for the 400 above: 2 of 2 requests on 29 November 2026. The error names the fix,
   `max_completion_tokens`, and 1 request with it returned 200.
3. **Function tools on Chat Completions.** If a request carries `tools` and no
   `reasoning_effort`, look for the 400 above: 1 of 1 request on 29 November 2026. The error
   names two ways out. We measured one: `reasoning_effort: "none"` returned 200 with a tool
   call (1 request). `"low"` and `"medium"` returned the 400 (1 request each). We hold no
   record of a tools request to `/v1/responses` on `gpt-6-luna` that day, so we cannot say what
   the other way does.
4. **`reasoning_effort: "none"` is a change of its own.** In 40 requests that set no
   `reasoning_effort`, the API reported reasoning tokens on 40 of 40 answers. In 40 requests
   on the same prompts that set `"none"`, it reported them on 0 of 40. (The single one-word
   request that left the setting out reported 0 as well.) So on those prompts `"none"` was not
   what the model did when the setting was left out. Whether your answers stay the same is
   something to measure on your own prompts. In our own comparison that day, one of the 8
   prompts gave a wrong answer in 5 of 25 runs with `"none"`, against 0 of 25 with the setting
   left out (20%, 95% interval 7% to 41%; 0 of 25 is 0% to 14%; Fisher's exact test, two-sided,
   p = 0.05). We added the 20 further runs because the first 5 showed 2 wrong answers; on those
   20 alone it was 3 against 0 (p = 0.23). The first p-value allows neither for the runs
   added after looking nor for this being the one prompt of 8 that differed, so the 20 alone
   are the fairer test, and they do not show a difference. Each of the 5 left one item out of
   a list of five. The checked fields of each answer were compared with the values we had
   saved for its prompt; free-text fields were not checked.
   On the other 7 prompts `"none"` gave no wrong answer in 35 runs. The runs with `"none"` also
   set `temperature` 0.7, so this count does not separate the two settings, and 20 of each 25
   runs are among the requests this page does not count.
5. **`reasoning_effort: "minimal"`.** 1 request that set it, with no tools, returned HTTP 400:
   *"Unsupported value: 'reasoning_effort' does not support 'minimal' with this model.
   Supported values are: 'none', 'low', 'medium', 'high', and 'xhigh'."*
6. **`temperature` and `top_p`.** If a request to `gpt-6-luna` on Chat Completions sends one of
   them and no `reasoning_effort`, look for a 400. On 26 December 2026 we sent 6 such requests,
   with one setting in each. `temperature` 0, 0.1, 0.3 and 0.7 returned HTTP 400 (1 request
   each). The message for 0 was *"Unsupported value: 'temperature' does not support 0 with this
   model. Only the default (1) value is supported."*; for the other three it is the same with
   their own value. `temperature` 1 returned 200 (1 request). `top_p` 0.1 returned HTTP 400
   (1 request): *"With this reasoning effort, omit the listed fields to keep the model's defaults
   or use {"top_p": 1}. An explicit 'top_p' of 1 can differ from the model default."* So each of
   the 5 refusals rests on one request. Two other ways returned 200 on 29 November 2026,
   on other prompts: a request with neither setting and no `reasoning_effort` (41 of 41), and one with `temperature`
   0.7 and `reasoning_effort: "none"` (40 of 40). The second is a change of its own: see item 4.
   This page counts no request with `top_p` 1, and none with `top_p` and `"none"`.

**To see which ids your own repository names:** `pip install modelpin`, then
`modelpin watch --scan`. It uses the same detector without this page's path and line rules, so
an id in a test, a mapping or an Azure name counts like a live default. It checks them against
a registry shipped inside the release (no network call, no API key) and prints each id with
its status and, where there is one, its shutdown date, the replacement the vendor names and
the page it was read from. It prints no file or line. It exits 1 when one of them is inside
its notice window or already retired, 3 when it finds an id the registry does not know, and 4
when it finds none. For a weekly job, list the ids your code sends in `modelpin.yaml` and run
`modelpin watch`. The registry is only as current as the release you installed.

---

## What we ran, so you can check it

The script, the tables and the request records named here are in
[`data/shutdown-census-2026-12-25/`](data/shutdown-census-2026-12-25/). What is left out is said
where it comes up. [`METHODS.md`](data/shutdown-census-2026-12-25/METHODS.md) in that folder has
the long version.

### The census

- **Tool:** the detector and the registry of **Modelpin 0.5.9**, driven by
  [`census.py`](data/shutdown-census-2026-12-25/census.py). The detector decides what a match
  is. The registry decides which ids carry the 14 January date.
- **Date:** 25 December 2026. The searches ran from 07:48 to 07:53 UTC.
- **The five queries,** GitHub repository search, sorted by stars
  ([`population_queries.json`](data/shutdown-census-2026-12-25/population_queries.json)):
  `topic:<T> pushed:>2026-11-25 fork:false archived:false stars:>=20`, with `<T>` one of
  `openai`, `llm`, `chatgpt`, `langchain`, `ai-agents`.
- **Population:** the union of the five result lists is 3,514 repositories. 1,178 of them are
  over 60,000 KB and were dropped. The 800 most-starred of the rest were read. 800 read, 0
  failed.
- **Path rules:** a file is "source" when its path matches none of five classes, tried in this
  order: vendored, test, example, docs, data. The folder and file-name lists are in
  `METHODS.md` section 4 and at the top of `census.py`. They were fixed after a pilot of 25
  repositories, before the other 775 were read.
- **Strict rules:** the four line rules in `METHODS.md` section 4.3.
- **Seeds:** `random.Random(20261225)` for the 40 lines, `random.Random(20261226)` for the 60
  repositories.
- **Registry date:** in the registry shipped with Modelpin 0.5.9 (`data/models.json` at tag
  `v0.5.9`; the entries the nine names resolve to are copied in
  [`registry_rows_v0.5.9.json`](data/shutdown-census-2026-12-25/registry_rows_v0.5.9.json))
  all nine names carry `fetched_at` 2026-12-03. Shutdown dates read on OpenAI's deprecations
  page on 25 December 2026.
- **No model was called to find the matches.** The census reads files and matches strings. An AI
  model labelled the 40 lines and the 60 repositories, as said above; no other judge was used.
  This page does not name that model, so the labelling cannot be repeated exactly. Suite hash,
  run count and thresholds, which our other Reports carry, do not apply here: nothing was
  replayed.

### The requests of 29 November 2026

- **Models:** `gpt-6-luna`; `gpt-4o` as the control, served as `gpt-4o-2024-08-06`.
- **Endpoint:** `https://api.openai.com/v1/chat/completions`, plain HTTPS requests with our
  own key.
- **Date:** 29 November 2026. The result files carry no timestamp; the date is the one in the
  run notes that were saved with them.

`[M]` The 88 requests of that day to `gpt-6-luna` that this page counts, with their file under
`probes/`:

| Request body, besides model and messages | Requests | Answer | File |
|---|---|---|---|
| one function tool, `max_completion_tokens` | 1 | 400, the function-tools message | `probe_gpt6.json` |
| the same, with `reasoning_effort: "none"` | 1 | 200, finish reason `tool_calls` | `probe_gpt6.json` |
| one function tool, `tool_choice: "auto"`, `max_completion_tokens`, `reasoning_effort: "low"` | 1 | 400, the function-tools message | `probe2.json` |
| the same, with `reasoning_effort: "medium"` | 1 | 400, the function-tools message | `probe2.json` |
| no tools, `max_completion_tokens`, `reasoning_effort: "minimal"` | 1 | 400, unsupported value | `probe_gpt6.json` |
| `max_tokens` 16384 | 1 | 400, the `max_tokens` message | `probe_max_tokens.json` |
| `max_tokens` 2000, `temperature` 0.1, `top_p` 0.1 | 1 | 400, the `max_tokens` message | `probe5.json` |
| `max_completion_tokens` 16384 | 1 | 200 | `probe_max_tokens.json` |
| 8 prompts, 5 runs each: `max_completion_tokens` 16384 | 40 | 200, 40 of 40 | `chat_runs_120.tsv` |
| the same 8 prompts, 5 runs each: `max_completion_tokens` 16384, `temperature` 0.7, `reasoning_effort: "none"` | 40 | 200, 40 of 40 | `chat_runs_120.tsv` |

And to `gpt-4o`: `max_tokens` 16384 (1 request, 200, `probe_max_tokens.json`), and the same 8
prompts, 5 runs each, with `max_tokens` 16384 and `temperature` 0.7 (40 requests, 200 on 40 of
40, `chat_runs_120.tsv`).

The 8 prompts were rendered by the code of one open-source data-integration project; 2 use a
request from that project's own test classes and 6 use text we wrote. This folder leaves out
the prompts and the answers; both are in the comparison we posted on that project's public issue
tracker on 29 November 2026. `chat_runs_120.tsv` holds one row per answer with the keys of the
request body, the model that served it, the finish reason and the reasoning tokens. 4 of the 8
prompts also send `response_format`. The script that sent them stops at the first answer that
is not HTTP 200 and writes its file only at the end, so its 120 rows are 120 answers with
status 200. Two of the result files also hold rows for other models; this page quotes none of
them. `METHODS.md` section 8 lists the small edits made to the probe files before publishing.

`[M]` Not counted on this page, all to `gpt-6-luna` on the same day:

- 40 replays recorded for this repository's own check, in
  `.modelpin/baseline-modelpin-dogfood.json` at the repository root, as it is at tag `v0.5.9`.
  In 15 of them the model called a tool, each sent with `reasoning_effort: "none"`.
- 40 replays in the run of that check on GitHub Actions, run 46219983485, at 03:21 UTC
  (8 scenarios, 5 runs each).
- 82 in that comparison: 40 answers collected by `modelpin check`, 40 further runs of one
  prompt (20 with no `reasoning_effort` and 20 with `"none"`), and 2 requests through a Java
  client.
- `[A]` 34 that two earlier comments of ours on that tracker report. No record of them is in
  this repository; the comments' own words are all we have for them.

This list is what we found on 26 December 2026, not a log of that day: there may be others.

### The requests of 26 December 2026

- **Model and endpoint:** `gpt-6-luna` on `https://api.openai.com/v1/chat/completions`, plain
  HTTPS requests with our own key.
- **Date:** 26 December 2026, all six at 07:45 UTC. Each row of the file has its time.
- **Body:** the message "Reply with the word ok.", `max_completion_tokens` 64, no
  `reasoning_effort`, and one sampling setting.

`[M]` The six requests, with their answers in `probes/probe_sampling.json`:

| Sampling setting | Requests | Answer |
|---|---|---|
| `temperature` 0 | 1 | 400, unsupported value |
| `temperature` 0.1 | 1 | 400, unsupported value |
| `temperature` 0.3 | 1 | 400, unsupported value |
| `temperature` 0.7 | 1 | 400, unsupported value |
| `temperature` 1 | 1 | 200 |
| `top_p` 0.1 | 1 | 400, unsupported parameter |

`[M]` Not counted on this page, to `gpt-6-luna` on the same day: at least 59. Of these, 4 were
sent in the same run for another question; one of the 4 sent `temperature` 0.1 with no
`reasoning_effort`, on another prompt, and got the same 400 as in the table. 52 are replays in two
runs of `modelpin check` from `gpt-4o` on this repository's example scenarios: 48 in one run (8
scenarios, 6 runs each) and 4 in a trial just before it (2 scenarios, 2 runs each). The run of 48
reported no change on the 8 scenarios. A run of that size can miss a change that shows only in
some answers, and this page draws nothing from it. The trial was too small to report a change.
Those scenarios set `temperature` 0; Modelpin's code leaves that out for this model, and the run
records do not hold the request bodies, so that is read from the code. 3 got HTTP 429 because our
own project had reached its spending limit, and measured nothing. A replay that calls tools sends
more than one request, so the true number is higher. None of the answers on record contradicts one
on this page. There may be others.

---

## What this does not show

### About the census

- **Naming is not calling.** The census counts a string in a file. 23 of the 40 sampled lines
  were not a call at all, and 4 set an id the code sends.
- **No breakage was measured in anyone's repository.** We ran nobody's code and sent no request
  on anybody's behalf. Nothing here says that any repository, or any share of them, stops
  working on 14 January 2027. One of the 40 sampled lines sets a default that the same code
  rewrites to another id before the request is made.
- **One day, one commit.** Each repository was read once, at its default branch, on
  25 December 2026. Some will have changed their model since.
- **The size limit, and what it removed.** The size limit removed 777 of the 1,577 repositories
  with 1,110 stars or more. That is 49% of the repositories that could have been in the 800,
  and it takes out the largest projects. Inside the 800, the share that names an id rises with
  size: 17.0%, 20.5%, 35.0% and 38.5% by size quartile, smallest first. So the limit probably
  lowers the 28% `[A]`; reading a sample of the 777 would settle it.
- **Not "LLM repositories".** The 800 are the most-starred end of five self-assigned topics.
  All 800 were counted, so the 28% has no sampling error for these 800, and it is not an
  estimate for any other set of repositories.
- **OpenAI's own SDKs are counted.** 3 of the 222 repositories belong to OpenAI, and one of
  them holds 645 of the 3,213 matching lines.
- **One reading of the 40 lines, by an AI model,** one pass. A claims review, also by an AI
  model, then read the same 40 with the labels in view and corrected one: a line first
  labelled A became C, because the code rewrites that id to another one before the request.
  That is why the count is 4 and not 5. The second reading was not a blind one. No person has
  re-read the labels.
- **The check of 60 was read by an AI model** in three batches, has not been checked against
  the code, and covers the 210 strict repositories only. Its own limits are listed under it.
- **What the detector does not read can only push the count down:** notebooks, shell scripts,
  Dockerfiles, `.env` files, several languages, files over 5 MB, and ids written as
  `openai/<id>`. It also misreads: the check of 60 found a pattern for a speech model counted
  as `gpt-4o`, and two documentation-comment lines counted as code. Neither changes the count
  of repositories.
- **Azure is not covered.** The dates are OpenAI's, for OpenAI's API. An Azure deployment
  named `gpt-4o` looks the same to the detector unless the line says so; the strict rules drop
  the lines that do.

### About the requests

- **Each answer about `temperature` and `top_p` alone rests on one request.** The six of
  26 December 2026 were sent in one minute, with one short prompt. They cover five values of
  `temperature` and one of `top_p`; this page does not say what another value gets. None of the
  six went to one of the nine old ids. On 29 November 2026 `gpt-4o` took `temperature` 0.7 in 40
  of 40 requests, on other prompts. This page counts 40 requests to `gpt-6-luna` with
  `temperature` 0.7 that returned 200, and every one of them also set
  `reasoning_effort: "none"`. The only request of 29 November counted here that sent
  `temperature` with no `reasoning_effort` also carried `max_tokens` and was refused for that,
  which says nothing about `temperature`.
- **The requests of 29 November are 27 days old, and few.** On this page each 400 of that day
  rests on 1 or 2 requests. OpenAI can change what its API accepts on any day. We did not send
  them again for this page.
- **The tools finding has no same-day control.** We hold no record of a tools request to any of
  the nine old ids that day. This page counts none to `/v1/responses` on `gpt-6-luna`, and none
  with `"high"` or `"xhigh"`.
- **Accepted is not the same as unchanged.** A 200 says the request was accepted. It does not
  say the answer is the one your application expects. This page compares answers in one place
  only, item 4 of the checklist, and there on 8 prompts rendered by one project's code. We
  wrote the request text in 6 of the 8, including the one that gave wrong answers.
- **One endpoint, one key.** Chat Completions on OpenAI's API. Not Azure, not a proxy, not
  streaming, not a fine-tuned model.

---

## Reproduce it

**Check the counts on this page, with no network and no API key.** From the repository root:

```bash
python docs/reports/data/verify_shutdown_census_report.py
```

It recounts the tables, recomputes every interval, compares the figures it recounts with the
sentences that quote them, and exits non-zero on a mismatch. The recount adds up our own rows.
No repository is named, so you cannot check from these files whether a row or a label is right.
Some figures on this page cannot be recounted from the public tables, because the files they
need would identify repositories, hold other people's text or are not in this repository:

- the floor of 1,110 stars, and the 2 h 41 min below;
- the token limit 16384 and the `temperature` 0.7 of the 120 requests;
- the 2 notices we filed ourselves, and the one A that rests on an `openai/<id>` spelling;
- the 8 A (3 and 5) in two batches where the user has to bring OpenAI first, and the one of
  them whose default provider was not read;
- the 27 A of the second draw;
- the 5 of 25, 0 of 25 and 35 runs in item 4 of the checklist, the 20 further runs, and what
  the 5 wrong answers left out;
- the 40 replays of the run on GitHub Actions, and the 82 and the 34, that this page does not
  count;
- the 4, the 52 and the 3 requests of 26 December that this page does not count, and what the run
  of 48 reported.

They are in `totals.json`, next to the file counts that `METHODS.md` quotes. For these the
script checks only that the page quotes them as that file gives them; from the counts in item 4
it works out the intervals and the p-values again.

**Run the census again.** It needs Python 3.11 or newer, the `gh` CLI signed in to any GitHub
account (read-only calls), and two empty folders of your own. Our run took 2 h 41 min from the
first repository to the last.

```bash
pip install "modelpin==0.5.9"
cd docs/reports/data/shutdown-census-2026-12-25
python -I census.py selftest --scratch <scratch>
python -I census.py --dir <work> population
python -I census.py --dir <work> population-cut
python -I census.py --dir <work> scan --scratch <scratch>
python -I census.py --dir <work> aggregate
python -I census.py --dir <work> handcheck-draw
python -I census.py --dir <work> summary
```

Your counts will be near ours and not equal to them: stars and pushes move, so the search
returns a different 800, and each repository is read at a newer commit. The repository list of
our run is not published. `handcheck-draw` draws 40 lines with the seed above and shows each
with its context for you to label.

**Send the requests again,** with your own key, from a folder of your own (three of the
scripts write their result file into the current folder). `<repo>` is the path of your
checkout:

```bash
pip install httpx truststore certifi
python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/probe_max_tokens.py out.json
python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/probe_gpt6.py
python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/probe2.py
python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/probe5.py
python <repo>/docs/reports/data/shutdown-census-2026-12-25/probes/probe_sampling.py sampling.json
```

They read `OPENAI_API_KEY` from your environment and send 3, 17, 12, 1 and 6 small requests.
`probe_gpt6.py` and `probe2.py` also send requests to models this page does not discuss.
`probe_sampling.py` sends the six bodies of 26 December. We wrote it for this folder and have not
run it with a key. It checks the server's certificate against certifi's public list, so it stops
behind a proxy that signs traffic itself.

---

*Modelpin is a model-migration check. `modelpin watch` tells you which of the model ids you
name have a shutdown date, from a sourced registry shipped inside each release.
`modelpin check` replays your application's own scenarios on a model you choose and reports
whether its behavior changed. The detector, the registry, this census script and every table
above are in the open repository, under Apache-2.0. Modelpin. Pin the behavior, not the model.*
