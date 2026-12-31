"""Live Blender headless tests for #389: stray vertex colors and shredded boundary-edge ratios.

Run with scripts/run-blender-tests.sh tests/blender/test_contract_gates.py. Under plain CPython
the module is skipped.
"""

from __future__ import annotations

import importlib
import json
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")
bmesh = pytest.importorskip("bmesh")

from mathutils import Vector  # noqa: E402 -- imported after pytest.importorskip("bpy")

from .contract_fixtures import build_crate, clear_scene  # noqa: E402 -- after importorskip("bpy")
from .terrain_fixtures import build_terrain  # noqa: E402 -- after importorskip("bpy")

SHREDDED = "geometry.shredded_mesh"
COLOR_ATTR = "geometry.unexpected_color_attribute"
NORMALS = "geometry.normals"


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    yield
    clear_scene()


@pytest.fixture()
def contract(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core")


@pytest.fixture()
def report_mod(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core.report")


@pytest.fixture()
def geometry(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core.geometry")


@pytest.fixture()
def variants(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.variants_core")


@pytest.fixture()
def inspect_core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.inspect_core")


def _gltf_json(glb_path: Path) -> dict[str, Any]:
    """Parse the JSON chunk from a binary glTF (.glb) file."""
    data = glb_path.read_bytes()
    magic, _version, _length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF"
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    assert chunk_type == 0x4E4F534A  # JSON
    payload = data[20 : 20 + chunk_len].decode("utf-8")
    result: dict[str, Any] = json.loads(payload)
    return result


def _primitive_attribute_names(glb_path: Path) -> set[str]:
    gltf = _gltf_json(glb_path)
    names: set[str] = set()
    for mesh in gltf.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            names.update(primitive.get("attributes", {}).keys())
    return names


def _add_color_layer(mesh: bpy.types.Mesh, name: str) -> Any:
    layer = mesh.color_attributes.new(name=name, type="BYTE_COLOR", domain="CORNER")
    for item in layer.data:
        item.color = (0.2, 0.3, 0.4, 1.0)
    return layer


def _open_box_mesh(name: str, *, remove_faces: int = 1) -> bpy.types.Mesh:
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.0, 0.5))
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=list(bm.faces[:remove_faces]), context="FACES_ONLY")
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        return mesh
    finally:
        bm.free()


def _collection_with_mesh(
    name: str,
    mesh: bpy.types.Mesh,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    obj = bpy.data.objects.new(f"SM_{name}", mesh)
    obj.location = location
    collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


# ---------------------------------------------------------------------------
# AC1: unreferenced color attributes flagged on non-terrain meshes
# ---------------------------------------------------------------------------


def test_ac1_unreferenced_color_attribute_flagged(contract: Any) -> None:
    build_crate()
    mesh = bpy.data.objects["SM_Crate"].data
    _add_color_layer(mesh, "Dirt")

    report = contract.validate_asset("Crate", "standard_prop")
    assert report["passed"] is False
    hits = [item for item in report["findings"] if item["rule"] == COLOR_ATTR]
    assert len(hits) == 1
    assert hits[0]["target"] == "SM_Crate"
    assert "Dirt" in hits[0]["message"]
    assert hits[0]["attributes"] == ["Dirt"]


def test_ac1_referenced_color_attributes_allowed(contract: Any) -> None:
    build_crate()
    mesh = bpy.data.objects["SM_Crate"].data
    _add_color_layer(mesh, "KeepVC")
    _add_color_layer(mesh, "KeepAttr")
    _add_color_layer(mesh, "ActiveVC")
    mesh.color_attributes.render_color_index = 2

    tree = bpy.data.materials["M_Crate_Body"].node_tree
    vc = tree.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "KeepVC"
    active_vc = tree.nodes.new("ShaderNodeVertexColor")
    active_vc.layer_name = ""
    attr = tree.nodes.new("ShaderNodeAttribute")
    attr.attribute_type = "GEOMETRY"
    attr.attribute_name = "KeepAttr"

    report = contract.validate_asset("Crate", "standard_prop", authored=True)
    assert [item for item in report["findings"] if item["rule"] == COLOR_ATTR] == []

    # Switching the attribute node off GEOMETRY makes KeepAttr unreferenced again.
    attr.attribute_type = "OBJECT"
    report = contract.validate_asset("Crate", "standard_prop", authored=True)
    hits = [item for item in report["findings"] if item["rule"] == COLOR_ATTR]
    assert len(hits) == 1
    assert hits[0]["attributes"] == ["KeepAttr"]


def test_ac1_terrain_exempt_from_color_attribute_and_shredded_checks(
    contract: Any, geometry: Any
) -> None:
    build_terrain()
    mesh = bpy.data.objects["SM_Ground"].data
    _add_color_layer(mesh, "Dirt")

    report = contract.validate_asset("Ground", "terrain", authored=True)
    rules = {item["rule"] for item in report["findings"]}
    assert COLOR_ATTR not in rules
    assert SHREDDED not in rules

    # Also exercise the False branch of `asset_class in CLOSED_SOLID_CLASSES` directly.
    open_box = _open_box_mesh("SM_OpenTerrain", remove_faces=1)
    terrain_findings = geometry.geometry_findings("SM_OpenTerrain", open_box, asset_class="terrain")
    assert [item for item in terrain_findings if item["rule"] == SHREDDED] == []


# ---------------------------------------------------------------------------
# AC2: cleanup_desktop strips unreferenced color attributes before GLB export
# ---------------------------------------------------------------------------


def test_ac2_cleanup_strips_stray_color_and_glb_has_no_color_attr(
    variants: Any, contract: Any, tmp_path: Path
) -> None:
    build_crate()
    mesh = bpy.data.objects["SM_Crate"].data
    _add_color_layer(mesh, "Dirt")
    _add_color_layer(mesh, "AoMask")

    # Sanity: before cleanup the validator catches both.
    before = contract.validate_asset("Crate", "standard_prop")
    assert any(item["rule"] == COLOR_ATTR for item in before["findings"])

    cleaned = variants.cleanup_desktop("Crate")
    assert cleaned["stripped_color_attributes"] == {"SM_Crate": ["AoMask", "Dirt"]}
    (crate_entry,) = cleaned["objects"]
    assert crate_entry["stripped_color_attributes"] == ["AoMask", "Dirt"]
    assert list(mesh.color_attributes) == []

    after = contract.validate_asset("Crate", "standard_prop")
    assert after["passed"], after["findings"]

    export_result = variants.export_variants("Crate", "Props", str(tmp_path))
    for key in ("desktop_glb", "mobile_glb"):
        attrs = _primitive_attribute_names(Path(export_result[key]))
        assert "COLOR_0" not in attrs, (key, attrs)
        assert "COLOR_1" not in attrs, (key, attrs)


def test_ac2_cleanup_preserves_referenced_color_attribute(variants: Any) -> None:
    build_crate()
    mesh = bpy.data.objects["SM_Crate"].data
    _add_color_layer(mesh, "Dirt")
    _add_color_layer(mesh, "Keep")
    node = bpy.data.materials["M_Crate_Body"].node_tree.nodes.new("ShaderNodeVertexColor")
    node.layer_name = "Keep"

    cleaned = variants.cleanup_desktop("Crate")
    assert cleaned["stripped_color_attributes"] == {"SM_Crate": ["Dirt"]}
    assert [attr.name for attr in mesh.color_attributes] == ["Keep"]


# ---------------------------------------------------------------------------
# AC3: boundary_edge_ratio helper & shredded closed-solid ratio thresholds
# ---------------------------------------------------------------------------


def test_ac3_boundary_edge_ratio_helper_is_pure_and_welds_uv_splits(geometry: Any) -> None:
    # Empty mesh / bmesh guards total_edges == 0 cleanly.
    empty_bm = bmesh.new()
    try:
        assert geometry.boundary_edge_ratio(empty_bm) == 0.0
    finally:
        empty_bm.free()
    empty_mesh = bpy.data.meshes.new("Empty")
    assert geometry.boundary_edge_ratio(empty_mesh) == 0.0

    # Split-edge cube (unwelded UV seams) still reports 0.0 after temporary welding,
    # and the caller's bmesh keeps its original split vertex/edge counts.
    bm = bmesh.new()
    try:
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.split_edges(bm, edges=bm.edges[:])
        verts_before = len(bm.verts)
        edges_before = len(bm.edges)
        assert geometry.boundary_edge_ratio(bm) == 0.0
        assert len(bm.verts) == verts_before
        assert len(bm.edges) == edges_before
    finally:
        bm.free()

    # An open box (one face removed) has 4 boundary edges out of 12 total edges (1/3).
    open_box = _open_box_mesh("OpenBox", remove_faces=1)
    assert geometry.boundary_edge_ratio(open_box) == pytest.approx(4 / 12, abs=1e-6)


@pytest.mark.parametrize(
    "asset_class",
    ["small_prop", "standard_prop", "hero_prop", "character", "environment_piece"],
)
def test_ac3_shredded_closed_solid_fails_with_counts_and_samples(
    contract: Any, asset_class: str
) -> None:
    mesh = _open_box_mesh("SM_Tank", remove_faces=1)
    obj = _collection_with_mesh("Tank", mesh, location=(1.0, 2.0, 3.0))

    report = contract.validate_asset("Tank", asset_class, authored=True)
    assert report["passed"] is False
    hits = [item for item in report["findings"] if item["rule"] == SHREDDED]
    assert len(hits) == 1
    hit = hits[0]
    assert hit["target"] == "SM_Tank"
    assert hit["severity"] == "error"
    assert hit["boundary_edges"] == 4
    assert hit["total_edges"] == 12
    assert hit["boundary_ratio"] == pytest.approx(4 / 12, abs=1e-6)
    assert hit["count"] == 4
    assert len(hit["samples"]) == 4
    # World-space edge midpoints must reflect obj.matrix_world translation.
    expected_z_range = (obj.matrix_world.translation.z, obj.matrix_world.translation.z + 1.0)
    for sample in hit["samples"]:
        pos = Vector(sample["position"])
        assert expected_z_range[0] - 1e-4 <= pos.z <= expected_z_range[1] + 1e-4
        assert pos.x >= 0.49


def test_ac3_warning_ratio_is_non_blocking(report_mod: Any, contract: Any, geometry: Any) -> None:
    # 40x50 quad grid at z=0 with UVMap: 180 boundary edges / 4090 total edges = ~4.40% (2%-5%).
    bm = bmesh.new()
    try:
        bmesh.ops.create_grid(bm, x_segments=40, y_segments=50, size=0.5)
        uv_layer = bm.loops.layers.uv.new("UVMap")
        for face in bm.faces:
            for loop in face.loops:
                loop[uv_layer].uv = (loop.vert.co.x + 0.5, loop.vert.co.y + 0.5)
        mesh = bpy.data.meshes.new("SM_Panel")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    _collection_with_mesh("Panel", mesh)

    findings = geometry.geometry_findings("SM_Panel", mesh, asset_class="standard_prop")
    hits = [item for item in findings if item["rule"] == SHREDDED]
    assert len(hits) == 1
    assert hits[0]["severity"] == "warning"
    assert hits[0]["boundary_edges"] == 180
    assert hits[0]["total_edges"] == 4090
    assert 0.02 < hits[0]["boundary_ratio"] <= 0.05

    # validate_asset keeps passed=True when the only finding is a warning.
    val_report = contract.validate_asset("Panel", "standard_prop", authored=True)
    assert val_report["passed"] is True, val_report["findings"]
    assert [item["severity"] for item in val_report["findings"] if item["rule"] == SHREDDED] == [
        "warning"
    ]
    assert report_mod.build_report("contract", "Panel", "standard_prop", hits, {})["passed"] is True

    # Configurable thresholds promote the same mesh to an error.
    strict = geometry.geometry_findings(
        "SM_Panel",
        mesh,
        asset_class="standard_prop",
        boundary_error_ratio=0.04,
        boundary_warn_ratio=0.01,
    )
    assert [item["severity"] for item in strict if item["rule"] == SHREDDED] == ["error"]

    # And looser thresholds silence it completely.
    loose = geometry.geometry_findings(
        "SM_Panel",
        mesh,
        asset_class="standard_prop",
        boundary_error_ratio=0.10,
        boundary_warn_ratio=0.05,
    )
    assert [item for item in loose if item["rule"] == SHREDDED] == []


# ---------------------------------------------------------------------------
# AC4: explicit nmg_open_sheet = True opt-out (object or all-faces material)
# ---------------------------------------------------------------------------


def test_ac4_open_sheet_object_and_material_opt_out(contract: Any, inspect_core: Any) -> None:
    # Two-quad sheet with one face reversed so geometry.normals still flags it.
    bm = bmesh.new()
    v0 = bm.verts.new((0.0, 0.0, 0.0))
    v1 = bm.verts.new((1.0, 0.0, 0.0))
    v2 = bm.verts.new((1.0, 1.0, 0.0))
    v3 = bm.verts.new((0.0, 1.0, 0.0))
    v4 = bm.verts.new((2.0, 0.0, 0.0))
    v5 = bm.verts.new((2.0, 1.0, 0.0))
    f0 = bm.faces.new((v0, v1, v2, v3))
    f1 = bm.faces.new((v1, v2, v5, v4))  # reversed winding relative to f0
    f0.material_index = 0
    f1.material_index = 0
    mesh = bpy.data.meshes.new("SM_Foliage")
    bm.to_mesh(mesh)
    bm.free()

    obj = _collection_with_mesh("Foliage", mesh)
    # Without opt-out, shredded_mesh fails (6 boundary edges / 7 total edges).
    baseline = contract.validate_asset("Foliage", "standard_prop", authored=True)
    assert any(item["rule"] == SHREDDED for item in baseline["findings"])
    assert any(item["rule"] == NORMALS for item in baseline["findings"])

    # Object-level opt-out skips shredded_mesh while keeping geometry.normals active.
    obj["nmg_open_sheet"] = True
    by_obj = contract.validate_asset("Foliage", "standard_prop", authored=True)
    assert [item for item in by_obj["findings"] if item["rule"] == SHREDDED] == []
    assert any(item["rule"] == NORMALS for item in by_obj["findings"])

    # inspect_asset stays consistent with validate_asset for opted-out sheets.
    inspected = inspect_core.inspect_asset("Foliage", "standard_prop")
    foliage_part = next(p for p in inspected["parts"] if p["name"] == "SM_Foliage")
    assert [g for g in foliage_part["geometry"] if g["rule"] == SHREDDED] == []
    assert any(g["rule"] == NORMALS for g in foliage_part["geometry"])

    # Clear object opt-out and opt out via material assigned to ALL faces.
    del obj["nmg_open_sheet"]
    sheet_mat = bpy.data.materials.new("M_Foliage_Card")
    sheet_mat["nmg_open_sheet"] = True
    mesh.materials.append(sheet_mat)
    by_mat = contract.validate_asset("Foliage", "standard_prop", authored=True)
    assert [item for item in by_mat["findings"] if item["rule"] == SHREDDED] == []
    assert any(item["rule"] == NORMALS for item in by_mat["findings"])

    # Mixed materials (one face without nmg_open_sheet) must NOT opt out.
    solid_mat = bpy.data.materials.new("M_Foliage_Solid")
    mesh.materials.append(solid_mat)
    mesh.polygons[1].material_index = 1
    mixed = contract.validate_asset("Foliage", "standard_prop", authored=True)
    assert any(item["rule"] == SHREDDED for item in mixed["findings"])
