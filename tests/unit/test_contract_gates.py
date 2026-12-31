"""Unit tests for #389 contract gates under plain CPython.

Loads ``contract_core/color_attributes.py`` and ``contract_core/report.py`` directly by path so
every branch of color-attribute reference inspection, report severity handling, and contract
documentation is verified without requiring Blender.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ADDON_CONTRACT = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon" / "contract_core"
_DOC_PATH = _REPO_ROOT / "docs" / "asset-contract.md"


def _load(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, _ADDON_CONTRACT / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


color_attributes = _load("nmg_color_attributes_under_test", "color_attributes.py")
report_mod = _load("nmg_report_under_test", "report.py")


class _ColorAttrList(list[Any]):
    def __init__(
        self,
        names: list[str],
        *,
        render_color_index: int | None = None,
        active_color_name: str | None = None,
        active_color: Any = None,
    ) -> None:
        super().__init__(SimpleNamespace(name=name) for name in names)
        if render_color_index is not None:
            self.render_color_index = render_color_index
        if active_color_name is not None:
            self.active_color_name = active_color_name
        if active_color is not None:
            self.active_color = active_color


def _mesh(
    names: list[str],
    *,
    render_color_index: int | None = None,
    active_color_name: str | None = None,
    active_color: Any = None,
) -> Any:
    return SimpleNamespace(
        color_attributes=_ColorAttrList(
            names,
            render_color_index=render_color_index,
            active_color_name=active_color_name,
            active_color=active_color,
        )
    )


def _material(*nodes: Any) -> Any:
    return SimpleNamespace(node_tree=SimpleNamespace(nodes=list(nodes)))


def test_unreferenced_color_attributes_returns_empty_without_layers() -> None:
    assert color_attributes.unreferenced_color_attributes(SimpleNamespace(), []) == []
    assert (
        color_attributes.unreferenced_color_attributes(SimpleNamespace(color_attributes=[]), [])
        == []
    )


def test_unreferenced_flags_stray_layers_and_respects_explicit_shader_refs() -> None:
    mesh = _mesh(["Dirt", "Mask", "UsedAttr", "UsedVC"])
    mat = _material(
        SimpleNamespace(type="VERTEX_COLOR", layer_name="UsedVC"),
        SimpleNamespace(type="ATTRIBUTE", attribute_name="UsedAttr", attribute_type="GEOMETRY"),
        SimpleNamespace(type="ATTRIBUTE", attribute_name="Dirt", attribute_type="OBJECT"),
        SimpleNamespace(type="TEX_IMAGE"),
    )
    assert color_attributes.unreferenced_color_attributes(mesh, [None, mat]) == ["Dirt", "Mask"]


def test_empty_vertex_color_layer_name_resolves_active_render_color() -> None:
    mat = _material(SimpleNamespace(type="VERTEX_COLOR", layer_name=""))

    by_index = _mesh(["Dirt", "Paint"], render_color_index=1)
    assert color_attributes.unreferenced_color_attributes(by_index, [mat]) == ["Dirt"]

    by_name = _mesh(["Dirt", "Paint"], active_color_name="Paint")
    assert color_attributes.unreferenced_color_attributes(by_name, [mat]) == ["Dirt"]

    by_obj = _mesh(["Dirt", "Paint"], active_color=SimpleNamespace(name="Paint"))
    assert color_attributes.unreferenced_color_attributes(by_obj, [mat]) == ["Dirt"]

    unresolved = _mesh(["Dirt", "Paint"])
    assert color_attributes.unreferenced_color_attributes(unresolved, [mat]) == ["Dirt", "Paint"]


def test_nested_node_group_references_and_cycles_are_handled() -> None:
    group_tree = SimpleNamespace(
        nodes=[SimpleNamespace(type="ATTRIBUTE", attribute_name="Keep", attribute_type="GEOMETRY")]
    )
    group_node = SimpleNamespace(type="GROUP", node_tree=group_tree)
    # Introduce a cycle between group_tree and itself.
    group_tree.nodes.append(group_node)
    mat = _material(group_node, SimpleNamespace(type="GROUP", node_tree=None))
    mesh = _mesh(["Keep", "Stray"])
    assert color_attributes.unreferenced_color_attributes(mesh, [mat]) == ["Stray"]


def test_material_without_node_tree_keeps_all_color_attrs_unreferenced() -> None:
    mesh = _mesh(["Dirt"])
    mat = SimpleNamespace(node_tree=None)
    assert color_attributes.unreferenced_color_attributes(mesh, [mat]) == ["Dirt"]


@pytest.mark.parametrize(
    ("findings", "expected_passed"),
    [
        ([], True),
        ([{"rule": "geometry.shredded_mesh", "severity": "warning"}], True),
        ([{"rule": "geometry.shredded_mesh", "severity": "error"}], False),
        ([{"rule": "geometry.unexpected_color_attribute"}], False),
        (
            [
                {"rule": "geometry.shredded_mesh", "severity": "warning"},
                {"rule": "geometry.loose"},
            ],
            False,
        ),
    ],
)
def test_build_report_treats_only_warning_severity_as_non_blocking(
    findings: list[dict[str, Any]], expected_passed: bool
) -> None:
    report = report_mod.build_report("contract", "Asset", "standard_prop", findings, {})
    assert report["passed"] is expected_passed
    assert report["findings"] == findings


def test_rules_catalogue_defines_both_new_contract_rules() -> None:
    shredded = report_mod.RULES["geometry.shredded_mesh"]
    assert "nmg_open_sheet" in shredded
    assert "5%" in shredded and "2%" in shredded

    color = report_mod.RULES["geometry.unexpected_color_attribute"]
    assert "COLOR_0/COLOR_1" in color
    assert "ShaderNodeVertexColor" in color
    assert "ShaderNodeAttribute" in color


def test_asset_contract_documents_shredded_mesh_open_sheet_and_color_attributes() -> None:
    text = _DOC_PATH.read_text(encoding="utf-8")
    section_3 = text[text.index("## 3. Geometry") : text.index("## 4.")]
    assert "geometry.shredded_mesh" in section_3
    assert "nmg_open_sheet" in section_3
    assert "0.02" in section_3 and "0.05" in section_3
    assert "geometry.unexpected_color_attribute" in section_3
    assert "color_attributes" in section_3
    assert "COLOR_0" in section_3
