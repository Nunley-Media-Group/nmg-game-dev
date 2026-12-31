"""pytest-bdd bindings for inspect_tools.feature (#394).

Pure numerical/rasterization scenarios (AC2, AC3, AC4) load the Blender add-on's pure
``inspect_core`` modules directly under CPython with no ``bpy`` dependency. The Blender-only
integration scenarios (AC1, AC5) run their real proofs in ``tests/blender/`` through
``scripts/run-blender-tests.sh`` (skipping only if no Blender binary is installed).
"""

from __future__ import annotations

import importlib.util
import math
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from pytest_bdd import given, scenario, then, when

from tests.release_fakes import resolved_blender

_REPO_ROOT = Path(__file__).resolve().parents[2]
_INSPECT_CORE = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon" / "inspect_core"
_FEATURE = "inspect_tools.feature"


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


penetration = _load_module("nmg_bdd_penetration", _INSPECT_CORE / "penetration.py")
bone_slices = _load_module("nmg_bdd_bone_slices", _INSPECT_CORE / "bone_slices.py")
slices = _load_module("nmg_bdd_slices", _INSPECT_CORE / "slices.py")


def _run_blender_node(node_id: str) -> None:
    blender = resolved_blender()
    assert blender is not None, "Blender is required to run AC1/AC5 BDD proofs"
    result = subprocess.run(
        [str(_REPO_ROOT / "scripts" / "run-blender-tests.sh"), node_id],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        f"Blender test failed ({node_id}):\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


def _c_pocket_points(inner_r_m: float = 0.0106, outer_r_m: float = 0.032) -> np.ndarray:
    pts: list[list[float]] = []
    # Open 90-degree gap on +X side (angles from 45° to 315°).
    for y in np.linspace(-0.04, 0.04, 5):
        for deg in np.linspace(45.0, 315.0, 28):
            rad = math.radians(float(deg))
            pts.append([inner_r_m * math.cos(rad), float(y), inner_r_m * math.sin(rad)])
            pts.append([outer_r_m * math.cos(rad), float(y), outer_r_m * math.sin(rad)])
    return np.asarray(pts, dtype=np.float64)


def _tilted_slab_points(tilt_deg: float = 18.0) -> np.ndarray:
    rad = math.radians(tilt_deg)
    c, s = math.cos(rad), math.sin(rad)
    pts: list[list[float]] = []
    for y in np.linspace(0.0, 0.12, 12):
        for u in np.linspace(-0.05, 0.05, 7):
            for v in (-0.004, 0.004):
                pts.append([u * c - v * s, float(y), u * s + v * c])
    return np.asarray(pts, dtype=np.float64)


def _square_segments(cx: float, cy: float, half: float) -> list[tuple[tuple[float, float], ...]]:
    corners = [
        (cx - half, cy - half),
        (cx + half, cy - half),
        (cx + half, cy + half),
        (cx - half, cy + half),
    ]
    return [(corners[i], corners[(i + 1) % 4]) for i in range(4)]


@pytest.fixture()
def ctx() -> dict[str, Any]:
    return {}


# AC1 ------------------------------------------------------------------------------------------


@scenario(
    _FEATURE,
    "Unwhitelisted interpenetration blocks inspect_asset while whitelisted pairs pass",
)
def test_ac1_blocking_interpenetration_and_whitelist() -> None:
    pass


@given("an asset collection with two interpenetrating parts and no overlap whitelist")
def _ac1_given() -> None:
    pass


@when("inspect_asset runs with default settings and then with an explicit pair whitelist")
def _ac1_when() -> None:
    _run_blender_node(
        "tests/blender/test_inspect_spatial.py::test_ac1_interpenetration_blocks_unless_whitelisted"
    )


@then("unwhitelisted interpenetration is blocking and passes only when whitelisted")
def _ac1_then() -> None:
    pass


# AC2 ------------------------------------------------------------------------------------------


@scenario(
    _FEATURE,
    "Penetration summary catches partial vertex impalement and passes with clearance",
)
def test_ac2_penetration_summary() -> None:
    pass


@given("source vertices where two penetrate a target beyond tolerance")
def _ac2_given(ctx: dict[str, Any]) -> None:
    ctx["hits"] = [
        {
            "object": "hand_l",
            "target": "grip_l",
            "vertex_index": 12,
            "point": (0.1, 0.2, 0.3),
            "depth_mm": 8.4,
        },
        {
            "object": "hand_l",
            "target": "grip_l",
            "vertex_index": 47,
            "point": (0.11, 0.2, 0.31),
            "depth_mm": 22.2,
        },
    ]


@when("summarize_penetration evaluates the hits and a cleared hit list")
def _ac2_when(ctx: dict[str, Any]) -> None:
    ctx["failing"] = penetration.summarize_penetration(ctx["hits"], total_verts=2233)
    ctx["passing"] = penetration.summarize_penetration([], total_verts=2233)


@then("the penetrating run reports passed false with max_penetration_mm and sorted samples")
def _ac2_then_fail(ctx: dict[str, Any]) -> None:
    report = ctx["failing"]
    assert report["passed"] is False
    assert report["penetrating_verts"] == 2
    assert report["total_verts"] == 2233
    assert report["max_penetration_mm"] == pytest.approx(22.2, abs=1e-4)
    assert report["sample_points"][0]["vertex_index"] == 47
    assert report["sample_points"][1]["vertex_index"] == 12


@then("the cleared run reports penetrating_verts 0, max_penetration_mm 0.0, and passed true")
def _ac2_then_pass(ctx: dict[str, Any]) -> None:
    report = ctx["passing"]
    assert report["penetrating_verts"] == 0
    assert report["max_penetration_mm"] == 0.0
    assert report["passed"] is True


# AC3: Cavity ----------------------------------------------------------------------------------


@scenario(
    _FEATURE,
    "Receiving cavity reports inner radius and diameter for a C-shaped pocket",
)
def test_ac3_receiving_cavity() -> None:
    pass


@given("a C-shaped pocket point cloud of inner radius 10.6 mm with a thick outer shell")
def _ac3_cavity_given(ctx: dict[str, Any]) -> None:
    ctx["pocket"] = _c_pocket_points(inner_r_m=0.0106, outer_r_m=0.032)


@when("compute_receiving_cavity runs along the pocket axis")
def _ac3_cavity_when(ctx: dict[str, Any]) -> None:
    ctx["cavity"] = penetration.compute_receiving_cavity(
        ctx["pocket"], (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    )


@then("it reports radius_mm within 0.5 mm of 10.6 and diameter_mm within 1.0 mm of 21.2")
def _ac3_cavity_then(ctx: dict[str, Any]) -> None:
    cavity = ctx["cavity"]
    assert cavity["radius_mm"] == pytest.approx(10.6, abs=0.5)
    assert cavity["diameter_mm"] == pytest.approx(21.2, abs=1.0)
    assert cavity["open_angle_deg"] > 0.0


# AC3: Bone-local slices -----------------------------------------------------------------------


@scenario(
    _FEATURE,
    "Bone-local slices report extents and surface tilt within 1 degree",
)
def test_ac3_bone_local_slices() -> None:
    pass


@given("bone-local vertices forming a slab tilted 18 degrees around the bone Y axis")
def _ac3_bone_given(ctx: dict[str, Any]) -> None:
    ctx["slab"] = _tilted_slab_points(18.0)


@when("compute_bone_local_slices slices along the Y axis")
def _ac3_bone_when(ctx: dict[str, Any]) -> None:
    ctx["bone_report"] = bone_slices.compute_bone_local_slices(
        ctx["slab"], slice_axis="Y", num_slices=4
    )


@then("each slice reports extents and overall_tilt_deg is within 1 degree of 18 degrees")
def _ac3_bone_then(ctx: dict[str, Any]) -> None:
    report = ctx["bone_report"]
    assert report["overall_tilt_deg"] == pytest.approx(18.0, abs=1.0)
    assert len(report["slices"]) == 4
    for entry in report["slices"]:
        assert entry["vertex_count"] > 0
        assert entry["extents_m"] is not None
        assert entry["tilt_deg"] == pytest.approx(18.0, abs=1.0)


# AC4: 2D Slice plot ---------------------------------------------------------------------------


@scenario(
    _FEATURE,
    "2D cross-section slice detects overlapping contours and highlights intersections",
)
def test_ac4_cross_section_slice_plot() -> None:
    pass


@given("two overlapping closed 2D slice contours and two separated contours")
def _ac4_given(ctx: dict[str, Any]) -> None:
    ctx["overlap_pair"] = [
        ("hand", _square_segments(0.0, 0.0, 0.02)),
        ("grip", _square_segments(0.015, 0.005, 0.02)),
    ]
    ctx["clear_pair"] = [
        ("hand", _square_segments(0.0, 0.0, 0.02)),
        ("grip", _square_segments(0.06, 0.0, 0.02)),
    ]


@when("rasterize_slice_plot renders each pair to an RGBA buffer")
def _ac4_when(ctx: dict[str, Any]) -> None:
    ctx["ov_img"], ctx["ov_stats"] = slices.rasterize_slice_plot(
        ctx["overlap_pair"], width=128, height=128
    )
    ctx["cl_img"], ctx["cl_stats"] = slices.rasterize_slice_plot(
        ctx["clear_pair"], width=128, height=128
    )


@then("the overlapping plot reports crossings and overlap pixels while the separated plot does not")
def _ac4_then(ctx: dict[str, Any]) -> None:
    assert ctx["ov_img"].shape == (128, 128, 4)
    assert ctx["ov_stats"]["has_overlap"] is True
    assert ctx["ov_stats"]["crossing_count"] == 2
    assert ctx["ov_stats"]["overlap_pixels"] > 0
    assert ctx["cl_stats"]["has_overlap"] is False
    assert ctx["cl_stats"]["crossing_count"] == 0
    assert ctx["cl_stats"]["overlap_pixels"] == 0


# AC5 ------------------------------------------------------------------------------------------


@scenario(
    _FEATURE,
    "Pre-bake clay ortho suite renders baseline and sibling comparison sheets without Cycles",
)
def test_ac5_clay_ortho_suite() -> None:
    pass


@given("a target collection, a pre-edit baseline collection, and a sibling collection")
def _ac5_given() -> None:
    pass


@when("render_clay_orthos runs in BLENDER_WORKBENCH mode")
def _ac5_when() -> None:
    _run_blender_node(
        "tests/blender/test_contract_render.py::test_ac5_clay_orthos_and_comparison_sheet"
    )


@then("pure ortho clay PNGs and labeled comparison sheets are produced and the scene is untouched")
def _ac5_then() -> None:
    pass
