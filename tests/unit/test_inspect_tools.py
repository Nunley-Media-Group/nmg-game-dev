"""Unit tests for pure numerical & rasterization helpers in inspect_core (#394).

Loads ``penetration.py``, ``bone_slices.py``, and ``slices.py`` directly under CPython to prove
zero top-level ``bpy`` imports and zero third-party plotting dependencies (matplotlib/Pillow).
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_INSPECT_CORE = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon" / "inspect_core"


def _load(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, _INSPECT_CORE / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


penetration = _load("nmg_unit_penetration", "penetration.py")
bone_slices = _load("nmg_unit_bone_slices", "bone_slices.py")
slices = _load("nmg_unit_slices", "slices.py")


@pytest.mark.parametrize("module", [penetration, bone_slices, slices])
def test_pure_modules_have_no_bpy_or_plotting_imports(module: ModuleType) -> None:
    for forbidden in ("bpy", "bmesh", "mathutils", "matplotlib", "PIL", "scipy"):
        assert forbidden not in vars(module)


def test_summarize_penetration_filters_tolerance_and_deduplicates_vertices() -> None:
    hits = [
        {"object": "a", "target": "b", "vertex_index": 1, "point": (0, 0, 0), "depth_mm": 0.4},
        {"object": "a", "target": "b", "vertex_index": 2, "point": (0, 0, 0), "depth_mm": 2.0},
        {"object": "a", "target": "c", "vertex_index": 2, "point": (0, 0, 0), "depth_mm": 3.5},
    ]
    report = penetration.summarize_penetration(
        hits, total_verts=10, tolerance_mm=0.5, max_samples=2
    )
    assert report["passed"] is False
    assert report["penetrating_verts"] == 1
    assert report["max_penetration_mm"] == pytest.approx(3.5)
    assert len(report["sample_points"]) == 2
    assert len(report["pairs"]) == 2


def test_summarize_penetration_rejects_negative_tolerance() -> None:
    with pytest.raises(ValueError, match=">= 0"):
        penetration.summarize_penetration([], total_verts=0, tolerance_mm=-0.1)


def test_build_orthonormal_frame_handles_z_parallel_axis_and_rejects_zero() -> None:
    u, v, w = penetration.build_orthonormal_frame((0.0, 0.0, 2.0))
    assert np.allclose(w, [0.0, 0.0, 1.0])
    assert abs(float(np.dot(u, v))) < 1e-12
    assert abs(float(np.dot(np.cross(u, v), w) - 1.0)) < 1e-12
    with pytest.raises(ValueError, match="non-zero"):
        penetration.build_orthonormal_frame((0.0, 0.0, 0.0))


def test_compute_receiving_cavity_validates_inputs() -> None:
    pts = np.array([[0.01, 0.0, 0.0], [0.0, 0.0, 0.01], [-0.01, 0.0, 0.0], [0.0, 0.0, -0.01]])
    with pytest.raises(ValueError, match="angular_bins"):
        penetration.compute_receiving_cavity(pts, (0, 0, 0), (0, 1, 0), angular_bins=2)
    with pytest.raises(ValueError, match="No vertices"):
        penetration.compute_receiving_cavity(pts, (0, 0, 0), (0, 1, 0), min_along=1.0)
    with pytest.raises(ValueError, match="non-empty"):
        penetration.compute_receiving_cavity([], (0, 0, 0), (0, 1, 0))


def test_compute_receiving_cavity_ignores_outer_wall_radius() -> None:
    pts = []
    for angle in np.linspace(0.0, 2.0 * math.pi, 36, endpoint=False):
        pts.append([0.0106 * math.cos(angle), 0.0, 0.0106 * math.sin(angle)])
        pts.append([0.0450 * math.cos(angle), 0.0, 0.0450 * math.sin(angle)])
    report = penetration.compute_receiving_cavity(pts, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert report["radius_mm"] == pytest.approx(10.6, abs=0.05)
    assert report["diameter_mm"] == pytest.approx(21.2, abs=0.1)
    assert report["open_angle_deg"] == 0.0


def test_compute_tilt_deg_handles_degenerate_and_negative_tilt() -> None:
    assert bone_slices.compute_tilt_deg(np.array([0.0]), np.array([0.0])) is None
    # Square/isotropic cluster has undefined principal tilt.
    assert (
        bone_slices.compute_tilt_deg(
            np.array([-1.0, 1.0, -1.0, 1.0]), np.array([-1.0, -1.0, 1.0, 1.0])
        )
        is None
    )
    xs = np.linspace(-1.0, 1.0, 11)
    ys = xs * math.tan(math.radians(-12.5))
    assert bone_slices.compute_tilt_deg(xs, ys) == pytest.approx(-12.5, abs=0.1)


def test_compute_bone_local_slices_supports_explicit_bands_and_empty_band() -> None:
    pts = np.array(
        [
            [-0.02, 0.01, -0.005],
            [0.02, 0.01, 0.005],
            [-0.02, 0.09, -0.005],
            [0.02, 0.09, 0.005],
        ]
    )
    report = bone_slices.compute_bone_local_slices(
        pts, slice_axis="Y", slice_bands=[(0.0, 0.02), (0.03, 0.05), (0.08, 0.10)]
    )
    assert [entry["vertex_count"] for entry in report["slices"]] == [2, 0, 2]
    assert report["slices"][1]["bounds_min"] is None
    assert report["slices"][1]["tilt_deg"] is None


def test_compute_bone_local_slices_validates_axis_and_count() -> None:
    pts = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
    with pytest.raises(ValueError, match="slice_axis"):
        bone_slices.compute_bone_local_slices(pts, slice_axis="W")
    with pytest.raises(ValueError, match="num_slices"):
        bone_slices.compute_bone_local_slices(pts, num_slices=0)


def test_slice_triangles_with_plane_presets_and_custom_normal() -> None:
    # Unit cube centered at origin.
    verts = np.array(
        [
            [-1, -1, -1],
            [1, -1, -1],
            [1, 1, -1],
            [-1, 1, -1],
            [-1, -1, 1],
            [1, -1, 1],
            [1, 1, 1],
            [-1, 1, 1],
        ],
        dtype=np.float64,
    )
    tris = [
        (0, 1, 2),
        (0, 2, 3),
        (4, 6, 5),
        (4, 7, 6),
        (0, 4, 5),
        (0, 5, 1),
        (1, 5, 6),
        (1, 6, 2),
        (2, 6, 7),
        (2, 7, 3),
        (3, 7, 4),
        (3, 4, 0),
    ]
    for preset in ("YZ", "XZ", "XY"):
        segs = slices.slice_triangles_with_plane(verts, tris, (0, 0, 0), preset)
        assert len(segs) >= 4
    custom = slices.slice_triangles_with_plane(verts, tris, (0, 0, 0), (1, 1, 0))
    assert len(custom) >= 4
    # Offset plane misses cube completely.
    assert slices.slice_triangles_with_plane(verts, tris, (5, 0, 0), "YZ") == []
    with pytest.raises(ValueError, match="Unknown plane preset"):
        slices.build_plane_basis("ZZ")
    with pytest.raises(ValueError, match="non-zero"):
        slices.build_plane_basis((0.0, 0.0, 0.0))


def test_rasterize_slice_plot_validates_inputs() -> None:
    with pytest.raises(ValueError, match="No cross-section segments"):
        slices.rasterize_slice_plot([("empty", [])], width=64, height=64)
    with pytest.raises(ValueError, match=">= 16"):
        slices.rasterize_slice_plot([("a", [((0.0, 0.0), (1.0, 0.0))])], width=8, height=8)
