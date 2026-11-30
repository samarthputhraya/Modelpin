"""The argument-change explanation is leak-free and names what changed, on every branch.

`describe_argument_change` writes into the PR comment, so it must never print a string argument
value (a customer email, an order id, a key-shaped token): only paths, and numbers and booleans
verbatim. Before this file, coverage left its list, boolean/None, renamed-call and dropped-path
branches unexercised (`modelpin/diff/argkey.py` lines 109-110, 129, 161-162, 168), so a change
that leaked a value there would have passed the suite. Offline, pure.
"""

from __future__ import annotations

from modelpin.diff.argkey import canonical_arguments, describe_argument_change

SECRET = "sk-proj-abcdefghijklmnopqrstuvwxyz0123456789ABCD"
EMAIL = "jane.doe@example.com"


def _seq(*calls: tuple[str, dict]) -> tuple[tuple[str, str], ...]:
    return tuple((name, canonical_arguments(args)) for name, args in calls)


def test_a_list_argument_is_described_by_index_and_never_by_value() -> None:
    out = describe_argument_change(
        _seq(("notify", {"to": [EMAIL, "a@b.c"]})), _seq(("notify", {"to": [EMAIL, SECRET]}))
    )
    assert "to_1_ (changed)" in out  # the path is sanitised for the comment: [ ] -> _
    assert EMAIL not in out and SECRET not in out and "a@b.c" not in out


def test_booleans_and_null_print_verbatim() -> None:
    out = describe_argument_change(
        _seq(("refund", {"partial": True, "note": None})),
        _seq(("refund", {"partial": False, "note": "x"})),
    )
    assert "partial True->False" in out
    assert "note None->(changed)" in out and "'x'" not in out


def test_a_renamed_call_is_named_old_to_new() -> None:
    out = describe_argument_change(
        _seq(("lookup_order", {"id": SECRET})), _seq(("find_order", {"id": SECRET}))
    )
    assert out == "lookup_order -> find_order"


def test_a_dropped_and_an_added_argument_are_named_by_path_only() -> None:
    out = describe_argument_change(
        _seq(("refund", {"amount": 5, "reason": EMAIL})),
        _seq(("refund", {"amount": 5, "card": SECRET})),
    )
    assert "dropped reason" in out and "added card" in out
    assert EMAIL not in out and SECRET not in out


def test_integral_floats_print_without_a_trailing_zero() -> None:
    out = describe_argument_change(
        _seq(("refund", {"amount": 5})), _seq(("refund", {"amount": 7.0}))
    )
    assert "amount 5->7" in out


def test_identical_payloads_and_an_extra_call_are_handled() -> None:
    same = _seq(("a", {"x": 1}))
    assert describe_argument_change(same, same) == "tool-call arguments changed"
    out = describe_argument_change(same, same + _seq(("b", {"y": EMAIL})))
    assert out == "b(added y)" and EMAIL not in out
