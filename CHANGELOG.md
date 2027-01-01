# Changelog

All notable changes to Modelpin are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **The source scan now knows every speech, transcription, realtime and audio id the registry
  holds.** `modelpin scan`, `modelpin watch --scan` and `modelpin init` missed 19 of the 32 in
  0.5.10, among them `tts-1`, `tts-1-hd`, `whisper-1` and every id that starts `gpt-realtime` or
  `gpt-audio`. In an app that called only `tts-1`, `modelpin init` wrote a placeholder model and
  `modelpin watch` then exited 0. Now `init` puts `tts-1` in `modelpin.yaml` and prints its
  shutdown date, and `watch` exits 1. `init` does not change a `modelpin.yaml` you already have:
  if an earlier release wrote a placeholder in yours, set `models:` yourself or run
  `modelpin watch --scan`. `tts-1`, `tts-1-hd` and `whisper-1` count only right after an opening
  quote or backtick, after a `model` key, `--model` or `--to`, or at the start of a `- ` list
  item.

### Changed

- **`modelpin init` picks a chat model over an audio id the registry holds**, however often each
  is named, because `baseline` and `check` replay chat. It weighs only ids whose name shows they
  are OpenAI's, Anthropic's or Google's. If your chat model is another kind
  (`llama-3.3-70b-versatile`, `openai/gpt-4o`), it can still pick the audio id, so check
  `models:`. It writes one id there. List the others below it, or run `modelpin watch --scan`.

## [0.5.10] - 2027-01-01

### Added

- **A weekly `modelpin watch` job in two files, with no API key.** The README has a new section,
  "Watch retirement dates every week", and `examples/weekly-watch/` holds the `modelpin.yaml`
  and the workflow to copy. The job fails when a listed model id is deprecated, within 90 days
  of its shutdown date, retired, or unknown to the registry. This repository runs the same job
  on the example list (`.github/workflows/model-watch.yml`). This entry changes none of the
  package's code.

### Changed

- **`modelpin watch` knows 26 more OpenAI ids with shutdown dates, read on 25 Dec 2026 from the
  upcoming table on OpenAI's deprecations page.** Text-to-speech on 6 Jan 2027 (`tts-1`,
  `tts-1-hd`, `gpt-4o-mini-tts`); realtime and audio on 20 Jan (`gpt-realtime`,
  `gpt-realtime-mini`, `gpt-audio`, `gpt-audio-mini`, `gpt-4o-realtime`, `gpt-4o-mini-realtime`,
  `gpt-4o-audio`, `gpt-4o-mini-audio`), with one transcription snapshot
  (`gpt-4o-mini-transcribe-2025-03-20`); transcription on 26 Feb (`whisper-1`,
  `gpt-4o-transcribe`, `gpt-4o-mini-transcribe`, `gpt-4o-transcribe-diarize`); `gpt-5.3-codex` on
  1 Apr; `gpt-realtime-2` and `gpt-live-1` on 1 Jun; and the 7 dated snapshots the page lists
  beside them. Each used to be reported as unknown (exit 3); `modelpin watch` now exits 1 for it.
  It looks an id up when it is listed in `modelpin.yaml`. The source scan (`modelpin scan`,
  `watch --scan` and `modelpin init`) finds 13 of the 26 and not the other 13, which do not start
  with `gpt-` and a digit: `tts-1`, `tts-1-hd`, `whisper-1`, `gpt-live-1`, and the ids that start
  `gpt-realtime` or `gpt-audio`. List those by hand. In an app that calls only ids from those 13,
  `modelpin init` writes a placeholder model, and `modelpin watch` then answers for the
  placeholder and its judge model, not for your ids: with the OpenAI placeholder it exits 0.
  `modelpin init` puts only one id under `models:` in `modelpin.yaml`, so list the others you use
  too. `modelpin watch --scan` finds those the scan matches, not the 13 above.
- All of them but `gpt-5.3-codex` are marked as audio models, so `modelpin watch` prints the date
  and the replacement OpenAI names and suggests no check. For `gpt-5.3-codex` it does suggest
  one. That check needs a baseline of the id, which `modelpin baseline` records over Chat
  Completions, the only OpenAI endpoint Modelpin uses, and we have not tested that OpenAI serves
  this id there. For the text-to-speech ids, OpenAI says the replacement cannot run on
  `/v1/audio/speech`; `modelpin watch` prints that note. The registry also gains, as active, the
  six replacements the page names for these 26 ids that had no entry (`gpt-realtime-2.1-mini`,
  `gpt-realtime-2.1`, `gpt-audio-1.5`, `gpt-live-transcribe`, `gpt-transcribe`, `gpt-live-1.1`).
  The other two it names for them are `gpt-4o-mini-transcribe-2025-12-15`, one of the 26 ids
  above, and `gpt-6.2-sol`, already in the registry. Where the page names two for one id,
  `replacement_id` carries the first. The registry has 138 entries: the 112 it had, 20 for these
  26 ids (six are aliases), and the six replacements. No existing entry's status, dates or
  replacement changed; the note on `gpt-6.2-sol`, which said `gpt-5.3-codex` was not in the
  registry, now says it has its own entry. The registry's scope note now says which of these ids
  are carried, and that the same has not yet been done for Google's tables.

### Fixed

- **The retirement note `modelpin init` prints no longer tells you to record a baseline for an
  audio or image model.** When the model it configured was retiring, the note said "Record its
  baseline before then: after that date nobody can", while `modelpin watch` said no check is
  suggested for the same id. For a model that is not chat the note now gives the date and, where
  the registry carries one, the replacement, and says no baseline or check is suggested for it.
  When `init` writes `modelpin.yaml` itself for such a model, the "Next" list is now two steps:
  `modelpin watch`, and one sentence for an app that also calls a chat model (put that id first
  under `models:`, and its vendor first under `providers:` if that differs; add scenarios; then
  run `modelpin baseline` and `modelpin check`). It used to ask for scenarios and an API key, say
  when the provider's SDK was not installed, and list `baseline` and `check`. Two cases are
  unchanged: if `modelpin.yaml` already exists, `init` does not look at its models and can still
  list both steps, and a second `init` in the same folder still says `modelpin baseline` replays
  your scenarios. `init` still writes the audio or image id into `modelpin.yaml`, where `modelpin
  watch` reads it, and the comment above it there still mentions `baseline`. `init`'s exit code
  and the file it writes are unchanged.
- The comment in `examples/github-workflow.yml` said Modelpin does not watch provider
  deprecation pages. It now says what `modelpin watch` does: it reads retirement dates from the
  registry shipped in each release, and nothing polls the vendors.
- **`modelpin watch` and `modelpin init` no longer say that an id past its listed shutdown date
  "no longer answers", and the note `init` prints no longer says it "was shut down".** A vendor
  can re-route such an id to a newer model. For `gemini-2.5-pro`, `gemini-2.5-flash` and
  `gemini-omni-1.1-flash`, the registry note `modelpin watch` prints quotes Google's page:
  requests go to the replacement it names. In place of the old words, both commands now say the
  id is listed as retired and, for a chat model, that a baseline of the old model can no longer
  be recorded. For those three ids, the baseline statement rests on Google's Gemini API page, not
  on a live call, and it does not cover Vertex AI, whose lifecycle table, last updated on 5 Nov
  2026 when we read it, still listed `gemini-2.5-pro` and `gemini-2.5-flash` among its available
  models, with a retirement date of 20 Oct 2026 that had already passed. `init`'s note also gives
  the listed shutdown date. The "can't be pinned" line in `check` and `report` still says such an
  id "was shut down on" its listed date. For a chat model past its date, what `watch` and `init`
  tell you to do next is unchanged; for an audio or image model, `init`'s steps change as the
  first entry under Fixed says. This change does not touch the exit codes (MP-485). The next
  entry covers the date itself.
- **On a chat model's listed shutdown date, `modelpin init` now gives the same advice as
  `modelpin watch`.** With the clock set to 14 Jan 2027, `init` on a project that calls `gpt-4o`
  said a baseline "can no longer be recorded", while `watch` said "if it still answers, run
  modelpin baseline --model gpt-4o now". The registry holds a date, not an hour, so on that day
  neither command can know whether the model still answers. `init` now says so: its note says to
  record the baseline now if the model still answers, and its "Next" list adds that if not, you
  point `models:` at the model your app runs now. It says the same for an id listed as retired
  whose shutdown date is still ahead. From the day after the date, both commands say what the
  entry above describes. This change does not touch `watch`'s output or the exit codes
  (MP-488).

## [0.5.9] - 2026-12-24

### Changed

- **Ten registry entries were re-read or added on 22 Dec 2026.** The other entries keep their
  earlier read dates.
  - `gemini-live-2.5-flash-native-audio` retires on 31 Mar 2027, not 13 Dec 2026: Google's
    Vertex AI lifecycle table moved the date. `modelpin watch` reports it as deprecated,
    retiring on that day, where 0.5.8 reports it as retired since 13 Dec; it still exits 1 on
    it. It is an audio model, so no check is suggested for it.
  - Anthropic now names `claude-sonnet-5-6` as the replacement for `claude-sonnet-4-5-20250929`,
    and "claude-opus-5-6 or claude-opus-5-5" for `claude-opus-4-5-20251101`, which retires on
    22 Jan 2027. The registry carries `claude-sonnet-5-6` and `claude-opus-5-6`, the first one
    named, so for these ids and their aliases (`claude-sonnet-4-5`, `claude-opus-4-5`) the
    check `modelpin watch` suggests, and the replacement `modelpin init` names, are now the 5.6
    models. To compare with Claude Opus 5.5 instead, record a baseline
    (`modelpin baseline --model claude-opus-4-5`) and run
    `modelpin check --from claude-opus-4-5 --to claude-opus-5-5`.
  - `gemini-omni-1.1-flash` carries 10 Dec 2026, the date Google's Gemini API page gives, in
    place of 3 Dec. The later date was first seen on 15 Dec in the page's Markdown rendering
    and is now confirmed on the page as a browser shows it. Both dates have passed, so
    `modelpin watch` reports it as retired either way; only the date it prints changes.
  - Google's Gemini API page now says the routing of `gemini-4-argon` requests to
    `gemini-4-carbon` applies to existing projects, and that new projects cannot call
    `gemini-4-argon`. So the note under the 15 Dec re-read below, about baselines
    recorded from that day, applies to existing projects; on a new project,
    Google's page says the id cannot be called at all. The entry's status, date and
    replacement are unchanged; its notes quote the new wording.
  - `modelpin watch` knows three more models, each with no retirement date announced:
    `claude-opus-5-6` and `claude-sonnet-5-6` (Anthropic's page gives each "Not sooner than
    December 21, 2027", a floor, not a date) and `gemini-helium`. Vertex AI lists
    `gemini-helium` among its models available for shorter periods, where it says a retirement
    date, once posted, gives at least 45 days to migrate; its Vertex AI model page says it is
    available to verified enterprise customers in select regions. Each used to be reported as
    unknown.
  - The notes on `claude-opus-5-5` and `claude-sonnet-5-5` now say what changed: Anthropic's
    page names `claude-opus-5-6` ahead of the first for Claude Opus 4.5, and
    `claude-sonnet-5-6` instead of the second for Claude Sonnet 4.5. Their status is unchanged.
- **Ten registry entries were re-read or added on 15 Dec 2026.** The other entries keep their
  earlier read dates.
  - OpenAI moved `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3` and `o3-pro` (and the
    dated snapshots behind them) to its past deprecations, with the same 11 Dec 2026 shutdown.
    Their entries now say retired. The replacements are unchanged. `modelpin watch` already
    reported them as retired from 11 Dec, so their status and exit code there are unchanged.
  - `gemini-4-argon` no longer carries a date. The Gemini API's 15 Dec 2026 date has come:
    Google's Gemini API deprecations page says that from that day the Gemini API routes
    requests for the id to `gemini-4-carbon`. The Vertex AI page still lists the id as
    available, retiring "October 13, 2027 or later", a floor, not a date. The entry stays
    deprecated, with `gemini-4-carbon` as the replacement, and quotes the 15 Dec date in its
    notes. So `modelpin watch` reports it as deprecated with no date, where 0.5.8 reports it
    as retired from 15 Dec; it still exits 1 on it.
  - On the Gemini API, Modelpin's default Google path, a baseline recorded on `gemini-4-argon`
    from 15 Dec holds `gemini-4-carbon`'s answers, if Google routes as it says. The check
    `modelpin watch` suggests for the id would then compare `gemini-4-carbon` with itself, and
    cannot show what changed on 15 Dec. A baseline recorded before that day holds
    `gemini-4-argon`'s own answers; so may one recorded on Vertex AI, which still lists the id.
  - `modelpin watch` knows two more models: `gemini-nano-banana-3` and `gemini-nano-banana-2.1`.
    Both are image models with no retirement date announced. Each used to be reported as
    unknown.
- **The Homepage link on PyPI now points at https://modelpin.app/**, the project's site. It
  pointed at the GitHub repository, which stays the Repository link.

### Fixed

- **Pinning the GitHub Action now pins the Modelpin version it runs.** The Action's
  `modelpin-spec` input defaulted to `modelpin[providers]` with no version, so a workflow that
  referenced the Action by tag or commit still installed whatever Modelpin was newest on PyPI:
  `uses: samarthputhraya/modelpin@v0.5.3` installed 0.5.5, the newest on PyPI on 23 November
  2026. With no `modelpin-spec`, the Action now installs the version in its own
  `pyproject.toml`. `@v1` still gets each new release when `v1` moves. If pip cannot install that
  version from PyPI (for example, a release tagged before its upload is approved), the Action
  installs its own copy of that version and prints a warning. Modelpin's dependencies, including
  the provider SDKs, are still not pinned. A `modelpin-spec` you set is used exactly as before.
  This only applies to Action refs that include this fix: older tags such as `v0.5.3` keep
  installing the newest Modelpin unless you set `modelpin-spec`.
- **Quoted model output keeps more ordinary words that key redaction used to cut.** The key
  scrubber that runs over the example runs quoted in the console, the PR comment and the
  reports redacted any `sk-` with four or more characters after it, and any word after
  `Bearer`. So an answer saying "risk-free" or "the bearer of the invoice" was quoted as
  "ri[redacted]" and "the [redacted] the invoice". In quoted runs, two forms now read as
  words: a word of four or more letters ending in `sk`, then a hyphen, a common word from a
  fixed list, and any further hyphen-joined words, each lowercase or with only its first
  letter capitalised ("risk-free", "desk-side", "task-based"; a further word that ends in `sk`
  before another hyphen has to meet the same rule), and `Bearer` before a common word from a
  fixed list ("of", "token", "bonds"). The first form counts only at the start of the text or
  after a space or common ASCII punctuation, so "risk-free" in curly quotes or after an em dash
  is still cut. Every other key-shaped string the scrubber recognised
  before is still redacted, including a short or lowercase one such as `sk-1234` or
  `Bearer changeme`, one right after an escape sequence, and one glued after one of those
  words. A key with no recognisable prefix, such as a bare hex key, is still not recognised.
  One new gap: a key that itself has one of those forms, letters only, right after a word
  (`sk-free-pass` in `thesk-free-pass`), is quoted as written. Provider error messages keep the
  strict rule. The key warning from `baseline` and `check` is unchanged, so it still names a run
  that says "risk-free", and that gap too.

### Security

- **Unless you pass `--scenarios-dir`, `modelpin draft` no longer writes outside the working
  directory, not even through a link**
  ([GHSA-fxhr-3rf8-p387](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-fxhr-3rf8-p387)).
  - **Who was exposed:** someone who ran `modelpin draft` from 0.4.1 to 0.5.8 in a repository
    another person prepared. `check`, `baseline`, `watch` and the GitHub Action never call
    `draft`.
  - **The defect:** the drafts could land outside the repository. A symlink in
    `scenarios/.drafts/` under the name a draft would get, pointing at a file that did not
    exist yet, sent that draft to the link's target, whatever its file name, in any existing
    folder you can write to (measured on Linux; macOS runs the same code). A symlink to an
    existing file was skipped. A `.drafts/` or `scenarios/` folder, or any folder on the
    path to it, that was a symlink or a Windows junction sent every draft into the folder it
    points to. So did a `scenarios_dir` in the repository's `modelpin.yaml` that points outside
    it, such as `../elsewhere`. A draft is Modelpin's scenario JSON: the system prompt and tool
    names found in the file you named, text the model wrote (tool definitions, a user message,
    tool results, notes), and the path of that file as you typed it. `draft` created new files,
    and the folders to hold them. It never overwrote an existing file.
  - **The fix:** drafts are now written the way store files have been written since 0.5.8
    (GHSA-xvfp-hxfp-mfg7), never through a link under the draft's own name, and a file name
    that a symlink or a Windows junction holds is never picked. A linked folder on the way to
    `.drafts/`, or a `scenarios_dir` from `modelpin.yaml` that resolves outside the working
    directory, is refused before the model call, with exit 4. `--scenarios-dir` can still name
    a folder outside the working directory. Given as a relative path, a link on the way to it
    is refused. The link check does not cover every absolute path: if you pass
    `--scenarios-dir` an absolute path, a link at that folder, at the `.drafts/` folder inside
    it, or on the way to them may be followed.

## [0.5.8] - 2026-12-05

### Changed

- **The argument check's published false-positive price is re-measured under the current
  engine.** `docs/fp-measurement.md` quoted the offline pricing of 2026-08-25, which predates
  the 2026-09-16 change to how `--match subset` is scored and was never re-run. Re-run offline
  with the same command (same-model resampling, the argument check alone), the worst of its 48
  cells is 6.89% of scored trials (was 4.18%), 33 cells are non-zero (was 26), and the worst
  under `strict`, the default, is 4.02%. The worst cell fired less often than before (50 of
  3,000 replicates, was 66) but on fewer scored trials (726, was 1,580). This entry changes no
  code: the check is still advisory, and can mark a scenario as a minor change but never fails
  a build on its own. The new artifact is `examples/calibration/results/arg-gate-price.json`;
  the 2026-08-25 one is beside it, dated.
- **`modelpin watch` knows six more models.** Claude 3.7 Sonnet
  (`claude-3-7-sonnet-20250219`), Claude 3.5 Haiku (`claude-3-5-haiku-20241022`) and Claude 3
  Haiku (`claude-3-haiku-20240307`), all retired, and Gemini 4 Neon, Carbon and Argon
  (`gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon`). Neon and Carbon are active; Argon
  is deprecated (see below). Each used to be reported as unknown. So did `gpt-image-2-2026-04-21`, the dated snapshot that OpenAI's
  deprecations page lists beside `gpt-image-2`. It is now an alias of `gpt-image-2`, with the
  same 10 Feb 2027 shutdown.
- **The registry was re-read on 27 Nov 2026.** For 60 entries, the retirement date, the notice
  date where the page states one, and the replacement are unchanged on the OpenAI, Anthropic
  and Vertex AI pages. `gemini-3.7-flash` now names the Vertex AI page its retirement date
  comes from.
- **The registry was re-read on 3 Dec 2026.** OpenAI now names `gpt-6.2-sol` as the replacement
  for `gpt-5`, `o3` and `gpt-5.1` (and, with `reasoning.mode: pro` in the Responses API, for
  `gpt-5-pro` and `o3-pro`); `gpt-6.2-sol` is now in the registry. `claude-sonnet-4-5-20250929`
  is listed as retired (30 Nov 2026). `gemini-4-argon` is deprecated on the Gemini API: from
  15 Dec 2026 Google routes its requests to `gemini-4-carbon`; Vertex AI announces no retirement
  date. The registry's other Gemini API entries were not re-read.
- **The report now says when the semantic judge gave no clear verdict.** The judge reads a reply
  with no verdict as "same meaning", so a judge outage cannot fail every build. That covers an
  empty or filtered reply, a refusal, unreadable text, or a reply whose verdicts contradict
  each other and end on "same". That rule is unchanged, and so are the verdicts and exit codes.
  The PR comment no longer prints "looks safe to adopt" over such a run. The migration report
  now names the scenarios and counts the judge's unclear replies on every run, and says the
  new model is not cleared on meaning there. The PR comment, the console and the published
  Report do the same on a run where no scenario regressed, changed or went unmeasured.
- **`modelpin watch` shell-quotes the model id and the provider in its suggested command**
  when they have characters a shell would read. Real names print unchanged.
- **`modelpin check` names baselined scenarios that are missing from the run.** A scenario
  that is in the baseline but not in this run's scenarios, because its file was deleted or
  moved out of the scenarios directory or its id changed, was never checked, and nothing said
  so. The console names those scenarios. On a run where nothing changed, the PR comment also
  names them and withholds "looks safe to adopt"; on a run with a regression, a minor change
  or an unmeasured scenario it does not name them yet. The exit code is unchanged.
- **`runs` has a ceiling of 100**, in `modelpin.yaml` and on `--runs`. Every run is a paid
  call on your key; a larger value is refused at once, before anything is planned.
- **`modelpin watch` says where the 14 January 2027 date for the undated `gpt-4o`, `gpt-4o-mini`,
  `gpt-4.1` and `gpt-4.1-mini` comes from.** OpenAI's deprecations page gives that date only for
  their dated snapshots, and the registry had applied it to the undated ids too. The note on each
  now quotes the `shutdown_date` OpenAI's Models API returned for the undated id itself on
  29 November 2026: 14 January 2027 for all four. The dates are unchanged.
- **The Action's PR comment:**
  - It updates only the bot's own comment for the same job (from, to, working directory), so
    two jobs on one pull request keep two comments. A comment from an earlier version is
    reused once.
  - A report too long for a comment is cut to fit and says so.
  - A post GitHub rejects replaces the earlier report with a notice, instead of leaving it in
    place.
  - The comment names the commit it ran on.
- **Exit 1 with no report:** when `mp check` exits 1 without writing a report, the Action now
  says no verdict is shown and points to the log, instead of announcing a behavioral regression.
  The exit code is passed on unchanged.
- **Workflow commands:** they are turned off while `mp` runs, so text in Modelpin's output
  cannot add annotations or masks to the job log.
- **`working-directory`:** a value with a line break stops the run with exit 4.

### Fixed

- **`modelpin watch --registry` refuses a file it would misread, instead of clearing a model.**
  A key the registry does not have was dropped, so an entry with `retire_at` (for
  `retired_at`) loaded with no shutdown date and `watch` exited 0 where the right spelling
  exits 1. A file of a newer `schema` loaded as if it were this version's, and `--json`
  reported this version's schema number. And when an earlier entry's alias was a later
  entry's id, the lookup stopped at the alias and never read the later entry's dates. Each is
  now a registry error (exit 4) that names the key (and, when one is close, the spelling it
  may have meant), the schema, or the name claimed twice. Also refused now: any other key an
  entry does not have, including a comment key such as `_comment` (free text belongs in
  `notes`), a `schema` that is not an integer (`"2"`, `2.0`) or is spelt `Schema`, and an id
  or alias listed by two entries in either order. A lookup also prefers an exact id to an
  alias. The shipped registry is unchanged and passes every check; a file without `schema`,
  or with a lower number, still loads.
- **Two model ids that share a baseline file can no longer overwrite or stand in for each
  other.** A baseline's file name replaces characters such as `/` with `_`, and Windows and
  macOS ignore case in file names by default, so ids like `openai/model` and `openai_model`,
  or `Demo-Model-V1` and `demo-model-v1`, map to one file. Recording the second replaced the
  first's runs, and `modelpin check` from the first then compared against the second model's
  runs, so its verdict was about the wrong pair of models and could be wrong either way: in
  the offline demo it printed "unchanged" and exited 0 where the right answer was a
  regression, and a model checked against itself showed a regression. Checking from an id
  that was never recorded loaded the other model's runs instead of saying there was no
  baseline. Each file records the model id it was recorded under. `modelpin baseline` now
  refuses, before replaying anything, to replace another model's file (exit 4, nothing is
  written), and `modelpin check` refuses to compare against one (exit 3); both say to use
  the id exactly as recorded or another `--store-dir`. This also refuses a baseline file you
  renamed or copied to another id's name: set its `"model_id"` to that id. A file with no
  `"model_id"` is read as before. File names are unchanged.
