"""Blender export + reimport proof for external-URI GLB textures (#332 AC10).

Verifies that both static and rigged mesh assets exported through ``variants_core`` write ``.glb``
files whose images reference sibling ``T_*.png`` files by relative URI (no embedded image buffer
views) and pass ``contract_core.reimport.reimport_check`` with BC, N, and ORM textures loaded.

Run with scripts/run-blender-tests.sh. Under plain CPython the module is skipped.
"""

from __future__ import annotations

import importlib
import json
import struct
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")


def _read_glb_json(glb: Path) -> dict[str, Any]:
    data = glb.read_bytes()
    assert data[:4] == b"glTF"
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    assert chunk_type == b"JSON"
    parsed: dict[str, Any] = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))
    return parsed


def _assert_external_uris(folder: Path, glb: Path) -> list[str]:
    doc = _read_glb_json(glb)
    images = doc.get("images", [])
    assert images, f"{glb} has no images"
    uris: list[str] = []
    for image in images:
        assert "bufferView" not in image, f"{glb} still embeds {image}"
        uri = image.get("uri")
        assert isinstance(uri, str) and uri.startswith("T_") and uri.endswith(".png"), image
        assert (folder / uri).is_file(), f"{uri} missing beside {glb}"
        uris.append(uri)
    return sorted(uris)


def test_static_export_uses_external_uris_and_passes_reimport(
    enabled_addon: str, build_crate: Any, reset_scene: Any, tmp_path: Path
) -> None:
    build_crate()
    variants_core = importlib.import_module(f"{enabled_addon}.variants_core")
    contract_core = importlib.import_module(f"{enabled_addon}.contract_core")

    variants_core.generate_variants("Crate", "Props", "standard_prop", str(tmp_path))
    pre_report = contract_core.validate_asset("Crate", "standard_prop")
    root = tmp_path / "Props" / "Crate"
    for variant in ("Desktop", "Mobile"):
        folder = root / variant
        uris = _assert_external_uris(folder, folder / "Crate.glb")
        assert uris == [
            "T_Crate_Body_BC.png",
            "T_Crate_Body_N.png",
            "T_Crate_Body_ORM.png",
        ]
        reset_scene()
        report = contract_core.reimport_check(folder, pre_report)
        assert not [
            f
            for f in report["findings"]
            if f["rule"] in ("reimport.texture_missing", "reimport.orm_missing")
        ], report["findings"]
        assert report["passed"] is True, report["findings"]
        loaded_images = {
            node.image.name
            for mat in bpy.data.materials
            if mat.node_tree is not None
            for node in mat.node_tree.nodes
            if node.type == "TEX_IMAGE" and node.image is not None
        }
        assert {"T_Crate_Body_BC", "T_Crate_Body_N", "T_Crate_Body_ORM"} <= loaded_images


def test_rigged_export_uses_external_uris_and_passes_reimport(
    enabled_addon: str, tmp_path: Path
) -> None:
    from .rig_fixtures import add_baked_hero_material, build_hero
    from .rig_fixtures import reset_scene as reset_rig_scene

    reset_rig_scene()
    rig_core = importlib.import_module(f"{enabled_addon}.rig_core")
    variants_core = importlib.import_module(f"{enabled_addon}.variants_core")
    contract_core = importlib.import_module(f"{enabled_addon}.contract_core")

    assert rig_core.rig_humanoid("Hero", "humanoid", build_hero())["status"] == "ok"
    add_baked_hero_material()
    try:
        variants_core.generate_variants("Hero", "Characters", "character", str(tmp_path))
        pre_report = contract_core.validate_asset("Hero", "character")
        root = tmp_path / "Characters" / "Hero"
        for variant in ("Desktop", "Mobile"):
            folder = root / variant
            uris = _assert_external_uris(folder, folder / "Hero.glb")
            assert uris == [
                "T_Hero_Body_BC.png",
                "T_Hero_Body_N.png",
                "T_Hero_Body_ORM.png",
            ]
            reset_rig_scene()
            report = contract_core.reimport_check(folder, pre_report)
            assert not [
                f
                for f in report["findings"]
                if f["rule"] in ("reimport.texture_missing", "reimport.orm_missing")
            ], report["findings"]
            loaded_files = {
                Path(bpy.path.abspath(node.image.filepath)).name
                for mat in bpy.data.materials
                if mat.node_tree is not None
                for node in mat.node_tree.nodes
                if node.type == "TEX_IMAGE" and node.image is not None
            }
            assert {
                "T_Hero_Body_BC.png",
                "T_Hero_Body_N.png",
                "T_Hero_Body_ORM.png",
            } <= loaded_files
    finally:
        reset_rig_scene()
