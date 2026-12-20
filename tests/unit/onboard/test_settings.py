"""Settings merges keep unrelated keys and add each framework entry once (#7 FR3, FR7, AC1, AC4,
AC8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.onboard.errors import OnboardError
from nmg_game_dev.onboard.settings import (
    load_autostart_hooks,
    merge_antigravity_session_hooks,
    merge_dotenv,
    merge_env,
    merge_session_hooks,
    save_autostart_hooks,
)

TEMPLATE: dict[str, Any] = {
    "hooks": {
        "SessionStart": [
            {
                "matcher": "startup",
                "hooks": [
                    {"type": "command", "command": 'bash "$CLAUDE_PROJECT_DIR/scripts/a.sh"'},
                    {"type": "command", "command": 'bash "$CLAUDE_PROJECT_DIR/scripts/b.sh"'},
                ],
            }
        ]
    }
}


def _write(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")
    return path


def test_hooks_are_added_and_unrelated_keys_kept(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", TEMPLATE)
    settings = _write(tmp_path / ".claude" / "settings.json", {"model": "opus", "env": {"X": "1"}})

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "installed"
    data = json.loads(settings.read_text())
    assert data["model"] == "opus"
    assert data["env"] == {"X": "1"}
    commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == [h["command"] for h in TEMPLATE["hooks"]["SessionStart"][0]["hooks"]]


def test_hooks_are_not_duplicated_on_rerun(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", TEMPLATE)
    settings = _write(tmp_path / "settings.json", {})
    merge_session_hooks("settings_hooks", settings, template)
    once = settings.read_text()

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "unchanged"
    assert settings.read_text() == once


def test_existing_hook_is_kept_and_only_missing_one_added(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", TEMPLATE)
    existing = {
        "hooks": {
            "SessionStart": [
                {
                    "matcher": "other",
                    "hooks": [
                        {"type": "command", "command": 'bash "$CLAUDE_PROJECT_DIR/scripts/a.sh"'}
                    ],
                }
            ]
        }
    }
    settings = _write(tmp_path / "settings.json", existing)

    merge_session_hooks("settings_hooks", settings, template)

    data = json.loads(settings.read_text())
    commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
    assert commands == [
        'bash "$CLAUDE_PROJECT_DIR/scripts/a.sh"',
        'bash "$CLAUDE_PROJECT_DIR/scripts/b.sh"',
    ]
    assert data["hooks"]["SessionStart"][0]["matcher"] == "other"


def test_merge_env_sets_values_and_keeps_others(tmp_path: Path) -> None:
    local = _write(tmp_path / ".claude" / "settings.local.json", {"env": {"KEEP": "yes"}})
    values = {"TEXTURE_GEN_MODELS_DIR": "/vol/models", "HF_HOME": "/vol/models/hf-cache"}

    first = merge_env("texture_env", local, values)
    second = merge_env("texture_env", local, values)

    assert first.status == "installed"
    assert second.status == "unchanged"
    env = json.loads(local.read_text())["env"]
    assert env == {"KEEP": "yes", **values}
    assert not [key for key in env if key.endswith("_API_KEY")]


SLOW_COMMAND = 'bash "$CLAUDE_PROJECT_DIR/scripts/slow-start.sh"'
BLENDER_COMMAND = 'bash "$CLAUDE_PROJECT_DIR/scripts/start-blender-mcp.sh"'
REAL_TEMPLATE = (
    Path(__file__).resolve().parents[3] / "templates" / "consumer" / ".claude" / "settings.json"
)


def _slow_template(timeout: int | None) -> dict[str, Any]:
    hook: dict[str, Any] = {"type": "command", "command": SLOW_COMMAND}
    if timeout is not None:
        hook["timeout"] = timeout
    return {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [hook]}]}}


def _slow_timeout(settings: Path) -> object:
    groups = json.loads(settings.read_text())["hooks"]["SessionStart"]
    hook = next(h for g in groups for h in g["hooks"] if h["command"] == SLOW_COMMAND)
    return hook.get("timeout")


def test_template_registers_only_the_blender_hook() -> None:
    """#249 AC10: the consumer template starts Blender and nothing else, with no timeout."""
    groups = json.loads(REAL_TEMPLATE.read_text())["hooks"]["SessionStart"]
    hooks = [hook for group in groups for hook in group["hooks"]]

    assert [h["command"] for h in hooks] == [BLENDER_COMMAND]
    assert [h.get("timeout") for h in hooks] == [None]


