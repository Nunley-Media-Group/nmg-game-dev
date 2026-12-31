"""Review renders and the texture proof under Blender headless: AC4, AC5, AC7 (SCN004, SCN005).

Renders use a test resolution of 128 px. Each test checks that the user's scene is unchanged.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")

from .contract_fixtures import build_crate, clear_scene, export_crate  # noqa: E402

RESOLUTION = 128
GAP = 16
LABEL_BAND = 40
VIEWS = ("front", "back", "side", "three_quarter")


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    yield
    clear_scene()


@pytest.fixture()
def core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core")


def _scene_state() -> dict[str, Any]:
    scene = bpy.context.scene
    return {
        "scene": scene.name,
        "scenes": sorted(item.name for item in bpy.data.scenes),
        "objects": sorted(obj.name for obj in scene.objects),
        "collections": sorted(collection.name for collection in bpy.data.collections),
        "world": scene.world.name if scene.world is not None else None,
        "camera": scene.camera.name if scene.camera is not None else None,
    }


def _image_size(path: Path) -> tuple[int, int]:
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        return int(image.size[0]), int(image.size[1])
    finally:
        bpy.data.images.remove(image)


def _write_pre_bake_stand_in(path: Path) -> None:
    image = bpy.data.images.new("__test_pre_bake", RESOLUTION, RESOLUTION)
    try:
        image.filepath_raw = str(path)
        image.file_format = "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)


# ---------------------------------------------------------------------------
# AC4 / SCN004: review renders in a known folder
# ---------------------------------------------------------------------------


def test_ac4_review_renders_write_eight_files_and_keep_the_scene(core: Any, tmp_path: Path) -> None:
    build_crate()
    before = _scene_state()

    result = core.render_review("Crate", tmp_path, resolution=RESOLUTION)

    expected = {
        tmp_path / variant / f"Crate_{view}.png"
        for variant in ("desktop", "mobile")
        for view in VIEWS
    }
    assert {Path(path) for path in result["files"]} == expected
    assert all(path.is_file() for path in expected)
    assert all(_image_size(path) == (RESOLUTION, RESOLUTION) for path in expected)
    assert _scene_state() == before


def test_ac4_review_renders_skip_mobile_when_it_is_absent(core: Any, tmp_path: Path) -> None:
    build_crate()
    bpy.data.collections.remove(bpy.data.collections["Crate_Mobile"], do_unlink=True)

    result = core.render_review("Crate", tmp_path, resolution=RESOLUTION)

    assert len(result["files"]) == len(VIEWS)
    assert not (tmp_path / "mobile").exists()


# ---------------------------------------------------------------------------
# AC5 / SCN005: the texture proof sheet
# ---------------------------------------------------------------------------


def test_ac5_proof_sheet_with_pre_bake_has_three_labeled_panels(core: Any, tmp_path: Path) -> None:
    build_crate()
    variant_root = export_crate(tmp_path / "export")
    pre_bake = tmp_path / "pre_bake.png"
    _write_pre_bake_stand_in(pre_bake)
    before = _scene_state()

    result = core.render_texture_proof(
        variant_root / "Desktop",
        tmp_path / "proof",
        pre_bake=pre_bake,
        resolution=RESOLUTION,
    )

    proof = Path(result["proof"])
    assert proof == tmp_path / "proof" / "desktop" / "Crate_proof.png"
    assert proof.is_file()
    width, height = _image_size(proof)
    assert width == 3 * RESOLUTION + 2 * GAP
    assert height == LABEL_BAND + RESOLUTION
    assert _scene_state() == before


def test_ac5_proof_sheet_without_pre_bake_has_two_panels(core: Any, tmp_path: Path) -> None:
    build_crate()
    variant_root = export_crate(tmp_path / "export")

    result = core.render_texture_proof(
        variant_root / "Desktop",
        tmp_path / "proof",
        resolution=RESOLUTION,
    )

    width, _height = _image_size(Path(result["proof"]))
    assert width == 2 * RESOLUTION + GAP


def test_ac5_proof_leaves_no_reimported_datablocks(core: Any, tmp_path: Path) -> None:
    build_crate()
    variant_root = export_crate(tmp_path / "export")
    before_objects = {obj.name for obj in bpy.data.objects}
    before_materials = {material.name for material in bpy.data.materials}

    core.render_texture_proof(variant_root / "Desktop", tmp_path / "proof", resolution=RESOLUTION)

    assert {obj.name for obj in bpy.data.objects} == before_objects
    assert {material.name for material in bpy.data.materials} == before_materials


# ---------------------------------------------------------------------------
# AC7: the operator writes the same files as the direct call
# ---------------------------------------------------------------------------


def test_ac7_render_operator_writes_the_review_files(enabled_addon: str, tmp_path: Path) -> None:
    build_crate()

    result = bpy.ops.nmggamedev.render_review(
        collection_name="Crate",
        out_dir=str(tmp_path),
        resolution=RESOLUTION,
    )

    assert result == {"FINISHED"}
    stored = json.loads(bpy.context.scene.nmg_game_dev.last_result)
    assert len(stored["files"]) == 2 * len(VIEWS)
    assert all(Path(path).is_file() for path in stored["files"])


# ---------------------------------------------------------------------------
# AC4 / AC5 (#394): end-on, macro, fast Workbench clay orthos & comparison sheets
# ---------------------------------------------------------------------------


def _build_collection_with_box(
    name: str, size: float, location: tuple[float, float, float]
) -> bpy.types.Collection:
    import bmesh

    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=location)
    mesh = bpy.data.meshes.new(f"SM_{name}")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(f"SM_{name}", mesh)
    col.objects.link(obj)
    return col


def test_ac4_end_on_and_macro_views_render_and_clean_up(core: Any, tmp_path: Path) -> None:
    build_crate()
    bpy.data.collections.remove(bpy.data.collections["Crate_Mobile"], do_unlink=True)
    before = _scene_state()

    result = core.render_review(
        "Crate",
        tmp_path,
        resolution=RESOLUTION,
        views=("end_on", "macro"),
        engine="WORKBENCH",
        focus_point=(0.0, 0.0, 0.25),
        focus_radius=0.3,
        end_on_axis=(1.0, 0.0, 0.0),
    )

    expected = {
        tmp_path / "desktop" / "Crate_end_on.png",
        tmp_path / "desktop" / "Crate_macro.png",
    }
    assert {Path(p) for p in result["files"]} == expected
    assert all(p.is_file() and _image_size(p) == (RESOLUTION, RESOLUTION) for p in expected)
    assert _scene_state() == before


def test_ac5_clay_orthos_and_comparison_sheet(core: Any, tmp_path: Path) -> None:
    clear_scene()
    _build_collection_with_box("Target", 1.0, (0.0, 0.0, 0.5))
    _build_collection_with_box("Baseline", 0.8, (0.0, 0.0, 0.4))
    _build_collection_with_box("Sibling", 1.2, (3.0, 0.0, 0.6))
    before = _scene_state()

    clay = core.render_clay_orthos(
        "Target",
        tmp_path / "clay",
        resolution=RESOLUTION,
        baseline_collection="Baseline",
        sibling_collection="Sibling",
    )

    assert clay["engine"] == "BLENDER_WORKBENCH"
    assert clay["wireframe"] is False
    assert len(clay["files"]) == 3
    assert len(clay["comparison_sheets"]) == 3
    for path in clay["files"]:
        assert Path(path).is_file()
        assert _image_size(Path(path)) == (RESOLUTION, RESOLUTION)
    for sheet in clay["comparison_sheets"]:
        assert Path(sheet).is_file()
        width, height = _image_size(Path(sheet))
        assert width == 3 * RESOLUTION + 2 * GAP
        assert height == LABEL_BAND + RESOLUTION
    assert _scene_state() == before

    # Wireframe mode produces valid PNGs without leaving temporary datablocks.
    wire = core.render_clay_orthos(
        "Target", tmp_path / "wire", resolution=RESOLUTION, wireframe=True
    )
    assert wire["wireframe"] is True
    assert all(Path(p).is_file() for p in wire["files"])
    assert _scene_state() == before


def test_render_rejects_cycles_and_unknown_view(core: Any, tmp_path: Path) -> None:
    build_crate()
    with pytest.raises(core.ContractError) as eng_err:
        core.render_review("Crate", tmp_path, resolution=RESOLUTION, engine="CYCLES")
    assert eng_err.value.code == "render.unknown_engine"

    with pytest.raises(core.ContractError) as view_err:
        core.render_review("Crate", tmp_path, resolution=RESOLUTION, views=("isometric",))
    assert view_err.value.code == "render.unknown_view"

    with pytest.raises(core.ContractError) as axis_err:
        core.render_review(
            "Crate", tmp_path, resolution=RESOLUTION, views=("end_on",), end_on_axis=(0, 0, 0)
        )
    assert axis_err.value.code == "render.invalid_axis"

    with pytest.raises(core.ContractError) as focus_err:
        core.render_review(
            "Crate", tmp_path, resolution=RESOLUTION, views=("macro",), focus_point=(0.0, 0.0)
        )
    assert focus_err.value.code == "render.invalid_focus_point"


def test_render_clay_orthos_fails_before_writing_when_baseline_missing(
    core: Any, tmp_path: Path
) -> None:
    clear_scene()
    _build_collection_with_box("Target", 1.0, (0.0, 0.0, 0.5))
    out_dir = tmp_path / "clay_missing"

    with pytest.raises(core.ContractError) as err:
        core.render_clay_orthos(
            "Target", out_dir, resolution=RESOLUTION, baseline_collection="NoSuchBaseline"
        )
    assert err.value.code == "render.asset_missing"
    assert not out_dir.exists() or list(out_dir.iterdir()) == []
