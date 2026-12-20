# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for godot_collision.feature (issue #314, AC1-AC6, FR6)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from nmg_game_dev.convert.plan import AssetItem
from nmg_game_dev.convert.runner import default_finalize
from nmg_game_dev.godot.collision import SIMPLE_CONVEX_SHAPE_TYPE, TRIMESH_SHAPE_TYPE
from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, finalize
from nmg_game_dev.pipeline.errors import PipelineError
from nmg_game_dev.pipeline.request import AssetClass
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot, TerrainStepRunner, asset_meshes

FEATURE = "godot_collision.feature"


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"tmp": tmp_path, "collision_edits": {}, "error": None}


@scenario(FEATURE, "Environment pieces import with concave collision")
def test_ac1_environment_piece_concave() -> None:
    """AC1: environment_piece imports with ConcavePolygonShape3D."""


@scenario(FEATURE, "Props import with convex collision")
def test_ac2_props_convex() -> None:
    """AC2: small_prop, standard_prop, hero_prop import with ConvexPolygonShape3D."""


@scenario(FEATURE, "Characters generate no collision shapes")
def test_ac3_character_no_collision() -> None:
    """AC3: character generates no collision shapes."""


@scenario(FEATURE, "Terrain keeps its HeightMapShape3D collision")
def test_ac3_terrain_unchanged() -> None:
    """AC3: terrain keeps HeightMapShape3D collision."""


@scenario(FEATURE, "Collision does not disturb mesh verification")
def test_ac4_mesh_verification_unchanged() -> None:
    """AC4: mesh names, tris, material_slots, bounds match nmg-asset.json."""


@scenario(FEATURE, "Missing collision fails with import_godot.collision_mismatch")
def test_ac5_missing_collision_fails() -> None:
    """AC5: missing collision fails with import_godot.collision_mismatch."""


@scenario(FEATURE, "Upgrading a legacy import rewrites .glb.import and rerunning hits cache")
def test_fr6_upgrade_and_cache_hit() -> None:
    """FR6: legacy .glb.import rewritten; matching rerun hits cache."""


@scenario(
    FEATURE,
    "convert-to-godot passes asset_class so converted assets inherit per-class collision",
)
def test_ac6_convert_passes_asset_class() -> None:
    """AC6: default_finalize forwards asset_class to finalize."""


def _make_request(tmp_path: Path, name: str, asset_class: str) -> FinalizeRequest:
    blend = tmp_path / f"{name}.blend"
    blend.write_bytes(b"authored")
    category = "Terrain" if asset_class == "terrain" else "Props"
    return FinalizeRequest(
        collection=name,
        category=category,
        asset_class=cast(AssetClass, asset_class),
        export_root=tmp_path / "game" / "assets",
        blend=blend,
    )


def _import_outputs(result: Any) -> dict[str, Any]:
    outputs: dict[str, Any] = next(
        step.outputs for step in result.steps if step.step == "import_godot"
    )
    return outputs


@given(parsers.parse('an asset "{name}" finalized with asset_class "{asset_class}"'))
def _asset(ctx: dict[str, Any], name: str, asset_class: str) -> None:
    ctx["request"] = _make_request(ctx["tmp"], name, asset_class)


@given(
    parsers.parse(
        'an asset "{name}" finalized with asset_class "{asset_class}" and a legacy .glb.import without collision'
    )
)
def _legacy_asset(ctx: dict[str, Any], name: str, asset_class: str) -> None:
    request = _make_request(ctx["tmp"], name, asset_class)
    ctx["request"] = request
    for variant in ("Desktop", "Mobile"):
        folder = request.export_root / request.category / name / variant
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.glb.import").write_text(
            '[remap]\n\nimporter="scene"\nuid="uid://legacy"\n\n[params]\n\n_subresources={}\n',
            encoding="utf-8",
        )


@given(parsers.parse('the Mobile import produces no collision shape for "{name}"'))
def _no_mobile_collision(ctx: dict[str, Any], name: str) -> None:
    ctx["collision_edits"]["Mobile"] = lambda _entries: []


@when("finalize runs the import_godot step")
def _run_import(ctx: dict[str, Any]) -> None:
    request: FinalizeRequest = ctx["request"]
    runner = (
        TerrainStepRunner(request) if request.asset_class == "terrain" else FakeStepRunner(request)
    )
    godot = FinalizeGodot(ctx["tmp"] / "game", collision_edits=ctx["collision_edits"])
    try:
        ctx["result"] = finalize(
            request,
            cache_dir=ctx["tmp"] / "cache",
            runner=runner,
            job_dir=ctx["tmp"] / "job",
            clients=FinalizeClients(godot=godot),
        )
        ctx["error"] = None
    except PipelineError as error:
        ctx["error"] = error


@when("finalize runs the import_godot step twice")
def _run_import_twice(ctx: dict[str, Any]) -> None:
    request: FinalizeRequest = ctx["request"]
    runner = FakeStepRunner(request)
    godot = FinalizeGodot(ctx["tmp"] / "game")
    ctx["first"] = finalize(
        request,
        cache_dir=ctx["tmp"] / "cache",
        runner=runner,
        job_dir=ctx["tmp"] / "job-1",
        clients=FinalizeClients(godot=godot),
    )
    ctx["after_first"] = {
        variant: (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        ).read_text(encoding="utf-8")
        for variant in ("Desktop", "Mobile")
    }
    ctx["second"] = finalize(
        request,
        cache_dir=ctx["tmp"] / "cache",
        runner=runner,
        job_dir=ctx["tmp"] / "job-2",
        clients=FinalizeClients(godot=godot),
    )


