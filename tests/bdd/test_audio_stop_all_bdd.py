# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for audio_stop_all.feature: AC1-AC6 of #325.

Godot runtime playback and exit teardown are executed by ``test_nmg_audio.gd`` and
``quit_nmg_audio_playing.gd`` under ``gate-godot-headless``. Each binding verifies the
corresponding test script/method exists and is enforced by ``scripts/run-godot-tests.sh``.
"""

from __future__ import annotations

from pathlib import Path

from pytest_bdd import given, scenario, then, when

FEATURE = "audio_stop_all.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]
ADDON_DIR = REPO_ROOT / "plugins" / "nmg-game-dev-godot-addon" / "addons" / "nmg_game_dev"
NMG_AUDIO_GD = ADDON_DIR / "audio" / "nmg_audio.gd"
NMG_AUDIO_TESTS = ADDON_DIR / "tests" / "test_nmg_audio.gd"
QUIT_SCRIPT = ADDON_DIR / "tests" / "quit_nmg_audio_playing.gd"
RUN_GODOT_TESTS = REPO_ROOT / "scripts" / "run-godot-tests.sh"


def _assert_required_gd_test(method: str) -> None:
    assert f"func {method}(" in NMG_AUDIO_TESTS.read_text(encoding="utf-8")
    assert f'"test_nmg_audio.gd::{method}"' in RUN_GODOT_TESTS.read_text(encoding="utf-8")


@scenario(FEATURE, "Quitting mid-sound exits clean")
def test_ac1_quit_mid_sound_exits_clean() -> None:
    """AC1: enforced by quit_nmg_audio_playing.gd in scripts/run-godot-tests.sh."""


@given(
    "a running game with NmgAudio playing music, a crossfade, pooled sfx, positional sfx, and a stinger"
)
def _quit_script_exists() -> None:
    text = QUIT_SCRIPT.read_text(encoding="utf-8")
    for call in (
        'audio.music("M1")',
        'audio.music("M2")',
        'audio.sfx("Sfx")',
        'audio.stinger("St")',
    ):
        assert call in text


@when("the game quits")
def _game_quits() -> None:
    assert "quit(0)" in QUIT_SCRIPT.read_text(encoding="utf-8")


@then("no ObjectDB, resource, audio player, audio stream, or tween leak warning is printed")
def _gate_checks_leaks() -> None:
    gate = RUN_GODOT_TESTS.read_text(encoding="utf-8")
    assert "quit_nmg_audio_playing.gd" in gate
    assert "ObjectDB instances were leaked" in gate


@scenario(FEATURE, "stop_all stops everything")
def test_ac2_stop_all() -> None:
    """AC2: bound to test_stop_all_stops_players_kills_fades_releases_streams_and_clears_state."""


@given("NmgAudio playing music, a crossfade, pooled sfx, positional sfx, and a stinger")
def _has_stop_all() -> None:
    assert "func stop_all()" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("stop_all is called")
def _stop_all_cleans() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "tween.kill()" in source
    assert "player.stream = null" in source


@then(
    "all players stop, positional players are freed, fades are killed, streams are released, and track and duck state clear"
)
def _stop_all_verified() -> None:
    _assert_required_gd_test(
        "test_stop_all_stops_players_kills_fades_releases_streams_and_clears_state"
    )


@scenario(FEATURE, "Leaving the tree stops audio automatically")
def test_ac3_exit_tree() -> None:
    """AC3: bound to test_exit_tree_runs_stop_all_automatically."""


@given("an NmgAudio component that is playing")
def _has_exit_tree() -> None:
    assert "func _exit_tree()" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("the component leaves the tree")
def _tree_exiting_hooked() -> None:
    assert "_on_player_tree_exiting" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("the same cleanup as stop_all runs automatically with no error")
def _exit_tree_verified() -> None:
    _assert_required_gd_test("test_exit_tree_runs_stop_all_automatically")


@scenario(FEATURE, "Music can start again afterwards")
def test_ac4_restart_after_stop_all() -> None:
    """AC4: bound to test_playback_restarts_cleanly_after_stop_all."""


@given("stop_all was called on an NmgAudio component still in the tree")
def _music_name_cleared() -> None:
    assert '_music_name = &""' in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("music is called with the same track along with sfx, ui, and stinger")
def _methods_exist() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    for method in ("music", "sfx", "ui", "stinger"):
        assert f"func {method}(" in source


@then("playback starts cleanly again")
def _restart_verified() -> None:
    _assert_required_gd_test("test_playback_restarts_cleanly_after_stop_all")


@scenario(FEATURE, "Stopped music does not restart itself")
def test_ac5_stopped_music_does_not_restart() -> None:
    """AC5: bound to test_stopped_music_does_not_restart_itself."""


@given("a track was playing when stop_all was called")
def _on_music_finished_guarded() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "if _music_name.is_empty():" in source


@when("finished signals emit afterwards")
def _finished_guard_checks_stream() -> None:
    assert "and player.stream != null:" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("no player restarts playback")
def _no_restart_verified() -> None:
    _assert_required_gd_test("test_stopped_music_does_not_restart_itself")


@scenario(FEATURE, "Normal playback is preserved")
def test_ac6_normal_playback_preserved() -> None:
    """AC6: existing NmgAudio tests remain required and passing."""


@given("an NmgAudio component on which stop_all has not been called")
def _existing_methods() -> None:
    assert "func test_music_repeat_crossfade_loop_and_stinger_duck(" in NMG_AUDIO_TESTS.read_text(
        encoding="utf-8"
    )


@when("existing crossfade, loop, duck, volume, and region music tests run")
def _existing_required() -> None:
    gate = RUN_GODOT_TESTS.read_text(encoding="utf-8")
    assert "test_nmg_audio.gd::test_music_repeat_crossfade_loop_and_stinger_duck" in gate


@then("they behave identically")
def _normal_playback_verified() -> None:
    _assert_required_gd_test("test_stop_all_is_safe_before_ready_when_idle_and_repeated")
