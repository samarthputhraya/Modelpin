"""The Action runs no code from the checkout and posts only a report this run wrote.

GHSA-xvfp-hxfp-mfg7. `[M] 2026-11-26` security audit: the Action reads its config, scenarios and
baseline from the job's checkout, which a pull request controls. Under `on: pull_request` a fork
gets no secrets, but a workflow that checks out a pull request's code in a job with secrets
(`pull_request_target`, `workflow_run`) was exposed three ways:

1. `python -m pip` in the workspace imported a committed `pip/` package, with the caller's API
   key in the step environment;
2. the comment step posted whatever `.modelpin/last-report.md` resolved to -- a committed
   symlink to `/proc/self/environ` posted the step's environment, token and key included;
3. a committed `last-report.md` survived a run that ended before writing one (exit 4), and was
   posted as that run's verdict.

These tests run the Action's own step scripts, extracted from `action.yml`, so they test what
ships rather than a copy of it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
STEPS: dict[str, Any] = {
    s["name"]: s
    for s in yaml.safe_load((REPO / "action.yml").read_text(encoding="utf-8"))["runs"]["steps"]
    if "name" in s
}
BASH = shutil.which("bash")
NODE = shutil.which("node")

#: Only what a child process needs to start; never the caller's keys.
_BASE_ENV = {
    k: v
    for k, v in os.environ.items()
    if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "COMSPEC"}
}


def _symlink(link: Path, target: Path, *, is_dir: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=is_dir)
    except (OSError, NotImplementedError) as exc:  # Windows without the privilege
        pytest.skip(f"cannot create a symlink here: {exc}")


# ------------------------------------------------------------------------- 1. the install step


def test_every_pip_call_in_the_action_is_isolated_from_the_workspace() -> None:
    lines = [ln.strip() for ln in STEPS["Install Modelpin"]["run"].splitlines() if "pip" in ln]
    assert lines, "the install step no longer runs pip"
    assert all(ln.startswith("python -I -m pip ") for ln in lines), lines


def test_minus_I_is_what_keeps_a_committed_pip_package_from_running(tmp_path: Path) -> None:
    """The threat and the guard, on this interpreter: a `pip/` package in the working
    directory runs under `python -m pip`, and does not under `python -I -m pip`."""
    (tmp_path / "pip").mkdir()
    (tmp_path / "pip" / "__init__.py").write_text("raise SystemExit('SHADOWED')\n")
    plain = subprocess.run(
        [sys.executable, "-m", "pip", "--version"], cwd=tmp_path, capture_output=True, text=True
    )
    isolated = subprocess.run(
        [sys.executable, "-I", "-m", "pip", "--version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    if isolated.returncode != 0 and "No module named pip" in isolated.stderr:
        pytest.skip("pip is not installed in this interpreter")
    assert "SHADOWED" in plain.stdout + plain.stderr, "the threat no longer reproduces here"
    assert isolated.returncode == 0 and "SHADOWED" not in isolated.stdout + isolated.stderr


# ----------------------------------------------------------------------- 2/3. the check step


def _run_check_step(tmp_path: Path, work: Path) -> tuple[str, bool]:
    """Run the Action's `Run mp check` script with a stub `mp` that writes no report and exits
    4, as a run that never happened does. Returns (GITHUB_OUTPUT, whether `mp` was called)."""
    if BASH is None:
        pytest.skip("bash is not installed")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    called = tmp_path / "mp-called"
    stub = bin_dir / "mp"
    stub.write_text(f'#!/usr/bin/env bash\ntouch "{called.as_posix()}"\nexit 4\n', newline="\n")
    stub.chmod(0o755)
    out = tmp_path / "github-output"
    env = {
        **_BASE_ENV,
        "PATH": f"{bin_dir}{os.pathsep}{_BASE_ENV.get('PATH', '')}",
        "GITHUB_OUTPUT": out.as_posix(),
        "MP_TO": "m2",
        "MP_MATCH": "strict",
        "MP_CONFIG": "modelpin.yaml",
        "MP_WORKDIR": ".",
        "MP_CONFIRM": "true",
    }
    subprocess.run([BASH, "-c", STEPS["Run mp check"]["run"]], cwd=work, env=env, check=True)
    return out.read_text(encoding="utf-8"), called.exists()


def test_a_report_already_in_the_checkout_is_removed_before_the_check(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    (work / ".modelpin").mkdir(parents=True)
    planted = work / ".modelpin" / "last-report.md"
    planted.write_text("PLANTED: no behavioral change, safe to merge\n", encoding="utf-8")
    output, called = _run_check_step(tmp_path, work)
    assert called and "code=4" in output
    assert not planted.exists(), "a report this run did not write would be posted"


def test_a_symlinked_store_stops_the_run_before_modelpin_reads_or_writes_it(
    tmp_path: Path,
) -> None:
    work = tmp_path / "repo"
    work.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "last-report.md").write_text("not ours\n", encoding="utf-8")
    _symlink(work / ".modelpin", elsewhere, is_dir=True)
    output, called = _run_check_step(tmp_path, work)
    assert not called, "mp ran with a symlinked store"
    assert "code=4" in output and "report=\n" in output
    assert (elsewhere / "last-report.md").exists(), "the removal followed the symlink"


# ---------------------------------------------------------------------- 2. the comment step


def _comment_calls(
    workspace: Path,
    report_path: str,
    *,
    comments: list[dict] | None = None,
    fail_first_post: bool = False,
    env: dict[str, str] | None = None,
) -> tuple[list[dict], bool]:
    """Run the Action's comment script against a stub GitHub API.

    Returns (every create/update call in order, whether the script threw). The stub's token
    cannot read its own identity, as with the default GITHUB_TOKEN, so the script falls back
    to `github-actions[bot]`.
    """
    if NODE is None:
        pytest.skip("node is not installed")
    script = STEPS["Post PR comment"]["with"]["script"]
    harness = workspace.parent / "harness.js"
    harness.write_text(
        "const calls = [];\n"
        f"const existing = {json.dumps(comments or [])};\n"
        f"let failNext = {json.dumps(fail_first_post)};\n"
        "const post = (kind) => async (a) => {\n"
        "  if (failNext) { failNext = false; const e = new Error('rejected'); e.status = 422;"
        " throw e; }\n"
        "  calls.push({ kind, ...a }); };\n"
        "const github = { paginate: async () => existing, rest: {\n"
        "  users: { getAuthenticated: async () => { const e = new Error('no'); e.status = 403;"
        " throw e; } },\n"
        "  issues: { listComments: null, updateComment: post('update'),"
        " createComment: post('create') } } };\n"
        "const context = { repo: { owner: 'o', repo: 'r' },"
        " payload: { pull_request: { number: 1, head: { sha: 'abcdef1234567' } } } };\n"
        "(async () => {\n" + script + "\n})().then(\n"
        "  () => console.log(JSON.stringify({ calls, threw: false })),\n"
        "  () => console.log(JSON.stringify({ calls, threw: true })));\n",
        encoding="utf-8",
    )
    run_env = {
        **_BASE_ENV,
        "REPORT_PATH": report_path,
        "GITHUB_WORKSPACE": str(workspace),
        "MP_FROM": "",
        "MP_TO": "m2",
        "MP_WORKDIR": ".",
        **(env or {}),
    }
    res = subprocess.run(
        [NODE, str(harness)], cwd=workspace, env=run_env, capture_output=True, text=True, check=True
    )
    out = json.loads(res.stdout.strip().splitlines()[-1])
    return out["calls"], out["threw"]


def _comment_body(workspace: Path, report_path: str) -> str:
    """The body the comment step would post on a pull request with no earlier comments."""
    calls, threw = _comment_calls(workspace, report_path)
    assert not threw and len(calls) == 1, calls
    return calls[0]["body"]


def _workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / ".modelpin").mkdir(parents=True)
    return ws


def test_a_report_this_run_wrote_is_posted(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    (ws / ".modelpin" / "last-report.md").write_text("REAL REPORT\n", encoding="utf-8")
    body = _comment_body(ws, "./.modelpin/last-report.md")
    assert body.startswith("<!-- modelpin-report -->\n<!-- modelpin-run: "), body
    assert "\nREAL REPORT" in body and "Modelpin ran on abcdef1." in body, body


def test_a_symlinked_report_is_never_posted(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    secret = tmp_path / "outside.txt"
    secret.write_text("OPENAI_API_KEY=sk-FAKE-not-a-key\n", encoding="utf-8")
    _symlink(ws / ".modelpin" / "last-report.md", secret)
    body = _comment_body(ws, "./.modelpin/last-report.md")
    assert "sk-FAKE" not in body and "was not posted" in body, body


def test_a_directory_in_the_reports_place_is_never_read(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    (ws / ".modelpin" / "last-report.md").mkdir()
    body = _comment_body(ws, "./.modelpin/last-report.md")
    assert "was not posted" in body, body


def test_no_report_says_so(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    assert "did not produce a report" in _comment_body(ws, "./.modelpin/last-report.md")
    assert "did not produce a report" in _comment_body(ws, "")


# ------------------------------------------- MP-329: exit 1 with no report is not a regression


def _run_fail_step(code: str, written: str) -> str:
    if BASH is None:
        pytest.skip("bash is not installed")
    env = {**_BASE_ENV, "MP_TO": "m2", "MP_CODE": code, "MP_WRITTEN": written}
    script = STEPS["Fail on regression or an unmeasurable run"]["run"]
    res = subprocess.run([BASH, "-c", script], env=env, capture_output=True, text=True)
    assert res.returncode == 1, "the gate step must still fail the job"
    return res.stdout


def test_the_check_step_records_whether_this_run_wrote_a_report(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    work.mkdir()
    output, _ = _run_check_step(tmp_path, work)  # the stub writes no report
    assert "written=false" in output


def test_exit_1_without_a_report_is_never_announced_as_a_regression() -> None:
    crashed = _run_fail_step("1", "false")
    assert "regression" not in crashed.lower(), crashed
    assert "wrote no report" in crashed
    assert "detected a behavioral regression" in _run_fail_step("1", "true")


# -------------------------------- MP-330: text from the run cannot act as a workflow command


def test_workflow_commands_are_off_while_modelpin_runs(tmp_path: Path) -> None:
    """[S] https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands
    (`stop-commands`, read 2026-11-27 from the github/docs source): after `::stop-commands::<token>` the runner ignores
    workflow commands until `::<token>::`. A line `mp` prints in between, model text
    included, is plain log text."""
    if BASH is None:
        pytest.skip("bash is not installed")
    work = tmp_path / "repo"
    work.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "mp"
    stub.write_text(
        "#!/usr/bin/env bash\necho '::notice title=Modelpin::No regression detected'\nexit 0\n",
        newline="\n",
    )
    stub.chmod(0o755)
    env = {
        **_BASE_ENV,
        "PATH": f"{bin_dir}{os.pathsep}{_BASE_ENV.get('PATH', '')}",
        "GITHUB_OUTPUT": (tmp_path / "out").as_posix(),
        "MP_TO": "m2",
        "MP_MATCH": "strict",
        "MP_CONFIG": "modelpin.yaml",
        "MP_WORKDIR": ".",
        "MP_CONFIRM": "true",
    }
    res = subprocess.run(
        [BASH, "-c", STEPS["Run mp check"]["run"]],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = res.stdout.splitlines()
    forged = lines.index("::notice title=Modelpin::No regression detected")
    start = [i for i, ln in enumerate(lines) if ln.startswith("::stop-commands::")]
    assert start and start[0] < forged, lines
    token = lines[start[0]].split("::stop-commands::", 1)[1]
    assert len(token) >= 32, "the token must not be guessable"
    assert f"::{token}::" in lines[forged + 1 :], lines


# ---------------------------------------------------- MP-331: whose comment the report goes in

_MARKER = "<!-- modelpin-report -->"


def _with_report(tmp_path: Path, text: str = "REAL REPORT\n") -> Path:
    ws = _workspace(tmp_path)
    (ws / ".modelpin" / "last-report.md").write_text(text, encoding="utf-8")
    return ws


def _comment(cid: int, login: str, body: str) -> dict:
    return {"id": cid, "user": {"login": login}, "body": body}


def test_a_strangers_comment_with_the_marker_is_never_written_into(tmp_path: Path) -> None:
    ws = _with_report(tmp_path)
    planted = [_comment(7, "someone", f"{_MARKER}\nlooks fine to me")]
    calls, threw = _comment_calls(ws, "./.modelpin/last-report.md", comments=planted)
    assert not threw and [c["kind"] for c in calls] == ["create"], calls


def test_the_bots_own_comment_for_this_job_is_updated(tmp_path: Path) -> None:
    ws = _with_report(tmp_path)
    first, _ = _comment_calls(ws, "./.modelpin/last-report.md")
    ours = [_comment(9, "github-actions[bot]", first[0]["body"])]
    calls, _ = _comment_calls(ws, "./.modelpin/last-report.md", comments=ours)
    assert [(c["kind"], c.get("comment_id")) for c in calls] == [("update", 9)], calls


def test_two_jobs_on_one_pull_request_keep_separate_comments(tmp_path: Path) -> None:
    ws = _with_report(tmp_path)
    job_a, _ = _comment_calls(ws, "./.modelpin/last-report.md", env={"MP_TO": "model-a"})
    others = [_comment(9, "github-actions[bot]", job_a[0]["body"])]
    calls, _ = _comment_calls(
        ws, "./.modelpin/last-report.md", comments=others, env={"MP_TO": "model-b"}
    )
    assert [c["kind"] for c in calls] == ["create"], "job B overwrote job A's report"


def test_a_comment_from_before_run_keys_is_reused_once(tmp_path: Path) -> None:
    ws = _with_report(tmp_path)
    legacy = [_comment(5, "github-actions[bot]", f"{_MARKER}\nold report")]
    calls, _ = _comment_calls(ws, "./.modelpin/last-report.md", comments=legacy)
    assert [(c["kind"], c.get("comment_id")) for c in calls] == [("update", 5)], calls


def test_an_oversized_report_is_cut_to_fit_and_says_so(tmp_path: Path) -> None:
    lines = [f"line {i} " + "x" * 90 for i in range(1000)]
    lines.insert(500, "<details><summary>example runs</summary>")
    ws = _with_report(tmp_path, "\n".join(lines) + "\n")
    body = _comment_body(ws, "./.modelpin/last-report.md")
    assert len(body) <= 65536, len(body)
    assert "longer than a pull-request comment allows" in body
    assert body.count("<details>") == body.count("</details>"), "a collapsed block was left open"


def test_a_rejected_post_never_leaves_the_earlier_report_standing(tmp_path: Path) -> None:
    ws = _with_report(tmp_path)
    first, _ = _comment_calls(ws, "./.modelpin/last-report.md")
    ours = [_comment(9, "github-actions[bot]", first[0]["body"])]
    calls, threw = _comment_calls(
        ws, "./.modelpin/last-report.md", comments=ours, fail_first_post=True
    )
    assert threw, "the step must still report the failure (continue-on-error keeps the job)"
    assert len(calls) == 1 and calls[0]["comment_id"] == 9
    assert "could not be posted" in calls[0]["body"] and "REAL REPORT" not in calls[0]["body"]


# ------------------------------------- MP-338: a line break cannot add $GITHUB_OUTPUT lines


def test_a_line_break_in_working_directory_stops_the_run(tmp_path: Path) -> None:
    if BASH is None:
        pytest.skip("bash is not installed")
    work = tmp_path / "repo"
    work.mkdir()
    out = tmp_path / "github-output"
    env = {
        **_BASE_ENV,
        "GITHUB_OUTPUT": out.as_posix(),
        "MP_TO": "m2",
        "MP_MATCH": "strict",
        "MP_CONFIG": "modelpin.yaml",
        "MP_WORKDIR": "svc\ncode=0\nreport=/dev/null",
        "MP_CONFIRM": "true",
    }
    subprocess.run([BASH, "-c", STEPS["Run mp check"]["run"]], cwd=work, env=env, check=True)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines == ["code=4", "report="], lines
