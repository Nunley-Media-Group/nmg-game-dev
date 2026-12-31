"""Spatial inspection under Blender headless: AC3-AC6 (SCN003-SCN006).

Run with scripts/run-blender-tests.sh. Under plain CPython the module is skipped.
"""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")

import bmesh  # noqa: E402

from .contract_fixtures import build_crate, clear_scene  # noqa: E402
from .inspect_fixtures import build_clean, build_probe  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "skills" / "model-asset" / "SKILL.md"


def _one(report: dict[str, Any], rule: str) -> dict[str, Any]:
    matches = [finding for finding in report["findings"] if finding["rule"] == rule]
    assert len(matches) == 1, f"expected one {rule} finding, got {matches}"
    return matches[0]


def _snapshot() -> dict[str, Any]:
    return {
        "objects": sorted(
            (obj.name, tuple(obj.location), tuple(obj.rotation_euler), tuple(obj.scale))
            for obj in bpy.data.objects
        ),
        "counts": {
            name: len(getattr(bpy.data, name))
            for name in ("objects", "meshes", "materials", "collections", "node_groups", "images")
        },
    }


@pytest.fixture()
def core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.inspect_core")


@pytest.fixture()
def contract_error(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core.report").ContractError


# ---------------------------------------------------------------------------
# AC3: a defective collection reports every spatial finding
# ---------------------------------------------------------------------------


def test_defective_collection_reports_every_spatial_finding(core: Any) -> None:
    """SCN003: floating, interpenetration, non_manifold, and over_budget, with their fields."""
    build_probe()
    report = core.inspect_asset("Probe", "small_prop")
    json.dumps(report)

    assert report["kind"] == "inspect"
    assert report["passed"] is False

    floating = _one(report, "floating")
    assert floating["blocking"] is True
    assert floating["parts"] == ["SM_Probe_Floating"]
    assert floating["gap"] == pytest.approx(0.05, abs=1e-6)

    interpenetration = _one(report, "interpenetration")
    assert interpenetration["blocking"] is True
    assert interpenetration["whitelisted"] is False
    assert interpenetration["parts"] == ["SM_Probe_Pair_A", "SM_Probe_Pair_B"]

    non_manifold = _one(report, "non_manifold")
    assert non_manifold["blocking"] is True
    assert non_manifold["parts"] == ["SM_Probe_Open"]
    assert non_manifold["edges"] == 4

    over_budget = _one(report, "over_budget")
    assert over_budget["blocking"] is True
    assert over_budget["budget"] == 2000
    assert over_budget["triangles"] == report["triangles"]["total"]
    assert over_budget["triangles"] > 2000

    assert report["triangles"]["headroom"] == 2000 - report["triangles"]["total"]
    for part in report["parts"]:
        assert set(part["bounds"]) == {"min", "max"}
        assert isinstance(part["geometry"], list)


def test_defective_collection_has_no_finding_on_the_body(core: Any) -> None:
    """SCN003: the body and the open box that touches it are not floating."""
    build_probe()
    report = core.inspect_asset("Probe", "small_prop")
    floating_parts = [
        part
        for finding in report["findings"]
        if finding["rule"] == "floating"
        for part in finding["parts"]
    ]
    assert "SM_Probe_Body" not in floating_parts
    assert "SM_Probe_Open" not in floating_parts


# ---------------------------------------------------------------------------
# AC4: a clean asset passes, with headroom
# ---------------------------------------------------------------------------


def test_clean_collection_passes_with_headroom(core: Any) -> None:
    """SCN004: no blocking finding when intentional overlap is whitelisted, plus headroom."""
    build_clean()
    report = core.inspect_asset(
        "Clean", "small_prop", allowed_overlaps=[("SM_Clean_Overlap", "SM_Clean_Top")]
    )

    assert report["passed"] is True
    assert [finding for finding in report["findings"] if finding["blocking"]] == []
    assert report["triangles"]["headroom"] > 0

    rail = next(part for part in report["parts"] if part["name"] == "SM_Clean_Rail")
    assert rail["bounds"]["min"][0] == pytest.approx(0.25, abs=1e-5)


def test_ac1_interpenetration_blocks_unless_whitelisted(core: Any) -> None:
    """AC1 (#394): unwhitelisted overlap blocks; explicit pair whitelist clears it."""
    build_clean()
    blocked = core.inspect_asset("Clean", "small_prop")
    assert blocked["passed"] is False
    finding = _one(blocked, "interpenetration")
    assert finding["blocking"] is True
    assert finding["whitelisted"] is False
    assert finding["parts"] == ["SM_Clean_Overlap", "SM_Clean_Top"]

    # Order-independent pair whitelist marks the finding non-blocking/whitelisted.
    allowed = core.inspect_asset(
        "Clean", "small_prop", allowed_overlaps=[("SM_Clean_Top", "SM_Clean_Overlap")]
    )
    assert allowed["passed"] is True
    wl_finding = _one(allowed, "interpenetration")
    assert wl_finding["blocking"] is False
    assert wl_finding["whitelisted"] is True


def test_ac1_custom_property_whitelists_overlap(core: Any) -> None:
    """AC1 (#394): nmg_allow_overlap custom property whitelists named peer objects only."""
    build_clean()
    top = bpy.data.objects["SM_Clean_Top"]
    top["nmg_allow_overlap"] = ["SM_Clean_Overlap"]
    report = core.inspect_asset("Clean", "small_prop")
    assert report["passed"] is True
    finding = _one(report, "interpenetration")
    assert finding["blocking"] is False
    assert finding["whitelisted"] is True

    # Boolean True must NOT wildcard-whitelist overlaps.
    top["nmg_allow_overlap"] = True
    blocked = core.inspect_asset("Clean", "small_prop")
    assert blocked["passed"] is False
    assert _one(blocked, "interpenetration")["blocking"] is True


def test_invalid_allowed_overlaps_raises_structured_error(core: Any, contract_error: Any) -> None:
    """AC1 (#394): malformed allowed_overlaps entries fail fast with a ContractError."""
    build_clean()
    with pytest.raises(contract_error) as info:
        core.inspect_asset("Clean", "small_prop", allowed_overlaps=[("SM_Clean_Top", "")])
    assert info.value.code == "inspect.invalid_allowed_overlaps"


def test_operator_accepts_allowed_overlaps_and_rejects_bad_syntax(enabled_addon: str) -> None:
    """AC1 (#394): nmggamedev.inspect_spatial parses allowed_overlaps pairs."""
    build_clean()
    assert bpy.ops.nmggamedev.inspect_spatial(
        collection_name="Clean",
        asset_class="small_prop",
        allowed_overlaps="SM_Clean_Overlap:SM_Clean_Top",
    ) == {"FINISHED"}
    stored = json.loads(bpy.context.scene.nmg_game_dev.last_result)
    assert stored["passed"] is True

    assert bpy.ops.nmggamedev.inspect_spatial(
        collection_name="Clean",
        asset_class="small_prop",
        allowed_overlaps=json.dumps([["SM_Clean_Top", "SM_Clean_Overlap"]]),
    ) == {"FINISHED"}
    stored_json = json.loads(bpy.context.scene.nmg_game_dev.last_result)
    assert stored_json["passed"] is True

    with pytest.raises(RuntimeError, match="inspect.invalid_allowed_overlaps"):
        bpy.ops.nmggamedev.inspect_spatial(
            collection_name="Clean",
            asset_class="small_prop",
            allowed_overlaps="missing_colon",
        )

    with pytest.raises(RuntimeError, match="inspect.invalid_allowed_overlaps"):
        bpy.ops.nmggamedev.inspect_spatial(
            collection_name="Clean",
            asset_class="small_prop",
            allowed_overlaps="[not valid json",
        )


def test_nested_partial_vertex_impalement_is_detected(core: Any) -> None:
    """AC1/AC2 (#394): a small part enclosed completely inside a larger part is detected."""
    clear_scene()
    col = bpy.data.collections.new("Nested")
    bpy.context.scene.collection.children.link(col)
    outer_bm = bmesh.new()
    bmesh.ops.create_cube(outer_bm, size=1.0)
    _link_mesh(col, "SM_Outer", outer_bm)
    inner_bm = bmesh.new()
    bmesh.ops.create_cube(inner_bm, size=0.1)
    _link_mesh(col, "SM_Inner", inner_bm)

    report = core.inspect_asset("Nested", "standard_prop")
    assert report["passed"] is False
    finding = _one(report, "interpenetration")
    assert finding["blocking"] is True
    assert finding["parts"] == ["SM_Inner", "SM_Outer"]


def test_flush_contact_is_not_interpenetration(core: Any) -> None:
    """SCN004: a cap that only touches the body's top face is not reported as interpenetrating."""
    build_clean()
    report = core.inspect_asset("Clean", "small_prop")
    pairs = [
        finding["parts"] for finding in report["findings"] if finding["rule"] == "interpenetration"
    ]
    assert ["SM_Clean_Body", "SM_Clean_Top"] not in pairs
    assert ["SM_Clean_Overlap", "SM_Clean_Top"] in pairs


def test_budget_override_changes_the_budget_and_headroom(core: Any, tmp_path: Path) -> None:
    """AC3/FR3: nmg-budgets.json overrides the Desktop tris used for over_budget and headroom."""
    build_probe()
    overrides = tmp_path / "nmg-budgets.json"
    overrides.write_text(json.dumps({"small_prop": {"desktop": {"tris": 5000}}}), encoding="utf-8")
    report = core.inspect_asset("Probe", "small_prop", str(overrides))
    assert report["triangles"]["budget"] == 5000
    assert report["triangles"]["headroom"] == 5000 - report["triangles"]["total"]
    assert all(finding["rule"] != "over_budget" for finding in report["findings"])


# ---------------------------------------------------------------------------
# AC5: bad inputs fail with structured errors and change nothing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("collection", "asset_class", "code"),
    [
        ("Missing", "standard_prop", "inspect.collection_missing"),
        ("Probe", "spaceship", "inspect.unknown_asset_class"),
    ],
)
def test_bad_inputs_raise_structured_errors_and_change_nothing(
    core: Any, contract_error: Any, collection: str, asset_class: str, code: str
) -> None:
    """SCN005: each failure carries code, message, and remediation, and the scene is untouched."""
    build_probe()
    before = _snapshot()
    with pytest.raises(contract_error) as info:
        core.inspect_asset(collection, asset_class)
    assert info.value.code == code
    assert info.value.message
    assert info.value.remediation
    assert _snapshot() == before


