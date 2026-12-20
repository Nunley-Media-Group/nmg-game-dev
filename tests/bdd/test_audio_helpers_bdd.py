# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for audio_helpers.feature: AC1-AC7 of #324.

Godot runtime playback and Node lifecycle behavior are executed by ``test_nmg_audio.gd`` under
``gate-godot-headless``. Each binding verifies the corresponding GDScript test method exists and is
listed in ``scripts/run-godot-tests.sh`` ``required_tests``.
"""

from __future__ import annotations

from pathlib import Path

from pytest_bdd import given, scenario, then, when

FEATURE = "audio_helpers.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]
NMG_AUDIO_GD = (
    REPO_ROOT
    / "plugins"
    / "nmg-game-dev-godot-addon"
    / "addons"
    / "nmg_game_dev"
    / "audio"
    / "nmg_audio.gd"
)
NMG_AUDIO_TESTS = (
    REPO_ROOT
    / "plugins"
    / "nmg-game-dev-godot-addon"
    / "addons"
    / "nmg_game_dev"
    / "tests"
    / "test_nmg_audio.gd"
)
RUN_GODOT_TESTS = REPO_ROOT / "scripts" / "run-godot-tests.sh"


def _assert_required_gd_test(method: str) -> None:
    assert f"func {method}(" in NMG_AUDIO_TESTS.read_text(encoding="utf-8")
    assert f'"test_nmg_audio.gd::{method}"' in RUN_GODOT_TESTS.read_text(encoding="utf-8")


@scenario(FEATURE, "A sound effect follows a node")
def test_ac1_sfx_on_follows_node() -> None:
    """AC1: bound to test_sfx_on_follows_node_and_frees_when_finished."""


@given("a Node3D inside the tree and a sound named in the table")
def _node_and_sound() -> None:
    assert "func sfx_on(" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("sfx_on plays that sound attached to the node and the node moves")
def _sfx_on_plays() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "target.add_child(player)" in source


@then("the player follows the node on the SFX bus with pitch_jitter and frees when finished")
def _sfx_on_follows_and_frees() -> None:
    _assert_required_gd_test("test_sfx_on_follows_node_and_frees_when_finished")


@scenario(FEATURE, "The following sound cleans up when its node leaves")
def test_ac2_sfx_on_cleanup() -> None:
    """AC2: bound to test_sfx_on_cleans_up_when_node_leaves_tree_or_is_freed."""


@given("a sound playing attached to a Node3D")
def _sound_attached() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "player.tree_exiting.connect(" in source


@when("the node leaves the tree or is freed before the sound finishes")
def _node_leaves() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "static func _stop_and_free_player(" in source


@then("the sound stops, the player is freed, and no error or leak warning is logged")
def _sfx_on_cleaned_up() -> None:
    _assert_required_gd_test("test_sfx_on_cleans_up_when_node_leaves_tree_or_is_freed")


@scenario(FEATURE, "A caller-owned looping player")
def test_ac3_loop_player() -> None:
    """AC3: bound to test_loop_player_is_caller_owned_and_duplicates_stream."""


@given("a sound named in the table")
def _sound_in_table() -> None:
    assert "func loop_player(" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("loop_player is called with or without a Node3D target")
def _loop_player_called() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "var looping: AudioStream = _make_looping(stream)" in source


@then(
    "it returns a stopped looping player on the SFX bus with a duplicated stream owned by the caller"
)
def _loop_player_owned() -> None:
    _assert_required_gd_test("test_loop_player_is_caller_owned_and_duplicates_stream")


@scenario(FEATURE, "Caller-owned players follow volume changes")
def test_ac4_loop_player_volumes() -> None:
    """AC4: bound to test_loop_player_follows_volume_changes_anywhere_and_survives_free."""


@given("a caller-owned looping player playing outside NmgAudio")
def _loop_player_outside() -> None:
    assert "player.bus = bus_name" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("set_volumes changes master or sfx volume before and after the player is freed")
def _volumes_changed() -> None:
    assert "_apply_bus_volumes()" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("the SFX and Master buses update with no error after the caller frees the player")
def _buses_update_cleanly() -> None:
    _assert_required_gd_test("test_loop_player_follows_volume_changes_anywhere_and_survives_free")


@scenario(FEATURE, "Public stream lookup")
def test_ac5_stream_for() -> None:
    """AC5: bound to test_stream_for_and_unknown_helpers_share_single_warning."""


@given("a table naming DoorCreak and not Missing")
def _table_with_door_creak() -> None:
    assert "func stream_for(" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("stream_for is called for both names")
def _stream_for_called() -> None:
    assert "if not _warned.has(sound_name):" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("DoorCreak returns its AudioStream and Missing returns null with one shared warning")
def _stream_for_verified() -> None:
    _assert_required_gd_test("test_stream_for_and_unknown_helpers_share_single_warning")


@scenario(FEATURE, "Current music query")
def test_ac6_current_music() -> None:
    """AC6: bound to test_current_music_tracks_active_track_and_ignores_unknown."""


@given("no track has started, then ForestTheme starts, then an unknown track is requested")
def _music_sequence() -> None:
    assert "func current_music()" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("current_music is called at each point")
def _current_music_called() -> None:
    assert "return _music_name" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@then("it returns empty, then ForestTheme, then still ForestTheme")
def _current_music_verified() -> None:
    _assert_required_gd_test("test_current_music_tracks_active_track_and_ignores_unknown")


@scenario(FEATURE, "Unknown names are safe in the new helpers")
def test_ac7_unknown_helpers() -> None:
    """AC7: bound to test_stream_for_and_unknown_helpers_share_single_warning."""


@given("a name the table does not hold")
def _missing_name() -> None:
    assert "stream_for(sound_name)" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("sfx_on and loop_player are called with that name")
def _unknown_called() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert source.count("stream_for(sound_name)") >= 6


@then("nothing plays, loop_player returns null, and the name warns once in total")
def _unknown_safe() -> None:
    _assert_required_gd_test("test_stream_for_and_unknown_helpers_share_single_warning")
