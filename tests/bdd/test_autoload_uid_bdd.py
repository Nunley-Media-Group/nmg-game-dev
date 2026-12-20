"""BDD scenarios for uid:// autoload acceptance in onboarding (#328)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.onboard.godot import ADDON_REL, DRIFT_CHECKED, ensure_godot_project

scenarios("autoload_uid.feature")


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    game = tmp_path / "game"
    project = game / "project.godot"
    ensure_godot_project("godot_project", project, "UidBdd", refresh=False)
    addon = game / ADDON_REL
    addon.mkdir(parents=True, exist_ok=True)
    return {"game": game, "project": project, "addon": addon}


def _set_autoloads(project: Path, assets: str, launch: str) -> str:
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


@given("an onboarded Godot project with uid sidecars matching its uid:// autoload entries")
def _matching_uids(ctx: dict[str, Any]) -> None:
    (ctx["addon"] / "nmg_assets.gd.uid").write_text("uid://aaa\n", encoding="utf-8")
    (ctx["addon"] / "nmg_launch.gd.uid").write_text("uid://bbb\n", encoding="utf-8")
    ctx["before"] = _set_autoloads(ctx["project"], "*uid://aaa", "*uid://bbb")


@when("onboarding checks project.godot without refresh and with refresh")
def _check_twice(ctx: dict[str, Any]) -> None:
    ctx["plain"] = ensure_godot_project("godot_project", ctx["project"], "UidBdd", refresh=False)
    ctx["refresh"] = ensure_godot_project("godot_project", ctx["project"], "UidBdd", refresh=True)


@then("godot_project reports unchanged and preserves the uid:// entries")
def _assert_unchanged(ctx: dict[str, Any]) -> None:
    assert ctx["plain"].status == "unchanged"
    assert ctx["refresh"].status == "unchanged"
    assert ctx["project"].read_text(encoding="utf-8") == ctx["before"]


@given("an onboarded Godot project whose NmgAssets uses another script's uid://")
def _mismatched_uid(ctx: dict[str, Any]) -> None:
    (ctx["addon"] / "nmg_assets.gd.uid").write_text("uid://aaa\n", encoding="utf-8")
    (ctx["addon"] / "nmg_launch.gd.uid").write_text("uid://bbb\n", encoding="utf-8")
    _set_autoloads(ctx["project"], "*uid://bbb", "*uid://bbb")


@when("onboarding checks project.godot without refresh")
def _check_once(ctx: dict[str, Any]) -> None:
    ctx["step"] = ensure_godot_project("godot_project", ctx["project"], "UidBdd", refresh=False)


@then("godot_project reports drift naming NmgAssets")
def _assert_drift_assets(ctx: dict[str, Any]) -> None:
    assert ctx["step"].status == "drift"
    assert "[autoload] NmgAssets" in ctx["step"].detail
    assert "NmgLaunch" not in ctx["step"].detail


@then("running with refresh restores NmgAssets to its res:// path")
def _assert_refresh_restores(ctx: dict[str, Any]) -> None:
    res = ensure_godot_project("godot_project", ctx["project"], "UidBdd", refresh=True)
    assert res.status == "refreshed"
    cfg = parse_config(ctx["project"].read_text(encoding="utf-8"))
    assert cfg[("autoload", "NmgAssets")] == DRIFT_CHECKED[("autoload", "NmgAssets")]
    assert cfg[("autoload", "NmgLaunch")] == '"*uid://bbb"'


@given("an onboarded Godot project with a uid:// NmgAssets and no sidecar file")
def _missing_sidecar(ctx: dict[str, Any]) -> None:
    (ctx["addon"] / "nmg_launch.gd.uid").write_text("uid://bbb\n", encoding="utf-8")
    _set_autoloads(ctx["project"], "*uid://aaa", "*uid://bbb")


@given("an onboarded Godot project whose NmgAssets uid:// value lacks a leading asterisk")
def _missing_star(ctx: dict[str, Any]) -> None:
    (ctx["addon"] / "nmg_assets.gd.uid").write_text("uid://aaa\n", encoding="utf-8")
    (ctx["addon"] / "nmg_launch.gd.uid").write_text("uid://bbb\n", encoding="utf-8")
    _set_autoloads(ctx["project"], "uid://aaa", "*uid://bbb")
