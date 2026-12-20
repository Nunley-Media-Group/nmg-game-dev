# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for animation_loop.feature (issue #315, AC1-AC6)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenario, then, when

from nmg_game_dev.godot.anims import LOOP_LINEAR, LOOP_NONE
from nmg_game_dev.godot.project import extract_subresources
from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, finalize
from nmg_game_dev.pipeline.anims import SIDECAR_NAME
from nmg_game_dev.pipeline.errors import PipelineError
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot

FEATURE = "animation_loop.feature"


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    blend = tmp_path / "hero.blend"
    blend.write_bytes(b"authored")
    request = FinalizeRequest(
        collection="Hero",
        category="Characters",
        asset_class="character",
        export_root=tmp_path / "game" / "assets",
        blend=blend,
    )
    return {"tmp": tmp_path, "request": request, "loop_modes": {}, "failures": {}, "job": 0}


@scenario(FEATURE, "Built-in looping clips loop in Godot and non-looping clips do not")
def test_ac1_builtin_clips_loop_in_godot() -> None:
    """AC1: built-in looping clips get LOOP_LINEAR and Punch1 gets LOOP_NONE."""


@scenario(FEATURE, "Authored and library clips default from their bare clip name")
def test_ac2_name_defaults() -> None:
    """AC2: authored/library clips default from LOOPING_CLIP_NAMES."""


@scenario(FEATURE, "An explicit per-clip loop setting overrides defaults")
def test_ac3_explicit_loop_overrides() -> None:
    """AC3: explicit loop setting wins over built-in and name defaults."""


@scenario(FEATURE, "Changing only one clip's loop setting re-finalizes only that clip")
def test_ac4_loop_change_reexports_only_that_clip() -> None:
    """AC4: only the changed clip misses export_anims and import_anims caches."""


@scenario(FEATURE, "Mismatched imported loop_mode fails import_anims verification")
def test_ac5_loop_mismatch_fails_verification() -> None:
    """AC5: mismatched loop_mode fails with import_anims.clip_mismatch."""


@scenario(FEATURE, "Non-boolean explicit loop setting fails export_anims without writing files")
def test_ac6_invalid_loop_setting_fails() -> None:
    """AC6: non-boolean loop setting fails with finalize.clip_loop_invalid."""


def _run(ctx: dict[str, Any], clips: list[dict[str, Any]]) -> None:
    ctx["job"] += 1
    runner = FakeStepRunner(ctx["request"], clips=clips, failures=ctx["failures"])
    godot = FinalizeGodot(ctx["tmp"] / "game", loop_modes=ctx["loop_modes"])
    ctx["runner"] = runner
    ctx["godot"] = godot
    try:
        ctx["result"] = finalize(
            ctx["request"],
            cache_dir=ctx["tmp"] / "cache",
            runner=runner,
            job_dir=ctx["tmp"] / f"job-{ctx['job']}",
            clients=FinalizeClients(godot=godot),
        )
        ctx["error"] = None
    except PipelineError as error:
        ctx["error"] = error


def _sidecar_loops(request: FinalizeRequest) -> dict[str, bool]:
    path = request.export_root / request.category / request.collection / "Animations" / SIDECAR_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    return {entry["name"]: entry["loop"] for entry in data["clips"]}


def _import_loop_mode(request: FinalizeRequest, clip: str) -> int:
    path = (
        request.export_root
        / request.category
        / request.collection
        / "Animations"
        / f"A_{request.collection}_{clip}.glb.import"
    )
    sub, _span = extract_subresources(path.read_text(encoding="utf-8"))
    assert sub is not None
    return int(sub["animations"][clip]["settings/loop_mode"])


@given('a rigged character with built-in clips "Idle", "Walk", "Run", "Ride", and "Punch1"')
def _builtin_clips(ctx: dict[str, Any]) -> None:
    ctx["clips"] = [
        {"name": name, "hash": f"h-{name}", "loop": loop}
        for name, loop in (
            ("Idle", True),
            ("Walk", True),
            ("Run", True),
            ("Ride", True),
            ("Punch1", False),
        )
    ]


@given(
    parsers.parse(
        'a rigged character with an authored clip "{clip}" without an explicit loop setting'
    )
)
def _authored_clip(ctx: dict[str, Any], clip: str) -> None:
    ctx["clips"] = [{"name": clip, "hash": f"h-{clip}"}]


@given(
    'a rigged character with clip "Walk" explicitly set to loop false and "Punch1" explicitly set to loop true'
)
def _explicit_clips(ctx: dict[str, Any]) -> None:
    ctx["clips"] = [
        {"name": "Walk", "hash": "h-walk-false", "loop": False},
        {"name": "Punch1", "hash": "h-punch-true", "loop": True},
    ]


@given('a rigged character whose clips "Idle" and "Walk" are already cached')
def _cached_clips(ctx: dict[str, Any]) -> None:
    _run(
        ctx,
        [
            {"name": "Idle", "hash": "h-idle", "loop": True},
            {"name": "Walk", "hash": "h-walk-true", "loop": True},
        ],
    )
    assert ctx["error"] is None


