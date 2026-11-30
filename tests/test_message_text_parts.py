"""MP-356: a scenario message whose `content` is an OpenAI-style list of parts.

The Google adapter wrote `str(content)` into the Gemini request, so a list of text parts reached
Gemini as the Python repr of that list. Both converting adapters now read content through one
helper, and keep each text part as its own Gemini Part / Anthropic text block -- the structure
the OpenAI adapter sends as-is -- with no separator invented. Offline: pure converters.
"""

from __future__ import annotations

import pytest

from modelpin.providers._common import message_text_parts
from modelpin.providers.anthropic import _to_messages
from modelpin.providers.google import _to_contents

PARTS = [{"type": "text", "text": "Answer in "}, {"type": "text", "text": "French."}]


def test_google_sends_each_text_part_never_the_repr() -> None:
    system, contents = _to_contents(
        [
            {"role": "system", "content": PARTS},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Line one."},
                    {"type": "text", "text": "Line two."},
                ],
            },
            {"role": "assistant", "content": [{"type": "text", "text": "Bonjour."}]},
        ]
    )
    assert system == "Answer in French."
    assert contents == [
        {"role": "user", "parts": [{"text": "Line one."}, {"text": "Line two."}]},
        {"role": "model", "parts": [{"text": "Bonjour."}]},
    ]
    assert "{'type'" not in repr(contents) + str(system)


def test_anthropic_keeps_a_string_a_string_and_a_list_as_text_blocks() -> None:
    _, out = _to_messages(
        [
            {"role": "user", "content": "plain"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Line one."},
                    {"type": "text", "text": "Line two."},
                ],
            },
        ]
    )
    assert out == [
        {"role": "user", "content": "plain"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Line one."},
                {"type": "text", "text": "Line two."},
            ],
        },
    ]


@pytest.mark.parametrize(
    "content",
    [
        "plain text",
        PARTS,
        [{"type": "text", "text": "a"}, {"type": "image_url", "image_url": {"url": "x"}}],
        ["bare", " strings"],
        None,
        "",
    ],
    ids=["string", "text-parts", "non-text-part-dropped", "bare-strings", "none", "empty"],
)
def test_google_and_anthropic_send_the_same_text_parts(content) -> None:
    """The same scenario must put the same words, in the same parts, in front of every vendor."""
    expected = message_text_parts(content)
    _, g = _to_contents([{"role": "user", "content": content}])
    g_parts = [p["text"] for p in g[0]["parts"]] if g else []
    _, a = _to_messages([{"role": "user", "content": content}])
    body = a[0]["content"] if a else []
    a_parts = [body] if isinstance(body, str) else [b["text"] for b in body]
    assert g_parts == expected
    assert a_parts == expected


def test_no_empty_text_part_reaches_either_vendor() -> None:
    """Vertex 400s on `{"text": ""}`; Anthropic 400s on an empty or whitespace-only block."""
    messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": None},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]},
        {"role": "user", "content": [{"type": "text", "text": ""}]},
        {"role": "assistant", "content": [{"type": "refusal", "refusal": "no"}]},
        {"role": "user", "content": []},
    ]
    _, g = _to_contents(messages)
    assert g == [{"role": "user", "parts": [{"text": "first"}]}]
    _, a = _to_messages(messages + [{"role": "user", "content": "   "}])
    assert a == [{"role": "user", "content": "first"}]


def test_message_text_shapes() -> None:
    # MP-372 removed the joined reader, `message_text`: its "" join glued words, and every
    # caller now takes the parts (the adapters send them as parts, the judge task one per line).
    assert message_text_parts(PARTS) == ["Answer in ", "French."]
    assert message_text_parts(None) == []
    assert message_text_parts(7) == ["7"]
    assert message_text_parts([{"type": "text"}]) == []
    # A null text field is no text, not the word "None".
    assert message_text_parts([{"type": "text", "text": None}, {"type": "text", "text": "x"}]) == [
        "x"
    ]
    assert message_text_parts([{"type": "text", "text": None}]) == []
