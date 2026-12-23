"""Which credential shapes Modelpin redacts -- and, as importantly, which text it leaves alone.

MP-243. `[M] 2026-09-09` security review: `_SECRET_RE` covered OpenAI (`sk-`, which also
catches Anthropic's `sk-ant-`), Groq (`gsk_`), three Google shapes and raw `Bearer` headers,
and missed every other common credential a developer's environment holds -- AWS access key
ids, GitHub tokens, PEM private keys, Azure storage connection strings. Meanwhile
`README.md` said a failed call "never leaks your key", and the 0.1.0 CHANGELOG entry said
scrubbing covered "all output". It covers provider error messages; recorded evidence is
deliberately warned about rather than rewritten.

Every pattern added here has a DISTINCTIVE PREFIX. That is the design constraint, not an
oversight: many credentials -- Azure OpenAI keys, several hosted-inference keys -- are bare
hex or base64 with no prefix at all, and a pattern for "32 hex characters" would redact git
SHAs, content hashes, UUIDs and request ids out of every error message. A scrubber that
destroys the diagnostic it sits inside gets turned off. The negative cases below pin that.

THE MISTAKE THIS MODULE NOW GUARDS AGAINST. The first draft of MP-243 put a word boundary
`\\b` before every prefix, to stop two cosmetic false positives. The FP review measured the
cost: a key that follows a WORD character has no boundary before it -- and an escape sequence
leaves exactly that. `repr()` turns a newline into the two characters `\\n`, so the key after
it starts right after an `n`; URL-encoding turns `=` into `%3D`. Keys in those positions were
redacted on `main` and LEAKED under the draft. `openai` 3.3.1 builds its error text from a
Python repr of the response body, so this was the ordinary path, not an exotic one.

For a secret scrubber, a false negative is a leaked key and a false positive is an ugly word.
So the escaped-context cases below are the guard, and the two cosmetic false positives are
kept -- as accepted, documented, and pinned -- rather than traded for a leak.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from modelpin.providers._common import contains_secret, scrub_secrets

_OPENAI = "sk-proj-" + "A1b2C3d4E5f6G7h8I9j0K1l2"
_GOOGLE = "AIza" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4"
_AWS = "AKIAIOSFODNN7EXAMPLE"
_GITHUB = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"

#: Shaped like real credentials, but not real. Each is a format published by its vendor.
REDACTED = {
    "AWS access key id": _AWS,
    "AWS temporary key id": "ASIAIOSFODNN7EXAMPLE",
    "GitHub personal token": _GITHUB,
    "GitHub OAuth token": "gho_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
    "GitHub fine-grained PAT": "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz",
    "PEM private key": (
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA0Z3VS5JJcds3xfn\n"
        "-----END RSA PRIVATE KEY-----"
    ),
    "Azure storage connection string": (
        "DefaultEndpointsProtocol=https;AccountName=acct;"
        "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq==;"
    ),
    # Already covered before MP-243; kept so a regression in the OLD shapes is caught too.
    "OpenAI project key": _OPENAI,
    "Anthropic key": "sk-ant-" + "api03-A1b2C3d4E5f6G7h8",
    "Groq key": "gsk_" + "A1b2C3d4E5f6G7h8I9j0K1l2",
    "Google API key": _GOOGLE,
    # MP-337: shapes the 2026-11 audit measured surviving the scrubber.
    "Together key": "tgp_v1_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6",
    "Hugging Face token": "hf_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Qr",
    "xAI key": "xai-" + "A1b2C3d4E5f6G7h8I9j0" * 4,
    "Stripe secret key": "sk_live_" + "A1b2C3d4E5f6G7h8I9j0K1l2",
    "Stripe test key": "sk_test_" + "A1b2C3d4E5f6G7h8I9j0K1l2",
    "Slack bot token": "xoxb-" + "123456789012-1234567890123-A1b2C3d4E5f6G7h8",
    "JWT": "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0" + ".A1b2C3d4E5f6G7h8I9j0",
    "Google refresh token": "1//0" + "A1b2C3d4E5f6G7h8I9j0K1l2",
    "Basic auth header": "Authorization: Basic " + "dXNlcjpwYXNzd29yZA==",
    # The same header as a Python repr and as JSON, the forms SDK error text carries it in.
    "Basic auth header in a repr": "{'Authorization': 'Basic " + "dXNlcjpwYXNzd29yZA==" + "'}",
    "Basic auth header in JSON": '{"Authorization": "Basic ' + "dXNlcjpwYXNzd29yZA==" + '"}',
}

#: A key immediately after an escape sequence -- i.e. after a WORD character, where a leading
#: `\\b` cannot match. `[M] 2026-09-09` each of these was redacted on `main` and leaked under
#: the first draft of MP-243. The body is the key; everything before it is the escape.
ESCAPED = {
    "after repr() of a newline": (repr("token:\n" + _OPENAI), _OPENAI),
    "after URL-encoded '='": ("api_key%3D" + _OPENAI, _OPENAI),
    "after unicode-escaped '='": ("key\\u003d" + _OPENAI, _OPENAI),
    "Google key after URL-encoded '='": ("key%3D" + _GOOGLE, _GOOGLE),
    "AWS id after URL-encoded '='": ("aws_key%3D" + _AWS, _AWS),
    "GitHub token after URL-encoded '='": ("token%3D" + _GITHUB, _GITHUB),
}

#: Text that looks technical but is not a credential, and must survive untouched. Each of these
#: routinely appears INSIDE the error messages this scrubber runs over.
PRESERVED = {
    "git commit SHA": "e578589922ee68497f85d7157ba6fd4d68a5ab6a",
    "sha256 digest": "sha256:5cba1dc8b691f3e2a4c7d9b0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0",
    "UUID request id": "req_7f3e9a2c-1b4d-4e8f-9a6c-2d5b8e1f4a7c",
    "model id": "gpt-4o-mini-2024-07-18",
    "ordinary word": "ASKING",
    "public key header": "-----BEGIN PUBLIC KEY-----",
    # Case-sensitivity, NOT a word boundary, is what keeps this from reading as an AWS id.
    "a region-shaped word": "asiapacificregion1234",
    # MP-337: identifiers that share a new prefix, and the word "Basic" in prose.
    "a Hugging Face function name": "hf_hub_download",
    "an xAI SDK package": "xai-sdk",
    "a snake_case setting": "sk_live_mode",
    "the word Basic in prose": "Basic authentication is not supported",
    "a relative path": "1//0",
}

#: Over-redactions we KNOW about and accept, because removing them cost key coverage. They
#: were on `main` before MP-243 and are unchanged by it. Pinned so that nobody "fixes" them
#: with a word boundary again without first reading the module docstring.
ACCEPTED_OVER_REDACTION = ("risk-free-retry", "FAQ.documentation-page")


@pytest.mark.parametrize("label", sorted(REDACTED))
def test_a_credential_shape_is_redacted(label: str) -> None:
    secret = REDACTED[label]
    text = f"provider error: request failed with credential {secret} attached"
    scrubbed = scrub_secrets(text)
    assert secret not in scrubbed, f"{label} survived scrubbing: {scrubbed!r}"
    assert "[redacted]" in scrubbed
    assert contains_secret(text), f"contains_secret disagrees with scrub_secrets on {label}"


@pytest.mark.parametrize("label", sorted(ESCAPED))
def test_a_key_right_after_an_escape_sequence_is_still_redacted(label: str) -> None:
    """The regression a leading word boundary causes. This is the guard against re-adding it."""
    text, secret = ESCAPED[label]
    scrubbed = scrub_secrets(text)
    assert secret not in scrubbed, (
        f"a key {label} LEAKED through the scrubber: {scrubbed!r}. A leading `\\b` cannot match "
        "after a word character, and an escape sequence leaves one. Read this module's "
        "docstring before adding a word boundary to any prefix."
    )


@pytest.mark.parametrize("label", sorted(PRESERVED))
def test_technical_text_that_is_not_a_credential_is_left_alone(label: str) -> None:
    value = PRESERVED[label]
    text = f"provider error: see {value} for details"
    assert scrub_secrets(text) == text, (
        f"the scrubber redacted a {label}, which is not a secret. Over-redaction destroys the "
        "diagnostic the scrubber sits inside, and a scrubber that does that gets turned off."
    )
    assert not contains_secret(text), f"contains_secret false-positive on a {label}"


@pytest.mark.parametrize("word", ACCEPTED_OVER_REDACTION)
def test_the_known_over_redactions_are_the_accepted_price_of_coverage(word: str) -> None:
    """Pinned ON PURPOSE. If this starts passing through untouched, check coverage first.

    These two strings are redacted because their prefixes are not preceded by a word boundary
    check -- and that absence is exactly what keeps an escaped key redacted. If a change makes
    them survive, it very likely re-introduced the leak the escaped-context tests guard.
    """
    assert scrub_secrets(f"see {word}") != f"see {word}", (
        f"{word!r} is no longer over-redacted. That is only safe if every escaped-context case "
        "still passes -- if it came from a word boundary, it re-opened the key leak."
    )


def test_a_multi_line_pem_is_redacted_whole_not_just_its_header() -> None:
    """Redacting only the BEGIN line would leave the key body -- the actual secret -- in place."""
    pem = REDACTED["PEM private key"]
    scrubbed = scrub_secrets(f"config dump:\n{pem}\nend")
    assert "MIIEowIBAAKCAQEA0Z3VS5JJcds3xfn" not in scrubbed, scrubbed
    assert scrubbed.startswith("config dump:") and scrubbed.endswith("end")


def _best_scrub_seconds(
    text: str, repeats: int = 3, scrub: Callable[[str], str] = scrub_secrets
) -> float:
    """Best-of-`repeats` wall time to scrub `text`. Every growth-ratio test below uses it.

    Best-of, not mean: a scheduler preemption can only ever make a sample slower, so the
    minimum is the closest estimate of the work itself that this clock can give.

    """
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        scrub(text)
        best = min(best, time.perf_counter() - t0)
    return best


def _best_pair_seconds(
    small: str, large: str, repeats: int = 5, scrub: Callable[[str], str] = scrub_secrets
) -> tuple[float, float]:
    """Best-of-`repeats` times for `small` and `large`, sampled INTERLEAVED.

    `[M] 2026-12-03` (MP-437) the JWT and Basic-auth ratio tests timed each size ONCE and failed
    about 1 suite run in 125: a fast sample of the small input and a slow one of the large
    pushed a ~4x ratio past 8x (one gate failure; then 4 of 500 and 3 of 500 with each test
    repeated on an idle machine). Best-of-3 per size, timed one size after the other, still
    left 1 auth ratio in 1,000 at 8.2x: the clock speed can change between the two blocks.
    Alternating the samples puts both minimums in the same stretch of time.
    """
    best_small = best_large = float("inf")
    for _ in range(repeats):
        best_small = min(best_small, _best_scrub_seconds(small, repeats=1, scrub=scrub))
        best_large = min(best_large, _best_scrub_seconds(large, repeats=1, scrub=scrub))
    return best_small, best_large


def _scrub_seconds(headers: int, repeats: int = 3) -> float:
    """Best-of-`repeats` wall time to scrub `headers` unterminated PEM BEGIN lines."""
    return _best_scrub_seconds("-----BEGIN RSA PRIVATE KEY-----\n" * headers, repeats)


def test_many_unterminated_pem_headers_do_not_go_quadratic() -> None:
    """`[M] 2026-09-09` FP review: 1,000 unterminated BEGIN headers took 0.354 s with an
    unbounded lazy body -- quadrupling per doubling. The body is now capped.

    `[M] 2026-09-16` This asserted `elapsed < 1.0` for 4,000 headers, which measured the
    MACHINE rather than the algorithm and failed the full suite on an idle box: 0.58 s when
    the run starts, 1.46 s once the CPU has been working for ~3 s and drops out of turbo, so
    the real headroom was 1.7x at best and negative in the state a full suite actually runs
    in. Worse, the failure said "the PEM body scan is unbounded again" while the scan was
    measured linear at ~1.9x per doubling -- it sent the reader after a regression that was
    not there.

    A growth RATIO has no such problem: it divides out clock speed, turbo state and CI runner
    class, and it is the property the cap exists to hold. 4x the input costs ~4x linear and
    ~16x quadratic, so the budget below separates the two by a factor of two in each
    direction -- far more slack than any wall-clock bound could carry.
    """
    small = _scrub_seconds(1_000)
    large = _scrub_seconds(4_000)

    # A guard against dividing by a clock tick: if the small case is too fast to time, the
    # ratio is noise. 1 ms is ~1000x the perf_counter resolution on every supported platform.
    assert small > 1e-3, f"1,000 headers scrubbed in {small:.6f} s -- too fast to time a ratio"

    ratio = large / small
    assert ratio < 8.0, (
        f"scrubbing 4x the PEM headers cost {ratio:.1f}x the time "
        f"({small:.3f} s -> {large:.3f} s). Linear is ~4x and quadratic is ~16x, so the PEM "
        "body scan has lost its cap -- and it runs on every provider error message."
    )


def test_scrubbing_a_realistic_error_message_is_not_slow_enough_to_notice() -> None:
    """The ratio test above cannot catch a cap that is linear but enormous per header.

    This is the size that actually reaches `scrub_secrets`: one provider error message, not
    a 128 KB wall of PEM headers. The budget is loose on purpose -- it is here to catch a
    thousand-fold blow-up, not to measure this machine.
    """
    message = ("connection to api.example.com failed: " + "-----BEGIN RSA PRIVATE KEY-----\n") * 20
    t0 = time.perf_counter()
    scrub_secrets(message)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5, (
        f"scrubbing one provider-sized error message took {elapsed:.3f} s; it runs on every "
        "provider error, so anything near this is user-visible."
    )


def test_a_long_run_of_jwt_prefixes_does_not_go_quadratic() -> None:
    """MP-337. `[M] 2026-11-27` FP review: the first draft of the JWT pattern left its
    segments unbounded, and every `eyJ` in one long run scanned to the run's end and
    backtracked looking for the `.`: 100 KB of `eyJ` took 18.4 s, quadrupling per doubling.
    Segments are now capped and possessive. Measured as a growth RATIO, for the reason the
    PEM test above gives: 4x the input costs ~4x linear and ~16x quadratic."""
    small, large = _best_pair_seconds("eyJ" * 5_000, "eyJ" * 20_000)
    assert small > 1e-3, f"5,000 prefixes scrubbed in {small:.6f} s -- too fast to time a ratio"
    ratio = large / small
    assert ratio < 8.0, (
        f"scrubbing 4x the `eyJ` run cost {ratio:.1f}x the time ({small:.3f} s -> "
        f"{large:.3f} s). Linear is ~4x and quadratic is ~16x: the JWT pattern lost its caps."
    )


def test_a_basic_auth_credential_is_removed_in_every_form_it_appears_in() -> None:
    """The shape test above checks the whole sample string; this checks the credential itself
    is gone, in the raw header, a Python repr and JSON. Prose stays untouched."""
    credential = "dXNlcjpwYXNzd29yZA=="
    for text in (
        f"Authorization: Basic {credential}",
        f"{{'Authorization': 'Basic {credential}'}}",
        f'{{"Authorization": "Basic {credential}"}}',
        f"headers={{'authorization': 'basic {credential}'}}",
    ):
        assert credential not in scrub_secrets(text), text
    prose = "Basic authentication is not supported by this endpoint"
    assert scrub_secrets(prose) == prose


def _auth_spaces(count: int) -> str:
    return "Authorization:" + " " * count + "x"


def test_a_long_whitespace_run_after_the_header_name_does_not_go_quadratic() -> None:
    """MP-337. `[M] 2026-11-27` security review: two adjacent `\\s*` in the Basic-auth pattern
    split one long whitespace run every possible way; "Authorization:" + 8,000 spaces took
    0.37 s, quadrupling per doubling. Each run is now bounded and possessive. A growth ratio,
    for the reason the PEM test gives."""
    small, large = _best_pair_seconds(_auth_spaces(25_000), _auth_spaces(100_000))
    if small < 1e-3:
        small = 1e-3  # too fast to time: the bound below is then on `large` alone
    assert (
        large / small < 8.0
    ), f"4x the spaces cost {large / small:.1f}x ({small:.4f} -> {large:.4f} s)"


# ------------------------------------------------------------------- MP-357: prose contexts
#
# `[M] 2026-11-30` model output quoted in the PR comment read "Paying it now is ri[redacted],
# and the de[redacted] can mail a copy to the [redacted] the invoice". Quoted model output and
# scenario text go through `scrub_prose_secrets`, which uses the SAME spans and leaves a prose
# lookalike as written. These tests hold both halves: every credential shape above is still
# redacted in prose, and the prose is not. The `baseline` and `check` warning keeps the strict
# rule, so it still fires on the prose too.

from modelpin.models import Trace  # noqa: E402
from modelpin.providers._common import scrub_prose_secrets  # noqa: E402
from modelpin.storage import secret_bearing_scenarios  # noqa: E402


def _warns(text: str) -> bool:
    """Whether `baseline` and `check` warn about a run whose output is `text`."""
    run = Trace(scenario_id="s", model_id="m", final_output=text)
    return bool(secret_bearing_scenarios({"s": [run]}))


PROSE = (
    "Paying it now is risk-free, and the desk-side team can mail it.",
    "The risk-adjusted-return-on-capital figure is in the appendix.",
    "Please hand it to the bearer of the invoice.",
    "Bearer bonds were common then.",
    "We use risk-free-retry semantics.",
)


@pytest.mark.parametrize("label", sorted(REDACTED))
def test_a_credential_shape_is_redacted_in_prose_too(label: str) -> None:
    secret = REDACTED[label]
    text = f"Sure! Here is the value you asked for: {secret} - keep it safe."
    scrubbed = scrub_prose_secrets(text)
    assert secret not in scrubbed, f"{label} survived the prose scrubber: {scrubbed!r}"
    assert _warns(text), f"no warning for {label}"


@pytest.mark.parametrize("label", sorted(ESCAPED))
def test_an_escaped_key_is_redacted_in_prose_too(label: str) -> None:
    text, secret = ESCAPED[label]
    assert secret not in scrub_prose_secrets(text)
    assert _warns(text), f"no warning for {label}"


@pytest.mark.parametrize("sentence", PROSE)
def test_prose_that_only_looks_like_a_prefix_is_quoted_as_written(
    sentence: str,
) -> None:
    assert scrub_prose_secrets(sentence) == sentence


def test_a_key_glued_to_a_prose_lookalike_is_still_redacted() -> None:
    """A prose match can never swallow a key and wave it through: its body would then hold
    the key's digits and capitals, so it reads as a credential."""
    for text in (
        "risk-free-" + _OPENAI,
        "risk-free " + _OPENAI,
        "the bearer of " + _OPENAI,
        "Bearer " + "A1b2C3d4E5f6G7h8I9j0",
    ):
        scrubbed = scrub_prose_secrets(text)
        assert "A1b2C3d4E5f6G7h8" not in scrubbed, scrubbed