@given('a rigged character with clip "Walk" expecting loop true')
def _walk_loop_true(ctx: dict[str, Any]) -> None:
    ctx["clips"] = [{"name": "Walk", "hash": "h-walk", "loop": True}]


@given('Godot reports loop_mode LOOP_NONE for "Walk"')
def _godot_loop_none(ctx: dict[str, Any]) -> None:
    ctx["loop_modes"]["Walk"] = LOOP_NONE


@given('a rigged character whose clip "Walk" fails export_anims with finalize.clip_loop_invalid')
def _invalid_loop_failure(ctx: dict[str, Any]) -> None:
    ctx["clips"] = [{"name": "Walk", "hash": "h-walk"}]
    ctx["failures"]["export_anims"] = (
        "clip_loop_invalid",
        "Clip Walk has a non-boolean nmg_loop property ('yes'), so nothing was exported.",
        "Set nmg_loop to a boolean (true/false) or remove it from the action, then rerun finalize.",
    )


@when("finalize runs export_anims and import_anims")
@when("finalize runs import_anims")
@when("finalize runs export_anims")
def _run_finalize(ctx: dict[str, Any]) -> None:
    _run(ctx, ctx["clips"])


@when('only "Walk" changes its explicit loop setting to false and finalize runs again')
def _change_walk_loop(ctx: dict[str, Any]) -> None:
    _run(
        ctx,
        [
            {"name": "Idle", "hash": "h-idle", "loop": True},
            {"name": "Walk", "hash": "h-walk-false", "loop": False},
        ],
    )


@then(
    'nmg-animations.json records loop true for "Idle", "Walk", "Run", "Ride" and false for "Punch1"'
)
def _check_builtin_sidecar(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    assert _sidecar_loops(ctx["request"]) == {
        "Idle": True,
        "Walk": True,
        "Run": True,
        "Ride": True,
        "Punch1": False,
    }


@then('Godot imports each looping clip with LOOP_LINEAR and "Punch1" with LOOP_NONE')
def _check_builtin_godot(ctx: dict[str, Any]) -> None:
    for clip in ("Idle", "Walk", "Run", "Ride"):
        assert _import_loop_mode(ctx["request"], clip) == LOOP_LINEAR
    assert _import_loop_mode(ctx["request"], "Punch1") == LOOP_NONE


@then(
    parsers.re(
        r'^nmg-animations\.json records loop (?P<expected>true|false) for "(?P<clip>[^"]+)"$'
    )
)
def _check_single_sidecar_loop(ctx: dict[str, Any], expected: str, clip: str) -> None:
    assert ctx["error"] is None, ctx["error"]
    assert _sidecar_loops(ctx["request"])[clip] is (expected == "true")


@then('nmg-animations.json records loop false for "Walk" and true for "Punch1"')
def _check_override_sidecar(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    assert _sidecar_loops(ctx["request"]) == {"Walk": False, "Punch1": True}


@then('Godot imports "Walk" with LOOP_NONE and "Punch1" with LOOP_LINEAR')
def _check_override_godot(ctx: dict[str, Any]) -> None:
    assert _import_loop_mode(ctx["request"], "Walk") == LOOP_NONE
    assert _import_loop_mode(ctx["request"], "Punch1") == LOOP_LINEAR


@then('only "Walk" misses the export_anims and import_anims caches')
def _check_only_walk_missed(ctx: dict[str, Any]) -> None:
    assert ctx["error"] is None, ctx["error"]
    export_calls = [
        call["inputs"]["clips"]
        for call in ctx["runner"].calls
        if call["step"] == "export_anims" and (call.get("inputs") or {}).get("mode") == "export"
    ]
    assert export_calls == [["Walk"]]
    assert ctx["godot"].probed_clips() == [["Walk"]]
    hits = {clip["name"]: clip["import_cache_hit"] for clip in ctx["result"].animations["clips"]}
    assert hits == {"Idle": True, "Walk": False}


@then('nmg-animations.json records loop false for "Walk" and Godot imports it with LOOP_NONE')
def _check_walk_updated(ctx: dict[str, Any]) -> None:
    assert _sidecar_loops(ctx["request"])["Walk"] is False
    assert _import_loop_mode(ctx["request"], "Walk") == LOOP_NONE


@then(
    parsers.parse(
        'it fails with import_anims.clip_mismatch naming "{clip}", "{expected}", and "{measured}"'
    )
)
def _check_loop_mismatch(ctx: dict[str, Any], clip: str, expected: str, measured: str) -> None:
    error = ctx["error"]
    assert isinstance(error, PipelineError)
    assert error.code == "import_anims.clip_mismatch"
    assert clip in error.message
    assert expected in error.message
    assert measured in error.message


@then('it fails with finalize.clip_loop_invalid naming "Walk" and a remediation')
def _check_invalid_loop_error(ctx: dict[str, Any]) -> None:
    error = ctx["error"]
    assert isinstance(error, PipelineError)
    assert error.code.endswith("clip_loop_invalid")
    assert "Walk" in error.message
    assert error.remediation


@then("no clip file or sidecar is written")
def _check_no_files(ctx: dict[str, Any]) -> None:
    request: FinalizeRequest = ctx["request"]
    folder = request.export_root / request.category / request.collection / "Animations"
    assert not folder.exists()
