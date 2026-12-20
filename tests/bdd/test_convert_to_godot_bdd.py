# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim, so they run long.
"""pytest-bdd bindings for convert_to_godot.feature: SCN011-SCN013 (#249 AC11-AC13).

Each scenario runs the real ``run_convert`` on the fixture Unreal consumer from
``tests/convert_fakes.py`` in a real git repository. Every collaborator (onboarding, finalize, the
WAV import, the scaffold, and the Godot preflight) is a recording fake, so no Blender, Godot, or
ffmpeg runs. The steps share one ``state`` dict per scenario.
"""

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
from nmg_game_dev.pipeline.errors import PipelineError
from tests.convert_fakes import (
    BLENDER_HOOK,
    FAIL_CODE,
    FAIL_REMEDIATION,
    Collaborators,
    finalized_names,
    git,
    make_unreal_consumer,
    snapshot,
    tracked,
)
from tests.unit.convert.test_runner import ALL_KEYS, UNREAL_PATHS, convert

FEATURE = "convert_to_godot.feature"
UNREAL_SCRIPT = "scripts/start-unreal-mcp.sh"
MANUAL_PORT = (
    "Source/Game/Game.cpp",
    "Source/Game/Game.h",
    "Content/Maps/Main.umap",
    "Content/Misc/Stray.uasset",
)
FAILED_ASSET = "asset:Props/Crate"


@pytest.fixture
def state(tmp_path: Path) -> dict[str, Any]:
    return {"tmp": tmp_path}


def _report(root: Path) -> str:
    return (root / "godot-conversion-report.md").read_text(encoding="utf-8")


def _run(state: dict[str, Any], fakes: Collaborators) -> None:
    state["fakes"] = fakes
    state["result"], state["printed"] = convert(state["root"], fakes)


@scenario(FEATURE, "Converting an Unreal consumer to Godot")
def test_scn011_converting_an_unreal_consumer() -> None:
    """AC11: every item converts into game/, the report is written, and Unreal is removed."""


@scenario(FEATURE, "Partial conversion keeps Unreal and resumes")
def test_scn012_partial_conversion_keeps_unreal_and_resumes() -> None:
    """AC12: one failure keeps every Unreal file; a rerun converts only that asset."""


@scenario(FEATURE, "Conversion guards and dry run")
def test_scn013_conversion_guards_and_dry_run() -> None:
    """AC13: a dirty tree or a missing .uproject stops before writing; --dry-run writes nothing."""


# --- Given ---------------------------------------------------------------------------------------


