"""Real headless Godot animation loop_mode tests (#315).

Exercises ``import_clips`` and ``verify_clips`` against the fixture clip GLBs and a real
``godot --headless`` binary for ``LOOP_LINEAR`` (1), ``LOOP_NONE`` (0), and a hand-edited
``.import`` mismatch. Fails when no Godot 4 binary is installed (matching ``test_finalize_e2e.py``).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from nmg_game_dev.godot.anims import (
    LOOP_LINEAR,
    LOOP_NONE,
    ClipPlan,
    import_clips,
    verify_clips,
)
from nmg_game_dev.godot.binary import resolve_godot
from nmg_game_dev.godot.runner import SubprocessGodotRunner
from nmg_game_dev.pipeline.errors import PipelineError

_FIXTURE_ANIMS = Path(__file__).resolve().parents[1] / "godot" / "fixture" / "anims"


def _stage(root: Path) -> tuple[ClipPlan, ClipPlan]:
    (root / "project.godot").write_text(
        'config_version=5\n\n[application]\n\nconfig/name="AnimLoopTest"\n',
        encoding="utf-8",
    )
    folder = root / "anims"
    folder.mkdir(parents=True, exist_ok=True)
    walk_glb = folder / "A_Rig_Walk.glb"
    wave_glb = folder / "A_Rig_Wave.glb"
    shutil.copyfile(_FIXTURE_ANIMS / "A_Rig_Walk.glb", walk_glb)
    shutil.copyfile(_FIXTURE_ANIMS / "A_Rig_Wave.glb", wave_glb)
    walk = ClipPlan(name="Walk", file=walk_glb, fps=24.0, expected_frames=24, loop=True)
    wave = ClipPlan(name="Wave", file=wave_glb, fps=30.0, expected_frames=15, loop=False)
    return walk, wave


def test_real_godot_imports_linear_and_none_loop_modes(tmp_path: Path) -> None:
    runner = SubprocessGodotRunner(resolve_godot())
    walk, wave = _stage(tmp_path)

    probe = import_clips(runner, tmp_path, clips=[walk, wave])

    assert probe["clips"]["Walk"]["loop_mode"] == LOOP_LINEAR
    assert probe["clips"]["Wave"]["loop_mode"] == LOOP_NONE
    bones = verify_clips([walk, wave], probe["clips"])
    assert set(bones) == {"Walk", "Wave"}

    # Mismatched expected loop raises import_anims.clip_mismatch naming clip and both modes.
    flipped = ClipPlan(name="Walk", file=walk.file, fps=24.0, expected_frames=24, loop=False)
    with pytest.raises(PipelineError) as info:
        verify_clips([flipped], probe["clips"])
    assert info.value.code == "import_anims.clip_mismatch"
    assert "Walk" in info.value.message
    assert "LOOP_NONE (0)" in info.value.message
    assert "LOOP_LINEAR (1)" in info.value.message
