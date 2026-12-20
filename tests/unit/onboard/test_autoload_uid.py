"""Unit tests for editor-written uid:// autoload entries in project.godot (#328 AC1–AC8)."""

from __future__ import annotations

from pathlib import Path

import pytest

from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.onboard.godot import ADDON_REL, DRIFT_CHECKED, ensure_godot_project


def _make_game(tmp_path: Path) -> Path:
    game = tmp_path / "game"
    ensure_godot_project("godot_project", game / "project.godot", "UidTest", refresh=False)
    return game


def _write_uids(
    game: Path, assets_uid: str | None = "uid://aaa", launch_uid: str | None = "uid://bbb"
) -> None:
    addon = game / ADDON_REL
    addon.mkdir(parents=True, exist_ok=True)
    if assets_uid is not None:
        (addon / "nmg_assets.gd.uid").write_text(f"{assets_uid}\n", encoding="utf-8")
    if launch_uid is not None:
        (addon / "nmg_launch.gd.uid").write_text(f"{launch_uid}\n", encoding="utf-8")


def _replace_autoloads(game: Path, assets: str, launch: str) -> str:
    project = game / "project.godot"
    text = project.read_text(encoding="utf-8")
    text = text.replace(
        f"NmgAssets={DRIFT_CHECKED[('autoload', 'NmgAssets')]}",
        f'NmgAssets="{assets}"',
    )
    text = text.replace(
        f"NmgLaunch={DRIFT_CHECKED[('autoload', 'NmgLaunch')]}",
        f'NmgLaunch="{launch}"',
    )
    project.write_text(text, encoding="utf-8")
    return text


def test_matching_uid_autoloads_are_unchanged_and_kept_on_refresh(tmp_path: Path) -> None:
    """AC1 & AC2: matching *uid:// values report unchanged and survive --refresh untouched."""
    game = _make_game(tmp_path)
    _write_uids(game, "uid://aaa", "uid://bbb")
    before = _replace_autoloads(game, "*uid://aaa", "*uid://bbb")
    project = game / "project.godot"

    plain = ensure_godot_project("godot_project", project, "UidTest", refresh=False)
    assert plain.status == "unchanged"
    assert project.read_text(encoding="utf-8") == before

    refreshed = ensure_godot_project("godot_project", project, "UidTest", refresh=True)
    assert refreshed.status == "unchanged"
    assert project.read_text(encoding="utf-8") == before


def test_res_autoloads_remain_unchanged_with_or_without_sidecars(tmp_path: Path) -> None:
    """AC3: *res:// autoloads pass whether or not .gd.uid sidecars exist."""
    game = _make_game(tmp_path)
    project = game / "project.godot"
    assert (
        ensure_godot_project("godot_project", project, "UidTest", refresh=False).status
        == "unchanged"
    )
    _write_uids(game, "uid://aaa", "uid://bbb")
    assert (
        ensure_godot_project("godot_project", project, "UidTest", refresh=False).status
        == "unchanged"
    )


@pytest.mark.parametrize("bad_uid", ["*uid://ccc", "*uid://bbb"])
def test_wrong_uid_is_drift_and_refresh_restores_res(tmp_path: Path, bad_uid: str) -> None:
    """AC4: mismatched uid (including the other script's uid) is drift; --refresh restores res://."""
    game = _make_game(tmp_path)
    _write_uids(game, "uid://aaa", "uid://bbb")
    before = _replace_autoloads(game, bad_uid, "*uid://bbb")
    project = game / "project.godot"

    drifted = ensure_godot_project("godot_project", project, "UidTest", refresh=False)
    assert drifted.status == "drift"
    assert "[autoload] NmgAssets" in drifted.detail
    assert "NmgLaunch" not in drifted.detail
    assert project.read_text(encoding="utf-8") == before

    refreshed = ensure_godot_project("godot_project", project, "UidTest", refresh=True)
    assert refreshed.status == "refreshed"
    cfg = parse_config(project.read_text(encoding="utf-8"))
    assert cfg[("autoload", "NmgAssets")] == DRIFT_CHECKED[("autoload", "NmgAssets")]
    assert cfg[("autoload", "NmgLaunch")] == '"*uid://bbb"'


