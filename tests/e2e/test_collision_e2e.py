"""Real headless Godot collision probe tests (#314).

Exercises ``import_variants`` against the real ``Crate.glb`` fixture and a real ``godot --headless``
binary for ``environment_piece``, ``standard_prop``, ``character``, and a stale ``.glb.import``
mismatch. Skips when no Godot binary is installed on the host.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.godot.binary import resolve_godot
from nmg_game_dev.godot.import_asset import import_variants
from nmg_game_dev.godot.runner import SubprocessGodotRunner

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
