"""`modelpin init` writes a config that runs on the first try.

The old scaffold was one fixed file: `gpt-4o-mini` on OpenAI, judged by `gpt-4o-mini`. A Gemini
or Claude user's first `modelpin baseline` then asked for an OPENAI_API_KEY they did not have,
and everyone's judge was the model it was judging. These tests pin the three choices `init`
now makes from what it can see: the model the code calls, its provider, and an independent judge.
"""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from modelpin.cli import _SAMPLE_CONFIG, _SAMPLE_SCENARIO, app
from modelpin.config import load_config
from modelpin.judge import infer_judge_provider
from modelpin.models import ModelStatus, Scenario
from modelpin.scaffold import DEFAULT_MODEL, JUDGE_MODEL, _same_model, infer_setup, render_config
from modelpin.watcher import effective_status, get_model

runner = CliRunner()


def _hit(model: str, context: str = "code") -> dict:
    return {"model": model, "file": "app.py", "line": 1, "context": context}


@pytest.mark.parametrize(
    "model, provider",
    [
        ("gpt-4o", "openai"),
        ("o3-mini", "openai"),
        ("claude-sonnet-4-5", "anthropic"),
        ("gemini-2.5-flash", "google"),
    ],
)
def test_the_model_the_code_calls_decides_model_and_provider(model, provider):
    setup = infer_setup([_hit(model)], env={})
    assert (setup.model, setup.provider) == (model, provider)
    assert not _same_model(setup.judge_model, setup.model), "the judge must be independent"


def test_a_mention_in_a_comment_is_not_a_dependency():
    setup = infer_setup([_hit("claude-opus-4-1", context="comment")], env={})
    assert setup.provider == "openai" and "placeholder" in setup.model_source


def test_the_most_used_runnable_model_wins():
    hits = [_hit("gpt-4o"), _hit("gpt-4o"), _hit("gemini-2.5-flash")]
    assert infer_setup(hits, env={}).model == "gpt-4o"
    # With only a Google credential set, the model the user can actually run wins.
    assert infer_setup(hits, env={"GEMINI_API_KEY": "x"}).model == "gemini-2.5-flash"


@pytest.mark.parametrize(
    "env, provider",
    [
        ({"OPENAI_API_KEY": "x"}, "openai"),
        ({"ANTHROPIC_API_KEY": "x"}, "anthropic"),
        ({"GEMINI_API_KEY": "x"}, "google"),
        ({"GOOGLE_GENAI_USE_VERTEXAI": "true", "GOOGLE_CLOUD_PROJECT": "p"}, "google"),
        ({"GROQ_API_KEY": "x"}, "groq"),
    ],
)
def test_with_no_model_in_the_code_the_credential_you_hold_decides(env, provider):
    setup = infer_setup([], env=env)
    assert setup.provider == provider
    assert not _same_model(setup.judge_model, setup.model)


def test_an_empty_credential_does_not_count():
    assert infer_setup([], env={"ANTHROPIC_API_KEY": "  "}).provider == "openai"


def test_claude_on_vertex_uses_the_dated_vertex_id():
    setup = infer_setup([], env={"ANTHROPIC_VERTEX_PROJECT_ID": "p"})
    assert setup.model == "claude-haiku-4-5@20251001"
    assert setup.judge_model == "claude-sonnet-5-5"


_VERTEX_ONLY = {"ANTHROPIC_API_KEY": " ", "ANTHROPIC_VERTEX_PROJECT_ID": "p"}
_GOOGLE_VERTEX = {"GOOGLE_GENAI_USE_VERTEXAI": "true", "GOOGLE_CLOUD_PROJECT": "p"}


@pytest.mark.parametrize(
    "env, named",
    [
        ({"ANTHROPIC_VERTEX_PROJECT_ID": "p"}, "ANTHROPIC_VERTEX_PROJECT_ID"),
        ({"ANTHROPIC_API_KEY": "x"}, "ANTHROPIC_API_KEY"),
        (_VERTEX_ONLY, "ANTHROPIC_VERTEX_PROJECT_ID"),
        ({"GOOGLE_API_KEY": "x"}, "GOOGLE_API_KEY"),
        (_GOOGLE_VERTEX, "GOOGLE_GENAI_USE_VERTEXAI"),
        ({"GEMINI_API_KEY": "x", "GOOGLE_API_KEY": "y"}, "GEMINI_API_KEY"),
    ],
)
def test_the_chosen_comment_names_the_variable_that_is_actually_set(env, named):
    """MP-315. `[M] 2026-11-25` With only ANTHROPIC_VERTEX_PROJECT_ID set, the written config
    said `chosen: ANTHROPIC_API_KEY is set in your environment`; Google's second and third
    variables were misnamed the same way."""
    setup = infer_setup([], env=env)
    assert setup.provider_source == f"{named} is set in your environment"
    assert f"chosen: {named} is set in your environment" in render_config(setup)


