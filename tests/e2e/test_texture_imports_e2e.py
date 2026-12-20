"""Real headless Godot texture import test (#329, #332).

Verifies against real headless Godot that:
1. An external-URI ``Crate.glb`` imported by ``import_variants`` produces ZERO extracted copies,
   binds every material texture directly to ``res://.../T_Crate_Body_{BC,N,ORM}.png``, removes any
   legacy extracted copies left behind by an earlier version, and applies #329's VRAM settings
   (``vram_texture: true``, ``imported_formats: ["s3tc_bptc", "etc2_astc"]``, ``compress/mode=2``,
   ``mipmaps/generate=true``, and ``compress/normal_map=1`` on ``N``).
2. ``refresh_texture_imports`` still compresses legacy extracted copies in an asset that has not
   yet been re-finalized (without deleting files).
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any

from nmg_game_dev.godot.binary import resolve_godot
from nmg_game_dev.godot.import_asset import import_variants
from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.godot.runner import SubprocessGodotRunner
from nmg_game_dev.godot.textures import refresh_texture_imports


def _png_1x1(rgba: tuple[int, int, int, int]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    pixels = zlib.compress(b"\x00" + bytes(rgba), 9)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")
    )


def _pad(data: bytes, fill: bytes = b"\x00") -> bytes:
    return data + fill * (-len(data) % 4)


def _textured_crate_glb(bc: bytes, nrm: bytes, orm: bytes, *, external: bool) -> bytes:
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
    for name, img in (
        ("T_Crate_Body_BC", bc),
        ("T_Crate_Body_N", nrm),
        ("T_Crate_Body_ORM", orm),
    ):
        if external:
            images.append({"name": name, "uri": f"{name}.png"})
        else:
            views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(img)})
            chunks.append(_pad(img))
            offset += len(_pad(img))
            images.append({"name": name, "mimeType": "image/png", "bufferView": len(views) - 1})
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


def test_real_godot_single_texture_import_and_legacy_refresh(tmp_path: Path) -> None:
    (tmp_path / "project.godot").write_text(
        'config_version=5\n\n[application]\n\nconfig/name="TexTest"\n', encoding="utf-8"
    )
    bc = _png_1x1((200, 100, 50, 255))
    nrm = _png_1x1((128, 128, 255, 255))
    orm = _png_1x1((255, 180, 0, 255))
    glb = _textured_crate_glb(bc, nrm, orm, external=True)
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
        folder = tmp_path / "assets" / "Props" / "Crate" / variant
        folder.mkdir(parents=True)
        (folder / "Crate.glb").write_bytes(glb)
        (folder / "T_Crate_Body_BC.png").write_bytes(bc)
        (folder / "T_Crate_Body_N.png").write_bytes(nrm)
        (folder / "T_Crate_Body_ORM.png").write_bytes(orm)
        # Seed legacy extracted copies to verify cleanup on real Godot import too.
        (folder / "Crate_T_Crate_Body_BC.png").write_bytes(bc)
        (folder / "Crate_T_Crate_Body_BC.png.import").write_text(
            '[remap]\nimporter="texture"\n', encoding="utf-8"
        )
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

    godot = SubprocessGodotRunner(resolve_godot())
    result = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        asset_class="standard_prop",
    )

    for variant, folder in folders.items():
        assert len(result[variant]["removed_files"]) == 2
        assert not [p for p in folder.iterdir() if p.name.startswith("Crate_T_")]
        folder_res = f"res://assets/Props/Crate/{variant}"
        probed_tex = result[variant]["textures"]["Crate"][0]["textures"]
        assert probed_tex["albedo"] == f"{folder_res}/T_Crate_Body_BC.png"
        assert probed_tex["normal"] == f"{folder_res}/T_Crate_Body_N.png"
        assert probed_tex["roughness"] == f"{folder_res}/T_Crate_Body_ORM.png"
        assert probed_tex["metallic"] == f"{folder_res}/T_Crate_Body_ORM.png"
        assert probed_tex["ao"] == f"{folder_res}/T_Crate_Body_ORM.png"
        for name, expected_normal in (
            ("T_Crate_Body_BC.png", "0"),
            ("T_Crate_Body_N.png", "1"),
            ("T_Crate_Body_ORM.png", "0"),
        ):
            text = (folder / f"{name}.import").read_text(encoding="utf-8")
            parsed = parse_config(text)
            assert parsed[("params", "compress/mode")] == "2", name
            assert parsed[("params", "compress/high_quality")] == "false", name
            assert parsed[("params", "compress/normal_map")] == expected_normal, name
            assert parsed[("params", "mipmaps/generate")] == "true", name
            assert '"vram_texture": true' in text, name
            assert '"s3tc_bptc"' in text and '"etc2_astc"' in text, name

    # Legacy refresh (not re-finalized) still compresses extracted copies without deleting them.
    legacy = tmp_path / "assets" / "Props" / "Legacy"
    (legacy / "nmg-variants.json").parent.mkdir(parents=True, exist_ok=True)
    (legacy / "nmg-variants.json").write_text("{}", encoding="utf-8")
    legacy_desk = legacy / "Desktop"
    legacy_desk.mkdir()
    (legacy_desk / "Legacy.glb").write_bytes(_textured_crate_glb(bc, nrm, orm, external=False))
    (legacy_desk / "T_Crate_Body_BC.png").write_bytes(bc)
    (legacy_desk / "T_Crate_Body_N.png").write_bytes(nrm)
    (legacy_desk / "T_Crate_Body_ORM.png").write_bytes(orm)
    refresh_texture_imports(
        tmp_path,
        assets=[{"category": "Props", "collection": "Legacy"}],
        export_root=tmp_path / "assets",
        runner=godot,
    )
    assert (legacy_desk / "Legacy_T_Crate_Body_BC.png.import").is_file()
    parsed_legacy = parse_config(
        (legacy_desk / "Legacy_T_Crate_Body_N.png.import").read_text(encoding="utf-8")
    )
    assert parsed_legacy[("params", "compress/mode")] == "2"
    assert parsed_legacy[("params", "compress/normal_map")] == "1"
