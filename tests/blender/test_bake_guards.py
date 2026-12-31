"""Live Blender tests for #387: misnamed guard, rename-only, AO fallback, and channel gates.

Run with scripts/run-blender-tests.sh. Under plain CPython the module is skipped.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")

from .bake_fixtures import (  # noqa: E402 -- importorskip(bpy) must run before importing fixtures
    budgets_file,
    build_asset,
    build_tiling_plane,
    checker_image,
    clear_scene,
    image_material,
    procedural_material,
)


@pytest.fixture(autouse=True)
def _isolated_scene() -> Iterator[None]:
    clear_scene()
    yield
    clear_scene()


@pytest.fixture()
def core(enabled_addon: str) -> Any:
    return importlib.import_module(f"{enabled_addon}.bake_core")


@pytest.fixture()
def budgets(tmp_path: Path) -> str:
    return budgets_file(tmp_path)


def _solid_image(
    name: str,
    rgba: tuple[float, float, float, float],
    *,
    colorspace: str = "Non-Color",
    size: int = 32,
) -> Any:
    image = bpy.data.images.new(name, size, size, alpha=True, float_buffer=True)
    image.colorspace_settings.name = colorspace
    pixels = np.empty((size, size, 4), dtype=np.float32)
    pixels[..., 0] = rgba[0]
    pixels[..., 1] = rgba[1]
    pixels[..., 2] = rgba[2]
    pixels[..., 3] = rgba[3]
    image.pixels.foreach_set(pixels.ravel())
    return image


def _baked_pbr_material(
    mat_name: str,
    prefix: str,
    *,
    bc: tuple[float, float, float, float] = (0.31, 0.28, 0.25, 1.0),
    ao: float = 0.73,
    rough: float = 0.45,
    metal: float = 0.25,
    size: int = 32,
) -> tuple[Any, dict[str, Any]]:
    """Build a material wired solely from ALLOWED_UPSTREAM nodes matching a finished PBR set."""
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"

    bc_img = _solid_image(f"{prefix}_BC", bc, colorspace="sRGB", size=size)
    orm_img = _solid_image(
        f"{prefix}_ORM", (ao, rough, metal, 1.0), colorspace="Non-Color", size=size
    )
    n_img = _solid_image(f"{prefix}_N", (0.5, 0.5, 1.0, 1.0), colorspace="Non-Color", size=size)

    bc_node = tree.nodes.new("ShaderNodeTexImage")
    bc_node.image = bc_img
    orm_node = tree.nodes.new("ShaderNodeTexImage")
    orm_node.image = orm_img
    n_node = tree.nodes.new("ShaderNodeTexImage")
    n_node.image = n_img

    sep = tree.nodes.new("ShaderNodeSeparateColor")
    nmap = tree.nodes.new("ShaderNodeNormalMap")
    nmap.uv_map = "UVMap"

    for node in (bc_node, orm_node, n_node):
        tree.links.new(uv.outputs["UV"], node.inputs["Vector"])
    tree.links.new(bc_node.outputs["Color"], bsdf.inputs["Base Color"])
    tree.links.new(orm_node.outputs["Color"], sep.inputs["Color"])
    tree.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    tree.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    tree.links.new(n_node.outputs["Color"], nmap.inputs["Color"])
    tree.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat, {"BC": bc_img, "ORM": orm_img, "N": n_img}


def _suzanne_collection(name: str = "Monkey") -> Any:
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    bpy.ops.mesh.primitive_monkey_add()
    obj = bpy.context.active_object
    assert obj is not None
    obj.name = f"SM_{name}"
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    collection.objects.link(obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.uv.smart_project(island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.uv_layers[0].name = "UVMap"
    obj.data.materials.append(procedural_material(f"M_{name}_Body"))
    return collection


def _desktop_orm_ao(result: dict[str, Any]) -> np.ndarray:
    (orm_path,) = [p for p in result["desktop_textures"] if p.endswith("_ORM.png")]
    image = bpy.data.images.load(orm_path, check_existing=False)
    try:
        w, h = image.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(buf)
        return buf.reshape(h, w, 4)[..., 0]
    finally:
        bpy.data.images.remove(image)


def test_ac1_misnamed_already_baked_material_fails_before_cycles(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC1: misnamed PBR datablocks fail with bake.misnamed_image_datablocks before Cycles runs."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    mat, _ = _baked_pbr_material("M_Crate_Body", "LowboySrc")
    build_asset("Crate", [mat])
    called = False

    def _forbidden_bake(**_kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("Cycles bake must not run")

    monkeypatch.setattr(bake_mod, "_invoke_bake", _forbidden_bake)
    with pytest.raises(core.BakeError) as info:
        core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    err = info.value
    assert not called
    assert err.code == "bake.misnamed_image_datablocks"
    assert err.reason == "misnamed_image_datablocks"
    for suffix in ("BC", "N", "ORM"):
        assert f"LowboySrc_{suffix}" in err.message
        assert f"T_Crate_Body_{suffix}" in err.message
    assert "LowboySrc_BC" in bpy.data.images
    assert "T_Crate_Body_BC" not in bpy.data.images


def test_ac2_rename_only_rewires_without_cycles_and_preserves_pixels(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC2: rename_only renames/packs datablocks and rewires without Cycles or pixel drift."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    mat, imgs = _baked_pbr_material(
        "M_Crate_Body", "LowboySrc", bc=(0.307, 0.25, 0.20, 1.0), ao=0.734, rough=0.42, metal=0.251
    )
    before = {k: np.array(img.pixels[:], dtype=np.float32) for k, img in imgs.items()}
    build_asset("Crate", [mat])

    def _forbidden_bake(**_kwargs: Any) -> Any:
        raise AssertionError("Cycles bake must not run during rename_only")

    monkeypatch.setattr(bake_mod, "_invoke_bake", _forbidden_bake)
    result = core.bake_asset(
        "Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4, rename_only=True
    )

    assert result["rename_only"] is True
    assert result["device"] == "none"
    for suffix in ("BC", "N", "ORM"):
        name = f"T_Crate_Body_{suffix}"
        assert name in bpy.data.images
        img = bpy.data.images[name]
        assert img.packed_file is not None
        assert np.array_equal(np.array(img.pixels[:], dtype=np.float32), before[suffix])
        assert (tmp_path / "out" / "Desktop" / f"{name}.png").is_file()
        assert (tmp_path / "out" / "Mobile" / f"{name}.png").is_file()

    channels = result["proof"]["channels"]["M_Crate_Body"]
    assert channels["BC"]["abs_delta"] == 0.0
    assert channels["R"]["abs_delta"] == 0.0
    assert channels["M"]["abs_delta"] == 0.0
    assert channels["AO"]["mean"] == pytest.approx(0.734, abs=1e-4)


def test_ac2_rename_only_rejects_procedural_material(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    build_asset("Crate", [procedural_material("M_Crate_Body")])
    with pytest.raises(core.BakeError) as info:
        core.bake_asset(
            "Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4, rename_only=True
        )
    assert info.value.code == "bake.misnamed_image_datablocks"
    assert info.value.reason == "misnamed_image_datablocks"


def test_ac3_normalizes_and_restores_ray_visibility_and_ao_distance(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC3: disabled ray visibility and tiny AO distance are normalized, then restored."""
    collection = _suzanne_collection("Monkey")
    obj = collection.objects[0]
    obj.visible_diffuse = False
    obj.visible_shadow = False
    scene = bpy.context.scene
    previous_world = scene.world
    world = bpy.data.worlds.new("__nmg_ao_dist_world")
    world.light_settings.distance = 0.001
    scene.world = world
    try:
        result = core.bake_asset("Monkey", "standard_prop", tmp_path / "out", budgets, "CPU", 8)
        ao_stats = result["proof"]["channels"]["M_Monkey_Body"]["AO"]
        assert ao_stats["flat"] is False
        assert ao_stats["mean"] < 0.995 or ao_stats["std"] >= 0.01
        assert obj.visible_diffuse is False
        assert obj.visible_shadow is False
        assert world.light_settings.distance == pytest.approx(0.001)
    finally:
        scene.world = previous_world
        bpy.data.worlds.remove(world)


