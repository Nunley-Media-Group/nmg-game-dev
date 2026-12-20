"""Unit tests for single-import external-URI GLB textures (#332)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.godot.import_asset import import_variants
from nmg_game_dev.godot.project import parse_config, read_glb_json
from nmg_game_dev.godot.textures import (
    EXTERNAL_TEXTURES_VERSION,
    expected_glb_textures,
    refresh_texture_imports,
)
from nmg_game_dev.pipeline.errors import PipelineError
from nmg_game_dev.pipeline.request import FinalizeRequest
from nmg_game_dev.pipeline.steps import (
    _COLLISION_VERSION,
    _EXTERNAL_TEXTURES_VERSION,
    _STEP_VERSION,
    _TEXTURE_SETTINGS_VERSION,
    settings_hash,
)
from tests.finalize_fakes import FinalizeGodot

_GLB_IMAGES_PATH = (
    Path(__file__).resolve().parents[3]
    / "plugins"
    / "nmg-game-dev-blender-addon"
    / "variants_core"
    / "glb_images.py"
)


def _load_glb_images_module() -> Any:
    spec = importlib.util.spec_from_file_location("nmg_addon_glb_images", _GLB_IMAGES_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _png_bytes(rgb: tuple[int, int, int]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        crc = zlib.crc32(body) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + body + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(rgb) * 2 for _ in range(2))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _pad(data: bytes, fill: bytes = b"\x00") -> bytes:
    return data + fill * (-len(data) % 4)


def _make_crate_glb(
    *,
    external: bool,
    bc: bytes,
    nrm: bytes,
    orm: bytes,
    extra_image_name: str | None = None,
) -> bytes:
    pos = struct.pack("<9f", -0.5, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0, 0.0)
    uv = struct.pack("<6f", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0)
    idx = struct.pack("<3H", 0, 1, 2)
    raw_views = [pos, uv, idx]
    views = []
    offset = 0
    for view in raw_views:
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(view)})
        offset += len(_pad(view))
    chunks = [_pad(view) for view in raw_views]
    images: list[dict[str, Any]] = []
    tex_entries = [
        ("T_Crate_Body_BC", bc),
        ("T_Crate_Body_N", nrm),
        ("T_Crate_Body_ORM", orm),
    ]
    for name, img in tex_entries:
        if external:
            images.append({"name": name, "uri": f"{name}.png"})
        else:
            views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(img)})
            chunks.append(_pad(img))
            offset += len(_pad(img))
            images.append({"name": name, "mimeType": "image/png", "bufferView": len(views) - 1})
    if extra_image_name is not None:
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(bc)})
        chunks.append(_pad(bc))
        offset += len(_pad(bc))
        images.append(
            {"name": extra_image_name, "mimeType": "image/png", "bufferView": len(views) - 1}
        )
    binary = b"".join(chunks)
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "Crate", "mesh": 0}],
        "meshes": [
            {
                "name": "Crate",
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                        "indices": 2,
                        "material": 0,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "M_Crate_Body",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicRoughnessTexture": {"index": 2},
                },
                "normalTexture": {"index": 1},
                "occlusionTexture": {"index": 2},
            }
        ],
        "textures": [{"source": 0}, {"source": 1}, {"source": 2}],
        "images": images,
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [-0.5, 0.0, 0.0],
                "max": [0.5, 1.0, 0.0],
            },
            {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
            {"bufferView": 2, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    json_chunk = _pad(json.dumps(doc).encode("utf-8"), b" ")
    total = 12 + 8 + len(json_chunk) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(json_chunk), b"JSON")
        + json_chunk
        + struct.pack("<I4s", len(binary), b"BIN\x00")
        + binary
    )


def _setup_crate(
    root: Path,
    *,
    external: bool = True,
    omit_texture: str | None = None,
) -> tuple[dict[str, Path], dict[str, bytes]]:
    bc = _png_bytes((200, 100, 50))
    nrm = _png_bytes((128, 128, 255))
    orm = _png_bytes((255, 180, 0))
    tex_map = {
        "T_Crate_Body_BC.png": bc,
        "T_Crate_Body_N.png": nrm,
        "T_Crate_Body_ORM.png": orm,
    }
    glb = _make_crate_glb(external=external, bc=bc, nrm=nrm, orm=orm)
    meshes = [
        {
            "name": "Crate",
            "tris": 1,
            "material_slots": 1,
            "bounds": {"min": [-0.5, 0.0, 0.0], "max": [0.5, 1.0, 0.0]},
        }
    ]
    folders: dict[str, Path] = {}
    for variant in ("Desktop", "Mobile"):
        folder = root / "assets" / "Props" / "Crate" / variant
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Crate.glb").write_bytes(glb)
        for filename, data in tex_map.items():
            if variant == "Mobile" and filename == omit_texture:
                continue
            (folder / filename).write_bytes(data)
        (folder / "nmg-asset.json").write_text(
            json.dumps(
                {
                    "class": "standard_prop",
                    "tris": 1,
                    "max_texture_px": 1024,
                    "materials": 1,
                    "meshes": meshes,
                }
            ),
            encoding="utf-8",
        )
        folders[variant] = folder
    return folders, tex_map


def test_externalize_glb_images_rewrites_uris_compacts_bin_and_is_idempotent(
    tmp_path: Path,
) -> None:
    glb_images = _load_glb_images_module()
    assert glb_images.EXTERNAL_TEXTURES_VERSION == EXTERNAL_TEXTURES_VERSION
    assert _EXTERNAL_TEXTURES_VERSION == EXTERNAL_TEXTURES_VERSION

    bc = _png_bytes((200, 100, 50))
    nrm = _png_bytes((128, 128, 255))
    orm = _png_bytes((255, 180, 0))
    (tmp_path / "T_Crate_Body_BC.png").write_bytes(bc)
    (tmp_path / "T_Crate_Body_N.png").write_bytes(nrm)
    (tmp_path / "T_Crate_Body_ORM.png").write_bytes(orm)

    glb = tmp_path / "Crate.glb"
    original = _make_crate_glb(
        external=False, bc=bc, nrm=nrm, orm=orm, extra_image_name="Unmatched"
    )
    glb.write_bytes(original)

    externalized = glb_images.externalize_glb_images(glb, tmp_path)
    assert externalized == [
        "T_Crate_Body_BC.png",
        "T_Crate_Body_N.png",
        "T_Crate_Body_ORM.png",
    ]
    assert glb.stat().st_size < len(original)
    doc = read_glb_json(glb)
    assert doc is not None
    assert doc["images"][0] == {"name": "T_Crate_Body_BC", "uri": "T_Crate_Body_BC.png"}
    assert doc["images"][1] == {"name": "T_Crate_Body_N", "uri": "T_Crate_Body_N.png"}
    assert doc["images"][2] == {"name": "T_Crate_Body_ORM", "uri": "T_Crate_Body_ORM.png"}
    # Image with no matching file beside the GLB stays embedded and keeps a valid bufferView index.
    assert "bufferView" in doc["images"][3]
    assert doc["images"][3]["bufferView"] < len(doc["bufferViews"])
    assert expected_glb_textures(glb) == {
        "M_Crate_Body": {
            "albedo": "T_Crate_Body_BC.png",
            "normal": "T_Crate_Body_N.png",
            "roughness": "T_Crate_Body_ORM.png",
            "metallic": "T_Crate_Body_ORM.png",
            "ao": "T_Crate_Body_ORM.png",
        }
    }
    assert glb_images.externalize_glb_images(glb, tmp_path) == []


def test_import_variants_verifies_textures_and_matches_material_variants(tmp_path: Path) -> None:
    folders, tex_map = _setup_crate(tmp_path, external=True)
    red_bc = _png_bytes((255, 0, 0))
    for folder in folders.values():
        (folder / "T_Crate_Body_BC_Red.png").write_bytes(red_bc)
    (tmp_path / "assets" / "Props" / "Crate" / "nmg-variants.json").write_text(
        json.dumps(
            {
                "material_variants": {
                    "desktop": [
                        {
                            "name": "Red",
                            "material": "M_Crate_Body",
                            "base_color": "T_Crate_Body_BC_Red.png",
                            "parameters": {},
                        }
                    ],
                    "mobile": [
                        {
                            "name": "Red",
                            "material": "M_Crate_Body",
                            "base_color": "T_Crate_Body_BC_Red.png",
                            "parameters": {},
                        }
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    sidecar = json.loads(
        (tmp_path / "assets" / "Props" / "Crate" / "nmg-variants.json").read_text(encoding="utf-8")
    )
    godot = FinalizeGodot(tmp_path)
    result = import_variants(godot, tmp_path, name="Crate", variant_dirs=folders, sidecar=sidecar)

    for variant in ("Desktop", "Mobile"):
        folder_res = f"res://assets/Props/Crate/{variant}"
        probed_tex = result[variant]["textures"]["Crate"][0]["textures"]
        assert probed_tex == {
            "albedo": f"{folder_res}/T_Crate_Body_BC.png",
            "normal": f"{folder_res}/T_Crate_Body_N.png",
            "roughness": f"{folder_res}/T_Crate_Body_ORM.png",
            "metallic": f"{folder_res}/T_Crate_Body_ORM.png",
            "ao": f"{folder_res}/T_Crate_Body_ORM.png",
        }
        assert result[variant]["removed_files"] == []
        tres = (folders[variant] / "M_Crate_Body_Red.tres").read_text(encoding="utf-8")
        assert f'path="{folder_res}/T_Crate_Body_N.png"' in tres
        assert f'path="{folder_res}/T_Crate_Body_ORM.png"' in tres
        for filename, expected_normal in (
            ("T_Crate_Body_BC.png", "0"),
            ("T_Crate_Body_N.png", "1"),
            ("T_Crate_Body_ORM.png", "0"),
            ("T_Crate_Body_BC_Red.png", "0"),
        ):
            parsed = parse_config((folders[variant] / f"{filename}.import").read_text("utf-8"))
            assert parsed[("params", "compress/mode")] == "2"
            assert parsed[("params", "compress/normal_map")] == expected_normal
            assert parsed[("params", "mipmaps/generate")] == "true"
        assert set(tex_map).issubset({p.name for p in folders[variant].iterdir()})

    # Refresh with no extracted copies is a clean no-op.
    assert refresh_texture_imports(tmp_path, export_root=tmp_path / "assets", runner=godot) == {
        "changed_textures": [],
        "project_updated": False,
        "imported": False,
    }


@pytest.mark.parametrize(
    "bad_path", ["", "res://assets/Props/Crate/Mobile/Crate_T_Crate_Body_N.png"]
)
def test_wrong_or_embedded_probe_texture_fails_with_mismatch(tmp_path: Path, bad_path: str) -> None:
    folders, _ = _setup_crate(tmp_path, external=True)

    def _tamper(mats: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated = [{**m, "textures": dict(m["textures"])} for m in mats]
        updated[0]["textures"]["normal"] = bad_path
        return updated

    godot = FinalizeGodot(tmp_path, material_edits={"Mobile": _tamper})
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)
    assert info.value.code == "import_godot.mismatch"
    for needle in ("Mobile", "Crate", "M_Crate_Body", "normal"):
        assert needle in info.value.message


@pytest.mark.parametrize(
    "missing",
    ["T_Crate_Body_BC.png", "T_Crate_Body_N.png", "T_Crate_Body_ORM.png"],
)
def test_missing_contract_texture_fails_before_any_project_change(
    tmp_path: Path, missing: str
) -> None:
    folders, _ = _setup_crate(tmp_path, external=True, omit_texture=missing)
    stale = folders["Desktop"] / "Crate_T_Crate_Body_BC.png"
    stale.write_bytes(b"stale")
    godot = FinalizeGodot(tmp_path)
    before_project = (tmp_path / "project.godot").read_text(encoding="utf-8")

    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)

    assert info.value.code == "import_godot.texture_missing"
    assert "Mobile" in info.value.message
    assert missing in info.value.message
    assert "export" in info.value.remediation.lower()
    assert stale.exists()
    assert (tmp_path / "project.godot").read_text(encoding="utf-8") == before_project
    assert godot.calls == []
    assert not list(folders["Desktop"].glob("*.import"))


def test_refinalize_removes_only_legacy_extracted_copies_and_second_run_removes_none(
    tmp_path: Path,
) -> None:
    folders, _ = _setup_crate(tmp_path, external=True)
    red_bytes = _png_bytes((255, 0, 0))
    photo_bytes = _png_bytes((10, 20, 30))
    for folder in folders.values():
        (folder / "T_Crate_Body_BC_Red.png").write_bytes(red_bytes)
        (folder / "M_Crate_Body_Red.tres").write_text("variant", encoding="utf-8")
        (folder / "Crate_Photo.png").write_bytes(photo_bytes)
        (folder / "HandMade.png").write_bytes(photo_bytes)
        for suffix in ("BC", "N", "ORM"):
            name = f"Crate_T_Crate_Body_{suffix}.png"
            (folder / name).write_bytes(b"old-copy")
            (folder / f"{name}.import").write_text('[remap]\nimporter="texture"\n', "utf-8")

    godot = FinalizeGodot(tmp_path)
    first = import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)

    for variant in ("Desktop", "Mobile"):
        folder = folders[variant]
        assert len(first[variant]["removed_files"]) == 6
        for suffix in ("BC", "N", "ORM"):
            assert not (folder / f"Crate_T_Crate_Body_{suffix}.png").exists()
            assert not (folder / f"Crate_T_Crate_Body_{suffix}.png.import").exists()
        assert (folder / "T_Crate_Body_BC.png").exists()
        assert (folder / "T_Crate_Body_BC_Red.png").read_bytes() == red_bytes
        assert (folder / "M_Crate_Body_Red.tres").read_text("utf-8") == "variant"
        assert (folder / "nmg-asset.json").exists()
        assert (folder / "Crate_Photo.png").read_bytes() == photo_bytes
        assert (folder / "HandMade.png").read_bytes() == photo_bytes

    snapshot = {v: sorted(p.name for p in f.iterdir()) for v, f in folders.items()}
    second = import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)
    for variant in ("Desktop", "Mobile"):
        assert second[variant]["removed_files"] == []
        assert sorted(p.name for p in folders[variant].iterdir()) == snapshot[variant]


def test_settings_hash_invalidates_pre_external_textures_entries(tmp_path: Path) -> None:
    blend = tmp_path / "crate.blend"
    blend.write_bytes(b"x")
    request = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "game" / "assets",
        blend=blend,
    )
    pre_332_import = {
        "step": "import_godot",
        "version": _STEP_VERSION,
        "collection": request.collection,
        "category": request.category,
        "asset_class": request.asset_class,
        "export_root": str(request.export_root),
        "collision_version": _COLLISION_VERSION,
        "texture_settings_version": _TEXTURE_SETTINGS_VERSION,
    }
    pre_import_key = hashlib.sha256(json.dumps(pre_332_import, sort_keys=True).encode()).hexdigest()
    assert settings_hash("import_godot", request, "budgets") != pre_import_key

    pre_332_export = {
        "step": "export",
        "version": _STEP_VERSION,
        "collection": request.collection,
        "category": request.category,
        "asset_class": request.asset_class,
        "export_root": str(request.export_root),
    }
    pre_export_key = hashlib.sha256(json.dumps(pre_332_export, sort_keys=True).encode()).hexdigest()
    assert settings_hash("export", request, "budgets") != pre_export_key
