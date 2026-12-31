"""Offline unit tests for pure-NumPy advisory PBR lint checks (#393)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_PBR_LINT_PATH = (
    Path(__file__).resolve().parents[2]
    / "plugins"
    / "nmg-game-dev-blender-addon"
    / "bake_core"
    / "pbr_lint.py"
)


def _load_pbr_lint() -> Any:
    name = "nmg_pbr_lint_unit"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _PBR_LINT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pbr_lint = _load_pbr_lint()


def _arrays(
    total: int,
    hits: int,
    *,
    bc_hit: tuple[float, float, float] = (0.96, 0.96, 0.96),
    metal_hit: float = 1.0,
    rough_hit: float = 0.14,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    bc = np.full((total, 3), 0.3, dtype=np.float32)
    metal = np.zeros(total, dtype=np.float32)
    rough = np.full(total, 0.6, dtype=np.float32)
    bc[:hits] = bc_hit
    metal[:hits] = metal_hit
    rough[:hits] = rough_hit
    return bc, metal, rough


def test_ac1_warns_above_fifteen_percent_with_coverage_and_remediation() -> None:
    bc, metal, rough = _arrays(1000, 151)
    warning = pbr_lint.check_mirror_metallic_washout("M_Lowboy_Body", bc, metal, rough)
    assert warning is not None
    assert warning["rule"] == "pbr.mirror_metallic_washout"
    assert warning["target"] == "M_Lowboy_Body"
    assert warning["coverage_pct"] == pytest.approx(15.1)
    assert "15.1%" in warning["message"]
    for token in ("0.75-0.85", "0.18", "ReflectionProbe"):
        assert token in warning["remediation"]


def test_ac1_luminance_matches_near_white_tinted_metallic() -> None:
    # min(R, G, B) = 0.85 <= 0.90, but Rec.709 luminance = 0.921 > 0.90.
    bc, metal, rough = _arrays(100, 20, bc_hit=(0.95, 0.92, 0.85))
    assert pbr_lint.mirror_metallic_coverage(bc, metal, rough) == pytest.approx(20.0)
    assert pbr_lint.check_mirror_metallic_washout("M_Chrome", bc, metal, rough) is not None


def test_ac2_no_warning_at_or_below_fifteen_percent() -> None:
    for hits in (0, 149, 150):
        bc, metal, rough = _arrays(1000, hits)
        assert pbr_lint.check_mirror_metallic_washout("M_Trim", bc, metal, rough) is None


@pytest.mark.parametrize(
    ("bc_hit", "metal_hit", "rough_hit"),
    [
        ((0.96, 0.96, 0.96), 0.79, 0.14),
        ((0.89, 0.89, 0.89), 1.0, 0.14),
        ((0.96, 0.96, 0.96), 1.0, 0.16),
    ],
)
def test_non_matching_metallic_roughness_or_albedo_emit_no_warning(
    bc_hit: tuple[float, float, float], metal_hit: float, rough_hit: float
) -> None:
    bc, metal, rough = _arrays(100, 100, bc_hit=bc_hit, metal_hit=metal_hit, rough_hit=rough_hit)
    assert pbr_lint.mirror_metallic_coverage(bc, metal, rough) == 0.0
    assert pbr_lint.check_mirror_metallic_washout("M_Safe", bc, metal, rough) is None


def test_mask_excludes_background_texels_and_empty_mask_returns_zero() -> None:
    bc, metal, rough = _arrays(100, 50)
    # First 50 pixels are masked out (background gutter); active 50 pixels are safe matte.
    mask = np.zeros(100, dtype=bool)
    mask[50:] = True
    assert pbr_lint.mirror_metallic_coverage(bc, metal, rough, mask=mask) == 0.0
    assert pbr_lint.check_mirror_metallic_washout("M_Masked", bc, metal, rough, mask=mask) is None
    assert pbr_lint.mirror_metallic_coverage(bc, metal, rough, mask=np.zeros(100, bool)) == 0.0


def test_2d_image_buffers_match_and_respect_alpha_mask() -> None:
    bc = np.full((10, 10, 3), 0.3, dtype=np.float32)
    metal = np.zeros((10, 10), dtype=np.float32)
    rough = np.full((10, 10), 0.6, dtype=np.float32)
    bc[:2, :, :] = 0.96
    metal[:2, :] = 1.0
    rough[:2, :] = 0.14
    mask = np.ones((10, 10), dtype=bool)
    assert pbr_lint.mirror_metallic_coverage(bc, metal, rough, mask=mask) == pytest.approx(20.0)
    assert pbr_lint.check_mirror_metallic_washout("M_2D", bc, metal, rough, mask=mask) is not None
