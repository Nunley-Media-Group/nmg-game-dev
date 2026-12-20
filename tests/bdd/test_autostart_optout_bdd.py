"""BDD scenarios for the durable Blender autostart SessionStart hook opt-out (#309)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from nmg_game_dev.onboard import OnboardError, run_onboard
from tests.onboard_fakes import (
    APPLE_SILICON,
    FakeRunner,
    all_tools_present,
    gib_free,
    make_consumer,
    make_framework,
)

scenarios("autostart_optout.feature")

BLENDER_CMD = 'bash "$CLAUDE_PROJECT_DIR/scripts/start-blender-mcp.sh"'
CUSTOM_CMD = 'bash "$CLAUDE_PROJECT_DIR/scripts/custom-start.sh"'


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    framework = make_framework(tmp_path / "framework")
    (framework / "docs" / "design-contract.md").write_text("# Design\n", encoding="utf-8")
    consumer = make_consumer(tmp_path / "consumer")
    models = tmp_path / "models"
    models.mkdir()
    env = {"BLENDER_EXTENSIONS_DIR": str(tmp_path / "ext")}
    return {"framework": framework, "consumer": consumer, "models": models, "env": env}


def _run(
    ctx: dict[str, Any], *, autostart_hooks: bool | None = None, refresh: bool = False
) -> list[Any]:
    return run_onboard(
        ctx["consumer"],
        framework=ctx["framework"],
        models_dir=ctx["models"],
        autostart_hooks=autostart_hooks,
        refresh=refresh,
        env=ctx["env"],
        run=FakeRunner(),
        which=all_tools_present,
        host=APPLE_SILICON,
        free_bytes=gib_free,
    )


@given("a consumer project with the autostart opt-out saved and no Blender hook")
def _opted_out_consumer(ctx: dict[str, Any]) -> None:
    (ctx["consumer"] / "nmg-onboard.json").write_text(
        json.dumps({"autostart_hooks": False}) + "\n", encoding="utf-8"
    )
    settings_path = ctx["consumer"] / ".claude" / "settings.json"
    ctx["before"] = settings_path.read_text(encoding="utf-8") if settings_path.exists() else None


@when("onboarding runs again without refresh and with refresh")
def _run_twice(ctx: dict[str, Any]) -> None:
    ctx["first"] = _run(ctx, refresh=False)
    ctx["second"] = _run(ctx, refresh=True)


@then("settings_hooks is skipped with an opt-out detail and settings.json stays absent")
def _assert_kept_off(ctx: dict[str, Any]) -> None:
    for results in (ctx["first"], ctx["second"]):
        step = next(r for r in results if r.name == "settings_hooks")
        assert step.status == "skipped"
        assert "opt-out" in step.detail
    settings_path = ctx["consumer"] / ".claude" / "settings.json"
    after = settings_path.read_text(encoding="utf-8") if settings_path.exists() else None
    assert after == ctx["before"]
    assert "start-blender-mcp.sh" not in (after or "")
    assert not (ctx["consumer"] / ".agents" / "hooks.json").exists()


@given("an onboarded consumer project that has both the Blender hook and a custom hook")
def _consumer_with_both_hooks(ctx: dict[str, Any]) -> None:
    _run(ctx)
    settings_path = ctx["consumer"] / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    data["hooks"]["SessionStart"].append(
        {"matcher": "startup", "hooks": [{"type": "command", "command": CUSTOM_CMD}]}
    )
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@when("onboarding runs with the autostart opt-out flag")
def _run_opt_out(ctx: dict[str, Any]) -> None:
    ctx["results"] = _run(ctx, autostart_hooks=False)


@then(
    "nmg-onboard.json disables autostart_hooks, only the framework hook is removed, "
    "and settings_hooks is refreshed"
)
def _assert_removed(ctx: dict[str, Any]) -> None:
    cfg = json.loads((ctx["consumer"] / "nmg-onboard.json").read_text(encoding="utf-8"))
    assert cfg == {"autostart_hooks": False}
    step = next(r for r in ctx["results"] if r.name == "settings_hooks")
    assert step.status == "refreshed"
    data = json.loads((ctx["consumer"] / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == [CUSTOM_CMD]
    assert (
        json.loads((ctx["consumer"] / ".agents" / "hooks.json").read_text(encoding="utf-8")) == {}
    )


@given("a consumer project with the autostart opt-out saved")
def _saved_opt_out(ctx: dict[str, Any]) -> None:
    (ctx["consumer"] / "nmg-onboard.json").write_text(
        json.dumps({"autostart_hooks": False}) + "\n", encoding="utf-8"
    )


@when("onboarding runs with the autostart opt-in flag")
def _run_opt_in(ctx: dict[str, Any]) -> None:
    ctx["results"] = _run(ctx, autostart_hooks=True)


@then("nmg-onboard.json no longer disables autostart_hooks and the Blender hook is merged back")
def _assert_restored(ctx: dict[str, Any]) -> None:
    assert not (ctx["consumer"] / "nmg-onboard.json").exists()
    data = json.loads((ctx["consumer"] / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == [BLENDER_CMD]


@given("a consumer project with a malformed nmg-onboard.json and an existing settings.json")
def _malformed_config(ctx: dict[str, Any]) -> None:
    settings_path = ctx["consumer"] / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    ctx["before"] = '{"model": "opus"}\n'
    settings_path.write_text(ctx["before"], encoding="utf-8")
    (ctx["consumer"] / "nmg-onboard.json").write_text(
        '{"autostart_hooks": "no"}\n', encoding="utf-8"
    )


@when("onboarding runs")
def _run_expect_error(ctx: dict[str, Any]) -> None:
    try:
        _run(ctx)
    except OnboardError as error:
        ctx["error"] = error


@then("onboarding fails with onboard.config_invalid and settings.json is unchanged")
def _assert_error_and_unchanged(ctx: dict[str, Any]) -> None:
    error = ctx["error"]
    assert error.code == "onboard.config_invalid"
    assert "autostart_hooks" in error.remediation
    assert (ctx["consumer"] / ".claude" / "settings.json").read_text(encoding="utf-8") == ctx[
        "before"
    ]
