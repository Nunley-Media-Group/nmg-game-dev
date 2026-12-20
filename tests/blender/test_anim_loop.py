"""Headless Blender tests for animation clip loop resolution and validation (#315)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest

bpy = pytest.importorskip("bpy")


def _mod(enabled_addon: str, sub: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.{sub}")


def _clean_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for armature in list(bpy.data.armatures):
        bpy.data.armatures.remove(armature)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)


def _make_rig(enabled_addon: str, collection_name: str = "Hero") -> Any:
    skeleton = _mod(enabled_addon, "rig_core.skeleton")
    _clean_scene()
    collection = bpy.data.collections.new(collection_name)
    bpy.context.scene.collection.children.link(collection)
    arm_data = bpy.data.armatures.new(f"SK_{collection_name}")
    arm = bpy.data.objects.new(f"SK_{collection_name}", arm_data)
    collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    prev = None
    for index, name in enumerate(skeleton.MANNY_BONE_NAMES):
        bone = arm_data.edit_bones.new(name)
        bone.head = (0.0, 0.0, index * 0.1)
        bone.tail = (0.0, 0.0, index * 0.1 + 0.08)
        if prev is not None:
            bone.parent = prev
        prev = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def _make_action(name: str, rig: Any) -> Any:
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    data = rig.animation_data_create()
    data.action = action
    bone = rig.pose.bones["pelvis"]
    bone.rotation_mode = "QUATERNION"
    bone.keyframe_insert("rotation_quaternion", frame=1)
    bone.keyframe_insert("rotation_quaternion", frame=10)
    return action


def test_builtin_bake_records_loop_in_provenance(enabled_addon: str) -> None:
    anims = _mod(enabled_addon, "finalize_core.anims")
    retarget = _mod(enabled_addon, "rig_core.retarget")
    builtins = _mod(enabled_addon, "rig_core.builtin_clips").BUILTIN_CLIPS
    rig = _make_rig(enabled_addon)
    for name in ("Idle", "Walk", "Run", "Ride", "Punch1"):
        retarget.bake_builtin_clip(rig, builtins[name])
    prov = json.loads(rig["nmg_animations"])
    assert prov["Idle"]["loop"] is True
    assert prov["Walk"]["loop"] is True
    assert prov["Run"]["loop"] is True
    assert prov["Ride"]["loop"] is True
    assert prov["Punch1"]["loop"] is False

    probed = {clip["name"]: clip["loop"] for clip in anims.probe("Hero")["clips"]}
    assert probed == {
        "Idle": True,
        "Punch1": False,
        "Ride": True,
        "Run": True,
        "Walk": True,
    }


def test_nmg_loop_property_overrides_provenance_and_changes_clip_hash(enabled_addon: str) -> None:
    anims = _mod(enabled_addon, "finalize_core.anims")
    retarget = _mod(enabled_addon, "rig_core.retarget")
    builtins = _mod(enabled_addon, "rig_core.builtin_clips").BUILTIN_CLIPS
    rig = _make_rig(enabled_addon)
    retarget.bake_builtin_clip(rig, builtins["Walk"])
    retarget.bake_builtin_clip(rig, builtins["Punch1"])
    walk_before = next(c for c in anims.probe("Hero")["clips"] if c["name"] == "Walk")
    assert walk_before["loop"] is True

    bpy.data.actions["Walk@SK_Hero"]["nmg_loop"] = False
    bpy.data.actions["Punch1@SK_Hero"]["nmg_loop"] = True
    probed = {c["name"]: c for c in anims.probe("Hero")["clips"]}
    assert probed["Walk"]["loop"] is False
    assert probed["Walk"]["hash"] != walk_before["hash"]
    assert probed["Punch1"]["loop"] is True


def test_authored_clip_defaults_from_documented_looping_names(enabled_addon: str) -> None:
    anims = _mod(enabled_addon, "finalize_core.anims")
    rig = _make_rig(enabled_addon)
    action = _make_action("FightIdle@SK_Hero", rig)
    assert anims.resolve_loop("FightIdle", action, None) is True
    assert anims.resolve_loop("Attack", action, None) is False
    assert anims.LOOPING_CLIP_NAMES >= {"Idle", "FightIdle", "Walk", "Run", "Ride"}


@pytest.mark.parametrize("bad_value", [1, "yes"])
def test_non_boolean_nmg_loop_stops_probe_and_export_without_writing(
    enabled_addon: str, tmp_path: Path, bad_value: object
) -> None:
    anims = _mod(enabled_addon, "finalize_core.anims")
    rig = _make_rig(enabled_addon)
    action = _make_action("Walk@SK_Hero", rig)
    action["nmg_loop"] = bad_value
    out_dir = tmp_path / "Animations"

    with pytest.raises(anims.AnimError) as probe_err:
        anims.probe("Hero")
    assert probe_err.value.code == "finalize.clip_loop_invalid"
    assert "Walk" in probe_err.value.message
    assert probe_err.value.remediation

    with pytest.raises(anims.AnimError) as export_err:
        anims.export_clips("Hero", ["Walk"], out_dir)
    assert export_err.value.code == "finalize.clip_loop_invalid"
    assert "Walk" in export_err.value.message
    assert not out_dir.exists()


def test_non_boolean_provenance_loop_raises_clip_loop_invalid(enabled_addon: str) -> None:
    anims = _mod(enabled_addon, "finalize_core.anims")
    rig = _make_rig(enabled_addon)
    action = _make_action("Walk@SK_Hero", rig)
    with pytest.raises(anims.AnimError) as info:
        anims.resolve_loop("Walk", action, {"loop": "yes"})
    assert info.value.code == "finalize.clip_loop_invalid"
    assert "Walk" in info.value.message


def test_library_json_accepts_boolean_loop_and_rejects_non_boolean(
    enabled_addon: str, tmp_path: Path
) -> None:
    library = _mod(enabled_addon, "rig_core.library")
    rig_error = _mod(enabled_addon, "rig_core.outcome").RigError
    clip_file = tmp_path / "walk.fbx"
    clip_file.write_bytes(b"fake")
    manifest = tmp_path / "library.json"
    manifest.write_text(
        json.dumps(
            {
                "name": "TestLib",
                "skeleton": "mixamo",
                "clips": [
                    {"name": "Walk", "file": "walk.fbx", "loop": False},
                    {"name": "Wave", "file": "walk.fbx"},
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = library.load(tmp_path)
    walk = loaded.clip("Walk")
    wave = loaded.clip("Wave")
    assert walk is not None and walk.loop is False
    assert wave is not None and wave.loop is None

    manifest.write_text(
        json.dumps(
            {
                "name": "TestLib",
                "skeleton": "mixamo",
                "clips": [{"name": "Walk", "file": "walk.fbx", "loop": "true"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(rig_error) as info:
        library.load(tmp_path)
    assert info.value.result["code"] == "finalize.clip_loop_invalid"
    assert "Walk" in info.value.result["message"]
