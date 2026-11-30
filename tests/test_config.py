from pathlib import Path

import pytest
from pydantic import ValidationError

from modelpin.config import (
    DEFAULT_PROVIDER,
    DEFAULT_RUNS,
    ConfigError,
    ModelpinConfig,
    load_config,
)


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.yaml")
    assert isinstance(cfg, ModelpinConfig)
    assert cfg.runs == DEFAULT_RUNS == 5
    assert cfg.scenarios_dir == "scenarios"
    # Zero-config routes to the provider `mp init` scaffolds and documents (OPENAI_API_KEY).
    assert cfg.providers == [DEFAULT_PROVIDER] == ["openai"]


def test_the_default_runs_can_actually_reach_significance():
    """MP-03: the old default of 3 made the tool signal structurally unable to fire.

    This asserts the *reason* for the number, not the number. The smallest p attainable
    at N runs/side is 2/C(2N,N) for the tool signal, so the default must clear ALPHA on
    its own -- otherwise a total trajectory change scores `unchanged` and the product is
    blind to the signal it is named for. The old default failed this: 2/C(6,3) = 0.10.

    Guarding the value alone is what let the bug live: `tests/test_config.py` asserted
    `runs == 3`, so the CORRECT value failed CI.
    """
    from math import comb

    from modelpin.diff import ALPHA

    min_p_tool = 2 / comb(2 * DEFAULT_RUNS, DEFAULT_RUNS)
    assert min_p_tool <= ALPHA, (
        f"DEFAULT_RUNS={DEFAULT_RUNS} cannot reach p <= ALPHA ({ALPHA}) on the tool "
        f"signal: the best attainable p is {min_p_tool:.5f}. Raise DEFAULT_RUNS."
    )
    # ...and it must clear the floor with margin, not sit exactly on it: at the smallest
    # N that passes (4, p=0.0286) only a perfect split reaches significance, so one noisy
    # run destroys the result.
    assert (
        2 / comb(2 * (DEFAULT_RUNS - 1), DEFAULT_RUNS - 1) <= ALPHA
    ), "DEFAULT_RUNS sits on the significance floor with no margin for a noisy run"


def test_no_shipped_file_hardcodes_a_runs_value_that_disagrees():
    # `.github/` is deliberately absent from the sdist (it is a dot-directory and
    # `test_sdist_excludes_private_directories` forbids those). This is a REPO-HYGIENE
    # check, meaningless in an installed distribution, so it skips there rather than
    # failing. `[M] 2026-09-07`: it was one of 3 tests failing inside an unpacked sdist.
    if not (Path(__file__).resolve().parents[1] / ".github").is_dir():
        pytest.skip(".github/ not present (unpacked sdist); repo-hygiene check only")
    """MP-03 was one number living in FIVE places and drifting apart.

    Python sites interpolate `DEFAULT_RUNS`; the YAML files cannot, so they are pinned
    here instead. Asserting `RECOMMENDED_RUNS == DEFAULT_RUNS` would be a tautology --
    `cli.py` derives it -- so this checks the copies that are still literals.
    """
    import re

    repo = Path(__file__).resolve().parents[1]
    shipped = [
        repo / ".github" / "workflows" / "modelpin.yml",
        repo / "examples" / "github-workflow.yml",
        repo / ".github" / "modelpin.yaml",
    ]
    wrong = []
    for path in shipped:
        # Do NOT skip a missing file. MP-32 moved modelpin.yaml into .github/, and a silent
        # `continue` here would have let this guard pass while checking nothing - the same
        # way ci.yml's init assertion sat dead. If a shipped file moves, fail loudly.
        assert path.is_file(), (
            f"{path.relative_to(repo)} is missing; this guard silently stops checking it. "
            "Update the `shipped` list to the file's new home."
        )
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = re.match(r"""\s*runs:\s*["']?(\d+)["']?""", line)
            if m and int(m.group(1)) != DEFAULT_RUNS:
                wrong.append(f"{path.relative_to(repo)}:{lineno} runs={m.group(1)}")
    assert not wrong, (
        f"hardcoded runs value disagrees with DEFAULT_RUNS={DEFAULT_RUNS}: {wrong}. "
        "That drift IS MP-03."
    )


def test_the_generated_config_templates_track_the_default():
    """Both scaffolds interpolate the constant rather than repeating it."""
    import yaml

    from modelpin.cli import _SAMPLE_CONFIG
    from modelpin.demo import _CONFIG

    assert yaml.safe_load(_SAMPLE_CONFIG)["runs"] == DEFAULT_RUNS
    assert yaml.safe_load(_CONFIG)["runs"] == DEFAULT_RUNS


def test_parses_yaml(tmp_path):
    p = tmp_path / "modelpin.yaml"
    p.write_text("models:\n  - m1\nruns: 7\nproviders:\n  - anthropic\n")
    cfg = load_config(p)
    assert cfg.models == ["m1"]
    assert cfg.runs == 7
    assert cfg.providers == ["anthropic"]


