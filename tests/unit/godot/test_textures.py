"""Unit tests for ``godot.textures``, MCP ``refresh_texture_imports``, and CLI (#329)."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from nmg_game_dev.finalize import __main__ as finalize_cli
from nmg_game_dev.finalize.mcp_tools import refresh_texture_imports as mcp_refresh
from nmg_game_dev.godot import binary as godot_binary
from nmg_game_dev.godot.presets import render_export_presets
from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.godot.textures import (
    COLOR_ORM_PARAMS,
    LOSSLESS_PARAMS,
    NORMAL_PARAMS,
    TEXTURE_SETTINGS_VERSION,
    VRAM_FORMAT_KEYS,
    classify_texture,
    ensure_vram_format_keys,
    import_settings_path,
    refresh_texture_imports,
    write_texture_import,
)
from nmg_game_dev.onboard.godot import ensure_godot_project, render_project
from nmg_game_dev.pipeline.errors import PipelineError
from nmg_game_dev.pipeline.request import FinalizeRequest
from nmg_game_dev.pipeline.steps import _COLLISION_VERSION, _STEP_VERSION, settings_hash
from tests.finalize_fakes import FinalizeGodot


def _make_consumer(root: Path, *, vram_keys: bool = False) -> Path:
    game = root / "game"
    game.mkdir(parents=True, exist_ok=True)
    text = 'config_version=5\n\n[application]\n\nconfig/name="Demo"\n'
    if vram_keys:
        text += (
            "\n[rendering]\n\n"
            "textures/vram_compression/import_s3tc_bptc=true\n"
            "textures/vram_compression/import_etc2_astc=true\n"
        )
    (game / "project.godot").write_text(text, encoding="utf-8")
    return game


def _seed_asset(
    game: Path,
    category: str,
    name: str,
    *,
    terrain: bool = False,
    textures: tuple[str, ...] = (),
) -> Path:
    folder = game / "assets" / category / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "nmg-variants.json").write_text(
        json.dumps(
            {"name": name, "class": "terrain" if terrain else "standard_prop", "terrain": terrain}
        ),
        encoding="utf-8",
    )
    for variant in ("Desktop", "Mobile"):
        vdir = folder / variant
        vdir.mkdir(exist_ok=True)
        (vdir / f"{name}.glb").write_bytes(b"glb")
        for tex in textures:
            (vdir / tex).write_bytes(b"png")
    return folder


def test_classify_texture_handles_contract_extracted_and_terrain_names() -> None:
    stems = {"Crate"}
    assert classify_texture(Path("T_Crate_Body_BC.png"), glb_stems=stems) == COLOR_ORM_PARAMS
    assert classify_texture(Path("T_Crate_Body_BC_Red.png"), glb_stems=stems) == COLOR_ORM_PARAMS
    assert classify_texture(Path("T_Crate_Body_ORM.png"), glb_stems=stems) == COLOR_ORM_PARAMS
    assert classify_texture(Path("T_Crate_Body_N.png"), glb_stems=stems) == NORMAL_PARAMS
    assert classify_texture(Path("Crate_T_Crate_Body_BC.png"), glb_stems=stems) == COLOR_ORM_PARAMS
    assert classify_texture(Path("Crate_T_Crate_Body_N.png"), glb_stems=stems) == NORMAL_PARAMS
    assert classify_texture(Path("notes.png"), glb_stems=stems) is None
    assert classify_texture(Path("T_Crate_Body_BC.txt"), glb_stems=stems) is None

    terrain_stems = {"Valley_Chunk_0_0"}
    assert (
        classify_texture(Path("T_Valley_Grass_N.png"), glb_stems=terrain_stems, is_terrain=True)
        == NORMAL_PARAMS
    )
    assert (
        classify_texture(
            Path("Valley_Chunk_0_0_T_Valley_Grass_BC.png"),
            glb_stems=terrain_stems,
            is_terrain=True,
        )
        == COLOR_ORM_PARAMS
    )
    assert (
        classify_texture(Path("T_Valley_Splat.png"), glb_stems=terrain_stems, is_terrain=True)
        == LOSSLESS_PARAMS
    )
    assert (
        classify_texture(Path("T_Valley_Height.png"), glb_stems=terrain_stems, is_terrain=True)
        == LOSSLESS_PARAMS
    )


def test_write_texture_import_overwrites_owned_keys_and_preserves_others(tmp_path: Path) -> None:
    tex = tmp_path / "T_Crate_Body_N.png"
    tex.write_bytes(b"png")
    settings = import_settings_path(tex)
    settings.write_text(
        "[remap]\n\n"
        'importer="texture"\n'
        'uid="uid://keep123"\n\n'
        "[params]\n\n"
        "compress/mode=0\n"
        "compress/high_quality=true\n"
        "compress/normal_map=0\n"
        "mipmaps/generate=false\n"
        "process/hdr_clamp_exposure=true\n",
        encoding="utf-8",
    )

    assert write_texture_import(tex, NORMAL_PARAMS) is True
    parsed = parse_config(settings.read_text(encoding="utf-8"))
    assert parsed[("remap", "uid")] == '"uid://keep123"'
    assert parsed[("params", "compress/mode")] == "2"
    assert parsed[("params", "compress/high_quality")] == "false"
    assert parsed[("params", "compress/normal_map")] == "1"
    assert parsed[("params", "mipmaps/generate")] == "true"
    assert parsed[("params", "process/hdr_clamp_exposure")] == "true"
    assert write_texture_import(tex, NORMAL_PARAMS) is False


def test_ensure_vram_format_keys_and_onboarding_and_web_preset(tmp_path: Path) -> None:
    game = _make_consumer(tmp_path)
    assert ensure_vram_format_keys(game) is True
    parsed = parse_config((game / "project.godot").read_text(encoding="utf-8"))
    for key, value in VRAM_FORMAT_KEYS.items():
        assert parsed[key] == value
    assert parsed[("application", "config/name")] == '"Demo"'
    assert ensure_vram_format_keys(game) is False

    rendered = parse_config(render_project("Game"))
    for key, value in VRAM_FORMAT_KEYS.items():
        assert rendered[key] == value
    assert ("importer_defaults", "texture") not in rendered

    presets = parse_config(render_export_presets("Game"))
    assert presets[("preset.4.options", "vram_texture_compression/for_mobile")] == "true"

    onboard_path = tmp_path / "onboard" / "project.godot"
    onboard_path.parent.mkdir()
    onboard_path.write_text(
        'config_version=5\n\n[application]\n\nconfig/name="X"\n', encoding="utf-8"
    )
    step = ensure_godot_project("godot_project", onboard_path, "X", refresh=False)
    assert step.status == "refreshed"
    onboarded = parse_config(onboard_path.read_text(encoding="utf-8"))
    for key, value in VRAM_FORMAT_KEYS.items():
        assert onboarded[key] == value


def test_refresh_all_subset_idempotent_and_leaves_ui_untouched(tmp_path: Path) -> None:
    game = _make_consumer(tmp_path)
    _seed_asset(
        game,
        "Props",
        "Crate",
        textures=("T_Crate_Body_BC.png", "T_Crate_Body_N.png", "T_Crate_Body_BC_Red.png"),
    )
    _seed_asset(
        game,
        "Terrain",
        "Hills",
        terrain=True,
        textures=("T_Hills_Grass_BC.png", "T_Hills_Splat.png", "T_Hills_Height.png"),
    )
    ui_dir = game / "assets" / "UI" / "Icons"
    ui_dir.mkdir(parents=True)
    (ui_dir / "T_Coin.png").write_bytes(b"png")
    ui_import = ui_dir / "T_Coin.png.import"
    ui_original = '[remap]\n\nimporter="texture"\n\n[params]\n\ncompress/mode=0\n'
    ui_import.write_text(ui_original, encoding="utf-8")

    godot = FinalizeGodot(game)
    # Subset refresh touches only Crate.
    subset = refresh_texture_imports(
        tmp_path,
        assets=[{"category": "Props", "collection": "Crate"}],
        runner=godot,
    )
    assert subset["imported"] is True
    assert subset["project_updated"] is True
    assert len(subset["changed_textures"]) == 6
    assert all("Props/Crate/" in path for path in subset["changed_textures"])
    assert godot.count("--import") == 1
    assert ui_import.read_text(encoding="utf-8") == ui_original

    # Full refresh updates Hills (keeping Splat/Height lossless).
    full = refresh_texture_imports(tmp_path, runner=godot)
    assert full["imported"] is True
    assert full["project_updated"] is False
    assert len(full["changed_textures"]) == 6
    assert godot.count("--import") == 2
    splat = parse_config(
        (game / "assets" / "Terrain" / "Hills" / "Desktop" / "T_Hills_Splat.png.import").read_text(
            encoding="utf-8"
        )
    )
    assert splat[("params", "compress/mode")] == "0"
    assert splat[("params", "mipmaps/generate")] == "false"
    assert ui_import.read_text(encoding="utf-8") == ui_original

    # Second run is an idempotent no-op that does not start Godot.
    noop = refresh_texture_imports(tmp_path, runner=godot)
    assert noop == {"changed_textures": [], "project_updated": False, "imported": False}
    assert godot.count("--import") == 2


def test_refresh_error_codes_match_between_mcp_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Missing project.godot
    res_missing = mcp_refresh(project=str(tmp_path))
    assert res_missing["error"]["code"] == "import_godot.project_missing"
    out, err = io.StringIO(), io.StringIO()
    code = finalize_cli.main(
        ["refresh_texture_imports", "--project", str(tmp_path), "--json"], stdout=out, stderr=err
    )
    assert code == finalize_cli.EXIT_PREREQUISITE
    assert json.loads(out.getvalue())["error"]["code"] == "import_godot.project_missing"

    # Missing Godot binary
    game = _make_consumer(tmp_path)
    _seed_asset(game, "Props", "Crate", textures=("T_Crate_Body_BC.png",))
    monkeypatch.delenv("GODOT_BIN", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    monkeypatch.setattr(godot_binary, "DEFAULT_GODOT_APP_BINARY", tmp_path / "no-godot")
    res_no_godot = mcp_refresh(project=str(tmp_path))
    assert res_no_godot["error"]["code"] == "godot.not_found"

    # Import failure
    failing = FinalizeGodot(game, import_errors=True)
    res_fail = mcp_refresh(project=str(tmp_path), godot=failing)
    assert res_fail["error"]["code"] == "import_godot.import_failed"


def test_import_godot_settings_hash_invalidates_pre_texture_settings_entries(
    tmp_path: Path,
) -> None:
    from nmg_game_dev.pipeline.steps import _TEXTURE_SETTINGS_VERSION

    assert _TEXTURE_SETTINGS_VERSION == TEXTURE_SETTINGS_VERSION
    blend = tmp_path / "crate.blend"
    blend.write_bytes(b"x")
    request = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "game" / "assets",
        blend=blend,
    )
    pre_329 = {
        "step": "import_godot",
        "version": _STEP_VERSION,
        "collection": request.collection,
        "category": request.category,
        "asset_class": request.asset_class,
        "export_root": str(request.export_root),
        "collision_version": _COLLISION_VERSION,
    }
    pre_key = hashlib.sha256(json.dumps(pre_329, sort_keys=True).encode()).hexdigest()
    assert settings_hash("import_godot", request, "budgets") != pre_key
    with pytest.raises(PipelineError):
        refresh_texture_imports(tmp_path, assets=[{"category": "Props"}])
