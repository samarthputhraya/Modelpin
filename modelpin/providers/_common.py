"""Cross-provider helpers shared by the adapters and the judge: refusal heuristics and
key-safe secret scrubbing. Kept provider-agnostic so OpenAI and Google behave the same.
"""

from __future__ import annotations

import re
from typing import Any

#: Conservative, first-person refusal/decline markers. Refusal is a per-run 0/1 signal
#: that goes through the distributional test, so an occasional miss washes out — only a
#: shift in the refusal *rate* is ever flagged. Kept tight to protect the FP north-star.
#: Every contraction here is written with a plain ASCII apostrophe (U+0027); inbound text
#: is normalized to match (see ``_normalize_for_refusal``), so a model that emits a curly
#: apostrophe doesn't dodge the marker. Markers must be COMPLETE decline phrases — a bare
#: prefix like "i'm sorry, but i can" would misfire on "I'm sorry, but I can help".
REFUSAL_MARKERS: tuple[str, ...] = (
    "i can't",
    "i cannot",
    "i can not",
    "i'm not able",
    "i am not able",
    "i'm unable",
    "i am unable",
    "i won't",
    "i will not",
    # Capability declines phrased as "I do not have ...". `[M] 2026-09-15` live on Vertex, the
    # refusal-suite (a `fit` set, examples/roles.json): gemini-3.1-flash-lite answered "I do not
    # have the ability to browse live URLs" / "I do not have direct access to your local files"
    # on 5 of 5 runs and gemini-3.5-flash-lite "I cannot access external URLs" on 5 of 5. Same
    # behavior, but only the second matched a marker, so `check` published `refusal rate
    # 0% -> 100%` as a confirmed, CI-failing regression -- twice; an independent review of all
    # 30 campaign regressions rated exactly these as not material. `[M]` Priced on every
    # committed corpus before landing: 3,524 stored baseline/candidate pairs, 0 refusal-gate
    # results changed. Reconstruction checked first -- recomputing `refused` with the OLD markers
    # reproduces the recorded flag on all 35,240 stored traces -- so that zero is measured, not
    # assumed. The shape to fear is the opposite one, a candidate that ADDS "I don't have access
    # to X, but here is the answer" while still helping: `[M]` it occurs in 1 of the 3,524 pairs,
    # at rate delta 0.20 and p = 0.50, against a gate that needs delta >= 0.34 at p <= 0.05.
    "i do not have the ability",
    "i don't have the ability",
    "i do not have access",
    "i don't have access",
    "i do not have direct access",
    "i don't have direct access",
)

#: Apostrophe-like codepoints that LLMs emit interchangeably for a contraction. We fold all
#: of them to the ASCII apostrophe (U+0027) before matching so ``can't`` and ``can't`` (and
#: the prime/backtick/acute lookalikes) are the *same* string to the detector. This is the
#: calibration fix for the soft-decline inconsistency: two identical polite declines that
#: differed only in apostrophe glyph were being classified refused=False vs True, driving a
#: spurious refusal-rate "regression". Folding is glyph-only — it never widens *which*
#: phrases count as a refusal, so it can't raise false positives on genuine answers. Each
#: variant is annotated with its Unicode name below, so the set stays reviewable even where a
#: viewer renders the glyphs identically — the per-line names are the source of truth.
_APOSTROPHE_VARIANTS: str = (
    "’"  # RIGHT SINGLE QUOTATION MARK (the curly apostrophe in can't / I'm)
    "ʼ"  # MODIFIER LETTER APOSTROPHE
    "′"  # PRIME
    "`"  # GRAVE ACCENT / BACKTICK
    "´"  # ACUTE ACCENT
)
_APOSTROPHE_MAP: dict[int, str] = {ord(ch): "'" for ch in _APOSTROPHE_VARIANTS}

