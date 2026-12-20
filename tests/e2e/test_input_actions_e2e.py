"""Headless Godot verification for onboarded ui_accept and ui_cancel input bindings (#322)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from nmg_game_dev.godot.binary import resolve_godot
from nmg_game_dev.onboard.godot import ensure_godot_project

_CHECK_SCRIPT = """extends SceneTree
func _init() -> void:
\tvar accept := InputMap.action_get_events("ui_accept")
\tvar cancel := InputMap.action_get_events("ui_cancel")
\tvar accept_keys: Array[int] = []
\tvar accept_joy: Array[int] = []
\tfor ev in accept:
\t\tif ev.device != -1:
\t\t\tprinterr("ERROR: ui_accept event device != -1: ", ev.device)
\t\t\tquit(2)
\t\t\treturn
\t\tif ev is InputEventKey:
\t\t\taccept_keys.append(ev.keycode)
\t\telif ev is InputEventJoypadButton:
\t\t\taccept_joy.append(ev.button_index)
\tvar cancel_keys: Array[int] = []
\tvar cancel_joy: Array[int] = []
\tfor ev in cancel:
\t\tif ev.device != -1:
\t\t\tprinterr("ERROR: ui_cancel event device != -1: ", ev.device)
\t\t\tquit(3)
\t\t\treturn
\t\tif ev is InputEventKey:
\t\t\tcancel_keys.append(ev.keycode)
\t\telif ev is InputEventJoypadButton:
\t\t\tcancel_joy.append(ev.button_index)
\taccept_keys.sort()
\tvar want_accept := [KEY_SPACE, KEY_ENTER, KEY_KP_ENTER]
\twant_accept.sort()
\tif accept_keys != want_accept or accept_joy != [JOY_BUTTON_A]:
\t\tprinterr("ERROR: bad ui_accept: ", accept_keys, " joy=", accept_joy)
\t\tquit(4)
\t\treturn
\tif cancel_keys != [KEY_ESCAPE] or cancel_joy != [JOY_BUTTON_B]:
\t\tprinterr("ERROR: bad ui_cancel: ", cancel_keys, " joy=", cancel_joy)
\t\tquit(5)
\t\treturn
\tvar jb0 := InputEventJoypadButton.new()
\tjb0.device = 0
\tjb0.button_index = JOY_BUTTON_A
\tjb0.pressed = true
\tvar jb1 := InputEventJoypadButton.new()
\tjb1.device = 1
\tjb1.button_index = JOY_BUTTON_B
\tjb1.pressed = true
\tvar k_enter := InputEventKey.new()
\tk_enter.keycode = KEY_ENTER
\tk_enter.pressed = true
\tvar k_kp := InputEventKey.new()
\tk_kp.keycode = KEY_KP_ENTER
\tk_kp.pressed = true
\tvar k_space := InputEventKey.new()
\tk_space.keycode = KEY_SPACE
\tk_space.unicode = 32
\tk_space.pressed = true
\tvar k_esc := InputEventKey.new()
\tk_esc.keycode = KEY_ESCAPE
\tk_esc.pressed = true
\tif not InputMap.event_is_action(jb0, "ui_accept"):
\t\tprinterr("ERROR: joy0 A did not match ui_accept")
\t\tquit(6)
\t\treturn
\tif not InputMap.event_is_action(jb1, "ui_cancel"):
\t\tprinterr("ERROR: joy1 B did not match ui_cancel")
\t\tquit(7)
\t\treturn
\tif not (
\t\tInputMap.event_is_action(k_enter, "ui_accept")
\t\tand InputMap.event_is_action(k_kp, "ui_accept")
\t\tand InputMap.event_is_action(k_space, "ui_accept")
\t\tand InputMap.event_is_action(k_esc, "ui_cancel")
\t):
\t\tprinterr("ERROR: keyboard default did not match")
\t\tquit(8)
\t\treturn
\tProjectSettings.save_custom(ProjectSettings.globalize_path("res://resaved.godot"))
\tprint("INPUT_ACTIONS_OK")
\tquit(0)
"""


def test_real_godot_loads_onboarded_ui_accept_and_ui_cancel_and_survives_resave(
    tmp_path: Path,
) -> None:
    godot = resolve_godot(os.environ, shutil.which)
    repo_root = Path(__file__).resolve().parents[2]
    game = tmp_path / "game"
    project = game / "project.godot"
    ensure_godot_project("godot_project", project, "InputCheck", refresh=False)
    addon_src = repo_root / "plugins" / "nmg-game-dev-godot-addon" / "addons" / "nmg_game_dev"
    shutil.copytree(
        addon_src,
        game / "addons" / "nmg_game_dev",
        ignore=shutil.ignore_patterns("tests"),
    )
    script = game / "check_input.gd"
    script.write_text(_CHECK_SCRIPT, encoding="utf-8")

    completed = subprocess.run(
        [str(godot), "--headless", "--path", str(game), "--script", "check_input.gd"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert completed.returncode == 0, f"stdout={completed.stdout}\nstderr={completed.stderr}"
    assert "INPUT_ACTIONS_OK" in completed.stdout
    assert "ERROR:" not in completed.stderr
    assert "WARNING:" not in completed.stderr

    # Resaved multi-line Godot [input] blocks must survive onboarding with zero input changes.
    from nmg_game_dev.godot.project import ensure_keys
    from nmg_game_dev.onboard.godot import INPUT_ACTIONS

    resaved = game / "resaved.godot"
    resaved_before = resaved.read_text(encoding="utf-8")
    assert "ui_accept={\n" in resaved_before
    assert "ui_cancel={\n" in resaved_before
    updated, added, _drifted = ensure_keys(resaved_before, INPUT_ACTIONS)
    assert added == []
    assert updated == resaved_before
    step = ensure_godot_project("godot_project", resaved, "InputCheck", refresh=False)
    assert "ui_accept" not in step.detail and "ui_cancel" not in step.detail
