❔ **Modelpin: partially measured — `qwen/qwen3.8-27b` → `qwen/qwen3.8-27b`**
Replayed 7 scenario(s) ×5 runs using your API key; 1 could not be replayed at all.

**COULD NOT REPLAY (1)** - excluded from every number below
❗ `cancel_subscription` — Groq call for model 'qwen/qwen3.8-27b' failed: the request was rejected (often an unsupported param for this model) \[BadRequestError: Error code: 400 - Failed to call a function. Please adjust your prompt. See 'failed_generation' for more details.\].

**UNCHANGED (7)** ✅

→ No behavioral regressions found in the 2 scenario(s) where a CI-failing channel could see a change in content; in 5 no run called a tool, so none was live (`classify_sentiment`, `decline_pii`, `extract_total`, `format_contact_json`, `summarize_ticket`) and `qwen/qwen3.8-27b` is only partially cleared. A wrong-but-confident answer in those would have passed.
→ 1 scenario(s) were never replayed - the provider rejected them - so `qwen/qwen3.8-27b` is NOT fully cleared: `cancel_subscription`. A rejected scenario is not a passing one; re-run, or fix what the provider named.

<sub>coverage: inert this run -- semantic judge (no `judge_model` configured); 5 of 7 scenario(s) called no tool, so no CI-failing channel could see a content change in them (`classify_sentiment`, `decline_pii`, `extract_total`, `format_contact_json`, `summarize_ticket`)</sub>