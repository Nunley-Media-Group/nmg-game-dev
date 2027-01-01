"""Live Blender tests for glTF Material Output Occlusion wiring and export gates (#388)."""

from __future__ import annotations

import importlib
import json
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")

from .contract_fixtures import build_crate, clear_scene  # noqa: E402 -- after importorskip("bpy")


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    yield
    clear_scene()


def _write_dummy_png(path: Path) -> Path:
    img = bpy.data.images.new("__nmg_occ_tmp", 16, 16)
    try:
        img.generated_color = (0.5, 0.7, 0.2, 1.0)
        img.filepath_raw = str(path)
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    return path


def _read_glb_doc(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    jlen = struct.unpack_from("<I", raw, 12)[0]
    return dict(json.loads(raw[20 : 20 + jlen].decode("utf-8")))


def test_ac1_rewire_wires_orm_red_and_reuses_single_group(
    enabled_addon: str, tmp_path: Path
) -> None:
    """AC1: build_material links Separate Color.Red -> glTF Material Output.Occlusion."""
    clear_scene()
    rewire = importlib.import_module(f"{enabled_addon}.bake_core.rewire")
    contract = importlib.import_module(f"{enabled_addon}.contract_core")
    variants_tex = importlib.import_module(f"{enabled_addon}.variants_core.textures")
    build_crate()
    paths = {
        "BC": _write_dummy_png(tmp_path / "T_Crate_Body_BC.png"),
        "N": _write_dummy_png(tmp_path / "T_Crate_Body_N.png"),
        "ORM": _write_dummy_png(tmp_path / "T_Crate_Body_ORM.png"),
    }
    mat_a = rewire.build_material("M_Crate_Body", "Crate", "Body", paths)
    mat_b = rewire.build_material("M_Crate_Trim", "Crate", "Trim", paths)

    # Single shared node group datablock (no .001 duplicate) with all glTF importer sockets.
    gltf_groups = [g for g in bpy.data.node_groups if g.name.startswith("glTF Material Output")]
    assert [g.name for g in gltf_groups] == ["glTF Material Output"]
    socket_names = {
        item.name for item in gltf_groups[0].interface.items_tree if item.in_out == "INPUT"
    }
    assert {
        "Occlusion",
        "Thickness",
        "Dispersion",
        "Iridescence Factor",
        "Iridescence Thickness Minimum",
    } <= socket_names

    for mat in (mat_a, mat_b):
        grp = next(
            n
            for n in mat.node_tree.nodes
            if n.type == "GROUP" and n.node_tree.name == "glTF Material Output"
        )
        occ_input = grp.inputs["Occlusion"]
        assert occ_input.is_linked
        assert occ_input.links[0].from_node.type == "SEPARATE_COLOR"
        assert occ_input.links[0].from_socket.name == "Red"
        variants_tex.check_baked_material(mat)

    obj = bpy.data.objects["SM_Crate"]
    obj.data.materials[0] = mat_a
    report = contract.validate_asset("Crate", "standard_prop")
    mat_findings = [f for f in report["findings"] if f["rule"].startswith("material.")]
    assert mat_findings == [], mat_findings


def test_ac2_arbitrary_group_node_and_unlinked_gltf_group_are_rejected(
    enabled_addon: str,
) -> None:
    """AC2: custom ShaderNodeGroup is still rejected by both validate_asset and variants."""
    clear_scene()
    contract = importlib.import_module(f"{enabled_addon}.contract_core")
    variants_tex = importlib.import_module(f"{enabled_addon}.variants_core.textures")
    variant_error = importlib.import_module(f"{enabled_addon}.variants_core.errors").VariantError
    build_crate()
    mat = bpy.data.objects["SM_Crate"].data.materials[0]
    custom_tree = bpy.data.node_groups.new("CustomFx", "ShaderNodeTree")
    custom_node = mat.node_tree.nodes.new("ShaderNodeGroup")
    custom_node.node_tree = custom_tree

    report = contract.validate_asset("Crate", "standard_prop")
    assert any(f["rule"] == "material.node_types" for f in report["findings"])
    with pytest.raises(variant_error) as exc_info:
        variants_tex.check_baked_material(mat)
    assert exc_info.value.code == "variants.unbaked_material"

    # Remove custom group and unlink Occlusion on the glTF Material Output node.
    mat.node_tree.nodes.remove(custom_node)
    gltf_node = next(
        n
        for n in mat.node_tree.nodes
        if n.type == "GROUP" and n.node_tree.name == "glTF Material Output"
    )
    for link in list(gltf_node.inputs["Occlusion"].links):
        mat.node_tree.links.remove(link)
    unlinked_report = contract.validate_asset("Crate", "standard_prop")
    assert any(f["rule"] == "material.node_types" for f in unlinked_report["findings"])


def test_ac3_export_variants_writes_shared_occlusion_texture(
    enabled_addon: str, tmp_path: Path
) -> None:
    """AC3: exported Desktop and Mobile GLBs emit occlusionTexture sharing the single ORM image."""
    clear_scene()
    export_mod = importlib.import_module(f"{enabled_addon}.variants_core.export")
    glb_images = importlib.import_module(f"{enabled_addon}.variants_core.glb_images")
    build_crate()

    result = export_mod.export_variants("Crate", "Props", str(tmp_path))
    for key in ("desktop_glb", "mobile_glb"):
        glb = Path(result[key])
        assert glb_images.occlusion_defects(glb) == []
        doc = _read_glb_doc(glb)
        orm_images = [img for img in doc["images"] if "ORM" in img.get("name", "")]
        assert len(orm_images) == 1, doc["images"]
        assert orm_images[0]["uri"] == "T_Crate_Body_ORM.png"
        for mat in doc["materials"]:
            occ = mat["occlusionTexture"]["index"]
            mr = mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"]
            assert doc["textures"][occ]["source"] == doc["textures"][mr]["source"]


def test_export_require_occlusion_rejects_glb_missing_occlusion(
    enabled_addon: str, tmp_path: Path
) -> None:
    """AC3: _require_occlusion raises VariantError(export.occlusion_missing) on bad GLB."""
    export_mod = importlib.import_module(f"{enabled_addon}.variants_core.export")
    variant_error = importlib.import_module(f"{enabled_addon}.variants_core.errors").VariantError
    bad_glb = tmp_path / "bad.glb"
    doc = {
        "asset": {"version": "2.0"},
        "images": [{"name": "T_Crate_Body_ORM", "uri": "T_Crate_Body_ORM.png"}],
        "textures": [{"source": 0}],
        "materials": [
            {
                "name": "M_Crate_Body",
                "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": 0}},
            }
        ],
    }
    json_bytes = json.dumps(doc).encode("utf-8")
    json_bytes += b" " * ((-len(json_bytes)) % 4)
    bad_glb.write_bytes(
        struct.pack("<4sII", b"glTF", 2, 20 + len(json_bytes))
        + struct.pack("<I4s", len(json_bytes), b"JSON")
        + json_bytes
    )
    with pytest.raises(variant_error) as exc_info:
        export_mod._require_occlusion("Desktop", bad_glb)
    assert exc_info.value.code == "export.occlusion_missing"
