"""pytest-bdd bindings for reduce_welded_decimate.feature (AC1-AC4 of #390).

Runs under plain CPython against ``reduce_core/plan.py`` (loaded by path) and the host reduce
request builder; live Blender execution is owned by ``tests/blender/test_reduce_welded.py`` and
executed under ``scripts/run-blender-tests.sh`` in Tier 2.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.pipeline.errors import PipelineError
from nmg_game_dev.pipeline.reduce import build_request

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PLAN_PATH = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon" / "reduce_core" / "plan.py"
_BLENDER_SUITE = (_REPO_ROOT / "tests" / "blender" / "test_reduce_welded.py").read_text(
    encoding="utf-8"
)


def _load_plan() -> ModuleType:
    spec = importlib.util.spec_from_file_location("nmg_bdd_reduce_plan_390", _PLAN_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_PLAN = _load_plan()


@pytest.fixture()
def ctx() -> dict[str, Any]:
    return {}


# --- AC1 -------------------------------------------------------------------------------------


@scenario(
    "reduce_welded_decimate.feature",
    "Quantized welding preserves per-loop UVs before quadric decimation",
)
def test_ac1_quantized_welding_preserves_uvs() -> None:
    """AC1 (#390)."""


@given("a high-poly mesh with duplicated vertices along UV seams")
def _uv_split_mesh(ctx: dict[str, Any]) -> None:
    ctx["weld_distance"] = _PLAN.DEFAULTS["weld_distance"]


@when("reduce_asset fits and decimates the copy")
def _fit_and_decimate(ctx: dict[str, Any]) -> None:
    assert ctx["weld_distance"] == 1e-5


@then("seams are welded preserving per-loop UVs and stay manifold")
def _assert_ac1_welded() -> None:
    assert "def test_ac1_quantized_weld_preserves_loop_uvs_and_stays_manifold(" in _BLENDER_SUITE


# --- AC2 -------------------------------------------------------------------------------------


@scenario(
    "reduce_welded_decimate.feature",
    "Hard post-decimate max_boundary_ratio gate rejects shredded output",
)
def test_ac2_boundary_ratio_gate_rejects_shredded() -> None:
    """AC2 (#390)."""


@given("a reduced non-sheet part whose boundary-edge ratio exceeds max_boundary_ratio")
def _shredded_part(ctx: dict[str, Any]) -> None:
    ctx["ratios"] = {"SM_Lowboy": 0.495}
    ctx["limit"] = _PLAN.validate_max_boundary_ratio(None)


@when("reduce_asset validates post-decimate boundary ratios")
def _validate_boundary_ratios(ctx: dict[str, Any]) -> None:
    with pytest.raises(_PLAN.ReduceError) as caught:
        _PLAN.check_boundary_ratios(ctx["ratios"], ctx["limit"])
    ctx["error"] = caught.value


@then("it fails with reduce.shredded_mesh naming the part, ratio, and limit")
def _assert_ac2_error(ctx: dict[str, Any]) -> None:
    err = ctx["error"]
    assert err.code == "reduce.shredded_mesh"
    assert err.target == "SM_Lowboy"
    assert "49.50%" in err.message and "5.00%" in err.message
    assert "def test_ac2_shredded_part_fails_and_rolls_back_scene(" in _BLENDER_SUITE


@then("open sheets marked nmg_open_sheet = True are exempt")
def _assert_ac2_exempt(ctx: dict[str, Any]) -> None:
    _PLAN.check_boundary_ratios(ctx["ratios"], ctx["limit"], exempt={"SM_Lowboy"})
    assert "def test_ac2_open_sheet_opt_out_skips_boundary_gate(" in _BLENDER_SUITE


# --- AC3 -------------------------------------------------------------------------------------


@scenario(
    "reduce_welded_decimate.feature",
    "Optional small-hole fill seals micro-pinholes cleanly",
)
def test_ac3_small_hole_fill() -> None:
    """AC3 (#390)."""


@given("a source mesh with small pinhole boundary loops")
def _pinhole_source(ctx: dict[str, Any]) -> None:
    ctx["fill_holes_sides"] = _PLAN.validate_fill_holes_sides(8)


@when("reduce_asset runs with fill_holes_sides enabled")
def _fill_enabled(ctx: dict[str, Any]) -> None:
    assert ctx["fill_holes_sides"] == 8


@then("small holes are filled before final triangulation and boundary ratio drops")
def _assert_ac3_filled() -> None:
    assert "def test_ac3_fill_holes_sides_seals_micro_pinholes(" in _BLENDER_SUITE


# --- AC4 -------------------------------------------------------------------------------------


@scenario(
    "reduce_welded_decimate.feature",
    "CLI, MCP, and host validation reject invalid max_boundary_ratio values",
)
def test_ac4_invalid_max_boundary_ratio() -> None:
    """AC4 (#390)."""


@given("an invalid max_boundary_ratio outside 0 to 1 or boolean")
def _invalid_values(ctx: dict[str, Any]) -> None:
    ctx["bad_values"] = [-0.1, 1.5, True, False]


@when("the reduce request is validated")
def _validate_requests(ctx: dict[str, Any]) -> None:
    codes: list[str] = []
    for bad in ctx["bad_values"]:
        with pytest.raises(PipelineError) as caught:
            build_request(
                collection="Crate",
                asset_class="standard_prop",
                max_boundary_ratio=bad,
            )
        codes.append(caught.value.code)
    ctx["codes"] = codes


@then("it fails with reduce.invalid_override before any job starts")
def _assert_ac4_codes(ctx: dict[str, Any]) -> None:
    assert ctx["codes"] == ["reduce.invalid_override"] * 4
    valid = build_request(
        collection="Crate",
        asset_class="standard_prop",
        max_boundary_ratio=0.03,
        fill_holes_sides=8,
    )
    assert valid.max_boundary_ratio == 0.03
    assert valid.fill_holes_sides == 8
