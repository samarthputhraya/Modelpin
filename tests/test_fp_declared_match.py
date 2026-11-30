"""MP-380: the FP harness diffs each scenario under its declared `match`, as `check` does.

`[M] 2026-11-30` (claims review on MP-272): `scripts/fp_measurement.py` called `diff_scenario`
with no mode and wrote `"match": "strict"` into every artifact header, while `check` diffs under
`scenario.match or --match` and `scripts/fp_aggregate.py` re-derives each channel under the
scenario's own mode too. A user measuring a suite with a `subset` scenario got a false-positive
number for a comparison `check` never makes, and the aggregator's recomputation could disagree
with the verdict it was checking. Offline: a stub adapter and judge, never the network.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modelpin.models import Scenario  # noqa: E402
from scripts import fp_measurement as fp  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def _scn(sid: str, match=None) -> Scenario:
    return Scenario(
        id=sid, name=sid, input={"messages": [{"role": "user", "content": "hi"}]}, match=match
    )


def test_a_declared_mode_is_the_mode_a_scenario_is_measured_under() -> None:
    assert fp.scenario_mode(_scn("a")) == "strict"
    for mode in ("unordered", "subset", "superset", "strict"):
        assert fp.scenario_mode(_scn("a", mode)) == mode


def test_the_harness_diffs_a_declaring_scenario_under_its_mode(monkeypatch, tmp_path) -> None:
    suite = tmp_path / "suite"
    shutil.copytree(REPO / "examples" / "suite", suite)
    path = suite / "refund_request.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["match"] = "subset"
    path.write_text(json.dumps(data), encoding="utf-8")

    modes: dict[str, set[str]] = {}
    real = fp.diff_scenario

    def spy(sid, frm, to, base, cand, scenario=None, mode="strict", judge=None):
        modes.setdefault(sid, set()).add(mode)
        return real(sid, frm, to, base, cand, scenario, mode, judge=judge)

    class Adapter:
        def preflight(self) -> None:
            pass

        def run(self, scenario, model_id, run_idx=0):
            from modelpin.models import Trace

            return Trace(
                scenario_id=scenario.id, model_id=model_id, run_idx=run_idx, final_output="ok"
            )

    class Judge:
        def preflight(self) -> None:
            pass

        def equivalent(self, reference, candidate, task=None) -> bool:
            return True

    monkeypatch.setattr(fp, "diff_scenario", spy)
    monkeypatch.setattr(fp, "get_adapter", lambda name: Adapter())
    monkeypatch.setattr(fp, "build_judge", lambda model, provider=None: Judge())
    out = tmp_path / "run.jsonl"
    argv = ["--provider", "stub", "--model", "m", "--runs", "4", "--judge", "j"]
    argv += ["--judge-provider", "openai", "--scenarios-dir", str(suite)]
    argv += ["--only", "refund_request,order_status", "--repeats", "1", "--out", str(out)]
    monkeypatch.setattr(sys, "argv", ["fp_measurement.py", *argv])
    with contextlib.redirect_stdout(io.StringIO()):
        fp.main()

    assert modes["refund_request"] == {"subset"}
    assert modes["order_status"] == {"strict"}
    header, _ = fp.load_artifact(str(out))
    assert header["match"] == "strict"
    assert header["match_overrides"] == {"refund_request": "subset"}


def test_a_suite_that_declares_nothing_records_no_overrides() -> None:
    class Args:
        provider = model = judge = judge_provider = role = only = None
        runs = repeats = 1
        no_judge = True
        scenarios_dir = "examples/suite"

    header = fp.artifact_header(Args(), ["a"], "sha")
    assert header["match"] == "strict" and header["match_overrides"] == {}


def test_resuming_under_other_overrides_is_refused_and_an_older_artifact_counts_as_none() -> None:
    """Claims review: an artifact written before MP-380 has no `match_overrides`, and then every
    scenario was diffed under `strict`, so absent means `{}`, not "unknown"."""
    import pytest

    old = {k: None for k in fp._RESUME_MUST_MATCH}
    expected = {"match_overrides": {"a": "subset"}}
    with pytest.raises(SystemExit, match="match_overrides"):
        fp.check_resume_header(old | {"match_overrides": {}}, old | expected)
    fp.check_resume_header(old, old | {"match_overrides": {}})
    with pytest.raises(SystemExit, match="match_overrides"):
        fp.check_resume_header(old, old | expected)


def test_rejudge_refuses_a_source_diffed_under_other_modes() -> None:
    """A re-judge attributes every moved verdict to the judge; a changed mode would be blamed on
    it. Wired into `main()` right after the scenario selection, before any judge is built."""
    import pytest

    suite = [_scn("refund_request", "subset"), _scn("order_status")]
    with pytest.raises(SystemExit) as got:
        fp.check_rejudge_modes({"match": "strict"}, suite)  # written before MP-380
    assert "the source was diffed under match overrides {}" in str(got.value)
    assert "'refund_request': 'subset'" in str(got.value)
    fp.check_rejudge_modes({"match_overrides": {"refund_request": "subset"}}, suite)
    # An override on a scenario this re-judge does not select is not a disagreement.
    fp.check_rejudge_modes(
        {"match_overrides": {"refund_request": "subset", "other": "unordered"}}, suite
    )
    fp.check_rejudge_modes({}, [_scn("order_status")])


def test_the_tool_gate_pricing_reads_each_scenarios_declared_mode(monkeypatch, tmp_path) -> None:
    """Claims review: `tool_gate_price.py` re-derived every trial under the header's global mode,
    so a scenario the harness diffed under `subset` was priced under `strict`."""
    from modelpin.models import DiffResult, DiffVerdict, Trace
    from scripts import tool_gate_price as tgp

    suite = tmp_path / "suite"
    suite.mkdir()
    (suite / "labels.json").write_text(
        json.dumps({"s": {"label": "equivalent"}, "t": {"label": "equivalent"}}), encoding="utf-8"
    )

    def traces(sid: str) -> list[dict]:
        return [
            Trace(scenario_id=sid, model_id="m", run_idx=i, final_output="ok").model_dump(
                mode="json"
            )
            for i in range(4)
        ]

    def result(sid: str) -> dict:
        return DiffResult(
            scenario_id=sid, from_model="m", to_model="m", verdict=DiffVerdict.unchanged
        ).model_dump(mode="json")

    header = {
        "kind": "header",
        "scenarios_path": str(suite),
        "match": "strict",
        "match_overrides": {"s": "subset"},
    }
    rows = [
        {"kind": "trial", "key": f"fp:{sid}", "arm": "fp", "scenario_id": sid}
        | {"result": result(sid), "base_traces": traces(sid), "cand_traces": traces(sid)}
        for sid in ("s", "t")
    ]
    art = tmp_path / "a.jsonl"
    art.write_text("\n".join(json.dumps(r) for r in [header, *rows]) + "\n", encoding="utf-8")

    seen: dict[str, set[str]] = {}
    real = tgp.mode_count

    def spy(base, cand, mode):
        seen.setdefault(base[0].scenario_id if base else "?", set()).add(mode)
        return real(base, cand, mode)

    monkeypatch.setattr(tgp, "mode_count", spy)
    tgp.summarise([str(art)])
    assert seen == {"s": {"subset"}, "t": {"strict"}}