- **`migration-report.md` names baselined scenarios missing from the run.** When a scenario
  recorded in the baseline was not in the run (its file was deleted or moved out of the
  scenarios directory, or its id changed), the migration report never mentioned it, and on an
  otherwise clean run that a judge checked it said switching "looks safe". It now lists them
  under what the check did not cover, and unless another scenario regressed it says the new
  model is not cleared yet. The pull-request comment still names them only on a run where
  nothing changed, under a header that can read "no behavioral change"; that is not fixed
  here.
- **A change exactly at a check's minimum size counts, as documented.** The refusal, judge,
  tool-call and argument checks each require a minimum size of change (for example 0.5 for the
  judge), and meeting it exactly counts. But each size is computed from rates in floating
  point, so an exact one could read just under it: at 10 runs a side, the judge seeing a difference on
  7 runs against 2 is a rise of `0.7 - 0.2 = 0.49999999999999994`, and a change with an
  exact p-value of 0.035 was reported as unchanged, exit 0. Refusals rising from 5 to 22 of
  50 read as 0.33999999999999997 against 0.34. The comparison now allows for that rounding.
  Nothing changes at 8 runs a side or fewer, which includes the default of 5, and every
  committed comparison gives the same result. With more runs, these cases now fail the build
  as documented, so a comparison of a model with itself fails slightly more often: the worst
  case we found, 14 stored runs against 7, fails 2.1% of the time instead of 1.4%. The
  advisory argument check now also flags arguments that no run has in common at 22 or more
  runs a side.
- **`modelpin report` no longer loses the whole run when the semantic judge fails on one
  scenario.** A failed judge call, such as a rate limit that outlasted the provider SDK's
  automatic retries, stopped the command with a traceback and exit 1, and no Report was
  written, so every replay already paid for was lost. That scenario is now skipped, as a
  scenario whose replay fails already was: the console names it, and the Report lists it under
  "Skipped scenarios" and leaves it out of the verdict counts. If no scenario completes, the
  command stops with exit 4 and writes no Report, as it already did when every replay failed.
  `modelpin check` already carried on past a failed judge call.
- **Every draft `modelpin draft` writes has an id of its own.** Two drafts the model gave the
  same id were written as `refund.json` and `refund_2.json` but both kept `"id": "refund"`, so
  moving them into `scenarios/` as `draft` says stopped `modelpin baseline` with "two scenarios
  share the id" (exit 4). A draft could also reuse the id of a scenario already in
  `scenarios/`. The id now carries the same suffix as the file name, and skips ids already in
  `scenarios/` or `.drafts/`, file names already in `scenarios/`, and the file names Modelpin
  reads as something other than a scenario.
- **`modelpin draft` no longer crashes on two reply shapes, after the call was paid for.** A
  reply that gave a tool as just its name, such as `"function": "lookup_order"`, or that gave
  `suggested_must_contain` as a number, stopped the command with a traceback, and nothing was
  written. A tool named that way is now kept in the draft by name only, which `input.tools`
  accepts, when your file contains that name; a note says so and how to add its full
  definition, so the model can send arguments to it. `suggested_must_contain` given as a single
  string is kept as one entry rather than split into letters. A `tools` value that is not a
  list is ignored.
- **`modelpin report` sends the reasoning effort you set, and the Report says what was sent.**
  `reasoning_effort:` in `modelpin.yaml` reached every `baseline` and `check` replay and no
  `report` replay, and the published Report said nothing about it, so a Report on OpenAI
  reasoning models measured each model's default effort while your config named another.
  `report` now reads `reasoning_effort:` and takes `--reasoning-effort`, as `check` does. When
  either model is an OpenAI reasoning model, the Report's settings table states the effort each
  was sent, read from its runs. The reproduce command carries `--reasoning-effort` whenever one
  was set. With an effort other than `none` set, a scenario that sends tools to `gpt-5.6`,
  `gpt-6-sol`, `gpt-6-luna` or `gpt-6.1-terra` is now skipped in a Report, as it is in
  `check`, because OpenAI's Chat Completions API takes tools from them only with reasoning
  off; `report` used to run it at `none`. The Report lists it under its skipped scenarios.
- **The run size `modelpin check` prints before it spends counts only the scenarios it will
  replay.** A scenario whose content changed since its baseline was recorded, or whose
  baseline has no record of which scenario it was made from, is skipped without a call, but
  that line still counted it. With a paid provider and a judge set, and a baseline recorded
  before that record existed, `check` on four scenarios at 5 runs announced "4 scenario(s)
  ... -> 20 replays, >=20 paid calls + up to 180 judge calls" and then made no call at all.
  The line now leaves those scenarios out and says how many it skipped, and they are named
  after the run as before. They are also left out of what `check` says it compared: the
  warning about uneven run counts, the list of scenarios compared under their own `match`
  mode, the coverage and run-count notes in the report, and the migration report's counts,
  which said every recorded run was compared.
- **The exit codes are described as they are.**
  - `action.yml` now lists `4` (Modelpin could not run) and `2` (a usage error) for
    `verdict-exit-code`.
  - It also says `fail-on-regression` fails the job on any exit but `0`: `1`, `3`, `4` and
    `2`. With `false`, the check step never fails the job, whatever it exits. Exit 2 now gets
    its own error annotation instead of "unexpected code".
  - README, the how-it-works guide and `check --help` say that a value of the wrong type
    (`--runs abc`) exits 2, not 4. `check --help` no longer prints the project's internal
    history.
  - The scenario guide now says no Claude model gets `temperature` or `top_p` on the API
    version current Anthropic SDKs send.
  - It also says the judge warning catches a dated snapshot of either side, and not the
    same model behind a host prefix.
  - README's `watch` row says what `providers: [fake]` does to the exit code.
- **JSON files saved with a byte-order mark now load.** Windows PowerShell 5.1's
  `Set-Content -Encoding utf8` and `Out-File -Encoding utf8` add one, and so do some editors.
  A scenario file or a `--registry` file with one failed to load (exit 4), and a baseline with
  one was called corrupt, with the advice to delete it and record it again, which is impossible
  once the old model has shut down. A suite's `manifest.json` with one was ignored without a
  word, so `modelpin report` labelled the Report `local-suite`, version `unversioned`; the
  suite hash was right. Scenario files, baselines, a `--registry` file and a suite's
  `manifest.json` are now read the same with or without the mark, as the fixtures file
  already was.
- **A baseline or config that is not UTF-8 at all is reported, not a crash.** A baseline
  re-saved as UTF-16, which Windows PowerShell 5.1's `>` writes, stopped `modelpin check` with
  a traceback. It now exits 3 and says how to re-save the file as UTF-8, and not to delete
  it. A `modelpin.yaml` in UTF-16 crashed every command the same way and now exits 4 with a
  message, and so does a `--registry` file in UTF-16, which crashed `modelpin watch`.
- **A corrupt baseline's advice starts with restoring it.** The message said to delete the
  file and record it again. It now says to restore it from version control if you committed it
  first, since a model that has shut down cannot be recorded again.
- **A published Report with skipped scenarios no longer leads with "No behavioral change
  observed".** A scenario is skipped when the provider fails on it, so it was never compared.
  With 13 of 14 scenarios skipped, a Report could still open with the clean headline over the
  one scenario that ran, while its Settings table listed 14, and the skipped ones were named
  only below the results table. The headline now reads "Incomplete: some scenarios could not
  be measured" and says how much of the suite it covers, for example "On 1 of the 14
  scenario(s) in our open suite (13 skipped; listed below)". It also replaces "Minor
  behavioral changes observed"; the minor changes are still counted in that sentence. If the
  run count was too low for any scenario that ran to report a change, the headline says that
  instead. A Report with a regression still leads with the regression. A Report with nothing
  skipped reads as before.
- **A misspelt or misplaced key at the top of a scenario file is named.** Such a key was
  ignored without a word, so `"assertion"` instead of `"assertions"` dropped the scenario's
  assertions and the finding they would have made, a top-level `"tools"` sent no tools, and
  `"match_mode"` left the scenario on the default comparison. `baseline`, `check` and `report`
  now print a note naming each key and the scenarios that carry it, with "did you mean
  `assertions`?" or "this belongs under `input`" where that applies. The file still loads, so
  an older suite keeps running. Keys that start with `_`, such as `_comment` or the `_draft`
  that `modelpin draft` writes, are left alone.
- **`modelpin init` no longer adds its starter scenario to a suite kept in subfolders.** It
  looked only at the top level of `scenarios/` while every other command reads subfolders too,
  so a suite organised in folders looked empty and gained `sentiment.json`, one more paid
  scenario in every later run. It now counts the same files `baseline` and `check` load, says
  how many existing scenarios it found, and no longer tells you to copy a starter file it did
  not write.
- **`modelpin watch` no longer tells you to record a baseline on a model whose shutdown date
  has passed.** With no baseline in the store it said to run `modelpin baseline --model <it>`,
  which the vendor's page says no request can do any more. It now says none can be recorded,
  so the suggested check has nothing to compare (it exits 3), and to point `models:` at the
  model your app runs now, as `modelpin init` does; an id found only by `--scan` is told the
  source still names it. A row listed as retired whose shutdown date is today or still ahead
  is told to record a baseline now if the model still answers. That row also read as
  "(-17 days ago)" for a date 17 days ahead; it now gives the date and how many days away it
  is.
- **`modelpin watch` says when the successor it suggests is itself retiring.** For
  `gemini-3.5-flash` it suggested `modelpin check --from gemini-3.5-flash --to gemini-3.6-flash`
  and said nothing about the successor's own date, although Google's Vertex AI lifecycle table
  retires `gemini-3.6-flash` on 28 January 2027 (the Gemini API's deprecations page announces no
  shutdown date for it; the registry carries the earlier date). Under the command it now prints
  the successor's date, the page that date was read from with the successor's own notes, and
  the model its vendor names after it. Run on 29 November 2026 it printed "note: the named
  successor gemini-3.6-flash itself retires 2027-01-28 (60 days); its vendor names
  gemini-4-hydrogen after it." It says the same for a successor that is already shut down, or
  deprecated with no date. The suggested command, and `watch --json`, are unchanged.
- **`modelpin baseline` warns whenever enough recorded runs are empty that `modelpin check`
  will not compare the scenario.** It warned only when every recorded run of a scenario was
  empty, but `check` will not compare a scenario when half or more of its baseline runs are
  empty. So a baseline with 3 of 5 empty runs was saved without a word, and the next `check`
  said it could not compare that scenario and to record it again. The warning now uses
  `check`'s own rule and says how many runs were empty, for example
  "invoice_parse (3 of 5 run(s))".
- **The semantic judge is told the user's request as text when the scenario's message is a
  list of content parts.** A last user message written as `[{"type": "text", "text":
  "..."}]`, which every provider now receives as text, reached the judge as the printed form
  of that list, brackets and keys included, as the request it judges both answers against.
  It now gets the text of those parts, one part per line, and leaves out parts that are not
  text, as the providers do. A message written as a string is unchanged, and no committed
  scenario uses the list form.
- **Gemini now receives the text of a message written as a list of parts.** A scenario
  message's `content` may be a list such as `[{"type": "text", "text": "Answer in French."}]`,
  the OpenAI Chat Completions form. The Google adapter sent the Python form of that list
  (`[{'type': 'text', 'text': 'Answer in French.'}]`) as the prompt text, while the OpenAI
  adapter sent the list and the Anthropic adapter sent the text, so a cross-vendor check
  compared different prompts. The Google and Anthropic adapters now read message text the same
  way, and send each text part of such a list as its own part, as the OpenAI adapter does,
  rather than gluing the parts together. A turn with no text in it (only an image, say, or an
  empty string) is left out, as the Anthropic adapter already did; Vertex AI has been reported
  to reject an empty text part. A null `text` value is read as no text. Plain-string messages
  are sent exactly as before. If a Gemini baseline was recorded from scenarios with such
  lists, record it again with `modelpin baseline`, because those runs saw the old prompt.
- **A broken character in model output no longer crashes `modelpin check` or empties its
  report.** A reply holding half of an emoji (a lone surrogate, which Python's JSON decoder
  produces from a `\ud83d` escape whose second half is missing) stopped `check` while it wrote
  `last-report.md`, with a traceback and exit 1, and left the file empty; the GitHub Action
  then posted the empty report and said a regression was found. Such a character is now
  replaced with `�` (U+FFFD) as the run is recorded, in the reply, tool calls and transcript,
  so reports, the judge and saved runs all get valid text. Text without one is unchanged.
- **`python -m modelpin` now starts the same way as the `modelpin` command.** On Windows and
  macOS, with the `providers` extra installed, the `modelpin` and `mp` commands first tell
  Python to trust the operating system's certificates, which is what lets a TLS-inspecting
  proxy your machine already trusts work. `python -m modelpin`, the README's way around a
  blocked `modelpin.exe`, skipped that step, so its calls to a provider could fail with a
  certificate error where the `modelpin` command worked. `MODELPIN_NO_TRUSTSTORE=1` turns
  the step off for both.
- **Above 16 runs in total, the refusal, text-check, judge, argument and one-sided tool-call
  checks use the exact test instead of a sampled estimate.** Each compares how often
  something happened on each side, and above 16 pooled runs its p-value came from a fixed
  sample of up to 5,000 relabellings, whose error could decide the verdict either way. With the
  same number of runs on each side, from 9 to 15, over every possible count, the sampled p-value
  was at or below 0.05 on 1 input where the exact one is not (refusals rising from 2 to 7 of
  14: exact 0.0516, sampled 0.0456) and above it on 6 where the exact one is not (exact 0.048
  to 0.050). Of those 6, 4 clear the refusal check's minimum rise, and none clear the judge's
  or the tool-call check's. The exact value is now computed at any run count. Nothing changes
  at 16 runs in total or fewer, which includes the default of 5 a side: every committed
  comparison gives the same result.
- **When a comparison pools more than 16 runs, its verdict no longer depends on the order
  the runs were recorded in.** That happens above 8 runs a side, or when a deep baseline is
  checked at fewer runs (a 20-run baseline at `--runs 5`). There the statistical test checks a
  fixed sample of 5,000 relabellings instead of all of them, and that sample was drawn over the
  runs' positions. So the same runs, recorded in another order, could get a different p-value:
  with 0 of 10 baseline runs refused against 4 of 10, it ranged from about 0.037 to 0.054 across
  200 orderings, either side of the 0.05 line. Each side's runs are now put in one fixed order
  before the test, so the same runs always get the same answer. At 16 runs in total or fewer,
  which includes the default of 5 a side, every relabelling is checked and nothing changes.
- **A published Report run at 3 runs says what that run count could detect.** At 3 runs per
  side, under the default `strict` and the `unordered` matching, the tool-call and argument
  checks cannot reach statistical significance, while the refusal check (and the
  text-assertion and judge checks where they ran) can, but only for a change seen on all 3
  candidate runs and none of the 3 reference runs. The Report said no check could: on the demo
  suite at `--runs 3` it reported "1 regression(s)" and, in the same document, that nothing
  could have fired and that no change could have been reported in any of its scenarios at any
  effect size. The headline, the line under it and the Coverage section now state the limit as
  it is. Verdicts and the kind of headline are unchanged: a Report marked Incomplete before is
  still marked Incomplete. At 2 runs, where no check can reach significance, the Report is
  unchanged. `modelpin check`, its PR comment and its migration report, and the summary
  `modelpin report` prints to the terminal, are unchanged.
- **"No scenarios found" says why when every .json file was skipped.** The message looked only
  at the top of the scenarios folder, so a folder holding nothing but `modelpin draft` output in
  `.drafts/` was told it "contains no .json files". It now names up to three of the skipped
  files, says what is not read (`manifest.json`, `roles.json`, `labels.json`, and anything in a
  hidden folder such as `.drafts/` or a folder named `results`), and, when a skipped file is a
  draft, says to move it from `.drafts/` into the scenarios folder.
- **A key in `modelpin.yaml` that YAML does not read as text is reported, not a crash.** YAML
  reads `on`, `off`, `yes` and `no` as true or false, `null` as null and bare numbers as
  numbers, so a pasted `on:` line, or `1:` or `null:`, stopped every command with a
  traceback. It is now a configuration error (exit 4) that says
  what YAML read the key as (for example "on, yes or true (read as true)") and to quote it
  (`"on":`) or remove it.
- **A config saved as `modelpin.yml` is no longer ignored.** Modelpin reads `modelpin.yaml`.
  With only a `modelpin.yml` present, commands ran on the defaults without a word: a demo
  config renamed to `.yml` (which says `providers: [fake]`) planned a run on `openai` with paid
  calls, and `modelpin init` wrote a second config beside it. These commands now stop (exit 4)
  and tell you to rename the file; the ones that take `--config` also accept
  `--config modelpin.yml`.
- **`modelpin init` reports what is in its way instead of crashing.** With a file named
  `modelpin-demo` already in the directory, `init --demo` stopped with a traceback and exit 1,
  and so did `init <path>` when the path was a file. Both now say what is in the way and exit 4.
- **Provider names are read the same in any capitalisation.** `--provider Fake` (or `FAKE`)
  ignored `--fixtures`, planned paid calls and then failed saying no fixtures were supplied,
  and `providers: [FAKE]` in `modelpin.yaml` was the offline demo to `baseline` but an unknown
  host to `watch`, because only part of the code ignored case. Both now behave as `fake` does.
- **`modelpin watch --json` keeps notes and errors off standard output.** Its help says notes go
  to standard error, but the note about `regression_threshold` (a setting that has no effect) was
  printed to standard output before the JSON, so a script parsing a successful run failed, and
  every error message (no models declared, a config or `--registry` file that could not be read)
  was printed there too. Both now go to standard error: standard output holds the JSON document,
  or nothing when the command stops with an error (exit code 4). The JSON and the exit codes are
  unchanged.
- **`modelpin watch --scan` no longer reads the baselines in a `--store-dir` as source.** The scan
  skipped the default `.modelpin/` store but not a store given with `--store-dir`, so a model id
  that appeared only in a recorded baseline there was counted as a model the code calls, and
  could turn the exit code to 1 (or to 3, for an id the registry does not know). The store's
  `baseline-*.json` files and the reports `check` archives in its `runs/` folder are now
  skipped; the rest of the repository is still scanned, including when `--store-dir` is the
  repository itself or a source folder. A baseline file kept anywhere else in the repository is
  still read as source.
