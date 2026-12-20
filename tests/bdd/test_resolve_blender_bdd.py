"""BDD tests for Blender resolution fallback across env, settings, default, and PATH (#319)."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.pipeline import blender_proc
from nmg_game_dev.pipeline.errors import PipelineError

FEATURE = "resolve_blender.feature"


def _make_exec(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _write_settings(project: Path, payload: object) -> Path:
    path = project / ".claude" / "settings.local.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.delenv("BLENDER_BIN", raising=False)
    monkeypatch.delenv("BLENDER_APP", raising=False)
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr(blender_proc, "DEFAULT_BLENDER_APP", tmp_path / "Missing.app")
    monkeypatch.setattr("shutil.which", lambda _name: None)
    return {"tmp": tmp_path, "project": project}


@scenario(FEATURE, "Resolve Blender from settings.local.json when env vars are unset (AC1)")
def test_ac1_settings_local() -> None:
    pass


@scenario(FEATURE, "Exported environment variables beat settings.local.json (AC2)")
def test_ac2_env_priority() -> None:
    pass


@scenario(FEATURE, "Fall back to PATH after /Applications/Blender.app (AC3)")
def test_ac3_path_fallback() -> None:
    pass


@scenario(FEATURE, "Not-found error lists every tried location and remediation (AC4)")
def test_ac4_not_found_error() -> None:
    pass


@scenario(FEATURE, "Malformed settings.local.json is skipped without crashing (AC5)")
def test_ac5_malformed_settings() -> None:
    pass


@given("BLENDER_BIN and BLENDER_APP are unset in the environment")
def given_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BLENDER_BIN", raising=False)
    monkeypatch.delenv("BLENDER_APP", raising=False)


@given("the project's .claude/settings.local.json sets BLENDER_APP to a custom install")
def given_settings_app(ctx: dict[str, Any]) -> None:
    bundle = ctx["tmp"] / "Custom.app"
    ctx["custom_bin"] = _make_exec(bundle / "Contents" / "MacOS" / "Blender")
    ctx["settings"] = _write_settings(ctx["project"], {"env": {"BLENDER_APP": str(bundle)}})


@given("BLENDER_APP is exported in the environment pointing to an installed Blender")
def given_env_app(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    bundle = ctx["tmp"] / "Env.app"
    ctx["env_bin"] = _make_exec(bundle / "Contents" / "MacOS" / "Blender")
    monkeypatch.setenv("BLENDER_APP", str(bundle))


@given("the project's .claude/settings.local.json sets BLENDER_BIN to a different Blender")
def given_settings_bin(ctx: dict[str, Any]) -> None:
    other = _make_exec(ctx["tmp"] / "other" / "blender")
    _write_settings(ctx["project"], {"env": {"BLENDER_BIN": str(other)}})


@given("no Blender location is set in the environment or settings.local.json")
def given_no_location(ctx: dict[str, Any]) -> None:
    ctx["settings"] = ctx["project"] / ".claude" / "settings.local.json"


@given("/Applications/Blender.app is missing while blender is on PATH")
def given_path_blender(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    path_bin = _make_exec(ctx["tmp"] / "path" / "blender")
    ctx["path_bin"] = path_bin
    monkeypatch.setattr("shutil.which", lambda name: str(path_bin) if name == "blender" else None)


@given("no Blender executable exists in env, settings.local.json, default bundle, or PATH")
def given_no_blender_anywhere(ctx: dict[str, Any]) -> None:
    ctx["settings"] = ctx["project"] / ".claude" / "settings.local.json"


@given("the project's .claude/settings.local.json contains invalid JSON")
def given_invalid_settings(ctx: dict[str, Any]) -> None:
    ctx["settings"] = _write_settings(ctx["project"], "{broken json")


@given("blender is available on PATH")
def given_blender_on_path(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    path_bin = _make_exec(ctx["tmp"] / "path" / "blender")
    ctx["path_bin"] = path_bin
    monkeypatch.setattr("shutil.which", lambda name: str(path_bin) if name == "blender" else None)


@when("finalize resolves Blender")
def when_resolve(ctx: dict[str, Any]) -> None:
    try:
        ctx["resolved"] = blender_proc.resolve_blender()
    except PipelineError as error:
        ctx["error"] = error


@then("it returns the custom Blender executable")
def then_custom(ctx: dict[str, Any]) -> None:
    assert ctx["resolved"] == ctx["custom_bin"]


@then("it returns the Blender from the exported environment variable")
def then_env(ctx: dict[str, Any]) -> None:
    assert ctx["resolved"] == ctx["env_bin"]


@then("it returns the blender executable from PATH")
def then_path(ctx: dict[str, Any]) -> None:
    assert ctx["resolved"] == ctx["path_bin"]


@then("it fails with finalize.blender_not_found listing the settings file and all sources")
def then_not_found_message(ctx: dict[str, Any]) -> None:
    error: PipelineError = ctx["error"]
    assert error.code == "finalize.blender_not_found"
    assert str(ctx["settings"]) in error.message
    assert "blender on PATH" in error.message


@then("the remediation names BLENDER_BIN, BLENDER_APP, and .claude/settings.local.json")
def then_remediation(ctx: dict[str, Any]) -> None:
    remediation = ctx["error"].remediation
    assert "BLENDER_BIN" in remediation
    assert "BLENDER_APP" in remediation
    assert ".claude/settings.local.json" in remediation


@then("it skips the settings file and returns the blender executable from PATH")
def then_skips_and_returns_path(ctx: dict[str, Any]) -> None:
    assert "error" not in ctx
    assert ctx["resolved"] == ctx["path_bin"]
