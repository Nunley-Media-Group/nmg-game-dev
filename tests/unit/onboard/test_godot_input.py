"""Unit tests for onboarded [input] ui_accept and ui_cancel gamepad defaults (#322)."""

from __future__ import annotations

from pathlib import Path

from nmg_game_dev.godot.project import ensure_keys, parse_config
from nmg_game_dev.onboard.godot import (
    DRIFT_CHECKED,
    INPUT_ACTIONS,
    ensure_godot_project,
    render_project,
)


def test_new_project_defines_ui_accept_and_ui_cancel_with_gamepad_buttons(tmp_path: Path) -> None:
    project = tmp_path / "game" / "project.godot"
    step = ensure_godot_project("godot_project", project, "ControllerTest", refresh=False)

    assert step.status == "installed"
    assert ("input", "ui_accept") not in DRIFT_CHECKED
    assert ("input", "ui_cancel") not in DRIFT_CHECKED

    config = parse_config(project.read_text(encoding="utf-8"))
    accept = config[("input", "ui_accept")]
    cancel = config[("input", "ui_cancel")]
    assert accept == INPUT_ACTIONS[("input", "ui_accept")]
    assert cancel == INPUT_ACTIONS[("input", "ui_cancel")]
    for code in ("4194309", "4194310", "32"):
        assert f'"keycode":{code}' in accept
    assert '"unicode":32' in accept
    assert '"button_index":0' in accept
    assert '"device":-1' in accept
    assert '"keycode":4194305' in cancel
    assert '"button_index":1' in cancel
    assert '"device":-1' in cancel


def test_existing_project_missing_both_actions_adds_them_and_reports_refreshed(
    tmp_path: Path,
) -> None:
    project = tmp_path / "game" / "project.godot"
    project.parent.mkdir(parents=True)
    base = render_project("Existing")
    # Strip the [input] section to simulate a pre-#322 onboarded project.
    without_input = base.split("[input]\n")[0] + "[rendering]\n" + base.split("[rendering]\n")[1]
    project.write_text(without_input, encoding="utf-8")

    step = ensure_godot_project("godot_project", project, "Existing", refresh=False)
    assert step.status == "refreshed"
    assert "[input] ui_accept" in step.detail
    assert "[input] ui_cancel" in step.detail

    text = project.read_text(encoding="utf-8")
    assert text.startswith(without_input)
    config = parse_config(text)
    assert config[("input", "ui_accept")] == INPUT_ACTIONS[("input", "ui_accept")]
    assert config[("input", "ui_cancel")] == INPUT_ACTIONS[("input", "ui_cancel")]


def test_consumer_defined_action_is_left_alone_and_missing_one_is_added_after_multiline_block(
    tmp_path: Path,
) -> None:
    project = tmp_path / "game" / "project.godot"
    project.parent.mkdir(parents=True)
    base = render_project("Custom")
    without_input = base.split("[input]\n")[0] + "[rendering]\n" + base.split("[rendering]\n")[1]
    multiline_accept = (
        "ui_accept={\n"
        '"deadzone": 0.25,\n'
        '"events": [Object(InputEventJoypadButton,"device":0,"button_index":2)]\n'
        "}\n"
    )
    original = f"{without_input}\n[input]\n\n{multiline_accept}"
    project.write_text(original, encoding="utf-8")

    step = ensure_godot_project("godot_project", project, "Custom", refresh=True)
    assert step.status == "refreshed"
    assert "[input] ui_cancel" in step.detail
    assert "ui_accept" not in step.detail

    text = project.read_text(encoding="utf-8")
    # Consumer's multi-line ui_accept block must remain intact, with ui_cancel appended AFTER `}`.
    assert multiline_accept in text
    assert text.index("}\n") < text.index("ui_cancel=")
    assert parse_config(text)[("input", "ui_cancel")] == INPUT_ACTIONS[("input", "ui_cancel")]

    # Re-running with or without --refresh leaves the file byte-identical and unchanged.
    for refresh in (False, True):
        again = ensure_godot_project("godot_project", project, "Custom", refresh=refresh)
        assert again.status == "unchanged"
        assert project.read_text(encoding="utf-8") == text


def test_second_run_on_new_project_is_unchanged_and_byte_identical(tmp_path: Path) -> None:
    project = tmp_path / "game" / "project.godot"
    ensure_godot_project("godot_project", project, "Idempotent", refresh=False)
    before = project.read_text(encoding="utf-8")

    second = ensure_godot_project("godot_project", project, "Idempotent", refresh=False)
    assert second.status == "unchanged"
    assert project.read_text(encoding="utf-8") == before


def test_ensure_keys_inserts_after_multiline_block_with_braces_in_strings() -> None:
    text = (
        "[input]\n\n"
        "ui_accept={\n"
        '"note": "literal } inside string",\n'
        '"events": [\n'
        'Object(InputEventKey,"keycode":32)\n'
        "]\n"
        "}\n"
    )
    updated, added, drifted = ensure_keys(
        text, {("input", "ui_accept"): "ignored", ("input", "ui_cancel"): "{}"}
    )
    assert added == [("input", "ui_cancel")]
    assert drifted == [("input", "ui_accept")]
    assert updated.endswith("}\nui_cancel={}\n")
