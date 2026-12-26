"""Send six small chat requests to gpt-6-luna, one sampling setting in each, and record the answers.

temperature 0, 0.1, 0.3, 0.7 and 1, and top_p 0.1, each alone, with no reasoning_effort.
probe_sampling.json holds the answers of 26 December 2026. The script that sent those also sent
requests this folder leaves out, so it is not here. This one sends the same six bodies; it was
written for this folder and had not been run with a key when it was published.

The key is read from OPENAI_API_KEY. It is sent only on a connection whose certificate chains to
certifi's public list, so behind a proxy that signs traffic itself the script stops. It is never
printed or saved, and anything shaped like a key or like a project or organisation id is taken out
of error text. The script stops at the first 401 or 429: such an answer says nothing about the
setting that was sent.

    python probe_sampling.py <out.json>
    python probe_sampling.py selftest      no key and no network: tests what is taken out
"""

import datetime
import json
import os
import re
import ssl
import sys
from pathlib import Path

import certifi
import httpx

URL = "https://api.openai.com/v1/chat/completions"
MODEL = "gpt-6-luna"
MESSAGES = [{"role": "user", "content": "Reply with the word ok."}]
MAX_COMPLETION_TOKENS = 64
SETTINGS = [
    ("temperature", 0),
    ("temperature", 0.1),
    ("temperature", 0.3),
    ("temperature", 0.7),
    ("temperature", 1),
    ("top_p", 0.1),
]


def body(name: str, value: float) -> dict:
    return {
        "model": MODEL,
        "messages": MESSAGES,
        "max_completion_tokens": MAX_COMPLETION_TOKENS,
        name: value,
    }


def redact(value, key: str = ""):
    """A text without the key, key shapes, and project and organisation ids. Else unchanged."""
    if not isinstance(value, str):
        return value
    if key:
        value = value.replace(key, "[key]")
    value = re.sub(r"\bsk-[A-Za-z0-9_*.\-]+", "[key]", value)
    return re.sub(r"\b(proj|org)[_-][A-Za-z0-9_-]+", r"[\1 id]", value)


def client() -> httpx.Client:
    """Public certificate authorities only; no proxy and no .netrc from the environment."""
    context = ssl.create_default_context(cafile=certifi.where())
    return httpx.Client(verify=context, trust_env=False, timeout=60)


def send(http: httpx.Client, key: str, name: str, value: float) -> dict:
    """One request, reduced to the fields we keep. The answer's text and headers are not kept."""
    sent = body(name, value)
    try:
        r = http.post(URL, headers={"Authorization": f"Bearer {key}"}, json=sent)
    except httpx.HTTPError as problem:
        # The type only: the message could carry the request's headers.
        raise SystemExit(f"{name} {value}: {type(problem).__name__}; stopped") from None
    try:
        answer = r.json()
    except ValueError:
        answer = {}
    error = None
    if r.status_code != 200:
        given = answer.get("error") or {}
        kept = ("type", "code") if r.status_code == 401 else ("type", "code", "param", "message")
        error = {k: redact(given.get(k), key) for k in kept}
    return {
        "at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "label": f"{name} {value}",
        "sent": sent,
        "status": r.status_code,
        "error": error,
        "finish_reason": (answer.get("choices") or [{}])[0].get("finish_reason"),
        "served": answer.get("model"),
        "usage": answer.get("usage"),
    }


def selftest() -> None:
    fake = "sk-proj-abc_DEF-123"
    plain = "'temperature' does not support 0 with this model. Use {\"top_p\": 1}."
    cases = [
        (f"Bad key {fake}.", fake, "Bad key [key]."),
        ("Incorrect key: sk-ab***yz", "", "Incorrect key: [key]"),
        ("a key of another shape: Zz9_k", "Zz9_k", "a key of another shape: [key]"),
        ("see /settings/proj_AbC123/limits", "", "see /settings/[proj id]/limits"),
        ("organization org-XyZ9 is over", "", "organization [org id] is over"),
        (plain, fake, plain),
        (None, fake, None),
    ]
    for text, key, want in cases:
        if redact(text, key) != want:
            sys.exit(f"redaction failed on case {text!r}")
    print(f"redaction ok on {len(cases)} cases; nothing was sent")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "selftest":
        selftest()
        return
    out = Path(sys.argv[1])
    if out.exists():
        sys.exit(f"{out} exists; name a new file")
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        sys.exit("OPENAI_API_KEY is missing or holds an unexpected character")
    records = []
    with client() as http:
        for name, value in SETTINGS:
            record = send(http, key, name, value)
            records.append(record)
            out.write_text(
                json.dumps(records, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            print(json.dumps({k: record[k] for k in ("label", "status", "error")}), flush=True)
            if record["status"] in (401, 429):
                sys.exit(f"stopped at a {record['status']}: it says nothing about the setting")


if __name__ == "__main__":
    main()
