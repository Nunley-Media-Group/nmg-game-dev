# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for audio_set_region.feature: AC1-AC6 of #326.

Godot runtime playback behavior is executed by ``test_nmg_audio.gd`` under ``gate-godot-headless``.
Each binding verifies the corresponding GDScript test method exists and is listed in
``scripts/run-godot-tests.sh`` ``required_tests``.
"""

from __future__ import annotations

from pathlib import Path

from pytest_bdd import given, scenario, then, when

FEATURE = "audio_set_region.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]
ADDON_DIR = REPO_ROOT / "plugins" / "nmg-game-dev-godot-addon" / "addons" / "nmg_game_dev"
NMG_AUDIO_GD = ADDON_DIR / "audio" / "nmg_audio.gd"
NMG_AUDIO_TESTS = ADDON_DIR / "tests" / "test_nmg_audio.gd"
RUN_GODOT_TESTS = REPO_ROOT / "scripts" / "run-godot-tests.sh"


def _assert_required_gd_test(method: str) -> None:
    assert f"func {method}(" in NMG_AUDIO_TESTS.read_text(encoding="utf-8")
    assert f'"test_nmg_audio.gd::{method}"' in RUN_GODOT_TESTS.read_text(encoding="utf-8")


@scenario(FEATURE, "set_region plays the region's theme")
def test_ac1_set_region_plays_theme() -> None:
    """AC1: bound to test_set_region_plays_theme_without_matching_scene_name."""


@given("a table mapping Forest to ForestTheme and a current scene not named Forest")
def _has_set_region() -> None:
    assert "func set_region(" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when('set_region("Forest") is called')
def _calls_music() -> None:
    assert "music(StringName(String(table.themes[key])))" in NMG_AUDIO_GD.read_text(
        encoding="utf-8"
    )


@then("ForestTheme plays through music()")
def _ac1_verified() -> None:
    _assert_required_gd_test("test_set_region_plays_theme_without_matching_scene_name")


@scenario(FEATURE, "Switching regions crossfades, repeating does nothing")
def test_ac2_switch_and_repeat() -> None:
    """AC2: bound to test_set_region_switches_crossfades_and_repeats_are_noops."""


@given('set_region("Forest") started ForestTheme and Harbor maps to HarborTheme')
def _music_repeat_guard() -> None:
    assert "if sound_name == _music_name:" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when('set_region("Harbor") is called twice')
def _switch_uses_music() -> None:
    assert "func set_region(region_name: StringName) -> void:" in NMG_AUDIO_GD.read_text(
        encoding="utf-8"
    )


@then("the first call crossfades to HarborTheme and the second does not restart it")
def _ac2_verified() -> None:
    _assert_required_gd_test("test_set_region_switches_crossfades_and_repeats_are_noops")


@scenario(FEATURE, "A region with no theme warns once and keeps the music")
def test_ac3_unknown_region_warns_once() -> None:
    """AC3: bound to test_set_region_unknown_warns_once_and_keeps_playing."""


@given("a track is playing and Cave has no theme entry")
def _warned_regions_dict() -> None:
    assert "var _warned_regions: Dictionary = {}" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when('set_region("Cave") is called twice')
def _missing_region_check() -> None:
    assert "if not _warned_regions.has(region_name):" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("the playing track continues and one NmgAudio warning naming Cave is pushed")
def _ac3_verified() -> None:
    _assert_required_gd_test("test_set_region_unknown_warns_once_and_keeps_playing")


@scenario(FEATURE, "An explicit region is not overridden by the scene-name lookup")
def test_ac4_explicit_region_wins() -> None:
    """AC4: bound to test_explicit_set_region_is_not_overridden_by_deferred_scene_lookup."""


@given("a current scene named Forest with a theme")
def _explicit_flag() -> None:
    assert "var _region_explicit: bool = false" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when('set_region("Harbor") is called in the same frame _ready runs')
def _auto_region_music_guard() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert 'call_deferred("_auto_region_music")' in source
    assert "if _region_explicit:" in source


@then("HarborTheme keeps playing and ForestTheme does not start")
def _ac4_verified() -> None:
    _assert_required_gd_test("test_explicit_set_region_is_not_overridden_by_deferred_scene_lookup")


@scenario(FEATURE, "region_music keeps its current behavior")
def test_ac5_region_music_behavior() -> None:
    """AC5: bound to test_region_music_stays_silent_for_scene_without_theme."""


@given("no explicit region has been set")
def _region_music_exists() -> None:
    assert "func region_music() -> void:" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("_ready runs or region_music() is called directly")
def _auto_delegates() -> None:
    assert "func _auto_region_music() -> void:" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("matching scene themes play and scenes without a theme stay silent")
def _ac5_verified() -> None:
    _assert_required_gd_test("test_region_music_stays_silent_for_scene_without_theme")


@scenario(FEATURE, "Two regions sharing one track do not restart it")
def test_ac6_shared_track() -> None:
    """AC6: bound to test_two_regions_sharing_one_track_do_not_restart_it."""


@given("Forest and ForestEdge both map to ForestTheme and ForestTheme is playing")
def _music_dedup() -> None:
    assert "if sound_name == _music_name:" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when('set_region("ForestEdge") is called')
def _set_region_delegates() -> None:
    assert "music(StringName(String(table.themes[key])))" in NMG_AUDIO_GD.read_text(
        encoding="utf-8"
    )


@then("ForestTheme keeps playing without a crossfade or restart")
def _ac6_verified() -> None:
    _assert_required_gd_test("test_two_regions_sharing_one_track_do_not_restart_it")