def test_empty_yaml_file_yields_defaults(tmp_path):
    p = tmp_path / "modelpin.yaml"
    p.write_text("")
    cfg = load_config(p)
    assert cfg.providers == ["openai"]


def test_runs_must_be_at_least_one():
    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        ModelpinConfig(runs=0)


def test_malformed_yaml_raises_config_error(tmp_path):
    p = tmp_path / "modelpin.yaml"
    p.write_text("models: [unclosed\n  : :")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(p)


def test_oversized_config_is_refused_before_parsing(tmp_path, monkeypatch):
    """Issue #24: a wrong --config path must not be slurped into memory and parsed."""
    import modelpin.config as config

    p = tmp_path / "modelpin.yaml"
    p.write_text("models: [a]\n" + "#" * 64)
    monkeypatch.setattr(config, "MAX_CONFIG_BYTES", 32)
    parsed = []
    monkeypatch.setattr(config.yaml, "safe_load", lambda *a, **k: parsed.append(a) or {})
    with pytest.raises(ConfigError, match="capped at"):
        load_config(p)
    assert parsed == []


def test_config_at_the_cap_still_loads(tmp_path, monkeypatch):
    import modelpin.config as config

    p = tmp_path / "modelpin.yaml"
    p.write_text("runs: 7\n")
    monkeypatch.setattr(config, "MAX_CONFIG_BYTES", p.stat().st_size)
    assert load_config(p).runs == 7


def test_a_directory_as_config_is_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match="not a regular file"):
        load_config(tmp_path)


def test_non_mapping_yaml_raises_config_error(tmp_path):
    p = tmp_path / "modelpin.yaml"
    p.write_text("- just\n- a\n- list\n")
    with pytest.raises(ConfigError, match="must be a YAML mapping"):
        load_config(p)


def test_invalid_setting_type_raises_config_error(tmp_path):
    p = tmp_path / "modelpin.yaml"
    p.write_text("runs: not-a-number\n")
    with pytest.raises(ConfigError, match="invalid settings"):
        load_config(p)


def _alias_bomb(depth: int) -> str:
    """`models:` as a list whose items are lists nested up to `depth` levels, 10 wide, built
    from YAML aliases: a few hundred bytes standing for 10**depth strings, under a KNOWN key."""
    items = ['  - &a0 ["x","x","x","x","x","x","x","x","x","x"]']
    for i in range(1, depth):
        items.append(f"  - &a{i} [" + ",".join([f"*a{i - 1}"] * 10) + "]")
    return "models:\n" + "\n".join(items) + "\n"


def test_an_alias_bomb_config_fails_fast_with_a_short_message(tmp_path):
    """MP-334. `[M] 2026-11-26` audit: the old message rendered the expanded input whole, so a
    417-byte config took 10.6 s to fail, about ten times longer per extra alias level, before
    any check or key preflight ran. Depth 8 took the old code about 10 s; the budget is 2 s."""
    import time

    cfg = tmp_path / "modelpin.yaml"
    cfg.write_text(_alias_bomb(8), encoding="utf-8")
    t0 = time.perf_counter()
    with pytest.raises(ConfigError) as info:
        load_config(cfg)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"a {cfg.stat().st_size}-byte config took {elapsed:.1f} s to fail"
    message = str(info.value)
    assert len(message) < 2000 and "models.0" in message and "(got a list)" in message, message


def test_an_invalid_scalar_is_still_named_in_the_message(tmp_path):
    cfg = tmp_path / "modelpin.yaml"
    cfg.write_text("runs: one\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"runs: .*integer.*\(got 'one'\)"):
        load_config(cfg)


@pytest.mark.parametrize("key", ["on", "1", "null", "yes"])
def test_a_key_yaml_does_not_read_as_text_is_a_config_error(tmp_path, key):
    """MP-382. `[M] 2026-11-30` `on:` (YAML 1.1 true), `1:` or `null:` reached
    `ModelpinConfig(**data)` and raised an uncaught TypeError: traceback, exit 1."""
    p = tmp_path / "modelpin.yaml"
    p.write_text(f"models: [gpt-6-luna]\n{key}: x\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="YAML does not read as text"):
        load_config(p)


def test_a_non_text_key_exits_4_through_the_cli(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from modelpin.cli import app

    monkeypatch.chdir(tmp_path)
    (tmp_path / "modelpin.yaml").write_text("models: [gpt-6-luna]\non: push\n", encoding="utf-8")
    r = CliRunner().invoke(app, ["watch"])
    assert r.exit_code == 4, r.output
    assert r.exception is None or isinstance(r.exception, SystemExit), repr(r.exception)
    flat = " ".join(r.output.split())
    assert 'quote it ("on":)' in flat
    assert "on, yes or true (read as true)" in flat and "True" not in flat
