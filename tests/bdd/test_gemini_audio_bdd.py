# ruff: noqa: E501
"""pytest-bdd bindings for gemini_audio.feature (#342)."""

from __future__ import annotations

import io
import json
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from nmg_game_dev.finalize import generate_gemini_music, generate_gemini_speech
from nmg_game_dev.gemini.audio import check_audio_provider_allowed
from nmg_game_dev.gemini.errors import GeminiError
from nmg_game_dev.providers import resolve_provider

FEATURE = "gemini_audio.feature"


def _wav_bytes(rate: int = 48_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"\x00\x00" * 240)
    return buf.getvalue()


class _Http429Error(Exception):
    status_code = 429


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"root": tmp_path, "env": {}}


@given('a consumer project with music "lyria", sfx "elevenlabs", and speech "gemini-tts"')
def _mixed_config(ctx: dict[str, Any]) -> None:
    (ctx["root"] / "nmg-providers.json").write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {"music": "lyria", "sfx": "elevenlabs", "speech": "gemini-tts"},
            }
        ),
        encoding="utf-8",
    )


@given('a consumer project with music "lyria" and speech "gemini-tts"')
def _gemini_config(ctx: dict[str, Any]) -> None:
    (ctx["root"] / "nmg-providers.json").write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {"music": "lyria", "speech": "gemini-tts"},
            }
        ),
        encoding="utf-8",
    )


@when("providers are resolved for music, sfx, and speech without overrides")
def _resolve_all(ctx: dict[str, Any]) -> None:
    ctx["resolved"] = {
        role: resolve_provider(role, project_root=ctx["root"]).provider
        for role in ("music", "sfx", "speech")
    }


@then(
    'music resolves to "lyria", sfx resolves to "elevenlabs", and speech resolves to "gemini-tts"'
)
def _check_resolved(ctx: dict[str, Any]) -> None:
    assert ctx["resolved"] == {"music": "lyria", "sfx": "elevenlabs", "speech": "gemini-tts"}


@when('the caller overrides music to "elevenlabs" for a single request')
def _override_music(ctx: dict[str, Any]) -> None:
    ctx["override"] = resolve_provider("music", override="elevenlabs", project_root=ctx["root"])


@then('the resolved provider is "elevenlabs" with overridden true')
def _check_override(ctx: dict[str, Any]) -> None:
    assert ctx["override"].provider == "elevenlabs"
    assert ctx["override"].overridden is True


@then('nmg-providers.json still sets music to "lyria"')
def _check_file_unchanged(ctx: dict[str, Any]) -> None:
    data = json.loads((ctx["root"] / "nmg-providers.json").read_text(encoding="utf-8"))
    assert data["defaults"]["music"] == "lyria"


@given("GEMINI_API_KEY is configured in the project .env file")
def _dotenv_key(ctx: dict[str, Any]) -> None:
    ctx["secret"] = "bdd-secret-dotenv-key"
    (ctx["root"] / ".env").write_text(f"GEMINI_API_KEY={ctx['secret']}\n", encoding="utf-8")


@given("GEMINI_API_KEY is configured in the environment")
def _env_key(ctx: dict[str, Any]) -> None:
    ctx["secret"] = "bdd-secret-env-key"
    ctx["env"] = {"GEMINI_API_KEY": ctx["secret"]}


@when("generate_gemini_music is called with a brief prompt and a fake Lyria client")
def _run_lyria(ctx: dict[str, Any]) -> None:
    calls: list[dict[str, Any]] = []
    factory_calls: list[tuple[str, int]] = []

    def _create(**kw: Any) -> Any:
        calls.append(kw)
        return SimpleNamespace(outputs=[SimpleNamespace(data=_wav_bytes(), mime_type="audio/wav")])

    def _factory(key: str, timeout_ms: int) -> Any:
        factory_calls.append((key, timeout_ms))
        return SimpleNamespace(interactions=SimpleNamespace(create=_create))

    ctx["music_calls"] = calls
    ctx["factory_calls"] = factory_calls
    ctx["music_result"] = generate_gemini_music(
        "Calm harbor waves and harp",
        output=str(ctx["root"] / "Harbor.wav"),
        project=str(ctx["root"]),
        env=ctx["env"],
        client_factory=_factory,
    )


@then('it uses api_version "v1beta", 300s timeout, instrumental default, and saves a WAV file')
def _check_lyria(ctx: dict[str, Any]) -> None:
    res = ctx["music_result"]
    assert res["api_version"] == "v1beta"
    assert res["instrumental"] is True
    assert ctx["factory_calls"][0][1] == 300_000
    assert Path(res["output"]).read_bytes().startswith(b"RIFF")
    assert "Instrumental only" in ctx["music_calls"][0]["input"]


