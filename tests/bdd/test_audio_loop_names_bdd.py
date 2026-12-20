"""BDD tests for loop-named sound resolution in import_audio and convert (#312)."""

from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.audio import import_audio
from nmg_game_dev.audio import settings as sound_settings
from nmg_game_dev.convert.plan import discover
from nmg_game_dev.godot.project import parse_config
from tests.unit.audio.conftest import fake_godot

FEATURE = "audio_loop_names.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _write_tone(path: Path) -> Path:
    rate = 22050
    frames = int(rate * 0.25)
    samples = [int(16000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(frames)]
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(struct.pack(f"<{frames}h", *samples))
    return path


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    root = tmp_path / "project"
    (root / "game").mkdir(parents=True)
    (root / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    tone = _write_tone(tmp_path / "tone.wav")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    return {"root": root, "tone": tone, "godot": fake_godot()}


@scenario(FEATURE, "EngineLoop SFX imports looping by default (AC1)")
def test_ac1_engine_loop_default() -> None:
    pass


@scenario(FEATURE, "Suffix matching is case-insensitive and suffix-only (AC2)")
def test_ac2_suffix_matching() -> None:
    pass


@scenario(FEATURE, "Explicit loop=false and stored loop=false override the name (AC3)")
def test_ac3_explicit_and_stored_override() -> None:
    pass


@scenario(
    FEATURE,
    "Convert derives loop per sound from audio.json, name suffix, and folder default (AC4)",
)
def test_ac4_convert_derives_loop() -> None:
    pass


@scenario(FEATURE, "generate-audio skill instructs naming and flagging loop sounds (AC6)")
def test_ac6_skill_instructions() -> None:
    pass


@given("a Godot project with no audio.json entry for EngineLoop")
def given_no_entry(ctx: dict[str, Any]) -> None:
    assert not (ctx["root"] / "SourceArt" / "Audio" / "audio.json").exists()


@given("names FireLoop, crowd_loop, SIRENLOOP, Loophole, and LoopStart")
def given_names(ctx: dict[str, Any]) -> None:
    ctx["names"] = ["FireLoop", "crowd_loop", "SIRENLOOP", "Loophole", "LoopStart"]


@given("a Godot project with a tone WAV")
def given_tone_wav(ctx: dict[str, Any]) -> None:
    assert ctx["tone"].is_file()


@given("SourceArt/Audio has SFX EngineLoop.wav, Click.wav, and Music Theme.wav")
def given_source_audio(ctx: dict[str, Any]) -> None:
    root: Path = ctx["root"]
    for rel in (
        "SourceArt/Audio/SFX/EngineLoop.wav",
        "SourceArt/Audio/SFX/Click.wav",
        "SourceArt/Audio/Music/Theme.wav",
    ):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"RIFFstub")


@given("skills/generate-audio/SKILL.md")
def given_skill(ctx: dict[str, Any]) -> None:
    ctx["skill"] = (REPO_ROOT / "skills" / "generate-audio" / "SKILL.md").read_text(
        encoding="utf-8"
    )


@when("EngineLoop is imported as sfx with no loop argument")
def when_import_engine_loop(ctx: dict[str, Any]) -> None:
    ctx["result"] = import_audio(
        ctx["tone"], "EngineLoop", "sfx", project_root=ctx["root"], godot=ctx["godot"]
    )


@when("loop resolution checks each name with no explicit flag or stored entry")
def when_check_names(ctx: dict[str, Any]) -> None:
    ctx["resolved"] = {
        name: sound_settings.resolve_loop(ctx["root"], name, "sfx", None) for name in ctx["names"]
    }


@when("EngineLoop is imported with loop false and then re-imported with no loop argument")
def when_override_and_reimport(ctx: dict[str, Any]) -> None:
    first = import_audio(
        ctx["tone"], "EngineLoop", "sfx", False, project_root=ctx["root"], godot=ctx["godot"]
    )
    second = import_audio(
        ctx["tone"], "EngineLoop", "sfx", None, project_root=ctx["root"], godot=ctx["godot"]
    )
    ctx["pair"] = (first, second)


@when("convert resolves the audio plan")
def when_discover_audio(ctx: dict[str, Any]) -> None:
    ctx["audio"] = {item.name: item.loop for item in discover(ctx["root"]).audio}


@when("a reader checks the import step")
def when_check_skill(ctx: dict[str, Any]) -> None:
    assert "## Flow" in ctx["skill"]


@then("EngineLoop imports with edit/loop_mode=2, looping true, and audio.json stores loop true")
def then_engine_loop_looping(ctx: dict[str, Any]) -> None:
    result = ctx["result"]
    assert result["looping"] is True
    assert result["finish"]["loop_crossfade_ms"] > 0
    imp = ctx["root"] / "game" / "assets" / "Audio" / "EngineLoop.wav.import"
    config = parse_config(imp.read_text(encoding="utf-8"))
    assert config[("params", "edit/loop_mode")] == "2"
    stored = json.loads((ctx["root"] / "SourceArt" / "Audio" / "audio.json").read_text())
    assert stored["sounds"]["EngineLoop"]["loop"] is True


@then("FireLoop, crowd_loop, and SIRENLOOP loop while Loophole and LoopStart do not")
def then_suffix_results(ctx: dict[str, Any]) -> None:
    assert ctx["resolved"] == {
        "FireLoop": True,
        "crowd_loop": True,
        "SIRENLOOP": True,
        "Loophole": False,
        "LoopStart": False,
    }


@then("both imports leave looping false")
def then_both_false(ctx: dict[str, Any]) -> None:
    first, second = ctx["pair"]
    assert first["looping"] is False
    assert second["looping"] is False


@then("EngineLoop loops, Click does not loop, and Theme loops")
def then_convert_audio_flags(ctx: dict[str, Any]) -> None:
    assert ctx["audio"] == {"EngineLoop": True, "Click": False, "Theme": True}


@then("it instructs passing loop true for briefs or names ending in Loop")
def then_skill_mentions_loop(ctx: dict[str, Any]) -> None:
    skill: str = ctx["skill"]
    assert "loop: true" in skill
    assert "name ending in `Loop`" in skill