def test_missing_hook_is_added_with_its_timeout(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", _slow_template(900))
    settings = _write(tmp_path / "settings.json", {})

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "installed"
    assert _slow_timeout(settings) == 900


def test_missing_timeout_is_raised_and_reported_refreshed(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", _slow_template(900))
    blender = {"type": "command", "command": BLENDER_COMMAND, "timeout": 5}
    settings = _write(
        tmp_path / "settings.json",
        {
            "model": "opus",
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "startup",
                        "hooks": [blender, {"type": "command", "command": SLOW_COMMAND}],
                    }
                ]
            },
        },
    )

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "refreshed"
    data = json.loads(settings.read_text())
    assert data["model"] == "opus"
    assert data["hooks"]["SessionStart"] == [
        {
            "matcher": "startup",
            "hooks": [blender, {"type": "command", "command": SLOW_COMMAND, "timeout": 900}],
        }
    ]


def test_lower_timeout_is_raised_to_the_template_value(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", _slow_template(900))
    settings = _write(
        tmp_path / "settings.json",
        {
            "hooks": {
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": SLOW_COMMAND, "timeout": 120}]}
                ]
            }
        },
    )

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "refreshed"
    assert _slow_timeout(settings) == 900


@pytest.mark.parametrize("timeout", [900, 1800])
def test_equal_or_higher_timeout_is_unchanged(tmp_path: Path, timeout: int) -> None:
    template = _write(tmp_path / "template.json", _slow_template(900))
    settings = _write(
        tmp_path / "settings.json",
        {
            "hooks": {
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": SLOW_COMMAND, "timeout": timeout}]}
                ]
            }
        },
    )
    before = settings.read_text()

    result = merge_session_hooks("settings_hooks", settings, template)

    assert result.status == "unchanged"
    assert settings.read_text() == before


def test_merge_antigravity_session_hooks_merges_idempotently(tmp_path: Path) -> None:
    template = _write(
        tmp_path / "template.json",
        {"SessionStart": [{"command": 'bash "../scripts/start-blender-mcp.sh"'}]},
    )
    hooks_path = tmp_path / ".agents" / "hooks.json"
    _write(hooks_path, {"PreToolUse": [{"matcher": "x", "command": "y"}]})

    first = merge_antigravity_session_hooks("antigravity_hooks", hooks_path, template)
    second = merge_antigravity_session_hooks("antigravity_hooks", hooks_path, template)

    assert (first.status, second.status) == ("installed", "unchanged")
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    assert data["PreToolUse"] == [{"matcher": "x", "command": "y"}]
    assert data["SessionStart"] == [{"command": 'bash "../scripts/start-blender-mcp.sh"'}]


def test_merge_dotenv_sets_keys_idempotently_and_preserves_other_lines(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text("# comment\nFOO=bar\nHF_HOME=/old\n", encoding="utf-8")

    first = merge_dotenv(
        "texture_env_local",
        env_file,
        {"TEXTURE_GEN_MODELS_DIR": "/models", "HF_HOME": "/models/hf-cache"},
    )
    before = env_file.read_text(encoding="utf-8")
    second = merge_dotenv(
        "texture_env_local",
        env_file,
        {"TEXTURE_GEN_MODELS_DIR": "/models", "HF_HOME": "/models/hf-cache"},
    )

    assert (first.status, second.status) == ("installed", "unchanged")
    assert (
        "# comment\nFOO=bar\nHF_HOME=/models/hf-cache\nTEXTURE_GEN_MODELS_DIR=/models\n" == before
    )


def test_load_autostart_hooks_defaults_and_reads_boolean(tmp_path: Path) -> None:
    cfg = tmp_path / "nmg-onboard.json"
    assert load_autostart_hooks(cfg) is True

    _write(cfg, {"other": 1})
    assert load_autostart_hooks(cfg) is True

    _write(cfg, {"autostart_hooks": False})
    assert load_autostart_hooks(cfg) is False

    _write(cfg, {"autostart_hooks": True})
    assert load_autostart_hooks(cfg) is True


@pytest.mark.parametrize(
    "raw",
    [
        "{bad json",
        "[]",
        '"false"',
        '{"autostart_hooks": "false"}',
        '{"autostart_hooks": 0}',
        '{"autostart_hooks": 1}',
        '{"autostart_hooks": null}',
        '{"autostart_hooks": []}',
    ],
)
def test_load_autostart_hooks_rejects_malformed_values(tmp_path: Path, raw: str) -> None:
    cfg = tmp_path / "nmg-onboard.json"
    cfg.write_text(raw, encoding="utf-8")

    with pytest.raises(OnboardError) as caught:
        load_autostart_hooks(cfg)

    assert caught.value.code == "onboard.config_invalid"
    assert "autostart_hooks" in caught.value.remediation
    assert "true" in caught.value.remediation and "false" in caught.value.remediation


def test_save_autostart_hooks_preserves_other_keys_and_clears_cleanly(tmp_path: Path) -> None:
    cfg = tmp_path / "nmg-onboard.json"
    assert save_autostart_hooks(cfg, True) is False
    assert not cfg.exists()

    assert save_autostart_hooks(cfg, False) is True
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"autostart_hooks": False}
    assert save_autostart_hooks(cfg, False) is False

    assert save_autostart_hooks(cfg, True) is True
    assert not cfg.exists()

    _write(cfg, {"keep": "yes", "autostart_hooks": False})
    assert save_autostart_hooks(cfg, True) is True
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"keep": "yes"}