@pytest.mark.parametrize("provider", sorted(JUDGE_MODEL))
def test_every_scaffolded_config_loads_and_routes_its_judge(provider, tmp_path):
    setup = infer_setup([], env={})
    setup = type(setup)(
        model=JUDGE_MODEL[provider][0],
        provider=provider,
        judge_model=JUDGE_MODEL[provider][1],
        model_source="test",
        provider_source="test",
    )
    path = tmp_path / "modelpin.yaml"
    path.write_text(render_config(setup), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.models == [setup.model] and cfg.providers == [provider]
    # The judge's host must be resolvable without guessing, exactly as `check` resolves it.
    assert (cfg.judge_provider or infer_judge_provider(cfg.judge_model)) == provider


def test_the_fallback_scaffold_has_an_independent_judge():
    cfg = load_config_text(_SAMPLE_CONFIG)
    assert cfg.models and cfg.judge_model and not _same_model(cfg.models[0], cfg.judge_model)


def load_config_text(text: str):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "modelpin.yaml"
        p.write_text(text, encoding="utf-8")
        return load_config(p)


def test_the_starter_scenario_is_valid_and_its_assertion_is_attainable():
    scenario = Scenario(**json.loads(_SAMPLE_SCENARIO))
    assert scenario.assertions and scenario.assertions.must_contain == ["positive"]
    system = scenario.input["messages"][0]["content"]
    assert "lowercase" in system, "must_contain is case-sensitive; the prompt must pin the case"


def test_init_end_to_end_reads_the_repo(tmp_path, monkeypatch):
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(
        'client.messages.create(model="claude-sonnet-4-5", max_tokens=100, messages=m)\n',
        encoding="utf-8",
    )
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    cfg = load_config(tmp_path / "modelpin.yaml")
    assert cfg.models == ["claude-sonnet-4-5"] and cfg.providers == ["anthropic"]
    assert cfg.judge_model == "claude-haiku-4-5"
    flat = " ".join(result.output.split())
    assert "ANTHROPIC_API_KEY" in flat and "modelpin baseline" in flat
    assert "MP-" not in (tmp_path / "modelpin.yaml").read_text(
        encoding="utf-8"
    ), "internal backlog ids must not leak into a user's config"


def test_init_numbers_its_next_steps_without_gaps(tmp_path, monkeypatch):
    """Re-running init with --agent-example skipped step 2 and printed 1, 3, 4."""
    import re

    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    second = runner.invoke(app, ["init", str(tmp_path), "--agent-example"])
    numbers = [int(n) for n in re.findall(r"^\s+(\d)\. ", second.output, re.M)]
    assert numbers == list(range(1, len(numbers) + 1)), second.output


def test_a_malformed_fixtures_file_is_a_setup_error_not_a_traceback(tmp_path):
    fixtures = tmp_path / "traces.json"
    fixtures.write_text('["not a trace"]', encoding="utf-8")
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "scenarios" / "s.json").write_text(_SAMPLE_SCENARIO, encoding="utf-8")
    result = runner.invoke(
        app,
        ["baseline", "--provider", "fake", "--fixtures", str(fixtures), "--model", "m",
         "--scenarios-dir", str(tmp_path / "scenarios"), "--store-dir", str(tmp_path / "s")],
    )  # fmt: skip
    assert result.exit_code == 4, result.output
    assert "not a JSON array of trace objects" in " ".join(result.output.split())


def test_a_dead_regression_threshold_setting_is_called_out(tmp_path):
    cfg = tmp_path / "modelpin.yaml"
    cfg.write_text("models: [m]\nregression_threshold: 0.5\n", encoding="utf-8")
    result = runner.invoke(app, ["baseline", "--config", str(cfg), "--provider", "fake"])
    assert "regression_threshold" in " ".join(result.output.split()), result.output


