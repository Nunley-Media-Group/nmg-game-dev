# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim.
"""pytest-bdd bindings for audio_buses.feature: AC1-AC8 of #323.

Godot runtime playback and AudioServer behavior are executed by ``test_nmg_audio.gd`` under
``gate-godot-headless``. Each binding verifies the corresponding GDScript test method exists and is
listed in ``scripts/run-godot-tests.sh`` ``required_tests``, plus checks the documented contract.
"""

from __future__ import annotations

from pathlib import Path

from pytest_bdd import given, scenario, then, when

FEATURE = "audio_buses.feature"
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
ELEVENLABS_DOC = REPO_ROOT / "docs" / "mcp" / "elevenlabs.md"


def _assert_required_gd_test(method: str) -> None:
    assert f"func {method}(" in NMG_AUDIO_TESTS.read_text(encoding="utf-8")
    assert f'"test_nmg_audio.gd::{method}"' in RUN_GODOT_TESTS.read_text(encoding="utf-8")


@scenario(FEATURE, "The framework provides Master, Music, and SFX buses")
def test_ac1_provides_buses() -> None:
    """AC1: bound to test_ready_ensures_master_music_and_sfx_buses."""


@given("an NmgAudio component enters the scene tree")
def _nmg_audio_enters() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "static func ensure_buses()" in source


@when("the component is ready")
def _component_ready() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "ensure_buses()" in source


@then("AudioServer has Master, Music, and SFX buses with Music and SFX sending to Master")
def _buses_exist() -> None:
    _assert_required_gd_test("test_ready_ensures_master_music_and_sfx_buses")
    doc = ELEVENLABS_DOC.read_text(encoding="utf-8")
    assert "`Master`, `Music`, and `SFX`" in doc


@scenario(FEATURE, "Players are routed by kind")
def test_ac2_routes_players() -> None:
    """AC2: bound to test_players_are_routed_to_music_and_sfx_buses."""


@given("Master, Music, and SFX buses exist")
def _three_buses_exist() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    for const in ("MASTER_BUS", "MUSIC_BUS", "SFX_BUS"):
        assert f"const {const}:" in source


@when("game code calls music, sfx (pooled and positional), ui, and stinger")
def _calls_play_methods() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "incoming.bus = _resolve_bus(MUSIC_BUS)" in source
    assert "player.bus = _resolve_bus(SFX_BUS)" in source
    assert "_stinger_player.bus = _resolve_bus(SFX_BUS)" in source


@then("music plays on Music and pooled, positional, ui, and stinger players play on SFX")
def _players_routed() -> None:
    _assert_required_gd_test("test_players_are_routed_to_music_and_sfx_buses")


@scenario(FEATURE, "set_volumes drives the buses")
def test_ac3_set_volumes_drives_buses() -> None:
    """AC3: bound to test_new_volumes_reach_the_sfx_ui_and_positional_sounds_playing_now."""


@given("music and sound effects are playing through NmgAudio")
def _playing_audio() -> None:
    assert "func set_volumes(" in NMG_AUDIO_GD.read_text(encoding="utf-8")


@when("game code calls set_volumes(master, music, sfx)")
def _calls_set_volumes() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "_apply_bus_volumes()" in source


@then(
    "the Master, Music, and SFX bus volumes reflect the linear values without changing player volume_db"
)
def _volumes_drive_buses() -> None:
    _assert_required_gd_test("test_new_volumes_reach_the_sfx_ui_and_positional_sounds_playing_now")


@scenario(FEATURE, "Saved volumes keep working")
def test_ac4_saved_volumes_keep_working() -> None:
    """AC4: bound to test_volumes_persist_to_a_new_component."""


@given("a settings_path file written with master, music, and sfx values")
def _settings_file_exists() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert 'VOLUMES_SECTION: String = "volumes"' in source


@when("a new NmgAudio component loads it")
def _new_component_loads() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "if _load_volumes():" in source


@then("the properties and the Master, Music, and SFX bus volumes match the saved values")
def _saved_volumes_match() -> None:
    _assert_required_gd_test("test_volumes_persist_to_a_new_component")


@scenario(FEATURE, "A game's own bus settings affect NmgAudio output")
def test_ac5_game_bus_settings() -> None:
    """AC5: bound to test_bus_mute_and_effects_apply_without_calling_nmg_audio."""


@when("game code mutes Music or adds an effect to SFX through AudioServer")
def _game_mutates_buses() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "set_bus_mute" not in source


@then("the players feed the mutated buses with no call into NmgAudio")
def _players_feed_mutated_buses() -> None:
    _assert_required_gd_test("test_bus_mute_and_effects_apply_without_calling_nmg_audio")


@scenario(FEATURE, "Stinger ducking still works")
def test_ac6_stinger_ducking() -> None:
    """AC6: bound to test_stinger_ducking_leaves_music_bus_volume_unchanged."""


@given("a track is playing with a non-unity Music bus volume")
def _track_playing_non_unity() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "return duck_db if _ducked else 0.0" in source


@when("a stinger plays and then finishes")
def _stinger_plays_and_finishes() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "_on_stinger_finished" in source


@then("music drops by duck_db and returns while the Music bus volume stays unchanged")
def _duck_preserves_bus() -> None:
    _assert_required_gd_test("test_stinger_ducking_leaves_music_bus_volume_unchanged")


@scenario(FEATURE, "A missing bus falls back to Master with one warning")
def test_ac7_missing_bus_fallback() -> None:
    """AC7: bound to test_missing_bus_falls_back_to_master_and_warns_once."""


@given("Music or SFX is missing from AudioServer")
def _bus_missing() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "_warn_missing_bus" in source


@when("NmgAudio plays sounds of that kind repeatedly")
def _plays_repeatedly() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "_warned_buses" in source


@then("players fall back to Master and one NmgAudio warning naming each missing bus is pushed")
def _fallback_warns_once() -> None:
    _assert_required_gd_test("test_missing_bus_falls_back_to_master_and_warns_once")


@scenario(FEATURE, "An existing project's bus layout is kept")
def test_ac8_preserves_existing_layout() -> None:
    """AC8: bound to test_ensure_buses_preserves_existing_layout_and_effects."""


@given("an existing bus layout with custom buses, sends, volumes, and effects")
def _existing_layout() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "AudioServer.get_bus_index(bus_name) >= 0" in source


@when("NmgAudio ensures the buses")
def _ensures_buses() -> None:
    source = NMG_AUDIO_GD.read_text(encoding="utf-8")
    assert "AudioServer.add_bus(index)" in source


@then("existing buses and effects are unchanged and only missing buses are appended")
def _existing_layout_kept() -> None:
    _assert_required_gd_test("test_ensure_buses_preserves_existing_layout_and_effects")