@then(parsers.parse("both variants configure {shape_class} collision in .glb.import"))
def _check_import_settings(ctx: dict[str, Any], shape_class: str) -> None:
    assert ctx["error"] is None, ctx["error"]
    expected_type = (
        TRIMESH_SHAPE_TYPE if shape_class == "ConcavePolygonShape3D" else SIMPLE_CONVEX_SHAPE_TYPE
    )
    request: FinalizeRequest = ctx["request"]
    for variant in ("Desktop", "Mobile"):
        path = (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        )
        text = path.read_text(encoding="utf-8")
        assert f'"PATH:{request.collection}"' in text
        assert '"generate/physics": true' in text
        assert '"physics/body_type": 0' in text
        assert f'"physics/shape_type": {expected_type}' in text


@then(
    parsers.parse(
        "the step result reports {shape_class} collision with count {count:d} per variant"
    )
)
def _check_result_collision(ctx: dict[str, Any], shape_class: str, count: int) -> None:
    expected = None if shape_class == "no" else shape_class
    imports = _import_outputs(ctx["result"])["imports"]
    for variant in ("Desktop", "Mobile"):
        assert imports[variant]["collision"] == {"shape_type": expected, "count": count}


@then("neither variant has collision physics configured in .glb.import")
def _no_collision_settings(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    request: FinalizeRequest = ctx["request"]
    for variant in ("Desktop", "Mobile"):
        path = (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        )
        assert not path.exists()


@then(
    "both variant scenes contain HeightMapShape3D collision and no .glb.import collision settings"
)
def _check_terrain(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    request: FinalizeRequest = ctx["request"]
    for variant in ("Desktop", "Mobile"):
        folder = request.export_root / request.category / request.collection / variant
        scene = (folder / f"{request.collection}.tscn").read_text(encoding="utf-8")
        assert 'type="HeightMapShape3D"' in scene
        assert not list(folder.glob("*.glb.import"))


@then("the mesh names, triangle counts, material slots, and bounds match nmg-asset.json unchanged")
def _check_meshes_unchanged(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    request: FinalizeRequest = ctx["request"]
    imports = _import_outputs(ctx["result"])["imports"]
    for variant in ("Desktop", "Mobile"):
        assert imports[variant]["meshes"] == asset_meshes(request.collection, variant)


@then(
    parsers.parse(
        'it fails with import_godot.collision_mismatch naming "{variant}", "{mesh}", "{expected}", and "{imported}"'
    )
)
def _check_mismatch(
    ctx: dict[str, Any], variant: str, mesh: str, expected: str, imported: str
) -> None:
    error = ctx["error"]
    assert isinstance(error, PipelineError)
    assert error.code == "import_godot.collision_mismatch"
    for fragment in (variant, mesh, expected, imported):
        assert fragment in error.message


@then("the remediation instructs rerunning import_godot with force")
def _check_remediation(ctx: dict[str, Any]) -> None:
    error: PipelineError = ctx["error"]
    assert "import_godot" in error.remediation
    assert "force" in error.remediation


@then(parsers.parse("the first run rewrites .glb.import with {shape_class} collision"))
def _check_upgraded(ctx: dict[str, Any], shape_class: str) -> None:
    first_step = next(step for step in ctx["first"].steps if step.step == "import_godot")
    assert first_step.cache_hit is False
    expected_type = (
        TRIMESH_SHAPE_TYPE if shape_class == "ConcavePolygonShape3D" else SIMPLE_CONVEX_SHAPE_TYPE
    )
    for variant in ("Desktop", "Mobile"):
        text = ctx["after_first"][variant]
        assert 'uid="uid://legacy"' in text
        assert f'"physics/shape_type": {expected_type}' in text


@then("the second run hits the cache and leaves .glb.import unchanged")
def _check_second_cache_hit(ctx: dict[str, Any]) -> None:
    request: FinalizeRequest = ctx["request"]
    second_step = next(step for step in ctx["second"].steps if step.step == "import_godot")
    assert second_step.cache_hit is True
    for variant in ("Desktop", "Mobile"):
        path = (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        )
        assert path.read_text(encoding="utf-8") == ctx["after_first"][variant]


@given(parsers.parse('a convert-to-godot AssetItem "{name}" with asset_class "{asset_class}"'))
def _convert_item(ctx: dict[str, Any], name: str, asset_class: str) -> None:
    blend = ctx["tmp"] / f"{name}.blend"
    blend.write_bytes(b"blend")
    ctx["item"] = AssetItem(
        category="Environment",
        name=name,
        source=blend,
        asset_class=asset_class,
    )


@when("default_finalize runs for the item")
def _run_default_finalize(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def _fake_finalize(request: FinalizeRequest) -> dict[str, str]:
        captured["request"] = request
        return {"ok": "yes"}

    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", _fake_finalize)
    default_finalize(ctx["item"], ctx["tmp"] / "game" / "assets")
    ctx["captured"] = captured["request"]


@then(parsers.parse('finalize receives asset_class "{asset_class}"'))
def _check_forwarded_class(ctx: dict[str, Any], asset_class: str) -> None:
    request: FinalizeRequest = ctx["captured"]
    assert request.asset_class == asset_class
