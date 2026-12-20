"""Offline unit tests for native Gemini audio generation (#342)."""

from __future__ import annotations

import base64
import io
import json
import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from nmg_game_dev.gemini import audio as gemini_audio
from nmg_game_dev.gemini.errors import GeminiError


def _make_wav_bytes(sample_rate: int = 48_000, frames: int = 480) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


class _FakeInteractions:
    def __init__(self, response: Any = None, exc: BaseException | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._response = response
        self._exc = exc

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._exc is not None:
            raise self._exc
        return self._response


class _FakeModels:
    def __init__(self, response: Any = None, exc: BaseException | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._response = response
        self._exc = exc

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._exc is not None:
            raise self._exc
        return self._response


class _FakeHttpError(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def _interaction_response(data: bytes, mime_type: str = "audio/wav") -> Any:
    return SimpleNamespace(outputs=[SimpleNamespace(data=data, mime_type=mime_type)])


def _content_response(data: bytes | str, mime_type: str = "audio/wav") -> Any:
    part = SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type=mime_type))
    return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


def test_generate_music_uses_interactions_v1beta_300s_timeout_and_instrumental_default(
    tmp_path: Path,
) -> None:
    wav = _make_wav_bytes(48_000)
    interactions = _FakeInteractions(response=_interaction_response(wav, "audio/wav"))
    fake_client = SimpleNamespace(interactions=interactions)
    factory_calls: list[tuple[str, int]] = []

    def factory(key: str, timeout_ms: int) -> Any:
        factory_calls.append((key, timeout_ms))
        return fake_client

    out = tmp_path / "ForestTheme.wav"
    result = gemini_audio.generate_music(
        "Quiet forest ambience, wooden flute",
        output=out,
        name="ForestTheme",
        root=tmp_path,
        env={"GEMINI_API_KEY": "secret-music-key"},
        client_factory=factory,
    )

    assert factory_calls == [("secret-music-key", 300_000)]
    assert len(interactions.calls) == 1
    call = interactions.calls[0]
    assert call["model"] == "lyria-4"
    assert "Quiet forest ambience, wooden flute" in call["input"]
    assert "Instrumental only" in call["input"]
    assert call["config"] == {"response_mime_type": "audio/wav"}
    assert out.read_bytes() == wav
    assert result["provider"] == "lyria"
    assert result["model"] == "lyria-4"
    assert result["format"] == "wav"
    assert result["instrumental"] is True
    assert result["generations_count"] == 1
    assert result["api_version"] == "v1beta"
    assert "secret-music-key" not in json.dumps(result)


def test_generate_music_mp3_and_generate_content_fallback_with_lyrics(tmp_path: Path) -> None:
    mp3_bytes = b"ID3fake-mp3-data"
    encoded = base64.b64encode(mp3_bytes).decode("ascii")
    models = _FakeModels(response=_content_response(encoded, "audio/mpeg"))
    fake_client = SimpleNamespace(models=models)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=dotenv-music-key\n", encoding="utf-8")

    out = tmp_path / "TavernSong.mp3"
    result = gemini_audio.generate_music(
        "Warm tavern ballad",
        instrumental=False,
        lyrics="Raise a glass to the road ahead",
        output_format="mp3",
        output=out,
        root=tmp_path,
        env={},
        client=fake_client,
    )

    assert len(models.calls) == 1
    assert "Raise a glass to the road ahead" in models.calls[0]["contents"]
    assert "Instrumental only" not in models.calls[0]["contents"]
    assert models.calls[0]["config"] == {"response_mime_type": "audio/mpeg"}
    assert out.read_bytes() == mp3_bytes
    assert result["format"] == "mp3"
    assert result["instrumental"] is False


@pytest.mark.parametrize("bad_count", [0, 2, -1, True])
def test_generate_music_and_speech_enforce_single_take(tmp_path: Path, bad_count: Any) -> None:
    with pytest.raises(GeminiError) as music_err:
        gemini_audio.generate_music("Ambient wind", generations_count=bad_count, root=tmp_path)
    assert music_err.value.code == "gemini.invalid_request"

    with pytest.raises(GeminiError) as speech_err:
        gemini_audio.generate_speech("Hello", generations_count=bad_count, root=tmp_path)
    assert speech_err.value.code == "gemini.invalid_request"


def test_generate_music_rejects_vocals_without_lyrics_and_lyrics_when_instrumental() -> None:
    with pytest.raises(GeminiError) as missing:
        gemini_audio.build_music_prompt("Battle theme", instrumental=False, lyrics="  ")
    assert missing.value.code == "gemini.invalid_request"

    with pytest.raises(GeminiError) as unexpected:
        gemini_audio.build_music_prompt("Battle theme", instrumental=True, lyrics="Whoa oh")
    assert unexpected.value.code == "gemini.invalid_request"


def test_generate_speech_reads_provider_options_preserves_tags_and_wraps_pcm(
    tmp_path: Path,
) -> None:
    (tmp_path / "nmg-providers.json").write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {"speech": "gemini-tts"},
                "options": {
                    "gemini-tts": {
                        "model": "gemini-3.8-flash-lite-tts",
                        "voice": "Kore",
                        "style": "quiet, thoughtful",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    raw_pcm = b"\x00\x00\x01\x00" * 120
    models = _FakeModels(response=_content_response(raw_pcm, "audio/L16;codec=pcm;rate=24000"))
    out = tmp_path / "GuardLine.mp3"  # forced to .wav for speech

    result = gemini_audio.generate_speech(
        "Watch out! <sigh> <laugh> We are late.",
        output=out,
        name="GuardLine",
        root=tmp_path,
        env={"GEMINI_API_KEY": "secret-tts-key"},
        client=SimpleNamespace(models=models),
    )

    assert len(models.calls) == 1
    call = models.calls[0]
    assert call["model"] == "gemini-3.8-flash-lite-tts"
    assert call["contents"] == "Watch out! <sigh> <laugh> We are late."
    assert call["config"]["response_modalities"] == ["AUDIO"]
    assert call["config"]["speech_config"] == {
        "voice_config": {"prebuilt_voice_config": {"voice_name": "Kore"}},
        "speech_metadata": {"style": "quiet, thoughtful"},
    }
    saved = Path(result["output"])
    assert saved.suffix == ".wav"
    assert saved.read_bytes().startswith(b"RIFF")
    with wave.open(str(saved), "rb") as reader:
        assert reader.getframerate() == 24_000
        assert reader.getsampwidth() == 2
        assert reader.getnchannels() == 1
    assert result["provider"] == "gemini-tts"
    assert result["model"] == "gemini-3.8-flash-lite-tts"
    assert result["voice"] == "Kore"
    assert result["style"] == "quiet, thoughtful"
    assert result["generations_count"] == 1
    assert "secret-tts-key" not in json.dumps(result)


def test_missing_api_key_fails_fast(tmp_path: Path) -> None:
    with pytest.raises(GeminiError) as err:
        gemini_audio.generate_music("Quiet forest", root=tmp_path, env={})
    assert err.value.code == "gemini.api_key_missing"


def test_credits_depleted_redacts_key_and_never_retries(tmp_path: Path) -> None:
    secret = "AIzaSy-super-secret-key-999"
    interactions = _FakeInteractions(
        exc=_FakeHttpError(f"429 RESOURCE_EXHAUSTED for key={secret}", 429)
    )
    with pytest.raises(GeminiError) as err:
        gemini_audio.generate_music(
            "Boss theme",
            root=tmp_path,
            env={"GEMINI_API_KEY": secret},
            client=SimpleNamespace(interactions=interactions),
        )
    assert err.value.code == "gemini.credits_depleted"
    assert secret not in err.value.message
    assert secret not in err.value.remediation
    assert "***" in err.value.message
    assert len(interactions.calls) == 1


def test_non_429_failure_redacts_key_and_never_retries(tmp_path: Path) -> None:
    secret = "AIzaSy-other-secret-key-123"
    models = _FakeModels(exc=RuntimeError(f"Upstream error using {secret}"))
    with pytest.raises(GeminiError) as err:
        gemini_audio.generate_speech(
            "Hello traveler",
            root=tmp_path,
            env={"GEMINI_API_KEY": secret},
            client=SimpleNamespace(models=models),
        )
    assert err.value.code == "gemini.generation_failed"
    assert secret not in err.value.message
    assert "***" in err.value.message
    assert len(models.calls) == 1


def test_empty_response_raises_structured_error(tmp_path: Path) -> None:
    models = _FakeModels(response=SimpleNamespace(candidates=[]))
    with pytest.raises(GeminiError) as err:
        gemini_audio.generate_speech(
            "Hello",
            root=tmp_path,
            env={"GEMINI_API_KEY": "k"},
            client=SimpleNamespace(models=models),
        )
    assert err.value.code == "gemini.empty_response"


def test_missing_sdk_raises_gemini_sdk_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "google", None)
    with pytest.raises(GeminiError) as err:
        gemini_audio.generate_music("Ambient", root=tmp_path, env={"GEMINI_API_KEY": "k"})
    assert err.value.code == "gemini.sdk_missing"


def test_default_client_factory_pins_v1beta_timeout_and_disables_sdk_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: dict[str, Any] = {}

    class _FakeHttpOptions:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _FakeHttpRetryOptions:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _FakeClient:
        def __init__(self, *, api_key: str, http_options: Any) -> None:
            recorded["api_key"] = api_key
            recorded["http_options"] = http_options.kwargs
            self.interactions = _FakeInteractions(
                response=_interaction_response(_make_wav_bytes(48_000), "audio/wav")
            )

    fake_types = SimpleNamespace(
        HttpOptions=_FakeHttpOptions,
        HttpRetryOptions=_FakeHttpRetryOptions,
    )
    fake_genai = SimpleNamespace(Client=_FakeClient, types=fake_types)
    fake_google = SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    out = tmp_path / "FactoryTrack.wav"
    result = gemini_audio.generate_music(
        "Dawn over the valley",
        output=out,
        root=tmp_path,
        env={"GEMINI_API_KEY": "factory-key"},
    )

    assert recorded["api_key"] == "factory-key"
    assert recorded["http_options"]["api_version"] == "v1beta"
    assert recorded["http_options"]["timeout"] == 300_000
    assert recorded["http_options"]["retry_options"].kwargs == {"attempts": 1}
    assert result["provider"] == "lyria"
    assert out.read_bytes().startswith(b"RIFF")


@pytest.mark.parametrize("provider", ["lyria", "gemini-tts"])
def test_google_ai_rejected_for_discrete_sfx(provider: str) -> None:
    with pytest.raises(GeminiError) as err:
        gemini_audio.check_audio_provider_allowed("sfx", provider)
    assert err.value.code == "audio.unsupported_provider"
    assert "elevenlabs" in err.value.remediation.lower()


def test_none_role_without_override_is_rejected() -> None:
    with pytest.raises(GeminiError) as err:
        gemini_audio.check_audio_provider_allowed("music", "none")
    assert err.value.code == "audio.provider_disabled"


def test_cli_music_and_speech_and_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "cli-secret-key")
    wav = _make_wav_bytes(48_000)
    interactions = _FakeInteractions(response=_interaction_response(wav, "audio/wav"))
    out_music = tmp_path / "Theme.wav"

    rc = gemini_audio.main(
        [
            "music",
            "--prompt",
            "Peaceful meadow",
            "--output",
            str(out_music),
            "--project",
            str(tmp_path),
        ],
        client=SimpleNamespace(interactions=interactions),
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["provider"] == "lyria"
    assert payload["output"] == str(out_music)

    models = _FakeModels(response=_content_response(wav, "audio/wav"))
    out_speech = tmp_path / "Line.wav"
    rc = gemini_audio.main(
        [
            "speech",
            "--text",
            "Welcome back <sigh>",
            "--voice",
            "Puck",
            "--output",
            str(out_speech),
            "--project",
            str(tmp_path),
        ],
        client=SimpleNamespace(models=models),
    )
    assert rc == 0
    speech_payload = json.loads(capsys.readouterr().out)
    assert speech_payload["provider"] == "gemini-tts"
    assert speech_payload["voice"] == "Puck"

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    rc_err = gemini_audio.main(
        ["music", "--prompt", "Fail", "--project", str(tmp_path)],
        client=SimpleNamespace(interactions=interactions),
    )
    assert rc_err == 1
    assert "ERROR [gemini.api_key_missing]" in capsys.readouterr().err


def test_no_browser_wake_script_exists() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    assert not (repo_root / "scripts" / "wake-antigravity-browser.sh").exists()