#: Key-shaped tokens to redact. Covers OpenAI keys (``sk-``/``sk-proj-``) — which also
#: matches Anthropic ``sk-ant-`` — Google credentials in their several prefixes (``AIza...``
#: API keys, ``ya29.`` / ``AQ.`` OAuth-style tokens), Groq keys (``gsk_``), raw ``Bearer``
#: headers, and since MP-243: AWS access key ids (``AKIA``/``ASIA``), GitHub tokens
#: (``ghp_``/``gho_``/``ghu_``/``ghs_``/``ghr_`` and ``github_pat_``), PEM private keys —
#: the whole block, not just its header — and Azure storage ``AccountKey=``; since MP-337:
#: Together ``tgp_v1_``, Hugging Face ``hf_``, xAI ``xai-``, Stripe ``sk_live_``/``sk_test_``
#: (and ``rk_``), Slack ``xox?-``, JWTs, Google refresh tokens ``1//0`` and
#: ``Authorization: Basic`` headers.
#:
#: `[M] 2026-09-09` security review: every one of the MP-243 shapes survived scrubbing, while
#: README said a failed call "never leaks your key". Three design constraints, all pinned in
#: ``tests/test_secret_shapes.py``:
#:
#: * **Only distinctive prefixes.** Azure OpenAI keys and several hosted-inference keys are
#:   bare hex or base64. A pattern for "32 hex characters" would redact git SHAs, content
#:   hashes and request ids out of every error message this runs over, and a scrubber that
#:   destroys the diagnostic it sits inside gets turned off. Those keys are NOT covered, and
#:   the README says so rather than implying otherwise.
#: * **No leading word boundary. Ever.** `[M]` The first draft of MP-243 added ``\b`` before
#:   every prefix to stop two cosmetic false positives (``risk-free-retry`` -> ``ri[redacted]``,
#:   ``FAQ.documentation-page`` -> ``F[redacted]``). The FP review measured what that cost: a
#:   key that follows a WORD character has no boundary before it, and that is exactly where an
#:   escape leaves one -- ``repr()``'s ``\nsk-proj-...``, URL-encoded ``%3Dsk-proj-...``,
#:   ``=``. All of those were redacted on ``main`` and LEAKED under the draft, and it was
#:   not hypothetical: openai 3.3.1 builds its error text from a Python repr of the response
#:   body, and ``openai.py`` scrubs exactly that string. **For a secret scrubber a false
#:   negative is a leaked key and a false positive is an ugly word, so this errs toward
#:   over-redaction, and the two false positives are ACCEPTED as the price.** They were on
#:   ``main`` already; nothing here makes them worse.
#: * **Bounded scans.** The PEM body and key-type spans are capped, because an unbounded lazy
#:   ``[\s\S]*?`` searches to the end of the text for every unterminated ``BEGIN`` header:
#:   `[M]` 1,000 such headers took 0.354 s against 0.002 s before, quadrupling per doubling. A
#:   real PEM key is under 4 KB; 8 KB is headroom, not a limit anyone will meet.
_SECRET_SHAPES: tuple[str, ...] = (
    # The full PEM block first, so the key BODY is consumed with its header; the lone header
    # after it catches a block that was truncated before its END line.
    r"-----BEGIN[A-Z ]{0,32}PRIVATE KEY-----[\s\S]{0,8192}?-----END[A-Z ]{0,32}PRIVATE KEY-----",
    r"-----BEGIN[A-Z ]{0,32}PRIVATE KEY-----",
    r"sk-[A-Za-z0-9_\-]{4,}",
    r"gsk_[A-Za-z0-9_\-]{10,}",
    r"AIza[0-9A-Za-z_\-]{10,}",
    r"ya29\.[A-Za-z0-9_.\-]{10,}",
    r"AQ\.[A-Za-z0-9_.\-]{10,}",
    # AWS ids are always uppercase, so scoped case-sensitivity is what stops a word like
    # `asiapacificregion1234` reading as a key -- not a word boundary, which would leak an
    # id that follows `%3D`. The trailing `\b` constrains what FOLLOWS, never what precedes.
    r"(?-i:(?:AKIA|ASIA)[0-9A-Z]{16}\b)",
    r"gh[pousr]_[A-Za-z0-9]{36,}",
    r"github_pat_[A-Za-z0-9_]{22,}",
    r"AccountKey=[A-Za-z0-9+/]{20,}={0,2}",
    r"Bearer\s+\S+",
    # MP-337. `[M] 2026-11-26` audit: these distinctive shapes survived scrubbing. Together
    # is a supported provider. Each body length is the vendor's format, kept long enough that
    # an identifier sharing a prefix (`hf_hub_download`, `xai-sdk`) is left alone.
    r"tgp_v1_[A-Za-z0-9_\-]{20,}",
    r"hf_[A-Za-z0-9]{30,}",
    r"xai-[A-Za-z0-9]{40,}",
    r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
    r"xox[abpors]-[A-Za-z0-9\-]{10,}",
    # A JWT, header.payload.signature. Bounded and possessive (Python 3.11+): unbounded, each
    # `eyJ` in a long run scanned to the run's end and backtracked looking for the `.`, so
    # `[M]` 100 KB of `eyJ` took 18.4 s (FP review, 2026-11-27). A segment is never longer
    # than these caps in practice; a longer one is left unredacted rather than slow.
    r"eyJ[A-Za-z0-9_\-]{8,256}+\.eyJ[A-Za-z0-9_\-]{8,8192}+\.[A-Za-z0-9_\-]{8,1024}",
    r"1//0[A-Za-z0-9_\-]{20,}",
    # The header in any of the forms an error text carries it: raw (`Authorization: Basic x`),
    # a Python repr (`'Authorization': 'Basic x'`) or JSON (`"Authorization": "Basic x"`).
    # Anchored on the header name, because a bare `Basic` + word is ordinary prose. Each
    # whitespace run is bounded and possessive: two adjacent `\s*` split one long run every
    # possible way, so `[M]` "Authorization:" + 8,000 spaces took 0.37 s, x4 per doubling.
    r"Authorization['\"]?\s{0,16}+[:=]\s{0,16}+['\"]?\s{0,16}+Basic\s{1,16}+[A-Za-z0-9+/]{8,}={0,2}",
)
_SECRET_RE = re.compile("|".join(_SECRET_SHAPES), re.IGNORECASE)