@pytest.mark.parametrize(
    "sidecar_state", ["missing", "empty", "malformed", "bare_uid", "binary", "directory"]
)
def test_unresolvable_uid_sidecar_reports_drift_without_raising(
    tmp_path: Path, sidecar_state: str
) -> None:
    """AC5 & FR6: missing, empty, malformed, non-UTF-8, or directory sidecar is drift, not error."""
    game = _make_game(tmp_path)
    addon = game / ADDON_REL
    addon.mkdir(parents=True, exist_ok=True)
    sidecar = addon / "nmg_assets.gd.uid"
    if sidecar_state == "empty":
        sidecar.write_text("   \n", encoding="utf-8")
    elif sidecar_state == "malformed":
        sidecar.write_text("res://addons/nmg_game_dev/nmg_assets.gd\n", encoding="utf-8")
    elif sidecar_state == "bare_uid":
        sidecar.write_text("uid://\n", encoding="utf-8")
    elif sidecar_state == "binary":
        sidecar.write_bytes(b"\xff\xfe\x00\x01")
    elif sidecar_state == "directory":
        sidecar.mkdir()
    _write_uids(game, None, "uid://bbb")
    _replace_autoloads(game, "*uid://aaa", "*uid://bbb")

    step = ensure_godot_project("godot_project", game / "project.godot", "UidTest", refresh=False)
    assert step.status == "drift"
    assert "[autoload] NmgAssets" in step.detail
    assert "NmgLaunch" not in step.detail


@pytest.mark.parametrize(
    "bad_value",
    [
        "*res://scripts/my_assets.gd",
        "uid://aaa",
        "res://addons/nmg_game_dev/nmg_assets.gd",
    ],
)
def test_other_res_path_or_missing_star_is_still_drift(tmp_path: Path, bad_value: str) -> None:
    """AC6 & AC7: different res:// path or missing leading '*' stays drift."""
    game = _make_game(tmp_path)
    _write_uids(game, "uid://aaa", "uid://bbb")
    _replace_autoloads(game, bad_value, "*uid://bbb")

    step = ensure_godot_project("godot_project", game / "project.godot", "UidTest", refresh=False)
    assert step.status == "drift"
    assert "[autoload] NmgAssets" in step.detail
    assert "NmgLaunch" not in step.detail


def test_other_drift_checks_and_missing_autoload_res_form_preserved(tmp_path: Path) -> None:
    """AC8: renderer drift still triggers and a missing autoload is still added as res://."""
    game = _make_game(tmp_path)
    _write_uids(game, "uid://aaa", "uid://bbb")
    project = game / "project.godot"
    text = project.read_text(encoding="utf-8")
    text = text.replace(
        'renderer/rendering_method.mobile="gl_compatibility"',
        'renderer/rendering_method.mobile="mobile"',
    )
    text = text.replace(f"NmgAssets={DRIFT_CHECKED[('autoload', 'NmgAssets')]}\n", "")
    text = text.replace(
        f"NmgLaunch={DRIFT_CHECKED[('autoload', 'NmgLaunch')]}",
        'NmgLaunch="*uid://bbb"',
    )
    project.write_text(text, encoding="utf-8")

    step = ensure_godot_project("godot_project", project, "UidTest", refresh=False)
    assert step.status == "drift"
    assert "[autoload] NmgAssets" in step.detail
    assert "renderer/rendering_method.mobile" in step.detail
    assert "NmgLaunch" not in step.detail
    cfg = parse_config(project.read_text(encoding="utf-8"))
    assert cfg[("autoload", "NmgAssets")] == DRIFT_CHECKED[("autoload", "NmgAssets")]
    assert cfg[("autoload", "NmgLaunch")] == '"*uid://bbb"'
