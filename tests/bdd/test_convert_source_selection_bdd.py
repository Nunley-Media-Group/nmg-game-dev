"""BDD tests for selecting the convert source .blend containing the asset collection (#311)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.convert.plan import AssetItem, discover

FEATURE = "convert_source_selection.feature"


def _setup_hero(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "consumer"
    sidecar = root / "Content" / "Characters" / "Hero" / "Mobile" / "nmg-asset.json"
    sidecar.parent.mkdir(parents=True)
    sidecar.write_text(json.dumps({"class": "character"}), encoding="utf-8")
    stale = root / "SourceArt" / "Characters" / "HERO.blend"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"blend")
    rigged = root / "SourceArt" / "Characters" / "hero_rigged.blend"
    rigged.write_bytes(b"blend")
    return root, stale, rigged


@pytest.fixture()
def ctx(tmp_path: Path) -> dict[str, Any]:
    root, stale, rigged = _setup_hero(tmp_path)
    return {"root": root, "stale": stale, "rigged": rigged, "collections": {}}


@scenario(
    FEATURE,
    "Rigged candidate containing the collection beats a stale exact-name file (AC1)",
)
def test_ac1_selects_rigged_with_collection() -> None:
    pass


@scenario(
    FEATURE,
    "No candidate containing the collection reports source_collection_missing (AC3)",
)
def test_ac3_none_has_collection() -> None:
    pass


@scenario(
    FEATURE,
    "Multiple candidates containing the collection stay ambiguous (AC5)",
)
def test_ac5_multiple_have_collection() -> None:
    pass


@given("a consumer with Hero sidecar, stale HERO.blend, and hero_rigged.blend containing Hero")
def given_rigged_has_hero(ctx: dict[str, Any]) -> None:
    ctx["collections"] = {
        ctx["stale"]: frozenset({"Old"}),
        ctx["rigged"]: frozenset({"Hero", "Rig"}),
    }


@given(
    "a consumer with Hero sidecar, HERO.blend, and hero_rigged.blend where neither contains Hero"
)
def given_neither_has_hero(ctx: dict[str, Any]) -> None:
    ctx["collections"] = {
        ctx["stale"]: frozenset({"Old"}),
        ctx["rigged"]: frozenset({"Other"}),
    }


@given("a consumer with Hero sidecar, HERO.blend, and hero_rigged.blend where both contain Hero")
def given_both_have_hero(ctx: dict[str, Any]) -> None:
    ctx["collections"] = {
        ctx["stale"]: frozenset({"Hero"}),
        ctx["rigged"]: frozenset({"Hero"}),
    }


@when("conversion planning discovers assets")
def when_discover(ctx: dict[str, Any]) -> None:
    collections: dict[Path, frozenset[str]] = ctx["collections"]
    plan = discover(ctx["root"], list_collections=collections.__getitem__)
    ctx["hero"] = next(item for item in plan.assets if item.name == "Hero")


@then("Hero selects hero_rigged.blend with no error")
def then_selects_rigged(ctx: dict[str, Any]) -> None:
    hero: AssetItem = ctx["hero"]
    assert hero.problem is None
    assert hero.source == ctx["rigged"]


@then("Hero fails with convert.source_collection_missing naming both candidates")
def then_collection_missing(ctx: dict[str, Any]) -> None:
    hero: AssetItem = ctx["hero"]
    assert hero.source is None
    assert hero.problem is not None
    assert hero.problem.code == "convert.source_collection_missing"
    assert "SourceArt/Characters/HERO.blend" in hero.problem.message
    assert "SourceArt/Characters/hero_rigged.blend" in hero.problem.message


@then("Hero fails with convert.source_ambiguous naming both candidates")
def then_ambiguous(ctx: dict[str, Any]) -> None:
    hero: AssetItem = ctx["hero"]
    assert hero.source is None
    assert hero.problem is not None
    assert hero.problem.code == "convert.source_ambiguous"
    assert "SourceArt/Characters/HERO.blend" in hero.problem.message
    assert "SourceArt/Characters/hero_rigged.blend" in hero.problem.message
