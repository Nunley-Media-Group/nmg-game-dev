"""Live Blender tests for penetration, receiving cavity, bone-local slices, and 2D slice plots.

Covers AC2, AC3, and AC4 of #394 under headless Blender with zero leftover datablocks.
"""

from __future__ import annotations

import importlib
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")

import bmesh  # noqa: E402 -- after importorskip("bpy")
from mathutils import Matrix, Vector  # noqa: E402 -- after importorskip("bpy")

from .contract_fixtures import clear_scene  # noqa: E402 -- after importorskip("bpy")


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    yield
    clear_scene()


@pytest.fixture()
def core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.inspect_core")


@pytest.fixture()
def contract_error(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core.report").ContractError


def _datablock_counts() -> dict[str, int]:
    return {
        name: len(getattr(bpy.data, name))
        for name in ("objects", "meshes", "armatures", "images", "collections")
    }


def _new_collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def _add_mesh(col: bpy.types.Collection, name: str, bm: bmesh.types.BMesh) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    return obj


def _make_cylinder(
    col: bpy.types.Collection,
    name: str,
    radius: float,
    length: float,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    segments: int = 48,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=length,
        matrix=Matrix.Rotation(math.radians(90.0), 4, "X"),
    )
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector(location))
    return _add_mesh(col, name, bm)