@when("the fake Lyria client raises HTTP 429 containing the API key")
def _run_lyria_429(ctx: dict[str, Any]) -> None:
    calls: list[dict[str, Any]] = []

    def _create(**kw: Any) -> Any:
        calls.append(kw)
        raise _Http429Error(f"429 quota hit for {ctx['secret']}")

    ctx["err_calls"] = calls
    ctx["music_err"] = generate_gemini_music(
        "Calm harbor waves",
        project=str(ctx["root"]),
        env=ctx["env"],
        client=SimpleNamespace(interactions=SimpleNamespace(create=_create)),
    )


@then("it returns gemini.credits_depleted with the key redacted and only one SDK call")
def _check_lyria_429(ctx: dict[str, Any]) -> None:
    err = ctx["music_err"]["error"]
    assert err["code"] == "gemini.credits_depleted"
    assert ctx["secret"] not in err["message"]
    assert "***" in err["message"]
    assert len(ctx["err_calls"]) == 1


@when(
    parsers.parse(
        'generate_gemini_speech is called with inline tag "{tag}", voice "{voice}", and style "{style}"'
    )
)
def _run_tts(ctx: dict[str, Any], tag: str, voice: str, style: str) -> None:
    calls: list[dict[str, Any]] = []

    def _gen(**kw: Any) -> Any:
        calls.append(kw)
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[
                            SimpleNamespace(
                                inline_data=SimpleNamespace(
                                    data=_wav_bytes(24_000), mime_type="audio/wav"
                                )
                            )
                        ]
                    )
                )
            ]
        )

    ctx["tts_calls"] = calls
    ctx["tts_result"] = generate_gemini_speech(
        f"Good to see you {tag} friend.",
        voice=voice,
        style=style,
        output=str(ctx["root"] / "Greeting.wav"),
        project=str(ctx["root"]),
        env=ctx["env"],
        client=SimpleNamespace(models=SimpleNamespace(generate_content=_gen)),
    )


@then('it preserves "<laugh>", sends voice and style config, and writes a valid .wav file')
def _check_tts(ctx: dict[str, Any]) -> None:
    call = ctx["tts_calls"][0]
    assert "<laugh>" in call["contents"]
    assert (
        call["config"]["speech_config"]["voice_config"]["prebuilt_voice_config"]["voice_name"]
        == "Kore"
    )
    assert call["config"]["speech_config"]["speech_metadata"]["style"] == "warm"
    assert Path(ctx["tts_result"]["output"]).read_bytes().startswith(b"RIFF")


@given('a request for discrete sfx with provider "lyria"')
def _sfx_lyria(ctx: dict[str, Any]) -> None:
    ctx["role"] = "sfx"
    ctx["provider"] = "lyria"


@when("audio provider validation runs")
def _validate_audio(ctx: dict[str, Any]) -> None:
    with pytest.raises(GeminiError) as err:
        check_audio_provider_allowed(ctx["role"], ctx["provider"])
    ctx["sfx_err"] = err.value


@then("it raises audio.unsupported_provider naming elevenlabs in remediation")
def _check_sfx_err(ctx: dict[str, Any]) -> None:
    assert ctx["sfx_err"].code == "audio.unsupported_provider"
    assert "elevenlabs" in ctx["sfx_err"].remediation.lower()


@then('a role configured as "none" raises audio.provider_disabled')
def _check_none_err() -> None:
    with pytest.raises(GeminiError) as err:
        check_audio_provider_allowed("music", "none")
    assert err.value.code == "audio.provider_disabled"


@scenario(
    FEATURE, "/generate-audio resolves music, sfx, and speech per role from nmg-providers.json"
)
def test_ac1_per_role_routing() -> None:
    """AC1."""


@scenario(FEATURE, "Per-request substitution overrides the default without modifying config")
def test_ac2_per_request_substitution() -> None:
    """AC2."""


@scenario(
    FEATURE, "Lyria 4 generates instrumental 48 kHz WAV music in one take and never retries on 429"
)
def test_ac3_lyria_music() -> None:
    """AC3."""


@scenario(FEATURE, "Gemini 3.8 Flash TTS generates speech WAV with voice, style, and inline tags")
def test_ac4_gemini_tts() -> None:
    """AC4."""


@scenario(FEATURE, "Unsupported SFX providers and disabled roles fail before generating")
def test_ac5_unsupported_and_none() -> None:
    """AC5."""
