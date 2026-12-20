"""BDD scenarios for gamepad ui_accept and ui_cancel defaults (#322)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.onboard.godot import INPUT_ACTIONS, ensure_godot_project, render_project

scenarios("gamepad_ui_actions.feature")


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"project": tmp_path / "game" / "project.godot"}


@given("a consumer directory with no game/project.godot")
def _no_project(ctx: dict[str, Any]) -> None:
    assert not ctx["project"].exists()


@when("onboarding creates game/project.godot")
def _create_project(ctx: dict[str, Any]) -> None:
    ctx["step"] = ensure_godot_project("godot_project", ctx["project"], "Game", refresh=False)


@then("ui_accept binds Enter, Kp Enter, Space, and joypad button 0 on any device")
def _assert_accept(ctx: dict[str, Any]) -> None:
    accept = parse_config(ctx["project"].read_text(encoding="utf-8"))[("input", "ui_accept")]
    assert accept == INPUT_ACTIONS[("input", "ui_accept")]
    assert '"keycode":4194309' in accept
    assert '"keycode":4194310' in accept
    assert '"keycode":32' in accept
    assert '"unicode":32' in accept
    assert '"button_index":0' in accept
    assert '"device":-1' in accept


@then("ui_cancel binds Escape and joypad button 1 on any device")
def _assert_cancel(ctx: dict[str, Any]) -> None:
    cancel = parse_config(ctx["project"].read_text(encoding="utf-8"))[("input", "ui_cancel")]
    assert cancel == INPUT_ACTIONS[("input", "ui_cancel")]
    assert '"keycode":4194305' in cancel
    assert '"button_index":1' in cancel
    assert '"device":-1' in cancel


@given("an existing game/project.godot with no [input] section")
def _existing_no_input(ctx: dict[str, Any]) -> None:
    ctx["project"].parent.mkdir(parents=True, exist_ok=True)
    base = render_project("Game")
    without = base.split("[input]\n")[0] + "[rendering]\n" + base.split("[rendering]\n")[1]
    ctx["before"] = without
    ctx["project"].write_text(without, encoding="utf-8")


@when("onboarding updates game/project.godot without refresh")
def _update_no_refresh(ctx: dict[str, Any]) -> None:
    ctx["step"] = ensure_godot_project("godot_project", ctx["project"], "Game", refresh=False)


@then("both ui_accept and ui_cancel are added and the step reports refreshed")
def _assert_both_added(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "refreshed"
    assert "[input] ui_accept" in ctx["step"].detail
    assert "[input] ui_cancel" in ctx["step"].detail
    text = ctx["project"].read_text(encoding="utf-8")
    assert text.startswith(ctx["before"])
    cfg = parse_config(text)
    assert cfg[("input", "ui_accept")] == INPUT_ACTIONS[("input", "ui_accept")]
    assert cfg[("input", "ui_cancel")] == INPUT_ACTIONS[("input", "ui_cancel")]


@given("an existing game/project.godot with a custom multi-line ui_accept block")
def _existing_custom_accept(ctx: dict[str, Any]) -> None:
    ctx["project"].parent.mkdir(parents=True, exist_ok=True)
    base = render_project("Game")
    without = base.split("[input]\n")[0] + "[rendering]\n" + base.split("[rendering]\n")[1]
    block = (
        "ui_accept={\n"
        '"deadzone": 0.3,\n'
        '"events": [Object(InputEventJoypadButton,"device":0,"button_index":2)]\n'
        "}\n"
    )
    ctx["custom_block"] = block
    ctx["project"].write_text(f"{without}\n[input]\n\n{block}", encoding="utf-8")


@when("onboarding updates game/project.godot with refresh")
def _update_with_refresh(ctx: dict[str, Any]) -> None:
    ctx["step"] = ensure_godot_project("godot_project", ctx["project"], "Game", refresh=True)


@then("ui_accept is kept untouched and ui_cancel is appended after the block")
def _assert_custom_kept(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "refreshed"
    assert "[input] ui_cancel" in ctx["step"].detail
    assert "ui_accept" not in ctx["step"].detail
    text = ctx["project"].read_text(encoding="utf-8")
    assert ctx["custom_block"] in text
    assert text.index("}\n") < text.index("ui_cancel=")


@given("a newly onboarded game/project.godot")
def _newly_onboarded(ctx: dict[str, Any]) -> None:
    ensure_godot_project("godot_project", ctx["project"], "Game", refresh=False)
    ctx["before"] = ctx["project"].read_text(encoding="utf-8")


@then("the step reports unchanged and the file bytes are identical")
def _assert_unchanged(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "unchanged"
    assert ctx["project"].read_text(encoding="utf-8") == ctx["before"]
