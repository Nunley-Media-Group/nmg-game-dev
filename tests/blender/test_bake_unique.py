"""Unique-bake contract under Blender headless: AC1, AC3, AC4, AC5 (#67).

Run with scripts/run-blender-tests.sh. Under plain CPython the module is skipped.
"""

from __future__ import annotations

import importlib
import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

from .bake_fixtures import (  # noqa: E402
    budgets_file,
    build_asset,
    checker_image,
    clear_scene,
    image_material,
    plain_material,
    procedural_material,
    triplanar_material,
)

# Matches contract_core.validate.ALLOWED_NODE_TYPES: the UV Map node feeds each image vector,
# and reroutes are plumbing (#69 aligned this set with the contract).
_ALLOWED_NODES = {
    "BSDF_PRINCIPLED",
    "TEX_IMAGE",
    "NORMAL_MAP",
    "SEPARATE_COLOR",
    "OUTPUT_MATERIAL",
    "UVMAP",
    "REROUTE",
}
_KINDS = ("procedural", "triplanar", "image-texture")


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    # The default startup scene's Cube encloses the asset and would occlude its AO bake.
    clear_scene()
    yield
    clear_scene()


@pytest.fixture()
def core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.bake_core")


@pytest.fixture()
def budgets(tmp_path: Path) -> str:
    return budgets_file(tmp_path)


def _material_for(kind: str, name: str) -> Any:
    if kind == "procedural":
        return procedural_material(name)
    if kind == "triplanar":
        return triplanar_material(name)
    return image_material(name, checker_image(f"{name}_src"))


def _images_in(material: Any) -> dict[str, Any]:
    return {
        node.image.name: node.image
        for node in material.node_tree.nodes
        if node.type == "TEX_IMAGE" and node.image is not None
    }


@pytest.fixture()
def contract(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.contract_core")


def _contract_named_material(name: str) -> Any:
    """An authored material whose images already hold the contract names (#142).

    image_material wires T_Crate_Body_BC into Base Color. _N and _ORM are sampled through the same
    UV Map node, the way an authored material keeps its other channel images.
    """
    material = image_material(name, checker_image("T_Crate_Body_BC"))
    tree = material.node_tree
    uv = next(node for node in tree.nodes if node.type == "UVMAP")
    for suffix in ("N", "ORM"):
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = checker_image(f"T_Crate_Body_{suffix}")
        tree.links.new(uv.outputs["UV"], texture.inputs["Vector"])
    return material


def _single_collection_bake(core: Any, tmp_path: Path, budgets: str, kind: str) -> dict[str, Any]:
    build_asset("Crate", [_material_for(kind, "Authored")])
    return core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)


@pytest.mark.parametrize("kind", _KINDS)
def test_ac1_authored_material_bakes_to_contract_set(
    core: Any, tmp_path: Path, budgets: str, kind: str
) -> None:
    """AC1: the bake writes BC/N/ORM for each kind, rewires to allowed nodes, and passes proof."""
    result = _single_collection_bake(core, tmp_path, budgets, kind)

    assert result["kind"] == "bake"
    assert result["merged"] is False
    assert result["cache_hit"] is False
    assert len(result["materials"]) == 1
    assert result["materials"][0]["name"] == "M_Crate_Body"

    for variant in ("desktop", "mobile"):
        for kind_name in ("BC", "N", "ORM"):
            assert Path(result["materials"][0][variant][kind_name]).is_file()

    material = bpy.data.materials["M_Crate_Body"]
    unexpected = [
        node.type
        for node in material.node_tree.nodes
        if node.type not in _ALLOWED_NODES
        and not (
            node.type == "GROUP"
            and node.node_tree is not None
            and node.node_tree.name == "glTF Material Output"
        )
    ]
    assert not unexpected, f"unexpected nodes: {unexpected}"
    gltf_outs = [
        node
        for node in material.node_tree.nodes
        if node.type == "GROUP"
        and node.node_tree is not None
        and node.node_tree.name == "glTF Material Output"
    ]
    assert len(gltf_outs) == 1
    assert gltf_outs[0].inputs["Occlusion"].is_linked
    images = _images_in(material)
    colorspaces = {
        name.rsplit("_", 1)[-1]: image.colorspace_settings.name for name, image in images.items()
    }
    assert colorspaces == {"BC": "sRGB", "N": "Non-Color", "ORM": "Non-Color"}

    proof = result["proof"]
    assert proof["mean_abs_diff"] <= 0.03, proof
    assert proof["outlier_ratio"] <= 0.02, proof