def test_merge_session_hooks_optout_skips_missing_and_removes_only_exact_match(
    tmp_path: Path,
) -> None:
    template = _write(tmp_path / "template.json", _slow_template(900))
    missing = tmp_path / "missing" / "settings.json"
    res_missing = merge_session_hooks("settings_hooks", missing, template, autostart_hooks=False)
    assert res_missing.status == "skipped"
    assert "opt-out" in res_missing.detail
    assert not missing.exists()

    custom_cmd = 'bash "$CLAUDE_PROJECT_DIR/scripts/custom.sh"'
    edited_cmd = f"{SLOW_COMMAND} --custom"
    settings = _write(
        tmp_path / "settings.json",
        {
            "model": "opus",
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "startup",
                        "hooks": [
                            {"type": "command", "command": SLOW_COMMAND, "timeout": 5},
                            {"type": "command", "command": edited_cmd},
                            {"type": "command", "command": custom_cmd},
                        ],
                    }
                ],
                "PreToolUse": [{"matcher": "x", "hooks": []}],
            },
        },
    )
    res_remove = merge_session_hooks("settings_hooks", settings, template, autostart_hooks=False)
    assert res_remove.status == "refreshed"
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["model"] == "opus"
    assert data["hooks"]["PreToolUse"] == [{"matcher": "x", "hooks": []}]
    kept_cmds = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
    assert kept_cmds == [edited_cmd, custom_cmd]

    before = settings.read_text(encoding="utf-8")
    res_again = merge_session_hooks("settings_hooks", settings, template, autostart_hooks=False)
    assert res_again.status == "skipped"
    assert "opt-out" in res_again.detail
    assert settings.read_text(encoding="utf-8") == before


def test_merge_session_hooks_optout_drops_empty_session_and_hooks(tmp_path: Path) -> None:
    template = _write(tmp_path / "template.json", _slow_template(None))
    settings = _write(
        tmp_path / "settings.json",
        {
            "model": "opus",
            "hooks": {
                "SessionStart": [
                    {"matcher": "startup", "hooks": [{"type": "command", "command": SLOW_COMMAND}]}
                ]
            },
        },
    )
    result = merge_session_hooks("settings_hooks", settings, template, autostart_hooks=False)
    assert result.status == "refreshed"
    assert json.loads(settings.read_text(encoding="utf-8")) == {"model": "opus"}


def test_merge_antigravity_session_hooks_optout(tmp_path: Path) -> None:
    cmd = 'bash "../scripts/start-blender-mcp.sh"'
    template = _write(tmp_path / "template.json", {"SessionStart": [{"command": cmd}]})
    hooks_path = tmp_path / ".agents" / "hooks.json"
    res_missing = merge_antigravity_session_hooks(
        "antigravity_hooks", hooks_path, template, autostart_hooks=False
    )
    assert res_missing.status == "skipped"
    assert not hooks_path.exists()

    _write(
        hooks_path,
        {
            "PreToolUse": [{"matcher": "x", "command": "y"}],
            "SessionStart": [{"command": cmd}, {"command": "echo keep"}],
        },
    )
    res_remove = merge_antigravity_session_hooks(
        "antigravity_hooks", hooks_path, template, autostart_hooks=False
    )
    assert res_remove.status == "refreshed"
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    assert data == {
        "PreToolUse": [{"matcher": "x", "command": "y"}],
        "SessionStart": [{"command": "echo keep"}],
    }
    before = hooks_path.read_text(encoding="utf-8")
    res_again = merge_antigravity_session_hooks(
        "antigravity_hooks", hooks_path, template, autostart_hooks=False
    )
    assert res_again.status == "skipped"
    assert hooks_path.read_text(encoding="utf-8") == before
