"""BDD tests for material-variants cache invalidation in import_godot (#333)."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.pipeline import STEP_ORDER, FinalizeClients, FinalizeRequest, finalize
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot

FEATURE = "material_variants_cache.feature"
RED = {"name": "Red", "material": "M_Crate_Body", "base_color": "Red.png"}
BLUE = {"name": "Blue", "material": "M_Crate_Body", "parameters": {"Tint": [0.2, 0.4, 1.0]}}
RED_ENTRY = {
    "name": "Red",
    "material": "M_Crate_Body",
    "base_color": "T_Crate_Body_BC_Red.png",
    "parameters": {},
}
BLUE_ENTRY = {
    "name": "Blue",
    "material": "M_Crate_Body",
    "base_color": None,
    "parameters": {"Tint": [0.2, 0.4, 1.0, 1.0]},
}


class _VariantRunner(FakeStepRunner):
    def __init__(self, request: FinalizeRequest, entries: list[dict[str, Any]]) -> None:
        super().__init__(request)
        self._entries = entries

    def _sidecar(self) -> dict[str, Any]:
        if not self._entries:
            return {}
        return {"material_variants": {"desktop": self._entries, "mobile": self._entries}}


def _png(path: Path, rgb: tuple[int, int, int]) -> None:
    size = 8
    raw = (b"\x00" + bytes(rgb) * size) * size

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw))
    path.write_bytes(data + chunk(b"IEND", b""))


def _write_decl(path: Path, variants: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps({"material_variants": variants}), encoding="utf-8")


@pytest.fixture()
def ctx(tmp_path: Path) -> dict[str, Any]:
    blend = tmp_path / "Crate.blend"
    blend.write_bytes(b"authored")
    export_root = tmp_path / "game" / "assets"
    return {
        "tmp": tmp_path,
        "blend": blend,
        "export_root": export_root,
        "desktop": export_root / "Props" / "Crate" / "Desktop",
        "mobile": export_root / "Props" / "Crate" / "Mobile",
        "decl": tmp_path / "Crate.material-variants.json",
        "png": tmp_path / "Red.png",
        "job_n": 0,
    }


def _run(ctx: dict[str, Any], decl: Path | None, entries: list[dict[str, Any]]) -> None:
    ctx["job_n"] += 1
    req = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=ctx["export_root"],
        blend=ctx["blend"],
        material_variants_path=decl,
    )
    result = finalize(
        req,
        steps=STEP_ORDER,
        force=False,
        cache_dir=ctx["tmp"] / "cache",
        job_dir=ctx["tmp"] / "jobs" / f"job-{ctx['job_n']}",
        runner=_VariantRunner(req, entries),
        clients=FinalizeClients(godot=FinalizeGodot(ctx["export_root"])),
    )
    ctx["hits"] = {step.step: step.cache_hit for step in result.steps}
    ctx["imported"] = next(step.outputs for step in result.steps if step.step == "import_godot")


@scenario(
    FEATURE,
    "Adding a material-variants declaration reruns import_godot and keeps bake cached (AC1, AC5)",
)
def test_ac1_add_declaration() -> None:
    pass


@scenario(
    FEATURE,
    "Changing the declaration updates variant materials without re-baking (AC2, AC5)",
)
def test_ac2_change_declaration() -> None:
    pass


@scenario(
    FEATURE,
    "Changing a declared base_color texture byte reruns import_godot (AC3, AC5)",
)
def test_ac3_change_texture_byte() -> None:
    pass


@scenario(
    FEATURE,
    "Removing the declaration deletes variant materials without re-baking (AC4, AC5)",
)
def test_ac4_remove_declaration() -> None:
    pass


@scenario(
    FEATURE,
    "An unchanged declaration is a full whole-step cache hit (AC6)",
)
def test_ac6_unchanged_full_hit() -> None:
    pass


@given("Crate is finalized through import_godot with no material-variants declaration")
def given_no_decl(ctx: dict[str, Any]) -> None:
    _run(ctx, None, [])


@given("Crate is finalized through import_godot with the Red variant")
def given_red_variant(ctx: dict[str, Any]) -> None:
    _png(ctx["png"], (10, 10, 10))
    _write_decl(ctx["decl"], [RED])
    _run(ctx, ctx["decl"], [RED_ENTRY])


@when("a declaration with the Red variant is added and finalize runs without force")
def when_add_red(ctx: dict[str, Any]) -> None:
    _png(ctx["png"], (10, 10, 10))
    _write_decl(ctx["decl"], [RED])
    _run(ctx, ctx["decl"], [RED_ENTRY])


@when("the declaration changes to the Blue variant and finalize runs without force")
def when_change_to_blue(ctx: dict[str, Any]) -> None:
    _write_decl(ctx["decl"], [BLUE])
    _run(ctx, ctx["decl"], [BLUE_ENTRY])


@when("only the bytes of Red.png change and finalize runs without force")
def when_change_red_png(ctx: dict[str, Any]) -> None:
    _png(ctx["png"], (200, 20, 20))
    _run(ctx, ctx["decl"], [RED_ENTRY])


@when("the declaration file is deleted and finalize runs without force")
def when_delete_decl(ctx: dict[str, Any]) -> None:
    ctx["decl"].unlink()
    _run(ctx, None, [])


@when("finalize runs again without force and nothing changed")
def when_rerun_unchanged(ctx: dict[str, Any]) -> None:
    _run(ctx, ctx["decl"], [RED_ENTRY])


@then("bake and variants are cache hits while validate, export, and import_godot re-run")
def then_add_steps(ctx: dict[str, Any]) -> None:
    hits = ctx["hits"]
    assert hits["bake"] is True
    assert hits["variants"] is True
    assert hits["validate"] is False
    assert hits["export"] is False
    assert hits["import_godot"] is False


@then("M_Crate_Body_Red.tres exists in Desktop and Mobile and is listed in material_variants")
def then_red_tres_exists(ctx: dict[str, Any]) -> None:
    assert (ctx["desktop"] / "M_Crate_Body_Red.tres").is_file()
    assert (ctx["mobile"] / "M_Crate_Body_Red.tres").is_file()
    assert len(ctx["imported"]["imports"]["Desktop"]["material_variants"]) == 1
    assert len(ctx["imported"]["imports"]["Mobile"]["material_variants"]) == 1


@then("bake and variants are cache hits while import_godot re-runs")
def then_bake_hit_import_runs(ctx: dict[str, Any]) -> None:
    hits = ctx["hits"]
    assert hits["bake"] is True
    assert hits["variants"] is True
    assert hits["import_godot"] is False


@then("M_Crate_Body_Blue.tres replaces M_Crate_Body_Red.tres in Desktop and Mobile")
def then_blue_replaces_red(ctx: dict[str, Any]) -> None:
    assert not (ctx["desktop"] / "M_Crate_Body_Red.tres").exists()
    assert not (ctx["mobile"] / "M_Crate_Body_Red.tres").exists()
    assert (ctx["desktop"] / "M_Crate_Body_Blue.tres").is_file()
    assert (ctx["mobile"] / "M_Crate_Body_Blue.tres").is_file()


@then("no variant .tres remains in Desktop or Mobile and material_variants is empty")
def then_no_tres(ctx: dict[str, Any]) -> None:
    assert list(ctx["desktop"].glob("M_*.tres")) == []
    assert list(ctx["mobile"].glob("M_*.tres")) == []
    assert ctx["imported"]["imports"]["Desktop"]["material_variants"] == []
    assert ctx["imported"]["imports"]["Mobile"]["material_variants"] == []


@then("validate, bake, variants, export, reimport, and import_godot are cache hits")
def then_all_whole_steps_hit(ctx: dict[str, Any]) -> None:
    for name in ("validate", "bake", "variants", "export", "reimport", "import_godot"):
        assert ctx["hits"][name] is True