#: `[M] 2026-12-15` reviews of the two earlier MP-357 versions: each of these printed in full,
#: because a short or lowercase body read as prose, an escape left a letter before the key, or
#: the key's own `sk-` sat inside a prose-shaped match. Short and lowercase keys are real:
#: LiteLLM's master key must start with `sk-` and its docs show `sk-1234` `[A]`. Each case is
#: (text, the part that must not survive).
NOT_PROSE = {
    "short sk- key": ("key sk-1234 here", "sk-1234"),
    "short sk- test key": ("use sk-test1234 for it", "sk-test1234"),
    "short sk- alnum key": ("sk-abc123", "sk-abc123"),
    "lowercase-only sk- key": ("token sk-" + "a" * 48, "a" * 48),
    "lowercase sk-proj- key": ("sk-proj-abcdefghijklmnop-qrstuvwx", "abcdefghijklmnop"),
    "proxy master key": ("LITELLM_MASTER_KEY=sk-1234", "sk-1234"),
    "letters-only key after =": ("key=sk-letmein", "letmein"),
    "letters-only key after a quote": ('{"key": "sk-letmein"}', "letmein"),
    "letters-only key after repr newline": (repr("line\nsk-letmein"), "letmein"),
    "letters-only key after URL '='": ("api_key%3Dsk-letmein", "letmein"),
    "letters-only key after unicode escape": ("note\\u000ask-letmein", "letmein"),
    "letters-only key after an entity with no ';'": ("a&nbspsk-letmein", "letmein"),
    "letters-only key after &amp with no ';'": ("a&ampsk-letmein", "letmein"),
    "letters-only key after a hex entity": ("a&#xask-letmein", "letmein"),
    "letters-only key after quoted-printable": ("a=0Ask-letmein", "letmein"),
    "letters-only key glued to a word": ("the key is thesk-letmein", "letmein"),
    "ANSI erase-line, then a lowercase key": (
        "Your key:\x1b[K" + "sk-" + "a" * 48,
        "a" * 48,
    ),
    "ANSI erase-line, then a listed word": ("\x1b[Ksk-free-letmein", "letmein"),
    "progress-bar redraw, then a key": ("\r\x1b[Ksk-letmein", "letmein"),
    "repr'd ANSI erase-line": (repr("x\x1b[Ksk-letmein"), "letmein"),
    "ANSI charset and reset": ("\x1b(B\x1b[msk-letmein", "letmein"),
    "caret-notation escape": ("^[[Ksk-letmein", "letmein"),
    "PowerShell newline escape": ("key:`nsk-letmein", "letmein"),
    "Creole line break": ("key~nsk-letmein", "letmein"),
    "entity with no ';', then a listed word": ("a&nbspsk-free-letmein", "letmein"),
    "key swallowed by risk-free-": (
        "risk-free-sk-proj-abcdefghijklmnop-qrstuvwx",
        "abcdefghijklmnop",
    ),
    "key swallowed by task-": ("task-sk-letmein", "letmein"),
    "key chained after risk-free-": ("risk-free-thesk-letmein", "letmein"),
    "key chained after task-based-": ("task-based-mysk-changeme", "changeme"),
    # The word after the inner `sk-` is on the list here: only the length of what stands before
    # that hyphen ("sk", then one letter and "sk") says it is a key and not a word.
    "listed-word key after risk-free-": ("risk-free-sk-free-pass", "free-pass"),
    "listed-word key after risk-free- and one letter": (
        "risk-free-nsk-free-pass",
        "free-pass",
    ),
    "sk-proj- key chained after desk-side-": (
        "desk-side-thesk-proj-abcdefghijklmnop",
        "abcdefghijklmnop",
    ),
    "short Bearer token": ("Authorization: Bearer abc123def456", "abc123def456"),
    "short Bearer token, 9 characters": (
        "Authorization: Bearer s3cr3tT0k",
        "s3cr3tT0k",
    ),
    "lowercase Bearer token": ("Bearer " + "a" * 40, "a" * 40),
    "word Bearer token": ("curl -H 'Authorization: Bearer changeme'", "changeme"),
    "word Bearer token at the end": ("Bearer changeme", "changeme"),
}


