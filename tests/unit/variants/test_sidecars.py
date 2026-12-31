"""Unit tests for ``variants_core/sidecars.py`` collision persistence (#391 FR4)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

_SIDECARS_PATH = (
    Path(__file__).resolve().parents[3]
    / "plugins"
    / "nmg-game-dev-blender-addon"
    / "variants_core"
    / "sidecars.py"
)


def _load_sidecars() -> ModuleType:
    spec = importlib.util.spec_from_file_location("nmg_sidecars_under_test", _SIDECARS_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _exported() -> dict[str, Any]:
    return {
        "rigged": False,
        "desktop_texture_bytes": 100,
        "mobile_texture_bytes": 50,
        "meshes": {
            "Desktop": [{"name": "SM_Lowboy", "tris": 100, "material_slots": 1}],
            "Mobile": [{"name": "SM_Lowboy", "tris": 40, "material_slots": 1}],
        },
    }


def _metrics() -> dict[str, Any]:
    return {
        "desktop": {"tris": 100, "max_texture_px": 1024, "materials": 1},
        "mobile": {"tris": 40, "max_texture_px": 512, "materials": 1},
    }


def test_sidecars_omit_collision_when_not_overridden(tmp_path: Path) -> None:
    sidecars = _load_sidecars()
    payload = sidecars.mesh_payload(
        collection="Lowboy",
        category="Vehicles",
        asset_class="hero_prop",
        budget={"tris": 10000, "max_texture_px": 2048, "materials": 2},
        metrics=_metrics(),
        exported=_exported(),
    )
    assert "collision" not in payload
    assets = sidecars.write_sidecars(tmp_path / "Vehicles" / "Lowboy", payload)
    variants_doc = json.loads(
        (tmp_path / "Vehicles" / "Lowboy" / "nmg-variants.json").read_text(encoding="utf-8")
    )
    assert "collision" not in variants_doc
    for path in assets.values():
        assert "collision" not in json.loads(path.read_text(encoding="utf-8"))


def test_sidecars_persist_explicit_collision_override(tmp_path: Path) -> None:
    sidecars = _load_sidecars()
    payload = sidecars.mesh_payload(
        collection="Lowboy",
        category="Vehicles",
        asset_class="hero_prop",
        budget={"tris": 10000, "max_texture_px": 2048, "materials": 2},
        metrics=_metrics(),
        exported=_exported(),
        collision="none",
    )
    assert payload["collision"] == "none"
    assets = sidecars.write_sidecars(tmp_path / "Vehicles" / "Lowboy", payload)
    variants_doc = json.loads(
        (tmp_path / "Vehicles" / "Lowboy" / "nmg-variants.json").read_text(encoding="utf-8")
    )
    assert variants_doc["collision"] == "none"
    for path in assets.values():
        assert json.loads(path.read_text(encoding="utf-8"))["collision"] == "none"