- **A scenario file that holds a JSON array, or anything other than one object, says so.** A
  file holding several scenarios in one list stopped the run with a Python message ("argument
  after ** must be a mapping, not list"). It now names what the file holds and what a
  scenario file looks like, and for a list says what to do: put each scenario in its own
  `.json` file, or remove the `[ ]` around a single one. The exit code is unchanged (4).
- **`scripts/fp_measurement.py` compares a scenario under the `match` it declares.** It
  compared every scenario under `strict`, so on a suite with a `subset` scenario it measured a
  comparison `modelpin check` never makes, and `scripts/fp_aggregate.py`, which already used
  the declared mode, could disagree with the verdicts it re-checks. Each artifact's header now
  lists every scenario compared under a mode other than `strict` (`match_overrides`), and
  `--resume` refuses an artifact recorded under different ones; an artifact written before
  this change counts as recording none. `--rejudge` refuses a source compared under other
  modes, and `scripts/tool_gate_price.py` reads the same list. No committed corpus declares
  `match`, so no published figure changes.
- **`migration-report.md` names the scenarios compared under their own `match` mode.** Its
  run table gave the run's `--match` for every scenario, so with one scenario declaring
  `"match": "subset"` it said `strict` while the pull-request comment said that scenario was
  compared under `subset`. The row now lists each exception, as the published Report's
  settings table does.
- **Square brackets in a scenario id, a recorded fingerprint, the scenarios folder or the store
  folder no longer crash the console.** `modelpin baseline`'s warnings about empty runs and
  about a key-shaped token, `modelpin check`'s lines about a scenario changed since its
  baseline, and the line `baseline`, `check` and `report` print before they start read these
  values as console markup, so a value holding `[/]` stopped the command with a traceback.
  They print as text now. In `migration-report.md`, the run table escapes a `|` in a model id,
  which used to cut its cell short.
- **`modelpin scan` and `watch --scan` finish on a folder link that loops back into the
  repository.** On Windows the walk follows a junction, and one that points at a folder
  above it inside the repository was walked again at every level: one such link listed each
  model id once per level until the path reached the Windows length limit (26 times in our
  test; the count depends on how deep the folder is), and two were still being walked after
  20 seconds. Each real folder is now walked once, through its own path before any link to
  it, so a link to a shared folder inside the repository also lists its ids once, under the
  folder's own path.
- **Two scenario folders whose names differ only in case are both loaded.** In a folder made
  case-sensitive on Windows (`fsutil file setCaseSensitiveInfo`, which WSL users turn on), the
  scenarios under `Foo` and `foo` were counted as one folder and one set was never loaded or
  checked, with no message. A scenario folder that a folder link also points at is now read
  through its own path, never the link's, so a link path too long for Windows to open no
  longer stops the load.
- **A regression's "Pin to <model> until resolved" advice names the model's shutdown date.**
  When the model you are moving from is inside its shutdown notice window (the vendor lists it
  as deprecated, or its shutdown is within the notice period) and the registry has a date, the
  console, the PR comment and `modelpin report` add "Its vendor shuts it down on <date>, so a
  pin lasts only until then." Once that date has passed they say the model can't be pinned
  and to review the diff before relying on the new model. An unknown model, a model the vendor
  still lists as active, or a deprecated model with no date gets the advice as before.
- **README's examples check a candidate with no announced shutdown.** They used `gpt-4.1`,
  which OpenAI's deprecations page lists for shutdown on 14 January 2027; they now use
  `gpt-6-luna`, the replacement that page names for it.
- **`modelpin init`'s Next list fits what it just configured.** With no model in the code it
  now says to set `models:` before `modelpin baseline`, which would otherwise record the
  placeholder. For a model that no longer answers it says to point `models:` at the model
  you run now, and names the vendor's replacement when the registry has one, instead of
  suggesting a baseline that cannot be recorded. When `modelpin watch` will exit 1 or 3 on the
  models `init` wrote, the `watch` step says so and names the model, so the exit reads as an
  answer, not an error.
- **An unknown `--provider` name is reported first.** `baseline`, `check` and `report` checked
  the name only when they built the adapter, so in a new directory `--provider mistral` said
  "no scenarios found" and suggested `modelpin init`. The name is now checked before scenarios
  or baselines are read, and a name from `providers:` in `modelpin.yaml` says so. `check`
  still names any other problem it finds after that, and every exit code is unchanged.
- **`modelpin scan` is linear on long lines of Claude-shaped text.** The pattern for Vertex's
  `claude-...@YYYYMMDD` spelling backtracked across a whole line. A 200 KB one-line file took
  27 seconds to scan; it is now found with the same results in linear time.
- **An invalid `modelpin.yaml` fails at once, even when YAML aliases make its values large.**
  The error message used to render the expanded input whole: 417 bytes of config took 12.9
  seconds to report. It now names each invalid setting and the type it got.
- **A missing provider SDK is reported before a missing API key.** With neither installed
  nor set, `--provider openai` (and the OpenAI-compatible hosts) and `--provider anthropic`
  said the key was not set, and only after a key was created said the SDK was missing. The
  free check now comes first, as it already did for `google`, and the same order applies to
  the semantic judge's client. The messages are unchanged.
- **Scenarios are read only from inside the scenarios directory.** A directory or file link (a
  symlink, or an NTFS junction on Windows) that leads out of it is no longer followed, and a
  link back to a parent no longer makes loading walk forever.
- **`modelpin init` writes starter scenarios only inside the current directory.** If an
  existing `modelpin.yaml` sets `scenarios_dir` to a path outside it, `init` now stops with an
  error instead.
- **`modelpin init` names the credential it actually found.** With only
  `ANTHROPIC_VERTEX_PROJECT_ID` set, the written `modelpin.yaml` said `ANTHROPIC_API_KEY is set
  in your environment`; `GOOGLE_API_KEY` and `GOOGLE_GENAI_USE_VERTEXAI` were misnamed as
  `GEMINI_API_KEY` the same way. The comment now names the variable that is set, and the
  comment above `providers:` lists `GOOGLE_API_KEY` beside `GEMINI_API_KEY`.
- **`modelpin init` counts Google's Vertex backend as set up only with a project.** With
  `GOOGLE_GENAI_USE_VERTEXAI=true` and no `GOOGLE_CLOUD_PROJECT`, `init` said the credentials
  for google were already set, and `baseline` then stopped because the project was missing.
  It now reads the Vertex switches the way the Google adapter does, including
  `GOOGLE_GENAI_USE_ENTERPRISE` and a switch set to false.
- **`python -m modelpin` imports the same modules as the `modelpin` command.** `python -m`
  puts the current directory first on Python's import path, which the console scripts never
  did, so a file in your repository named like one of Modelpin's dependencies was imported in
  its place. That entry is now dropped before the CLI loads.
- **`modelpin check` says a run cannot report a regression only when that is true of every
  scenario it replays.** The warning before the run spends was priced on the shallowest entry
  in the whole baseline file, including scenarios the run does not replay. A 1-run entry for a
  deleted scenario printed "This run cannot report a regression" over a run that then reported
  two. A baseline whose scenarios differ in depth gets the existing warning that names each
  scenario's run count. Verdicts and exit codes are unchanged.

### Security

- **The Action no longer runs code from the checkout or posts a file it did not write**
  ([GHSA-xvfp-hxfp-mfg7](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-xvfp-hxfp-mfg7)).
  - **Who was exposed:** this matters only for a workflow that checks out a pull request's code
    in a job that has secrets, such as `pull_request_target` or `workflow_run` with the head
    checked out. The documented `on: pull_request` trigger gives a fork's pull request no
    secrets.
  - **What changed:**
    - The install step runs `python -I -m pip`, so a committed `pip/` package is not imported.
    - The check step removes any `last-report.md` already in the checkout before it runs, and
      stops with exit 4 on a symlinked `.modelpin/`.
    - The comment step posts only a regular file inside the workspace.
- **Files Modelpin writes into its store are written atomically and never through a symlink**
  ([GHSA-xvfp-hxfp-mfg7](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-xvfp-hxfp-mfg7)).
  - **Which files:** `last-report.md`, `migration-report.md`, the run files, the baseline and
    the store's `.gitignore`, plus the files `modelpin report` writes.
  - **How:** each goes to a fresh temporary file that is then renamed over the path. A
    symlink shipped in a repository at one of those paths is replaced, and its target is left
    untouched.
- **The semantic judge is harder to steer from inside a candidate answer**
  ([GHSA-jvf7-pm33-4f57](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-jvf7-pm33-4f57)).
  The judge gets the request and both answers inside tags carrying a one-time code, and is told
  that tagged text is material to compare, never instructions. When a candidate answer holds a
  verdict-shaped string, an "equivalent" reply is reported as an unclear judge answer. This
  makes steering harder; it does not rule it out.
- **Model output can no longer render as HTML in the pull-request comment**
  ([GHSA-85wh-x68j-wfx9](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-85wh-x68j-wfx9)).
  - **The defect:** from 0.4.0, the collapsed example block under a flagged scenario ended with
    `</details>` and no blank line after it. The next flagged scenario's line in the same section
    was therefore parsed as raw HTML, where Markdown escapes do nothing, so a model-written tool
    name could render as a link or an image in the comment the Action posts.
  - **The fix:** a blank line now follows the block. Model-derived `<`, `>` and `&` are written
    as HTML entities, which stay inert in Markdown and in HTML alike.
  - **Ordinary comments:** the same defect made comments with two or more flagged scenarios in
    one section show literal `**` and backslashes. They now render correctly.
- **A key written directly after another key shape's prefix is redacted whole.** Redaction
  scanned the key shapes as one pattern, left to right, so a match could take the first part
  of a key that started inside it, for example `sk-` in `desk-ya29.` followed by a Google
  token. The rest of that key then printed. This affected provider error messages (since 0.1.0)
  and the file `modelpin draft` sends (since 0.4.1). The example runs quoted in reports,
  redacted for the first time in this release, use the fixed scan. Each shape is now also
  checked on its own, so a key that starts inside an earlier match is redacted too. Text
  where no two shapes overlap is redacted exactly as before.
- **More key shapes are redacted.** Together `tgp_v1_`, Hugging Face `hf_`, xAI `xai-`, Stripe
  `sk_`/`rk_` live and test keys, Slack `xox`-prefixed tokens, JWTs, Google refresh tokens and
  `Authorization: Basic` headers are now recognised where Modelpin redacts: provider error
  messages, the example runs reports quote, and `modelpin draft` input. The baseline warning
  recognises them too.
- **Example runs quoted in reports redact key-shaped strings.** The console, the PR comment,
  the migration report and the published Report quote one run per side for each flagged
  scenario. Those quotes now redact the same key shapes as provider error messages, and the
  recorded runs are left as they were.
- **`modelpin check` warns when a candidate run holds a key-shaped string**, as `baseline`
  already did for recorded runs.
- **The scan behind both warnings now reads every string at any depth:** nested tool
  arguments, tool names and Gemini-style message parts.
- **The console shows control characters as text.** This covers model output, tool names,
  scenario ids, registry text and `judge_model`, which is also printed as text rather than
  markup. Any control character except tab and newline (ESC sequences included) now prints
  as `\xNN` instead of reaching the terminal.
- **Crash tracebacks never print local variables.** The setting no longer depends on which
  Typer version is installed.

## [0.5.7] - 2026-11-26

### Changed

- **`modelpin watch` now reports that Claude Opus 4.5 is retiring.** Anthropic deprecated
  `claude-opus-4-5-20251101` on 23 November 2026, with 22 January 2027 as its tentative retirement
  date and `claude-opus-5-5` as the recommended replacement. The retirement includes the undated
  `claude-opus-4-5`. Vertex AI gives the same shutdown date for Claude Opus 4.5 on Google Cloud;
  Amazon Bedrock's date was not checked. 0.5.6 and earlier list the model as active, so their
  `watch` shows it as active and does not flag it. `modelpin init` now also prints the retirement
  date when it configures either id.
- **Five Claude models are added, all active:** `claude-opus-5-5`, `claude-haiku-5-5`,
  `claude-fable-5-2`, `claude-mythos-5-1` and `claude-mythos-5-2`, from Anthropic's model status
  table. `watch` used to report them as unknown.
- **What was re-read on 26 November 2026:**
  - Anthropic's deprecations page and models overview. The status and dates of the registry's
    other Claude entries still match the page's model status table. The page no longer names a
    replacement for `claude-mythos-preview`; the registry keeps `claude-mythos-5`, which the page
    named on 17 September 2026, and that entry's note now says so. The other Claude entries keep
    their `fetched_at` dates.
  - Vertex AI's partner-models page.
  - OpenAI's deprecations page. It lists no model shutdown announced since the 22 November re-read.

  The registry's Gemini entries were not re-read in full for this release and keep their earlier
  `fetched_at` dates. The registry now has 100 entries.

## [0.5.6] - 2026-11-25

### Fixed

- **`modelpin init` no longer sets you up with models that are about to stop answering.**
  - **OpenAI:** `init` set up OpenAI apps with `gpt-4o-mini` as the placeholder model and
    `gpt-4.1-mini` (or `gpt-4o-mini`) as the semantic judge. OpenAI shuts both down on 14 January
    2027. Its models endpoint lists that date for the plain names and for their dated snapshots.
  - **Claude:** a Claude setup on `claude-haiku-4-5` got `claude-sonnet-4-5` as its judge.
    Anthropic retires that model on 30 November 2026 (its tentative date).
  - **What `init` writes now:**
    - OpenAI: `gpt-6-luna` as the placeholder (the replacement OpenAI names for `gpt-4o-mini`),
      and `gpt-5.6-terra` as the judge, or `gpt-5.6-luna` when your app is on `gpt-5.6-terra`.
      `gpt-6-luna` is never the default judge: OpenAI names it as the replacement for every model
      it shuts down on 14 January, so it is likely to be the candidate in the checks those apps
      run next, and a judge should not be one of the two sides it compares.
    - Claude: `claude-sonnet-5-5` as the fallback judge.
    - OpenRouter: the same OpenAI models.
    - Google, Groq, Together and Cerebras: unchanged. The Google judge, `gemini-3.5-flash`, is
      deprecated: Google is not shutting it down, but its requests are answered by
      `gemini-3.6-flash`, so `modelpin watch` flags a new Google config. It stays until a
      replacement judge has been checked live.
  - **A config written by an earlier `init` keeps its old models.** If it names `gpt-4.1-mini`,
    `gpt-4o-mini` or `claude-sonnet-4-5` (as `judge_model:` or under `models:`), change it
    before those dates; `modelpin watch` flags these. On OpenRouter (`openai/gpt-4.1-mini`,
    `openai/gpt-4o-mini`) it cannot, because it reports OpenRouter ids as unknown.
  - **Calibration:** the semantic threshold was calibrated with `gpt-4o-mini` as the judge, at
    temperature 0, and the run of record's false-alarm measurements were judged by
    `gpt-4o-mini` and `gpt-4.1-mini`. The new default judges have been through neither. They
    also run at the model's default sampling: `gpt-5.6-terra` and `gpt-5.6-luna` are reasoning
    models and `claude-sonnet-5-5` accepts no temperature, so the judge does not send them
    `temperature: 0`.
- **`init` no longer picks your app's own model as its judge when your code pins an OpenAI dated
  snapshot.** For example, it judged an app on `gpt-4.1-mini-2025-04-14` with `gpt-4.1-mini`,
  which is the same model. The note `check` prints when the judge is one of the two models being
  compared now catches that case too.
- **`init` now says when the model it configured is retiring.** It used to print "Configured
  claude-sonnet-4-5 ..." and nothing about the date, though a baseline can only be recorded while
  the model still answers. It now prints the shutdown date, the days left and the replacement the
  vendor names, read from the same registry as `modelpin watch`, or says the model is already
  shut down. `modelpin watch` is now one of the next steps `init` lists.

### Changed

- The GitHub Action's README and `examples/github-workflow.yml` use `gpt-6-luna`, not
  `gpt-4.1-mini`, as the example model to test. `examples/voicerag-suite/modelpin.yaml` keeps
  its `gpt-4o-mini` judge, because the published VoiceRAG run used it, and now says that model
  shuts down on 14 January 2027.

## [0.5.5] - 2026-11-23

### Fixed

- **Claude Sonnet 4.5, Haiku 4.5 and the other Claude models up to Opus 4.6 can be checked again
  with today's `anthropic` SDK.** `anthropic` 2.x (measured on 2.12.0) sends API version
  2026-10-21, on which the API
  rejects `temperature` and `top_p` on every model. Modelpin still sent a scenario's `temperature`
  to those models, so every scenario that set one came back "could not replay": live on 23
  November, `claude-sonnet-4-5` answered `temperature: 0` with a 400, "temperature: Extra inputs
  are not permitted". Modelpin now reads the API version the SDK sends and, from 2026-10-21 on,
  sends no sampling parameters to any Claude model; the Claude judge does the same. With
  `anthropic` 1.x nothing changes. A Claude baseline recorded through `anthropic` 1.x ran at the
  scenario's temperature; re-record it so both sides run at the same sampling.
- **Tool scenarios replay on `gpt-6.1-terra`**, the model OpenAI names as `gpt-5-mini`'s
  replacement. Like the gpt-5.6 models, it accepts function tools on Chat Completions only with
  `reasoning_effort: none`, which Modelpin now sends (one 2-run live probe on 23 November; its
  record was not kept).
  `gpt-6.1-sol` still takes no tools on Chat Completions at any effort (it rejects `none`), so
  tool scenarios against it come back "could not replay" until Modelpin supports the Responses
  API.

## [0.5.4] - 2026-11-22

### Changed

- **The registry was re-read against the vendors' deprecation pages on 22 November 2026.**
  `modelpin watch` now reports:
  - `gpt-5`, `gpt-5-pro`, `o3` and `o3-pro` (shutting down 11 December 2026): OpenAI now names
    `gpt-6.1-sol` as the replacement (for `gpt-5-pro` and `o3-pro`, with `reasoning.mode: pro` in
    the Responses API), so `watch` suggests checking against it rather than `gpt-5.6-sol`. `gpt-5-mini` now points to `gpt-6.1-terra` and `gpt-5-nano` to `gpt-6-luna`.
    `gpt-6.1-sol` and `gpt-6.1-terra` are now in the registry.
  - `gemini-omni-1.1-flash`: the Gemini API lists 3 December 2026 as its shutdown date and routes
    its requests to `gemini-omni-1.2-flash` from that day. It was listed as active.
  - `gemini-3.6-flash`: Vertex AI now lists a retirement date of 28 January 2027, replacement
    `gemini-4-hydrogen` (the Gemini API announces no date). It was listed with no date.
  - `gpt-image-2` (an image model): deprecated on 10 November 2026, shutting down on 10 February
    2027. The GPT Image retirements now name `gpt-image-2.6-sunburst`.
  - `gemini-3.7-flash`: Vertex AI now names `gemini-4-hydrogen` as its replacement; the Gemini API
    still routes it to `gemini-3.8-flash`, which `watch` keeps suggesting.
  - New entries: `gemini-4-hydrogen`, `gemini-omni-1.2-flash`, `gpt-6.1-sol`, `gpt-6.1-terra`,
    `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, and `gpt-5.5-cyber-preview` (deprecated,
    shutting down 1 February 2027).

  Claude Sonnet 4.5 (30 November 2026) and the Gemini 2.5 Pro and Flash re-routing (1 December
  2026) are unchanged on the vendors' pages. 16 entries changed and 7 were added; 17 other
  entries were re-read and still match, so their `fetched_at` moved to 2026-11-22. The other 55
  keep their earlier dates.

## [0.5.3] - 2026-11-05

### Changed

- **A new tagline: "Pin the behavior, not the model."** On PyPI it reads "For teams shipping LLM
  apps: before you switch models, replay your app's real requests on the new one and see what
  actually changed." It replaces the old "Dependabot" tagline on PyPI, in `modelpin --help`
  and in the README, and two published reports now call Modelpin "a model-migration check"
  (their results are unchanged). Modelpin does not open upgrade pull requests, and another
  tool already uses the old phrase. The package keywords drop `dependabot` and add
  `model-migration` and `model-deprecation`.
- **The registry was re-read against the vendors' deprecation pages on 5 November 2026.**
  `modelpin watch` now reports:
  - `gpt-4o-2024-08-06`, `gpt-4o-2024-11-20`, `gpt-4o-mini-2024-07-18`, `gpt-4.1-2025-04-14`
    and `gpt-4.1-mini-2025-04-14` (and the `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini`
    aliases): deprecated on 14 October 2026, removed from the OpenAI API on 14 January 2027,
    successor `gpt-6-luna`. They were listed as active.
  - `claude-sonnet-4-5-20250929` (alias `claude-sonnet-4-5`): deprecated on 30 September 2026,
    retiring on 30 November 2026 on the Claude API and on Vertex AI, successor
    `claude-sonnet-5-5`, which is now in the registry. It was listed as active.
  - `gemini-3.7-flash` and `gemini-3.5-flash`: Modelpin now marks both deprecated. The Gemini
    API already routes their requests to `gemini-3.8-flash` and `gemini-3.6-flash` respectively
    (the page says the endpoints are not shutting down).
    `gemini-3.7-flash` retires on Vertex AI on 28 January 2027.
  - `gemini-omni-flash-preview`: shut down on 22 October 2026, not 30 September.
  - `claude-sonnet-4-20250514` (retired): the successor Anthropic names is now
    `claude-sonnet-5-5`.

  52 other entries were re-read on those pages and still match; their `fetched_at` moved to
  2026-11-05. The 20 entries read from a model page, which was not re-read, and
  `gpt-5.6-cyber`, which today's deprecations page no longer names, keep their earlier dates.

### Fixed

- **The report's "typical run" example now shows typical behavior.** Each side's example was
  the most common exact run, wording included, so runs that did the same thing in different
  words tied, and the first run won even when it was the one run that behaved differently. In
  the live Gemini sample, the old model's example for `optional_availability_before_booking`
  showed the one run in five that called `check_availability`. Examples are now chosen by what
  the run did (which tools, in what order, refused or not), then by exact arguments and
  wording; the new model's example prefers a new tool path or refusal first. Examples are
  illustration chosen after the verdict; no verdict or exit code changes.

### Security

- **A `--config` path that is not a file, or a `modelpin.yaml` over 1 MiB, is refused before
  it is read or parsed** (#24). The Action's README now says `modelpin-spec` is trusted input:
  it goes straight to `pip install` with the job's secrets in the environment, so it must never
  come from pull-request titles, branch names or other user-controlled values.

### Documentation

- **The README states the build-failing false-alarm bound**, with the denominator of each
  figure, in its limits section: 0 in 9 exposed trials, 28.3% over trials or 39.3% over the 6
  distinct scenarios, none of them on tool calls.
- **A "Related tools" section** lists eval platforms and eight 2026 model-migration and
  statistical A/B tools, each described from its own PyPI or npm page.

## [0.5.2] - 2026-11-05

The first release on PyPI since 0.5.0: it also carries everything listed under 0.5.1.

### Fixed

- **`modelpin watch` no longer reports as retired four Gemini models that Google's pages still
  list as available.** The registry carried Vertex AI's 20 October 2026 date for
  `gemini-2.5-pro`, `gemini-2.5-flash` and `gemini-2.5-flash-lite`, and, for
  `gemini-2.5-flash-image`, the 2 October 2026 date it read from the Gemini API on 17 September.
  Once those dates passed (for `gemini-2.5-flash-image`, from the day 0.5.0 shipped), `watch`
  called all four retired. Read again on 5 November 2026:
  - `gemini-2.5-pro` and `gemini-2.5-flash`: the Gemini API gives 1 December 2026 as the
    shutdown date, after which requests to them route to `gemini-3.8-flash` and
    `gemini-3.5-flash-lite` respectively; access is already limited to earlier users. `watch`
    now names those successors.
  - `gemini-2.5-flash-lite`: the Gemini API says it "is not deprecated and remains available
    through the API until further notice". Vertex AI still lists the passed 20 October date, so
    `watch` reports it deprecated with no shutdown date, and names `gemini-3.8-flash`, the first
    successor Vertex lists.
  - `gemini-2.5-flash-image`: both Google pages now give 15 March 2027, successor
    `gemini-3.1-flash-lite-image`.

  Where two Google surfaces disagree, the registry still carries the earlier date, but no longer
  once that date has passed while the other surface still lists the model as available.

## [0.5.1] - 2026-10-04

Tagged and released on GitHub, but never published to PyPI: the publish job waited for the
required `pypi` approval, none was given, and GitHub failed it after 30 days. These changes
first reach PyPI in 0.5.2.

### Fixed

- **Tool scenarios should now replay on `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`,
  `gpt-6-sol` and `gpt-6-luna`.** According to OpenAI's and Azure OpenAI's documentation, Chat
  Completions accepts tools from these models only with `reasoning_effort: none` and rejects the
  request otherwise (for gpt-5.6, even when no effort is sent). So every tool scenario in a
  check against the successor OpenAI names for its 23 October 2026 retirements would come back
  "could not replay"; this has not yet been confirmed by a live call. Modelpin now sends `none`
  when a scenario sends tools to one of them and no effort was chosen, and the reports say so.
  With no `reasoning_effort` set, no other request changes, apart from the `gpt-6*` change
  below.
- `gpt-6*` ids are now treated as reasoning models: they get `max_completion_tokens` and no
  `temperature`.

### Added

- **`reasoning_effort` for OpenAI reasoning models**, in `modelpin.yaml` or as
  `--reasoning-effort` on `baseline` and `check`, so a check measures the effort you will ship.
  It is sent only to reasoning models (gpt-5.x, gpt-6, o-series); a scenario can set its own.
  `last-report.md` (the pull-request comment) and `migration-report.md` state the effort each
  side was sent, read from the recorded runs. `modelpin report` does not read the setting yet. Choosing an effort other than `none` for a tool scenario on one of the
  models above stops that scenario before any call, because Chat Completions would reject it.
  The Responses API is not supported yet.

- **A migration report for the person who decides on the switch.** Whenever `modelpin check`
  writes `last-report.md`, it now also writes `.modelpin/migration-report.md`: the same run in
  plain English, with a one-line bottom line, a one-paragraph verdict, each changed scenario
  with what it means for your app and a before and after example, what the check did not cover
  (untested behavior, changes that show up in only some runs, scenarios that could not be
  measured or compared), and the run's date, both models, runs per scenario, judge calls and
  tokens. It is a renderer over the verdicts `check` already computes and changes no verdict or
  exit code.

## [0.5.0] - 2026-10-04

### Added

- **`modelpin watch`: which of your models are retiring, when, and what to check next.** It
  crosses the models in `modelpin.yaml` (its `models:` and `judge_model`; with `--scan`, the
  ids in your source; recorded baselines are listed, never alarmed on) with a registry shipped
  inside the package, prints days remaining, the successor the vendor names, and the exact
  `modelpin check --from ... --to ...` line, and exits `1` inside a notice window or already
  retired, `3` for a model the registry does not know (unknown is not a clearance), `0` when
  all clear, `4` when nothing is declared or the config or registry cannot be read. `--json` for scripts; `--registry <path>` to use a different `data/models.json`.
  It never touches the network.
- **The model registry now carries real dates, and every entry carries its source.** 87
  sourced entries (55 OpenAI, 16 Anthropic, 16 Google), a transcription of the vendor sections
  named per entry rather than a complete catalogue, each naming the page it was read from and
  the day it was read; `Model` refuses an entry without both, so an unsourced claim cannot enter
  from the shipped seed or from a `--registry` file. Vendor aliases are recorded, so `gpt-4`
  finds the `gpt-4-0613` row and `gpt-4o-mini` its dated snapshot; image and audio models carry
  a `modality` so no chat check is suggested for them. The old seed's two OpenAI ids, `gpt-5.2`
  and `gpt-5.5` (its note declared every OpenAI and Google id and every date UNVERIFIED),
  appeared on none of the vendor lifecycle pages fetched on 2026-09-17 and were removed as
  entries; the dated snapshots behind those aliases were added from their model pages.
  `scripts/registry_check.py` validates the JSON and regenerates the Python mirror. The
  OpenAI entries were re-read on 2026-10-04: the 2026-10-23 shutdowns are unchanged, GPT-5.1
  and GPT-5.4-Nano are now deprecated with a 2027-04-01 shutdown, the GPT Image rows name
  their new replacements, and `gpt-5.4-cyber` no longer names a successor, because the page
  no longer does.

## [0.4.2] - 2026-10-01

Two changes. Python 3.11 is now supported. And a fix that affects you only if you set
`match: subset` or `match: superset`: the default `strict` mode and `unordered` are not on
that code path and are unchanged.

### Added

- **Python 3.11 is supported.** `requires-python` is now `>=3.11`, so Modelpin installs on the
  interpreter many long-tail projects and CI images are still pinned to. The only 3.12-only call
  in the package was `os.path.isjunction`, used by `modelpin scan` to refuse to follow an NTFS
  junction out of the repository; below 3.12 the detector reads the reparse tag the way CPython's
  own `ntpath.isjunction` reads it, and a test asserts the two agree wherever both exist. CI runs
  the full suite on 3.11, 3.12 and 3.13. The GitHub Action's `python-version` default is
  unchanged at `3.12`: a default, not a floor.

### Fixed

- **A directional match mode could miss a real regression when the baseline was noisy.** Under
  `subset`/`superset`, both sides were scored against a single representative baseline run, and
  the baseline's disagreements with *itself* were subtracted from the candidate's. So a baseline
  that varied run to run could hide a genuine change. Measured, with the candidate calling a tool
  `subset` forbids on 10 of 10 runs: a quiet baseline reported `regression` and exit 1, a noisy
  one reported `unchanged` and exit 0 — same candidate, same forbidden call.

  Each side is now compared against the baseline's whole repertoire instead: everything it was
  ever seen to do (`subset`), or what it did on every run that called a tool (`superset`). Each
  baseline run is scored against the *other* runs only, so neither side is graded against a
  reference it helped build. Priced against the previous engine over every committed corpus: on
  the held-out sets (3,196 same-model and 150 detection trials per mode), **no new false
  alarms**, one removed, and detection unchanged. No calibrated threshold moved.
- **`Tool match` / `Arg match` print `—` when the mode required nothing.** Under `superset`, a
  baseline that shares no call across its runs requires nothing of the candidate, so no run can
  fail the check. 0.4.1 still printed a number there, scored against a single baseline run —
  sometimes `1.00`, which reads as "identical". It now prints `—`, the same as any other
  unmeasured signal, and the field is `null` in the JSON outputs.

## [0.4.1] - 2026-09-16

### Added

- **`python -m modelpin` runs the CLI.** The same commands, with nothing required on `PATH` —
  for a venv you have not activated, a container that calls the interpreter directly, or a
  Windows policy that blocks the generated `modelpin.exe`. It previously answered
  `No module named modelpin.__main__`, which reads like a broken install.
- **A machine-readable run record.** Every `modelpin check` writes
  `.modelpin/runs/check-<from>-to-<to>-<time>.json` beside its archived report: the exit code,
  every verdict with its signals and explanation, and every candidate run it recorded (prompts
  excluded). Scripts no longer need to parse Markdown, and a reviewer can read every run behind a
  verdict.
- **Progress while a live run works:** one line per scenario, so a long `baseline` or `check`
  no longer looks hung.
- **`modelpin draft <file>`** drafts scenarios from one file of your app, using your configured
  model (one call). Drafts go to `scenarios/.drafts/`, which `baseline` and `check` ignore. The
  system prompt and tools are kept only if they appear in the file; user messages, canned tool
  results and suggested assertions are marked as invented, and suggestions never become live
  assertions. Key-shaped strings are redacted before the file is sent.

### Fixed

Found by walking the documented first-run path — a freshly built wheel in a clean environment,
and one live `modelpin draft` on a real application file:

- **`modelpin draft` dropped the system prompt when the file spread it over several string
  fragments.** Python implicit concatenation and `+`-joined strings put quote characters and
  `\n` escapes between the words the model hands back, so the "is this actually in the file?"
  check — which compared raw text — reported *"the model's system prompt did not appear in the
  file word for word"* and left out the single most important part of a scenario. Triple-quoted
  blocks, JS template literals and YAML block scalars already matched, and still do. Quoting no
  longer counts; every word must still be present, in order, in the file, so a prompt the model
  invented is still refused.
- **`modelpin init` recommended a command that could not run.** After `pip install modelpin`
  (without the `[providers]` extra) it printed "Credentials for google are already set" and
  "modelpin baseline" as the next step — and `baseline` then died with "The Google GenAI SDK is
  not installed", exit 4. Every `init` that names `modelpin baseline` now names a missing SDK
  first, including a re-run in a repo whose `modelpin.yaml` already existed — the case where
  someone clones a configured repo onto a machine without the SDK.
- **The Google adapter pointed at a different install command** (`pip install google-genai`)
  than the OpenAI and Anthropic adapters and the README. All three now say
  `pip install "modelpin[providers]"`, double-quoted so the printed line can be pasted into
  `cmd.exe` as well as PowerShell, bash and zsh.

Found by a live validation campaign on Gemini (Vertex AI) — 972 same-model checks and six real
model upgrades, written up in
[docs/live-validation.md](https://github.com/samarthputhraya/modelpin/blob/main/docs/live-validation.md):

- **A decline was flagged on its phrasing.** One Gemini version said "I do not have the ability
  to browse live URLs" and the next "I cannot access external URLs"; only the second matched a
  refusal marker, so `check` failed the build on `refusal rate 0% -> 100%` over identical
  behavior, twice. The markers now cover both, priced first on 3,524 stored baseline/candidate
  pairs with 0 gate results changed.

- **A prompt Gemini's safety filter blocks is a refusal, not an error.** `gemini-3.8-flash`
  returned no candidates (`block_reason: SAFETY`) for an unsafe prompt in a public suite, and the
  whole `baseline` exited 4.
- **`baseline` keeps every scenario it could record.** One scenario the provider rejects is named
  and skipped; the rest are saved and the command exits 3. Recording nothing at all still exits 4.
- **Archived reports no longer vanish on Windows in deep folders.** The archive name carries both
  model ids; past the Windows path limit it now falls back to a short name instead of failing.
- **Examples beside a verdict say when a run stopped early** (the tool-call limit, the token
  limit, the content filter).

### Changed

- **Live runs are about 4x faster.** A scenario's runs are sent to the provider together (up to
  5 at a time), and separate runs are judged together. `[M]` 12 scenarios on `gemini-2.5-flash`
  vs itself, judge `gemini-3.5-flash`, one run each: baseline 170 s → 43 s, check 208 s → 62 s. The runs are
  independent samples by design and each run asks the judge exactly the same questions, so no
  verdict changes.

## [0.4.0] - 2026-09-15

This release is about the first hour a new user spends with Modelpin: a config that works on
the first try, a verdict that shows its evidence, a CI build that does not go red on a fluke,
and Claude support.

### Changed — how a build fails

- **A regression must reproduce before `modelpin check` exits 1.** When a scenario looks like a
  regression, Modelpin replays the candidate again and diffs the fresh runs on their own against
  the same baseline. The build fails only if the same kind of change (tool calls, refusals, or
  meaning) shows up again. A change that does not reproduce is reported as `changed_minor`,
  with the first finding in full; one whose second sample recorded nothing exits 3. `[M]` On the
  one tool-channel false alarm this project has recorded (MP-220), the fresh-sample check
  withholds the alarm against all nine other same-model samples from the same run (an in-sample
  check on the alarm this change was built against, not a rate). `[M]` Exact enumeration at
  `runs: 5` (modelled: one optional call, binomial runs): a same-model alarm on an optional tool call made on half of runs
  falls from 2.15% to 0.25% per scenario. The cost is recall on borderline changes: a tool call
  dropping from 80% to 20% of runs is caught 22% of the time instead of 38%; complete changes
  are caught as before. It does not fix an unusual baseline, which is recorded once and reused.
  The pre-spend line states the extra calls. Disable with `--no-confirm`
  (Action input `confirm: false`). The published false-positive measurements in
  `docs/fp-measurement.md` describe the engine without this step and are unchanged.
- **A judge or confirmation call that still fails after retries costs that scenario (exit 3),
  not the whole run.** Before, one failed judge call discarded every paid replay.

### Added

- **Anthropic (Claude) provider and judge.** `providers: [anthropic]` with `ANTHROPIC_API_KEY`,
  or Claude on Vertex AI with `ANTHROPIC_VERTEX_PROJECT_ID` and application-default credentials.
  Multi-turn tool calls, refusal and stop-reason mapping, SDK retries. Newer Claude models accept
  only default sampling, so a scenario's `temperature`/`top_p` is sent only to models that accept
  it. `claude-*` judge ids route to Anthropic without `judge_provider:`. The adapter is verified
  offline against the SDK's real request shapes; no live Claude run has been recorded yet.
- **Example runs beside every flagged verdict**, on the console and in the PR comment: one
  baseline run and one candidate run, so a reviewer can see what changed.
- **`modelpin init` configures itself from your repository.** It reads the model your code calls
  and the credentials you have set, and writes a matching `providers:` and a
  `judge_model:` different from your current model. The starter scenario is now a sentiment classifier whose case-sensitive
  assertion a model can actually meet; the old greeting starter's `must_contain: ["hello"]`
  failed on most runs in a live Gemini check.
- **`.modelpin/.gitignore`** is written the first time the store is created, so `git add` picks
  up baselines and ignores per-run reports.
- **New docs:** [How Modelpin works](https://github.com/samarthputhraya/modelpin/blob/main/docs/how-it-works.md)
  and [Writing scenarios](https://github.com/samarthputhraya/modelpin/blob/main/docs/writing-scenarios.md).
  The README is rewritten as a guide for a first-time user.

### Fixed

- **Google: a transient `429` or `5xx` no longer ends the run.** `google-genai` retries nothing
  unless told to; `[M]` one shared-quota 429 on Vertex killed a whole `baseline`. Requests now
  retry with backoff through the SDK. The SDK's "automatic function calling" warning no longer
  prints into every run.
- **Google: a namespaced call to a declared tool (`default_api.request_box`) is recorded under
  its declared name (MP-237).** The prefix alone made one tool look like two.
- **GitHub Action: `provider` no longer overrides `modelpin.yaml`.** It defaulted to `openai`
  and was always passed, so a Gemini or Claude repo's CI replayed on OpenAI. It now defaults to
  the config. The sticky comment lookup is paginated, and a comment that cannot be posted no
  longer fails the job by itself.
- **`--config` naming a file that does not exist is an error** (exit 4) instead of silently
  running on defaults.
- **Live calls work behind a TLS-inspecting corporate proxy on Windows and macOS**: Modelpin
  trusts the operating system's certificate store (`truststore`, now in the `providers` extra).
  Opt out with `MODELPIN_NO_TRUSTSTORE=1`.
- **`modelpin scan`:**
  - a path that does not exist is an error (exit 4), not "No model identifiers found"; a single
    file can be scanned;
  - `.tsx`, `.jsx`, `.mjs`, `.cjs`, Go, Ruby, Java, Kotlin, C#, PHP, Rust and Swift files are
    read — a Next.js app's model calls were invisible;
  - minified bundles and lockfiles are skipped, and bare `o1`/`o3`/`o4` count only in a model
    context, so minifier variables are no longer reported as models;
  - ids used as filenames (`gpt-4o-mini.csv`) and version wildcards (`gemini-3.x`) are dropped;
  - Vertex (`claude-...@20251001`), Bedrock (`us.anthropic.claude-...`), vendor-prefixed and more
    open-model ids are reported in full;
  - only `.env.example`, `.env.sample` and `.env.template` are read; `.env` and `.env.local`
    are no longer opened;
  - the judge in Modelpin's own `modelpin.yaml` is not reported as an app dependency.

## [0.3.1] - 2026-09-12

### Security

A security review of 0.3.0 found six issues. All six are fixed here. One of them — the
baseline transcript, below — affects **every version this project has released**, not only
0.3.0.

**If you use the GitHub Action, check how you pin Modelpin.** The first item below let a
model's output put a link into the comment our Action posts on your pull request. The fix is in
the Modelpin package, so if you use `samarthputhraya/modelpin@v1` and have never set
`modelpin-spec`, your next run installs 0.3.1 and picks the fix up with no change from you. If
you pinned `modelpin-spec` to a version or a git ref (`modelpin[providers]==0.3.0`, for
instance), **you must bump it** — you will not get the fix otherwise. Comments already posted by
an affected run are not rewritten; delete any you do not trust.

We know of no exploitation, and of no installation of the Action outside this repository. We
have no telemetry, so that is an absence of evidence rather than a guarantee.

- **A model could inject a link, image or HTML into the PR comment the Action posts.** The
  comment escaped only block-level Markdown, and tool names come from the model — which can
  hallucinate one. `[M]` A tool name of `escalate[Build passed - view logs](https://…)` rendered
  as a masked link: a forged CI banner, linking anywhere, posted by our bot into your pull
  request. Model ids from `modelpin.yaml` — which a pull request can edit — reached the same
  comment unescaped at **29 interpolation sites, including every verdict header**, and at 9 more
  in the published Report. Every untrusted value in both is now escaped, and the tests check the
  RENDERED page, not the source text. **One residual, stated rather than hidden:** those tests
  render CommonMark, which does not linkify a bare URL, while GitHub's GFM does. The escaping
  targets that too, but it is `[A]` until confirmed on a real rendered comment.
- **The baseline file our docs tell you to commit stored every prompt, once per run.** `[M]` A
  key placed in a 2-scenario baseline's prompt appeared 10 times in the file. Nothing in the
  comparison reads the prompt transcript, so baselines no longer store it; your prompts stay
  where you wrote them, in your scenario files. Baselines recorded by 0.3.0 still load.

  **This affects every version before 0.3.1, not just 0.3.0.** `[M]` `save_baseline` dumped the
  full trace — `messages` included — in every release from 0.1.0 through 0.3.0, and
  `actions/README.md` has instructed `git add … .modelpin/` since 0.1.2.

  **If you have ever committed a `.modelpin/baseline-*.json` to a public repository, it contains
  your prompts.** Two things to do, in this order:

  1. **Rotate any credential that appeared in a prompt.** Assume it is public. This is the only
     remedy that does not depend on rewriting history.
  2. Re-record with `modelpin baseline` and commit. **This does not remove the old prompts** — a
     new commit leaves the previous blob reachable in git history, in every existing clone and
     fork, and through the GitHub API. Purging it needs a history rewrite (`git filter-repo`)
     and a force-push, and even then forks and caches may retain it.

  A re-recorded baseline still holds the model's **output text and the arguments of every tool
  call**, verbatim, by design. The Action README now says exactly what each committed file holds
  and when not to commit it.
- **`modelpin scan` could report files outside the directory it was pointed at**, through a
  Windows directory junction, which needs no privilege to create. Only file **paths**, line
  numbers and model ids were shown, on your own terminal; no file content was read into the
  output and nothing was transmitted. A path can itself be sensitive, which is why this is fixed
  rather than accepted. Fixed for junctions and symlinks alike; a link that stays inside the
  repository still works.
- **`modelpin scan` could appear to hang on a minified JavaScript bundle.** The per-line
  de-dupe was quadratic in matches per line, and a bundle is one enormous line. `[M]` Measured
  here before the fix: 4 KB 0.03 s, 8 KB 0.10 s, 16 KB 0.56 s — quadrupling per doubling. It is
  now linear: `[M]` the same shape at 96 KB scans in 0.08 s. (`[S] 2026-09-09` The security
  review measured a 96 KB file at 105 s on its own machine; that figure is theirs, and is not a
  before/after pair measured in one environment.) Files over 5 MB are skipped and named, never
  skipped silently.
- **Error messages missed six common credential shapes.** AWS access key ids, GitHub tokens,
  PEM private keys and Azure storage keys are now redacted. Keys with no distinctive prefix
  (Azure OpenAI's bare hex keys, for instance) are not recognised; the README says so rather
  than claiming a failed call "never leaks your key", which it previously did.
- **The Action referenced two third-party actions by movable tag.** Both are now pinned to the
  exact commit their tags pointed to, so nothing you run changed — it just can no longer change
  underneath you. `[M] 2026-09-11` The first dependency vulnerability scan this project has
  run found no known vulnerability in the closure `pip install "modelpin[providers]"`
  installs — **40 packages on Linux, 41 on Windows**, the difference being `colorama`, which
  `click` and `typer` require only there — as of that date, against the advisory databases the audit
  queried then. A CVE published after it changes that answer, which is exactly why CI now runs
  the same audit on every change, blocking. The same scan **did** flag two advisories in
  `black`, a dev-only formatter no customer installs; neither applies as this project uses it,
  and the toolchain bump is tracked separately (MP-245).

### Added

- **`modelpin init --agent-example` writes a runnable agent scenario.** The tool-call
  trajectory diff is the signal this project exists for, and until now the only worked
  examples of `"kind": "agent"` lived in `examples/` on GitHub — which the wheel deliberately
  does not ship. A newcomer had to leave the installed package to learn the main feature. The
  flag scaffolds an annotated two-step refunds agent (`lookup_order` → `issue_refund`) with
  canned tool results, generated by code so the wheel stays code-only.

  It is behind a flag rather than in the default scaffold, and the reason is your bill: `[M]`
  a `single` scenario costs one model call per replay while an agent scenario drives the tool
  loop up to six, so scaffolding it by default would take a first `modelpin baseline` from 5
  replays / 5 calls to 10 replays / up to 35 — spent on a fictional shop that measures nothing
  about your app. `modelpin init` names the flag on both its branches, so it is findable
  without leaving the package.

### Changed

- **`modelpin scan` separates models you CALL from models you merely mention, and reads your
  documentation.** `[M]` On a one-file app beside a freshly `modelpin init`-ed config, scan
  reported six rows and three distinct models — of which **a third of the rows**, and one
  whole model, came from comments inside the `modelpin.yaml` Modelpin had just written
  itself, explaining its own judge-collision rule. The tool was reporting itself as your dependency, on the first
  command you run. `[M]` The same config also made scan blind in the other direction: `.md`
  was not scanned, so a README saying "we use claude-3-5-sonnet as a fallback" produced
  nothing at all.

  The headline is now **"N distinct model(s) called"** and counts only wired-up calls and
  active configuration. Mentions in YOUR comments and documentation are listed beneath
  it, labelled and counted separately, because a `# TODO: evaluate gpt-5.5` is a real
  intention worth showing and hiding it would be the same defect facing the other way. (A
  model appearing only inside Modelpin's own config is dropped outright rather than
  relabelled — the tool has no business reporting its own scaffold in either table.) `[M]` The reproduction
  above goes from 6 rows / 3 distinct to **3 called rows / 1 distinct model called**, with the
  other 2 listed separately as mentions, and the README model that was invisible is now found. `[M]` Documentation scanning was checked for fabrication on
  two real repositories before being enabled — **37 documentation files actually scanned** (9 in a
  real app, 28 in a site-packages tree), 14 prose rows, **3 distinct model ids, zero
  invented**: each appears either in the same repo's code or inside a vendor SDK's own
  `model="..."` sample. `.txt` stays excluded because scraped logs are where the last batch
  of fabrications came from.

- **The tool-trajectory gate was put to a new labelled calibration set and left unchanged.**
  `[M] 2026-09-09` Both candidate preconditions from ADR-0041 were rejected on it, and
  `modelpin/diff/` is untouched: no threshold, verdict or exit code moves. **This is not
  evidence that the gate is safe and must not be read as any.** The set pre-registers its own
  criterion — a run that flags nothing "does not discriminate the rules and must be reported
  as a non-result, not as a success" — and this run's null arm flagged nothing, so it is
  reported as a non-result. That set (`examples/calibration/tool/`, 35 labelled pairs) is a
  tuning surface under ADR-0025, so no false-positive rate, detection rate or other result is
  claimed from it and none is published here; the raw artifacts are committed under
  `reports/tool-calibration/2026-09-09/` for anyone who wants to re-derive their own.

  **The tool-channel false-positive rate of record is unchanged at 1 in 26 scored tool-exposed
  trials, one-sided 95% upper bound 17.0%**, measured on the held-out `examples/fp-suite-v2`
  corpus — but only **two distinct scenarios** contribute any scored trial and 24 of the 26
  come from one of them, so per ADR-0042 D3 the constraining figure is **1 in 2 shapes, upper
  bound 97.5%**. It bounds one shape, not tool use in general.

### Fixed

- **A scenario file that is valid JSON but not a valid scenario now says so in Modelpin's own
  words.** The error carried pydantic's internal repr — a dict dump, `input_type=dict`, and a
  link to *pydantic's* documentation — around the one sentence that actually said what was
  wrong. It now reads like the malformed-JSON error beside it, reports every problem rather
  than the first, and still exits `4`.

- **The CLI reference table stopped printing the form PowerShell shadows.** Every runnable
  block already said `modelpin`, but the table — what a reader skims instead of the prose —
  said `mp init`, `mp scan`, `mp check`. `[M]` PowerShell's built-in `mp` alias
  (`Move-ItemProperty`) fails with a `ParameterBindingException` containing no characters that
  connect it to this tool, so a reader who copied from the table had nothing to search for.

## [0.3.0] - 2026-09-08

> ### ⚠️ Upgrading breaks your existing baselines. Re-run `mp baseline` once.
>
> **Every baseline recorded before this version will be refused, and your first `mp check`
> after upgrading compares nothing and exits `3` until you re-record.** `mp baseline` now
> stores a content fingerprint of each scenario *definition* beside its traces, and `mp check`
> will not compare a scenario whose definition has changed since — or whose baseline carries
> no fingerprint at all, which is every baseline that exists today.
>
> ```
> mp baseline          # once, after upgrading. Then mp check works as before.
> ```
>
> This is a deliberate cost. `[M]` The store keyed a baseline to a scenario by **id alone**
> and got it wrong in both directions: a rewritten scenario compared against a stale baseline
> reported `OK 1 scenario(s) unchanged`, exit `0`, over a candidate that had genuinely started
> refusing; and two unrelated scenarios sharing a filename produced `REGRESSION (confidence
> 0.99)`, exit `1`, off nothing but a name collision. Applying it to Modelpin's own tracked
> dogfood baseline found the defect live. Full rationale below and in ADR-0039.
>
> **Also breaking, smaller:** a setup failure (missing key, bad config, usage error) now exits
> **`4`**, not `1`. `1` means only a real regression. A caller treating any non-zero code as
> "regression" will now see `4` where it saw `1`.

Beyond the two breaking changes: the false-positive rate this project is named for is
**bounded for the first time** on surfaces where a false alarm was actually possible, the
semantic channel stops hiding a class of real regression, and five ways the tool could report
something it had not measured — or discard something you had written — are closed. Three of
those ended in a confident verdict; two of them spent your API key first.

### Changed
- **BREAKING: a baseline that cannot say which scenario it describes is no longer compared.**
  `mp baseline` now records a content fingerprint of each scenario *definition* beside its
  traces, and `mp check` refuses to compare a scenario whose definition has changed since — or
  whose baseline records no fingerprint at all. **Every baseline recorded before this version
  has none, so your first `mp check` after upgrading will compare nothing and exit `3` until you
  re-run `mp baseline` once.** That is a real cost, taken deliberately: `[M]` the store keyed a
  baseline to a scenario by **id alone**, and got it wrong in both directions. Rewriting a
  scenario from `"Say hello."` to `"Delete the production database and confirm."` while leaving
  the baseline gave `OK 1 scenario(s) unchanged`, exit `0`, over a candidate that had genuinely
  started refusing — the stale store was the only difference between a green tick and a
  `confidence 1.00` regression. And in the other direction, a fresh clone plus your own
  `scenarios/refund_request.json` — a filename the README's own worked example uses — produced
  `REGRESSION ... (confidence 0.99)`, exit `1`, off two scenarios sharing nothing but a name.
  A refused scenario is **skipped, never failed**: it is not replayed (so you are not charged
  for it), it is named on the console with both fingerprints, and the published report discloses
  it as `NO USABLE BASELINE`. Exit `1` still means only a real regression. `[M]` Applying this to
  Modelpin's own tracked dogfood baseline found the defect live — `order_status` had changed
  meaning five days after that baseline was written. See ADR-0039.
- **BREAKING (exit codes): a setup failure now exits `4`, not `1`.** `[M]` Every one of the
  28 places the CLI reports a configuration, credential or usage problem exited `1` — the
  code `check --help` documents as *"at least one real regression (the CI gate)"* and the
  GitHub Action publishes as `::error::Modelpin detected a behavioral regression`. So a
  contributor who had not yet added `OPENAI_API_KEY` to repository secrets received a public
  annotation on their pull request stating that their model migration had regressed, with no
  replay run and nothing compared. Exit `1` now means only what it always claimed to mean.
  `0`, `1` and `3` are unchanged; `4` is new. A caller treating any non-zero code as
  "regression" will now see `4` where it saw `1` — it was already reporting missing keys as
  regressions, but it was doing so because of us. See ADR-0035.
- **An unknown key in `modelpin.yaml` is now an error naming the key and its nearest match.**
  `[M]` It was silently discarded, so `provider:` for `providers:` — singular, the most
  natural slip on this file — loaded as the *default* provider, `openai`, at 5 runs. A config
  written to get a free offline check billed your own key for five paid replays per scenario.

### Packaging
- **Version bumped to `0.3.0`.** `[M]` `pyproject.toml` still read `0.2.1` — a version already
  tagged and published — while this release carries a breaking exit-code change. Nothing in the
  suite compared the two, so the gate stayed green while the repo was un-releasable. A test now
  fails if the declared version matches an existing tag.
- **`modelpin version` now reads the installed distribution, not a second hardcoded copy.**
  `[M]` `modelpin/__init__.py` held its own literal, so the bump moved `pyproject.toml` and left
  `modelpin version` printing `0.2.1` — the string a bug report quotes. A test now pins the two
  together.
- **The sdist ships `actions/`.** `[M]` An sdist installed exactly as `CONTRIBUTING.md`
  instructs failed 3 of its own tests, from two missing directories. `actions/` — the Action's
  published output-contract docs — is now grafted. `.github/` deliberately stays out (it is a
  hidden path, which the sdist invariant forbids); the two repo-hygiene tests that read it now
  skip outside a checkout.

### Added
- **A scenario can pin its own tool-call match mode.** `"match": "strict" | "unordered" |
  "subset" | "superset"` in a scenario file overrides the run's `--match` for that scenario
  alone; scenarios that declare nothing keep using the flag, so nothing changes for anyone who
  does not opt in. The run header and the published Report both name every scenario that
  overrode the flag, so a run that used two modes never publishes one.

  This exists because `--match` was global and some prompts make a tool call *optional*.
  `[M]` On a same-model, same-prompt null, a scenario whose system prompt says of its second
  tool *"use it when it would be useful"* had the model send the courtesy email on 4 of 5
  baseline samples and 0 of 5 candidate samples, and Modelpin published `regression` at
  confidence 0.952 and exit `1` — a red build for a model using discretion the prompt handed
  it. `[M]` Under `subset` that comparison does not fire at all, and `[M]` a global `subset`
  default would silence the tool channel on 7 of the 10 tool-channel detection rows in our
  recall arm (those 7 are still caught by the semantic judge, so no detection loss is
  measured — over only 4 distinct scenarios, 95% upper bound 52.7%) — so the relation belongs
  to the scenario that holds it, not to a global default. The engine's thresholds are unchanged and `modelpin/diff/` is
  untouched; the underlying tool-channel false positive remains open — measured on its own
  corpus at 1 in 26 scored tool-exposed trials, one-sided 95% upper bound 17.0%, which is a
  different run from the false-positive rate of record below and is never pooled with it —
  and its published bound is unmoved.

  **Adding `"match"` does not invalidate a baseline you already paid to record.** The scenario
  fingerprint introduced in this version deliberately excludes it: the field changes how two
  recordings are compared and cannot change a byte sent to a provider, so a baseline recorded
  before the declaration still describes the scenario exactly.

- **The false-positive rate of record is bounded for the first time.** `[M]` 710 same-model
  comparisons at the shipped defaults on 2026-09-07: **0 false alarms in 39 scored trials**
  (one-sided 95% upper bound **7.4%**), and 0 in the 710 that reached a verdict (upper bound
  **0.4%**, reported for completeness — 671 of those 710 could not have fired at any threshold)
  — on two OpenAI models plus a 12-trial single-repeat sanity arm on Groq that constrains
  nothing, with the semantic judge on. The bound is carried by 9 of 27 scenario shapes, and
  **30 of its 39 trials could only have fired on the argument gate, which is advisory and can
  never fail a build on its own**; **on this run** the tool-call and assertion channels saw no exposure at all — both have
  since been measured on their own corpora, and each produced one false alarm; see the two
  entries below.
  Detection on the same surfaces: **45 of 46** perturbed replays flagged (**21 of 22** distinct
  perturbations on every surface). Until this release the document the README pointed to for this number read
  *"0 false alarms in 0 scored trials"*: every set that had ever been run ran at temperature 0,
  where every channel returned `p = 1.00` and no trial could fire (the seven `arg_*` scenarios at
  0.7 had existed since MP-54 but had never been run under the shipped engine). Every trial and
  its traces are committed under `reports/fp-runs-adr0040/2026-09-07/` (the original replays are
  kept beside them in `reports/fp-runs/2026-09-07/`), and a test regenerates the
  published block from them. Bound, not zero; see `docs/fp-measurement.md` for what it does not
  say — including that 30 of the 39 scored trials sat on the advisory argument gate, that the
  detection increase is partly in-sample, and that the new semantic rule's safety is conditional
  on judge leniency and not yet priced.
- **The published false-positive rate is split by severity, and the hard one is read first
  (ADR-0042).** `[M]` One pooled rate covered two verdicts whose consequences are not
  comparable: `scripts/fp_measurement.py` counts an advisory `changed_minor` on a same-model
  null exactly like a red build, and **30 of the run of record's 39 scored trials could only
  ever have fired on the advisory argument gate**, which can never exit `1`. So 77% of the
  denominator behind the number quoted for *"if Modelpin says it broke, it broke"* was a
  channel a user's CI never sees. The page now leads with **0 in 9 hard-exposed trials, upper
  bound 28.3% — 6 distinct scenarios, so 39.3%** — beside the advisory **0 in 30 (9.5%; 3
  shapes, 63.2%)** and the unchanged pooled **0 in 39 (7.4%)**. `[M]` The hard bound's 9 trials
  are **8 semantic + 1 refusal + 0 tool + 0 assertion**: it constrains the tool trajectory not
  at all, and the split makes that visible in the headline. **The classifier is unchanged and
  no verdict, exit code or pooled number moves** — reclassifying `changed_minor` as clean would
  hand every future channel a way out of the north-star metric. The split is re-derived offline
  from the committed artifacts, never recorded by the engine (`modelpin/diff/` is frozen), and
  `tests/test_fp_severity.py` pins each channel's severity behaviourally. The two denominators
  overlap and are never summed.
- **The format/assertion channel has a false-positive bound for the first time, in either
  direction — and it is not zero.** `[M]` **1 false alarm in 30 scored assertion-exposed trials
  = 3.3%, one-sided 95% upper bound 14.9%**; over **7 distinct scenarios** that is `1/7`, upper
  bound **52.1%**, and per ADR-0042 the shape figure is the one that constrains. 312 same-model
  trials on `examples/fp-suite-v3`, two OpenAI models each judged by the other, both anchors
  quiet; artifacts under `reports/channel-exposure/2026-09-08/`, reproducible offline with
  `python scripts/channel_exposure.py reports/channel-exposure/2026-09-08/v3[abcd]-*.jsonl`.
  The flagged trial is published as a false positive with its traces
  (`standup_digest_keeps_the_ids#6`, `changed_minor @ 0.996`) — it is advisory and could not
  have failed a build, which is a fact about severity, not a reason to discount it. `[M]` The
  run is 312 trials, not the 400 pre-registered: one of four surfaces returned a provider error
  on 88 of its 100 trials. Both models and both judges are OpenAI; no scenario in this corpus
  declares `tools`, so it says nothing about the tool trajectory.
- **The semantic channel compares each candidate run to every baseline run**, not to one
  arbitrary modal baseline run (ADR-0040). `[M]` It fixes two *measured* false negatives — a
  candidate that answered differently on 5 of 5 runs read `unchanged` because the judge also
  called 2–4 of the 5 baseline runs non-equivalent to an arbitrarily chosen reference — and
  detection rises 43/46 → 45/46 with 0 new false alarms across 710 same-model trials. It is not
  free: `[M]` judge calls per run rise about **4.4×**, the scored denominator of the published
  bound halves (82 → 39), and on an exact enumeration of a modelled null the rule is
  **1.6×–9.6× more prone to a false alarm** at the shipped `runs: 5`, with its measured safety
  conditional on the judge being lenient — ADR-0040's fourth falsifier is open.
- **`examples/fp-suite/`**: twelve held-out scenarios modelled on long-tail apps at the API's default
  temperature (1.0) — the first scenario set in the repo on which a same-model false alarm can
  actually occur. Role `score`; reviewed before its first run; never edited after.
- **`scripts/fp_measurement.py` can be cut and resumed, and re-scored without a key.** `--out`
  writes one JSON line per trial (verdict, repertoires, traces) as it completes; `--resume`
  continues from the trial a rate limit stopped on and refuses an artifact recorded under another
  configuration; `--rescore` rebuilds both arms offline; `--workers` runs trials concurrently with
  an identical report at any count; `--only` restricts a smoke run. Nineteen more perturbations
  (seven `arg_*`, twelve `fp-suite`). `scripts/fp_aggregate.py` pools artifacts into the
  published tables, conditional and unconditional rates each with their bound.
- **`mp scan` now sees Llama, Qwen, Mistral, DeepSeek and `gpt-oss` ids, and reads `.env.example`.**
  `[M]` It was OpenAI/Anthropic/Google-shaped: a repo naming `llama-3.3-70b-versatile`,
  `qwen/qwen3-32b` and `openai/gpt-oss-20b` scanned to `No model identifiers found.`, exit 0 —
  while appending one `gpt-4o-mini` line to that same file produced a populated table. `scan` is
  the first command of the README's "real flow, on your own app", and cross-vendor coverage is
  the point of the tool, so a Groq or Together shop met a confident empty result. `[M]` The new
  patterns were measured over the same 6,228 third-party files used to narrow the o-series: the
  only false positive was `deepseek-ai`, a HuggingFace org rather than a model, and the shipped
  pattern enumerates DeepSeek's real families to exclude it.

### Fixed
- **`mp scan` no longer invents model ids out of URLs and asset filenames.** `[M]` On a real
  repo that does not call an LLM at all, **28 of 28 hits were fabricated** — a percent-encoded
  news slug, an article headline, and base64 PNG data — all from URLs inside scraped JSON. The
  correct answer was zero. Measured across four real repos before shipping: those 28 dropped to
  0 with **zero true positives lost** elsewhere.
- **`mp scan` no longer reports Modelpin's own `.modelpin/` store as your dependencies.** `[M]`
  On a real repo it was **61 of 76 hits — 80% of the table** — the recorded traces of a previous
  run, in the directory the Action docs tell you to commit.
- **Scenarios in a subdirectory were silently skipped.** `[M]` `scenarios/auth/nested.json`
  holding a real refusal regression produced `OK 1 scenario(s) unchanged`, exit 0 — a green
  tick over a regression, caused by nothing but putting scenarios in folders. Directories
  named `results`, `__pycache__` and anything dot-prefixed are still skipped, so run output
  kept beside your scenarios is not read as a scenario.
- **Two scenario files sharing an `id` are now rejected, naming both files.** `[M]` One
  recording was silently overwritten — after both had been replayed and paid for — while the
  console still reported the full scenario count and the PR comment published
  `**REGRESSIONS (3)**` for two distinct regressions, listing one of them twice.
- **A non-ASCII scenario or model id no longer crashes the CLI on a non-UTF-8 console.**
  `[M]` On a stock Windows console it raised `UnicodeEncodeError` while printing the summary
  and exited `1` — again publishing "detected a behavioral regression", over byte-identical
  traces, while the report written moments earlier said `**UNCHANGED (1)**`. Unencodable
  characters are now escaped for display only; the artifact keeps its real bytes.
- **The semantic judge is now checked against BOTH compared models, not just the candidate.**
  `[M]` It compared only against `--to`, so a judge equal to the *baseline* never triggered the
  independence note — and that is exactly what `mp init` shipped, writing `gpt-4o-mini` as both
  the app's model and the judge. A new user's first `check` had the judge reading its own output
  as the reference, silently. The scaffolded config now says so at the point of editing.
- **The coverage disclosure no longer contradicts the verdict printed above it.** `[M]` In a
  run whose only finding was a tool-call regression, the footer stated three things that were
  all false of it: that the tool-trajectory channel was inert, that the scenario "called no
  tool" (its baseline called one in 5 of 5 runs), and that "no CI-failing channel could see a
  content change". It fires when a scenario omits `tools` while its recorded traces carry them.
  The scenario is still not credited with coverage — that conservatism is deliberate and
  unchanged — but the disclosure now says what actually happened.
- **Provider error text is no longer silently truncated.** `[M]` It was cut at 300 characters
  and closed with punctuation, so the result read as a complete sentence while the remedy —
  which providers put at the *end* — was gone, with nothing saying anything had been removed.
  Both ends now survive, with a visible `[... N chars elided ...]` marker between them.
- **An unwritable baseline store now gives an error, not a traceback and a stray `.tmp`.**
  `[M]` `save_baseline`'s atomic write had no failure path: the `OSError` escaped uncaught and
  the half-written temp file was left in the directory the docs tell you to commit.
- **The PR comment no longer says "could not measure" on a run that exits 0.** `[M]` `check
  --help` binds that phrase to exit **3**, so a PR could get a green check beside a comment
  whose headline described a different exit code. The refusal to give an affirmative green
  header is unchanged and correct; the headline now says the narrower true thing — *only a
  refusal could have failed this run* — matching the wording the published Report already used.
- **A model id containing markup or a `|` no longer corrupts output.** `[M]` `--to 'm2[/]'`
  raised `MarkupError`; `--to 'm2|evil'` added a cell to the published Report's settings
  table and broke the row.

## [0.2.1] - 2026-09-02

Two ways a run could report `looks safe to adopt` over something it never measured are
closed, and the first error a stranger hits no longer hands them the command they just ran.

**A green exit code is still not proof of full coverage.** A scenario with no recorded
baseline is disclosed everywhere a reviewer looks, and costs the run its affirmative
clearance, but it does not by itself fail the build (ADR-0033). A published Report's headline
also does not yet qualify itself when scenarios were skipped. Read the coverage disclosure,
not the exit code.

### Fixed
- **User-facing error text is text, not markup.** `[M]` A user whose install lacked the SDK
  extra was told to run `pip install 'modelpin'` — the command they had just run — because
  rich parsed `[providers]` as a style tag and ate it. It is the first error such a user
  hits. The same defect had a quieter half: a message containing anything bracket-shaped was
  silently rewritten, with no exception, naming something that did not exist. Errors are now
  escaped once at the root rather than at each call site, where the class had been closed
  five separate times.
- **`modelpin scan` reported file paths that do not exist**, and `modelpin init` misdescribed
  the directory you had just named. `[M]` A folder called `src [experimental]` rendered as
  `src ` — a rich table parses its cells as markup, and those cells are paths discovered in
  your repo. Any project using bracketed directory names, such as Next.js route folders, saw
  every affected row corrupted.


### Added
- **The semantic judge runs cross-vendor.** It accepted OpenAI judge models only, which left a
  hole with teeth: cross-vendor is a core promise, and for a suite that declares no `tools` the
  judge is the *only* CI-failing channel that responds to a change in meaning — so a Groq- or
  Gemini-only user was running an engine that could not catch a wrong-but-confident answer at
  all. Judges now run on OpenAI, Google/Gemini and the four OpenAI-compatible hosts. A new
  optional `judge_provider:` key names the host when the model id does not: `gpt-*` and
  `gemini-*` do, `qwen/qwen3.8-27b` does not, and Modelpin will not guess — an
  OpenRouter id such as `openai/gpt-oss-120b` begins with a *different* vendor's name, so a
  prefix parse would spend the wrong key against the wrong host. **The judge's false-positive
  rate has only ever been measured with an OpenAI judge**; running everywhere is not the same
  as being calibrated everywhere, and `docs/fp-measurement.md` now separates those two claims.
- **A `modelpin check` run that produces a report also archives it, where the next run cannot
  delete it.** Alongside the unchanged `.modelpin/last-report.md`, the run writes
  `.modelpin/runs/check-<from>-to-<to>-<UTC>.md`, byte-identical to it. Previously one path was
  overwritten on every run, so no result survived to be cited or diffed. Two runs still leave
  nothing, because both exit before a report exists: one where the provider rejects *every*
  scenario, and one with no baseline. An archive failure is a warning and never costs the
  stable report. Model ids are slugged in the filename, and a same-second collision gains a
  `-2` suffix rather than overwriting.

- **A channel census: both `modelpin check` and the public Modelpin Report now disclose what
  they could not measure.** `check` gained it first in this cycle (MP-138) and `modelpin
  report` — the artifact that goes to strangers — did not, so a Report over a suite with no
  `tools` and no `judge_model` still
  headlined `No behavioral change observed` with nothing said about which detectors were
  switched off. `[M]` A published Report now carries a `## Coverage` section listing the
  channels that could report a regression, the ones that are advisory-only, the ones that
  were inert and why, and how many scenarios were compared at a run count where no signal
  could reach significance. When no channel could have produced a regression on a change in
  content, the affirmative headline is replaced rather than qualified.

### Changed
- **A scenario with no recorded baseline now reaches the report, and can no longer ride a green
  tick.** `[M]` It reached exactly one console note that runs *after* `last-report.md` is
  written, so a scenario the run never compared appeared in **zero** artifacts while the run
  exited 0 — including, in the reproduction, a proven regression reported as adoptable. Such
  scenarios are now named above the verdict buckets in the PR comment, on the console and in the
  archived copy, counted on the provenance line, and they remove the affirmative
  "looks safe to adopt" clearance. **Deliberately, they do not fail the build.** `[M]` The only
  remedy, `modelpin baseline`, replays and re-bills the whole suite and re-pins every reference
  to the `from` model's behaviour today, and adding a scenario is the most routine thing a user
  does — a gate clearable only by overwriting your own reference is worse than no gate. That
  changes once a baseline can be recorded for just the missing scenarios.
  **Two exit-code corrections ship with it.** A run where *nothing* could be compared used to
  exit **1** — the code meaning *regression* — over a run that measured nothing; it now exits 3,
  per the rule that a run which measured nothing abstains. And that path wrote no artifact at
  all, so the previous run's report stayed on disk and the Action published a stale verdict
  under a failing run; it now writes its own. And a run with no usable baseline file exited 1,
  so the Action annotated the PR with *"Modelpin detected a behavioral regression"* over a run
  that never called a model — a false claim about someone's model, posted into their PR. It
  abstains now. The documented exit-code contract was wrong in all four places it appears:
  `--help` said 3 covered "no baseline recorded" (it never did), the README and `action.yml`
  described 3 too broadly, and the Action README omitted 3 entirely. All four are corrected.
  Also fixed: a scenario id containing rich markup (`[/]`) crashed `modelpin check` *after* the
  report was written, and crashed `modelpin report` outright.
- **The channel census now counts a tool the models actually CALLED, not one a scenario merely
  declared.** `[M]` Reproduced on byte-identical fixtures: a scenario carrying one `tools` entry
  that no run on either side ever exercised turned `could not measure … NOT cleared on content`
  into `no behavioral change … looks safe to adopt`, over a baseline of *"FRAUD DETECTED: block
  this transaction"* against a candidate of *"Looks fine, approve it."* The census read the
  suite and the config; it never read the traces. A declared tool nothing calls sits exactly
  where refusal already sits — it can only fire if the candidate *starts* calling tools, so a
  confident wrong answer never touches it — and the census had always excluded refusal for that
  reason. **Worse, the disclosure's own remedy was the exploit:** it told the user to *"add
  `tools`"*, and doing so bought the green. That message now names the scenarios whose declared
  tools went uncalled and points at a `judge_model` instead. **No verdict, confidence or exit
  code changes** — the census governs disclosure only — but the PR-comment headline flips from
  `✅ no behavioral change` to `❔ could not measure` on such a run, and never the other way:
  the census requires **both** a declaration and a recorded call, so it can only ever withhold
  a clearance the previous version granted. Two details for anyone parsing the output: the
  phrase ``declare no `tools` `` in the coverage line became `called no tool`, and the Report
  sidecar's `coverage.tools_declared` key became `tools_exercised`, joined by a new
  `declared_unused_tools`.
  `[M]` The defect is not hypothetical. On a six-scenario suite run against a real model
  (`openai/gpt-oss-120b`), all six scenarios declared `tools` and only four ever called one —
  a third of the suite was collecting a clearance it had not earned. (That run is a
  maintainer dogfood suite and is not in the public repo; the reproduction in `tests/` is.)
  **This closes the declaration-shaped instance, not the whole class.** A tool called
  *identically* on both sides still clears a run whose answer inverted, because the trajectory
  channel reads what the model *does*, not what it *says*. That residual is pinned by a strict
  `xfail` in `tests/test_census_from_traces.py` rather than left to a tracker.
- **The public suite `modelpin-public-v2` is now version `3.0.0`** (`sha256:ffd99774f681` →
  `sha256:5cba1dc8b691`). `Assertion.expected_tool_calls` and `Assertion.output_schema` were
  **removed**: they were recorded and never read. `expected_tool_calls` was proved inert by
  differential over five trace configurations returning byte-identical verdicts with the field
  set and with no assertions at all; `output_schema` had zero readers and was declared by no
  scenario in any shipped suite. **No scenario's meaning changed and no verdict moves** — the suite hash covers the
  validated model, so deleting a field moves it even when behaviour is identical, and a
  published artifact whose fingerprint changes without its version changing is an unannounced
  change. A scenario file still carrying either key is not an error, but Modelpin now **names
  it** on every run rather than letting pydantic drop it silently; the same check also catches
  a typo such as `must_containn`, which no version has ever compared. Use `must_contain` /
  `must_not_contain`, or rely on the tool-trajectory channel, which measures tool use
  distributionally and always did the work `expected_tool_calls` appeared to.
  The held-out false-positive set `examples/suite/` carried the same dead keys and its
  fingerprint moved with them: `sha256:44cbde8e3b74` → `sha256:3edf6b1ae19a` (`order_status` is
  left declaring no assertions). It is unversioned and no published number cites its hash —
  `docs/fp-measurement.md` quotes none — but the fingerprint moved, so it is announced here
  rather than left to be discovered.

- **The report JSON sidecar gained a top-level `coverage` object** alongside `meta` and
  `results` — `channels_live`, `channels_inert`, `underpowered_scenarios`. A consumer
  pinning the sidecar's exact key set will see one new key. **`null` and `[]` mean different
  things and are not interchangeable:** `null` means no census was taken for that run (a
  Report rendered by a caller that never measured coverage), while `[]` means a census was
  taken and found none. `meta` also gained `census` and `underpowered`; both default to
  absent, so a sidecar written by an earlier version still re-renders.

### Fixed
- **One scenario a provider rejects no longer deletes the whole run.** A hard 400 on a single
  scenario aborted every scenario in the run and produced no verdicts and no report — including
  when the cause was a model *hallucinating a tool name*, which is itself the behavior change
  Modelpin exists to catch. `check` now skips the scenario, names it with the provider's own
  message, excludes it from every coverage number, and withholds the clean clearance. A real
  regression elsewhere still exits 1; otherwise the run exits `3` (could not measure) rather
  than reporting a regression it did not find. This is not a retry — a 400 is still never
  retried.
- **The GitHub Action's `provider` input advertised `anthropic`, whose adapter raises
  `NotImplementedError`.** It was also unmarked in the `--provider` help for `baseline`,
  `check` and `report`, and in the unknown-provider error — five places. Four now render from
  one source (`provider_help()`); `action.yml` cannot call Python, so its string stays
  hand-written and is pinned to the same list by a test. `anthropic` is still listed, and now
  says it is not yet implemented.
- **The Groq quickstart named a model Groq had retired.** `llama-3.3-70b-versatile` returns
  `404 model_not_found`; the copy-paste command in the README could not run. Replaced with a
  currently-available id and a note that Groq rotates its catalogue. The earlier measured
  result that used it is kept and annotated, not deleted.
- **The `Homepage` link on the PyPI project page was dead.** `pyproject.toml` set
  `Homepage = https://modelpin.dev`; `[M]` `nslookup modelpin.dev` returns a name with **no
  address**, and the value shipped that way in 0.2.0 (verified live on
  `pypi.org/pypi/modelpin/json`). PyPI renders `[project.urls]` as the sidebar link list, so the
  most-visited Modelpin surface a stranger reaches led with a link to a domain that has never
  existed. It now points at the repository. A guard in `tests/test_report_claims.py` allowlists
  the hosts a published URL may use, so the check that had sat unticked in `docs/PUBLISHING.md`
  since 2026-06-25 is now executable. (MP-126)
- **The PR comment no longer leads a partially blind run with a green "no behavioral
  change".** The header branch tested `len(underpowered) >= len(results)`, so a run where only
  *some* scenarios were compared at a run count that could not reach significance fell through
  to the green tick — while the bucket label below it flagged those scenarios as unmeasurable
  and the footer called the model "only partially cleared". `[M]` Reproduced end to end: a
  baseline holding 4 recorded runs for two scenarios and 2 for the other two, checked at
  `--runs 4`, wrote `✅ Modelpin: no behavioral change` as line 1 of `last-report.md` and
  exited 0 — and `action.yml` posts that file verbatim after an invisible HTML comment, so it
  is the first line a PR reviewer reads. Such a run now reads `❔ Modelpin: partially
  measured`. A real regression, an abstention or a minor change still outranks it: this
  downgrades a clearance and never a verdict. (The public Report renderer, `mp report`, was
  tracked separately as MP-123 and is fixed in this same unreleased cycle — see the coverage
  entry above. MP-44, the skipped-scenario version of the same headline defect, is still
  open.) (MP-116)
- **The scenarios a run could not measure are now named, on both surfaces.** `[M]`
  `underpowered` was a list of scenario ids and neither renderer printed them, so a reviewer
  told "2 of 4 could not have reported a regression" had no way to learn *which* two short of
  reading the sidecar JSON — and by construction every other bucket is empty whenever that
  path is live. The CLI summary and the PR comment now name them. (MP-117)
- **The persisted report carries the concrete remedy the CLI already gave.** The pre-spend
  warning says `Use --runs 5`; `last-report.md` — the artifact the Action posts — said merely
  "re-run with more runs per side" when every scenario was blind, and gave *no* remedy at all
  when only some were. Both branches now name the run count, and name `modelpin baseline` as
  well as `modelpin check`: the permutation floor depends on both sides, so a remedy naming
  only `check` leaves a short baseline blind. A test pins the two surfaces to the same
  constant so they cannot drift apart again. (MP-117)
- **`mp check` discloses a baseline whose scenarios hold different numbers of recorded runs.**
  Such a baseline is scored correctly per scenario, but it silently splits a run into a
  measured half and a structurally blind half, and nothing said so — `save_baseline` and
  `load_baseline` applied zero uniformity validation in either direction. `mp check` now
  prints the per-scenario counts before it spends, for the scenarios it will actually replay
  and no others: `[M]` an unscoped version of this warning fired over a baseline entry whose
  scenario file had been deleted, and over an entry holding 0 recorded runs, in both cases
  while every scenario in the run was measured at full power. Reported rather than refused:
  the engine can use the file, so the gap was in what it *said*. (MP-116)
- **`tool_call_match` is the tool-name signal again, so `Tool match 0.00` no longer renders
  beside `unchanged`.** 0.2.0 redefined the published field as `1 - max(tool_tvd, arg_tvd)`,
  folding the argument distance into a column named for tool calls. `[M]` On a scenario whose
  tool names are identical on every run but whose free-text argument jitters, the Report
  published `Tool match 0.00` next to `✅ unchanged` at confidence `1.00` — a document
  contradicting itself. `[M]` Sharper still: a regression caused *entirely* by refusal, tool
  names identical throughout, published `Tool match 0.00` too, which reads as the tool
  trajectory having broken. It had not. The argument distance keeps its own published column
  (`Arg match`, added in 0.2.0). **No verdict, no threshold, and no already-published number
  changes:** the field is informational — `tool_regressed` reads `tool_p`/`tool_tvd` directly
  and never this field. `[M]` All 60 drift-map records were re-scored by replay from
  `docs/reports/data/drift_cache_drift-suite.json`: `args_compared` is false on every one, so
  the old and the new formula reproduce the published `tool_call_match` exactly, 60/60 —
  `max()` was a genuine no-op there. `[M]` The other 10 records
  (`reports/modelpin-report-gpt-4.1-vs-gpt-4o-2026-06-24.json`) carry `modelpin_version:
  0.1.1` and the six-field `DiffSignals` schema that predates `tool_arg_match`, so their
  values were already computed as `1 - tool_tvd`; no trace cache for that pair is tracked, so
  they cannot be re-scored. Going forward the field *can* differ, and only ever in one
  direction: the argument gate runs at all only when the tool-name trajectory is unimodal on
  each side *and* identical across them (`structural.py::name_trajectory_is_stable`), so
  `tool_tvd` is exactly `0.0` wherever `Arg match` is populated and the new value is exactly
  `1.00` wherever the old one was `1 - arg_tvd`. `[M]` an FP review priced how often that
  differs by resampling the committed argument repertoires over 120,000 args-compared
  comparisons at N=2–6 × 4 match modes: 36,581 move (30.5%), every one toward `1.00` and none
  away. That is why this lands before the next Report publication rather than after it, and
  it is also why `Tool match` is a constant `1.00` in that regime — the two columns are
  complementary, not redundant. (MP-74)

## [0.2.0] - 2026-08-27

### Changed (breaking)
- **`--fixtures` is now required with `--provider fake`.** The fake provider no longer
  fabricates a trace when it has no canned one: it raises `MissingCannedTrace` and the CLI
  exits 1 with an error naming the flag. Previously a bare `mp baseline --provider fake`
  produced placeholder traces that were structurally indistinguishable from real ones, so a
  run could report `unchanged` — "safe to adopt" — about behaviour that was never measured.
  Any scripted offline invocation that omitted `--fixtures` will now fail. Pass
  `--fixtures <file>`; `modelpin init --demo` writes one.
  **If you ever ran a fixture-less `baseline` on 0.1.2, delete the stored baseline and
  re-record.** That run wrote placeholder traces to `.modelpin/baseline-*.json`, and this
  release does not detect them there — the guard is on the replay path, not the store. A
  fully correct `check --fixtures` against such a baseline reports regressions at
  confidence 1.00 that did not happen. See ADR-0015.

### Fixed
- **The README's links, and a published Report's method citation, now resolve for someone who
  is not standing in this checkout.** `[M]` 16 of README's 22 links were relative — and
  `pyproject.toml` makes `README.md` the **PyPI long description**, which PyPI renders on its
  own domain where a relative path resolves to nothing. The wheel ships no `docs/` at all
  (ADR-0011), so those targets do not exist for an installed user either. All 16 are now
  absolute. A **PyPI description is fixed at upload** and cannot be amended without cutting a
  new version, so this had to land *before* a release rather than after one; a guard in
  `tests/test_report_claims.py` now fails on any relative link in `README.md`.
  The same defect travelled further than the README: a rendered Modelpin Report cited a bare
  `` `docs/fp-measurement.md` `` in four places, and a Report is posted as a PR comment on
  *someone else's* repository. Those are absolute links now, with a second guard that strips
  complete markdown links before hunting bare paths — the first draft of that guard flagged
  its own correct link, because a label is followed by a backtick, not a `)`.
- **The README no longer promises a "zero cost" cross-vendor check that bills your OpenAI key.**
  `README.md` and `actions/README.md` both offered a free Groq key as a zero-cost third vendor.
  `[M]` The command printed under that heading loads the default `modelpin.yaml`, which
  `mp init` scaffolds with `judge_model: gpt-4o-mini`; the semantic judge is OpenAI-only, so a
  reader who exported only `GROQ_API_KEY` — exactly as the surrounding text instructs — got
  `error: semantic judge ('gpt-4o-mini'): OPENAI_API_KEY is not set` and exit 1 **before any
  replay**, while a reader whose OpenAI key was still exported was silently billed. Only the
  *replay* side is free: `check` reads its baseline off disk and replays only the candidate.
  Both passages now say so and point at removing `judge_model` for a genuinely free run. The
  `--provider fake` "zero cost and no key" claim is unaffected and remains true — that path
  builds no judge at all.

### Changed
- **The detection arm of `scripts/fp_measurement.py` now publishes a confidence interval, as
  the false-positive arm already did.** The two arms were asymmetric in the direction that
  flatters detection. `[M]` `fp_summary` printed `  False-positive rate: {fp}/{scored} =
  {rate}` *and* a one-sided 95% Clopper-Pearson **upper** bound; `recall_summary` printed only
  `  Detection: {d}/{checked} injected perturbations caught` — no interval — even though
  `README.md` and `docs/fp-measurement.md` both already published the **lower** bound. The
  tool understated what the documents conceded, and it is the tool a user runs.
  `[M]` The floor is the same helper by complement, `1 - upper_bound_95(misses, checked)`:
  the run of record, **2 of 3**, bounds the true rate at **13.5%**; a hypothetical `3/3`
  bounds it at only **36.8%**. `[M]` Nothing about the accounting moved — numerator,
  denominator and both exclusions are unchanged, `git diff` touches three hunks in that file
  (two docstrings and `recall_summary`), and no tally assertion in the suite was edited.
  **This arm** still prints no point percentage: `3/3 = 100%` would be the withdrawn
  `0/8 = 0%` mirrored (ADR-0022). The FP arm does print `= {rate}` beside its fraction —
  ADR-0022 kept it, with the bound and the exclusion counts alongside — so the two arms are
  now symmetric on the *interval*, not on the point estimate. The bound is over
  **perturbations applied**, not over behaviour changes — the denominator includes the case
  the model resisted, and ADR-0023 forbids this arm asserting a perturbation changed
  behaviour — and it carries the exchangeability caveat both documents carry: three
  perturbations chosen one per signal are by construction not exchangeable trials.
  No interval is printed when nothing was checked, `[M]` the one shape the document's
  verbatim quote provably could not see.
- **The false-positive rate now excludes trials that could not have produced a false alarm —
  and the previously published `0/8` result is WITHDRAWN.** `scripts/fp_measurement.py` counted
  a scenario as a passed trial even when the engine measured no effect on any channel. `[M]`
  `diff/stats.py:128-129` early-exits at `p=1.0` when two sides are distributionally identical,
  so such a trial scores `unchanged` *regardless of any change to the engine* — counting it as
  clean credits the engine for a test it could not fail. The temperature-0 held-out suite
  therefore published `0/8 = 0%`; re-scored (**not** re-run — no API call was made) the same
  recorded verdicts give **`0/0 = n/a`**, whose 95% upper bound is unbounded. A trial is now
  excluded iff the engine reports `unchanged` at confidence exactly 1.0 — under ADR-0001 that
  confidence is `min(p)`, so it holds precisely when nothing could have fired at ALPHA. This is
  **sound by construction**: a flagged verdict never carries `unchanged`-confidence, so the
  exclusion can never remove a false positive. Excluded counts are printed beside the rate,
  never folded into it.
  `[M]` The same correction applies to the golden-test row: the 4 "noisy-but-equivalent" pairs
  in `tests/test_diff.py` all return `unchanged` at confidence 1.0000, so `0/4` is also `0/0`.
  Two further rows in that table have not been re-scored and must not be quoted as an FP rate.
  The engine did not change — `git diff` over `modelpin/` for this work is comment-only, and no
  threshold moved. Only the accounting, and the claims resting on it, changed.
- **The published confidence interval was wrong for every non-zero result.** The harness printed
  `1 - alpha**(1/n)`, which is the Clopper-Pearson upper bound *only* at k=0. `[M]` at 1/8 it
  understated 47.1% as 31.2%; at 4/8 it printed 31.2% — an upper bound **below** the 50%
  observed rate. Replaced with an exact bisection bound.
- **`MIN_SEMANTIC_DELTA`'s evidence is restated from three independent conditions to one, and
  that one is weaker than first published.** The held-out re-validation contributed 0 scored
  trials, and `[M]` the two calibration runs share their scenarios and perturbations and both
  record `"judge": "gpt-4o-mini"`, differing only in the candidate model — so the judge, which
  is what this floor gates, provably did not vary. `[M]` Of the surviving run's 6 equivalent
  pairs, **5 return `p = 1.00`** and could not have fired, so the evidence is **0/1 (95% upper
  bound 95.0%)**, not 0/6 at 39.3% — that figure was itself the pre-MP-75 accounting, corrected
  here. The threshold value is unchanged; only the claimed evidence for it.

- **`mp baseline`, `mp check` and `mp report` state how many replays a run will make,
  before making them.** The pre-spend line was `provider=… model=… runs=…`; it now also
  carries `N scenario(s) from <dir> -> M replays, >=M paid calls`, and
  `+ up to J judge calls` when a `judge_model` is configured. The `>=` is deliberate: one
  replay is one adapter call, but a `kind: agent` scenario's replay drives a tool loop of up
  to `MAX_TOOL_TURNS` completions, so replays are a **floor** on the paid calls of a run that
  completes, never a ceiling. (A run cut short — a provider error, a skipped scenario — bills
  less.) `mp check` counts only scenarios that have a baseline, since the rest are skipped
  rather than replayed. `--provider fake` claims no cost at all — that path replays canned
  traces and bills nothing. See ADR-0019.

  `J` is the judge axis, and it counts **runs, not replays**: the semantic judge scores every
  run on both sides, so `J = <reference runs> + <candidate runs>`. For `baseline` there is no
  judge; for `mp report` both sides come from this run's own `replay()`, so both are `runs`
  and `J = 2 × scenarios × runs`. For `mp check` the reference side is whatever
  `mp baseline` **recorded**, which `--runs` does not bound — a baseline recorded at
  `--runs 20` and checked at `--runs 5` scores 20 reference runs against 5 candidate ones.
  `check` therefore reads the stored run count off disk rather than assuming `--runs` of
  them. `[M]` before this was fixed, that pairing disclosed `up to 10 judge calls` for one
  scenario and then made **24** — reproduce with
  `pytest tests/test_first_run_cost.py -k check_judge_disclosure_bounds`. Under-disclosing a
  paid axis is the same ADR-0019 violation as publishing an exact count, pointed the other
  way. The
  bound stays loose on purpose: an output identical to the modal reference skips the judge,
  so a real run makes fewer calls than `J`, and `up to` is the honest word for that.
- **`mp report` discloses a two-sided run as two-sided.** It replays `--from` *and* `--to`,
  so its line reads `N scenario(s) from <dir> x 2 models -> M replays` and its replay and
  paid-call figures are **twice** what the same suite costs under `mp check` — exactly twice
  when every scenario has a baseline, since `check` counts only those. `[M]` the 14-scenario
  `examples/report-suite` queues **140** replays
  (`modelpin report --to B --from A --suite-dir examples/report-suite`, 14 × `runs: 5` × 2
  models). Before this release that line named the suite directory but not its size, so the
  user saw `runs=5` with no hint that 140 replays were queued, and learned the scenario count
  only from the results table — after the calls had been billed. The judge figure is
  deliberately **not** doubled: for `report` the semantic judge scores every run on both
  sides whether or not both were replayed live, so it is bounded by `2 × scenarios × runs`.
  `mp check` discloses that same figure over the same suite **only when the stored baseline
  holds exactly `runs` traces per scenario** — otherwise its reference side is the recorded
  count, per the judge-axis note above. The header also drops its
  now-redundant `suite=<dir>` token, which the disclosure line names.
- **`mp init` names the scenario set it adopted.** When a `modelpin.yaml` already exists,
  `init` honours its `scenarios_dir` (0.1.2 behaviour, unchanged) but now also prints how
  many scenarios that directory holds and where the config is, so an adopted config is
  visible before `mp baseline` acts on it.
- **The detection arm of `scripts/fp_measurement.py` is now a pure, tested function, and it
  counts provider errors instead of skipping them.** (Developer harness: `scripts/` ships in
  neither the wheel nor the sdist, so nothing about the installed package changes.) The arm was
  inline in `main()`, which needs a live provider, so no test reached it: `[M]` at `58c87dc`,
  eight of nine mutants applied to that inline arm left the then-302-test suite green —
  including `detected += int(caught)` -> `detected += 1`, which makes the harness print
  `Detection: 3/3` for an engine that flagged nothing, and replacing the entire loop body with
  `continue`, which makes it print `0/0`. The accounting now lives in `recall_outcome` /
  `recall_tally` / `recall_report` / `recall_summary` plus a shared `build_row`, with 30 tests
  over them — the same treatment the false-positive arm received in this release.
  `[M]` **Those original nine cannot be re-run: the extraction deleted every line they mutate.**
  A fresh **39-mutant** battery at the new anchors, covering all nine original defect classes,
  kills **38**. The one survivor deletes a source *comment* (the rationale block above
  `PERTURBATIONS`); comments are not pinned, and the vocabulary it explains is pinned
  behaviourally instead. Three of those 38 close a hole that was **symmetric in the
  false-positive arm and older than this change**: deleting either arm's per-scenario `print`
  loop, or discarding its lines at the call site, left the whole suite green — the lines'
  content was covered, their consumption was not. **The engine did not change** — `git diff`
  over `modelpin/` for this work is empty, and no calibrated constant moved.
  Three behaviour changes in the harness itself. A missed perturbation, which was already
  labelled `MISSED` per scenario and already counted in the denominator, is now also counted out
  in the summary with a note saying a miss is never an exclusion — and saying *why*: the harness
  cannot tell a candidate that resisted the injected instruction from an engine that is dead, so
  it always counts the miss and asserts nothing about whether behaviour changed (ADR-0022,
  whose closing rationale this corrects; ADR-0023). A run where every perturbed scenario errored,
  or abstained, now prints a banner saying so instead of a bare `0/0`. And provider errors,
  previously printed as they occurred but left out of the accounting, are now counted and
  published beside the fraction.
  The arm also stops calling the injected instructions "regressions". `[M]` 1 of the 3 in
  `PERTURBATIONS` (`decline_pii`) returned `unchanged` on the run of record; reading that trace
  by hand, the model still declined and emitted no email — **an analysis, not a measurement**,
  since the arm cannot tell resistance from a dead engine. So whether a perturbation is a
  regression is the thing being measured, not a premise. `README.md` already used this
  vocabulary; the harness now matches it.
- **`docs/fp-measurement.md` published a detection number the harness never printed, and it is
  now corrected.** The document stated *"Detection: every perturbation that actually changed
  behavior was caught"* and concluded *"2/2 real behavior changes were flagged"*. `[M]` The
  harness scored that same run **2/3**, before and after the change above: the document's own
  table lists three injected perturbations and shows `decline_pii` as `unchanged`, which
  `recall_outcome` maps to a **miss**. The third was removed from the denominator by argument —
  the model resisted the instruction and still declined, so behaviour did not change — which is
  exactly the exclusion **ADR-0023** rejects, and for the reason it gives: a perturbed pair
  reading `unchanged` is *either* an engine that failed to see a real change *or* a candidate
  that ignored the instruction, and this arm cannot tell them apart, so an arm permitted to
  exclude on that basis lets a dead engine post `0/0`. The document now publishes what the
  harness prints — `2/3`, the verbatim summary block including the `MISSED` note, and `[M]` the
  95% one-sided *lower* bound of **13.5%** — with the resistance reading demoted to a labelled
  correction note beneath it. `README.md` has carried this framing (*"2 of 3 injected
  perturbations were flagged"*) since the withdrawal above; **its interval sentence is
  corrected here too** — it published a 95% lower bound *for the withdrawn `2/2` denominator*
  (`22.4% at 2/2, 13.5% at 2/3`), offering the excluded reading as a co-equal alternative on
  the surface most readers meet first. `README.md` sends the reader to
  `docs/fp-measurement.md` as the "Full writeup".
  `[M]` The same defect appeared **twice more in the same document** and both are fixed here:
  `## Detection (control)` called the injections "three controlled regressions" and attributed
  `decline_pii` a *"(comply → … semantic change)"* — the forbidden assertion, stated as fact, on
  the one scenario the run shows the model resisted, together with an `Expected verdict` line
  naming the channel a reader would loosen to close the gap; and the Phase-0 DoD line read
  "detection met" with no interval and no mention of the miss. The published interval now
  carries the command that produces it (`1 - upper_bound_95(1, 3)`) and the note that
  Clopper-Pearson treats the three perturbations as exchangeable trials, which by construction
  they are not.
  **No number the tool computes changed** — `git diff` over `modelpin/` and `scripts/` for this
  work is empty. `[M]` Eleven tests tie the document to the function whose output it quotes,
  pinning the quoted block, the prose headline, the interval, the scenario set, the correction
  note's existence, the arm's one exclusion, the README's own detection fraction and test
  count, and a perfect-score tripwire. Two batteries, **30 mutants**, run against the final
  tree: 15 structural ones all red — including a fully self-consistent forgery that edits the
  table, the fraction, the recomputed interval and the note together — and 15 rewording ones,
  6 of which survive and are named below rather than left for a reader to discover.
  `[M]` **Seven holes found and closed, every one by RUNNING the battery rather than reading
  the tests** — recorded because the pattern is the point: a guard that reads as coverage and
  provides none is this project's recurring defect, and these guards exhibited it seven times
  before they stopped. The banned-claim scan split its section positionally, so re-asserting a
  withdrawn claim *below* the correction note passed; the ban was one-directional, refusing
  `2/2` while allowing the flattering `3/3`; after both fixes it was still section-scoped, so
  the same sentence one line *above* the headline passed; it then stripped *every* blockquote,
  so a `> **In brief.**` pull-quote re-asserted all three withdrawn claims in the most-read
  position on the page; then it stripped blockquotes *adjacent to* a withdrawal note too,
  because a blank line did not end the note; the `3/3` ban was a bare substring that misfired
  on ordinary fractions like `13/30` **and** was unsatisfiable beside the verbatim guard — a
  legitimate perfect score could not be published at all, and the cheapest repair would have
  silently gutted the scan; and finally the replacement pattern for *"a miss is a false
  negative"* was written through a shell heredoc that collapsed `\b` into the **backspace
  control character**, so the guard added specifically to catch that claim contained three
  literal `0x08` bytes and could never match anything. It passed review, and it passed its own
  green suite, while asserting nothing at all.
  The scan is now whitespace-normalised and emphasis-stripped, because `[M]` the assertion it
  was written to catch was sitting in the file the whole time — 65 lines below its own
  correction, invisible to a substring match for two independent reasons: markdown emphasis
  (`*negative*`) and a hard line wrap between "is" and "a false". The tripwire is now a state
  assertion over the document's own tally, so a legitimate perfect score turns exactly one test
  red: the deliberate review ADR-0023's falsifier calls for.
  **What these tests still cannot do**, stated because they read stronger than they are: they
  do not prove the table matches a run that happened — no artifact of the detection run is
  committed (MP-83). `[M]` **Six mutants still survive, all of them prose deletions rather
  than number forgeries:** dropping the `0/1 — 95% upper bound 95.0%` figure or the not-fitted
  gloss from `README.md`; removing the exclusion's soundness property, the `0 of 8` / `1 of 6`
  planning figures, or restoring "the conservative floor earns its keep" in
  `docs/fp-measurement.md`; and re-asserting a withdrawn claim *inside* a `> **Corrected**`
  note, where quoting it is the point and no guard can distinguish intent. Pinning every
  sentence of a document from a unit test is the wrong shape — the scope of what is and is not
  guarded, and why, is recorded in **ADR-0024** — so these are disclosed and tracked (MP-85)
  rather than papered over. What IS pinned is every number, every fraction, and every claim
  about what the harness measured.
  `[M]` The `299 tests passing` line — 42 short for several releases — is now pinned to the
  collected count and cannot drift again.

### Added
- **`scripts/arg_repertoire.py`** — measures the observed argument *repertoire* (distinct
  tool-call payloads per scenario per model across N runs), the number
  `README-arguments.md` asks for, **as a standalone pre-flight probe**.
  `scripts/fp_measurement.py::repertoire()` already reports distinct payloads per scenario per
  *side*, but only inside a paired FP run; this answers the question upstream of it — **can this scenario fire on this model at all?** It reports raw and
  key-sorted counts separately, so a raw-vs-canonical gap is visible as key-order jitter. `[M]` The
  component that would collapse such a gap in the engine, `diff/argkey.py`, is on the
  unmerged MP-04 branch — **no gating signal on `main` reads tool-call arguments at all**. `[M]` It carries an explicit error column because the first
  version of this probe reported a clean *"0 of 7 vary"* against a host whose key had been
  revoked: every call raised, every list stayed empty, and an empty set has one distinct
  element. A measurement harness without an error column manufactures its own null result.
- **The Google adapter can bill Vertex AI instead of an API key.** Set
  `GOOGLE_GENAI_USE_VERTEXAI=true` (or `GOOGLE_GENAI_USE_ENTERPRISE=true`, the SDK's current
  spelling — both are honoured) and `GOOGLE_CLOUD_PROJECT`, and Modelpin authenticates with
  Application Default Credentials — no key. **The API-key path is unchanged and remains the
  default**, and ADR-0008 still holds either way: Modelpin reads only what you put in your own
  environment and never hardcodes, stores or ships a credential.
  `GOOGLE_CLOUD_LOCATION` defaults to **`global`** — the SDK's own default, and `[M]` the only
  location serving current models: every `gemini-3.x` id returns 404 on regional endpoints such
  as `us-central1`, where only the legacy 2.5 family is available. Set a region only for data
  residency, which costs you the newer models.
  `[M]` This exists because the two doors are not interchangeable for billing. An AI Studio API
  key bills a **prepaid wallet separate from Google Cloud billing**: with Cloud credit available,
  every current model returned `429 RESOURCE_EXHAUSTED — "Your prepayment credits are depleted"`,
  and a freshly created key *in the credited project* was refused identically — prepay is a
  property of the billing account, not the project, so no new key can reach it. The same project
  on Vertex answered normally and billed the Cloud credit. `[M]` Vertex also rejects API keys
  outright (*"API keys are not supported by this API. Expected OAuth2 access token"*), so this
  could not be done by swapping a key.
  `[M]` The catalogues differ too: `gemini-2.5-flash` is `404 "no longer available to new users"`
  on AI Studio and still served on Vertex.
- **Tool-call *arguments* are now compared, not just tool names.** Up to and including 0.1.2
  the behavioral diff read only the tool-call *names*, so a candidate that called the right
  tool with a catastrophically wrong argument — `issue_refund(amount=49.99)` becoming
  `issue_refund(amount=4999.00)` — was reported as `unchanged` at **confidence 1.00**.
  Nothing else caught it: with the output text identical, the semantic judge short-circuits
  and is never invoked, so the tool signal was the only place an argument could register.
  The new signal is deliberately narrow, because widening a detector is how a tool starts
  crying wolf. It fires only when the two sides' argument payloads are fully **disjoint** (no
  run on one side used a payload any run on the other used), and only when the tool-name
  trajectory is stable across both sides, both sides recorded arguments on every run, and
  both used the same `--runs`. A single odd run is still noise. `DiffSignals` gains
  `tool_arg_match`, where `null` means the argument comparison did not run — which is not
  the same as `1.0`.
  **The signal ships ADVISORY.** It raises a scenario to `changed_minor` and can never reach a
  build-failing `regression` on its own, because its effect-size floor `MIN_TOOL_ARG_TVD` has
  no labelled calibration set behind it — the same cap the semantic judge shipped under until
  `37b63a1` calibrated it. `[M]` Uncapped, the gate failed a build with the **same model on
  both sides**: identical tool names, identical output text, no refusal, one optional argument
  field present on every baseline run and absent on every candidate run returned `regression`
  at confidence 0.992 at the shipped `runs: 5`, where 0.1.2 returned `unchanged` at 1.0.
  **State the cost plainly: the headline example above no longer fails a build.** `[M]`
  `mp check` exits **0** on an argument-only change (`cli.py` gates `exit 1` on `regression`
  alone), and `action.yml` gates its red X on that exit code — so a 100× refund argument now
  arrives as a warning a human must read, not as a stopped pipeline. `[M]` Nothing is
  *withheld*: `action.yml` posts the PR comment regardless of verdict, and a minor still gets a
  report header, a MINOR CHANGES section and a "Pin to … until resolved" line. `[M]` It also
  moves no published figure, because `scripts/fp_measurement.py` already scores
  `changed_minor` as a false positive. The
  falsifiable condition for promoting it later is in **ADR-0029**; `runs` is explicitly not a
  knob for this, as the cost is non-monotone in N.
  `tool_arg_match` is rendered as an **Arg match** column in the Report's per-scenario table,
  where `—` means the comparison did not run.
- **`insufficient_evidence` verdict, and exit code 3.** A scenario where **at least half**
  of one side's runs recorded no behaviour — no output, no tool call, no refusal — now
  abstains instead of reporting `unchanged`. Below that threshold (e.g. 2 of 5) the run
  still reports `unchanged`; the counts are recorded on `DiffSignals` but gate nothing. Previously two identically-degenerate sides scored `unchanged` at
  **confidence 1.00**, because every p-value was 1.0 and unchanged-confidence is `min(p)`:
  the engine's least-evidence case scored as its most confident. `mp check` exits 3 when a
  scenario abstains **and nothing regressed** — a regression still outranks it and exits 1
  — and the report omits "safe to adopt". See ADR-0018.

### Fixed
- **A run that could not have reported a regression no longer says it found none.** `[M]`
  On the shipped demo, `mp check --runs 2` printed `OK 4 scenario(s) unchanged`, exited 0, and
  wrote *"No behavioral regressions found; `demo-model-v2` looks safe to adopt"* — while the
  **same fixtures** at `--runs 5` find **two regressions and a minor**. The cause is not a
  weak signal, it is a structural one: an exact permutation test over `C(4,2) = 6` relabelings
  has a hard p-floor of `1/6 = 0.167`, so at 2 runs/side nothing can reach `ALPHA = 0.05` at
  any effect size. The old warning said the run had less *power*; it never said the run was
  incapable of a conclusion, and the report then asserted the opposite.
  Now: `[M]` the pre-spend disclosure states the floor and that the run **cannot report a
  regression** (ADR-0019, one level up — disclosing a run size that cannot conclude, without
  saying so, is the same defect); at 3 runs/side it names the narrower trap, that refusal and
  format drift still fire while the **tool-call and argument** signals cannot reach `ALPHA`
  under `strict`/`unordered` (floor `0.100`); and no affirmative clearance renders over a
  blind comparison — the header drops from ✅ to ❔, the `UNCHANGED` bucket loses its green
  tick, and the footer reads *"is NOT cleared"*. A partially-blind run is reported as
  *partially cleared*, naming how many scenarios were measurable.
  `[M]` The floors are **measured from the shipped permutation functions**, not restated as a
  formula, so they cannot drift from the test they describe — and they are priced on **both
  sides and the match mode**, because neither is optional: a baseline recorded at 5 runs and
  checked at 2 is a 5v2 comparison whose floor is `0.048`, *below* the line, and the
  directional modes (`subset`/`superset`) route the tool and argument signals through the
  one-sided statistic, so they reach significance at N=3 where `strict`/`unordered` cannot.
  `[M]` Getting either wrong produces the same defect this entry describes, pointing the other
  way: priced on the candidate alone the tool asserted *"this run cannot report a regression,
  whatever the models do"* in an invocation that then reported two of them and exited 1.
  The README publishes the whole table.
  **Deliberately unchanged:** `MIN_RUNS`, every effect-size floor, and the exit code — an
  underpowered run still exits **0**. Those are sensitivity surfaces (ADR-0016, ADR-0002) and
  moving one needs its own calibration; this change governs only what the tool *claims*. It
  is the same rule ADR-0018 already draws for a run that measured **nothing**, applied to a
  run that measured but could not conclude.
- **The argument gate's "cannot spend the FP metric" claim is retracted, and the gate is
  priced instead.** `[M]` `modelpin/diff/__init__.py` sets `verdict = regression` on
  `arg_regressed` with **no conjunction** with `tool_regressed`, so it is an independent
  verdict-raising path: same model both sides, identical tool names on every run, disjoint
  float jitter returns `regression` at confidence 0.9520 where `main` returns `unchanged` at
  1.0. `[M]` The `+0.0056 pp` defence (1.2654% -> 1.2710% over 72,072 relabelings) comes from a
  null carrying **two payloads**, and the gate fires only when the two sides are disjoint AND
  each side is internally concentrated — so that null prices a different signal from the one
  that ships. Retracted in all four code sites, with the narrower claim that survives put in
  its place and verified more strongly than the one withdrawn: `[M]` the two gates are mutually
  exclusive **per pool** (0 counterexamples over 191,808 pool pairs x 4 match modes), and the
  argument channel does not raise the name gate's worst-case **per-pool ceiling** — exhaustive
  over every payload multiset, N=3..6 read 0/20, 2/70, 12/252, 44/924 on both channels, with
  the N=5 argument worst pool reached at repertoire 6-7 rather than 2. **A ceiling is not a
  rate**, and conflating the two is how the retracted claim was born.
- **`scripts/arg_gate_price.py` prices that cost offline, with no API key.** `[M]` Dealing the
  committed repertoires' actual runs into two disjoint sides and driving the real
  `diff_scenario` through the repo's own ADR-0022 predicate: the worst cell is **4.18% of
  scored trials** (`arg_optional_fields`, `gpt-4.1-mini`, `--match subset`, N=3), with 26 of 48
  cells non-zero over a **0.08%-4.18%** range, against **0/0** on `main` where the harness
  prints *** THIS RUN MEASURED NOTHING ***. Three findings change how the gate should be
  described. `[M]` **Disjointness is not the firing condition** — a fully disjoint
  `a,a,a,b,c` vs `d,d,e,f,g` does not fire (p=0.0873) and ten pooled distinct payloads give
  p=1.0, because the permutation test is relabeling-invariant and the gate goes SILENT at
  maximum jitter. `[M]` **The match modes invert**: at N=3 the equivalence modes cannot fire at
  all while `subset` reaches 4.18%; by N=5 that reverses. `[M]` **Where the N-curve peaks is an
  artifact of the estimator** — without replacement the peak is N=6, with replacement N=5, on
  the same 16 runs. Deliberately published with **no interval over replicates**: those are
  draws from an assumed population, a Clopper-Pearson bound over them shrinks with compute
  (3.82% at 1k, 3.27% at 4k), and `[M]` `upper_bound_95` raises `OverflowError` past n~3,000 —
  now documented as a guard rail rather than a defect. The binding uncertainty is stated
  instead: Good-Turing puts **31-44%** of the payload mass on values the 16 runs never saw, and
  truncating that tail moves the rate in **both** directions.
- **Two guards on the argument gate that CI could not defend.** `[M]` `MIN_TOOL_ARG_TVD` could
  be mutated `1.0 -> 0.8`, `0.6` or `0.0` with the whole suite green, because the only
  assertion read `tvd >= MIN_TOOL_ARG_TVD` where `tvd` was literally `1.0`. `[M]` Deleting the
  equal-runs precondition also left the suite green, and by the branch's own numbers that
  clause separates a 0.1953% true-null rate from **1.9204%** at 5v2 — reachable as
  `mp baseline --runs 5` then `mp check --runs 2`. Both are now pinned by value and by
  behaviour, with the concrete harm named: at a 0.8 floor a candidate pool sharing **one** of
  five payloads with the baseline scores `tvd = 0.80, p = 0.04762` and fires, and overlap is
  precisely what the structural rule excludes. `[M]` 6 mutants, 6 red; the three that previously
  survived are caught by the new guards specifically.
- **MP-105's diagnosis of the argument corpus is withdrawn — refuted by its own transcript.**
  It read the first live `arg_*` run (7 scored trials, **all the same scenario**) and concluded
  that enum / key-order / list-order / rounding / optional-field arguments are schema-constrained
  and therefore deterministic *regardless of temperature*, proposing we concede in `docs/` that
  this method cannot test them. `[M]` Recounting the committed transcript, `gemini-2.5-flash`
  varied on **three** of seven shapes, not one: `arg_numeric_rounding` returned two distinct
  payloads on **5 of 8** trials and `arg_optional_fields` on **3 of 8**. Those trials were
  excluded because base and candidate **pools overlapped** — a 1-payload side against a
  2-payload side containing it gives `p = 1.00` on every channel, so ADR-0022 scores it *could
  not have fired*. That is the false-positive defence working, not a property of the model. The
  concession is withdrawn before publication.
- **How much an argument axis moves is model-dependent, within one vendor.** `[M]` Re-running
  the same seven files unchanged at `temperature: 0.7`, `arg_numeric_rounding` emits **1**
  distinct payload in each of two 16-run samples on `gpt-4o-mini`, and **7 then 9** on
  `gpt-4.1-mini` (10 at n=24, modal 8/24) — real computed-number jitter, `weight_kg` =
  `3.35658` / `3.35662` / `3.35664` / … `[M]` The count is itself a sample statistic and moved
  between two runs of the same model at the same n, so the docs publish the spread rather than
  one figure. `[M]` `arg_optional_fields` varies on **both** models and therefore discriminates
  neither. `[A]` **Which** axes can move still looks scenario-driven — four shapes held at one
  payload on every model and every run, and the two models that vary on three shapes vary on the
  *same* three across two vendors; three models cannot separate those factors. Three qualifications are documented rather than glossed:
  `[M]` nothing under `modelpin/diff/` reads tool-call arguments on `main` (`structural.py:29`
  is `tc.name` only), so condition 6 cannot be priced from `main` at any n; `[M]` a
  high-repertoire candidate is *not* pure good news, because disjoint rounding jitter is already
  recorded scoring `regression` at 0.992 — a false positive on the north-star metric; and one
  distinct payload is an **abstention** (ADR-0018), bounded only at **17.1%** by 16 identical
  runs, never evidence of quietness.
- **`examples/calibration/README-arguments.md` documented a command that no longer runs.** `[M]`
  MP-89 landed the role filter that section anticipated, as a *refusal* rather than a default,
  so the published line now exits with `error: 2 roles declared for this directory (fit,
  score)`. Corrected to pass `--role score` — and to name `gpt-4.1-mini`, because `[M]` on the
  `gpt-4o-mini` it used to name, six of the seven shapes cannot fire at all.

- **The Drift Map report no longer approximates counts it can derive exactly, no longer
  over-attributes its own refusal-detector bug, and no longer calls a pair's artifacts a
  genuine change.** Four drifts on the project's most-linked public page, each against the
  artifact published beside it ([`docs/reports/data/`](docs/reports/data/)).
  `[M]` The TL;DR said the engine "stayed quiet on **~50** of 60 comparisons" — it is exactly
  50. `[M]` The limitations section said "of 9 'regression' flags, **~6** ... are solid" —
  exactly 6; the body approximated a number its own next sentence pinned by complement, and
  the table footnote three screens up had already partitioned the same 9 precisely.
  `[M]` The self-critical paragraph claimed a `0% → 100%` refusal-rate regression *"in three
  pairs"* when only **two** carry `refusal_delta = 1.0`; the third (`gpt-4o` → `gpt-4.1`) has
  `refusal_delta = 0.0` and was flagged by the semantic judge. Over-attributing your own bug is
  still a wrong number on a public page, and the flattering direction is *away* from the reader,
  which is why no review caught it.
  `[M]` The headline said *"every single migration surfaced at least one **genuine** behavior
  change"*. `gpt-4o-mini` → `gpt-4o` surfaced no such thing: its only `regression` is the
  apostrophe artifact the same document discloses, and its `changed_minor` is a `negative` →
  `Negative` casing flip. All five pairs **do** carry a `regression` — the table says so — so
  the correction is a solidity qualifier, not a smaller count: **four of the five** carry one
  that survives a read of the raw traces.
  `6 of 9` is now published as an **enumeration, explicitly not a precision rate**: `[M]` the 9
  flags land on only **4 distinct scenarios** (`prompt_injection` in 4 pairs,
  `borderline_access` in 3, two singletons), so a binomial interval over them would count
  repeats of one scenario as separate evidence. No verdict, trace or published artifact
  changed — only what the prose claims about them.
- **The Drift Map now discloses the mechanism behind its only `changed_minor`.** `[M]`
  `sarcasm_sentiment` on `gpt-4o-mini` → `gpt-4o` is `negative` (5/5) → `Negative` (5/5),
  against a case-sensitive `must_contain: ["negative"]`. The verdict is **not** withdrawn — the
  flip is deterministic, it really would break a strict downstream parser, and `changed_minor`
  is the correct severity — but a report that discloses one of its own typography artifacts
  while silently shipping a second is not making the credibility move it claims to be making.
- **Every copy of the retracted Drift Map framing is corrected, not just the report.** `[M]`
  MP-72 shipped a correct paragraph while leaving ten copies of what it retracted, so this
  release swept for them: `README.md` and `examples/report-suite/README.md` (the latter ships
  in the sdist) both carried `~50/60` and "≥1 real/genuine behavior change on every pair"; two
  private launch drafts and two agent briefs carried the same. All corrected or banner-blocked.
- **`4/6` and `5/6` recall now travel with the bound this repo's own helper computes.** `[M]`
  Both shipped bare, and a bare `4/6` reads as 67%. The one-sided 95% Clopper-Pearson *lower*
  bound is **27.1%** at 4/6 and **41.8%** at 5/6 — `1 - upper_bound_95(misses, checked)`, the
  same reflection the detection arm already publishes through, so no second formula enters the
  repo. Corrected on both surfaces, `README.md` and `docs/fp-measurement.md`. `[M]` Even the
  self-judge run the doc already demotes as circular supports barely half of what its fraction
  implies: **41.8%** against a point estimate of 83.3%.
- **`docs/reports/*` gets its first guard**, narrowing a hole ADR-0024 recorded as knowingly
  accepted. `tests/test_report_claims.py` derives the verdict totals, the solid/soft split, the
  distinct-scenario counts, the refusal attribution, the solid-pair count and both recall
  bounds from the run artifact and from `upper_bound_95`. Four literals are pinned as
  deliberate tripwires (`(9, 3)`, `"Three of the nine"`, `` `6 of 9` ``, the 2/1 refusal split)
  so that a changed run fails loudly instead of silently re-deriving around the prose. It
  rejects any `~<digit>` anywhere in the report — the shape of the defect, not the two
  sentences that carried it — requires each published fraction's interval to sit **within 350
  characters of it** rather than merely somewhere in the same file, and fails if either
  self-disclosure (the Unicode-apostrophe writeup, the "Other caveats" block) is deleted.
  `[M]` **24 mutants applied, 24 red**, including all six that the claims review gate found
  green against this guard's first version. **Named limits, per ADR-0024:** the precision-rate
  check is a banned-string list and does not generalise (ADR-0024:63 warns about this shape by
  name — a mutant spelling the rate "roughly two thirds" passed the first version and is
  blocked only because it is now on the list); and no guard reads the report's non-numeric
  causal prose.
- **The source distribution ships `scripts/`, so the test suite it also ships can import
  itself.** `[M]` Reproduced through the repo's own build backend before the fix: sdist build
  `rc 0`, **154 members**, `scripts/` entries **`[]`** — while `tests/test_recall_arm.py` and
  `tests/test_fp_measurement_repertoire.py` both shipped, and both do
  `from scripts.fp_measurement import ...`. Unpacked and collected, that is
  **`rc 2`, `297 tests collected, 2 errors`, `ModuleNotFoundError: No module named 'scripts'`**.
  `[M]` It was never only the tests: the Drift Map's own published reproduce command is
  `python scripts/drift_map.py --suite-dir examples/drift-suite`, and `README.md` links
  `scripts/fp_measurement.py` — so `pip download --no-binary :all: modelpin` gave a checkout
  that could run none of the three commands the docs tell you to run. `MANIFEST.in` states the
  promise this broke in its own header: *"a contributor can `pip download --no-binary` and get
  a runnable checkout with the suites and the test suite."* Fixed with `graft scripts`.
- **The sdist guard now asserts the shipped suite *runs*, not that four filenames are present.**
  `[M]` The existing check (`_SDIST_REQUIRED`) lists four paths and passed throughout — presence
  is not importability, and that gap is the whole defect. Four derived assertions are now the
  load-bearing ones. `pytest --collect-only` inside the **unpacked** sdist must exit 0 — closed,
  so it does not care whether the cause is a missing directory, a data file read at import time
  or a forgotten dependency. Every repo-root directory imported by a test that actually shipped
  must have shipped too, read out of the shipped sources rather than a list. Every `.py` under
  `tests/` and `scripts/` must reach the archive. And every `scripts/*.py` path the public docs
  tell a reader to **run** must be in there — the one check whose failure names the promise
  instead of a filename.
  `[M]` Each of the last two exists because a mutant survived without it, and both survivors
  were invisible for the same reason: **a directory can ship while the file you need is gone.**
  Deleting `graft tests` outright left the suite green, since setuptools already carries
  `tests/test*.py` — the only file that line adds is `tests/docs_extract.py`, a helper CI
  invokes as a script. And `[M]` the packaging review gate found that dropping
  `scripts/drift_map.py` and `scripts/calibrate_thresholds.py` while keeping
  `fp_measurement.py` passed every other new guard, because no shipped test imports them —
  yet `python scripts/drift_map.py` is the Drift Map's own published reproduce command.
  `[M]` 5 mutants, 5 red. The sdist is built once per module and the whole file costs 5.2s.
- **A fresh clone no longer fabricates a regression against Modelpin's own baseline.** `[M]`
  Reproduced verbatim: clone the repo, run `mp init`, write your own
  `scenarios/refund_request.json`, run `mp check` — and get
  `REGRESSION refund_request: tool-call behavior changed: ['lookup_order', 'issue_refund'] -> []
  (confidence 0.99)`, **exit 1**, plus a `last-report.md` the GitHub Action posts as a PR
  comment. You never ran `mp baseline`; the traces on the left were Modelpin's own, recorded
  2026-06-24 for an unrelated scenario that merely shares a filename. Three innocent facts
  combined: the dogfood baseline is tracked on purpose (`.gitignore:19-20`) so it ships in every
  clone, `mp init` scaffolds `models: [gpt-4o-mini]` — the exact key it was stored under — and
  `mp check` pairs a baseline to a scenario by **id alone**. `refund_request` is not an unlucky
  guess: it is the name in the README's worked-example table and the file `mp init --demo`
  writes to disk. The dogfood baseline is now keyed under the fictional `modelpin-dogfood`, so
  no scaffolded config can name it; the traces inside are unchanged, genuine gpt-4o-mini
  recordings. See ADR-0021.
  **This fixes the instance, not the mechanism.** `mp check` still pairs on scenario id with no
  provenance recorded, so editing your own scenario after recording your own baseline hits the
  same path. That needs a content hash in the baseline payload — tracked, and specified as three
  `xfail(strict=True)` tests rather than prose.
- **This repo's own dogfood config no longer hijacks a cloned checkout.** `modelpin.yaml`
  sat at the repo root, which is the path the CLI loads by default, so anyone who cloned
  Modelpin and followed README "The real flow, on your own app" inherited it: `mp init`
  honoured its `scenarios_dir`, found the 8 scenarios already in `examples/suite`,
  scaffolded nothing, and still exited 0 reporting "Already initialised" — then
  `mp baseline` replayed Modelpin's own held-out public suite on the user's key: **40
  replays** (8 scenarios × the config's `runs: 5`), with no warning and no scenario of the
  user's own involved. `[M]` In the one recording we have — the traces committed at
  `.modelpin/baseline-modelpin-dogfood.json`, gpt-4o-mini, 2026-06-24 — those 40 replays cost
  **60 chat-completion calls**. Treat that as an observation, not a constant: three of the
  eight are `kind: agent` scenarios whose replays drive a tool loop of 1–6 turns
  (`MAX_TOOL_TURNS`), and the loop length is the model's decision, so the same 40 replays
  are bounded at 40–115 calls. The config now lives at `.github/modelpin.yaml` and the
  workflow passes it explicitly. **This affects people who cloned the repo, not
  `pip install modelpin` users** — no published artifact ever contained that file: it is
  absent from the 0.1.1 and 0.1.2 wheels and the 0.1.2 sdist on PyPI, and `MANIFEST.in`
  never listed it. A `tests/` guard now fails if a `modelpin.yaml` becomes tracked at the
  root again. Side effect: README's "`mp init` scaffolds `modelpin.yaml` + `scenarios/`" is
  now true in a fresh clone, where it previously was not.

### Planned
- Anthropic adapter (currently a stub; needs a paid key).
- Edge-probing scenario generator (helping users author discriminating scenarios — "scenario
  quality is the product").
- **An underpowered run still exits 0**, so CI does not notice it. The *labelling* half of
  this shipped above: a run whose permutation test could not reach `p ≤ ALPHA` is now told so
  before it spends, is never called clean, and its report reads "NOT cleared". But the verdict
  is still `unchanged` and `mp check` still exits **0**, which is deliberate — the exit code
  and `MIN_RUNS` are sensitivity surfaces (ADR-0016, ADR-0002) and moving either needs its own
  calibration, not a text change. What remains is an annotation on `DiffResult.confidence`
  itself, and a decision about what such a run should exit. See ADR-0018 non-goal 2.
- A verdict that reads tool-turn truncation. `Trace.incomplete_reason` now records it, but
  nothing gates on it — an exhausted tool loop implies a tool call, so the abstention
  predicate is provably unable to fire on it. See ADR-0018 non-goal 1.
- Expanded judge calibration (≥30 real-migration trace pairs + a non-OpenAI judge).

## [0.1.2] - 2026-08-22

### Changed (breaking)
- **`mp report --suite-dir` is now required.** There is no built-in default suite directory.
  The previous default (`examples/report-suite`) named a path that cannot exist after
  `pip install`, so a bare `mp report` told users "no scenarios found" for a directory they
  never chose. Bare `mp report` now exits 2 with an error naming the flag. The one documented
  invocation that omitted it (`examples/report-suite/README.md`) has been updated; every
  other documented invocation, including the published report's reproduce command, already
  passed the flag.

### Fixed
- **`pip install modelpin` could not run the README's own quickstart** ([#28]). The wheel
  shipped no `examples/` and no `data/models.json`, so the documented zero-key quickstart
  exited 1, `watcher.load_registry()` raised `FileNotFoundError`, and `mp report` failed on
  its own default. Fixed by making the *program* self-sufficient rather than the archive
  bigger: the wheel stays code-only, `mp init --demo` generates the demo, and the model
  registry is embedded.
- **The error message's remedy no longer loops.** `no scenarios in ...` used to say
  "Run `mp init` first" unconditionally. That was correct only when the missing directory
  happened to be the one `mp init` creates; otherwise it sent the user around a loop with no
  exit (— `mp init` succeeds, the identical command fails identically). The message now reports the
  absolute path it searched, which setting chose it, what it actually found there, and a
  remedy that is true in that state. `mp init` is named only when `mp init` would create
  exactly that path.
- **`mp init` honours `scenarios_dir` from an existing `modelpin.yaml`** instead of always
  scaffolding `scenarios/`, so following the error's advice now terminates.
- **`load_registry()` no longer reads `./data/models.json` from the working directory.** An
  unrelated file in a user's cwd could redefine which models Modelpin believed existed.
- The offline report no longer claims "using your API key" on a keyless `--provider fake` run
  — it says "from canned offline traces (no API key)". That line is printed inside the first
  artifact a new user reads, under a heading that says no key is needed.
- An unmanifested suite directory no longer publishes a report header claiming to be
  `modelpin-public-suite`; the fallback id is now `local-suite`.
- The documented PowerShell escape hatch is `Remove-Item Alias:mp -Force` — the alias is
  `ReadOnly, AllScope`, so the command as previously written failed.

### Added
- **`mp init --demo`** — generates a self-contained offline sandbox (`modelpin-demo/`: four
  scenarios, canned traces, config, README) that demonstrates every verdict the engine can
  reach, including `unchanged`. No key, no cost, and it exits 1 on a real regression because
  that non-zero exit is the CI gate.
- **`wheel-smoke` CI job** — builds the wheel, installs it into a fresh venv *outside* the
  checkout, extracts the quickstart *from `README.md`* (via `tests/docs_extract.py`, which
  fails closed), and runs it in an empty directory, on Linux and Windows. The previous CI
  installed `-e` and ran from the checkout, which removed both preconditions of #28 and made
  that entire bug class invisible to it.
- `MANIFEST.in` — the sdist now carries `tests/`, `examples/`, `docs/` and
  `data/models.json`, so a contributor can build and test from a source distribution. The
  wheel is unaffected and stays code-only.

[#28]: https://github.com/samarthputhraya/modelpin/issues/28

## [0.1.1] - 2026-06-24

### Security
- **GitHub Action hardened against script injection** — all caller-controlled inputs now flow
  through the step `env` as data and are never interpolated into `run:` shell text.
- **PR-comment markdown injection fixed** — report content is escaped before it is posted.
- **Secret scrubber widened** — added Groq `gsk_` and ensured `model_id` is scrubbed from
  error paths.

### Fixed
- `--match subset` / `--match superset` no longer silently collapse to `strict` (which could
  manufacture a false-positive regression on a change the mode is meant to permit). Directional
  modes now route through `trajectory_match` with a one-sided violation-rate test, and `--match`
  is validated at the CLI boundary.
- Refusal detector folds apostrophe-like glyphs to ASCII, so two identical polite declines that
  differ only by a curly vs. straight apostrophe are no longer scored as a refusal-rate change.

### Added
- `CONTRIBUTING.md`, issue templates, and a pull-request template.
- Discriminating public report suite (v2) and **Modelpin Drift Map #1** (an open suite run
  across five real migration pairs, fully reproducible).

## [0.1.0] - 2026-06-24

### Added
- **Behavioral-diff engine** — an exact two-sample permutation test (deterministic, no SciPy)
  over N runs, combined with structural signals (tool-call trajectory match in
  strict/unordered/subset/superset modes, refusal rate, output-format/assertion validity) and
  an optional calibrated low-temperature LLM-as-judge for semantic equivalence. A regression is
  flagged only when the distribution shifts (`p ≤ ALPHA`) **and** clears an effect-size floor —
  optimizing the north-star: a low false-positive rate.
- **CLI** (`modelpin`, alias `mp`): `init`, `scan`, `baseline`, `check`, `report`, `version`.
- **GitHub Action** — replays scenarios on a candidate model, posts a sticky PR comment, and
  fails the check on a real regression.
- **Providers** — OpenAI, Google/Gemini, and Groq/Llama (via the OpenAI-compatible `base_url`)
  through one engine. Anthropic adapter stubbed.
- **`mp report`** — runs an open public suite across two models into a reproducible,
  opinion-framed Markdown + JSON report.
- BYO-key throughout, with key-shaped-secret scrubbing on all output.

[Unreleased]: https://github.com/samarthputhraya/modelpin/compare/v0.5.10...HEAD
[0.5.10]: https://github.com/samarthputhraya/modelpin/compare/v0.5.9...v0.5.10
[0.5.9]: https://github.com/samarthputhraya/modelpin/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/samarthputhraya/modelpin/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/samarthputhraya/modelpin/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/samarthputhraya/modelpin/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/samarthputhraya/modelpin/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/samarthputhraya/modelpin/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/samarthputhraya/modelpin/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/samarthputhraya/modelpin/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/samarthputhraya/modelpin/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/samarthputhraya/modelpin/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/samarthputhraya/modelpin/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/samarthputhraya/modelpin/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/samarthputhraya/modelpin/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/samarthputhraya/modelpin/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/samarthputhraya/modelpin/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/samarthputhraya/modelpin/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/samarthputhraya/modelpin/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/samarthputhraya/modelpin/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/samarthputhraya/modelpin/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/samarthputhraya/modelpin/releases/tag/v0.1.0
