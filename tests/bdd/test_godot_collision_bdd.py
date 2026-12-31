# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for godot_collision.feature (issue #314, AC1-AC6, FR6)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from nmg_game_dev.convert.plan import AssetItem
from nmg_game_dev.convert.runner import default_finalize
from nmg_game_dev.finalize import finalize_asset
from nmg_game_dev.godot.collision import SIMPLE_CONVEX_SHAPE_TYPE, TRIMESH_SHAPE_TYPE
from nmg_game_dev.godot.import_asset import import_variants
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


@scenario(
    FEATURE,
    "Per-asset collision none strips stale physics keys and passes verification",
)
def test_391_ac1_collision_none_strips_physics() -> None:
    """#391 AC1: collision none strips stale physics keys and passes with count 0."""


@scenario(
    FEATURE,
    "Per-asset convex and trimesh overrides apply across classes",
)
def test_391_ac2_convex_and_trimesh_overrides() -> None:
    """#391 AC2: convex and trimesh overrides apply across asset classes."""


@scenario(
    FEATURE,
    "Per-asset collision override precedence follows request > sidecar > nmg-budgets.json > class default",
)
def test_391_ac3_precedence() -> None:
    """#391 AC3: precedence request > sidecar > nmg-budgets.json > class default."""


@scenario(
    FEATURE,
    "Changing nmg-budgets.json collision override invalidates only import_godot",
)
def test_391_ac3_cache_invalidation() -> None:
    """#391 AC3: nmg-budgets.json asset collision override invalidates only import_godot."""


@scenario(
    FEATURE,
    "Invalid collision override values fail fast without modifying .glb.import or running Godot",
)
def test_391_ac4_invalid_overrides_fail_fast() -> None:
    """#391 AC4: invalid collision values fail fast listing none, convex, trimesh."""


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
    godot = FinalizeGodot(ctx["tmp"] / "game", collision_edits=ctx["collision_edits"])
    if ctx.get("override_source") in ("nmg-asset.json", "nmg-variants.json"):
        asset_root = request.export_root / request.category / request.collection
        variants_sidecar = json.loads(
            (asset_root / "nmg-variants.json").read_text(encoding="utf-8")
        )
        folders = {variant: asset_root / variant for variant in ("Desktop", "Mobile")}
        try:
            imports = import_variants(
                godot,
                ctx["tmp"] / "game",
                name=request.collection,
                variant_dirs=folders,
                sidecar=variants_sidecar,
                asset_class=request.asset_class,
                collision_override=request.collision,
                budgets_path=request.budgets_path,
            )
            ctx["result"] = type(
                "_Result",
                (),
                {
                    "steps": [
                        type(
                            "_Step",
                            (),
                            {"step": "import_godot", "outputs": {"imports": imports}},
                        )()
                    ]
                },
            )()
            ctx["error"] = None
        except PipelineError as error:
            ctx["error"] = error
        return

    runner = (
        TerrainStepRunner(request) if request.asset_class == "terrain" else FakeStepRunner(request)
    )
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


# --- Issue #391: per-asset collision policy overrides ---