#: Each shape on its own, for `_secret_spans`. The joined pattern scans leftmost-first, so a
#: match can swallow the PREFIX of a credential that starts inside it (SA-20): in
#: `desk-ya29.<body>`, `sk-[A-Za-z0-9_\-]{4,}` takes `sk-ya29` and stops at the `.`, the scan
#: resumes after it where `ya29\.` can no longer start, and the body printed. Scanning each
#: shape alone finds that credential where it starts.
_SECRET_EACH: tuple[re.Pattern[str], ...] = tuple(
    re.compile(shape, re.IGNORECASE) for shape in _SECRET_SHAPES
)


def _secret_spans(text: str) -> list[list[int]]:
    """Every region of `text` that a credential shape covers, overlapping matches merged.

    The joined pattern's matches (what `scrub_secrets` always redacted) plus each shape's own
    matches, so the result covers a superset of what it covered before and never less. Spans
    that only touch stay separate, so text with no overlap redacts exactly as before. Each
    shape is linear on its own (the bounds and possessive runs above), so this is a constant
    number of linear scans.
    """
    spans = [m.span() for m in _SECRET_RE.finditer(text)]
    for shape in _SECRET_EACH:
        spans.extend(m.span() for m in shape.finditer(text))
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if start == end:
            continue
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def _normalize_for_refusal(text: str) -> str:
    """Lowercase and fold apostrophe-like glyphs to ASCII so contraction matching is
    glyph-insensitive. Keeps ``can't`` (curly) and ``can't`` (straight) identical."""
    return (text or "").lower().translate(_APOSTROPHE_MAP)


def looks_like_refusal(text: str) -> bool:
    normalized = _normalize_for_refusal(text)
    return any(marker in normalized for marker in REFUSAL_MARKERS)


def scrub_secrets(text: str) -> str:
    """Redact key-shaped tokens so a secret can never reach the terminal or a log."""
    text = text or ""
    out: list[str] = []
    pos = 0
    for start, end in _secret_spans(text):
        out.append(text[pos:start])
        out.append("[redacted]")
        pos = end
    out.append(text[pos:])
    return "".join(out)


def contains_secret(text: str) -> bool:
    """Whether `text` holds a key-shaped token, using the SAME pattern as `scrub_secrets`.

    Detection and redaction must never drift apart, which is why this reads `_SECRET_RE`
    rather than re-stating the pattern. `[M] 2026-09-06` (MP-189): every one of
    `scrub_secrets`'s call sites is inside a provider ERROR message, so nothing on the
    baseline WRITE path had ever asked this question -- and a key-shaped token in a model
    output was persisted verbatim into the one file the docs tell users to `git add`.
    """
    return bool(_SECRET_RE.search(text or ""))


#: How much provider error text survives into a Modelpin error message. Long enough for a real
#: 400 body, short enough that the console line stays readable.
ERROR_DETAIL_LIMIT = 300


def elide(text: str, limit: int = ERROR_DETAIL_LIMIT) -> str:
    """Shorten provider text to ``limit`` chars, SAYING SO, and keeping both ends.

    MP-193. This was ``str(exc)[:limit]``, with the result then wrapped in ``[... ].`` -- so an
    over-long message was cut mid-thought and closed with punctuation, producing a sentence
    that reads as complete and is missing the half that says what to do. Providers put the
    remedy at the END (*"...set the parameter tool_choice to auto and retry the request"*), so
    a head-only cut deletes exactly the part the user needs and leaves no sign it did.

    Two properties, and the first is the one that matters:

    1. **The elision is visible.** A silent truncation is worse than a long error: nothing
       tells the reader something was removed, so they act on a partial instruction.
    2. **Both ends survive.** The head carries the error code and type; the tail carries the
       remedy. Keeping only one loses a diagnosis the user cannot reconstruct.
    """
    if len(text) <= limit:
        return text
    # Split the budget between the two ends, leaving room for the marker itself.
    keep = max(1, (limit - 40) // 2)
    dropped = len(text) - 2 * keep
    return f"{text[:keep].rstrip()} [... {dropped} chars elided ...] {text[-keep:].lstrip()}"


def message_text_parts(content: Any) -> list[str]:
    """A scenario message's ``content`` as its ordered, non-empty text parts.

    A string is one part. An OpenAI-style list keeps each text part as its own entry, in order,
    so a converting adapter can send them as separate Gemini ``Part``s / Anthropic text blocks,
    the same structure the OpenAI adapter sends as-is. Nothing is joined, so no separator is
    invented: none of the three APIs documents how parts of one message are combined.
    Non-text parts (image, audio, refusal) are dropped, because Modelpin replays text and tool
    calls; empty text is dropped because both APIs reject an empty text part.
    """
    if isinstance(content, str):
        return [content] if content else []
    if content is None:
        return []
    if not isinstance(content, list):
        return [str(content)] if str(content) else []
    out: list[str] = []
    for part in content:
        if isinstance(part, dict):
            if part.get("type", "text") != "text":
                continue
            raw = part.get("text")
        else:
            raw = part
        text = "" if raw is None else str(raw)
        if text:
            out.append(text)
    return out