def test_collection_without_mesh_parts_returns_an_empty_report(core: Any) -> None:
    """AC5: a collection with no mesh parts returns an empty report instead of crashing."""
    build_probe()
    empty = bpy.data.collections.new("Empty")
    bpy.context.scene.collection.children.link(empty)
    before = _snapshot()
    report = core.inspect_asset("Empty", "small_prop")
    assert report["parts"] == []
    assert report["findings"] == []
    assert report["triangles"]["total"] == 0
    json.dumps(report)
    assert _snapshot() == before


def test_invalid_budget_file_raises_the_budget_code(
    core: Any, contract_error: Any, tmp_path: Path
) -> None:
    """AC5: a malformed nmg-budgets.json raises as a ContractError with its own code."""
    build_probe()
    broken = tmp_path / "nmg-budgets.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(contract_error) as info:
        core.inspect_asset("Probe", "small_prop", str(broken))
    assert info.value.code == "variants.budget_override_invalid"


# ---------------------------------------------------------------------------
# AC6: the live-session snippet and the operator return the report
# ---------------------------------------------------------------------------


def _skill_snippet() -> str:
    match = re.search(r"```python\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.DOTALL)
    assert match is not None, "SKILL.md has no fenced python block"
    return match.group(1)


def test_skill_snippet_and_operator_return_the_same_report(enabled_addon: str) -> None:
    """SCN006: the SKILL.md snippet and nmggamedev.inspect_spatial agree and change no scene."""
    build_probe()
    before = _snapshot()

    code = _skill_snippet().replace("<Name>", "Probe").replace("<asset_class>", "small_prop")
    namespace: dict[str, Any] = {}
    exec(compile(code, str(SKILL), "exec"), namespace)  # noqa: S102 - the documented snippet
    report = namespace["report"]
    assert report["kind"] == "inspect"
    assert _snapshot() == before

    assert bpy.ops.nmggamedev.inspect_spatial(
        collection_name="Probe", asset_class="small_prop"
    ) == {"FINISHED"}
    stored = json.loads(bpy.context.scene.nmg_game_dev.last_result)
    assert stored == json.loads(json.dumps(report))
    assert _snapshot() == before


def test_operator_reports_an_error_and_stores_no_report_on_a_missing_collection(
    enabled_addon: str,
) -> None:
    """AC6: a ContractError is an ERROR report (RuntimeError under bpy.ops) and stores nothing."""
    build_probe()
    bpy.context.scene.nmg_game_dev.last_result = ""
    with pytest.raises(RuntimeError, match="inspect.collection_missing"):
        bpy.ops.nmggamedev.inspect_spatial(collection_name="Missing", asset_class="small_prop")
    assert bpy.context.scene.nmg_game_dev.last_result == ""


# ---------------------------------------------------------------------------
# #153: each part's geometry entries match contract validation (SCN006, SCN007)
# ---------------------------------------------------------------------------


def _link_mesh(
    collection: bpy.types.Collection, name: str, bm: bmesh.types.BMesh
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def _geometry_collection() -> None:
    """Collection Geo: a closed body and a part with two loose vertices in one vertex group.

    The part has a non-identity world transform, so its samples must come out in world space.
    """
    clear_scene()
    collection = bpy.data.collections.new("Geo")
    bpy.context.scene.collection.children.link(collection)

    body = bmesh.new()
    bmesh.ops.create_cube(body, size=1.0)
    _link_mesh(collection, "SM_Geo_Body", body)

    part = bmesh.new()
    bmesh.ops.create_cube(part, size=0.4)
    bmesh.ops.translate(part, verts=part.verts[:], vec=(1.0, 0.0, 0.0))
    part.verts.new((1.6, 0.0, 0.0))  # loose vertex 8
    part.verts.new((1.6, 0.5, 0.0))  # loose vertex 9
    loose = _link_mesh(collection, "SM_Geo_Loose", part)
    loose.vertex_groups.new(name="Stray").add([8, 9], 1.0, "REPLACE")
    loose.location = (2.0, 3.0, 4.0)
    loose.rotation_euler = (0.0, 0.0, 0.3)
    loose.scale = (1.5, 1.2, 1.0)
    bpy.context.view_layer.update()


def _contract_geometry(report: dict[str, Any], target: str) -> dict[str, dict[str, Any]]:
    """The geometry findings one object carries in a contract report, keyed by rule."""
    return {
        item["rule"]: item
        for item in report["findings"]
        if item["rule"].startswith("geometry.") and item["target"] == target
    }


def test_scn006_part_geometry_matches_contract_validation(core: Any, enabled_addon: str) -> None:
    """SCN006: each part's geometry entries carry the count and samples of contract validation."""
    _geometry_collection()
    contract = importlib.import_module(f"{enabled_addon}.contract_core")
    expected_report = contract.validate_asset("Geo", "small_prop")
    report = core.inspect_asset("Geo", "small_prop")

    loose_part = next(part for part in report["parts"] if part["name"] == "SM_Geo_Loose")
    loose = next(entry for entry in loose_part["geometry"] if entry["rule"] == "geometry.loose")
    assert loose["count"] == 2
    assert [sample["index"] for sample in loose["samples"]] == [8, 9]

    for part in report["parts"]:
        expected = _contract_geometry(expected_report, part["name"])
        actual = {entry["rule"]: entry for entry in part["geometry"]}
        assert actual.keys() == expected.keys(), part["name"]
        for rule, entry in actual.items():
            assert entry["count"] == expected[rule]["count"], rule
            assert entry["samples"] == expected[rule]["samples"], rule


def test_scn007_clean_part_has_no_geometry_findings(core: Any) -> None:
    """SCN007: a clean crate's part carries no geometry entries, and the report still passes."""
    build_crate()
    report = core.inspect_asset("Crate", "standard_prop")

    assert report["passed"] is True
    crate = next(part for part in report["parts"] if part["name"] == "SM_Crate")
    assert crate["geometry"] == []
