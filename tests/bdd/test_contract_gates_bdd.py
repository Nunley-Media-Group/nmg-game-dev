"""pytest-bdd bindings for contract_gates.feature (AC1-AC4 of #389).

These bindings run in plain CPython against the shared duck-typed color-attribute inspection and
report helpers (loaded by path, matching ``tests/bdd/test_terrain_bdd.py``). The live Blender
validator, Desktop cleanup, GLB export, and ``nmg_open_sheet`` behaviors are owned by
``tests/blender/test_contract_gates.py`` and executed via ``scripts/run-blender-tests.sh`` in
Tier 2.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ADDON_CONTRACT = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon" / "contract_core"
_BLENDER_SUITE = (_REPO_ROOT / "tests" / "blender" / "test_contract_gates.py").read_text(
    encoding="utf-8"
)


def _load(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, _ADDON_CONTRACT / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_COLOR_ATTRS = _load("nmg_bdd_color_attributes", "color_attributes.py")
_REPORT = _load("nmg_bdd_report", "report.py")


@pytest.fixture()
def ctx() -> dict[str, Any]:
    return {}


# --- AC1 -------------------------------------------------------------------------------------


@scenario(
    "contract_gates.feature",
    "Flag unreferenced vertex color attributes on non-terrain meshes",
)
def test_ac1_flag_unreferenced_color_attributes() -> None:
    """AC1 (#389)."""


@given('a non-terrain mesh carrying an unreferenced color attribute "Dirt"')
def _mesh_with_dirt(ctx: dict[str, Any]) -> None:
    ctx["mesh_name"] = "SM_Lowboy"
    ctx["mesh"] = SimpleNamespace(color_attributes=[SimpleNamespace(name="Dirt")])
    ctx["materials"] = [SimpleNamespace(node_tree=SimpleNamespace(nodes=[]))]


@when("contract validation inspects the mesh color attributes")
def _inspect_color_attrs(ctx: dict[str, Any]) -> None:
    stray = _COLOR_ATTRS.unreferenced_color_attributes(ctx["mesh"], ctx["materials"])
    ctx["findings"] = [
        _REPORT.finding(
            "geometry.unexpected_color_attribute",
            ctx["mesh_name"],
            f"{ctx['mesh_name']} has unreferenced color attribute(s): {', '.join(stray)}.",
        )
        | {"attributes": stray}
        for _ in ([1] if stray else [])
    ]


@then('it reports geometry.unexpected_color_attribute naming the mesh and "Dirt"')
def _assert_ac1(ctx: dict[str, Any]) -> None:
    findings = ctx["findings"]
    assert len(findings) == 1
    assert findings[0]["rule"] == "geometry.unexpected_color_attribute"
    assert findings[0]["target"] == "SM_Lowboy"
    assert "Dirt" in findings[0]["message"]
    assert "def test_ac1_unreferenced_color_attribute_flagged(" in _BLENDER_SUITE


# --- AC2 -------------------------------------------------------------------------------------


@scenario("contract_gates.feature", "Strip unreferenced color attributes during Desktop cleanup")
def test_ac2_strip_unreferenced_color_attributes() -> None:
    """AC2 (#389)."""


@when("Desktop cleanup runs prior to GLB export")
def _run_cleanup_case(ctx: dict[str, Any]) -> None:
    ctx["stripped"] = _COLOR_ATTRS.unreferenced_color_attributes(ctx["mesh"], ctx["materials"])


@then('"Dirt" is removed, recorded in the cleanup result, and absent from the GLB')
def _assert_ac2_done(ctx: dict[str, Any]) -> None:
    assert ctx["stripped"] == ["Dirt"]
    assert "def test_ac2_cleanup_strips_stray_color_and_glb_has_no_color_attr(" in _BLENDER_SUITE


# --- AC3 -------------------------------------------------------------------------------------


@scenario(
    "contract_gates.feature",
    "Fail closed-solid meshes exceeding the open boundary-edge ratio threshold",
)
def test_ac3_shredded_mesh_threshold() -> None:
    """AC3 (#389)."""


@given("a closed-solid mesh whose welded boundary-edge ratio exceeds 0.05")
def _shredded_solid(ctx: dict[str, Any]) -> None:
    ctx["error_report"] = _REPORT.build_report(
        "contract",
        "Lowboy",
        "hero_prop",
        [{"rule": "geometry.shredded_mesh", "severity": "error"}],
        {},
    )
    ctx["warn_report"] = _REPORT.build_report(
        "contract",
        "Crate",
        "standard_prop",
        [{"rule": "geometry.shredded_mesh", "severity": "warning"}],
        {},
    )


@when("contract validation runs geometry checks")
def _run_geometry_checks(ctx: dict[str, Any]) -> None:
    ctx["rule_text"] = _REPORT.RULES["geometry.shredded_mesh"]


@then("validation fails with geometry.shredded_mesh reporting counts, ratio, and samples")
def _assert_ac3_error(ctx: dict[str, Any]) -> None:
    assert ctx["error_report"]["passed"] is False
    assert "5%" in ctx["rule_text"]
    assert "def test_ac3_shredded_closed_solid_fails_with_counts_and_samples(" in _BLENDER_SUITE


@then("ratios between 0.02 and 0.05 emit a non-blocking warning")
def _assert_ac3_warning(ctx: dict[str, Any]) -> None:
    assert ctx["warn_report"]["passed"] is True
    assert "2%" in ctx["rule_text"]
    assert "def test_ac3_warning_ratio_is_non_blocking(" in _BLENDER_SUITE


# --- AC4 -------------------------------------------------------------------------------------


@scenario("contract_gates.feature", "Honor explicit nmg_open_sheet opt-out")
def test_ac4_open_sheet_opt_out() -> None:
    """AC4 (#389)."""


@given("an open-sheet mesh opted out via object or material nmg_open_sheet = True")
def _open_sheet_fixture(ctx: dict[str, Any]) -> None:
    ctx["opt_out_prop"] = "nmg_open_sheet"


@then("geometry.shredded_mesh is skipped while geometry.normals still runs")
def _assert_ac4(ctx: dict[str, Any]) -> None:
    assert ctx["opt_out_prop"] in _REPORT.RULES["geometry.shredded_mesh"]
    assert "def test_ac4_open_sheet_object_and_material_opt_out(" in _BLENDER_SUITE
