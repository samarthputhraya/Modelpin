# Contributing to Modelpin

Modelpin is a solo / small-team project. Contributions are welcome — just keep the bar honest. If Modelpin says it broke, it broke: that promise is the whole product, so we guard it carefully.

---

## Dev setup

```bash
git clone https://github.com/samarthputhraya/modelpin
cd modelpin
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,providers]"
```

Verify everything works offline (no API key needed):

```bash
modelpin init --demo
cd modelpin-demo
modelpin baseline --fixtures traces.json
modelpin check --to demo-model-v2 --fixtures traces.json
```

`modelpin check` exits **1** there on purpose — the demo ends on a real regression, and that
non-zero exit is the CI gate. The sandbox is generated, not checked in: the wheel ships no data
files at all, so this is the same artifact a stranger gets from `pip install`, not a repo-only
convenience that could drift from it.

---

## The gate (must stay green)

```bash
pytest                                   # the full offline suite: no live API calls, no key required
ruff check .                             # linter: pyflakes, pycodestyle, bugbear (B) and bandit (S) rules
black --check .                          # formatter check (line length 100)
mypy modelpin --ignore-missing-imports   # type checker
```

Run these before every PR. CI enforces all four. A lint finding is fixed, or silenced on its own
line with `# noqa: <code>` and a reason; the per-folder exceptions are in `pyproject.toml`.

---

## Testing ethos — golden tests, no live calls

The diff engine (`modelpin/diff/`) is the core of the product. Its tests use **recorded traces and canned fixtures** — never real provider API calls. This is deliberate:

- CI stays cheap and deterministic (anyone can run it, no key required).
- A test that passes only when OpenAI is up isn't a test — it's a prayer.
- The fake provider (`--provider fake`, `providers/fake.py`) replays any fixture you give it, so you can write a regression test from a single captured trace.

If you're adding to or modifying `diff/`, add a golden test that exercises the change offline. The existing tests in `tests/test_diff*.py` show the pattern.

**Do not "fix" the intentional design choices in `diff/`** without calibration evidence:
- `confidence = min(p)` for an `unchanged` verdict is correct — it reads "the weakest signal we have."
- The conservative effect-size floors (`MIN_TOOL_TVD`, `MIN_REFUSAL_DELTA`, `MIN_SEMANTIC_DELTA`) are biased toward false negatives on purpose. A false alarm erodes trust permanently. If you want to tighten them, bring a labeled dataset.

---

## What we're happy to receive

- **New scenarios** for `examples/suite/` or `examples/report-suite/` — high-value cases are ones that hit real migration seams (tool trajectory changes, refusal flips, format breaks). Discriminating scenarios that most models handle identically aren't interesting; ones where model behavior actually diverges across a version bump are. Include a short note in the PR explaining which migration pair surfaced the pattern.
- **New provider adapters** — implement `ProviderAdapter` from `modelpin/providers/base.py`. Must be key-safe (scrub `sk-`/`Bearer` from all error text), mock-tested offline, and multi-turn (drive the tool loop to `MAX_TOOL_TURNS`). See `providers/openai.py` and `providers/google.py`.
- **Diff engine improvements** — only with calibration evidence. Bring labeled pairs (real migration traces preferred over synthetic) and show the FP/FN tradeoff before and after.
- **Bug fixes** — open an issue first if the fix touches the diff engine or a trust-related claim.
- **Docs / examples** — always welcome.

---

## Commit style

Write the subject as one plain sentence saying what changed, for the person who will read the
history later. Name the issue or backlog id in parentheses when there is one:

```
The release gate requires the types check too, and a test derives its required list from ci.yml's jobs
The README relative-link guard now also checks the target of a badge written as an image-wrapped link (MP-441)
```

A body is optional but useful for anything non-obvious (a design choice, a calibration result, an
edge case you found). The maintainer squash-merges pull requests, so the pull request title
becomes the commit on `main`.

---

## Pull request checklist

- [ ] `pytest` passes (all tests, offline)
- [ ] `ruff check .` clean
- [ ] `black --check .` clean (no diff)
- [ ] `mypy modelpin --ignore-missing-imports` clean
- [ ] New code has tests — including a golden/offline test for any diff engine change
- [ ] No hardcoded API keys or credentials anywhere
- [ ] If you changed a trust claim (FP rate, thresholds, verdict logic), the PR body explains the evidence

---

## Reporting bugs

Open a GitHub issue. For behavioral diff bugs (false positives / false negatives), include:

- The two models (`--from` / `--to`) and provider
- The command you ran
- Expected verdict vs actual verdict
- Whether you think it's a **false positive** (Modelpin said "regression" but behavior was equivalent) — this is the north-star metric and we treat FP reports as high-priority

If you can share the raw baseline JSON (`--store-dir`), that's the most useful artifact.

---

## Pairing with an AI assistant

The intentional design choices in `modelpin/diff/` that look like bugs — `confidence = min(p)` for an `unchanged` verdict, the conservative effect-size floors, the one-sided refusal test — are documented above (see "Testing ethos — golden tests, no live calls") and in [`docs/fp-measurement.md`](docs/fp-measurement.md). If you pair with an AI assistant on a contribution, point it at those first, and keep changes to the diff engine backed by calibration evidence.
