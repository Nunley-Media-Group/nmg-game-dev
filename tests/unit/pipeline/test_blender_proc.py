"""Unit tests for Blender resolution across env, settings.local.json, default, and PATH (#319)."""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from nmg_game_dev.contract import blender as contract_blender
from nmg_game_dev.pipeline import blender_proc
from nmg_game_dev.pipeline.errors import PipelineError


def _make_exec(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _write_settings(project: Path, content: object) -> Path:
    path = project / ".claude" / "settings.local.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    return path


def _clear_env(monkeypatch: pytest.MonkeyPatch, project: Path, missing_default: Path) -> None:
    monkeypatch.delenv("BLENDER_BIN", raising=False)
    monkeypatch.delenv("BLENDER_APP", raising=False)
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr(blender_proc, "DEFAULT_BLENDER_APP", missing_default)
    monkeypatch.setattr(contract_blender, "DEFAULT_BLENDER_APP", missing_default)
    monkeypatch.setattr("shutil.which", lambda _name: None)


def test_resolves_from_settings_local_blender_app_and_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    _clear_env(monkeypatch, project, tmp_path / "Missing.app")
    app_bin = _make_exec(tmp_path / "Custom.app" / "Contents" / "MacOS" / "Blender")
    _write_settings(project, {"env": {"BLENDER_APP": str(tmp_path / "Custom.app")}})
    assert blender_proc.resolve_blender() == app_bin
    assert contract_blender.resolve_blender() == app_bin

    direct_bin = _make_exec(tmp_path / "bin" / "blender")
    _write_settings(
        project,
        {"env": {"BLENDER_BIN": str(direct_bin), "BLENDER_APP": str(tmp_path / "Custom.app")}},
    )
    assert blender_proc.resolve_blender() == direct_bin
    assert contract_blender.resolve_blender() == direct_bin


def test_exported_env_vars_take_priority_over_settings_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    _clear_env(monkeypatch, project, tmp_path / "Missing.app")
    settings_bin = _make_exec(tmp_path / "settings" / "blender")
    env_app = tmp_path / "Env.app"
    env_app_bin = _make_exec(env_app / "Contents" / "MacOS" / "Blender")
    env_bin = _make_exec(tmp_path / "env" / "blender")
    _write_settings(project, {"env": {"BLENDER_BIN": str(settings_bin)}})

    monkeypatch.setenv("BLENDER_APP", str(env_app))
    assert blender_proc.resolve_blender() == env_app_bin

    monkeypatch.setenv("BLENDER_BIN", str(env_bin))
    assert blender_proc.resolve_blender() == env_bin


def test_falls_back_to_default_app_then_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    default_app = tmp_path / "Default.app"
    default_bin = _make_exec(default_app / "Contents" / "MacOS" / "Blender")
    path_bin = _make_exec(tmp_path / "path" / "blender")
    _clear_env(monkeypatch, project, default_app)
    monkeypatch.setattr("shutil.which", lambda name: str(path_bin) if name == "blender" else None)

    assert blender_proc.resolve_blender() == default_bin

    monkeypatch.setattr(blender_proc, "DEFAULT_BLENDER_APP", tmp_path / "Missing.app")
    assert blender_proc.resolve_blender() == path_bin


def test_not_found_error_lists_settings_file_and_all_remediations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    missing_default = tmp_path / "Missing.app"
    _clear_env(monkeypatch, project, missing_default)
    settings_path = _write_settings(project, {"env": {"BLENDER_APP": str(tmp_path / "Nope.app")}})

    with pytest.raises(PipelineError) as info:
        blender_proc.resolve_blender()

    error = info.value
    assert error.code == "finalize.blender_not_found"
    assert str(settings_path) in error.message
    assert str(tmp_path / "Nope.app" / "Contents" / "MacOS" / "Blender") in error.message
    assert str(missing_default / "Contents" / "MacOS" / "Blender") in error.message
    assert "blender on PATH" in error.message
    assert "BLENDER_BIN" in error.remediation
    assert "BLENDER_APP" in error.remediation
    assert ".claude/settings.local.json" in error.remediation


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "{not valid json",
        "[]",
        {},
        {"env": "not-a-dict"},
        {"env": {"BLENDER_BIN": 123, "BLENDER_APP": None}},
    ],
)
def test_unreadable_or_incomplete_settings_local_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    project = tmp_path / "project"
    path_bin = _make_exec(tmp_path / "path" / "blender")
    _clear_env(monkeypatch, project, tmp_path / "Missing.app")
    monkeypatch.setattr("shutil.which", lambda name: str(path_bin) if name == "blender" else None)
    if payload is not None:
        _write_settings(project, payload)

    assert blender_proc.resolve_blender() == path_bin


