"""A credential glued after another shape's prefix is redacted whole (SA-20).

`[M] 2026-11-30` (security review, reproduced on `main`): the key pattern is one alternation
scanned leftmost-first. At `sk-` in `desk-ya29.<body>` the `sk-` shape took `sk-ya29` and
stopped at the `.`; the scan resumed after it, where `ya29\\.` could no longer start, so the
BODY printed: `de[redacted].A0AfH6SMBxyz...`. The same happened to `AccountKey=`,
`Authorization: Basic`, a JWT's payload and signature, and a PEM key's body, after any word
ending in `sk-` (desk-, task-, risk-, flask-) or after `Bearer`.

Scrubbing now also scans each shape alone and redacts the union, so a credential is found
where it starts, whatever matched before it. Text with no overlapping shapes redacts exactly as
before.
"""

from __future__ import annotations

import time

import pytest

from modelpin.providers._common import (
    _SECRET_RE,
    _SECRET_SHAPES,
    _secret_spans,
    contains_secret,
    scrub_secrets,
)

JWT = (
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkphbmUifQ"
    ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
)
PEM_BODY = "MIIEowIBAAKCAQEA0Z3VS5JJcds3xfn"
PEM = f"-----BEGIN RSA PRIVATE KEY-----\n{PEM_BODY}\n-----END RSA PRIVATE KEY-----"

#: (text, the part that must not survive). Each is the review's case or the same mechanism.
GLUED = {
    "ya29 after desk-": ("desk-ya29.A0AfH6SMBxyz1234567890QWERTY", "A0AfH6SMBxyz1234567890QWERTY"),
    "AccountKey after task-": (
        "task-AccountKey=abcdEFGH1234abcdEFGH1234==",
        "abcdEFGH1234abcdEFGH1234",
    ),
    "Basic auth after risk-": (
        "risk-Authorization: Basic dXNlcjpwYXNzd29yZA==",
        "dXNlcjpwYXNzd29yZA",
    ),
    "JWT after flask-": (f"flask-{JWT}", JWT.split(".", 1)[1]),
    "PEM after desk-": (f"desk-{PEM}", PEM_BODY),
    "Basic auth after Bearer": (
        "Bearer Authorization: Basic dXNlcjpwYXNzd29yZA==",
        "dXNlcjpwYXNzd29yZA",
    ),
}


@pytest.mark.parametrize("label", sorted(GLUED))
def test_a_credential_glued_after_another_prefix_is_redacted_whole(label: str) -> None:
    text, body = GLUED[label]
    for context in (text, f"provider error: {text} (see docs)", f'{{"detail": "{text}"}}'):
        out = scrub_secrets(context)
        assert body not in out, f"{label}: the credential body survived: {out!r}"
        assert contains_secret(context)


@pytest.mark.parametrize("label", sorted(GLUED))
def test_a_credential_glued_after_another_prefix_is_redacted_whole_in_prose(label: str) -> None:
    """The same cases through the prose scrubber that quotes model output (MP-357).
    `[M] 2026-12-15` review: the first MP-357 version scanned the joined pattern alone,
    so all six printed whole, in 24 of 24 contexts. The warning for these cases is the strict
    `contains_secret`, which the test above already holds."""
    from modelpin.providers._common import scrub_prose_secrets

    text, body = GLUED[label]
    for context in (
        text,
        f"provider error: {text} (see docs)",
        f'{{"detail": "{text}"}}',
        f"Sure, here it is: {text} - keep it safe.",
    ):
        out = scrub_prose_secrets(context)
        assert body not in out, f"{label}: the credential body survived: {out!r}"
        assert contains_secret(context), f"{label}: no warning for {context!r}"


def test_text_with_no_overlapping_shapes_redacts_exactly_as_before() -> None:
    """The union adds coverage only where shapes overlap; elsewhere the output is unchanged,
    including two credentials that merely touch (two markers, as before)."""
    cases = [
        "no secret here at all",
        "key sk-proj-abcd1234EFGH5678 failed",
        "two: sk-aaaa1111 and gsk_bbbbbbbbbbbb2222",
        "separated by a comma: sk-aaaa1111,ghp_" + "A" * 36,
        # Truly touching: the AccountKey body ends at `==`, and `sk-` starts on the next
        # character. Two markers, as before, not one.
        "touching: AccountKey=abcdEFGH1234abcdEFGH1234==sk-proj1234abcd",
        "risk-free and desk-side",  # the accepted over-redactions, unchanged
    ]
    for text in cases:
        assert scrub_secrets(text) == _SECRET_RE.sub("[redacted]", text), text
    assert scrub_secrets(cases[-2]).count("[redacted]") == 2


def test_the_new_over_redaction_is_the_accepted_kind() -> None:
    """FP review 2026-12-03. Scanning `Bearer\\s+\\S+` on its own also finds a `bearer`
    that the joined scan swallowed into `risk-bearer`, so the next word is redacted too:
    "risk-bearer of the contract" loses "of". Over-redaction, the accepted direction (see
    test_secret_shapes.py); pinned so a change in either direction is a decision."""
    text = "the risk-bearer of the contract"
    assert scrub_secrets(text) == "the ri[redacted] the contract"
    assert _SECRET_RE.sub("[redacted]", text) == "the ri[redacted] of the contract"


def test_the_joined_pattern_is_exactly_the_shapes() -> None:
    """Detection (`contains_secret`) and redaction read the same shapes: one list, joined."""
    assert _SECRET_RE.pattern == "|".join(_SECRET_SHAPES)


def test_redaction_never_covers_less_than_the_joined_pattern() -> None:
    """Every character the joined pattern redacted is still redacted (a superset, never less),
    compared character by character. `[M] 2026-12-03` the same check over 50,000 random
    strings dense in key prefixes found 0 characters covered before and not after."""
    texts = [t for t, _ in GLUED.values()] + [
        "sk-proj-abcd1234EFGH5678 and Bearer abc.def and AKIAIOSFODNN7EXAMPLE",
        f"mixed {JWT} then ghp_{'B' * 36} then {PEM}",
        "the risk-bearer of the contract",
    ]
    for text in texts:
        before = {i for m in _SECRET_RE.finditer(text) for i in range(*m.span())}
        after = {i for start, end in _secret_spans(text) for i in range(start, end)}
        assert before <= after, text


def _seconds(text: str) -> float:
    """The best of three runs, so one scheduler pause under a loaded full-suite run cannot
    fail the ratio below (`[M] 2026-12-03` a single timing did once, in a full run)."""
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        scrub_secrets(text)
        best = min(best, time.perf_counter() - t0)
    return best


def test_scanning_each_shape_stays_linear() -> None:
    """A constant number of linear scans: 4x the input costs about 4x, never 16x. A growth
    ratio, for the reason the PEM test in test_secret_shapes.py gives. `[M] 2026-12-03` the
    constant: 1 MB of README words took 144 ms before and 289 ms after; a 190-character
    provider error 20 us before and 44 us after."""
    unit = "desk-ya29.A0AfH6SMBxyz1234567890 risk-Authorization: Basic dXNlcjpw== "
    small = max(_seconds(unit * 2_000), 1e-3)
    large = _seconds(unit * 8_000)
    assert (
        large / small < 8.0
    ), f"4x the text cost {large / small:.1f}x ({small:.4f} -> {large:.4f} s)"