def test_ac3_emit_fallback_recovers_when_native_ao_returns_uniform_one(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC3: when Cycles native AO bake writes uniform 1.0, EMIT AO fallback recovers real AO."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    _suzanne_collection("Monkey")
    real_bake = bake_mod._invoke_bake
    calls: list[str] = []

    def _stub_bake(**kwargs: Any) -> Any:
        bake_type = kwargs.get("type", "")
        calls.append(bake_type)
        if bake_type == "AO":
            # Simulate Blender 5.3+ native AO returning uniform 1.0 on active target image.
            active_mat = bpy.context.active_object.active_material
            node = active_mat.node_tree.nodes.get(bake_mod.TARGET_NODE)
            if node is not None and node.image is not None:
                w, h = node.image.size
                ones = np.ones((h, w, 4), dtype=np.float32)
                node.image.pixels.foreach_set(ones.ravel())
            return {"FINISHED"}
        return real_bake(**kwargs)

    monkeypatch.setattr(bake_mod, "_invoke_bake", _stub_bake)
    result = core.bake_asset("Monkey", "standard_prop", tmp_path / "out", budgets, "CPU", 8)
    assert "AO" in calls
    assert calls.count("EMIT") >= 4  # BC, ROUGH, METAL + AO fallback
    ao_stats = result["proof"]["channels"]["M_Monkey_Body"]["AO"]
    assert ao_stats["flat"] is False
    assert ao_stats["mean"] < 0.995 or ao_stats["std"] >= 0.01


def test_ac3_flat_ao_on_non_flat_mesh_fails_and_restores_scene(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC3: if both native AO and EMIT fallback stay flat on a non-flat mesh, fail with flat_ao."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    collection = _suzanne_collection("Monkey")
    obj = collection.objects[0]
    real_bake = bake_mod._invoke_bake

    def _always_flat_ao(**kwargs: Any) -> Any:
        bake_type = kwargs.get("type", "")
        active_mat = bpy.context.active_object.active_material
        if active_mat and active_mat.name.startswith("__nmg_bake_AO"):
            node = active_mat.node_tree.nodes.get(bake_mod.TARGET_NODE)
            if node is not None and node.image is not None:
                w, h = node.image.size
                node.image.pixels.foreach_set(np.ones((h, w, 4), dtype=np.float32).ravel())
            return {"FINISHED"}
        if bake_type == "AO":
            return {"FINISHED"}
        return real_bake(**kwargs)

    monkeypatch.setattr(bake_mod, "_invoke_bake", _always_flat_ao)
    with pytest.raises(core.BakeError) as info:
        core.bake_asset("Monkey", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    assert info.value.reason == "flat_ao"
    assert obj.data.materials[0].name == "M_Monkey_Body"
    assert not (tmp_path / "out" / "bake.json").exists()
    assert not list((tmp_path / "out" / "Desktop").glob("*.png"))


def test_ac3_flat_2d_plane_does_not_false_positive_flat_ao(
    core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC3: a flat 2D plane/sheet must not fail the non-flat-mesh flat-AO gate."""
    build_tiling_plane(
        "Road", image_material("M_Road_Src", checker_image("M_Road_img", periodic=True))
    )
    result = core.bake_asset("Road", "environment_piece", tmp_path / "out", budgets, "CPU", 4)
    assert result["mode"] == "tiling"
    ao = _desktop_orm_ao(result)
    assert ao.mean() >= 0.995


def test_ac4_channel_delta_exceeded_discards_outputs_and_restores_scene(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC4: shifted BC mean beyond 0.08 discards outputs, restores scene, and reports deltas."""
    core_mod = importlib.import_module(f"{enabled_addon}.bake_core.core")
    mat, _ = _baked_pbr_material(
        "M_Crate_Body",
        "T_Crate_Body",
        bc=(0.30, 0.30, 0.30, 1.0),
        ao=0.75,
        rough=0.45,
        metal=0.25,
    )
    collection = build_asset("Crate", [mat])
    obj = collection.objects[0]
    real_bake_unique = core_mod._bake_unique

    def _shifted_bc(*args: Any, **kwargs: Any) -> Any:
        sets = real_bake_unique(*args, **kwargs)
        bc_img = sets[0].images["BC"]
        w, h = bc_img.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        bc_img.pixels.foreach_get(buf)
        buf = buf.reshape(h, w, 4)
        mask = buf[..., 3] > 0.5
        buf[mask, :3] = 0.80  # large shift vs pre-bake ~0.58 sRGB
        bc_img.pixels.foreach_set(buf.ravel())
        return sets

    monkeypatch.setattr(core_mod, "_bake_unique", _shifted_bc)
    with pytest.raises(core.BakeError) as info:
        core.bake_asset("Crate", "standard_prop", tmp_path / "out", budgets, "CPU", 4)

    err = info.value
    assert err.reason == "channel_delta_exceeded"
    assert "BC pre=" in err.message and "post=" in err.message and "delta=" in err.message
    assert obj.data.materials[0].name == "M_Crate_Body"
    assert "M_Crate_Body_Authoring" not in bpy.data.materials
    assert not (tmp_path / "out" / "bake.json").exists()
    assert not list((tmp_path / "out" / "Desktop").glob("*.png"))


def test_ac3_exception_inside_bake_channel_restores_ao_environment(
    enabled_addon: str, core: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC3: context manager restores visible_diffuse, visible_shadow, and AO distance on error."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    collection = _suzanne_collection("Monkey")
    obj = collection.objects[0]
    obj.visible_diffuse = False
    obj.visible_shadow = False
    scene = bpy.context.scene
    previous_world = scene.world
    world = bpy.data.worlds.new("__nmg_ao_err_world")
    world.light_settings.distance = 0.001
    scene.world = world
    img = bake_mod.new_channel_image("__nmg_err_ao", 16)

    def _boom(**_kwargs: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(bake_mod, "_invoke_bake", _boom)
    try:
        with pytest.raises(core.BakeError):
            bake_mod.bake_channel([obj], [obj.data.materials[0]], [img], "AO", 16)
        assert obj.visible_diffuse is False
        assert obj.visible_shadow is False
        assert world.light_settings.distance == pytest.approx(0.001)
    finally:
        bpy.data.images.remove(img)
        scene.world = previous_world
        bpy.data.worlds.remove(world)


def test_ac3_merged_atlas_runs_ao_emit_fallback_on_every_pass(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC3: on a merged shared atlas, every material pass runs EMIT fallback after pass 0 trips."""
    bake_mod = importlib.import_module(f"{enabled_addon}.bake_core.bake")
    bake_mod.select_device("CPU")
    bake_mod.configure(4)
    mats = [procedural_material("M_Crate_Wood"), procedural_material("M_Crate_Metal")]
    collection = build_asset("Crate", mats, cuts=2)
    meshes = [collection.objects[0]]
    img = bake_mod.new_channel_image("__nmg_merged_ao", 64)
    real_bake = bake_mod._invoke_bake
    events: list[tuple[str, bool]] = []

    def _stub_bake(**kwargs: Any) -> Any:
        bake_type = kwargs.get("type", "")
        active_mat = bpy.context.active_object.active_material
        is_emit_fb = any(
            m is not None and m.name.startswith("__nmg_bake_AO_emit_")
            for m in bpy.context.active_object.data.materials
        )
        events.append((bake_type, is_emit_fb))
        if bake_type == "AO":
            node = active_mat.node_tree.nodes.get(bake_mod.TARGET_NODE)
            if node is not None and node.image is not None and kwargs.get("use_clear", False):
                w, h = node.image.size
                node.image.pixels.foreach_set(np.ones((h, w, 4), dtype=np.float32).ravel())
            return {"FINISHED"}
        if is_emit_fb:
            # Write non-flat AO on pass 0 so pass 1's whole-image check would return False.
            node = active_mat.node_tree.nodes.get(bake_mod.TARGET_NODE)
            if node is not None and node.image is not None and kwargs.get("use_clear", False):
                w, h = node.image.size
                buf = np.full((h, w, 4), [0.6, 0.6, 0.6, 1.0], dtype=np.float32)
                buf[0, 0, :3] = 0.2
                node.image.pixels.foreach_set(buf.ravel())
            return {"FINISHED"}
        return real_bake(**kwargs)

    monkeypatch.setattr(bake_mod, "_invoke_bake", _stub_bake)
    try:
        bake_mod.bake_channel(meshes, mats, [img, img], "AO", 64)
        emit_fallbacks = [e for e in events if e == ("EMIT", True)]
        assert len(emit_fallbacks) == 2, events
    finally:
        bpy.data.images.remove(img)


def test_ac1_merged_contract_named_body_material_is_accepted(
    enabled_addon: str, core: Any, tmp_path: Path, budgets: str
) -> None:
    """AC1: a merged multi-material asset with T_<Asset>_Body_* datablocks is not rejected."""
    inspect_mod = importlib.import_module(f"{enabled_addon}.bake_core.inspect")
    mat_a, _ = _baked_pbr_material("M_Crate_Wood", "T_Crate_Body")
    mat_b, _ = _baked_pbr_material("M_Crate_Metal", "T_Crate_Body")
    # Reuse the shared T_Crate_Body_* datablocks (no .001 suffix).
    for node in mat_b.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image is not None:
            base = node.image.name.split(".")[0]
            node.image = bpy.data.images[base]
    detected = inspect_mod.check_misnamed_datablocks(
        [mat_a, mat_b], "Crate", ["Wood", "Metal"], allow_body_name=True
    )
    assert len(detected) == 2
    assert all(info.misnamed == [] for info in detected)


def test_ac2_rename_only_rejects_material_missing_orm_and_cleans_partials(
    core: Any, tmp_path: Path, budgets: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC2: rename_only rejects incomplete PBR sets and discards partial PNGs on mid-loop error."""
    mat, _ = _baked_pbr_material("M_Crate_Body", "LowboySrc")
    # Unlink ORM from Principled BSDF so only BC and N are wired.
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for socket_name in ("Roughness", "Metallic"):
        for link in list(bsdf.inputs[socket_name].links):
            mat.node_tree.links.remove(link)
    build_asset("Crate", [mat])
    with pytest.raises(core.BakeError) as info:
        core.bake_asset(
            "Crate", "standard_prop", tmp_path / "missing", budgets, "CPU", 4, rename_only=True
        )
    assert info.value.code == "bake.misnamed_image_datablocks"
    assert "ORM" in info.value.message

    clear_scene()
    mat2, _ = _baked_pbr_material("M_Crate_Body", "LowboySrc")
    build_asset("Crate", [mat2])
    core_mod = importlib.import_module(f"{core.__package__}.core")
    real_save = core_mod._save_image_copy
    calls = 0

    def _fail_second(image: Any, path: Path, *, max_px: int) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("disk full")
        real_save(image, path, max_px=max_px)

    monkeypatch.setattr(core_mod, "_save_image_copy", _fail_second)
    with pytest.raises(core.BakeError) as err_info:
        core.bake_asset(
            "Crate", "standard_prop", tmp_path / "partial", budgets, "CPU", 4, rename_only=True
        )
    assert err_info.value.reason == "internal_error"
    assert not list((tmp_path / "partial" / "Desktop").glob("*.png"))
    assert not list((tmp_path / "partial" / "Mobile").glob("*.png"))


def test_ac3_is_self_occluding_convex_multi_object_and_disconnected(enabled_addon: str) -> None:
    """AC3: convex cube is not self-occluding; multi-object and disconnected islands are."""
    proof_mod = importlib.import_module(f"{enabled_addon}.bake_core.proof")
    crate = build_asset("Crate", [procedural_material("M_Crate_Body")])
    assert proof_mod.is_self_occluding(list(crate.objects)) is False

    # Adding a second cube creates a multi-object self-occluding collection.
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0.8, 0.0, 0.0))
    extra = bpy.context.active_object
    assert extra is not None
    for col in list(extra.users_collection):
        col.objects.unlink(extra)
    crate.objects.link(extra)
    assert proof_mod.is_self_occluding(list(crate.objects)) is True

    # Two disconnected cube islands inside one mesh object are also self-occluding.
    bpy.ops.object.select_all(action="DESELECT")
    for obj in list(crate.objects):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = crate.objects[0]
    bpy.ops.object.join()
    assert len(crate.objects) == 1
    assert proof_mod.is_self_occluding(list(crate.objects)) is True