def test_ac1_every_mesh_has_one_uvmap(core: Any, tmp_path: Path, budgets: str) -> None:
    """AC1: after the bake each mesh has exactly one UV map, named UVMap."""
    collection = build_asset("Crate", [_material_for("procedural", "Authored")], packed=False)
    core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)
    for obj in collection.objects:
        assert [layer.name for layer in obj.data.uv_layers] == ["UVMap"]


def test_ac1_valid_existing_layout_is_kept(core: Any, tmp_path: Path, budgets: str) -> None:
    """AC1: a valid non-overlapping UVMap is kept unchanged."""
    collection = build_asset("Crate", [_material_for("procedural", "Authored")], packed=True)
    obj = collection.objects[0]
    before = [tuple(item.uv) for item in obj.data.uv_layers["UVMap"].data]
    core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)
    after = [tuple(item.uv) for item in obj.data.uv_layers["UVMap"].data]
    assert before == after


def test_ac1_overlapping_layout_is_unwrapped(core: Any, tmp_path: Path, budgets: str) -> None:
    """AC1: an overlapping layout is replaced by one joint non-overlapping unwrap."""
    collection = build_asset("Crate", [_material_for("procedural", "Authored")], packed=False)
    obj = collection.objects[0]
    before = [tuple(item.uv) for item in obj.data.uv_layers["UVMap"].data]
    core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)
    after = [tuple(item.uv) for item in obj.data.uv_layers["UVMap"].data]
    assert before != after
    assert [layer.name for layer in obj.data.uv_layers] == ["UVMap"]


def test_ac3_desktop_and_mobile_sizes_and_bytes(core: Any, tmp_path: Path, budgets: str) -> None:
    """AC3: Desktop PNGs are 256 px and Mobile PNGs 128 px, with identical names and byte totals."""
    result = _single_collection_bake(core, tmp_path, budgets, "procedural")
    assert result["desktop_px"] == 256
    assert result["mobile_px"] == 128
    desktop = sorted(Path(path).name for path in result["desktop_textures"])
    mobile = sorted(Path(path).name for path in result["mobile_textures"])
    assert desktop == mobile
    for path in result["desktop_textures"]:
        image = bpy.data.images.load(path, check_existing=False)
        assert tuple(image.size) == (256, 256)
        bpy.data.images.remove(image)
    for path in result["mobile_textures"]:
        image = bpy.data.images.load(path, check_existing=False)
        assert tuple(image.size) == (128, 128)
        bpy.data.images.remove(image)
    assert result["texture_bytes_desktop"] == sum(
        Path(path).stat().st_size for path in result["desktop_textures"]
    )
    assert result["texture_bytes_mobile"] == sum(
        Path(path).stat().st_size for path in result["mobile_textures"]
    )


