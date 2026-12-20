# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim, so they run long.
"""pytest-bdd bindings for convert_audio_component.feature: AC1-AC7 of #313."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.convert import runner as convert_runner
from nmg_game_dev.convert.plan import discover
from nmg_game_dev.design.__main__ import main as design_main
from tests.convert_fakes import Collaborators, git, make_unreal_consumer

FEATURE = "convert_audio_component.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIO_SCRIPT = Path("game") / "systems" / "Audio" / "audio.gd"
AUDIO_TABLE = Path("game") / "systems" / "Audio" / "audio_table.tres"


@pytest.fixture
def state(tmp_path: Path) -> dict[str, Any]:
    return {"tmp": tmp_path, "root": tmp_path / "project"}


def _design_doc(root: Path, relative: str, text: str) -> None:
    path = root / "docs" / "design" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sync_design(root: Path) -> None:
    (root / "game").mkdir(parents=True, exist_ok=True)
    (root / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    assert design_main(["sync", "--project", str(root)], stdout=out, stderr=err) == 0, (
        err.getvalue()
    )


def _add_audio_entry(root: Path, status: str, *, region_music: str | None = None) -> None:
    path = root / "docs" / "design" / "backlog.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if region_music is not None:
        for entry in data["entries"]:
            if entry["type"] == "region" and entry["asset_name"] == "Harbor":
                entry["fields"]["music"] = region_music
    data["entries"].append(
        {
            "type": "system",
            "name": "Audio",
            "asset_name": "Audio",
            "source": "docs/design/systems/audio.md",
            "fields": {},
            "status": status,
        }
    )
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _commit_all(root: Path, message: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


@scenario(
    FEATURE, "An Audio system entry scaffolds the Audio component without an explicit template"
)
def test_ac1_inferred_audio_system_scaffold() -> None:
    """AC1: system named Audio without template scaffolds NmgAudio and populated audio_table.tres."""


@scenario(FEATURE, "Other systems are unchanged")
def test_ac2_other_systems_unchanged() -> None:
    """AC2: non-Audio systems keep Node; explicit template: audio keeps working under another name."""


@scenario(FEATURE, "Conversion creates the Audio component from the imported audio")
def test_ac3_conversion_creates_audio_component() -> None:
    """AC3: planned Audio system is scaffolded during conversion with imported sounds and themes."""


@scenario(FEATURE, "Conversion refreshes an existing table after importing audio")
def test_ac4_conversion_refreshes_existing_table() -> None:
    """AC4: existing table is refreshed, listed in report, and unchanged on rerun."""


@scenario(FEATURE, "No Audio system means no Audio files")
def test_ac5_no_audio_system_means_no_files() -> None:
    """AC5: absent Audio system entry produces no game/systems/Audio/ directory."""


@scenario(FEATURE, "A table that cannot be refreshed is reported, not silently skipped")
def test_ac6_duplicate_sound_reported_in_conversion() -> None:
    """AC6: audio.duplicate_sound appears in the report with both files and remediation."""


@scenario(FEATURE, "Docs describe the inferred Audio component")
def test_ac7_docs_describe_inferred_audio_component() -> None:
    """AC7: design contract and skill docs describe inferred Audio scaffold and conversion refresh."""


# --- Given ---------------------------------------------------------------------------------------


@given(
    "a design project with an Audio system entry without template and sounds under game/assets/Audio/"
)
def _design_with_inferred_audio(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    _design_doc(root, "systems/audio.md", "---\ntype: system\nname: Audio\n---\n")
    audio_dir = root / "game" / "assets" / "Audio"
    audio_dir.mkdir(parents=True)
    (audio_dir / "Click.wav").write_bytes(b"wav")
    (audio_dir / "Theme.ogg").write_bytes(b"ogg")
    _sync_design(root)


@given('a design project with a plain Inventory system and a Sound system with template "audio"')
def _design_with_inventory_and_sound(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    _design_doc(root, "systems/inventory.md", "---\ntype: system\nname: Inventory\n---\n")
    _design_doc(root, "systems/sound.md", "---\ntype: system\nname: Sound\ntemplate: audio\n---\n")
    _sync_design(root)


@given(
    'an Unreal consumer with SFX and Music WAVs, a region with music "Theme", and a planned Audio system entry'
)
def _consumer_with_planned_audio(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    _add_audio_entry(root, "planned", region_music="Theme")
    _commit_all(root, "add planned audio entry")
    state["root"] = root
    state["plan"] = discover(root)


@given("an Unreal consumer with a partial game/systems/Audio/audio_table.tres and additional WAVs")
def _consumer_with_partial_table(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    _add_audio_entry(root, "scaffolded", region_music="Theme")
    table = root / AUDIO_TABLE
    table.parent.mkdir(parents=True)
    table.write_text(
        '[gd_resource type="Resource" script_class="NmgAudioTable" load_steps=2 format=3]\n'
        '\n[ext_resource type="Script" path="res://addons/nmg_game_dev/audio/nmg_audio_table.gd" id="1_table"]\n'
        "\n[resource]\n"
        'script = ExtResource("1_table")\n'
        'sounds = {"Old": "res://assets/Audio/Old.wav"}\n'
        "themes = {}\n",
        encoding="utf-8",
    )
    _commit_all(root, "add partial audio table")
    state["root"] = root


@given("an Unreal consumer with no Audio system entry in its backlog")
def _consumer_without_audio(state: dict[str, Any]) -> None:
    state["root"] = make_unreal_consumer(state["tmp"] / "Game")


@given(
    "an Unreal consumer with an existing Audio table and colliding Theme.wav and Theme.ogg files"
)
def _consumer_with_colliding_audio(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    _add_audio_entry(root, "scaffolded")
    table = root / AUDIO_TABLE
    table.parent.mkdir(parents=True)
    table.write_text(
        '[gd_resource type="Resource" script_class="NmgAudioTable" load_steps=2 format=3]\n',
        encoding="utf-8",
    )
    dup = root / "game" / "assets" / "Audio" / "Theme.wav"
    dup.parent.mkdir(parents=True)
    dup.write_bytes(b"dup")
    _commit_all(root, "add colliding sound")
    state["root"] = root


@given("docs/design-contract.md, docs/skills/design.md, and docs/skills/convert-to-godot.md")
def _read_docs(state: dict[str, Any]) -> None:
    state["docs"] = {
        rel: (REPO_ROOT / rel).read_text(encoding="utf-8")
        for rel in (
            "docs/design-contract.md",
            "docs/skills/design.md",
            "docs/skills/convert-to-godot.md",
        )
    }


# --- When ----------------------------------------------------------------------------------------


@when("design scaffold runs")
def _run_design_scaffold(state: dict[str, Any]) -> None:
    out, err = io.StringIO(), io.StringIO()
    state["exit"] = design_main(
        ["scaffold", "--project", str(state["root"])], stdout=out, stderr=err
    )
    state["out"] = out.getvalue()


@when("conversion runs with real scaffold and audio table refresh")
def _run_conversion(state: dict[str, Any]) -> None:
    fakes = Collaborators()
    out = io.StringIO()
    state["result"] = convert_runner.run_convert(
        state["root"],
        onboard=fakes.onboard,
        finalize=fakes.finalize,
        import_wav=fakes.import_wav,
        scaffold=convert_runner.default_scaffold,
        preflight=fakes.preflight,
        out=out,
    )
    state["printed"] = out.getvalue()


@when("a reader looks up how the Audio component is created")
def _lookup_audio_component(state: dict[str, Any]) -> None:
    assert state["docs"]


# --- Then ----------------------------------------------------------------------------------------


@then("game/systems/Audio/audio.gd extends NmgAudio and loads res://systems/Audio/audio_table.tres")
def _audio_script_valid(state: dict[str, Any]) -> None:
    text = (state["root"] / AUDIO_SCRIPT).read_text(encoding="utf-8")
    assert "extends NmgAudio\n" in text
    assert 'table = load("res://systems/Audio/audio_table.tres")' in text


@then("game/systems/Audio/audio_table.tres maps every sound stem to its res:// path")
def _audio_table_maps_stems(state: dict[str, Any]) -> None:
    text = (state["root"] / AUDIO_TABLE).read_text(encoding="utf-8")
    assert '"Click": "res://assets/Audio/Click.wav"' in text
    assert '"Theme": "res://assets/Audio/Theme.ogg"' in text


@then("game/systems/Inventory/inventory.gd extends Node with no audio table")
def _inventory_plain(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    assert "extends Node\n" in (root / "game/systems/Inventory/inventory.gd").read_text(
        encoding="utf-8"
    )
    assert not (root / "game/systems/Inventory/audio_table.tres").exists()


@then("game/systems/Sound/sound.gd extends NmgAudio with its audio table")
def _sound_audio(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    assert "extends NmgAudio\n" in (root / "game/systems/Sound/sound.gd").read_text(
        encoding="utf-8"
    )
    assert (root / "game/systems/Sound/audio_table.tres").is_file()


@then("the conversion plan lists scaffold:system/Audio")
def _plan_lists_audio(state: dict[str, Any]) -> None:
    assert "scaffold:system/Audio" in [item.key for item in state["plan"].items]


@then("game/systems/Audio/audio.gd extends NmgAudio")
def _convert_audio_script(state: dict[str, Any]) -> None:
    assert "extends NmgAudio\n" in (state["root"] / AUDIO_SCRIPT).read_text(encoding="utf-8")


@then("game/systems/Audio/audio_table.tres maps every imported sound and region theme")
def _convert_audio_table_complete(state: dict[str, Any]) -> None:
    text = (state["root"] / AUDIO_TABLE).read_text(encoding="utf-8")
    assert '"Click": "res://assets/Audio/Click.wav"' in text
    assert '"Theme": "res://assets/Audio/Theme.ogg"' in text
    assert '"Harbor": "Theme"' in text


@then("game/systems/Audio/audio_table.tres maps every imported sound")
def _convert_audio_table_sounds(state: dict[str, Any]) -> None:
    text = (state["root"] / AUDIO_TABLE).read_text(encoding="utf-8")
    assert '"Click": "res://assets/Audio/Click.wav"' in text
    assert '"Theme": "res://assets/Audio/Theme.ogg"' in text


@then("godot-conversion-report.md names game/systems/Audio/audio_table.tres as refreshed")
def _report_names_refreshed(state: dict[str, Any]) -> None:
    report = (state["root"] / "godot-conversion-report.md").read_text(encoding="utf-8")
    assert "## Refreshed audio tables\n\n- `game/systems/Audio/audio_table.tres`" in report


@then("running table refresh again leaves the table byte-identical")
def _refresh_idempotent(state: dict[str, Any]) -> None:
    table = state["root"] / AUDIO_TABLE
    before = table.read_bytes()
    assert convert_runner.default_refresh_audio_tables(state["root"]) == []
    assert table.read_bytes() == before


@then("no game/systems/Audio/ files are created")
def _no_audio_files(state: dict[str, Any]) -> None:
    assert not (state["root"] / "game" / "systems" / "Audio").exists()


@then(
    "godot-conversion-report.md shows an audio.duplicate_sound row naming both files with remediation"
)
def _report_shows_duplicate_sound(state: dict[str, Any]) -> None:
    report = (state["root"] / "godot-conversion-report.md").read_text(encoding="utf-8")
    assert "| `audio:tables` | `audio.duplicate_sound` |" in report
    assert "Theme.ogg" in report and "Theme.wav" in report
    assert "rename or delete" in report


@then("the audio files conversion already imported stay imported")
def _imported_audio_stays(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    assert (root / "game" / "assets" / "Audio" / "Click.wav").is_file()
    assert (root / "game" / "assets" / "Audio" / "Theme.ogg").is_file()


@then(
    "each doc describes the inferred Audio system component and conversion's scaffold and refresh"
)
def _docs_describe_inferred_audio(state: dict[str, Any]) -> None:
    docs = state["docs"]
    for rel, text in docs.items():
        assert "Audio" in text, rel
        assert "template: audio" in text, rel
        assert "audio_table.tres" in text, rel
    assert "/convert-to-godot" in docs["docs/design-contract.md"]
    assert "/convert-to-godot" in docs["docs/skills/design.md"]
    assert "Refreshed audio tables" in docs["docs/skills/convert-to-godot.md"]
