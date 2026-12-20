"""Regression tests for #308: /convert-to-godot honors the project's nmg-budgets.json.

Covers AC1–AC4 without touching ``tests/unit/convert/test_runner.py`` or launching Blender/Godot.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from nmg_game_dev.convert import runner as convert_runner
from nmg_game_dev.convert.plan import AssetItem
from nmg_game_dev.finalize.service import build_request
from nmg_game_dev.pipeline.errors import PipelineError
from nmg_game_dev.pipeline.request import FinalizeRequest

BUDGETS_MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "plugins"
    / "nmg-game-dev-blender-addon"
    / "utils"
    / "budgets.py"
)


def _load_budgets() -> ModuleType:
    spec = importlib.util.spec_from_file_location("nmg_budgets_under_test", BUDGETS_MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_asset(root: Path, name: str = "HeroStatue", asset_class: str = "hero_prop") -> AssetItem:
    blend = root / "SourceArt" / "Props" / f"{name}.blend"
    blend.parent.mkdir(parents=True, exist_ok=True)
    blend.write_bytes(b"blend")
    return AssetItem("Props", name, asset_class, blend)


def _isolate_cwd(monkeypatch: pytest.MonkeyPatch, other_dir: Path) -> None:
    other_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(other_dir)


def test_ac1_convert_passes_project_budgets_file_from_another_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#308 AC1: convert resolves <root>/nmg-budgets.json even when cwd is elsewhere."""
    project = tmp_path / "project"
    other = tmp_path / "elsewhere"
    _isolate_cwd(monkeypatch, other)
    budgets_file = project / "nmg-budgets.json"
    budgets_file.parent.mkdir(parents=True)
    budgets_file.write_text(json.dumps({"hero_prop": {"tris": 40000}}) + "\n", encoding="utf-8")
    item = _make_asset(project)
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)
    convert_runner.default_finalize(item, project / "game" / "assets")

    assert len(captured) == 2
    for request in captured:
        assert request.budgets_path == budgets_file


def test_ac2_convert_leaves_budgets_path_none_when_project_has_no_override_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#308 AC2: missing project nmg-budgets.json yields None, ignoring an unrelated cwd file."""
    project = tmp_path / "project"
    other = tmp_path / "elsewhere"
    _isolate_cwd(monkeypatch, other)
    # An unrelated nmg-budgets.json in cwd must NOT leak into the converted project.
    (other / "nmg-budgets.json").write_text(
        json.dumps({"hero_prop": {"tris": 99999}}) + "\n", encoding="utf-8"
    )
    item = _make_asset(project)
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)
    convert_runner.default_finalize(item, project / "game" / "assets")

    assert len(captured) == 2
    for request in captured:
        assert request.budgets_path is None


def test_ac3_hero_prop_override_allows_38216_tris_while_default_fails_budget_unreachable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#308 AC3: 38,216 tris passes with hero_prop.tris=40000 and fails the 10,000-tri default."""
    budgets = _load_budgets()
    mesh_tris = 38_216
    project = tmp_path / "project"
    other = tmp_path / "elsewhere"
    _isolate_cwd(monkeypatch, other)
    item = _make_asset(project, name="GrandArch", asset_class="hero_prop")

    def fake_finalize(request: FinalizeRequest) -> dict[str, int]:
        limit = budgets.resolve_budget(
            request.asset_class, budgets_path=request.budgets_path, variant="mobile"
        )["tris"]
        if mesh_tris > limit:
            raise PipelineError(
                code="variants.budget_unreachable",
                message=f"Mobile mesh has {mesh_tris} tris > {limit} limit.",
                remediation="Raise the Mobile tris budget in nmg-budgets.json.",
                stage="variants",
            )
        return {"tris": mesh_tris, "limit": limit}

    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", fake_finalize)

    # Without nmg-budgets.json: contract default (10,000 tris) fails variants.budget_unreachable.
    with pytest.raises(PipelineError) as caught:
        convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)
    assert caught.value.code == "variants.budget_unreachable"
    assert "38216" in caught.value.message and "10000" in caught.value.message

    # With nmg-budgets.json override (40,000 tris): same 38,216-tri mesh passes.
    (project / "nmg-budgets.json").write_text(
        json.dumps({"hero_prop": {"tris": 40000}}) + "\n", encoding="utf-8"
    )
    outcome = convert_runner.default_finalize(
        item, project / "game" / "assets", project_dir=project
    )
    assert outcome == {"tris": 38_216, "limit": 40_000}


def test_ac4_convert_matches_finalize_service_budgets_resolution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#308 AC4: convert and build_request resolve identical budgets_path for the same project."""
    project = tmp_path / "project"
    other = tmp_path / "elsewhere"
    _isolate_cwd(monkeypatch, other)
    item = _make_asset(project)
    captured: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured.append)

    for with_override in (False, True):
        if with_override:
            (project / "nmg-budgets.json").write_text(
                json.dumps({"hero_prop": {"tris": 40000}}) + "\n", encoding="utf-8"
            )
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
        assert captured[0].budgets_path == direct.budgets_path
