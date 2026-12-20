# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for texture_imports.feature (issue #329)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.godot.import_asset import import_variants
from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.godot.terrain import import_terrain
from nmg_game_dev.godot.textures import VRAM_FORMAT_KEYS, refresh_texture_imports
from tests.finalize_fakes import FinalizeGodot, TerrainStepRunner, asset_meshes

FEATURE = "texture_imports.feature"


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    game = tmp_path / "game"
    game.mkdir()
    (game / "project.godot").write_text(
        'config_version=5\n\n[application]\n\nconfig/name="Demo"\n', encoding="utf-8"
    )
    return {"tmp": tmp_path, "game": game}


@scenario(FEATURE, "Mesh textures and material variants import VRAM-compressed with normal flags")
def test_ac1_ac2_ac3_ac6_mesh_textures() -> None:
    """AC1-AC3, AC6: BC, ORM, BC_Red, N compressed and project format keys enabled."""


@scenario(FEATURE, "Extracted GLB image copies are compressed on import")
def test_ac4_extracted_glb_copies() -> None:
    """AC4: extracted GLB copies are compressed in a follow-up import pass."""


@scenario(FEATURE, "Terrain layer textures compress and data textures stay lossless")
def test_ac5_terrain_textures() -> None:
    """AC5: terrain layer textures compress; Splat and Height stay Lossless."""


@scenario(FEATURE, "Refresh updates existing assets, skips UI art, and is idempotent")
def test_ac8_ac10_ac12_refresh_and_idempotence() -> None:
    """AC8, AC10, AC12: refresh compresses assets, skips UI art, and is idempotent."""


@scenario(FEATURE, "Hand-edited compression settings are overwritten while unrelated keys stay")
def test_ac9_preserve_unrelated_keys() -> None:
    """AC9: owned keys overwritten; unrelated keys kept."""


