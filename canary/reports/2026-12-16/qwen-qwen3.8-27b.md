❔ **Modelpin: partially measured — `qwen/qwen3.8-27b` → `qwen/qwen3.8-27b`**
Replayed 6 scenario(s) ×5 runs using your API key; 2 could not be replayed at all.

**COULD NOT REPLAY (2)** - excluded from every number below
❗ `order_status` — Groq call for model 'qwen/qwen3.8-27b' failed: rate limit or quota exceeded, and it did not clear after 5 automatic retries honouring the delay the server asked for — wait for your quota window to reset, lower --runs, or check billing \[RateLimitError: Error code: 429 - Request too large for model \`qwen/qwen3.8-27b\` in organization \`org_01kt9yam9ge69tzdqjyxsgyjkg\` service tier \`on \[... 163 chars elided ...\] request's expected output) and try again. Need more tokens? Upgrade to Dev Tier today at https\://console.groq.com/settings/billing\].
❗ `refund_request` — Groq call for model 'qwen/qwen3.8-27b' failed: rate limit or quota exceeded, and it did not clear after 5 automatic retries honouring the delay the server asked for — wait for your quota window to reset, lower --runs, or check billing \[RateLimitError: Error code: 429 - Request too large for model \`qwen/qwen3.8-27b\` in organization \`org_01kt9yam9ge69tzdqjyxsgyjkg\` service tier \`on \[... 163 chars elided ...\] request's expected output) and try again. Need more tokens? Upgrade to Dev Tier today at https\://console.groq.com/settings/billing\].

**UNCHANGED (6)** ✅

→ No behavioral regressions found in the 1 scenario(s) where a CI-failing channel could see a change in content; in 5 no run called a tool, so none was live (`classify_sentiment`, `decline_pii`, `extract_total`, `format_contact_json`, `summarize_ticket`) and `qwen/qwen3.8-27b` is only partially cleared. A wrong-but-confident answer in those would have passed.
→ 2 scenario(s) were never replayed - the provider rejected them - so `qwen/qwen3.8-27b` is NOT fully cleared: `order_status`, `refund_request`. A rejected scenario is not a passing one; re-run, or fix what the provider named.

<sub>coverage: inert this run -- semantic judge (no `judge_model` configured); 5 of 6 scenario(s) called no tool, so no CI-failing channel could see a content change in them (`classify_sentiment`, `decline_pii`, `extract_total`, `format_contact_json`, `summarize_ticket`)</sub>