def test_an_openai_dated_snapshot_is_the_same_model_as_its_alias():
    """MP-311. `[M] 2026-11-24` OpenAI dates snapshots `-YYYY-MM-DD`; only Anthropic's
    `-YYYYMMDD` / `@YYYYMMDD` were stripped, so `init` judged `gpt-4.1-mini-2025-04-14` with
    `gpt-4.1-mini` -- the same model."""
    assert _same_model("gpt-4.1-mini-2025-04-14", "gpt-4.1-mini")
    assert _same_model("gpt-4o-2024-08-06", "gpt-4o")
    assert not _same_model("gpt-4.1-mini-2025-04-14", "gpt-4.1")
    first, fallback = JUDGE_MODEL["openai"]
    setup = infer_setup([_hit(f"{first}-2026-06-02")], env={})
    assert setup.judge_model == fallback, "the app's own snapshot was picked as its judge"


def _defaults() -> list[str]:
    return sorted(
        {*DEFAULT_MODEL.values(), *(model for pair in JUDGE_MODEL.values() for model in pair)}
    )


#: Defaults the registry marks deprecated that are kept on purpose, each with its reason.
_KEPT_DEPRECATED = {
    # Google: "the endpoint is not shutting down" and requests re-route to gemini-3.6-flash
    # (registry note). No Gemini key was available to check a replacement judge live (MP-310).
    "gemini-3.5-flash",
}


@pytest.mark.parametrize("model", _defaults())
def test_no_default_is_inside_its_notice_window(model):
    """MP-310. `[M] 2026-11-24` `gpt-4o-mini` and `gpt-4.1-mini` (shutdown 2027-01-14) and
    `claude-sonnet-4-5` (2026-11-30) were defaults, so `init` was writing configs that stop
    working on a known date. This reads the shipped registry the way `modelpin watch` does:
    it goes red the day a default enters its notice window, not the day it stops answering."""
    entry = get_model(model.removeprefix("openai/"))
    if entry is None or model in _KEPT_DEPRECATED:
        return  # an open-weight host's id the registry does not track, or kept on purpose
    assert effective_status(entry) is ModelStatus.active, (
        f"`init` default {model!r} is {effective_status(entry).value} in the registry "
        f"(retires {entry.retired_at}); pick a current model"
    )


def test_the_openai_and_anthropic_defaults_are_ones_the_registry_tracks():
    """Control: the check above must not pass by knowing nothing."""
    for provider in ("openai", "anthropic"):
        for model in (DEFAULT_MODEL[provider], *JUDGE_MODEL[provider]):
            assert get_model(model) is not None, f"{model!r} is not in the registry"


def _init_output(tmp_path, monkeypatch, model: str, today: tuple = (2026, 11, 24)) -> str:
    import datetime as dt

    import modelpin.watcher as watcher

    monkeypatch.setattr(watcher, "_today", lambda: dt.date(*today))
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / "app.py").write_text(f'client.create(model="{model}")' + chr(10), encoding="utf-8")
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    return " ".join(result.output.split())


def test_init_says_when_the_configured_model_is_retiring(tmp_path, monkeypatch):
    """MP-313. `[M] 2026-11-24` first-run audit: `init` configured `claude-sonnet-4-5`, six
    days from retirement, and said nothing about it; the date was only in `modelpin watch`.

    `[M] 2026-12-03` the registry now marks the entry retired, as Anthropic's page does, and a
    retired status outranks the calendar. The date is pinned to 2026-11-24, so the registry is
    pinned to that day too: the one entry this test reads is replayed as still deprecated.

    `[M] 2026-12-22` Anthropic's page now names claude-sonnet-5-6 as the replacement (it named
    claude-sonnet-5-5 when read on 2026-12-15); `init` names the one the registry carries."""
    import modelpin.watcher as watcher
    from modelpin.models import ModelStatus

    sonnet = "claude-sonnet-4-5-20250929"
    as_of_then = [
        m.model_copy(update={"status": ModelStatus.deprecated}) if m.id == sonnet else m
        for m in watcher.load_registry()
    ]
    monkeypatch.setattr(watcher, "load_registry", lambda path=None: as_of_then)
    out = _init_output(tmp_path, monkeypatch, "claude-sonnet-4-5")
    assert "claude-sonnet-4-5 is due to retire on 2026-11-30, in 6 days" in out, out
    assert "Record its baseline before then" in out
    assert "The replacement its vendor names is claude-sonnet-5-6" in out
    assert "modelpin watch" in out.split("Next:")[1], "watch must be one of the next steps"


