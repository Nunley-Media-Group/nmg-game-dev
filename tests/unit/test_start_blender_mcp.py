"""Unit tests for scripts/start-blender-mcp.sh Linux discovery, env isolation, and ss fallback."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from tests.release_fakes import REPO_ROOT

_SCRIPT = REPO_ROOT / "scripts" / "start-blender-mcp.sh"

_WAIT_FOR_FILE_S = 5.0


def _write_exec(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _wait_for_file(path: Path) -> str:
    deadline = time.monotonic() + _WAIT_FOR_FILE_S
    while time.monotonic() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return path.read_text(encoding="utf-8")
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {path}")


def _patched_script(tmp_path: Path) -> Path:
    script = tmp_path / "start-blender-mcp.sh"
    script.write_text(
        _SCRIPT.read_text(encoding="utf-8").replace(
            "/Applications/Blender.app", str(tmp_path / "NoSuch.app")
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def test_start_blender_falls_back_to_path_and_strips_linux_venv(tmp_path: Path) -> None:
    fake_bin = tmp_path / "sysbin"
    venv_dir = tmp_path / "my venv"
    venv_bin = venv_dir / "bin"
    keep_dir = tmp_path / "keep bin"
    keep_dir.mkdir()
    venv_bin.mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    env_log = tmp_path / "env.txt"

    _write_exec(fake_bin / "uname", "echo Linux")
    _write_exec(fake_bin / "lsof", "exit 1")
    _write_exec(
        fake_bin / "blender",
        "printf 'VENV=%s\\nHOME=%s\\nPYPATH=%s\\nPATH=%s\\n' "
        '"${VIRTUAL_ENV-UNSET}" "${PYTHONHOME-UNSET}" "${PYTHONPATH-UNSET}" "$PATH" '
        '> "$NMG_ENV_LOG"',
    )
    env = {
        **os.environ,
        "BLENDER_BIN": "",
        "BLENDER_APP": "",
        "BLENDER_MCP_PORT": "29877",
        "VIRTUAL_ENV": str(venv_dir),
        "PYTHONHOME": str(venv_dir),
        "PYTHONPATH": str(tmp_path),
        "PATH": f"{fake_bin}:{venv_bin}:{keep_dir}:/usr/bin:/bin",
        "NMG_ENV_LOG": str(env_log),
    }

    result = subprocess.run(
        ["bash", str(_patched_script(tmp_path))],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in _wait_for_file(env_log).splitlines())
    assert lines["VENV"] == "UNSET"
    assert lines["HOME"] == "UNSET"
    assert lines["PYPATH"] == "UNSET"
    entries = lines["PATH"].split(":")
    assert str(venv_bin) not in entries
    assert str(keep_dir) in entries


def test_start_blender_preserves_env_on_darwin(tmp_path: Path) -> None:
    fake_bin = tmp_path / "sysbin"
    venv_dir = tmp_path / "venv"
    venv_bin = venv_dir / "bin"
    venv_bin.mkdir(parents=True)
    (venv_dir / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    env_log = tmp_path / "env.txt"

    _write_exec(fake_bin / "uname", "echo Darwin")
    _write_exec(fake_bin / "lsof", "exit 1")
    blender = _write_exec(
        tmp_path / "fake-blender",
        'printf \'VENV=%s\\nPATH=%s\\n\' "${VIRTUAL_ENV-UNSET}" "$PATH" > "$NMG_ENV_LOG"',
    )
    env = {
        **os.environ,
        "BLENDER_BIN": str(blender),
        "BLENDER_MCP_PORT": "29878",
        "VIRTUAL_ENV": str(venv_dir),
        "PATH": f"{fake_bin}:{venv_bin}:/usr/bin:/bin",
        "NMG_ENV_LOG": str(env_log),
    }

    result = subprocess.run(
        ["bash", str(_SCRIPT)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in _wait_for_file(env_log).splitlines())
    assert lines["VENV"] == str(venv_dir)
    assert str(venv_bin) in lines["PATH"].split(":")


def test_start_blender_explicit_missing_app_does_not_fall_through_to_path(tmp_path: Path) -> None:
    fake_bin = tmp_path / "sysbin"
    _write_exec(fake_bin / "lsof", "exit 1")
    _write_exec(fake_bin / "blender", "exit 0")
    env = {
        **os.environ,
        "BLENDER_BIN": "",
        "BLENDER_APP": str(tmp_path / "Missing.app"),
        "BLENDER_MCP_PORT": "29879",
        "PATH": f"{fake_bin}:/usr/bin:/bin",
    }

    result = subprocess.run(
        ["bash", str(_SCRIPT)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode != 0
    assert "Missing.app" in result.stderr


def test_start_blender_uses_ss_fallback_when_lsof_is_absent(tmp_path: Path) -> None:
    fake_bin = tmp_path / "sysbin"
    # Build a minimal PATH without lsof (symlinking only the POSIX helpers the script needs).
    fake_bin.mkdir()
    for tool in ("bash", "cat", "dirname", "env", "nohup", "uname"):
        for candidate in (Path("/usr/bin") / tool, Path("/bin") / tool):
            if candidate.is_file():
                (fake_bin / tool).symlink_to(candidate)
                break
    _write_exec(fake_bin / "ss", "echo 'LISTEN 0 5 127.0.0.1:29880 0.0.0.0:*'")
    env_listen = {
        **os.environ,
        "BLENDER_BIN": "",
        "BLENDER_APP": str(tmp_path / "Missing.app"),
        "BLENDER_MCP_PORT": "29880",
        "PATH": str(fake_bin),
    }

    busy = subprocess.run(
        ["bash", str(_SCRIPT)], env=env_listen, capture_output=True, text=True, check=False
    )

    assert busy.returncode == 0
    assert "already LISTEN" in busy.stderr

    # With ss reporting no listener, the script continues into resolve_blender and fails cleanly.
    (fake_bin / "ss").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (fake_bin / "ss").chmod(0o755)
    free = subprocess.run(
        ["bash", str(_SCRIPT)], env=env_listen, capture_output=True, text=True, check=False
    )

    assert free.returncode != 0
    assert "Missing.app" in free.stderr
