"""pytest-bdd bindings for gltf_occlusion.feature (#388).

Pure-Python contracts in ``utils/materials.py``, ``variants_core/glb_images.py``, and
``nmg_game_dev.godot.textures`` execute directly under CPython. Live Blender wiring/export
proofs live in ``tests/blender/test_gltf_occlusion.py``.
"""

from __future__ import annotations

import importlib.util
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.godot.textures import verify_mesh_textures
from nmg_game_dev.pipeline.errors import PipelineError

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ADDON = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon"
_FEATURE = "gltf_occlusion.feature"


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


materials = _load("nmg_bdd_materials", _ADDON / "utils" / "materials.py")
glb_images = _load("nmg_bdd_glb_images", _ADDON / "variants_core" / "glb_images.py")


def _write_glb(path: Path, doc: dict[str, Any]) -> Path:
    json_bytes = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    pad = (-len(json_bytes)) % 4
    json_bytes += b" " * pad
    total = 12 + 8 + len(json_bytes)
    payload = struct.pack("<4sII", b"glTF", 2, total)
    payload += struct.pack("<I4s", len(json_bytes), b"JSON") + json_bytes
    path.write_bytes(payload)
    return path


@pytest.fixture()
def ctx() -> dict[str, Any]:
    return {}


@scenario(_FEATURE, "Only the glTF Material Output group node is permitted as a GROUP node")
def test_ac1_ac2_group_predicate() -> None:
    pass


@given("a glTF Material Output group node and a custom shader group node")
def _group_given(ctx: dict[str, Any]) -> None:
    ctx["gltf_node"] = SimpleNamespace(
        type="GROUP", node_tree=SimpleNamespace(name=materials.GLTF_OUTPUT_GROUP_NAME)
    )
    ctx["custom_node"] = SimpleNamespace(
        type="GROUP", node_tree=SimpleNamespace(name="CustomShader")
    )
    ctx["other_node"] = SimpleNamespace(
        type="BSDF_PRINCIPLED", node_tree=SimpleNamespace(name=materials.GLTF_OUTPUT_GROUP_NAME)
    )


@when("is_gltf_output_group evaluates both nodes")
def _group_when(ctx: dict[str, Any]) -> None:
    ctx["gltf_ok"] = materials.is_gltf_output_group(ctx["gltf_node"])
    ctx["custom_ok"] = materials.is_gltf_output_group(ctx["custom_node"])
    ctx["other_ok"] = materials.is_gltf_output_group(ctx["other_node"])


@then("only the glTF Material Output group node is accepted")
def _group_then(ctx: dict[str, Any]) -> None:
    assert ctx["gltf_ok"] is True
    assert ctx["custom_ok"] is False
    assert ctx["other_ok"] is False
    socket_names = [name for name, _default in materials._GLTF_OUTPUT_SOCKETS]
    assert socket_names == [
        "Occlusion",
        "Thickness",
        "Dispersion",
        "Iridescence Factor",
        "Iridescence Thickness Minimum",
    ]


@scenario(
    _FEATURE,
    "GLB occlusion check accepts shared ORM index and flags missing or mismatched refs",
)
def test_ac3_glb_occlusion_defects(tmp_path: Path) -> None:
    del tmp_path


@given("a GLB whose occlusionTexture shares the ORM metallicRoughnessTexture index")
def _glb_shared(ctx: dict[str, Any], tmp_path: Path) -> None:
    doc = {
        "asset": {"version": "2.0"},
        "images": [{"name": "T_Crate_Body_ORM", "uri": "T_Crate_Body_ORM.png"}],
        "textures": [{"source": 0}],
        "materials": [
            {
                "name": "M_Crate_Body",
                "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": 0}},
                "occlusionTexture": {"index": 0},
            }
        ],
    }
    ctx["shared_glb"] = _write_glb(tmp_path / "shared.glb", doc)


@given("a GLB whose material omits occlusionTexture")
def _glb_missing(ctx: dict[str, Any], tmp_path: Path) -> None:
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
    ctx["missing_glb"] = _write_glb(tmp_path / "missing.glb", doc)


@given("a GLB whose occlusionTexture points to a different image source")
def _glb_mismatch(ctx: dict[str, Any], tmp_path: Path) -> None:
    doc = {
        "asset": {"version": "2.0"},
        "images": [
            {"name": "T_Crate_Body_ORM", "uri": "T_Crate_Body_ORM.png"},
            {"name": "T_Crate_Body_BC", "uri": "T_Crate_Body_BC.png"},
        ],
        "textures": [{"source": 0}, {"source": 1}],
        "materials": [
            {
                "name": "M_Crate_Body",
                "pbrMetallicRoughness": {"metallicRoughnessTexture": {"index": 0}},
                "occlusionTexture": {"index": 1},
            }
        ],
    }
    ctx["mismatch_glb"] = _write_glb(tmp_path / "mismatch.glb", doc)


@when("occlusion_defects validates each GLB")
def _glb_when(ctx: dict[str, Any]) -> None:
    ctx["shared_defects"] = glb_images.occlusion_defects(ctx["shared_glb"])
    ctx["missing_defects"] = glb_images.occlusion_defects(ctx["missing_glb"])
    ctx["mismatch_defects"] = glb_images.occlusion_defects(ctx["mismatch_glb"])


@then("the shared GLB has zero defects while missing and mismatched GLBs report defects")
def _glb_then(ctx: dict[str, Any]) -> None:
    assert ctx["shared_defects"] == []
    assert any("missing occlusionTexture" in d for d in ctx["missing_defects"])
    assert any("occlusionTexture source" in d for d in ctx["mismatch_defects"])


@scenario(
    _FEATURE,
    "Godot texture verification requires ao_enabled true when an occlusionTexture is expected",
)
def test_ac3_godot_ao_enabled_gate(tmp_path: Path) -> None:
    del tmp_path


@given("a GLB expecting an ao texture bound to the sibling ORM PNG")
def _godot_given(ctx: dict[str, Any], tmp_path: Path) -> None:
    project = tmp_path / "game"
    folder = project / "assets" / "Props" / "Crate" / "Desktop"
    folder.mkdir(parents=True)
    ctx["project"] = project
    ctx["folder"] = folder
    ctx["expected"] = {"M_Crate_Body": {"ao": "T_Crate_Body_ORM.png"}}
    ctx["orm_res"] = "res://assets/Props/Crate/Desktop/T_Crate_Body_ORM.png"


@when("verify_mesh_textures checks a probed material with ao_enabled false and then true")
def _godot_when(ctx: dict[str, Any]) -> None:
    bad = {
        "SM_Crate": [
            {
                "name": "M_Crate_Body",
                "ao_enabled": False,
                "textures": {"ao": ctx["orm_res"]},
            }
        ]
    }
    good = {
        "SM_Crate": [
            {
                "name": "M_Crate_Body",
                "ao_enabled": True,
                "textures": {"ao": ctx["orm_res"]},
            }
        ]
    }
    with pytest.raises(PipelineError) as exc_info:
        verify_mesh_textures("Desktop", ctx["folder"], ctx["expected"], bad, ctx["project"])
    ctx["error"] = exc_info.value
    ctx["verified"] = verify_mesh_textures(
        "Desktop", ctx["folder"], ctx["expected"], good, ctx["project"]
    )


@then("ao_enabled false fails with import_godot.mismatch and ao_enabled true passes")
def _godot_then(ctx: dict[str, Any]) -> None:
    assert ctx["error"].code == "import_godot.mismatch"
    assert "ao_enabled=false" in ctx["error"].message
    assert ctx["verified"]["SM_Crate"][0]["ao_enabled"] is True