def test_init_says_when_the_configured_model_is_already_gone(tmp_path, monkeypatch):
    out = _init_output(tmp_path, monkeypatch, "gpt-4-turbo")
    assert "gpt-4-turbo was shut down on 2026-10-23" in out, out
    assert "can no longer be recorded" in out


def test_init_says_nothing_about_retirement_for_a_current_model(tmp_path, monkeypatch):
    """Control: no note on a model with no announced retirement; `watch` is still a next step."""
    out = _init_output(tmp_path, monkeypatch, "claude-sonnet-5-5")
    assert "retire" not in out.split("Next:")[0] and "shut down" not in out, out
    assert "modelpin watch" in out.split("Next:")[1]


@pytest.mark.parametrize(
    ("model", "kind", "retires"),
    [
        ("gemini-live-2.5-flash-native-audio", "audio", "2027-03-31"),
        ("gemini-2.5-flash-image", "image", "2027-03-15"),
        ("gpt-4o-mini-tts", "audio", "2027-01-06"),
    ],
)
def test_init_gives_no_baseline_advice_for_a_model_that_is_not_chat(
    tmp_path, monkeypatch, model, kind, retires
):
    """MP-456. `[M] 2026-12-22` and `[M] 2026-12-26`: `init` on an app that calls an audio or
    image model printed "Record its baseline before then: after that date nobody can", while
    `modelpin watch` on the same id said "no check is suggested". Nothing replays a model that
    is not chat, so the note keeps the date and says why no baseline applies."""
    out = _init_output(tmp_path, monkeypatch, model, today=(2026, 12, 26))
    note = out.split("Next:")[0]
    assert f"{model} is due to retire on {retires}" in note, out
    assert "Record its baseline" not in note, note
    assert f"{model} is an {kind} model, so there is no baseline or check to run" in note


def test_the_note_for_a_shut_down_image_model_does_not_talk_about_baselines():
    """MP-456, the retired branch. `init`'s scan does not find `gpt-image-1` in source, so this
    reads the note itself."""
    from modelpin.cli import _retirement_note

    note = _retirement_note("gpt-image-1")
    assert note is not None
    assert "gpt-image-1 was shut down on 2026-10-23." in note, note
    assert "baseline can no longer be recorded" not in note
    assert "gpt-image-1 is an image model, so there is no baseline or check to run" in note


def test_the_note_for_a_chat_model_still_gives_the_baseline_advice(tmp_path, monkeypatch):
    """Control for MP-456: a chat model with a date ahead keeps the advice, and is not told
    that it has no check."""
    out = _init_output(tmp_path, monkeypatch, "gpt-4o-mini", today=(2026, 12, 26))
    note = out.split("Next:")[0]
    assert "gpt-4o-mini is due to retire on 2027-01-14, in 19 days" in note, out
    assert "Record its baseline before then: after that date nobody can." in note
    assert "no baseline or check to run" not in note


def test_the_credential_hint_names_every_variable_the_adapter_reads():
    """MP-315. The comment above `providers:` named GEMINI_API_KEY only, while the Google
    adapter also reads GOOGLE_API_KEY, and `init` could choose Google on that variable alone."""
    from modelpin.providers.google import _API_KEY_ENVS
    from modelpin.scaffold import CREDENTIAL_HINT, PROVIDER_CREDENTIALS

    for provider, variables in PROVIDER_CREDENTIALS:
        for var in variables:
            assert var in CREDENTIAL_HINT[provider], (provider, var)
    for var in _API_KEY_ENVS:
        assert var in CREDENTIAL_HINT["google"], var


# --- MP-341: Google counts as credentialed only when its adapter could build a client --------


@pytest.mark.parametrize(
    "env, credentialed, named",
    [
        ({"GOOGLE_GENAI_USE_VERTEXAI": "true"}, False, None),
        ({"GOOGLE_GENAI_USE_VERTEXAI": "true", "GEMINI_API_KEY": "x"}, False, None),
        (_GOOGLE_VERTEX, True, "GOOGLE_GENAI_USE_VERTEXAI"),
        (
            {"GOOGLE_GENAI_USE_ENTERPRISE": "true", "GOOGLE_CLOUD_PROJECT": "p"},
            True,
            "GOOGLE_GENAI_USE_ENTERPRISE",
        ),
        ({"GOOGLE_GENAI_USE_VERTEXAI": "false", "GEMINI_API_KEY": "x"}, True, "GEMINI_API_KEY"),
        ({"GOOGLE_GENAI_USE_VERTEXAI": "false"}, False, None),
    ],
)
def test_google_credentials_match_what_the_adapter_needs(env, credentialed, named):
    """`[M] 2026-11-27` With only GOOGLE_GENAI_USE_VERTEXAI=true set, `init` said "Credentials
    for google are already set"; `providers/google.py` then refused to build a client without
    GOOGLE_CLOUD_PROJECT. Once Vertex is selected the adapter ignores an API key, so a key does
    not rescue a missing project; a false flag sends it to the key path."""
    from modelpin.scaffold import has_credentials

    assert has_credentials("google", env) is credentialed
    setup = infer_setup([], env=env)
    if credentialed:
        assert setup.provider == "google"
        assert setup.provider_source == f"{named} is set in your environment"
    else:
        assert setup.provider != "google"