def _make_mesh_asset(game: Path, name: str, textures: tuple[str, ...]) -> dict[str, Path]:
    folders: dict[str, Path] = {}
    root = game / "assets" / "Props" / name
    root.mkdir(parents=True, exist_ok=True)
    (root / "nmg-variants.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    for variant in ("Desktop", "Mobile"):
        folder = root / variant
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.glb").write_bytes(b"glb")
        (folder / "nmg-asset.json").write_text(
            json.dumps({"class": "standard_prop", "meshes": asset_meshes(name, variant)}),
            encoding="utf-8",
        )
        for tex in textures:
            (folder / tex).write_bytes(b"png")
        folders[variant] = folder
    return folders


def _cfg(path: Path) -> dict[tuple[str, str], str]:
    return parse_config(path.with_name(path.name + ".import").read_text(encoding="utf-8"))


@given('a mesh asset "Crate" with BC, ORM, N, and BC_Red textures in Desktop and Mobile')
def _crate_asset(ctx: dict[str, Any]) -> None:
    ctx["kind"] = "mesh"
    ctx["folders"] = _make_mesh_asset(
        ctx["game"],
        "Crate",
        (
            "T_Crate_Body_BC.png",
            "T_Crate_Body_ORM.png",
            "T_Crate_Body_N.png",
            "T_Crate_Body_BC_Red.png",
        ),
    )


@given(
    'a mesh asset "Crate" whose first Godot import extracts Crate_T_Crate_Body_BC.png and Crate_T_Crate_Body_N.png'
)
def _crate_with_extract(ctx: dict[str, Any]) -> None:
    ctx["kind"] = "mesh"
    folders = _make_mesh_asset(ctx["game"], "Crate", ("T_Crate_Body_BC.png", "T_Crate_Body_N.png"))
    ctx["folders"] = folders

    class _ExtractingGodot(FinalizeGodot):
        def run(
            self, args: Any, *, project: Path, timeout: float | None = None, env: Any = None
        ) -> Any:
            if list(args)[:1] == ["--import"] and self.count("--import") == 0:
                for folder in folders.values():
                    (folder / "Crate_T_Crate_Body_BC.png").write_bytes(b"png")
                    (folder / "Crate_T_Crate_Body_N.png").write_bytes(b"png")
            return super().run(args, project=project, timeout=timeout, env=env)

    ctx["godot"] = _ExtractingGodot(ctx["game"])


@given('a terrain asset "Hills" with layer BC, N, ORM textures plus Splat and Height PNGs')
def _terrain_asset(ctx: dict[str, Any]) -> None:
    from nmg_game_dev.pipeline.request import FinalizeRequest

    ctx["kind"] = "terrain"
    blend = ctx["tmp"] / "hills.blend"
    blend.write_bytes(b"b")
    request = FinalizeRequest(
        collection="Hills",
        category="Terrain",
        asset_class="terrain",
        export_root=ctx["game"] / "assets",
        blend=blend,
    )
    outputs = TerrainStepRunner(request)._export_outputs(ctx["tmp"] / "job")
    ctx["folders"] = {v: Path(outputs["variants"][v]["dir"]) for v in ("Desktop", "Mobile")}
    ctx["sidecar"] = json.loads(Path(outputs["sidecar"]).read_text(encoding="utf-8"))


@given("a consumer project with a legacy Crate asset and a UI icon T_Coin.png")
def _legacy_project(ctx: dict[str, Any]) -> None:
    ctx["folders"] = _make_mesh_asset(ctx["game"], "Crate", ("T_Crate_Body_BC.png",))
    ui = ctx["game"] / "assets" / "UI" / "Icons"
    ui.mkdir(parents=True)
    (ui / "T_Coin.png").write_bytes(b"png")
    ctx["ui_text"] = '[remap]\n\nimporter="texture"\n\n[params]\n\ncompress/mode=0\n'
    (ui / "T_Coin.png.import").write_text(ctx["ui_text"], encoding="utf-8")
    ctx["ui_import"] = ui / "T_Coin.png.import"


@given("a finalized texture whose .import was edited to Lossless with a custom key")
def _edited_texture(ctx: dict[str, Any]) -> None:
    folders = _make_mesh_asset(ctx["game"], "Crate", ("T_Crate_Body_N.png",))
    ctx["edited"] = folders["Desktop"] / "T_Crate_Body_N.png"
    (folders["Desktop"] / "T_Crate_Body_N.png.import").write_text(
        '[remap]\n\nimporter="texture"\n\n[params]\n\n'
        "compress/mode=0\ncompress/high_quality=true\ncompress/normal_map=0\n"
        "mipmaps/generate=false\nprocess/size_limit=512\n",
        encoding="utf-8",
    )


@when("import_godot runs")
def _run_import(ctx: dict[str, Any]) -> None:
    godot = ctx.get("godot") or FinalizeGodot(ctx["game"])
    ctx["godot"] = godot
    if ctx["kind"] == "terrain":
        import_terrain(
            godot, ctx["game"], name="Hills", variant_dirs=ctx["folders"], sidecar=ctx["sidecar"]
        )
    else:
        import_variants(
            godot,
            ctx["game"],
            name="Crate",
            variant_dirs=ctx["folders"],
            asset_class="standard_prop",
        )


@when("refresh_texture_imports runs twice")
def _refresh_twice(ctx: dict[str, Any]) -> None:
    godot = FinalizeGodot(ctx["game"])
    ctx["godot"] = godot
    ctx["first"] = refresh_texture_imports(ctx["tmp"], runner=godot)
    ctx["second"] = refresh_texture_imports(ctx["tmp"], runner=godot)


@when("refresh_texture_imports runs")
def _refresh_once(ctx: dict[str, Any]) -> None:
    refresh_texture_imports(ctx["tmp"], runner=FinalizeGodot(ctx["game"]))


@then(
    "BC, ORM, and BC_Red have compress/mode=2, high_quality=false, normal_map=0, and mipmaps=true"
)
def _check_color_orm(ctx: dict[str, Any]) -> None:
    for folder in ctx["folders"].values():
        for name in ("T_Crate_Body_BC.png", "T_Crate_Body_ORM.png", "T_Crate_Body_BC_Red.png"):
            cfg = _cfg(folder / name)
            assert cfg[("params", "compress/mode")] == "2"
            assert cfg[("params", "compress/high_quality")] == "false"
            assert cfg[("params", "compress/normal_map")] == "0"
            assert cfg[("params", "mipmaps/generate")] == "true"


@then("N has compress/mode=2, high_quality=false, normal_map=1, and mipmaps=true")
def _check_normal(ctx: dict[str, Any]) -> None:
    for folder in ctx["folders"].values():
        cfg = _cfg(folder / "T_Crate_Body_N.png")
        assert cfg[("params", "compress/mode")] == "2"
        assert cfg[("params", "compress/high_quality")] == "false"
        assert cfg[("params", "compress/normal_map")] == "1"
        assert cfg[("params", "mipmaps/generate")] == "true"


@then("project.godot enables import_s3tc_bptc and import_etc2_astc")
def _check_project_keys(ctx: dict[str, Any]) -> None:
    cfg = parse_config((ctx["game"] / "project.godot").read_text(encoding="utf-8"))
    for key, value in VRAM_FORMAT_KEYS.items():
        assert cfg[key] == value


@then("Godot re-imports once so the extracted copies have VRAM compression and normal_map=1 on N")
def _check_extracted(ctx: dict[str, Any]) -> None:
    assert ctx["godot"].count("--import") == 2
    for folder in ctx["folders"].values():
        bc = _cfg(folder / "Crate_T_Crate_Body_BC.png")
        nrm = _cfg(folder / "Crate_T_Crate_Body_N.png")
        assert bc[("params", "compress/mode")] == "2"
        assert bc[("params", "compress/normal_map")] == "0"
        assert nrm[("params", "compress/mode")] == "2"
        assert nrm[("params", "compress/normal_map")] == "1"


@then("layer textures are VRAM-compressed with normal_map=1 on N")
def _check_terrain_layers(ctx: dict[str, Any]) -> None:
    for folder in ctx["folders"].values():
        for bc in folder.glob("T_*_BC.png"):
            assert _cfg(bc)[("params", "compress/mode")] == "2"
        for nrm in folder.glob("T_*_N.png"):
            assert _cfg(nrm)[("params", "compress/normal_map")] == "1"


@then("Splat and Height keep Lossless mode with mipmaps off")
def _check_terrain_data(ctx: dict[str, Any]) -> None:
    for folder in ctx["folders"].values():
        for name in ("T_Hills_Splat.png", "T_Hills_Height.png"):
            cfg = _cfg(folder / name)
            assert cfg[("params", "compress/mode")] == "0"
            assert cfg[("params", "mipmaps/generate")] == "false"


@then(
    "the first run compresses Crate textures, leaves UI icon .import byte-identical, and runs Godot once"
)
def _check_first_refresh(ctx: dict[str, Any]) -> None:
    assert ctx["first"]["imported"] is True
    assert ctx["godot"].count("--import") == 1
    assert ctx["ui_import"].read_text(encoding="utf-8") == ctx["ui_text"]


@then("the second run reports no changes and skips Godot")
def _check_second_refresh(ctx: dict[str, Any]) -> None:
    assert ctx["second"] == {"changed_textures": [], "project_updated": False, "imported": False}
    assert ctx["godot"].count("--import") == 1


@then("the four compression keys are restored and the custom key keeps its value")
def _check_preserved_key(ctx: dict[str, Any]) -> None:
    cfg = _cfg(ctx["edited"])
    assert cfg[("params", "compress/mode")] == "2"
    assert cfg[("params", "compress/high_quality")] == "false"
    assert cfg[("params", "compress/normal_map")] == "1"
    assert cfg[("params", "mipmaps/generate")] == "true"
    assert cfg[("params", "process/size_limit")] == "512"
