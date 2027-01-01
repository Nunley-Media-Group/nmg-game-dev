"""Live Blender headless tests for #390: UV-preserving welding, hole fill, and boundary gate.

Run with scripts/run-blender-tests.sh tests/blender/test_reduce_welded.py. Under plain CPython
the module is skipped.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")
bmesh = pytest.importorskip("bmesh")

from .contract_fixtures import clear_scene  # noqa: E402 -- after importorskip("bpy")
from .reduce_fixtures import reduce_budgets_file, scene_snapshot  # noqa: E402 -- after importorskip


@pytest.fixture(autouse=True)
def _isolated_scene(enabled_addon: str) -> Iterator[None]:
    del enabled_addon
    clear_scene()
    yield
    clear_scene()


@pytest.fixture()
def reduce_core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.reduce_core")


@pytest.fixture()
def decimate(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.reduce_core.decimate")


@pytest.fixture()
def geometry(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core.geometry")


def _new_asset_with_mesh(
    name: str,
    mesh: bpy.types.Mesh,
    *,
    open_sheet: bool = False,
) -> bpy.types.Object:
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    material = bpy.data.materials.new(f"M_{name}_Authored")
    material.use_nodes = True
    mesh.materials.append(material)
    obj = bpy.data.objects.new(f"SM_{name}", mesh)
    if open_sheet:
        obj["nmg_open_sheet"] = True
    collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


def _subdivided_cube_with_holes(
    name: str, *, cuts: int = 8, remove_every: int = 0
) -> bpy.types.Mesh:
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.0, 0.5))
        if remove_every > 0:
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=list(bm.faces)[::remove_every], context="FACES_ONLY")
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        return mesh
    finally:
        bm.free()


# ---------------------------------------------------------------------------
# AC1: quantized welding preserves per-loop UVs before quadric decimation
# ---------------------------------------------------------------------------


def test_ac1_quantized_weld_preserves_loop_uvs_and_stays_manifold(
    decimate: Any, geometry: Any
) -> None:
    # Build a closed subdivided cube, assign distinct UV islands per face, then split every edge
    # so every seam vertex is duplicated (matching a glTF/Meshy UV-split import).
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=4, use_grid_fill=True)
        uv_layer = bm.loops.layers.uv.new("UVMap")
        for face_idx, face in enumerate(bm.faces):
            u_off = (face_idx % 8) * 0.1
            v_off = (face_idx // 8) * 0.05
            for corner_idx, loop in enumerate(face.loops):
                loop[uv_layer].uv = (
                    u_off + (0.08 if corner_idx in (1, 2) else 0.0),
                    v_off + (0.04 if corner_idx in (2, 3) else 0.0),
                )
        bmesh.ops.split_edges(bm, edges=bm.edges[:])
        mesh = bpy.data.meshes.new("SplitCube")
        bm.to_mesh(mesh)
    finally:
        bm.free()

    uv_data = mesh.uv_layers["UVMap"].data
    expected_uvs = [
        sorted(
            (round(uv_data[idx].uv.x, 6), round(uv_data[idx].uv.y, 6)) for idx in poly.loop_indices
        )
        for poly in mesh.polygons
    ]
    verts_before = len(mesh.vertices)

    # Non-positive weld distance is a safe no-op.
    assert decimate.weld_quantized_preserve_uvs(mesh, weld_dist=0.0) == 0
    assert len(mesh.vertices) == verts_before

    merged = decimate.weld_quantized_preserve_uvs(mesh)
    assert merged > 0
    assert len(mesh.vertices) < verts_before

    # Every polygon's per-loop UV set survives the quantized weld unchanged.
    # Re-read the RNA collection because bm.to_mesh() replaces the underlying attribute storage.
    uv_data = mesh.uv_layers["UVMap"].data
    actual_uvs = [
        sorted(
            (round(uv_data[idx].uv.x, 6), round(uv_data[idx].uv.y, 6)) for idx in poly.loop_indices
        )
        for poly in mesh.polygons
    ]
    assert sorted(actual_uvs) == sorted(expected_uvs)

    # Welding closes the seams into a manifold surface with 0.0 boundary-edge ratio.
    assert geometry.boundary_edge_ratio(mesh) == 0.0

    # Decimating a fresh unwelded UV-split copy via fit_copy welds seams end-to-end before DECIMATE.
    split_copy = mesh.copy()
    bm_split = bmesh.new()
    try:
        bm_split.from_mesh(split_copy)
        bmesh.ops.split_edges(bm_split, edges=bm_split.edges[:])
        bm_split.to_mesh(split_copy)
    finally:
        bm_split.free()
    assert len(split_copy.vertices) > len(mesh.vertices)
    obj = _new_asset_with_mesh("Welded", split_copy)
    final_tris = decimate.fit_copy(obj, 64, "SM_Welded")
    assert final_tris <= 64
    assert geometry.boundary_edge_ratio(obj.data) == 0.0


# ---------------------------------------------------------------------------
# AC2: post-decimate max_boundary_ratio gate rejects shredded output
# ---------------------------------------------------------------------------


def test_ac2_shredded_part_fails_and_rolls_back_scene(reduce_core: Any, tmp_path: Path) -> None:
    # cuts=20 gives 5,292 tris (> small_prop budget 2,000); deleting every 3rd face leaves a
    # shredded 3,528-tri Swiss-cheese mesh with a high open boundary-edge ratio (> 5%).
    mesh = _subdivided_cube_with_holes("SM_Shredded", cuts=20, remove_every=3)
    _new_asset_with_mesh("Shredded", mesh)
    before = scene_snapshot()

    result = reduce_core.run_for_mcp(
        collection="Shredded",
        asset_class="small_prop",
        budgets_path=reduce_budgets_file(tmp_path),
        device="CPU",
        max_boundary_ratio=0.05,
        out_dir=str(tmp_path / "out"),
    )

    assert "error" in result, result
    err = result["error"]
    assert err["code"] == "reduce.shredded_mesh"
    assert err["target"] == "SM_Shredded"
    assert "SM_Shredded" in err["message"]
    assert "5.00%" in err["message"]
    assert scene_snapshot() == before
    assert bpy.data.collections.get("Shredded_High") is None


def test_ac2_open_sheet_opt_out_skips_boundary_gate(reduce_core: Any, tmp_path: Path) -> None:
    # Shredded mesh marked nmg_open_sheet = True passes reduce without reduce.shredded_mesh.
    mesh = _subdivided_cube_with_holes("SM_Sheet", cuts=20, remove_every=3)
    _new_asset_with_mesh("Sheet", mesh, open_sheet=True)

    result = reduce_core.run_for_mcp(
        collection="Sheet",
        asset_class="small_prop",
        budgets_path=reduce_budgets_file(tmp_path),
        device="CPU",
        max_boundary_ratio=0.01,
        miss_threshold=1.0,
        out_dir=str(tmp_path / "out"),
    )

    assert "error" not in result, result
    assert result["state"] == "reduced"
    assert result["parts"]["SM_Sheet"]["boundary_ratio"] > 0.01


def test_ac2_within_budget_reports_boundary_ratio(reduce_core: Any, tmp_path: Path) -> None:
    mesh = _subdivided_cube_with_holes("SM_Small", cuts=1, remove_every=0)
    _new_asset_with_mesh("Small", mesh)

    result = reduce_core.reduce_asset(
        "Small",
        "standard_prop",
        reduce_budgets_file(tmp_path),
        device="CPU",
        out_dir=tmp_path / "out",
    )

    assert result["state"] == "within_budget"
    assert result["parts"]["SM_Small"]["boundary_ratio"] == 0.0


# ---------------------------------------------------------------------------
# AC3: optional small-hole fill seals micro-pinholes cleanly
# ---------------------------------------------------------------------------


def test_ac3_fill_holes_sides_seals_micro_pinholes(decimate: Any, geometry: Any) -> None:
    # Two isolated single-quad pinholes (4 boundary edges each) on a subdivided cube.
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=6, use_grid_fill=True)
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.0, 0.5))
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[0], bm.faces[len(bm.faces) // 2]], context="FACES_ONLY")
        mesh = bpy.data.meshes.new("SM_Pinholes")
        bm.to_mesh(mesh)
    finally:
        bm.free()

    raw_ratio = geometry.boundary_edge_ratio(mesh)
    assert raw_ratio > 0.0

    # Disabled (0) leaves pinholes open.
    assert decimate.fill_small_holes(mesh, max_sides=0) == 0
    assert geometry.boundary_edge_ratio(mesh) == pytest.approx(raw_ratio, abs=1e-6)

    # Enabled (<= 8 edges) seals both pinholes before triangulation/normals settling.
    obj = _new_asset_with_mesh("Pinholes", mesh)
    decimate.fit_copy(obj, 2000, "SM_Pinholes", fill_holes_sides=8)
    assert geometry.boundary_edge_ratio(obj.data) == 0.0

    # A hole loop larger than fill_holes_sides (28 boundary edges > 8) stays open.
    big_bm = bmesh.new()
    try:
        bmesh.ops.create_cube(big_bm, size=1.0)
        bmesh.ops.subdivide_edges(big_bm, edges=big_bm.edges[:], cuts=6, use_grid_fill=True)
        top_faces = [f for f in big_bm.faces if f.normal.z > 0.9]
        bmesh.ops.delete(big_bm, geom=top_faces, context="FACES_ONLY")
        big_mesh = bpy.data.meshes.new("SM_BigHole")
        big_bm.to_mesh(big_mesh)
    finally:
        big_bm.free()
    assert decimate.fill_small_holes(big_mesh, max_sides=8) == 0
    assert geometry.boundary_edge_ratio(big_mesh) > 0.0


# ---------------------------------------------------------------------------
# AC4: operator and reduce_job accept max_boundary_ratio and fill_holes_sides
# ---------------------------------------------------------------------------


def test_ac4_reduce_job_rejects_invalid_max_boundary_ratio(
    enabled_addon: str, tmp_path: Path
) -> None:
    job_module = importlib.import_module(f"{enabled_addon}.finalize_core.reduce_job")
    mesh = _subdivided_cube_with_holes("SM_Job", cuts=1, remove_every=0)
    _new_asset_with_mesh("Job", mesh)
    envelope = job_module.run_reduce(
        {
            "collection": "Job",
            "asset_class": "standard_prop",
            "budgets_path": reduce_budgets_file(tmp_path),
            "device": "CPU",
            "max_boundary_ratio": 1.5,
            "fill_holes_sides": 8,
            "parts": {},
        },
        tmp_path / "job",
    )

    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "reduce.invalid_override"