def test_ac4_materials_over_mobile_limit_merge_into_body(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC4: three materials on a standard_prop (Mobile limit 1) merge into one Body set."""
    materials = [
        procedural_material("M_Crate_Wood"),
        triplanar_material("M_Crate_Metal"),
        plain_material("M_Crate_Trim", (0.2, 0.2, 0.8)),
    ]
    collection = build_asset("Crate", materials, cuts=2)
    result = core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)
    assert result["merged"] is True
    assert [item["name"] for item in result["materials"]] == ["M_Crate_Body"]
    textures = sorted(Path(path).name for path in result["desktop_textures"])
    assert textures == [
        "T_Crate_Body_BC.png",
        "T_Crate_Body_N.png",
        "T_Crate_Body_ORM.png",
    ]
    for obj in collection.objects:
        assert {slot.material.name for slot in obj.material_slots} == {"M_Crate_Body"}
        assert all(polygon.material_index == 0 for polygon in obj.data.polygons)
        assert [layer.name for layer in obj.data.uv_layers] == ["UVMap"]


def test_ac4_materials_at_or_under_limit_keep_one_set_each(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC4: a hero_prop with two materials (Mobile limit 2) keeps one baked material each."""
    materials = [procedural_material("M_Crate_Wood"), plain_material("M_Crate_Trim")]
    build_asset("Crate", materials, cuts=2)
    budgets_path = Path(budgets)
    overrides = json.loads(budgets_path.read_text(encoding="utf-8"))
    overrides["hero_prop"] = {"max_texture_px": 128, "desktop": {"max_texture_px": 256}}
    budgets_path.write_text(json.dumps(overrides), encoding="utf-8")
    result = core.bake_asset("Crate", "hero_prop", tmp_path / "out", budgets, "CPU", 4)
    assert result["merged"] is False
    assert [item["name"] for item in result["materials"]] == [
        "M_Crate_Wood",
        "M_Crate_Trim",
    ]


def test_ac5_operator_and_direct_call_share_one_result(
    enabled_addon: str, tmp_path: Path, budgets: str
) -> None:
    """AC5: nmggamedev.bake_materials and bake_asset return the same paths and summary."""
    core = importlib.import_module(f"{enabled_addon}.bake_core")
    build_asset("Crate", [_material_for("procedural", "Authored")])
    direct = core.bake_asset("Crate", "standard_prop", tmp_path / "direct", budgets, "CPU", 4)

    clear_scene()
    build_asset("Crate", [_material_for("procedural", "Authored")])
    bpy.ops.nmggamedev.bake_materials(
        "EXEC_DEFAULT",
        collection_name="Crate",
        asset_class="standard_prop",
        out_dir=str(tmp_path / "operator"),
        budgets_path=budgets,
        device="CPU",
        samples=4,
    )
    operator = json.loads(bpy.context.scene.nmg_game_dev.last_result)

    assert operator["summary"] == direct["summary"]
    assert [Path(p).name for p in operator["desktop_textures"]] == [
        Path(p).name for p in direct["desktop_textures"]
    ]
    assert [Path(p).name for p in operator["mobile_textures"]] == [
        Path(p).name for p in direct["mobile_textures"]
    ]


def test_ac4_per_material_sets_keep_faces_and_their_own_channels(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC4: each material's faces stay on its own set, and its ORM carries its own AO.

    Regression: restoring material slots by popping them clamped face indices to 0, and a later
    channel pass then baked the second material's faces into the first material's images.
    """
    materials = [procedural_material("M_Crate_Wood"), plain_material("M_Crate_Trim")]
    collection = build_asset("Crate", materials, cuts=2)
    obj = collection.objects[0]
    before = Counter(obj.material_slots[p.material_index].material.name for p in obj.data.polygons)
    budgets_path = Path(budgets)
    overrides = json.loads(budgets_path.read_text(encoding="utf-8"))
    overrides["hero_prop"] = {"max_texture_px": 128, "desktop": {"max_texture_px": 256}}
    budgets_path.write_text(json.dumps(overrides), encoding="utf-8")

    core.bake_asset("Crate", "hero_prop", tmp_path / "out", budgets, "CPU", 4)

    after = Counter(obj.material_slots[p.material_index].material.name for p in obj.data.polygons)
    assert after == before
    trim_orm = next(
        node.image
        for node in bpy.data.materials["M_Crate_Trim"].node_tree.nodes
        if node.type == "TEX_IMAGE" and node.image is not None and "_ORM" in node.image.name
    )
    pixels = np.empty(trim_orm.size[0] * trim_orm.size[1] * 4, dtype=np.float32)
    trim_orm.pixels.foreach_get(pixels)
    covered = pixels.reshape(-1, 4)[:, 0] > 0.5
    assert covered.mean() > 0.05, "the second material's AO was not baked"


def test_issue142_bake_outputs_take_the_contract_names(
    core: Any, contract: Any, tmp_path: Path, budgets: str
) -> None:
    """#142 AC1, AC2: source images already named T_Crate_Body_<BC|N|ORM> stay as _Src, and the
    bake's outputs take the exact contract names, so the export gate finds no naming.texture."""
    build_asset("Crate", [_contract_named_material("M_Crate_Body")])
    suffixes = ("BC", "N", "ORM")
    sources = {
        suffix: np.array(bpy.data.images[f"T_Crate_Body_{suffix}"].pixels[:]) for suffix in suffixes
    }

    result = core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    assert result["materials"][0]["name"] == "M_Crate_Body"
    rewired = bpy.data.materials["M_Crate_Body"]
    assert set(_images_in(rewired)) == {f"T_Crate_Body_{suffix}" for suffix in suffixes}
    retired = bpy.data.materials["M_Crate_Body_Authoring"]
    assert set(_images_in(retired)) == {f"T_Crate_Body_{suffix}_Src" for suffix in suffixes}
    for suffix in suffixes:
        kept = np.array(bpy.data.images[f"T_Crate_Body_{suffix}_Src"].pixels[:])
        assert np.array_equal(kept, sources[suffix]), f"{suffix} source pixels changed"

    variants = bpy.ops.nmggamedev.generate_variants(
        collection_name="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=str(tmp_path / "export"),
    )
    assert variants == {"FINISHED"}
    report = contract.validate_asset("Crate", "standard_prop", budgets, authored=False)
    assert [item for item in report["findings"] if item["rule"] == "naming.texture"] == []


def test_issue142_repeated_bake_leaves_no_suffixed_contract_image(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """#142 AC3: baking an already-baked asset again keeps exactly one image per contract name."""
    build_asset("Crate", [_contract_named_material("M_Crate_Body")])
    core.bake_asset("Crate", "standard_prop", tmp_path / "first", budgets, "CPU", 4)

    second = core.bake_asset("Crate", "standard_prop", tmp_path / "second", budgets, "CPU", 4)

    assert second["cache_hit"] is False
    names = [image.name for image in bpy.data.images]
    for suffix in ("BC", "N", "ORM"):
        assert names.count(f"T_Crate_Body_{suffix}") == 1, names
    suffixed = [name for name in names if re.fullmatch(r"T_Crate_Body_(BC|N|ORM)\.\d+", name)]
    assert suffixed == []
    assert "T_Crate_Body_BC_Src2" in names


def test_issue393_mirror_white_metallic_emits_advisory_warning(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """#393 AC1: mirror-white metallic (>15%) succeeds with pbr.mirror_metallic_washout warning."""
    material = plain_material("M_Crate_Chrome", (0.96, 0.96, 0.96))
    bsdf = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.14
    build_asset("Crate", [material])

    result = core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    rules = [item["rule"] for item in result["warnings"]]
    assert "pbr.mirror_metallic_washout" in rules
    warning = next(
        item for item in result["warnings"] if item["rule"] == "pbr.mirror_metallic_washout"
    )
    assert warning["coverage_pct"] > 15.0
    assert "ReflectionProbe" in warning["remediation"]


def test_issue393_matte_material_emits_no_washout_warning(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """#393 AC2: normal matte material emits no pbr.mirror_metallic_washout warning."""
    build_asset("Crate", [plain_material("M_Crate_Matte", (0.4, 0.4, 0.4))])

    result = core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    assert [
        item for item in result["warnings"] if item["rule"] == "pbr.mirror_metallic_washout"
    ] == []


def test_issue393_rename_only_warns_on_float_srgb_mirror_white_metallic(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """#393 AC1: rename_only sRGB-encodes float BC buffers so linear 0.85 (~0.93 sRGB) warns."""
    mat = bpy.data.materials.new("M_Crate_Body")
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"

    def _img(name: str, rgba: tuple[float, float, float, float], cs: str) -> Any:
        img = bpy.data.images.new(name, 16, 16, alpha=True, float_buffer=True)
        img.colorspace_settings.name = cs
        buf = np.empty((16, 16, 4), dtype=np.float32)
        buf[...] = rgba
        img.pixels.foreach_set(buf.ravel())
        return img

    # Linear 0.85 encodes to ~0.931 in sRGB, above the 0.90 washout threshold.
    bc_img = _img("SrcChrome_BC", (0.85, 0.85, 0.85, 1.0), "sRGB")
    orm_img = _img("SrcChrome_ORM", (0.9, 0.12, 1.0, 1.0), "Non-Color")
    n_img = _img("SrcChrome_N", (0.5, 0.5, 1.0, 1.0), "Non-Color")

    bc_n = tree.nodes.new("ShaderNodeTexImage")
    bc_n.image = bc_img
    orm_n = tree.nodes.new("ShaderNodeTexImage")
    orm_n.image = orm_img
    n_n = tree.nodes.new("ShaderNodeTexImage")
    n_n.image = n_img
    sep = tree.nodes.new("ShaderNodeSeparateColor")
    nmap = tree.nodes.new("ShaderNodeNormalMap")
    nmap.uv_map = "UVMap"
    for node in (bc_n, orm_n, n_n):
        tree.links.new(uv.outputs["UV"], node.inputs["Vector"])
    tree.links.new(bc_n.outputs["Color"], bsdf.inputs["Base Color"])
    tree.links.new(orm_n.outputs["Color"], sep.inputs["Color"])
    tree.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    tree.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    tree.links.new(n_n.outputs["Color"], nmap.inputs["Color"])
    tree.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    build_asset("Crate", [mat])
    result = core.bake_asset(
        "Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4, rename_only=True
    )
    rules = [item["rule"] for item in result["warnings"]]
    assert "pbr.mirror_metallic_washout" in rules
