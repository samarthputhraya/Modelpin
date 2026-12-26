"""Follow-up probe: max_tokens on gpt-6-luna. One small call; no key is printed."""

import json
import os

import truststore

truststore.inject_into_ssl()
import httpx  # noqa: E402 - after truststore, as it was run

H = {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]}
with httpx.Client(timeout=120) as c:
    r = c.post(
        "https://api.openai.com/v1/chat/completions",
        headers=H,
        json={
            "model": "gpt-6-luna",
            "messages": [{"role": "user", "content": "Reply with the word ok."}],
            "max_tokens": 2000,
            "temperature": 0.1,
            "top_p": 0.1,
        },
    )
    e = r.json().get("error") or {}
    rec = {
        "model": "gpt-6-luna",
        "shape": "max_tokens 2000 + temperature 0.1 + top_p 0.1",
        "status": r.status_code,
        "param": e.get("param"),
        "code": e.get("code"),
        "message": e.get("message"),
    }
print(json.dumps(rec))
json.dump([rec], open("probe5.json", "w"), indent=1)