@given(
    "a clean Unreal consumer with finalized assets, SourceArt sources, WAVs, a scaffolded backlog, and an Unreal hook"
)
def _clean_consumer(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    assert git(root, "status", "--porcelain") == ""
    settings = (root / ".claude" / "settings.json").read_text(encoding="utf-8")
    assert UNREAL_SCRIPT in settings
    state["root"] = root


@given("a conversion in which one asset fails")
def _one_failure(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    state["root"] = root
    state["tracked_before"] = git(root, "ls-files")
    state["fakes"] = Collaborators(fail={FAILED_ASSET})


@given("a consumer with uncommitted changes")
def _dirty_consumer(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "Game")
    (root / "README.md").write_text("# Game\n\nlocal edit\n", encoding="utf-8")
    state["root"] = root
    state["before"] = snapshot(root)


# --- When ----------------------------------------------------------------------------------------


@when("/convert-to-godot runs")
def _convert_runs(state: dict[str, Any]) -> None:
    fakes = Collaborators()
    state["fakes"] = fakes
    try:
        state["result"], state["printed"] = convert(state["root"], fakes)
        state["error"] = None
    except PipelineError as error:
        state["error"] = error


@when("/convert-to-godot finishes")
def _convert_finishes(state: dict[str, Any]) -> None:
    _run(state, state["fakes"])


# --- Then ----------------------------------------------------------------------------------------


@then("every asset, audio file, and scaffolded entry is converted into game/")
def _all_converted(state: dict[str, Any]) -> None:
    assert state["error"] is None, state["error"]
    result = state["result"]
    fakes: Collaborators = state["fakes"]
    root: Path = state["root"].resolve()
    assert result.exit_code == 0 and result.failures == []
    assert result.converted == ALL_KEYS
    assert fakes.onboard_calls == [root]
    assets = root / "game" / "assets"
    assert sorted(finalized_names(fakes)) == ["Crate", "Hero"]
    assert {export_root for *_rest, export_root in fakes.finalized} == {assets}
    for category, name in (("Props", "Crate"), ("Characters", "Hero")):
        for variant in ("Desktop", "Mobile"):
            assert (assets / category / name / variant / f"{name}.glb").is_file()
    assert (assets / "Audio" / "Theme.ogg").is_file()
    assert (assets / "Audio" / "Click.wav").is_file()
    assert [(kind, name, loop) for kind, name, _wav, loop in fakes.imported] == [
        ("SFX", "Click", False),
        ("Music", "Theme", True),
    ]
    assert fakes.scaffold_calls == 1
    scaffolded = sorted(path.name for path in (root / "game" / "scaffolded").iterdir())
    assert scaffolded == ["Harbor.txt", "Intro.txt", "Inventory.txt"]


@then("godot-conversion-report.md lists the converted and manual-port items")
def _report_lists(state: dict[str, Any]) -> None:
    report = _report(state["root"])
    for key in ALL_KEYS:
        assert f"- `{key}`" in report, key
    assert "## Failed\n\nNone." in report
    for path in MANUAL_PORT:
        assert f"| `{path}` |" in report, path


@then("Content/, Source/, Config/, Plugins/, the .uproject, and the Unreal scripts are removed")
def _unreal_removed(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    assert state["result"].deleted
    for name in (*UNREAL_PATHS, UNREAL_SCRIPT):
        assert not (root / name).exists(), name
    assert tracked(root, [*UNREAL_PATHS, UNREAL_SCRIPT]) == []
    # The Blender side stays: its start script, its hook, and the SourceArt sources.
    assert (root / "scripts" / "start-blender-mcp.sh").is_file()
    assert (root / "SourceArt" / "Props" / "crate.blend").is_file()
    settings = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [
        hook["command"] for group in settings["hooks"]["SessionStart"] for hook in group["hooks"]
    ]
    assert commands == [BLENDER_HOOK]
    assert not any(key.startswith("UE_") for key in settings["env"])


@then(
    "no Unreal file is deleted, the report lists the failure with its code and remediation, and the exit code is non-zero"
)
def _kept_and_reported(state: dict[str, Any]) -> None:
    root: Path = state["root"]
    result = state["result"]
    assert result.exit_code == 1
    assert not result.deleted
    for name in (*UNREAL_PATHS, UNREAL_SCRIPT):
        assert (root / name).exists(), name
    assert git(root, "ls-files") == state["tracked_before"]
    assert [(f.item, f.code, f.remediation) for f in result.failures] == [
        (FAILED_ASSET, FAIL_CODE, FAIL_REMEDIATION)
    ]
    assert f"| `{FAILED_ASSET}` | `{FAIL_CODE}` | {FAIL_REMEDIATION} |" in _report(root)
    assert f"failed {FAILED_ASSET} [{FAIL_CODE}]" in state["printed"]


@then("a rerun converts only the failed asset")
def _rerun_only_failed(state: dict[str, Any]) -> None:
    rerun = Collaborators()
    _run(state, rerun)
    result = state["result"]
    assert result.exit_code == 0
    assert finalized_names(rerun) == ["Crate"]
    assert rerun.imported == []
    assert rerun.scaffold_calls == 0
    assert result.deleted
    assert not (state["root"] / "Game.uproject").exists()


@then('it stops with "convert.dirty_worktree" and writes nothing')
def _dirty_stops(state: dict[str, Any]) -> None:
    error = state["error"]
    assert isinstance(error, PipelineError)
    assert error.code == "convert.dirty_worktree"
    assert error.remediation
    assert snapshot(state["root"]) == state["before"]
    fakes: Collaborators = state["fakes"]
    assert fakes.onboard_calls == [] and fakes.preflight_calls == 0


@then('on a clean consumer without a .uproject it stops with "convert.not_unreal"')
def _not_unreal(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "NoProject", uproject=False)
    before = snapshot(root)
    fakes = Collaborators()
    with pytest.raises(PipelineError) as caught:
        convert(root, fakes)
    assert caught.value.code == "convert.not_unreal"
    assert caught.value.remediation
    assert snapshot(root) == before
    assert fakes.onboard_calls == []


@then(
    "with --dry-run on a valid consumer it prints every planned conversion and deletion and writes nothing"
)
def _dry_run(state: dict[str, Any]) -> None:
    root = make_unreal_consumer(state["tmp"] / "DryRun")
    before = snapshot(root)
    fakes = Collaborators()
    result, printed = convert(root, fakes, dry_run=True)
    assert result.exit_code == 0 and result.dry_run
    assert printed.splitlines() == [
        *(f"PLAN convert {key}" for key in ALL_KEYS),
        "PLAN delete Content/",
        "PLAN delete Source/",
        "PLAN delete Config/",
        "PLAN delete Plugins/",
        "PLAN delete Game.uproject",
        f"PLAN delete {UNREAL_SCRIPT}",
    ]
    assert snapshot(root) == before
    assert git(root, "status", "--porcelain") == ""
    assert fakes.onboard_calls == [] and fakes.finalized == [] and fakes.scaffold_calls == 0


# --- Audio component inference and table refresh (#313 AC1-AC7) ----------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIO_SCRIPT = Path("game") / "systems" / "Audio" / "audio.gd"
AUDIO_TABLE = Path("game") / "systems" / "Audio" / "audio_table.tres"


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
    """#313 AC1: system named Audio without template scaffolds NmgAudio and populated audio_table.tres."""


@scenario(FEATURE, "Other systems are unchanged")
def test_ac2_other_systems_unchanged() -> None:
    """#313 AC2: non-Audio systems keep Node; explicit template: audio keeps working under another name."""


@scenario(FEATURE, "Conversion creates the Audio component from the imported audio")
def test_ac3_conversion_creates_audio_component() -> None:
    """#313 AC3: planned Audio system is scaffolded during conversion with imported sounds and themes."""


@scenario(FEATURE, "Conversion refreshes an existing table after importing audio")
def test_ac4_conversion_refreshes_existing_table() -> None:
    """#313 AC4: existing table is refreshed, listed in report, and unchanged on rerun."""


@scenario(FEATURE, "No Audio system means no Audio files")
def test_ac5_no_audio_system_means_no_files() -> None:
    """#313 AC5: absent Audio system entry produces no game/systems/Audio/ directory."""


@scenario(FEATURE, "A table that cannot be refreshed is reported, not silently skipped")
def test_ac6_duplicate_sound_reported_in_conversion() -> None:
    """#313 AC6: audio.duplicate_sound appears in the report with both files and remediation."""


@scenario(FEATURE, "Docs describe the inferred Audio component")
def test_ac7_docs_describe_inferred_audio_component() -> None:
    """#313 AC7: design contract and skill docs describe inferred Audio scaffold and conversion refresh."""


@given(
    "a design project with an Audio system entry without template and sounds under game/assets/Audio/"
)
def _design_with_inferred_audio(state: dict[str, Any]) -> None:
    root: Path = state["tmp"] / "project"
    state["root"] = root
    _design_doc(root, "systems/audio.md", "---\ntype: system\nname: Audio\n---\n")
    audio_dir = root / "game" / "assets" / "Audio"
    audio_dir.mkdir(parents=True)
    (audio_dir / "Click.wav").write_bytes(b"wav")
    (audio_dir / "Theme.ogg").write_bytes(b"ogg")
    _sync_design(root)


@given('a design project with a plain Inventory system and a Sound system with template "audio"')
def _design_with_inventory_and_sound(state: dict[str, Any]) -> None:
    root: Path = state["tmp"] / "project"
    state["root"] = root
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
        '\n[ext_resource type="Script" path="res://addons/nmg_game_dev/audio/nmg_audio_table.gd"'
        ' id="1_table"]\n'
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
        list_collections=fakes.list_collections,
        out=out,
    )
    state["printed"] = out.getvalue()


@when("a reader looks up how the Audio component is created")
def _lookup_audio_component(state: dict[str, Any]) -> None:
    assert state["docs"]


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


# --- Project nmg-budgets.json parity (#308 AC1-AC4) ----------------------------------------------


@scenario(FEATURE, "Convert honors the project nmg-budgets.json from another working directory")
def test_308_convert_honors_project_budgets_from_other_cwd() -> None:
    """#308 AC1-AC4: convert resolves <root>/nmg-budgets.json regardless of cwd and matches finalize."""


@given(
    "a hero_prop asset with a 38216-triangle Mobile mesh and a project directory with no nmg-budgets.json"
)
def _hero_prop_without_budgets(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from nmg_game_dev.convert.plan import AssetItem

    project: Path = state["tmp"] / "BudgetGame"
    elsewhere: Path = state["tmp"] / "OtherDir"
    elsewhere.mkdir(parents=True, exist_ok=True)
    blend = project / "SourceArt" / "Props" / "GrandArch.blend"
    blend.parent.mkdir(parents=True, exist_ok=True)
    blend.write_bytes(b"blend")
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(elsewhere)
    state["project"] = project
    state["item"] = AssetItem("Props", "GrandArch", "hero_prop", blend)
    state["tris"] = 38_216


@when("convert builds and runs the finalize request from another working directory")
def _run_convert_budget_check(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from nmg_game_dev.pipeline.request import FinalizeRequest
    from tests.unit.convert.test_convert_budgets_regression import _load_budgets

    budgets = _load_budgets()
    captured: list[FinalizeRequest] = []

    def fake_finalize(request: FinalizeRequest) -> dict[str, int]:
        captured.append(request)
        limit = budgets.resolve_budget(
            request.asset_class, budgets_path=request.budgets_path, variant="mobile"
        )["tris"]
        if state["tris"] > limit:
            raise PipelineError(
                code="variants.budget_unreachable",
                message=f"Mobile mesh has {state['tris']} tris > {limit} limit.",
                remediation="Raise the Mobile tris budget in nmg-budgets.json.",
                stage="variants",
            )
        return {"tris": state["tris"], "limit": limit}

    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", fake_finalize)
    state["captured"] = captured
    state["fake_finalize"] = fake_finalize
    try:
        convert_runner.default_finalize(
            state["item"], state["project"] / "game" / "assets", project_dir=state["project"]
        )
        state["budget_error"] = None
    except PipelineError as error:
        state["budget_error"] = error


@then(
    "the request has no budgets file and fails variants.budget_unreachable against the 10000-triangle default"
)
def _fails_without_budgets(state: dict[str, Any]) -> None:
    assert state["captured"][-1].budgets_path is None
    error = state["budget_error"]
    assert isinstance(error, PipelineError)
    assert error.code == "variants.budget_unreachable"
    assert "38216" in error.message and "10000" in error.message


@then(
    "after adding hero_prop tris 40000 to the project nmg-budgets.json convert passes with the same budgets path as finalize"
)
def _passes_with_override_and_matches_finalize(state: dict[str, Any]) -> None:
    from nmg_game_dev.finalize.service import build_request

    project: Path = state["project"]
    budgets_file = project / "nmg-budgets.json"
    budgets_file.write_text(json.dumps({"hero_prop": {"tris": 40000}}) + "\n", encoding="utf-8")
    item = state["item"]
    result = convert_runner.default_finalize(item, project / "game" / "assets", project_dir=project)
    direct = build_request(
        collection=item.name,
        category=item.category,
        asset_class=item.asset_class,
        export_root=project / "game" / "assets",
        blend=item.source,
        root=project,
    )
    assert result == {"tris": 38_216, "limit": 40_000}
    assert state["captured"][-1].budgets_path == budgets_file
    assert state["captured"][-1].budgets_path == direct.budgets_path


# --- Material variants during convert (#317 AC1-AC4) -------------------------------------------


@scenario(FEATURE, "Convert applies material variants declared beside the blend")
def test_317_convert_applies_material_variants_declared_beside_blend() -> None:
    """#317 AC1-AC4: convert resolves beside-.blend declaration and writes variant .tres files."""


@given("a character asset with a Hero.material-variants.json declaration beside its blend")
def _hero_with_material_variants(state: dict[str, Any]) -> None:
    from nmg_game_dev.convert.plan import AssetItem

    project: Path = state["tmp"] / "VariantGame"
    (project / "game").mkdir(parents=True, exist_ok=True)
    (project / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    folder = project / "SourceArt" / "Characters"
    folder.mkdir(parents=True, exist_ok=True)
    blend = folder / "Hero.blend"
    blend.write_bytes(b"blend")
    declaration = folder / "Hero.material-variants.json"
    declaration.write_text(
        json.dumps(
            {
                "schema": 1,
                "material_variants": [
                    {"name": "Red", "material": "M_Hero_Body", "base_color": "Red.png"}
                ],
            }
        ),
        encoding="utf-8",
    )
    (folder / "Red.png").write_bytes(b"png")
    state["project"] = project
    state["declaration"] = declaration
    state["item"] = AssetItem("Characters", "Hero", "character", blend)


@when("convert finalizes the character using fake pipeline steps and Godot client")
def _convert_hero_with_variants(state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, finalize
    from nmg_game_dev.pipeline.steps import STEP_ORDER
    from tests.finalize_fakes import FinalizeGodot
    from tests.unit.convert.test_convert_material_variants_regression import (
        _VariantExportRunner,
    )

    captured: list[FinalizeRequest] = []

    def run_fake_finalize(request: FinalizeRequest) -> object:
        captured.append(request)
        return finalize(
            request,
            steps=STEP_ORDER,
            force=False,
            cache_dir=state["tmp"] / "cache",
            job_dir=state["tmp"] / "jobs" / "convert-hero",
            runner=_VariantExportRunner(request),
            clients=FinalizeClients(godot=FinalizeGodot(state["project"] / "game")),
        )

    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", run_fake_finalize)
    state["captured"] = captured
    convert_runner.default_finalize(
        state["item"], state["project"] / "game" / "assets", project_dir=state["project"]
    )


@then("the request carries the absolute declaration path matching finalize build_request")
def _request_carries_declaration(state: dict[str, Any]) -> None:
    from nmg_game_dev.finalize.service import build_request

    item = state["item"]
    project: Path = state["project"]
    direct = build_request(
        collection=item.name,
        category=item.category,
        asset_class=item.asset_class,
        export_root=project / "game" / "assets",
        blend=item.source,
        root=project,
    )
    actual = state["captured"][-1].material_variants_path
    assert actual == state["declaration"].resolve()
    assert actual.is_absolute()
    assert actual == direct.material_variants_path


@then("M_Hero_Body_Red.tres is written in both Desktop and Mobile asset folders")
def _variant_tres_written(state: dict[str, Any]) -> None:
    assets: Path = state["project"] / "game" / "assets" / "Characters" / "Hero"
    for variant in ("Desktop", "Mobile"):
        tres = assets / variant / "M_Hero_Body_Red.tres"
        assert tres.is_file(), tres
        text = tres.read_text(encoding="utf-8")
        assert text.startswith('[gd_resource type="StandardMaterial3D"')
        assert 'resource_name = "M_Hero_Body_Red"' in text
