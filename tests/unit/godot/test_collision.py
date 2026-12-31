"""Unit tests for ``godot.collision`` (#314)."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.godot.collision import (
    SIMPLE_CONVEX_SHAPE_TYPE,
    STATIC_BODY_TYPE,
    TRIMESH_SHAPE_TYPE,
    collision_rule_for,
    glb_mesh_paths,
    import_settings_path,
    verify_collision,
    write_collision_settings,
)
from nmg_game_dev.pipeline.errors import PipelineError


def _write_glb(path: Path, doc: dict[str, Any]) -> None:
    payload = json.dumps(doc).encode("utf-8")
    payload += b" " * (-len(payload) % 4)
    total = 12 + 8 + len(payload)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(payload), b"JSON")
        + payload
    )


def _mesh(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "tris": 12,
        "material_slots": 1,
        "bounds": {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]},
    }


def test_collision_rules_match_asset_class_contract() -> None:
    env = collision_rule_for("environment_piece")
    assert env is not None
    assert env.shape_class == "ConcavePolygonShape3D"
    assert env.shape_type == TRIMESH_SHAPE_TYPE
    assert env.body_type == STATIC_BODY_TYPE

    for prop in ("small_prop", "standard_prop", "hero_prop"):
        rule = collision_rule_for(prop)
        assert rule is not None
        assert rule.shape_class == "ConvexPolygonShape3D"
        assert rule.shape_type == SIMPLE_CONVEX_SHAPE_TYPE
        assert rule.body_type == STATIC_BODY_TYPE

    assert collision_rule_for("character") is None


def test_collision_rule_rejects_unsupported_class() -> None:
    with pytest.raises(PipelineError) as info:
        collision_rule_for("terrain")
    assert info.value.code == "import_godot.mismatch"
    assert "terrain" in info.value.message


def test_glb_mesh_paths_reads_nested_hierarchy_and_sanitizes_names(tmp_path: Path) -> None:
    glb = tmp_path / "House.glb"
    _write_glb(
        glb,
        {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [
                {"name": "SM_House", "mesh": 0, "children": [1, 2]},
                {"name": "SM_House.Door", "mesh": 0},
                {"name": "EmptyGroup", "children": [3]},
                {"mesh": 1},
            ],
            "meshes": [{"name": "MeshA"}, {"name": "Fallback:Part"}],
        },
    )
    assert glb_mesh_paths(glb, ["ignored"]) == [
        "SM_House",
        "SM_House/EmptyGroup/Fallback_Part",
        "SM_House/SM_House_Door",
    ]


def test_glb_mesh_paths_falls_back_for_non_glb_stub(tmp_path: Path) -> None:
    stub = tmp_path / "Crate.glb"
    stub.write_bytes(b"glb")
    assert glb_mesh_paths(stub, ["Crate.001", "Lid"]) == ["Crate_001", "Lid"]


def test_write_collision_settings_creates_and_is_idempotent(tmp_path: Path) -> None:
    glb = tmp_path / "Crate.glb"
    glb.write_bytes(b"glb")
    rule = collision_rule_for("standard_prop")

    assert write_collision_settings(glb, ["Crate"], rule) is True
    settings = import_settings_path(glb)
    first = settings.read_text(encoding="utf-8")
    assert 'importer="scene"' in first
    assert '"PATH:Crate"' in first
    assert '"generate/physics": true' in first
    assert f'"physics/shape_type": {SIMPLE_CONVEX_SHAPE_TYPE}' in first

    assert write_collision_settings(glb, ["Crate"], rule) is False
    assert settings.read_text(encoding="utf-8") == first


def test_write_collision_settings_upgrades_legacy_import_preserving_uid(tmp_path: Path) -> None:
    glb = tmp_path / "Wall.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)
    settings.write_text(
        '[remap]\n\nimporter="scene"\nuid="uid://keepme"\n\n'
        "[deps]\n\n"
        'source_file="res://Wall.glb"\n\n'
        "[params]\n\n"
        "meshes/generate_lods=true\n"
        "_subresources={\n"
        '"materials": {\n'
        '"M_Wall": {"use_external/enabled": false}\n'
        "}\n"
        "}\n",
        encoding="utf-8",
    )
    rule = collision_rule_for("environment_piece")

    assert write_collision_settings(glb, ["SM_Wall"], rule) is True
    updated = settings.read_text(encoding="utf-8")
    assert 'uid="uid://keepme"' in updated
    assert "meshes/generate_lods=true" in updated
    assert '"M_Wall"' in updated
    assert '"PATH:SM_Wall"' in updated
    assert f'"physics/shape_type": {TRIMESH_SHAPE_TYPE}' in updated

    # Running again matches the multi-line _subresources and does not rewrite.
    assert write_collision_settings(glb, ["SM_Wall"], rule) is False


def test_write_collision_settings_rewrites_malformed_subresources_and_importer(
    tmp_path: Path,
) -> None:
    glb = tmp_path / "Prop.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)
    settings.write_text(
        '[remap]\n\nimporter="keep"\n\n[params]\n\n_subresources={not json}\n',
        encoding="utf-8",
    )
    rule = collision_rule_for("hero_prop")

    assert write_collision_settings(glb, ["SM_Prop"], rule) is True
    updated = settings.read_text(encoding="utf-8")
    assert 'importer="scene"' in updated
    assert '"PATH:SM_Prop"' in updated
    assert write_collision_settings(glb, ["SM_Prop"], rule) is False


def test_write_collision_settings_strips_stale_mesh_and_character_physics(tmp_path: Path) -> None:
    glb = tmp_path / "Hero.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)

    # Character with no existing .glb.import leaves it absent.
    assert write_collision_settings(glb, ["SM_Hero"], None) is False
    assert not settings.exists()

    # Add prop collision first, then re-apply character (strips physics keys).
    assert write_collision_settings(glb, ["SM_Hero"], collision_rule_for("standard_prop")) is True
    assert write_collision_settings(glb, ["SM_Hero"], None) is True
    text = settings.read_text(encoding="utf-8")
    assert "generate/physics" not in text
    assert "_subresources={}" in text
    assert write_collision_settings(glb, ["SM_Hero"], None) is False

    # Stale mesh entry gets stripped when mesh list changes.
    assert write_collision_settings(glb, ["Old", "Keep"], collision_rule_for("small_prop")) is True
    assert write_collision_settings(glb, ["Keep"], collision_rule_for("small_prop")) is True
    updated = settings.read_text(encoding="utf-8")
    assert '"PATH:Old"' not in updated
    assert '"PATH:Keep"' in updated


def test_write_collision_settings_does_not_swallow_following_param_braces(tmp_path: Path) -> None:
    glb = tmp_path / "Pipe.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)
    settings.write_text(
        '[remap]\n\nimporter="scene"\n\n[params]\n\n_subresources=null\nother={"keep": true}\n',
        encoding="utf-8",
    )
    rule = collision_rule_for("standard_prop")

    assert write_collision_settings(glb, ["SM_Pipe"], rule) is True
    updated = settings.read_text(encoding="utf-8")
    assert 'other={"keep": true}' in updated
    assert '"PATH:SM_Pipe"' in updated
    assert write_collision_settings(glb, ["SM_Pipe"], rule) is False


def test_write_collision_settings_adds_params_section_when_missing(tmp_path: Path) -> None:
    glb = tmp_path / "Rock.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)
    settings.write_text('[remap]\n\nimporter="scene"\n', encoding="utf-8")
    rule = collision_rule_for("standard_prop")
    assert write_collision_settings(glb, ["SM_Rock"], rule) is True
    assert "[params]" in settings.read_text(encoding="utf-8")
    assert '"PATH:SM_Rock"' in settings.read_text(encoding="utf-8")
    assert write_collision_settings(glb, ["SM_Rock"], rule) is False


def test_verify_collision_passes_for_matching_shapes() -> None:
    env = collision_rule_for("environment_piece")
    summary = verify_collision(
        "Desktop",
        [_mesh("Floor"), _mesh("Wall")],
        [
            {"mesh": "Floor", "body_type": "StaticBody3D", "shape_type": "ConcavePolygonShape3D"},
            {"mesh": "Wall", "body_type": "StaticBody3D", "shape_type": "ConcavePolygonShape3D"},
        ],
        env,
    )
    assert summary == {"shape_type": "ConcavePolygonShape3D", "count": 2}
    assert verify_collision("Mobile", [_mesh("Hero")], [], None) == {
        "shape_type": None,
        "count": 0,
    }


@pytest.mark.parametrize(
    ("rule_class", "entries", "expected_fragments"),
    [
        (
            "environment_piece",
            [],
            ("Desktop", "SM_Wall", "ConcavePolygonShape3D", "none"),
        ),
        (
            "standard_prop",
            [
                {
                    "mesh": "SM_Wall",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConcavePolygonShape3D",
                }
            ],
            ("Desktop", "SM_Wall", "ConvexPolygonShape3D", "ConcavePolygonShape3D"),
        ),
        (
            "standard_prop",
            [
                {
                    "mesh": "SM_Wall",
                    "body_type": "RigidBody3D",
                    "shape_type": "ConvexPolygonShape3D",
                }
            ],
            ("Desktop", "SM_Wall", "StaticBody3D/ConvexPolygonShape3D", "RigidBody3D"),
        ),
        (
            "standard_prop",
            [
                {
                    "mesh": "SM_Wall",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConvexPolygonShape3D",
                },
                {
                    "mesh": "SM_Wall",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConvexPolygonShape3D",
                },
            ],
            ("Desktop", "SM_Wall", "ConvexPolygonShape3D"),
        ),
        (
            "standard_prop",
            [
                {
                    "mesh": "SM_Wall",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConvexPolygonShape3D",
                },
                {
                    "mesh": "",
                    "body_type": "StaticBody3D",
                    "shape_type": "BoxShape3D",
                },
            ],
            ("Desktop", "<root>", "none", "BoxShape3D"),
        ),
        (
            "character",
            [
                {
                    "mesh": "SM_Wall",
                    "body_type": "StaticBody3D",
                    "shape_type": "ConvexPolygonShape3D",
                }
            ],
            ("Desktop", "SM_Wall", "none", "ConvexPolygonShape3D"),
        ),
    ],
)
def test_verify_collision_raises_coded_mismatch(
    rule_class: str,
    entries: list[dict[str, str]],
    expected_fragments: tuple[str, ...],
) -> None:
    rule = collision_rule_for(rule_class)
    with pytest.raises(PipelineError) as info:
        verify_collision("Desktop", [_mesh("SM_Wall")], entries, rule)
    assert info.value.code == "import_godot.collision_mismatch"
    for fragment in expected_fragments:
        assert fragment in info.value.message
    assert "import_godot" in info.value.remediation
    assert "force" in info.value.remediation


# ---------------------------------------------------------------------------
# Per-asset collision policy overrides (#391)
# ---------------------------------------------------------------------------


def test_parse_and_resolve_collision_policy() -> None:
    from nmg_game_dev.godot.collision import (
        parse_collision_policy,
        resolve_collision_rule,
    )

    assert parse_collision_policy("none") == "none"
    assert parse_collision_policy("convex") == "convex"
    assert parse_collision_policy("trimesh") == "trimesh"

    assert resolve_collision_rule("hero_prop", "none") is None
    assert resolve_collision_rule("environment_piece", "convex") == collision_rule_for(
        "standard_prop"
    )
    assert resolve_collision_rule("standard_prop", "trimesh") == collision_rule_for(
        "environment_piece"
    )
    assert resolve_collision_rule("character", "convex") == collision_rule_for("standard_prop")
    assert resolve_collision_rule("hero_prop", None) == collision_rule_for("hero_prop")


@pytest.mark.parametrize("bad_value", ["mesh", "", True, False, 0, []])
def test_parse_collision_policy_rejects_invalid_values(bad_value: object) -> None:
    from nmg_game_dev.godot.collision import parse_collision_policy

    with pytest.raises(PipelineError) as info:
        parse_collision_policy(bad_value, source="test-source")
    assert info.value.code == "import_godot.mismatch"
    assert "test-source" in info.value.message
    for allowed in ("none", "convex", "trimesh"):
        assert allowed in info.value.message
        assert allowed in info.value.remediation


def test_write_collision_settings_strips_all_physics_keys_when_none(tmp_path: Path) -> None:
    glb = tmp_path / "Lowboy.glb"
    glb.write_bytes(b"glb")
    settings = import_settings_path(glb)
    settings.write_text(
        '[remap]\n\nimporter="scene"\nuid="uid://lowboy"\n\n'
        "[params]\n\n"
        "_subresources={\n"
        '  "nodes": {\n'
        '    "PATH:SM_Lowboy": {\n'
        '      "physics/layer": 4,\n'
        '      "physics/mask": 2\n'
        "    }\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    assert write_collision_settings(glb, ["SM_Lowboy"], None) is True
    text = settings.read_text(encoding="utf-8")
    assert 'uid="uid://lowboy"' in text
    assert "physics/" not in text
    assert "_subresources={}" in text
    assert write_collision_settings(glb, ["SM_Lowboy"], None) is False


def test_resolve_effective_collision_policy_precedence_and_conflict(tmp_path: Path) -> None:
    from nmg_game_dev.godot.collision import (
        read_sidecar_collision_policy,
        resolve_effective_collision_policy,
    )

    budgets = tmp_path / "nmg-budgets.json"
    budgets.write_text(
        json.dumps({"assets": {"Vehicles/Lowboy": {"collision": "none"}}}),
        encoding="utf-8",
    )
    assert (
        resolve_effective_collision_policy(
            explicit="convex",
            sidecar={"collision": "trimesh"},
            desktop_policy="none",
            mobile_policy="none",
            budgets_path=budgets,
            asset_key="Vehicles/Lowboy",
        )
        == "convex"
    )
    assert (
        resolve_effective_collision_policy(
            sidecar={"collision": "trimesh"},
            desktop_policy="none",
            mobile_policy="none",
            budgets_path=budgets,
            asset_key="Vehicles/Lowboy",
        )
        == "trimesh"
    )
    assert (
        resolve_effective_collision_policy(
            desktop_policy="convex",
            mobile_policy=None,
            budgets_path=budgets,
            asset_key="Vehicles/Lowboy",
        )
        == "convex"
    )
    assert (
        resolve_effective_collision_policy(
            budgets_path=budgets,
            asset_key="Vehicles/Lowboy",
        )
        == "none"
    )
    with pytest.raises(PipelineError) as info:
        resolve_effective_collision_policy(
            desktop_policy="none",
            mobile_policy="convex",
            asset_key="Vehicles/Lowboy",
        )
    assert "Conflicting collision policies" in info.value.message

    missing = tmp_path / "missing.json"
    assert read_sidecar_collision_policy(missing) is None
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert read_sidecar_collision_policy(bad_json) is None
    bad_policy = tmp_path / "bad-policy.json"
    bad_policy.write_text(json.dumps({"collision": "mesh"}), encoding="utf-8")
    with pytest.raises(PipelineError) as bad_info:
        read_sidecar_collision_policy(bad_policy)
    assert bad_info.value.code == "import_godot.mismatch"
    for allowed in ("none", "convex", "trimesh"):
        assert allowed in bad_info.value.message
