"""Probe what a gpt-5-family request shape does on its named GPT-6 replacement.

One small call per row; prints status and OpenAI's error code/param/message. No key is printed.
"""

import json
import os

import truststore

truststore.inject_into_ssl()
import httpx  # noqa: E402 - after truststore, as it was run

KEY = os.environ["OPENAI_API_KEY"]
H = {"Authorization": f"Bearer {KEY}"}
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
PLAIN = [{"role": "user", "content": "Reply with the word ok."}]

rows = [
    ("gpt-5-mini", "chat plain", {"messages": PLAIN, "max_completion_tokens": 300}),
    (
        "gpt-5-mini",
        "chat tools",
        {"messages": MSG, "tools": TOOLS, "max_completion_tokens": 300},
    ),
    ("gpt-6.1-terra", "chat plain", {"messages": PLAIN, "max_completion_tokens": 300}),
    (
        "gpt-6.1-terra",
        "chat tools",
        {"messages": MSG, "tools": TOOLS, "max_completion_tokens": 300},
    ),
    (
        "gpt-6.1-terra",
        "chat tools effort none",
        {
            "messages": MSG,
            "tools": TOOLS,
            "reasoning_effort": "none",
            "max_completion_tokens": 300,
        },
    ),
    (
        "gpt-6.1-terra",
        "chat effort minimal",
        {
            "messages": PLAIN,
            "reasoning_effort": "minimal",
            "max_completion_tokens": 300,
        },
    ),
    ("gpt-6.1-terra", "chat max_tokens", {"messages": PLAIN, "max_tokens": 300}),
    (
        "gpt-6.1-terra",
        "chat temperature 1",
        {"messages": PLAIN, "temperature": 1, "max_completion_tokens": 300},
    ),
    (
        "gpt-6.1-terra",
        "chat temperature 0.2",
        {"messages": PLAIN, "temperature": 0.2, "max_completion_tokens": 300},
    ),
    ("gpt-6.1-sol", "chat plain", {"messages": PLAIN, "max_completion_tokens": 300}),
    (
        "gpt-6.1-sol",
        "chat tools",
        {"messages": MSG, "tools": TOOLS, "max_completion_tokens": 300},
    ),
    (
        "gpt-6.1-sol",
        "chat effort none",
        {"messages": PLAIN, "reasoning_effort": "none", "max_completion_tokens": 300},
    ),
    (
        "gpt-6.1-sol",
        "chat effort minimal",
        {
            "messages": PLAIN,
            "reasoning_effort": "minimal",
            "max_completion_tokens": 300,
        },
    ),
    (
        "gpt-6-luna",
        "chat tools",
        {"messages": MSG, "tools": TOOLS, "max_completion_tokens": 300},
    ),
    (
        "gpt-6-luna",
        "chat tools effort none",
        {
            "messages": MSG,
            "tools": TOOLS,
            "reasoning_effort": "none",
            "max_completion_tokens": 300,
        },
    ),
    (
        "gpt-6-luna",
        "chat effort minimal",
        {
            "messages": PLAIN,
            "reasoning_effort": "minimal",
            "max_completion_tokens": 300,
        },
    ),
]
resp_rows = [
    (
        "gpt-6.1-terra",
        "responses tools",
        {
            "input": "What is the weather in Paris? Use the tool.",
            "tools": [
                {
                    "type": "function",
                    "name": "get_weather",
                    "description": "Get the weather for a city",
                    "parameters": TOOLS[0]["function"]["parameters"],
                }
            ],
            "max_output_tokens": 300,
        },
    ),
]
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
            "tool_calls": bool((ch.get("message") or {}).get("tool_calls")),
            "served": j.get("model"),
        }
        out.append(rec)
        print(json.dumps(rec, ensure_ascii=False))
    for model, label, body in resp_rows:
        r = c.post(
            "https://api.openai.com/v1/responses",
            headers=H,
            json={"model": model, **body},
        )
        j = r.json()
        e = j.get("error") or {}
        rec = {
            "model": model,
            "shape": label,
            "status": r.status_code,
            "code": e.get("code"),
            "message": e.get("message"),
            "output_types": [o.get("type") for o in j.get("output") or []],
            "served": j.get("model"),
        }
        out.append(rec)
        print(json.dumps(rec, ensure_ascii=False))
json.dump(out, open("probe_gpt6.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
