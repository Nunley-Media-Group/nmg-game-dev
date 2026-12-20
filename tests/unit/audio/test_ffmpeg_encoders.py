"""Unit tests for ffmpeg libvorbis encoder checks in audio, onboarding, and convert (#310)."""

from __future__ import annotations

from pathlib import Path

import pytest

from nmg_game_dev.audio.errors import AudioError
from nmg_game_dev.audio.ffmpeg import (
    MISSING_ENCODER_REMEDIATION,
    REQUIRED_ENCODERS,
    SubprocessFfmpegRunner,
    check_encoders,
    encode_ogg,
)
from nmg_game_dev.convert.runner import default_preflight, run_convert
from nmg_game_dev.onboard.commands import CommandResult
from nmg_game_dev.onboard.errors import OnboardError
from nmg_game_dev.onboard.godot import find_ffmpeg
from tests.onboard_fakes import FakeRunner, no_godot_tools


def _write_fake_ffmpeg(path: Path, stdout: str, *, exit_code: int = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = f"#!/bin/sh\ncat <<'EOF'\n{stdout}EOF\nexit {exit_code}\n"
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_required_encoders_includes_libvorbis() -> None:
    assert "libvorbis" in REQUIRED_ENCODERS


def test_check_encoders_passes_with_libvorbis_and_ignores_legend(tmp_path: Path) -> None:
    stub = _write_fake_ffmpeg(
        tmp_path / "ffmpeg",
        "Encoders:\n V..... = Video\n A..... = Audio\n ------\n"
        " A..... aac                  AAC\n"
        " A..... libvorbis            Vorbis (codec vorbis)\n",
    )
    check_encoders(SubprocessFfmpegRunner(stub), binary=stub)


def test_check_encoders_rejects_ffmpeg_missing_libvorbis(tmp_path: Path) -> None:
    stub = _write_fake_ffmpeg(
        tmp_path / "ffmpeg",
        "Encoders:\n ------\n A..... aac                  AAC\n",
    )
    with pytest.raises(AudioError) as caught:
        check_encoders(SubprocessFfmpegRunner(stub), binary=stub)
    err = caught.value
    assert err.code == "audio.encoder_missing"
    assert "libvorbis" in err.message
    assert "brew install ffmpeg-full" in err.remediation
    assert "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg" in err.remediation


def test_check_encoders_fails_when_encoders_command_exits_nonzero(tmp_path: Path) -> None:
    class _FailRunner:
        def run(self, _args: object) -> CommandResult:
            return CommandResult(returncode=1, stderr="unknown option -encoders")

    with pytest.raises(AudioError) as caught:
        check_encoders(_FailRunner(), binary=tmp_path / "ffmpeg")
    assert caught.value.code == "audio.encoder_missing"
    assert "unknown option" in caught.value.message


def test_encode_ogg_failure_remediation_names_ffmpeg_full(tmp_path: Path) -> None:
    class _FailEncode:
        def run(self, _args: object) -> CommandResult:
            return CommandResult(returncode=1, stderr="Encoder (codec vorbis) not found")

    with pytest.raises(AudioError) as caught:
        encode_ogg(_FailEncode(), tmp_path / "a.wav", tmp_path / "a.ogg")
    assert caught.value.code == "audio.encode_failed"
    assert "brew install ffmpeg-full" in caught.value.remediation
    assert "FFMPEG_BIN=" in caught.value.remediation


def test_onboard_find_ffmpeg_accepts_rejects_and_skips(tmp_path: Path) -> None:
    good = _write_fake_ffmpeg(tmp_path / "good", " A..... libvorbis Vorbis\n")
    bad = _write_fake_ffmpeg(tmp_path / "bad", " A..... aac AAC\n")

    ok = find_ffmpeg("ffmpeg_binary", {"FFMPEG_BIN": str(good)}, no_godot_tools)
    assert (ok.status, ok.detail) == ("unchanged", f"found at {good}")

    with pytest.raises(OnboardError) as caught:
        find_ffmpeg("ffmpeg_binary", {"FFMPEG_BIN": str(bad)}, no_godot_tools)
    assert caught.value.code == "audio.encoder_missing"
    assert "libvorbis" in caught.value.message
    assert caught.value.remediation == MISSING_ENCODER_REMEDIATION

    skipped = find_ffmpeg("ffmpeg_binary", {}, no_godot_tools, run=FakeRunner())
    assert skipped.status == "skipped"


def test_convert_preflight_checks_libvorbis_only_when_project_has_music(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = _write_fake_ffmpeg(tmp_path / "good", " A..... libvorbis Vorbis\n")
    bad = _write_fake_ffmpeg(tmp_path / "bad", " A..... aac AAC\n")
    monkeypatch.setattr("nmg_game_dev.godot.binary.resolve_godot", lambda: Path("/fake/godot"))
    monkeypatch.setattr(
        "nmg_game_dev.pipeline.blender_proc.resolve_blender", lambda: Path("/fake/blender")
    )

    monkeypatch.setenv("FFMPEG_BIN", str(bad))
    default_preflight(has_music=False)  # No music: no encoder error.
    with pytest.raises(AudioError) as caught:
        default_preflight(has_music=True)
    assert caught.value.code == "audio.encoder_missing"
    assert "libvorbis" in caught.value.message
    assert caught.value.remediation == MISSING_ENCODER_REMEDIATION

    monkeypatch.setenv("FFMPEG_BIN", str(good))
    default_preflight(has_music=True)

    # Missing ffmpeg is preserved (does not fail preflight).
    monkeypatch.delenv("FFMPEG_BIN", raising=False)
    monkeypatch.setenv("PATH", "")
    default_preflight(has_music=True)


def test_run_convert_dry_run_fails_preflight_before_writing_when_music_lacks_libvorbis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = _write_fake_ffmpeg(tmp_path / "bad", " A..... aac AAC\n")
    root = tmp_path / "game_proj"
    music = root / "SourceArt" / "Audio" / "Music"
    music.mkdir(parents=True)
    (root / "Game.uproject").write_text("{}", encoding="utf-8")
    (music / "Theme.wav").write_bytes(b"RIFF")

    monkeypatch.setenv("FFMPEG_BIN", str(bad))
    monkeypatch.setattr("nmg_game_dev.godot.binary.resolve_godot", lambda: Path("/fake/godot"))
    monkeypatch.setattr(
        "nmg_game_dev.pipeline.blender_proc.resolve_blender", lambda: Path("/fake/blender")
    )

    onboard_called = False

    def _onboard(_root: Path) -> None:
        nonlocal onboard_called
        onboard_called = True

    def _git(_argv: object, _env: object = None) -> CommandResult:
        return CommandResult(returncode=0, stdout="")

    with pytest.raises(AudioError) as caught:
        run_convert(root, dry_run=True, git=_git, onboard=_onboard)
    assert caught.value.code == "audio.encoder_missing"
    assert not onboard_called
    assert not (root / ".nmg").exists()