def _write_stale_import(folder: Path, name: str, uid: str = "uid://stale") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.glb.import"
    path.write_text(
        f'[remap]\n\nimporter="scene"\nuid="{uid}"\n\n'
        "[params]\n\n"
        "_subresources={\n"
        '  "nodes": {\n'
        f'    "PATH:{name}": {{\n'
        '      "generate/physics": true,\n'
        '      "physics/body_type": 0,\n'
        '      "physics/layer": 2,\n'
        '      "physics/shape_type": 1\n'
        "    }\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    return path


def _seed_asset_files(
    request: FinalizeRequest,
    *,
    variant_collision: str | None = None,
    variants_sidecar_collision: str | None = None,
) -> None:
    asset_root = request.export_root / request.category / request.collection
    asset_root.mkdir(parents=True, exist_ok=True)
    variants_payload: dict[str, Any] = {
        "name": request.collection,
        "category": request.category,
        "class": request.asset_class,
        "rigged": False,
        "desktop": {"glb": f"Desktop/{request.collection}.glb"},
        "mobile": {"glb": f"Mobile/{request.collection}.glb"},
    }
    if variants_sidecar_collision is not None:
        variants_payload["collision"] = variants_sidecar_collision
    (asset_root / "nmg-variants.json").write_text(json.dumps(variants_payload), encoding="utf-8")
    for variant in ("Desktop", "Mobile"):
        folder = asset_root / variant
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{request.collection}.glb").write_bytes(b"glb")
        sidecar: dict[str, Any] = {
            "class": request.asset_class,
            "tris": 12,
            "max_texture_px": 1024,
            "materials": 1,
            "meshes": asset_meshes(request.collection, variant),
        }
        if variant_collision is not None:
            sidecar["collision"] = variant_collision
        (folder / "nmg-asset.json").write_text(json.dumps(sidecar), encoding="utf-8")


@given(
    parsers.parse(
        'a "{asset_class}" asset "{category}/{name}" with stale physics in .glb.import and collision "{policy}" via "{source}"'
    )
)
def _asset_with_stale_physics_and_override(
    ctx: dict[str, Any],
    asset_class: str,
    category: str,
    name: str,
    policy: str,
    source: str,
) -> None:
    tmp_path: Path = ctx["tmp"]
    blend = tmp_path / f"{name}.blend"
    blend.write_bytes(b"authored")
    budgets_path: Path | None = None
    if source == "nmg-budgets.json":
        budgets_path = tmp_path / "nmg-budgets.json"
        budgets_path.write_text(
            json.dumps({"assets": {f"{category}/{name}": {"collision": policy}}}),
            encoding="utf-8",
        )
    request = FinalizeRequest(
        collection=name,
        category=category,
        asset_class=cast(AssetClass, asset_class),
        export_root=tmp_path / "game" / "assets",
        blend=blend,
        budgets_path=budgets_path,
        collision=cast(Any, policy) if source == "request" else None,
    )
    ctx["request"] = request
    ctx["override_source"] = source
    ctx["override_policy"] = policy
    for variant in ("Desktop", "Mobile"):
        folder = request.export_root / category / name / variant
        _write_stale_import(folder, name, uid="uid://stale")
    _seed_asset_files(
        request,
        variant_collision=policy if source == "nmg-asset.json" else None,
        variants_sidecar_collision=policy if source == "nmg-variants.json" else None,
    )


@then("both variants strip physics keys from .glb.import and preserve uid")
def _check_physics_stripped(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    request: FinalizeRequest = ctx["request"]
    for variant in ("Desktop", "Mobile"):
        text = (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        ).read_text(encoding="utf-8")
        assert 'uid="uid://stale"' in text
        assert "generate/physics" not in text
        assert "physics/" not in text
        assert "_subresources={}" in text


@given(
    parsers.parse(
        'an asset "{name}" finalized with asset_class "{asset_class}" and collision override "{policy}"'
    )
)
def _asset_with_override(ctx: dict[str, Any], name: str, asset_class: str, policy: str) -> None:
    request = _make_request(ctx["tmp"], name, asset_class)
    ctx["request"] = request.model_copy(update={"collision": policy})


@given(
    parsers.parse(
        'a "{asset_class}" asset "{category}/{name}" with nmg-budgets.json collision "{budget_policy}", sidecar collision "{sidecar_policy}", and request collision "{request_policy}"'
    )
)
def _asset_precedence(
    ctx: dict[str, Any],
    asset_class: str,
    category: str,
    name: str,
    budget_policy: str,
    sidecar_policy: str,
    request_policy: str,
) -> None:
    tmp_path: Path = ctx["tmp"]
    blend = tmp_path / f"{name}.blend"
    blend.write_bytes(b"authored")
    budgets_path = tmp_path / "nmg-budgets.json"
    budgets_path.write_text(
        json.dumps({"assets": {f"{category}/{name}": {"collision": budget_policy}}}),
        encoding="utf-8",
    )
    request = FinalizeRequest(
        collection=name,
        category=category,
        asset_class=cast(AssetClass, asset_class),
        export_root=tmp_path / "game" / "assets",
        blend=blend,
        budgets_path=budgets_path,
        collision=cast(Any, request_policy),
    )
    ctx["request"] = request
    _seed_asset_files(
        request,
        variant_collision=sidecar_policy,
        variants_sidecar_collision=sidecar_policy,
    )


@given(
    parsers.parse(
        'a finalized "{asset_class}" asset "{category}/{name}" with no collision override'
    )
)
def _finalized_asset_without_override(
    ctx: dict[str, Any], asset_class: str, category: str, name: str
) -> None:
    tmp_path: Path = ctx["tmp"]
    blend = tmp_path / f"{name}.blend"
    blend.write_bytes(b"authored")
    budgets_path = tmp_path / "nmg-budgets.json"
    budgets_path.write_text("{}", encoding="utf-8")
    request = FinalizeRequest(
        collection=name,
        category=category,
        asset_class=cast(AssetClass, asset_class),
        export_root=tmp_path / "game" / "assets",
        blend=blend,
        budgets_path=budgets_path,
    )
    runner = FakeStepRunner(request)
    godot = FinalizeGodot(tmp_path / "game")
    first = finalize(
        request,
        cache_dir=tmp_path / "cache",
        runner=runner,
        job_dir=tmp_path / "job-1",
        clients=FinalizeClients(godot=godot),
    )
    assert _import_outputs(first)["imports"]["Desktop"]["collision"] == {
        "shape_type": "ConvexPolygonShape3D",
        "count": 1,
    }
    ctx["request"] = request
    ctx["budgets_path"] = budgets_path


@when(
    parsers.parse(
        'nmg-budgets.json adds collision "{policy}" for "{category}/{name}" and finalize re-runs without force'
    )
)
def _update_budget_and_rerun(ctx: dict[str, Any], policy: str, category: str, name: str) -> None:
    tmp_path: Path = ctx["tmp"]
    ctx["budgets_path"].write_text(
        json.dumps({"assets": {f"{category}/{name}": {"collision": policy}}}),
        encoding="utf-8",
    )
    request: FinalizeRequest = ctx["request"]
    runner = FakeStepRunner(request)
    godot = FinalizeGodot(tmp_path / "game")
    ctx["second"] = finalize(
        request,
        cache_dir=tmp_path / "cache",
        runner=runner,
        job_dir=tmp_path / "job-2",
        clients=FinalizeClients(godot=godot),
    )
    ctx["runner"] = runner


@then(
    "upstream Blender steps remain cache hits while import_godot misses cache and reports no collision with count 0"
)
def _check_only_import_missed(ctx: dict[str, Any]) -> None:
    by_step = {step.step: step.cache_hit for step in ctx["second"].steps}
    for name in ("validate", "bake", "variants", "export", "reimport"):
        assert by_step[name] is True, f"expected {name} to hit cache"
    assert by_step["import_godot"] is False
    # export_anims always probes the rig on every run; no mesh Blender step ran.
    assert ctx["runner"].steps_run() == ["export_anims"]
    imports = _import_outputs(ctx["second"])["imports"]
    for variant in ("Desktop", "Mobile"):
        assert imports[variant]["collision"] == {"shape_type": None, "count": 0}


@given(
    parsers.parse('a "{asset_class}" asset "{category}/{name}" with an existing .glb.import file')
)
def _asset_with_existing_import(
    ctx: dict[str, Any], asset_class: str, category: str, name: str
) -> None:
    tmp_path: Path = ctx["tmp"]
    blend = tmp_path / f"{name}.blend"
    blend.write_bytes(b"authored")
    request = FinalizeRequest(
        collection=name,
        category=category,
        asset_class=cast(AssetClass, asset_class),
        export_root=tmp_path / "game" / "assets",
        blend=blend,
    )
    ctx["request"] = request
    ctx["import_before"] = {}
    for variant in ("Desktop", "Mobile"):
        folder = request.export_root / category / name / variant
        path = _write_stale_import(folder, name, uid="uid://untouched")
        ctx["import_before"][variant] = path.read_text(encoding="utf-8")
    _seed_asset_files(request)


@when("invalid collision overrides are validated in nmg-budgets.json, sidecars, and requests")
def _validate_invalid_sources(ctx: dict[str, Any]) -> None:
    tmp_path: Path = ctx["tmp"]
    request: FinalizeRequest = ctx["request"]
    asset_root = request.export_root / request.category / request.collection
    folders = {variant: asset_root / variant for variant in ("Desktop", "Mobile")}
    godot = FinalizeGodot(tmp_path / "game")
    failures: list[str] = []

    # 1. nmg-budgets.json invalid string and boolean
    for bad in ("mesh", True):
        budgets_path = tmp_path / "bad-budgets.json"
        budgets_path.write_text(
            json.dumps(
                {"assets": {f"{request.category}/{request.collection}": {"collision": bad}}}
            ),
            encoding="utf-8",
        )
        with pytest.raises(PipelineError) as info:
            import_variants(
                godot,
                tmp_path / "game",
                name=request.collection,
                variant_dirs=folders,
                asset_class=request.asset_class,
                budgets_path=budgets_path,
            )
        failures.append(f"{info.value.message} {info.value.remediation}")

    # 2. nmg-variants.json invalid
    with pytest.raises(PipelineError) as info:
        import_variants(
            godot,
            tmp_path / "game",
            name=request.collection,
            variant_dirs=folders,
            sidecar={"class": request.asset_class, "collision": "mesh"},
            asset_class=request.asset_class,
        )
    failures.append(f"{info.value.message} {info.value.remediation}")

    # 3. nmg-asset.json invalid
    desktop_sidecar = folders["Desktop"] / "nmg-asset.json"
    saved = desktop_sidecar.read_text(encoding="utf-8")
    parsed = json.loads(saved)
    parsed["collision"] = True
    desktop_sidecar.write_text(json.dumps(parsed), encoding="utf-8")
    with pytest.raises(PipelineError) as info:
        import_variants(
            godot,
            tmp_path / "game",
            name=request.collection,
            variant_dirs=folders,
            asset_class=request.asset_class,
        )
    desktop_sidecar.write_text(saved, encoding="utf-8")
    failures.append(f"{info.value.message} {info.value.remediation}")

    # 4. MCP request invalid
    mcp_res = finalize_asset(
        collection=request.collection,
        category=request.category,
        asset_class=request.asset_class,
        export_root=str(request.export_root),
        collision="mesh",
    )
    failures.append(f"{mcp_res['error']['message']} {mcp_res['error']['remediation']}")

    ctx["failures"] = failures
    ctx["godot_calls"] = list(godot.calls)


@then(
    "every source fails immediately listing allowed values none, convex, and trimesh without modifying .glb.import or running Godot"
)
def _check_all_invalid_failed(ctx: dict[str, Any]) -> None:
    assert len(ctx["failures"]) == 5
    for text in ctx["failures"]:
        for allowed in ("none", "convex", "trimesh"):
            assert allowed in text, text
    assert ctx["godot_calls"] == []
    request: FinalizeRequest = ctx["request"]
    for variant in ("Desktop", "Mobile"):
        path = (
            request.export_root
            / request.category
            / request.collection
            / variant
            / f"{request.collection}.glb.import"
        )
        assert path.read_text(encoding="utf-8") == ctx["import_before"][variant]
