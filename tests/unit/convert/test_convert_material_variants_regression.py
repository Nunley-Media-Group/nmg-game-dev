"""Regression tests for #317: /convert-to-godot applies material variants.

Covers AC1–AC4 without touching ``tests/unit/convert/test_runner.py`` or launching Blender/Godot.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from nmg_game_dev.convert import runner as convert_runner
from nmg_game_dev.convert.plan import AssetItem
from nmg_game_dev.finalize.service import build_request
from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, finalize
from nmg_game_dev.pipeline.steps import STEP_ORDER
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot

RED_DECLARATION = {"name": "Red", "material": "M_Hero_Body", "base_color": "Red.png"}
RED_SIDECAR = {
    "name": "Red",
    "material": "M_Hero_Body",
    "base_color": "T_Hero_Body_BC_Red.png",
    "parameters": {},
}


class _VariantExportRunner(FakeStepRunner):
    """Fake step runner that lists material variants when ``material_variants_path`` is set."""

    def _sidecar(self) -> dict[str, Any]:
        payload = super()._sidecar()
        if self.request.material_variants_path is not None:
            payload["material_variants"] = {
                "desktop": [dict(RED_SIDECAR)],
                "mobile": [dict(RED_SIDECAR)],
            }
        return payload


def _make_asset(
    root: Path, name: str = "Hero", *, with_declaration: bool = False
) -> tuple[AssetItem, Path | None]:
    folder = root / "SourceArt" / "Characters"
    folder.mkdir(parents=True, exist_ok=True)
    blend = folder / f"{name}.blend"
    blend.write_bytes(b"blend")
    declaration: Path | None = None
    if with_declaration:
        declaration = folder / f"{name}.material-variants.json"
        declaration.write_text(
            json.dumps({"schema": 1, "material_variants": [RED_DECLARATION]}),
            encoding="utf-8",
        )
        (folder / "Red.png").write_bytes(b"png")
    return AssetItem("Characters", name, "character", blend), declaration


def test_ac1_convert_resolves_declaration_beside_blend_as_absolute_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#317 AC1: <collection>.material-variants.json beside .blend is resolved and absolute."""
    project = tmp_path / "project"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(elsewhere)
    item, declaration = _make_asset(project, with_declaration=True)
    assert declaration is not None
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)

    assert len(captured) == 1
    assert captured[0].material_variants_path == declaration.resolve()
    assert captured[0].material_variants_path.is_absolute()


def test_ac2_convert_sets_material_variants_path_none_without_declaration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#317 AC2: absent declaration beside .blend yields material_variants_path = None."""
    project = tmp_path / "project"
    item, declaration = _make_asset(project, with_declaration=False)
    assert declaration is None
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)

    assert len(captured) == 1
    assert captured[0].material_variants_path is None


def test_ac3_convert_matches_finalize_service_material_variants_resolution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#317 AC3: convert and build_request resolve identical material_variants_path."""
    project = tmp_path / "project"
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    for with_declaration in (False, True):
        item, _ = _make_asset(project, name="Hero", with_declaration=with_declaration)
        captured.clear()
        convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)
        direct = build_request(
            collection=item.name,
            category=item.category,
            asset_class=item.asset_class,
            export_root=project / "game" / "assets",
            blend=item.source,
            root=project,
        )
        assert captured[0].material_variants_path == direct.material_variants_path


def test_ac4_convert_writes_per_variant_tres_materials_matching_direct_finalize(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#317 AC4: faked default_finalize produces M_Hero_Body_Red.tres in Desktop and Mobile."""
    project = tmp_path / "project"
    export_root = project / "game" / "assets"
    (project / "game").mkdir(parents=True)
    (project / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    item, declaration = _make_asset(project, name="Hero", with_declaration=True)
    assert declaration is not None

    def run_fake_finalize(request: FinalizeRequest) -> object:
        return finalize(
            request,
            steps=STEP_ORDER,
            force=False,
            cache_dir=tmp_path / "cache",
            job_dir=tmp_path / "jobs" / "convert-hero",
            runner=_VariantExportRunner(request),
            clients=FinalizeClients(godot=FinalizeGodot(project / "game")),
        )

    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", run_fake_finalize)

    convert_runner.default_finalize(item, export_root, project_dir=project)

    desktop_tres = export_root / "Characters" / "Hero" / "Desktop" / "M_Hero_Body_Red.tres"
    mobile_tres = export_root / "Characters" / "Hero" / "Mobile" / "M_Hero_Body_Red.tres"
    assert desktop_tres.is_file()
    assert mobile_tres.is_file()
    for path in (desktop_tres, mobile_tres):
        text = path.read_text(encoding="utf-8")
        assert text.startswith('[gd_resource type="StandardMaterial3D"')
        assert 'resource_name = "M_Hero_Body_Red"' in text
