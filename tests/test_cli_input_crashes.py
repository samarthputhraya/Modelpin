"""MP-390, MP-391: two inputs that crashed or contradicted themselves. Offline.

`[M] 2026-11-30` second defect hunt: `init --demo` with a FILE named `modelpin-demo` in the way
raised FileExistsError (traceback, exit 1); `--provider Fake` dropped `--fixtures` because only
`get_adapter` lower-cased the name, then planned paid calls and failed asking for fixtures.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from modelpin.cli import app

runner = CliRunner()


def test_init_demo_with_a_file_in_the_way_is_a_message_not_a_traceback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin-demo").write_text("not a folder", encoding="utf-8")
    r = runner.invoke(app, ["init", "--demo"])
    assert r.exit_code == 4, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    assert "modelpin-demo is in the way and is not a directory" in " ".join(r.output.split())


@pytest.mark.parametrize("spelling", ["Fake", "FAKE", " fake "])
def test_the_provider_name_is_case_insensitive_everywhere(tmp_path, monkeypatch, spelling):
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    monkeypatch.chdir(tmp_path / "modelpin-demo")
    r = runner.invoke(app, ["baseline", "--provider", spelling, "--fixtures", "traces.json"])
    assert r.exit_code == 0, r.output
    flat = " ".join(r.output.split())
    assert "paid calls" not in flat and "provider=fake" in flat
    assert Path(".modelpin/baseline-demo-model-v1.json").exists()


def _demo_with_yml(tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    (project / "modelpin.yaml").rename(project / "modelpin.yml")
    monkeypatch.chdir(project)
    return project


@pytest.mark.parametrize(
    "args",
    [
        ["baseline", "--fixtures", "traces.json"],
        ["baseline", "--model", "demo-model-v1"],
        ["check", "--to", "demo-model-v2", "--fixtures", "traces.json"],
        ["watch"],
        ["init"],
    ],
)
def test_a_misnamed_modelpin_yml_is_named_and_nothing_runs(tmp_path, monkeypatch, args):
    """MP-383. `[M] 2026-11-30` a renamed `.yml` was ignored: `baseline --model` planned a run on
    `openai` with paid calls (the config said `providers: [fake]`), and `init` wrote a second
    config beside it."""
    project = _demo_with_yml(tmp_path, monkeypatch)
    r = runner.invoke(app, args)
    assert r.exit_code == 4, r.output
    flat = " ".join(r.output.split())
    assert "found modelpin.yml but Modelpin reads modelpin.yaml" in flat
    if args[0] == "init":  # init has no --config, so only the rename is offered
        assert "--config" not in flat and "then run `modelpin init` again" in flat
    else:
        assert "or pass --config modelpin.yml" in flat
    assert "paid calls" not in flat
    assert not (project / "modelpin.yaml").exists()


def test_an_explicit_config_yml_still_works(tmp_path, monkeypatch):
    _demo_with_yml(tmp_path, monkeypatch)
    r = runner.invoke(app, ["baseline", "--config", "modelpin.yml", "--fixtures", "traces.json"])
    assert r.exit_code == 0, r.output


def test_a_spelled_out_config_path_beside_a_yml_gets_the_rename(tmp_path, monkeypatch):
    """First-run review: `--config ./modelpin.yaml` said only "config file not found"."""
    _demo_with_yml(tmp_path, monkeypatch)
    r = runner.invoke(app, ["watch", "--config", "./modelpin.yaml"])
    assert r.exit_code == 4, r.output
    assert "found modelpin.yml but Modelpin reads modelpin.yaml" in " ".join(r.output.split())


def test_providers_in_the_config_are_case_insensitive_for_watch(tmp_path, monkeypatch):
    """First-run review: `providers: [FAKE]` was the demo to `baseline` but unknown to `watch`."""
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "--demo"]).exit_code == 0
    project = tmp_path / "modelpin-demo"
    cfg = project / "modelpin.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("- fake", "- FAKE"), encoding="utf-8")
    assert "FAKE" in cfg.read_text(encoding="utf-8")
    monkeypatch.chdir(project)
    r = runner.invoke(app, ["watch"])
    assert r.exit_code == 0, r.output
    assert "offline demo" in " ".join(r.output.split())


def test_init_on_a_file_is_a_message_not_a_traceback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "f").write_text("x", encoding="utf-8")
    r = runner.invoke(app, ["init", "f"])
    assert r.exit_code == 4, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    assert "is a file; `modelpin init` takes a directory" in " ".join(r.output.split())


def test_the_blocker_named_is_the_file_in_the_way_whichever_path_the_os_reports(tmp_path):
    """CI, Linux: making `modelpin-demo/scenarios` under a FILE `modelpin-demo` fails on the
    child (NotADirectoryError), Windows fails on the file itself (FileExistsError). Either way
    the message must name the file."""
    from modelpin.cli import _first_non_directory

    f = tmp_path / "modelpin-demo"
    f.write_text("x", encoding="utf-8")
    assert _first_non_directory(f / "scenarios") == f
    assert _first_non_directory(f) == f
    assert _first_non_directory(tmp_path / "free" / "child") is None


def test_init_demo_names_the_file_when_the_os_reports_the_child(tmp_path, monkeypatch):
    """The Linux shape, on any OS: the error carries the child path."""
    from modelpin import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin-demo").write_text("x", encoding="utf-8")

    def linux_like(root):
        raise NotADirectoryError(
            20, "Not a directory", str(tmp_path / "modelpin-demo" / "scenarios")
        )

    monkeypatch.setattr(cli, "write_demo", linux_like)
    r = runner.invoke(app, ["init", "--demo"])
    flat = " ".join(r.output.split())
    assert r.exit_code == 4, r.output
    assert "modelpin-demo is in the way and is not a directory" in flat
    assert "scenarios is in the way" not in flat