# --- MP-316: the Next list fits the case init just configured ---------------------------------


def _all_credential_vars() -> list[str]:
    from modelpin.scaffold import PROVIDER_CREDENTIALS

    names = {v for _, variables in PROVIDER_CREDENTIALS for v in variables}
    return sorted(names | {"GOOGLE_GENAI_USE_ENTERPRISE", "GOOGLE_CLOUD_PROJECT"})


_ALL_CREDENTIAL_VARS = _all_credential_vars()


def _next_steps(out: str) -> str:
    return out.split("Next:")[1]


def test_a_placeholder_model_is_set_before_the_baseline_step(tmp_path, monkeypatch):
    """`[M] 2026-11-25` With no model in the code, Next went straight to `modelpin baseline`,
    which would record the placeholder."""
    for var in _ALL_CREDENTIAL_VARS:
        monkeypatch.delenv(var, raising=False)
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    steps = _next_steps(" ".join(result.output.split()))
    assert "Set `models:` in modelpin.yaml to the model your app calls" in steps, steps
    assert "is only a placeholder" in steps
    assert steps.index("Set `models:`") < steps.index("modelpin baseline"), steps


def test_a_model_already_shut_down_is_replaced_before_the_baseline_step(tmp_path, monkeypatch):
    """`[M] 2026-11-25` The note said a baseline could no longer be recorded on gpt-4-turbo,
    and Next still listed `modelpin baseline` as if it could."""
    steps = _next_steps(_init_output(tmp_path, monkeypatch, "gpt-4-turbo"))
    assert "Point `models:` in modelpin.yaml at the model your app runs now" in steps, steps
    assert "gpt-4-turbo no longer answers" in steps
    assert steps.index("Point `models:`") < steps.index("modelpin baseline"), steps


def test_a_current_model_found_in_the_code_gets_no_models_step(tmp_path, monkeypatch):
    steps = _next_steps(_init_output(tmp_path, monkeypatch, "claude-sonnet-5-5"))
    assert "`models:`" not in steps, steps


def test_the_watch_step_says_exit_1_is_an_answer_for_a_retiring_model(tmp_path, monkeypatch):
    """`[M] 2026-11-25` `watch` right after `init` exits 1 for a retiring model and 3 for one
    the registry does not know (by design: unknown is not a clearance); nothing said so."""
    steps = _next_steps(_init_output(tmp_path, monkeypatch, "claude-sonnet-4-5"))
    assert "exit 1 is its answer: claude-sonnet-4-5 is retiring or gone" in steps, steps


def test_the_watch_step_says_exit_3_is_an_answer_for_a_vertex_placeholder(tmp_path, monkeypatch):
    for var in _ALL_CREDENTIAL_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_VERTEX_PROJECT_ID", "p")
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    steps = _next_steps(" ".join(result.output.split()))
    expected = "exit 3 is its answer: the registry does not know claude-haiku-4-5@20251001"
    assert expected in steps, steps


def test_the_watch_step_adds_nothing_when_watch_would_exit_0(tmp_path, monkeypatch):
    """The first-run review: a remark about exits 1 and 3 over a run that exits 0 is noise."""
    steps = _next_steps(_init_output(tmp_path, monkeypatch, "claude-sonnet-5-5"))
    assert "is its answer" not in steps, steps


def test_the_shut_down_step_names_the_vendors_replacement(tmp_path, monkeypatch):
    from modelpin.watcher import get_model

    successor = get_model("gpt-4-turbo").replacement_id
    assert successor, "the registry names no replacement for gpt-4-turbo; update this test"
    steps = _next_steps(_init_output(tmp_path, monkeypatch, "gpt-4-turbo"))
    assert f"(its vendor names {successor})" in steps, steps
