"""Second probe: tools with an explicit reasoning_effort on Chat Completions, and gpt-5-mini's
own shapes for comparison. One small call per row; no key is printed."""

import json
import os

import truststore

truststore.inject_into_ssl()
import httpx  # noqa: E402 - after truststore, as it was run

H = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
MSG = [{"role": "user", "content": "What is the weather in Paris? Use the tool."}]
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get the weather for a city",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        },
    }
]
rows = []
for model in ("gpt-6.1-terra", "gpt-6.1-sol", "gpt-6-luna", "gpt-5-mini", "gpt-5"):
    for effort in ("low", "medium"):
        rows.append(
            (
                model,
                f"chat tools effort {effort}",
                {
                    "messages": MSG,
                    "tools": TOOLS,
                    "tool_choice": "auto",
                    "reasoning_effort": effort,
                    "max_completion_tokens": 400,
                },
            )
        )
rows.append(
    (
        "gpt-5",
        "chat tools effort minimal",
        {
            "messages": MSG,
            "tools": TOOLS,
            "reasoning_effort": "minimal",
            "max_completion_tokens": 400,
        },
    )
)
rows.append(
    (
        "o3",
        "chat tools",
        {"messages": MSG, "tools": TOOLS, "max_completion_tokens": 400},
    )
)
out = []
with httpx.Client(timeout=120) as c:
    for model, label, body in rows:
        r = c.post(
            "https://api.openai.com/v1/chat/completions",
            headers=H,
            json={"model": model, **body},
        )
        j = r.json()
        e = j.get("error") or {}
        ch = (j.get("choices") or [{}])[0]
        rec = {
            "model": model,
            "shape": label,
            "status": r.status_code,
            "code": e.get("code"),
            "param": e.get("param"),
            "message": e.get("message"),
            "finish": ch.get("finish_reason"),
            "served": j.get("model"),
        }
        out.append(rec)
        print(json.dumps(rec, ensure_ascii=False))
json.dump(out, open("probe2.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
