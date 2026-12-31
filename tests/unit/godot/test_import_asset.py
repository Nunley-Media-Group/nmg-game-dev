"""Unit tests for ``godot.import_asset`` (#249 FR1, AC1, AC2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.godot.import_asset import compare_meshes, import_variants
from nmg_game_dev.pipeline.errors import PipelineError
from tests.finalize_fakes import FinalizeGodot, asset_meshes


def _variants(
    root: Path,
    *,
    meshes: bool = True,
    glb: bool = True,
    asset_class: str | None = "standard_prop",
) -> dict[str, Path]:
    folders = {}
    for variant in ("Desktop", "Mobile"):
        folder = root / "assets" / "Props" / "Crate" / variant
        folder.mkdir(parents=True)
        if glb:
            (folder / "Crate.glb").write_bytes(b"glb")
        sidecar: dict[str, Any] = {}
        if asset_class is not None:
            sidecar["class"] = asset_class
        if meshes:
            sidecar["meshes"] = asset_meshes("Crate", variant)
        (folder / "nmg-asset.json").write_text(json.dumps(sidecar), encoding="utf-8")
        folders[variant] = folder
    return folders


def test_import_runs_once_and_probes_each_variant(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path)

    result = import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)

    assert godot.calls[0] == ["--import"]
    assert [params["glb"] for params in godot.params] == [
        "res://assets/Props/Crate/Desktop/Crate.glb",
        "res://assets/Props/Crate/Mobile/Crate.glb",
    ]
    assert result["Mobile"]["resource_path"] == "res://assets/Props/Crate/Mobile/Crate.glb"
    assert result["Desktop"]["material_variants"] == []
    assert result["Desktop"]["collision"] == {"shape_type": "ConvexPolygonShape3D", "count": 1}
    assert result["Mobile"]["collision"] == {"shape_type": "ConvexPolygonShape3D", "count": 1}
    for variant in ("Desktop", "Mobile"):
        imp = (folders[variant] / "Crate.glb.import").read_text(encoding="utf-8")
        assert '"physics/shape_type": 1' in imp


def test_a_missing_glb_fails_before_godot_runs(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=_variants(tmp_path, glb=False))
    assert info.value.code == "import_godot.mismatch"
    assert godot.calls == []


def test_a_sidecar_without_meshes_fails_before_godot_runs(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    with pytest.raises(PipelineError) as info:
        import_variants(
            godot, tmp_path, name="Crate", variant_dirs=_variants(tmp_path, meshes=False)
        )
    assert info.value.code == "import_godot.mismatch"
    assert "lists no meshes" in info.value.message
    assert godot.calls == []


def test_a_probe_without_a_meshes_list_is_import_failed(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path, responses={"probe_asset.gd": {"other": 1}})
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=_variants(tmp_path))
    assert info.value.code == "import_godot.import_failed"


def test_a_probe_without_a_collision_list_is_import_failed(tmp_path: Path) -> None:
    godot = FinalizeGodot(
        tmp_path, responses={"probe_asset.gd": {"meshes": asset_meshes("Crate", "Desktop")}}
    )
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=_variants(tmp_path))
    assert info.value.code == "import_godot.import_failed"
    assert "collision" in info.value.message


def test_environment_piece_writes_trimesh_and_character_writes_none(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path, asset_class="environment_piece")
    env_result = import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)
    for variant in ("Desktop", "Mobile"):
        assert env_result[variant]["collision"] == {
            "shape_type": "ConcavePolygonShape3D",
            "count": 1,
        }
        assert '"physics/shape_type": 2' in (folders[variant] / "Crate.glb.import").read_text(
            encoding="utf-8"
        )

    char_root = tmp_path / "char"
    char_godot = FinalizeGodot(char_root)
    char_folders = _variants(char_root, asset_class="character")
    char_result = import_variants(char_godot, char_root, name="Crate", variant_dirs=char_folders)
    for variant in ("Desktop", "Mobile"):
        assert char_result[variant]["collision"] == {"shape_type": None, "count": 0}
        assert not (char_folders[variant] / "Crate.glb.import").exists()


def test_missing_collision_in_probe_fails_with_collision_mismatch(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path, collision_edits={"Mobile": lambda _entries: []})
    folders = _variants(tmp_path, asset_class="environment_piece")
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)
    assert info.value.code == "import_godot.collision_mismatch"
    assert "Mobile" in info.value.message
    assert "Crate" in info.value.message
    assert "ConcavePolygonShape3D" in info.value.message
    assert "none" in info.value.message
    assert "import_godot" in info.value.remediation
    assert "force" in info.value.remediation


def test_asset_class_falls_back_to_variants_sidecar(tmp_path: Path) -> None:
    godot = FinalizeGodot(
        tmp_path,
        collision_edits={
            "Desktop": lambda _entries: [
                {
                    "mesh": "Crate",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConcavePolygonShape3D",
                }
            ],
            "Mobile": lambda _entries: [
                {
                    "mesh": "Crate",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConcavePolygonShape3D",
                }
            ],
        },
    )
    folders = _variants(tmp_path, asset_class=None)
    result = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        sidecar={"class": "environment_piece"},
    )
    for variant in ("Desktop", "Mobile"):
        assert result[variant]["collision"] == {
            "shape_type": "ConcavePolygonShape3D",
            "count": 1,
        }
        assert '"physics/shape_type": 2' in (folders[variant] / "Crate.glb.import").read_text(
            encoding="utf-8"
        )


def test_missing_asset_class_in_all_sources_fails_before_godot_runs(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path, asset_class=None)
    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders, sidecar={})
    assert info.value.code == "import_godot.mismatch"
    assert "asset class" in info.value.message
    assert info.value.remediation
    assert godot.calls == []


_RED: dict[str, Any] = {
    "name": "Red",
    "material": "M_Crate_Body",
    "base_color": None,
    "parameters": {},
}


def test_a_broken_mobile_variant_changes_no_desktop_material(tmp_path: Path) -> None:
    """Review F20: both variants are checked before any .tres is written or removed."""
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path)
    (folders["Mobile"] / "Crate.glb").unlink()
    old = folders["Desktop"] / "M_Crate_Body_Blue.tres"
    old.write_text("written by an earlier run", encoding="utf-8")
    (folders["Desktop"] / ".nmg-material-variants.json").write_text('["M_Crate_Body_Blue.tres"]')
    sidecar = {"material_variants": {"desktop": [_RED], "mobile": [_RED]}}

    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders, sidecar=sidecar)

    assert info.value.code == "import_godot.mismatch"
    assert not (folders["Desktop"] / "M_Crate_Body_Red.tres").exists()
    assert old.read_text(encoding="utf-8") == "written by an earlier run"
    assert godot.calls == []


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "Red"},
        {"material": "M_Crate_Body"},
        {"name": 3, "material": "M_Crate_Body"},
        {**_RED, "parameters": {"Tint": ["red", 0, 0]}},
        {**_RED, "parameters": {"Tint": [1, 0]}},
        {**_RED, "parameters": "Tint"},
        {**_RED, "base_color": 7},
    ],
)
def test_a_malformed_material_variant_is_a_coded_mismatch(
    tmp_path: Path, entry: dict[str, Any]
) -> None:
    """Review F21: no bare KeyError or ValueError; nothing is written."""
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path)
    sidecar = {"material_variants": {"desktop": [entry], "mobile": []}}

    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders, sidecar=sidecar)

    assert info.value.code == "import_godot.mismatch"
    assert "malformed" in info.value.message
    assert info.value.remediation
    assert not list(folders["Desktop"].glob("*.tres"))
    assert godot.calls == []


def _mesh(**changes: Any) -> dict[str, Any]:
    mesh: dict[str, Any] = {
        "name": "Crate",
        "tris": 12,
        "material_slots": 1,
        "bounds": {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]},
    }
    mesh.update(changes)
    return mesh


@pytest.mark.parametrize(
    ("measured", "fragment"),
    [
        ([], "Crate name"),
        ([_mesh(), _mesh(name="Extra")], "Extra name"),
        ([_mesh(tris=10)], "Crate tris: expected 12, imported 10"),
        ([_mesh(material_slots=2)], "Crate material_slots"),
        (
            [_mesh(bounds={"min": [0.0, -0.002, 0.0], "max": [1.0, 1.0, 1.0]})],
            "Crate bounds.min",
        ),
    ],
)
def test_compare_meshes_names_the_mesh_and_field(
    measured: list[dict[str, Any]], fragment: str
) -> None:
    with pytest.raises(PipelineError) as info:
        compare_meshes("Desktop", [_mesh()], measured)
    assert info.value.code == "import_godot.mismatch"
    assert fragment in info.value.message
    assert info.value.remediation


def test_compare_meshes_allows_a_millimetre() -> None:
    near = _mesh(bounds={"min": [0.0009, 0.0, 0.0], "max": [1.0, 0.9991, 1.0]})
    compare_meshes("Desktop", [_mesh()], [near])


def test_blender_names_match_the_node_names_godot_gives_them() -> None:
    """Review F34: Godot replaces . : @ / " % in node names; the sidecar keeps Blender names."""
    expected = [_mesh(name="Crate.001"), _mesh(name='Lid:"a"@b/c%')]
    measured = [_mesh(name="Crate_001"), _mesh(name="Lid__a__b_c_")]
    compare_meshes("Desktop", expected, measured)
    with pytest.raises(PipelineError):
        compare_meshes("Desktop", [_mesh(name="Crate.001")], [_mesh(name="Crate_002")])


