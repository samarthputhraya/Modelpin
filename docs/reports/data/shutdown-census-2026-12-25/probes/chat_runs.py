"""Send 8 prompts 5 times each under three settings, interleaved so the time of day affects all
three alike:

  gpt-4o           : max_tokens 16384, temperature 0.7
  gpt-6-luna:dft   : max_completion_tokens 16384, no temperature, no reasoning_effort
  gpt-6-luna:none  : max_completion_tokens 16384, temperature 0.7, reasoning_effort "none"

Four of the 8 prompts also carry response_format {"type": "json_object"}. The script stops at
the first answer that is not HTTP 200 and writes its file only at the end, so a file of 120 rows
means 120 answers with status 200. No key is printed.

This is the record of how each request body was built. It is not runnable from this folder: the
8 prompt files (`scenarios/*.json`, each with `id` and `input`: messages, max_tokens, temperature
and, for four of them, response_format) were rendered from the code of one open-source
data-integration project and are not published here. `chat_runs_120.tsv` holds one row per
answer, without the prompt and without the answer text.
"""

import json
import os
import time
from pathlib import Path

import truststore

truststore.inject_into_ssl()
import httpx  # noqa: E402 - after truststore, as it was run

here = Path(__file__).resolve().parent
KEY = os.environ["OPENAI_API_KEY"]
URL = "https://api.openai.com/v1/chat/completions"
RUNS = 5
scen = [
    json.loads(f.read_text(encoding="utf-8")) for f in sorted((here / "scenarios").glob("*.json"))
]


def body_for(arm: str, inp: dict) -> dict:
    if arm == "gpt-4o":
        b = {
            "model": "gpt-4o",
            "max_tokens": inp["max_tokens"],
            "messages": inp["messages"],
            "temperature": inp["temperature"],
        }
    else:
        b = {
            "model": "gpt-6-luna",
            "max_completion_tokens": inp["max_tokens"],
            "messages": inp["messages"],
        }
        if arm.endswith(":none"):
            b["temperature"] = inp["temperature"]
            b["reasoning_effort"] = "none"
    if "response_format" in inp:
        b["response_format"] = inp["response_format"]
    return b


rows = []
with httpx.Client(timeout=180) as c:
    for i in range(RUNS):
        for s in scen:
            for arm in ("gpt-4o", "gpt-6-luna:dft", "gpt-6-luna:none"):
                body = body_for(arm, s["input"])
                t0 = time.perf_counter()
                r = c.post(URL, headers={"Authorization": f"Bearer {KEY}"}, json=body)
                ms = (time.perf_counter() - t0) * 1000
                j = r.json()
                if r.status_code != 200:
                    raise SystemExit(
                        f"{s['id']} {arm}: HTTP {r.status_code} {j.get('error', {}).get('message')}"
                    )
                u = j["usage"]
                rows.append(
                    {
                        "key": f"{s['id']}|{arm}|{i}",
                        "content": j["choices"][0]["message"].get("content") or "",
                        "latency_ms": ms,
                        "tokens_in": u["prompt_tokens"],
                        "tokens_out": u["completion_tokens"],
                        "reasoning_tokens": (u.get("completion_tokens_details") or {}).get(
                            "reasoning_tokens"
                        ),
                        "finish_reason": j["choices"][0].get("finish_reason"),
                        "incomplete_reason": None,
                        "model_id": j.get("model"),
                        "sent_keys": sorted(body),
                    }
                )
        print("run", i, "done,", len(rows), "answers", flush=True)

with open(here / "outputs_effort.jsonl", "w", encoding="utf-8") as fh:
    for r in rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(rows), "answers")
