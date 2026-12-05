"""SA-22: bidi and zero-width characters in model text are shown, not obeyed, in quoted examples.

`[M] 2026-12-02` a live Claude Haiku 5.5 answer carrying U+202E (right-to-left override) and
U+200B (zero-width space) reached the PR comment's example quote and the console raw, so
`invoice<RLO>exe.pdf` displayed as `invoicefdp.exe`. The code span stopped markup but not this.
"""

from __future__ import annotations

from modelpin.report import _md_code, visible_controls

RLO = chr(0x202E)
ZWSP = chr(0x200B)
LRI = chr(0x2066)
BOM = chr(0xFEFF)


def test_a_code_span_writes_bidi_and_zero_width_characters_out():
    quoted = _md_code(f"invoice{RLO}exe.pdf zero{ZWSP}width {LRI}x{BOM}")
    assert RLO not in quoted and ZWSP not in quoted and LRI not in quoted and BOM not in quoted
    assert "\\u202e" in quoted and "\\u200b" in quoted and "\\u2066" in quoted
    assert "\\ufeff" in quoted


def test_a_table_code_span_does_the_same():
    assert RLO not in _md_code(f"a{RLO}b", table=True)


def test_the_console_shows_them_too():
    shown = visible_controls(f"invoice{RLO}exe.pdf and{ZWSP}more")
    assert RLO not in shown and ZWSP not in shown
    assert "\\u202e" in shown and "\\u200b" in shown


def test_ordinary_text_is_unchanged():
    assert _md_code("Your refund of $49.99 has been issued.") == (
        "`Your refund of $49.99 has been issued.`"
    )
    assert visible_controls("plain café text") == "plain café text"
