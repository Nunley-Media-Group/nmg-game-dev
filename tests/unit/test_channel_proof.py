"""Offline unit tests for pure-NumPy channel proof helpers and shared material constants (#387)."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nmg_game_dev.pipeline.request import FinalizeRequest
from nmg_game_dev.pipeline.steps import _BAKE_VERSION, settings_hash

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ADDON = _REPO_ROOT / "plugins" / "nmg-game-dev-blender-addon"


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


channel_proof = _load("nmg_channel_proof_unit", _ADDON / "bake_core" / "channel_proof.py")
materials = _load("nmg_utils_materials_unit", _ADDON / "utils" / "materials.py")


def test_allowed_upstream_is_shared_between_inspect_and_variants() -> None:
    assert materials.ALLOWED_UPSTREAM == frozenset(
        {"TEX_IMAGE", "NORMAL_MAP", "SEPARATE_COLOR", "UVMAP", "REROUTE"}
    )
    assert materials.contract_texture_name("Lowboy", "Body", "BC") == "T_Lowboy_Body_BC"
    assert materials.CONTRACT_TEXTURE_RE.fullmatch("T_Lowboy_Body_ORM")
    assert not materials.CONTRACT_TEXTURE_RE.fullmatch("LowboySrc_BC")

    for rel in ("bake_core/inspect.py", "variants_core/textures.py"):
        tree = ast.parse((_ADDON / rel).read_text(encoding="utf-8"))
        imports = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "utils.materials"
        ]
        assert imports, f"{rel} must import ALLOWED_UPSTREAM from utils.materials"
        names = {alias.name for node in imports for alias in node.names}
        assert "ALLOWED_UPSTREAM" in names


def test_channel_stats_respects_alpha_and_explicit_mask() -> None:
    rgba = np.zeros((4, 4, 4), dtype=np.float32)
    rgba[:2, :, :3] = 0.5
    rgba[:2, :, 3] = 1.0
    stats = channel_proof.channel_stats(rgba)
    assert stats["mean"] == pytest.approx(0.5)
    assert stats["std"] == pytest.approx(0.0)

    mask = np.zeros((4, 4), dtype=bool)
    mask[0, 0] = True
    scalar = np.zeros((4, 4), dtype=np.float32)
    scalar[0, 0] = 0.75
    assert channel_proof.channel_stats(scalar, mask=mask)["mean"] == pytest.approx(0.75)

    empty = np.zeros((4, 4), dtype=bool)
    assert channel_proof.channel_stats(scalar, mask=empty) == {"mean": 0.0, "std": 0.0}


def test_is_flat_ao_boundaries_and_alpha_mask() -> None:
    assert channel_proof.is_flat_ao(np.ones((8, 8), dtype=np.float32)) is True
    assert channel_proof.is_flat_ao(np.full((8, 8), 0.995, dtype=np.float32)) is True
    assert channel_proof.is_flat_ao(np.full((8, 8), 0.994, dtype=np.float32)) is False

    # High variance fails the std < 0.01 condition even when mean >= 0.995.
    noisy = np.full((100,), 1.0, dtype=np.float32)
    noisy[0] = 0.5
    assert float(noisy.mean()) >= 0.995
    assert float(noisy.std()) >= 0.01
    assert channel_proof.is_flat_ao(noisy) is False

    # Empty gutter pixels with alpha = 0 must not mask flat AO inside islands.
    rgba = np.zeros((4, 4, 4), dtype=np.float32)
    rgba[:2, :, :3] = 1.0
    rgba[:2, :, 3] = 1.0
    assert channel_proof.is_flat_ao(rgba) is True
    assert channel_proof.is_flat_ao(np.ones((4, 4)), mask=np.zeros((4, 4), dtype=bool)) is False


def test_evaluate_channel_metrics_boundary_and_failure_formatting() -> None:
    # Exactly on tolerance passes.
    at_limit = channel_proof.evaluate_channel_metrics(
        {"BC": 0.30, "R": 0.50, "M": 0.25},
        {
            "BC": np.full((4, 4, 3), 0.38),
            "R": np.full((4, 4), 0.62),
            "M": np.full((4, 4), 0.17),
            "AO": np.full((4, 4), 1.0),
        },
        check_ao_flat=False,
    )
    assert channel_proof.failing_deltas(at_limit) == []
    assert at_limit["AO"]["flat"] is True
    assert at_limit["AO"]["passed"] is True

    # Strictly beyond tolerance fails with exact pre/post/delta formatting.
    over = channel_proof.evaluate_channel_metrics(
        {"BC": 0.307, "R": 0.50, "M": 0.251},
        {
            "BC": np.full((4, 4, 3), 0.423),
            "R": np.full((4, 4), 0.65),
            "M": np.full((4, 4), 0.364),
            "AO": np.full((4, 4), 0.999),
        },
        check_ao_flat=True,
    )
    assert channel_proof.failing_deltas(over) == ["BC", "R", "M"]
    assert over["AO"]["passed"] is False
    msg = channel_proof.format_delta_failure("M_Lowboy_Body", over)
    for fragment in ("M_Lowboy_Body", "BC pre=0.3070", "post=0.4230", "+0.1160", "M pre=0.2510"):
        assert fragment in msg
    ao_msg = channel_proof.format_flat_ao_failure("M_Lowboy_Body", over["AO"])
    assert "0.9990" in ao_msg and "0.995" in ao_msg and "0.01" in ao_msg


def test_compare_channels_zero_delta_for_identical_arrays() -> None:
    arrays = {
        "BC": np.full((4, 4, 3), 0.31, dtype=np.float32),
        "R": np.full((4, 4), 0.44, dtype=np.float32),
        "M": np.full((4, 4), 0.80, dtype=np.float32),
        "AO": np.full((4, 4), 0.73, dtype=np.float32),
    }
    report = channel_proof.compare_channels(arrays, arrays, check_ao_flat=True)
    assert channel_proof.failing_deltas(report) == []
    assert report["BC"]["abs_delta"] == 0.0
    assert report["R"]["abs_delta"] == 0.0
    assert report["M"]["abs_delta"] == 0.0
    assert report["AO"]["passed"] is True


def test_bake_version_bumped_and_rename_only_keys_cache_separately(tmp_path: Path) -> None:
    match = re.search(
        r'^BAKE_VERSION = "([^"]+)"$',
        (_ADDON / "bake_core" / "cache.py").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert match is not None
    assert match.group(1) == _BAKE_VERSION == "3"

    base_req = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "export",
    )
    rename_req = base_req.model_copy(update={"rename_only": True})
    assert base_req.rename_only is False
    assert settings_hash("bake", base_req, "b") != settings_hash("bake", rename_req, "b")
