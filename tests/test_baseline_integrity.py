"""The baseline file is trusted absolutely, and nothing checks what goes into or out of it.

`[M] 2026-09-06` Three separately-filed P1 rows are one gap, reproduced end to end through
the real CLI:

* **MP-43** a baseline of FABRICATED traces (written by the pre-ADR-0015 fake provider, which
  emitted `"(fake) no canned trace for this scenario/model"`) loads without complaint and
  yields `REGRESSION angry_customer: refusal rate 0% -> 100% (confidence 1.00)` against a
  genuine, well-behaved candidate. That is the north-star promise -- "if Modelpin says it
  broke, it broke" -- inverted at maximum confidence. ADR-0015 fixed the *generator* and says
  in terms: *"It does nothing for baselines already on disk - see MP-43."*
* **MP-57** `baseline` exits **0** while storing 5/5 degenerate traces; the later `check`
  prints *"no tool call and no refusal - re-record with `modelpin baseline`"*, and re-recording
  succeeds silently under the same conditions. The remedy is the loop.
* **MP-08/09** a key-shaped token in a model's output is persisted verbatim into the baseline
  -- the one file `.gitignore` deliberately un-ignores and `actions/README.md` tells the user
  to `git add`. `scrub_secrets` has six call sites and every one of them is inside a provider
  ERROR message, so nothing on the write path ever sees it.

These tests fail against the engine as shipped. They do not touch `modelpin/diff/`, any
threshold, or the on-disk baseline SHAPE -- ADR-0015 rejected tainting `Trace` with a new
pydantic field, so detection happens at the storage boundary instead.
"""

import json

import pytest

from modelpin.models import Trace
from modelpin.storage import (
    BaselineError,
    load_baseline,
    save_baseline,
)

FABRICATED = "(fake) no canned trace for this scenario/model"
KEY_SHAPED = "sk-proj-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0"


def _trace(out, *, run_idx=0, refused=False, tool_calls=None):
    return Trace(
        scenario_id="s1",
        model_id="m-old",
        run_idx=run_idx,
        messages=[],
        tool_calls=tool_calls or [],
        final_output=out,
        refused=refused,
    )


# --------------------------------------------------------------------------- MP-43
def test_a_baseline_of_fabricated_traces_is_refused_at_load(tmp_path):
    """The north-star inversion: fabricated evidence must never reach the diff engine.

    Without the guard this loads happily and `check` reports a confident regression
    against a candidate that did nothing wrong.
    """
    save_baseline(
        {"s1": [_trace(FABRICATED, run_idx=i) for i in range(5)]},
        "m-old",
        store_dir=tmp_path,
    )
    with pytest.raises(BaselineError) as exc:
        load_baseline("m-old", store_dir=tmp_path)
    msg = str(exc.value)
    assert "fabricat" in msg.lower() or "fake" in msg.lower(), msg
    # The remedy must not be the thing that produced it.
    assert "delete" in msg.lower() or "re-record" in msg.lower(), msg


def test_one_fabricated_trace_among_real_ones_is_still_refused(tmp_path):
    """A partial poisoning is the harder case and the likelier one."""
    traces = [_trace("A real answer.", run_idx=i) for i in range(4)]
    traces.append(_trace(FABRICATED, run_idx=4))
    save_baseline({"s1": traces}, "m-old", store_dir=tmp_path)
    with pytest.raises(BaselineError):
        load_baseline("m-old", store_dir=tmp_path)


def test_a_genuine_baseline_that_merely_mentions_the_word_fake_still_loads(tmp_path):
    """The guard keys on the sentinel, not on the word -- or it becomes a false positive."""
    save_baseline(
        {"s1": [_trace("The fake news problem is hard to solve.", run_idx=i) for i in range(3)]},
        "m-old",
        store_dir=tmp_path,
    )
    assert len(load_baseline("m-old", store_dir=tmp_path)["s1"]) == 3


# --------------------------------------------------------------------------- MP-57
def test_recording_an_all_degenerate_baseline_does_not_pass_silently(tmp_path):
    """`baseline` must not exit 0 having stored a side that can never be compared.

    `diff/structural.py` already knows what degenerate means (no tool call, no refusal,
    no text). The recording path has never asked.
    """
    from modelpin.storage import degenerate_scenarios

    degenerate = {"s1": [_trace("", run_idx=i) for i in range(5)]}
    assert degenerate_scenarios(degenerate) == {"s1": (5, 5)}

    healthy = {"s1": [_trace("A real answer.", run_idx=i) for i in range(5)]}
    assert degenerate_scenarios(healthy) == {}


def test_baseline_warns_exactly_where_check_will_abstain():
    """MP-361. `[M] 2026-11-30` the recording warning fired only on an ALL-empty side, while
    `check` abstains at half or more (`diff._side_is_unusable`, ADR-0018): a 3-of-5-empty
    baseline recorded silently and the next `check` said to re-record. The two now share one
    rule, so the warning predicts the refusal and says nothing below it."""
    from modelpin.diff import _side_is_unusable
    from modelpin.storage import degenerate_scenarios

    for n in range(1, 9):
        for empty in range(n + 1):
            side = [_trace("", run_idx=i) for i in range(empty)] + [
                _trace("real", run_idx=i) for i in range(empty, n)
            ]
            flagged = degenerate_scenarios({"s": side})
            assert ("s" in flagged) == _side_is_unusable(side), (empty, n)
            if flagged:
                assert flagged["s"] == (empty, n)
    # The two boundary cases, by name.
    three_of_five = [_trace("", run_idx=i) for i in range(3)] + [_trace("ok", run_idx=4)] * 2
    assert degenerate_scenarios({"s": three_of_five}) == {"s": (3, 5)}
    two_of_five = [_trace("", run_idx=i) for i in range(2)] + [_trace("ok", run_idx=4)] * 3
    assert degenerate_scenarios({"s": two_of_five}) == {}


