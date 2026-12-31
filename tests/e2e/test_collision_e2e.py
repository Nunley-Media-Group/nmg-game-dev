"""Real headless Godot collision probe tests (#314).

Exercises ``import_variants`` against the real ``Crate.glb`` fixture and a real ``godot --headless``
binary for ``environment_piece``, ``standard_prop``, ``character``, and a stale ``.glb.import``
missing collision. Fails when no Godot 4 binary is installed (matching ``test_finalize_e2e.py``).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.godot.binary import resolve_godot
from nmg_game_dev.godot.collision import collision_rule_for, verify_collision
from nmg_game_dev.godot.import_asset import PROBE, import_variants
from nmg_game_dev.godot.project import res_path
from nmg_game_dev.godot.runner import SubprocessGodotRunner, import_project, run_probe
from nmg_game_dev.pipeline.errors import PipelineError

_FIXTURE_GLB = Path(__file__).resolve().parents[1] / "godot" / "fixture" / "Crate.glb"
_CRATE_MESHES = [
    {
        "name": "Crate",
        "tris": 12,
        "material_slots": 1,
        "bounds": {"min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]},
    }
]


def _runner() -> SubprocessGodotRunner:
    return SubprocessGodotRunner(resolve_godot())


def _stage_project(root: Path, asset_class: str) -> dict[str, Path]:
    (root / "project.godot").write_text(
        'config_version=5\n\n[application]\n\nconfig/name="CollisionTest"\n',
        encoding="utf-8",
    )
    folders: dict[str, Path] = {}
    for variant in ("Desktop", "Mobile"):
        folder = root / "assets" / "Props" / "Crate" / variant
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_FIXTURE_GLB, folder / "Crate.glb")
        sidecar: dict[str, Any] = {
            "class": asset_class,
            "tris": 12,
            "max_texture_px": 1024,
            "materials": 1,
            "meshes": _CRATE_MESHES,
        }
        (folder / "nmg-asset.json").write_text(json.dumps(sidecar), encoding="utf-8")
        folders[variant] = folder
    return folders


@pytest.mark.parametrize(
    ("asset_class", "expected_shape", "expected_count"),
    [
        ("environment_piece", "ConcavePolygonShape3D", 1),
        ("standard_prop", "ConvexPolygonShape3D", 1),
        ("character", None, 0),
    ],
)
def test_real_godot_imports_expected_collision_per_class(
    tmp_path: Path,
    asset_class: str,
    expected_shape: str | None,
    expected_count: int,
) -> None:
    runner = _runner()
    folders = _stage_project(tmp_path, asset_class)
    result = import_variants(
        runner,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        asset_class=asset_class,
    )
    for variant in ("Desktop", "Mobile"):
        assert result[variant]["collision"] == {
            "shape_type": expected_shape,
            "count": expected_count,
        }
        assert len(result[variant]["meshes"]) == 1
        assert result[variant]["meshes"][0]["name"] == "Crate"
        assert result[variant]["meshes"][0]["tris"] == 12


def test_real_godot_stale_import_without_collision_fails_verification(tmp_path: Path) -> None:
    runner = _runner()
    folders = _stage_project(tmp_path, "environment_piece")
    mobile_glb = folders["Mobile"] / "Crate.glb"
    (folders["Mobile"] / "Crate.glb.import").write_text(
        '[remap]\n\nimporter="scene"\n\n[params]\n\n_subresources={}\n',
        encoding="utf-8",
    )
    import_project(runner, tmp_path)
    probe = run_probe(
        runner,
        tmp_path,
        PROBE,
        {"glb": res_path(tmp_path, mobile_glb)},
        error_code="import_godot.import_failed",
    )
    with pytest.raises(PipelineError) as info:
        verify_collision(
            "Mobile",
            _CRATE_MESHES,
            probe["collision"],
            collision_rule_for("environment_piece"),
        )
    assert info.value.code == "import_godot.collision_mismatch"
    assert "Mobile" in info.value.message
    assert "Crate" in info.value.message
    assert "ConcavePolygonShape3D" in info.value.message
    assert "none" in info.value.message
    assert "force" in info.value.remediation


@pytest.mark.parametrize(
    ("asset_class", "override", "expected_shape", "expected_count"),
    [
        ("hero_prop", "none", None, 0),
        ("environment_piece", "none", None, 0),
        ("environment_piece", "convex", "ConvexPolygonShape3D", 1),
        ("standard_prop", "trimesh", "ConcavePolygonShape3D", 1),
    ],
)
def test_real_godot_honors_per_asset_collision_override(
    tmp_path: Path,
    asset_class: str,
    override: str,
    expected_shape: str | None,
    expected_count: int,
) -> None:
    runner = _runner()
    folders = _stage_project(tmp_path, asset_class)
    if override == "none":
        for variant in ("Desktop", "Mobile"):
            (folders[variant] / "Crate.glb.import").write_text(
                '[remap]\n\nimporter="scene"\n\n[params]\n\n'
                "_subresources={\n"
                '  "nodes": {\n'
                '    "PATH:Crate": {\n'
                '      "generate/physics": true,\n'
                '      "physics/body_type": 0,\n'
                '      "physics/shape_type": 2\n'
                "    }\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
    result = import_variants(
        runner,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        asset_class=asset_class,
        collision_override=override,
    )
    for variant in ("Desktop", "Mobile"):
        assert result[variant]["collision"] == {
            "shape_type": expected_shape,
            "count": expected_count,
        }
        if override == "none":
            imp = (folders[variant] / "Crate.glb.import").read_text(encoding="utf-8")
            assert "generate/physics" not in imp
            assert "physics/" not in imp