def _make_c_pocket(
    col: bpy.types.Collection,
    name: str,
    inner_r: float = 0.0106,
    outer_r: float = 0.030,
    length: float = 0.08,
    arc_deg: float = 250.0,
    segments: int = 40,
) -> bpy.types.Object:
    """Create a closed thick C-shaped pocket around the Y axis with inner radius ``inner_r``."""
    bm = bmesh.new()
    start = math.radians(180.0 - arc_deg / 2.0)
    end = math.radians(180.0 + arc_deg / 2.0)
    angles = [start + (end - start) * i / segments for i in range(segments + 1)]
    rings: list[
        tuple[bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert]
    ] = []
    for ang in angles:
        c, s = math.cos(ang), math.sin(ang)
        v_in_lo = bm.verts.new((inner_r * c, -length / 2, inner_r * s))
        v_in_hi = bm.verts.new((inner_r * c, length / 2, inner_r * s))
        v_out_lo = bm.verts.new((outer_r * c, -length / 2, outer_r * s))
        v_out_hi = bm.verts.new((outer_r * c, length / 2, outer_r * s))
        rings.append((v_in_lo, v_in_hi, v_out_lo, v_out_hi))
    for i in range(segments):
        a0, a1, a2, a3 = rings[i]
        b0, b1, b2, b3 = rings[i + 1]
        bm.faces.new((a0, b0, b1, a1))  # inner wall
        bm.faces.new((a2, a3, b3, b2))  # outer wall
        bm.faces.new((a0, a2, b2, b0))  # -Y cap
        bm.faces.new((a1, b1, b3, a3))  # +Y cap
    # End caps closing the C profile.
    s0, s1, s2, s3 = rings[0]
    bm.faces.new((s0, s1, s3, s2))
    e0, e1, e2, e3 = rings[-1]
    bm.faces.new((e0, e2, e3, e1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _add_mesh(col, name, bm)


def test_ac2_measure_penetration_cross_collection_partial_and_clear(core: Any) -> None:
    """AC2: exact vertex penetration count and depth across Character and Prop collections."""
    clear_scene()
    prop_col = _new_collection("Bike")
    char_col = _new_collection("Rider")
    grip_r = 0.0255
    _make_cylinder(prop_col, "grip_l", radius=grip_r, length=0.14)

    # Probe mesh with exactly 3 vertices pushed inside the grip (deepest at 10.5 mm inside).
    bm = bmesh.new()
    verts = [
        bm.verts.new((0.0, 0.0, grip_r - 0.0105)),  # 10.5 mm deep
        bm.verts.new((0.0, 0.02, grip_r - 0.006)),  # 6.0 mm deep
        bm.verts.new((0.0, -0.02, grip_r - 0.003)),  # 3.0 mm deep
        bm.verts.new((0.0, 0.0, grip_r + 0.02)),  # outside
        bm.verts.new((0.02, 0.0, grip_r + 0.02)),  # outside
        bm.verts.new((-0.02, 0.0, grip_r + 0.02)),  # outside
    ]
    bm.faces.new((verts[0], verts[1], verts[3]))
    bm.faces.new((verts[1], verts[2], verts[4]))
    bm.faces.new((verts[2], verts[0], verts[5]))
    hand = _add_mesh(char_col, "hand_l", bm)

    before = _datablock_counts()
    report = core.measure_penetration("Rider", "Bike")
    assert _datablock_counts() == before
    assert report["passed"] is False
    assert report["penetrating_verts"] == 3
    assert report["total_verts"] == 6
    assert report["max_penetration_mm"] == pytest.approx(10.5, abs=0.5)
    assert report["sample_points"][0]["vertex_index"] == 0
    assert report["sample_points"][0]["object"] == "hand_l"
    assert report["sample_points"][0]["target"] == "grip_l"

    # Translate hand clear of the grip (gap >= 0 mm).
    hand.location.z = 0.012
    cleared = core.measure_penetration(char_col, prop_col)
    assert cleared["passed"] is True
    assert cleared["penetrating_verts"] == 0
    assert cleared["max_penetration_mm"] == 0.0
    assert cleared["sample_points"] == []
    assert _datablock_counts() == before


def test_ac2_measure_penetration_error_paths(core: Any, contract_error: Any) -> None:
    clear_scene()
    with pytest.raises(contract_error) as info:
        core.measure_penetration("NoSuch", "AlsoMissing")
    assert info.value.code == "inspect.target_missing"

    col = _new_collection("EmptyCheck")
    _make_cylinder(col, "grip", 0.02, 0.1)
    with pytest.raises(contract_error) as info:
        core.measure_penetration("grip", "grip", tolerance_mm=-1.0)
    assert info.value.code == "inspect.invalid_tolerance"


def test_ac3_measure_receiving_cavity_c_pocket_and_blocked_axis(
    core: Any, contract_error: Any
) -> None:
    """AC3: curved C-shaped hand pocket reports inner radius 10.6 mm within 0.5 mm."""
    clear_scene()
    col = _new_collection("Hand")
    pocket = _make_c_pocket(col, "hand_cavity", inner_r=0.0106, outer_r=0.032)

    before = _datablock_counts()
    report = core.measure_receiving_cavity(pocket, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert _datablock_counts() == before
    assert report["axis_blocked"] is False
    assert report["radius_mm"] == pytest.approx(10.6, abs=0.5)
    assert report["diameter_mm"] == pytest.approx(21.2, abs=1.0)
    assert report["open_angle_deg"] > 0.0

    # A solid cube centered on the axis blocks the cavity completely.
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.05)
    solid = _add_mesh(col, "solid_block", bm)
    blocked = core.measure_receiving_cavity(solid, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert blocked["axis_blocked"] is True
    assert blocked["radius_mm"] == 0.0

    with pytest.raises(contract_error) as info:
        core.measure_receiving_cavity(pocket, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    assert info.value.code == "inspect.invalid_axis"

    with pytest.raises(contract_error) as origin_err:
        core.measure_receiving_cavity(pocket, (0.0, 0.0), (0.0, 1.0, 0.0))
    assert origin_err.value.code == "inspect.invalid_axis"


def test_ac3_inspect_bone_local_slices_measures_18_deg_tilt(core: Any, contract_error: Any) -> None:
    """AC3: skinned mesh tilted 18° around bone local Y reports tilt within 1°."""
    clear_scene()
    col = _new_collection("Rig")
    arm_data = bpy.data.armatures.new("SK_Hand")
    arm_obj = bpy.data.objects.new("SK_Hand", arm_data)
    col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    bone = arm_data.edit_bones.new("hand_l")
    bone.head = (0.0, 0.0, 0.0)
    bone.tail = (0.0, 0.12, 0.0)
    bpy.ops.object.mode_set(mode="OBJECT")

    # Build a flat palm slab rotated 18° around bone local Y (X-Z tilt relative to X).
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, verts=bm.verts[:], vec=(0.09, 0.10, 0.012))
    # Rotate -18° around +Y so +X tilts toward +Z (+18° in the X-Z bone-local plane).
    bmesh.ops.rotate(bm, verts=bm.verts[:], matrix=Matrix.Rotation(math.radians(-18.0), 3, "Y"))
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.06, 0.0))
    hand_mesh = _add_mesh(col, "hand_l_mesh", bm)
    vgroup = hand_mesh.vertex_groups.new(name="hand_l")
    vgroup.add([v.index for v in hand_mesh.data.vertices], 1.0, "REPLACE")
    mod = hand_mesh.modifiers.new("Armature", type="ARMATURE")
    mod.object = arm_obj

    # Rotate pose bone itself by 35° to prove measurement is strictly in bone-local space!
    arm_obj.pose.bones["hand_l"].rotation_mode = "XYZ"
    arm_obj.pose.bones["hand_l"].rotation_euler = (0.0, math.radians(35.0), math.radians(-20.0))

    before = _datablock_counts()
    report = core.inspect_bone_local_slices(hand_mesh, arm_obj, "hand_l", num_slices=2)
    assert _datablock_counts() == before
    assert report["bone"] == "hand_l"
    assert report["vertex_count"] == 8
    assert report["overall_tilt_deg"] == pytest.approx(18.0, abs=1.0)
    assert len(report["slices"]) == 2

    with pytest.raises(contract_error) as info:
        core.inspect_bone_local_slices(hand_mesh, arm_obj, "missing_bone")
    assert info.value.code == "inspect.bone_missing"

    # Mesh without matching vertex group fails loudly unless use_all_vertices or bone-parented.
    hand_mesh.vertex_groups.clear()
    with pytest.raises(contract_error) as vg_err:
        core.inspect_bone_local_slices(hand_mesh, arm_obj, "hand_l")
    assert vg_err.value.code == "inspect.vertex_group_missing"

    # With vertex group cleared the Armature modifier no longer tracks the posed bone, so reset
    # the pose rotation to verify use_all_vertices=True still measures the 18° bone-local tilt.
    arm_obj.pose.bones["hand_l"].rotation_euler = (0.0, 0.0, 0.0)
    all_verts = core.inspect_bone_local_slices(
        hand_mesh, arm_obj, "hand_l", num_slices=2, use_all_vertices=True
    )
    assert all_verts["vertex_count"] == 8
    assert all_verts["overall_tilt_deg"] == pytest.approx(18.0, abs=1.0)


def test_ac4_render_cross_section_slice_highlights_overlap_and_cleans_up(
    core: Any, contract_error: Any, tmp_path: Path
) -> None:
    """AC4: 2D cross-section slice PNG highlights overlapping contours and leaves no datablocks."""
    clear_scene()
    col = _new_collection("Contact")
    _make_cylinder(col, "grip_l", radius=0.0255, length=0.14)
    pocket = _make_c_pocket(col, "hand_l", inner_r=0.0106, outer_r=0.032, length=0.09)
    # Shift hand so the grip clearly impales its inner pocket wall on the X-Z slice plane.
    pocket.location.x = 0.018

    out_png = tmp_path / "slice_xz.png"
    before = _datablock_counts()
    report = core.render_cross_section_slice(col, (0.0, 0.0, 0.0), "XZ", out_png, resolution=256)
    assert _datablock_counts() == before
    assert out_png.is_file()
    assert report["has_overlap"] is True
    assert report["crossing_count"] > 0
    assert report["overlap_pixels"] > 0
    assert set(report["mesh_segment_counts"]) == {"grip_l", "hand_l"}

    image = bpy.data.images.load(str(out_png), check_existing=False)
    try:
        assert tuple(image.size) == (256, 256)
    finally:
        bpy.data.images.remove(image)

    # Plane completely missing the meshes raises inspect.empty_slice.
    with pytest.raises(contract_error) as info:
        core.render_cross_section_slice(col, (0.0, 5.0, 0.0), "XZ", tmp_path / "empty.png")
    assert info.value.code == "inspect.empty_slice"
