"""BDD step bindings for ``tests/bdd/features/single_texture_import.feature`` (#332)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.godot.import_asset import import_variants
from nmg_game_dev.godot.project import parse_config
from nmg_game_dev.pipeline.errors import PipelineError
from tests.finalize_fakes import FinalizeGodot
from tests.unit.godot.test_single_texture_import import _png_bytes, _setup_crate


@scenario(
    "single_texture_import.feature",
    "Fresh import uses sibling T_*.png files with VRAM compression and no extracted copies",
)
def test_ac1_ac2_ac8_ac9_fresh_single_import() -> None:
    pass


@scenario(
    "single_texture_import.feature",
    "A material pointing to an extracted copy or embedded image fails with import_godot.mismatch",
)
def test_ac3_mismatch_on_extracted_copy() -> None:
    pass


@scenario(
    "single_texture_import.feature",
    "A missing T_*.png fails with import_godot.texture_missing before changing the project",
)
def test_ac4_missing_texture_before_write() -> None:
    pass


@scenario(
    "single_texture_import.feature",
    "Re-finalizing removes only legacy extracted copies and a repeat import removes nothing",
)
def test_ac5_ac6_ac11_cleanup_and_idempotence() -> None:
    pass


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"root": tmp_path}


@given("a mesh asset whose Desktop and Mobile .glb files reference sibling T_*.png textures")
def given_asset(ctx: dict[str, Any]) -> None:
    folders, _ = _setup_crate(ctx["root"], external=True)
    ctx["folders"] = folders


@given("a mesh asset whose Mobile folder is missing T_Crate_Body_N.png")
def given_missing(ctx: dict[str, Any]) -> None:
    folders, _ = _setup_crate(ctx["root"], external=True, omit_texture="T_Crate_Body_N.png")
    ctx["folders"] = folders


@given("a mesh asset whose variant folders contain legacy extracted copies and unrelated files")
def given_legacy_copies(ctx: dict[str, Any]) -> None:
    folders, _ = _setup_crate(ctx["root"], external=True)
    for folder in folders.values():
        (folder / "Crate_T_Crate_Body_BC.png").write_bytes(b"old")
        (folder / "Crate_T_Crate_Body_BC.png.import").write_text(
            '[remap]\nimporter="texture"\n', "utf-8"
        )
        (folder / "Crate_Photo.png").write_bytes(_png_bytes((5, 10, 15)))
    ctx["folders"] = folders


@when("import_godot runs on the asset")
def when_import(ctx: dict[str, Any]) -> None:
    godot = FinalizeGodot(ctx["root"])
    ctx["godot"] = godot
    try:
        ctx["result"] = import_variants(
            godot, ctx["root"], name="Crate", variant_dirs=ctx["folders"]
        )
    except PipelineError as error:
        ctx["error"] = error


@when("the asset probe reports an extracted copy instead of the sibling T_*.png")
def when_probe_reports_extracted(ctx: dict[str, Any]) -> None:
    def _tamper(mats: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated = [{**m, "textures": dict(m["textures"])} for m in mats]
        updated[0]["textures"]["albedo"] = (
            "res://assets/Props/Crate/Mobile/Crate_T_Crate_Body_BC.png"
        )
        return updated

    godot = FinalizeGodot(ctx["root"], material_edits={"Mobile": _tamper})
    ctx["godot"] = godot
    try:
        ctx["result"] = import_variants(
            godot, ctx["root"], name="Crate", variant_dirs=ctx["folders"]
        )
    except PipelineError as error:
        ctx["error"] = error


@when("import_godot runs twice on the asset")
def when_import_twice(ctx: dict[str, Any]) -> None:
    godot = FinalizeGodot(ctx["root"])
    ctx["godot"] = godot
    ctx["first"] = import_variants(godot, ctx["root"], name="Crate", variant_dirs=ctx["folders"])
    ctx["second"] = import_variants(godot, ctx["root"], name="Crate", variant_dirs=ctx["folders"])


@then("neither variant folder holds an extracted copy and every material uses its sibling T_*.png")
def then_no_extracted(ctx: dict[str, Any]) -> None:
    for variant in ("Desktop", "Mobile"):
        folder = ctx["folders"][variant]
        assert not [p for p in folder.iterdir() if p.name.startswith("Crate_T_")]
        tex = ctx["result"][variant]["textures"]["Crate"][0]["textures"]
        assert tex["albedo"] == f"res://assets/Props/Crate/{variant}/T_Crate_Body_BC.png"
        assert tex["normal"] == f"res://assets/Props/Crate/{variant}/T_Crate_Body_N.png"
        assert tex["roughness"] == f"res://assets/Props/Crate/{variant}/T_Crate_Body_ORM.png"


@then("every T_*.png keeps its VRAM compression and normal-map import settings")
def then_vram_settings(ctx: dict[str, Any]) -> None:
    for folder in ctx["folders"].values():
        for name, normal in (
            ("T_Crate_Body_BC.png", "0"),
            ("T_Crate_Body_N.png", "1"),
            ("T_Crate_Body_ORM.png", "0"),
        ):
            parsed = parse_config((folder / f"{name}.import").read_text("utf-8"))
            assert parsed[("params", "compress/mode")] == "2"
            assert parsed[("params", "compress/normal_map")] == normal
            assert parsed[("params", "mipmaps/generate")] == "true"


@then(
    "import_godot fails with import_godot.mismatch naming the variant, mesh, material, and texture"
)
def then_mismatch(ctx: dict[str, Any]) -> None:
    err: PipelineError = ctx["error"]
    assert err.code == "import_godot.mismatch"
    for needle in ("Mobile", "Crate", "M_Crate_Body", "albedo"):
        assert needle in err.message


@then(
    "it fails with import_godot.texture_missing naming Mobile and T_Crate_Body_N.png "
    "without running Godot"
)
def then_missing(ctx: dict[str, Any]) -> None:
    err: PipelineError = ctx["error"]
    assert err.code == "import_godot.texture_missing"
    assert "Mobile" in err.message
    assert "T_Crate_Body_N.png" in err.message
    assert ctx["godot"].calls == []


@then("the first run deletes only the legacy extracted copies and lists them in removed_files")
def then_first_cleanup(ctx: dict[str, Any]) -> None:
    for variant in ("Desktop", "Mobile"):
        folder = ctx["folders"][variant]
        assert len(ctx["first"][variant]["removed_files"]) == 2
        assert not (folder / "Crate_T_Crate_Body_BC.png").exists()
        assert not (folder / "Crate_T_Crate_Body_BC.png.import").exists()
        assert (folder / "Crate_Photo.png").exists()
        assert (folder / "T_Crate_Body_BC.png").exists()


@then("the second run removes no file while preserving all contract and unrelated files")
def then_second_noop(ctx: dict[str, Any]) -> None:
    for variant in ("Desktop", "Mobile"):
        assert ctx["second"][variant]["removed_files"] == []
        assert (ctx["folders"][variant] / "Crate_Photo.png").exists()
        assert (ctx["folders"][variant] / "T_Crate_Body_BC.png").exists()
