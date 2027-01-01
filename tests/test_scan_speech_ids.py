"""MP-484 -- `scan` was blind to `tts-1`, `whisper-1` and most of OpenAI's speech ids.

`[M] 2026-12-26` the registry gained dated rows for OpenAI's speech, transcription, realtime and
audio ids, and the source scan found 13 of those 26. An app whose only model call was `tts-1`
got a placeholder from `modelpin init`, and `modelpin watch` then exited 0 on it, eleven days
before `tts-1` shuts down. Two causes: the OpenAI pattern needs a digit after `gpt-`, and
`tts-1` / `whisper-1` hold none of the substrings the line prefilter looks for.

The fix matches the ids the registry holds and nothing wider. MP-201 measured what a loose
pattern does here: 28 of 28 hits in one real repository were invented.
"""

from __future__ import annotations

import time

import pytest

from modelpin.detector import _models_in, models_used, scan_repo
from modelpin.scaffold import infer_setup
from modelpin.watcher.registry import SEED_MODELS

AUDIO_IDS = sorted(
    {
        name
        for row in SEED_MODELS
        if row.get("modality") == "audio"
        for name in (row["id"], *row.get("aliases", []))
    }
)


def _ids(line: str) -> list[str]:
    return [model for model, _ in _models_in(line)]


# --- what the scan must find ------------------------------------------------------------


def test_the_registry_still_holds_the_ids_this_file_is_about() -> None:
    """`AUDIO_IDS` is derived, so an empty registry would make every test below pass."""
    assert {"tts-1", "tts-1-hd", "whisper-1", "gpt-realtime", "gpt-audio", "gpt-live-1"} <= set(
        AUDIO_IDS
    )


@pytest.mark.parametrize("model_id", AUDIO_IDS)
@pytest.mark.parametrize(
    "line",
    [
        'client.audio.speech.create(model="{}", voice="alloy")',
        "const model = '{}';",
        "TTS_MODEL={}",
        "  model: {}",
        "  - {}",
        '{{"model": "{}"}}',
    ],
)
def test_every_audio_id_in_the_registry_is_found_whole(line: str, model_id: str) -> None:
    assert _ids(line.format(model_id)) == [model_id]


def test_the_reproduction_from_the_row(tmp_path) -> None:
    (tmp_path / "app.py").write_text('speak(model="tts-1")\n', encoding="utf-8")
    hits = scan_repo(tmp_path)
    assert [(h["model"], h["line"], h["context"]) for h in hits] == [("tts-1", 1, "code")]


def test_a_vendor_prefix_is_kept() -> None:
    """`openai/whisper-1` is what a router accepts, the same rule as `openai/gpt-4o`."""
    assert _ids('model="openai/whisper-1"') == ["openai/whisper-1"]


def test_the_realtime_websocket_address_names_a_model() -> None:
    """The Realtime API takes its model in a `wss://` address, and that is a call, not a link."""
    line = 'connect("wss://api.openai.com/v1/realtime?model=gpt-realtime")'
    assert _ids(line) == ["gpt-realtime"]


def test_two_audio_ids_on_one_line_both_count() -> None:
    assert _ids('VOICES = ["tts-1", "tts-1-hd"]') == ["tts-1", "tts-1-hd"]


# --- what it must not invent ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        # Longer names that only contain or start like an id.
        "my-tts-1",
        "tts-10",
        "tts-1-hd-finetune",
        "tts-1_cache",
        "xtts-1",
        "tts-1.5",
        "whisper-1b",
        "whisper-large-v3",
        "faster-whisper-1",
        "gpt-realtime-client",
        "gpt-audio-player",
        "gpt-live-demo",
        "gpt-transcriber",
        "gpt-ossify",
        # An id the registry does not hold is not guessed at, however likely it looks.
        "gpt-realtime-9",
        "tts-2",
        "whisper-2",
    ],
)
def test_a_longer_or_unknown_name_is_not_reported(text: str) -> None:
    assert _ids(f'NAME = "{text}"') == []


@pytest.mark.parametrize(
    "line",
    [
        'see("https://example.com/blog/gpt-realtime")',
        'see("https://example.com/models/tts-1")',
        'open("whisper-1.json")',
        'open("gpt-audio.py")',
        'open("runs/tts-1/summary.json")',
        "# every gpt-realtime-* model",
    ],
)
def test_urls_files_folders_and_wildcards_stay_out(line: str) -> None:
    assert _ids(line) == []


@pytest.mark.parametrize(
    "line",
    [
        "a working tts-1 setup",
        "track whisper-1 of 3",
        "x=tts-1;y=whisper-1",
    ],
)
def test_the_two_short_names_need_context_like_the_o_series(line: str) -> None:
    """`tts-1` and `whisper-1` are ordinary words with a number after them, and in minified code
    `tts-1` is a subtraction. So they count where a bare `o3` counts: in a string, after a
    `model` key or flag, or first in a list item."""
    assert _ids(line) == []


def test_a_repo_without_speech_models_gains_nothing(tmp_path) -> None:
    (tmp_path / "app.py").write_text(
        'MODEL = "gpt-4o-mini"\nvoice = tts-1\nlane = "my-tts-1"\n', encoding="utf-8"
    )
    assert models_used(tmp_path) == {"gpt-4o-mini"}


# --- what `init` does with them ---------------------------------------------------------


def _hits(*models: str) -> list[dict]:
    return [{"model": m, "context": "code"} for m in models]


@pytest.mark.parametrize("model_id", AUDIO_IDS)
def test_init_configures_the_audio_id_of_an_app_that_calls_nothing_else(model_id: str) -> None:
    """`[M] 2027-01-01` with the scan fixed, `init` still said "no model id was found in your
    code" for an app calling `tts-1`, wrote a placeholder, and `watch` exited 0 on it."""
    setup = infer_setup(_hits(model_id), env={})
    assert setup.model == model_id
    assert setup.provider == ("google" if model_id.startswith("gemini-") else "openai")
    assert "placeholder" not in setup.model_source


@pytest.mark.parametrize("env", [{}, {"OPENAI_API_KEY": "x"}, {"ANTHROPIC_API_KEY": "x"}])
@pytest.mark.parametrize("chat", ["gpt-4o", "claude-sonnet-4-5"])
def test_init_prefers_a_chat_model_however_often_an_audio_one_is_named(chat: str, env) -> None:
    """`baseline` and `check` replay chat. A voice app names `whisper-1` and `tts-1` more often
    than its one chat model, and before those two were found `init` picked the chat model."""
    hits = _hits("tts-1", "tts-1", "whisper-1", "whisper-1", "gpt-realtime", "tts-1", chat)
    assert infer_setup(hits, env=env).model == chat


# --- and it stays fast ------------------------------------------------------------------


@pytest.mark.parametrize("unit", ['"tts-1",', "tts-1-", "gpt-realtime-", "gpt-audio-mini-"])
def test_one_long_line_stays_linear(unit: str) -> None:
    """MP-242 and MP-334: a minified bundle is one line, and two earlier patterns hung on it."""
    line = unit * (200_000 // len(unit))
    started = time.perf_counter()
    _models_in(line)
    assert time.perf_counter() - started < 5.0