def test_import_variants_honors_collision_override_precedence(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path, asset_class="hero_prop")
    budgets = tmp_path / "nmg-budgets.json"
    budgets.write_text(
        json.dumps({"assets": {"Props/Crate": {"collision": "none"}}}),
        encoding="utf-8",
    )
    # 1. Budget map wins over class default
    from_budget = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        budgets_path=budgets,
    )
    assert from_budget["Desktop"]["collision"] == {"shape_type": None, "count": 0}

    # 2. Variant nmg-asset.json wins over budget map
    for variant in ("Desktop", "Mobile"):
        path = folders[variant] / "nmg-asset.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["collision"] = "trimesh"
        path.write_text(json.dumps(doc), encoding="utf-8")
    from_asset = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        budgets_path=budgets,
    )
    assert from_asset["Desktop"]["collision"] == {
        "shape_type": "ConcavePolygonShape3D",
        "count": 1,
    }

    # 3. nmg-variants.json wins over nmg-asset.json
    from_variants = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        sidecar={"class": "hero_prop", "collision": "convex"},
        budgets_path=budgets,
    )
    assert from_variants["Desktop"]["collision"] == {
        "shape_type": "ConvexPolygonShape3D",
        "count": 1,
    }

    # 4. Explicit collision_override wins over everything
    from_explicit = import_variants(
        godot,
        tmp_path,
        name="Crate",
        variant_dirs=folders,
        sidecar={"class": "hero_prop", "collision": "trimesh"},
        collision_override="none",
        budgets_path=budgets,
    )
    assert from_explicit["Desktop"]["collision"] == {"shape_type": None, "count": 0}


def test_import_variants_rejects_conflicting_variant_sidecar_collisions(tmp_path: Path) -> None:
    godot = FinalizeGodot(tmp_path)
    folders = _variants(tmp_path, asset_class="hero_prop")
    desktop_doc = json.loads((folders["Desktop"] / "nmg-asset.json").read_text(encoding="utf-8"))
    mobile_doc = json.loads((folders["Mobile"] / "nmg-asset.json").read_text(encoding="utf-8"))
    desktop_doc["collision"] = "none"
    mobile_doc["collision"] = "convex"
    (folders["Desktop"] / "nmg-asset.json").write_text(json.dumps(desktop_doc), encoding="utf-8")
    (folders["Mobile"] / "nmg-asset.json").write_text(json.dumps(mobile_doc), encoding="utf-8")

    with pytest.raises(PipelineError) as info:
        import_variants(godot, tmp_path, name="Crate", variant_dirs=folders)
    assert info.value.code == "import_godot.mismatch"
    assert "Conflicting collision policies" in info.value.message
    assert godot.calls == []