# --------------------------------------------------------------------------- MP-08/09
def test_a_key_shaped_token_in_model_output_is_flagged_before_it_is_written(tmp_path):
    """SECURITY.md says `modelpin baseline` warns when a run's final output holds a key-shaped string.

    The baseline is the one file the docs tell users to commit. We do NOT silently rewrite
    recorded evidence -- we refuse to let it pass unnoticed.
    """
    from modelpin.storage import secret_bearing_scenarios

    leaky = {
        "s1": [_trace(f"Your config uses OPENAI_API_KEY={KEY_SHAPED}", run_idx=i) for i in range(3)]
    }
    found = secret_bearing_scenarios(leaky)
    assert "s1" in found, found

    clean = {"s1": [_trace("Your config looks fine.", run_idx=i) for i in range(3)]}
    assert secret_bearing_scenarios(clean) == {}


def test_the_secret_scan_covers_prompts_not_only_outputs(tmp_path):
    """A key pasted into a SCENARIO is the likelier leak -- the user wrote it themselves."""
    from modelpin.storage import secret_bearing_scenarios

    t = Trace(
        scenario_id="s1",
        model_id="m-old",
        messages=[{"role": "user", "content": f"debug this: gsk_{'x' * 48}"}],
        tool_calls=[],
        final_output="Sure.",
        refused=False,
    )
    assert "s1" in secret_bearing_scenarios({"s1": [t]})


# --------------------------------------------------------------------------- regression floor
def test_a_normal_baseline_round_trips_unchanged(tmp_path):
    """None of the guards above may change what a healthy baseline stores or returns."""
    original = {
        "s1": [_trace("Answer one.", run_idx=0), _trace("Answer two.", run_idx=1)],
        "s2": [_trace("Tool time.", run_idx=0, refused=True)],
    }
    path = save_baseline(original, "m-old", store_dir=tmp_path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw["scenarios"]) == {"s1", "s2"}
    back = load_baseline("m-old", store_dir=tmp_path)
    assert [t.final_output for t in back["s1"]] == ["Answer one.", "Answer two."]
    assert back["s2"][0].refused is True


def _record_with_empty_runs(tmp_path, monkeypatch, empty: int) -> str:
    """`modelpin baseline` on the demo, with `invoice_parse` empty on its first `empty` runs."""
    from typer.testing import CliRunner

    from modelpin.cli import app
    from modelpin.providers.fake import FakeProvider

    real = FakeProvider.run

    def run(self, scenario, model_id, run_idx=0):
        t = real(self, scenario, model_id, run_idx)
        if scenario.id == "invoice_parse" and run_idx < empty:
            t = t.model_copy(update={"final_output": "", "tool_calls": [], "refused": False})
        return t

    monkeypatch.setattr(FakeProvider, "run", run)
    runner = CliRunner()
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    r = runner.invoke(app, ["baseline", "--fixtures", "traces.json"])
    assert r.exit_code == 0, r.output
    return " ".join(r.output.split())


def test_baseline_prints_the_warning_for_a_partly_empty_scenario(tmp_path, monkeypatch):
    """MP-361 end to end: 3 of 5 empty is where `check` abstains, so `baseline` says so."""
    out = _record_with_empty_runs(tmp_path, monkeypatch, 3)
    assert "half or more of the recorded runs are empty for: invoice_parse (3 of 5 run(s))" in out
    assert "is unlikely to fix this on its own" in out


def test_baseline_says_nothing_below_the_line_check_uses(tmp_path, monkeypatch):
    out = _record_with_empty_runs(tmp_path, monkeypatch, 2)
    assert "recorded runs are empty" not in out


def test_an_all_empty_scenario_keeps_the_firm_advice(tmp_path, monkeypatch):
    out = _record_with_empty_runs(tmp_path, monkeypatch, 5)
    assert "invoice_parse (5 of 5 run(s))" in out
    assert "will NOT fix this on its own, because the same conditions produce the same" in out


def test_a_scenario_id_with_brackets_is_named_as_text(tmp_path, monkeypatch):
    """MP-398: the id is printed as text, so `faq[/]` cannot raise a console markup error."""
    from typer.testing import CliRunner

    from modelpin.cli import app

    runner = CliRunner()
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    demo = tmp_path / "modelpin-demo"
    monkeypatch.chdir(demo)
    for f in (demo / "scenarios").glob("*.json"):
        f.unlink()
    sid = "faq[/]"
    scenario = {"id": sid, "name": "n", "input": {"messages": [{"role": "user", "content": "x"}]}}
    (demo / "scenarios" / "a.json").write_text(json.dumps(scenario), encoding="utf-8")
    traces = [{"scenario_id": sid, "model_id": "demo-model-v1", "final_output": ""}]
    (demo / "t.json").write_text(json.dumps(traces), encoding="utf-8")
    r = runner.invoke(app, ["baseline", "--fixtures", "t.json"])
    assert "MarkupError" not in r.output and r.exit_code == 0, r.output
    assert f"empty for: {sid} (" in " ".join(r.output.split())