@pytest.mark.parametrize("label", sorted(NOT_PROSE))
def test_a_short_or_lowercase_key_is_never_read_as_prose(label: str) -> None:
    text, secret = NOT_PROSE[label]
    scrubbed = scrub_prose_secrets(text)
    assert secret not in scrubbed, f"{label} printed: {scrubbed!r}"
    assert _warns(text), f"{label} raised no warning"


@pytest.mark.parametrize(
    "sentence",
    (
        'He called it "risk-free" (desk-side, too).',
        "**Risk-Free** returns; a [task-based] plan.",
        "- risk-free\n- desk-side",
        "Send a Bearer token, then hand it to the bearer.",
        "A risk-free-task-based plan.",
    ),
)
def test_prose_in_quotes_brackets_and_markdown_is_quoted_as_written(
    sentence: str,
) -> None:
    assert scrub_prose_secrets(sentence) == sentence


def test_a_long_chain_of_prose_lookalikes_does_not_go_quadratic() -> None:
    """`[M] 2026-12-23` the check for an inner `sk-` split the rest of the match again at every
    one it met: 64 KB of `risk-free-risk-free-...` took 1.7 s, quadrupling per doubling, where
    the strict scrubber takes 7 ms. A growth ratio, for the reason the PEM test gives.

    The chain ends in a word, not a hyphen: a trailing hyphen is not prose, so the match would
    be refused before the check this test is about."""
    small_text, large_text = (
        "risk-free-" * 2_000 + "risk-free",
        "risk-free-" * 8_000 + "risk-free",
    )
    assert scrub_prose_secrets(small_text) == small_text, "the chain must read as prose"
    small, large = _best_pair_seconds(small_text, large_text, repeats=3, scrub=scrub_prose_secrets)
    small = max(small, 1e-3)  # too fast to time: the bound below is then on `large` alone
    assert (
        large / small < 8.0
    ), f"4x the chain cost {large / small:.1f}x ({small:.4f} -> {large:.4f} s)"


def test_the_check_warning_keeps_the_strict_rule() -> None:
    """`baseline` and `check` still warn on a prose lookalike, exactly where `contains_secret`
    does. `[M]` 2026-12-15 review: a warning that read prose the way the quotes do lost the
    warning for keys `main` warns on (after `ESC[K`, inside `risk-free-sk-...`). Loosening it
    needs its own measurement, not this change."""
    for sentence in PROSE:
        assert _warns(sentence) == contains_secret(sentence), sentence
    assert _warns(PROSE[0]) and _warns(PROSE[2])
    assert _warns("key sk-1234")


def test_error_text_keeps_the_strict_scrubber() -> None:
    """Provider error messages are not prose: there an over-redaction is the accepted price."""
    for word in ACCEPTED_OVER_REDACTION:
        assert scrub_secrets(f"see {word}") != f"see {word}"
