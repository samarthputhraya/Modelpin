"""Send one plain chat request with `max_tokens` to gpt-6-luna and record the answer.

Request 1 is a body of three keys: model, messages, max_tokens. Request 2 is the same body with
`max_completion_tokens` in its place. Request 3 is request 1 on gpt-4o, as the control. No key is
printed.

    python probe_max_tokens.py <out.json>
"""

import json
import sys
import time

import truststore

truststore.inject_into_ssl()
import os  # noqa: E402 - after truststore, as it was run

import httpx  # noqa: E402 - after truststore, as it was run

KEY = os.environ["OPENAI_API_KEY"]
URL = "https://api.openai.com/v1/chat/completions"
MSG = [{"role": "user", "content": "hello"}]

PROBES = [
    (
        "max_tokens/gpt-6-luna",
        {"model": "gpt-6-luna", "max_tokens": 16384, "messages": MSG},
    ),
    (
        "max_completion_tokens/gpt-6-luna",
        {"model": "gpt-6-luna", "max_completion_tokens": 16384, "messages": MSG},
    ),
    (
        "max_tokens/gpt-4o (control)",
        {"model": "gpt-4o", "max_tokens": 16384, "messages": MSG},
    ),
]

out = []
with httpx.Client(timeout=120) as c:
    for name, body in PROBES:
        t0 = time.time()
        r = c.post(URL, headers={"Authorization": f"Bearer {KEY}"}, json=body)
        rec = {
            "probe": name,
            "sent_keys": sorted(body),
            "status": r.status_code,
            "seconds": round(time.time() - t0, 2),
        }
        j = r.json()
        if "error" in j:
            rec["error"] = {k: j["error"].get(k) for k in ("message", "type", "param", "code")}
        else:
            ch = j["choices"][0]
            rec["model"] = j.get("model")
            rec["finish_reason"] = ch.get("finish_reason")
            rec["content"] = (ch["message"].get("content") or "")[:120]
            rec["usage"] = j.get("usage")
        out.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