def test_settings_local_uses_cwd_when_project_env_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    app_bin = _make_exec(tmp_path / "Cwd.app" / "Contents" / "MacOS" / "Blender")
    _write_settings(project, {"env": {"BLENDER_APP": str(tmp_path / "Cwd.app")}})
    _clear_env(monkeypatch, project, tmp_path / "Missing.app")
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(project)

    assert blender_proc.resolve_blender() == app_bin


def test_blender_subprocess_env_strips_virtualenv_on_linux(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    venv_dir = tmp_path / "my venv"
    venv_bin = venv_dir / "bin"
    venv_bin.mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    keep_dir = tmp_path / "keep"
    keep_dir.mkdir()
    monkeypatch.setattr(sys, "platform", "linux")

    cleaned = blender_proc.blender_subprocess_env(
        {
            "VIRTUAL_ENV": str(venv_dir),
            "PYTHONHOME": str(venv_dir),
            "PYTHONPATH": str(tmp_path),
            "PATH": f"{venv_bin}:{keep_dir}:/usr/bin",
            "KEEP": "1",
        }
    )

    assert "VIRTUAL_ENV" not in cleaned
    assert "PYTHONHOME" not in cleaned
    assert "PYTHONPATH" not in cleaned
    assert cleaned["PATH"] == f"{keep_dir}:/usr/bin"
    assert cleaned["KEEP"] == "1"


def test_blender_subprocess_env_preserves_env_on_darwin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    venv_dir = tmp_path / "venv"
    venv_bin = venv_dir / "bin"
    venv_bin.mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    monkeypatch.setattr(sys, "platform", "darwin")
    original = {
        "VIRTUAL_ENV": str(venv_dir),
        "PYTHONHOME": str(venv_dir),
        "PYTHONPATH": str(tmp_path),
        "PATH": f"{venv_bin}:/usr/bin",
    }

    assert blender_proc.blender_subprocess_env(original) == original


def test_runners_pass_cleaned_env_to_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    fake_blender = _make_exec(tmp_path / "blender")
    sentinel = {"CLEANED": "yes"}
    monkeypatch.setattr(blender_proc, "blender_subprocess_env", lambda: sentinel)
    monkeypatch.setattr(contract_blender, "blender_subprocess_env", lambda: sentinel)

    seen_run_envs: list[object] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen_run_envs.append(kwargs.get("env"))
        if "--job-dir" in cmd:
            job = Path(cmd[cmd.index("--job-dir") + 1])
            (job / "hash.json").write_text('{"hash": "abc"}', encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    class _FakePopen:
        def __init__(self, cmd: list[str], **kwargs: object) -> None:
            seen_run_envs.append(kwargs.get("env"))
            job = Path(cmd[cmd.index("--job-dir") + 1])
            (job / "validate.json").write_text('{"ok": true}', encoding="utf-8")
            self.stdout: list[str] = []

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(subprocess, "Popen", _FakePopen)
    entry = tmp_path / "contract_entry.py"
    entry.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(contract_blender, "ENTRY_SCRIPT", entry)

    runner = blender_proc.SubprocessStepRunner(fake_blender)
    assert runner.run_step("validate", job_dir=tmp_path, in_blend=None) == {"ok": True}
    assert runner.hash(job_dir=tmp_path, in_blend=tmp_path / "in.blend") == "abc"
    contract_blender.run_blender(fake_blender, "validate", [], factory_startup=False)

    assert seen_run_envs == [sentinel, sentinel, sentinel]
