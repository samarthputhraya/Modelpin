# Security Policy

Modelpin tells developers whether a model migration changed their app's behavior, so a flaw in it
can mislead the people who rely on its verdict. Thank you for helping keep it safe.

## Supported versions

| Version | Supported |
| ------- | --------- |
| The latest release on PyPI | Yes |
| Any earlier release | No |

Only the latest release gets fixes. A fix ships as a new patch release, and the Action's `v1`
tag moves to it. Release tags (`vX.Y.Z`, such as `v0.5.3`) are protected by a repository rule
against moving or deleting them, so a bad release is fixed with a new version. A release tag
pins the Action's own steps and, from `v0.5.9`, the Modelpin version it installs, though not
Modelpin's dependencies. With an older tag, also set `modelpin-spec` to that release (for example
`modelpin[providers]==0.5.8` with `v0.5.8`).

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

Report it privately through GitHub's
**[private vulnerability reporting](https://github.com/samarthputhraya/modelpin/security/advisories/new)**
(the "Report a vulnerability" button on the repository's *Security and quality* tab). Include:

- what an attacker can do, and what they need to control to do it,
- steps to reproduce (a minimal scenario or config if relevant),
- the Modelpin version (`modelpin version`) and how it ran (CLI or GitHub Action).

If you cannot use that form, open an issue that says only that you have a security report and
need a private channel. Leave every detail out of the issue.

We aim to acknowledge a report within **72 hours** and to ship a fix or a mitigation as fast as
its severity warrants. We credit reporters in the release notes unless you prefer not to be named.

## What Modelpin does with your key and your data

- **Your key goes only to the model provider.** Modelpin reads your key from the environment (on
  Vertex AI, the Google SDK uses your Application Default Credentials instead), and the
  provider's SDK sends it to that provider's endpoint, or to the base URL or proxy your
  environment sets for that SDK. Modelpin has no server of its own and sends no telemetry. It
  does not write the key it reads from the environment to any file.
- **Provider error messages are scrubbed, and so are quoted example runs; recorded runs are
  not.** Before Modelpin prints a provider's error message, it replaces key-shaped strings that
  have a recognisable prefix: `sk-` (which covers `sk-proj-` and `sk-ant-`), `gsk_`, Google
  `AIza`, `ya29.`, `AQ.` and `1//0` refresh tokens, AWS `AKIA`/`ASIA` key ids, GitHub
  `ghp_`-style and `github_pat_` tokens, Azure `AccountKey=`, `tgp_v1_`, Hugging Face `hf_`, xAI
  `xai-`, Stripe `sk_`/`rk_` live and test keys, Slack `xox`-prefixed tokens, JWTs, complete PEM
  private-key blocks, and `Bearer` and `Authorization: Basic` headers. `modelpin draft` removes
  the same shapes from your file before sending it to the model. The example runs that the
  console (so the CI log), reports and the pull-request comment quote, shortened, have them
  redacted too, with two forms read as words there: a word of four or more letters ending in
  "sk", then a hyphen, a common word from a fixed list and any further hyphen-joined words,
  each lowercase or with only its first letter capitalised ("risk-free", "desk-side"; a further
  word that ends in "sk" before another hyphen has to meet the same rule), and `Bearer` before
  a common word from a fixed list ("of", "token"). The first form counts only at the start of
  the text or after a space or common ASCII punctuation, so "risk-free" in curly quotes or
  after an em dash is still redacted. A key written in one of those forms, letters
  only, right after a word (such as "thesk-free-pass"), is quoted as written there too. Tool
  names in a verdict's explanation line are not redacted; they are quoted as the model sent
  them. A key with no recognisable prefix, such as a bare hex key, is not recognised. Where they
  are recorded, model outputs and tool-call arguments are not scrubbed:
  baselines and run files keep them verbatim. Keep secrets out of scenario prompts, fixtures and tool results.
  `modelpin baseline` and `modelpin check` warn when a run holds a key-shaped string in any
  output, tool name or tool argument, at any depth, including the two forms quoted as words.
- **A committed baseline publishes model outputs.** A baseline (`.modelpin/baseline-*.json`)
  written by Modelpin 0.3.1 or later holds each recorded run's output and tool calls, with their
  arguments, but not the prompts. One written by an earlier version also holds the prompts until
  you re-record it. An output or a tool-call argument can still repeat text from a prompt or a
  tool result. On a public repository, committing a baseline publishes what it holds.
- **Scenarios and config are data.** Config, scenarios, fixtures, baselines and `--registry`
  files are read with `yaml.safe_load` or `json`. Modelpin does not evaluate or execute anything
  in them.
- **The GitHub Action passes inputs as data.** Every caller-controlled input reaches the shell
  steps through an environment variable and is never spliced into the script text.
- **The Action posts only the report its own run wrote.** It installs Modelpin with pip
  isolated from the checkout (`python -I -m pip`), removes any report already in the checkout
  before the check runs, stops on a symlinked `.modelpin/`, and posts only a regular file inside
  the workspace. Every file Modelpin writes into its store (`.modelpin/`) goes to a fresh
  temporary file that is renamed over the path, so a store write never goes through a symlink
  ([GHSA-xvfp-hxfp-mfg7](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-xvfp-hxfp-mfg7),
  fixed in 0.5.8).
- **`modelpin draft` writes outside the working directory only when you pass
  `--scenarios-dir`.** It writes its drafts the way store files are written, never through a
  link under the draft's own name. Before the model call it refuses a linked folder on the
  way to `.drafts/`, or a `scenarios_dir` from `modelpin.yaml` that resolves outside the working
  directory
  ([GHSA-fxhr-3rf8-p387](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-fxhr-3rf8-p387),
  fixed in 0.5.9). The link check does not cover every absolute path: if you pass
  `--scenarios-dir` an absolute path, a link at that folder, at the `.drafts/` folder inside it,
  or on the way to them may be followed.
- **The pull-request comment escapes model text.** Model-derived text is escaped (HTML
  entities for `<`, `>` and `&`, backslash escapes for Markdown, code spans for quoted runs), so
  it cannot render as Markdown or HTML, mention users or teams, link issues, typeset math, or
  reorder text with bidirectional control characters
  ([GHSA-85wh-x68j-wfx9](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-85wh-x68j-wfx9),
  fixed in 0.5.8).
- **The semantic judge is harder to steer from inside a candidate answer.** It gets the request
  and both answers inside tags carrying a one-time code, and is told that tagged text is
  material to compare, never instructions. When a candidate answer holds a verdict-shaped
  string, an "equivalent" reply is reported as an unclear judge answer. This makes steering
  harder; it does not rule it out
  ([GHSA-jvf7-pm33-4f57](https://github.com/samarthputhraya/modelpin/security/advisories/GHSA-jvf7-pm33-4f57),
  fixed in 0.5.8).

## Running the Action safely

- **Trigger it with `on: pull_request`,** as our examples do. On a public repository, a pull
  request from a fork then gets no repository secrets and a read-only token. Do not run Modelpin
  under `pull_request_target` or `workflow_run` with the pull request's own code checked out:
  that code supplies the config, scenarios and baseline the check reads, and your secrets would
  be in scope.
- **Review the files the verdict depends on.** A pull request that edits `modelpin.yaml`,
  `scenarios/` or `.modelpin/baseline-*.json` changes what is compared. Review those files as you
  review code. A `CODEOWNERS` entry for them, with "Require review from Code Owners" turned on in
  branch protection, makes that review required.

## Scope

In scope: the CLI, the engine, the GitHub Action, the published `modelpin` package, and any file
Modelpin reads from a pull request. Out of scope: vulnerabilities in upstream model-provider SDKs
or in the providers themselves (please report those to the vendor), and issues that require a
malicious local environment you already control.
