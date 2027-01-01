"""Unit tests for the #130/#392 PreToolUse dual-harness skill gate.

The hook is a stdlib script under ``hooks/`` rather than a package, so it is loaded by path. The
end-to-end subprocess runs are in ``tests/bdd/test_model_asset_routing_bdd.py``.
"""

from __future__ import annotations

import importlib.util
import json
import re
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.ship_fakes import REPO_ROOT

HOOK_PATH = REPO_ROOT / "hooks" / "model_asset_reminder.py"
HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"
STATE_ENV = "NMG_GAME_DEV_HOOK_STATE_DIR"


def _load_hook() -> ModuleType:
    spec = importlib.util.spec_from_file_location("model_asset_reminder", HOOK_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = _load_hook()


def _hooks_config() -> Any:
    return json.loads(HOOKS_JSON.read_text(encoding="utf-8"))


def _pretooluse_entries() -> list[Any]:
    entries: list[Any] = _hooks_config()["hooks"]["PreToolUse"]
    return entries


def _blender_entry() -> dict[str, Any]:
    """Return the PreToolUse entry that runs model_asset_reminder.py."""
    (entry,) = [
        candidate
        for candidate in _pretooluse_entries()
        if any("model_asset_reminder.py" in h["command"] for h in candidate["hooks"])
    ]
    blender: dict[str, Any] = entry
    return blender


def _matcher() -> re.Pattern[str]:
    return re.compile(_blender_entry()["matcher"])


@pytest.mark.parametrize(
    "tool_name",
    [
        "mcp__blender__execute_blender_code",
        "mcp__plugin_nmg-game-dev_blender__execute_blender_code",
        "Bash",
        "Edit",
        "Write",
        "MultiEdit",
        "Read",
        "Skill",
    ],
)
def test_matcher_covers_blender_shell_edit_and_skill_loading_tools(tool_name: str) -> None:
    assert _matcher().search(tool_name) is not None


@pytest.mark.parametrize(
    "tool_name",
    [
        "mcp__blender__get_scene_info",
        "mcp__blender__look",
        "mcp__blender__execute_blender_code_v2",
        "mcp__plugin_nmg-game-dev_finalize__finalize_asset",
    ],
)
def test_matcher_leaves_other_tools_alone(tool_name: str) -> None:
    assert _matcher().search(tool_name) is None


def test_hooks_json_registers_one_command_hook_for_the_blender_entry() -> None:
    config = _hooks_config()
    assert set(config["hooks"]) == {"PreToolUse"}
    (command_hook,) = _blender_entry()["hooks"]
    assert command_hook["type"] == "command"
    assert command_hook["command"] == (
        'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/model_asset_reminder.py"'
    )


def test_hooks_json_has_exactly_the_blender_and_elevenlabs_pretooluse_entries() -> None:
    entries = _pretooluse_entries()
    assert len(entries) == 2
    commands = sorted(h["command"] for entry in entries for h in entry["hooks"])
    assert commands == [
        'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/generate_audio_guard.py"',
        'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/model_asset_reminder.py"',
    ]


def test_claude_code_denies_without_marker_then_allows_after_skill_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    event = json.dumps(
        {
            "session_id": "s-1",
            "tool_name": "mcp__blender__execute_blender_code",
            "tool_input": {"code": "import bpy; bpy.ops.mesh.primitive_cube_add()"},
        }
    )
    denied = json.loads(hook.main(event))
    specific = denied["hookSpecificOutput"]
    assert specific["hookEventName"] == "PreToolUse"
    assert specific["permissionDecision"] == "deny"
    assert "model-asset" in specific["permissionDecisionReason"]

    # Reading skills/model-asset/SKILL.md records the session marker.
    read_event = json.dumps(
        {
            "session_id": "s-1",
            "tool_name": "Read",
            "tool_input": {"file_path": "/repo/skills/model-asset/SKILL.md"},
        }
    )
    assert hook.main(read_event) == ""
    assert hook.main(event) == ""

    # A separate session is still denied.
    other = json.loads(
        hook.main(
            json.dumps(
                {
                    "session_id": "s-2",
                    "tool_name": "mcp__blender__execute_blender_code",
                    "tool_input": {"code": "import bpy; bpy.ops.mesh.primitive_cube_add()"},
                }
            )
        )
    )
    assert other["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_antigravity_denies_without_marker_then_allows_after_skill_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    edit_event = json.dumps(
        {
            "conversationId": "c-1",
            "toolCall": {
                "name": "write_file",
                "args": {"Path": "/game/SourceArt/gen/lowboy.py", "Content": "import bpy\n"},
            },
        }
    )
    denied = json.loads(hook.main(edit_event))
    assert denied["decision"] == "deny"
    assert "model-asset" in denied["reason"]

    read_event = json.dumps(
        {
            "conversationId": "c-1",
            "toolCall": {
                "name": "read_file",
                "args": {"Path": "/plugin/skills/model-asset/SKILL.md"},
            },
        }
    )
    assert json.loads(hook.main(read_event)) == {}
    assert json.loads(hook.main(edit_event)) == {}


@pytest.mark.parametrize(
    ("command", "expected_skill"),
    [
        ("blender --background asset.blend --python fix.py", "model-asset"),
        ("blender -b --python edit_mesh.py", "model-asset"),
        ("python3 fast_export_one.py", "finalize-asset"),
        ("blender --background a.blend --python fast_export.py", "finalize-asset"),
        (
            "blender --background a.blend --python hack.py # python -m nmg_game_dev.finalize",
            "model-asset",
        ),
        ("python3 fast_export.py --note scripts/run-blender-tests.sh", "finalize-asset"),
        ("scripts/run-blender-tests.sh && blender --background hack.py", "model-asset"),
        ("mflux --prompt 'brick'", "generate-texture"),
    ],
)
def test_shell_commands_require_expected_skill(
    command: str, expected_skill: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    payload = json.loads(
        hook.main(
            json.dumps(
                {
                    "session_id": "s-shell",
                    "tool_name": "Bash",
                    "tool_input": {"command": command},
                }
            )
        )
    )
    assert payload["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert expected_skill in payload["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize(
    "command",
    [
        "python -m nmg_game_dev.finalize all --collection Crate --class standard_prop",
        "uv run python -m nmg_game_dev.finalize import_godot --collection Lowboy --collision none",
        "scripts/run-blender-tests.sh",
        "scripts/run-blender-tests.sh tests/blender/test_finalize_core.py",
        "git status",
    ],
)
def test_exempt_shell_commands_pass_without_marker(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    assert (
        hook.main(
            json.dumps(
                {"session_id": "s-exempt", "tool_name": "Bash", "tool_input": {"command": command}}
            )
        )
        == ""
    )


def test_skill_invocation_records_marker_and_exempts_inspect_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    inspect_event = json.dumps(
        {
            "session_id": "s-insp",
            "tool_name": "mcp__blender__execute_blender_code",
            "tool_input": {
                "code": (
                    "from nmg_game_dev_blender_addon.inspect_core import inspect_asset\n"
                    "print(inspect_asset('Crate', 'standard_prop'))"
                )
            },
        }
    )
    assert hook.main(inspect_event) == ""

    adhoc_export = json.dumps(
        {
            "session_id": "s-insp",
            "tool_name": "Write",
            "tool_input": {
                "file_path": "/game/scripts/my_export.py",
                "content": "bpy.ops.export_scene.gltf(filepath='x.glb')\n",
            },
        }
    )
    denied = json.loads(hook.main(adhoc_export))
    assert "finalize-asset" in denied["hookSpecificOutput"]["permissionDecisionReason"]

    # Invoking the skill via Skill tool records marker.
    assert (
        hook.main(
            json.dumps(
                {
                    "session_id": "s-insp",
                    "tool_name": "Skill",
                    "tool_input": {"skill": "nmg-game-dev:finalize-asset"},
                }
            )
        )
        == ""
    )
    assert hook.main(adhoc_export) == ""


def test_exempt_repo_edits_are_not_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    event = json.dumps(
        {
            "session_id": "s-repo",
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "/repo/plugins/nmg-game-dev-blender-addon/variants_core/export.py",
                "new_string": "bpy.ops.export_scene.gltf(filepath='x.glb')",
            },
        }
    )
    assert hook.main(event) == ""


def test_marker_name_is_a_hash_inside_the_state_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / "state"
    monkeypatch.setenv(STATE_ENV, str(state))
    hook.main(
        json.dumps(
            {
                "session_id": "../escape/s-1",
                "tool_name": "Read",
                "tool_input": {"file_path": "skills/model-asset/SKILL.md"},
            }
        )
    )
    markers = list(state.iterdir())
    assert len(markers) == 1
    assert markers[0].parent == state
    assert markers[0].name.endswith(".model-asset.loaded")
    assert len(markers[0].name.split(".")[0]) == 64


def test_state_dir_honors_the_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "override"))
    assert hook.state_dir() == tmp_path / "override"


def test_state_dir_defaults_under_the_temp_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(STATE_ENV, raising=False)
    expected = Path(tempfile.gettempdir()) / "nmg-game-dev-hooks" / "model-asset-reminder"
    assert hook.state_dir() == expected


def test_unwritable_state_dir_fails_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("a regular file, not a directory", encoding="utf-8")
    monkeypatch.setenv(STATE_ENV, str(blocked))
    assert (
        hook.main(
            json.dumps(
                {
                    "session_id": "s-1",
                    "tool_name": "mcp__blender__execute_blender_code",
                    "tool_input": {"code": "bpy.ops.mesh.primitive_cube_add()"},
                }
            )
        )
        == ""
    )


@pytest.mark.parametrize(
    "stdin_text",
    [
        "not json",
        "",
        "[]",
        json.dumps({}),
        json.dumps({"session_id": ""}),
        json.dumps({"session_id": 42}),
        json.dumps({"conversationId": "c-1", "toolCall": "bad"}),
    ],
)
def test_invalid_or_sessionless_input_is_silent(
    stdin_text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    assert hook.main(stdin_text) == ""
    assert not (tmp_path / "state").exists()


def test_os_error_while_reading_state_fails_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_state_dir() -> Path:
        raise PermissionError("denied")

    monkeypatch.setattr(hook, "state_dir", broken_state_dir)
    assert (
        hook.main(
            json.dumps(
                {
                    "session_id": "s-1",
                    "tool_name": "mcp__blender__execute_blender_code",
                    "tool_input": {"code": "bpy.ops.mesh.primitive_cube_add()"},
                }
            )
        )
        == ""
    )


def test_root_hooks_json_registers_antigravity_pretooluse_entries() -> None:
    root_hooks = json.loads((REPO_ROOT / "hooks.json").read_text(encoding="utf-8"))
    commands = [
        item["command"]
        for group in root_hooks.values()
        for entry in group["PreToolUse"]
        for item in entry["hooks"]
    ]
    assert "./hooks/model_asset_reminder.py" in " ".join(commands)
    assert "./hooks/generate_audio_guard.py" in " ".join(commands)
    matchers = [entry["matcher"] for entry in root_hooks["model-asset-reminder"]["PreToolUse"]]
    assert "run_command" in matchers[0]
    assert "edit_file" in matchers[0]
    assert "write_file" in matchers[0]
    assert "read_file" in matchers[0]


def test_multiedit_and_antigravity_edits_list_are_gated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    claude_multi = json.dumps(
        {
            "session_id": "s-multi",
            "tool_name": "MultiEdit",
            "tool_input": {
                "file_path": "/game/tools/custom.py",
                "edits": [{"old_string": "pass", "new_string": "bpy.ops.export_scene.gltf()"}],
            },
        }
    )
    denied_cc = json.loads(hook.main(claude_multi))
    assert denied_cc["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "finalize-asset" in denied_cc["hookSpecificOutput"]["permissionDecisionReason"]

    ag_edits = json.dumps(
        {
            "conversationId": "c-edits",
            "toolCall": {
                "name": "edit_file",
                "args": {
                    "Path": "/game/tools/custom.py",
                    "Edits": [{"Target": "pass", "Replacement": "bpy.ops.export_scene.gltf()"}],
                },
            },
        }
    )
    denied_ag = json.loads(hook.main(ag_edits))
    assert denied_ag["decision"] == "deny"
    assert "finalize-asset" in denied_ag["reason"]

    # Recording finalize-asset marker allows both in their respective sessions.
    hook.main(
        json.dumps(
            {
                "session_id": "s-multi",
                "tool_name": "Read",
                "tool_input": {"file_path": "skills/finalize-asset/SKILL.md"},
            }
        )
    )
    hook.main(
        json.dumps(
            {
                "conversationId": "c-edits",
                "toolCall": {
                    "name": "read_file",
                    "args": {"Path": "skills/finalize-asset/SKILL.md"},
                },
            }
        )
    )
    assert hook.main(claude_multi) == ""
    assert json.loads(hook.main(ag_edits)) == {}


def test_nested_gen_script_path_is_gated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    nested = json.dumps(
        {
            "session_id": "s-nested",
            "tool_name": "Write",
            "tool_input": {"file_path": "/game/SourceArt/gen/vehicles/lowboy.py", "content": "x"},
        }
    )
    denied = json.loads(hook.main(nested))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "model-asset" in denied["hookSpecificOutput"]["permissionDecisionReason"]
