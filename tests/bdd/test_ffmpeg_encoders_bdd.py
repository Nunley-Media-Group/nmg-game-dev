"""BDD acceptance tests for ffmpeg libvorbis encoder checks (#310)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from nmg_game_dev.audio.errors import AudioError
from nmg_game_dev.convert.runner import default_preflight, run_convert
from nmg_game_dev.onboard.commands import CommandResult
from nmg_game_dev.onboard.errors import OnboardError
from nmg_game_dev.onboard.godot import find_ffmpeg
from tests.onboard_fakes import no_godot_tools

scenarios("ffmpeg_encoders.feature")


def _fake_ffmpeg(path: Path, output: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{output}EOF\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"tmp_path": tmp_path}


@given("a faked ffmpeg binary whose -encoders output omits libvorbis")
def _bad_ffmpeg(ctx: dict[str, Any]) -> None:
    ctx["ffmpeg"] = _fake_ffmpeg(ctx["tmp_path"] / "bad-ffmpeg", " A..... aac AAC\n")


@given("a faked ffmpeg binary whose -encoders output lists libvorbis")
def _good_ffmpeg(ctx: dict[str, Any]) -> None:
    ctx["ffmpeg"] = _fake_ffmpeg(ctx["tmp_path"] / "good-ffmpeg", " A..... libvorbis Vorbis\n")


@given("no ffmpeg binary on FFMPEG_BIN or PATH")
def _no_ffmpeg(ctx: dict[str, Any]) -> None:
    ctx["ffmpeg"] = None


@when("onboarding runs the ffmpeg_binary step")
def _run_find_ffmpeg(ctx: dict[str, Any]) -> None:
    env = {"FFMPEG_BIN": str(ctx["ffmpeg"])} if ctx["ffmpeg"] is not None else {}
    try:
        ctx["step"] = find_ffmpeg("ffmpeg_binary", env, no_godot_tools)
    except OnboardError as error:
        ctx["error"] = error


@then("it fails with audio.encoder_missing naming libvorbis and ffmpeg-full remediation")
def _assert_onboard_missing_encoder(ctx: dict[str, Any]) -> None:
    err: OnboardError = ctx["error"]
    assert err.code == "audio.encoder_missing"
    assert "libvorbis" in err.message
    assert "brew install ffmpeg-full" in err.remediation
    assert "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg" in err.remediation


@then("it reports unchanged found at the ffmpeg path")
def _assert_onboard_ok(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "unchanged"
    assert ctx["step"].detail == f"found at {ctx['ffmpeg']}"


@then("it reports skipped with the install remediation")
def _assert_onboard_skipped(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "skipped"
    assert "Install ffmpeg" in (ctx["step"].remediation or "")


@given("a project with a music track")
def _project_with_music(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    root = ctx["tmp_path"] / "proj"
    music = root / "SourceArt" / "Audio" / "Music"
    music.mkdir(parents=True)
    (root / "Game.uproject").write_text("{}", encoding="utf-8")
    (music / "Theme.wav").write_bytes(b"RIFF")
    ctx["root"] = root
    monkeypatch.setattr("nmg_game_dev.godot.binary.resolve_godot", lambda: Path("/fake/godot"))
    monkeypatch.setattr(
        "nmg_game_dev.pipeline.blender_proc.resolve_blender", lambda: Path("/fake/blender")
    )


def _clean_git(_argv: object, _env: object = None) -> CommandResult:
    return CommandResult(returncode=0, stdout="")


@when("convert preflight runs with an ffmpeg lacking libvorbis")
def _convert_bad(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    bad = _fake_ffmpeg(ctx["tmp_path"] / "c-bad", " A..... aac AAC\n")
    monkeypatch.setenv("FFMPEG_BIN", str(bad))
    try:
        run_convert(ctx["root"], dry_run=True, git=_clean_git)
    except AudioError as error:
        ctx["convert_error"] = error


@then("it fails with audio.encoder_missing before any write")
def _assert_convert_failed(ctx: dict[str, Any]) -> None:
    assert ctx["convert_error"].code == "audio.encoder_missing"
    assert "brew install ffmpeg-full" in ctx["convert_error"].remediation
    assert not (ctx["root"] / ".nmg").exists()


@when("convert preflight runs with an ffmpeg listing libvorbis")
def _convert_good(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    good = _fake_ffmpeg(ctx["tmp_path"] / "c-good", " A..... libvorbis Vorbis\n")
    monkeypatch.setenv("FFMPEG_BIN", str(good))
    ctx["convert_res"] = run_convert(ctx["root"], dry_run=True, git=_clean_git)


@then("preflight succeeds")
def _assert_convert_ok(ctx: dict[str, Any]) -> None:
    assert ctx["convert_res"].exit_code == 0


@then("convert preflight does not raise audio.encoder_missing")
def _assert_convert_missing_ffmpeg_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FFMPEG_BIN", raising=False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr("nmg_game_dev.godot.binary.resolve_godot", lambda: Path("/fake/godot"))
    monkeypatch.setattr(
        "nmg_game_dev.pipeline.blender_proc.resolve_blender", lambda: Path("/fake/blender")
    )
    default_preflight(has_music=True)
