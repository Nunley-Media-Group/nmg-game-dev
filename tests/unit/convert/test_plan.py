"""``discover``: assets with case-insensitive sources, audio, scaffolds, manual port, deletions."""

from __future__ import annotations

import json
from pathlib import Path

from nmg_game_dev.convert.plan import AssetItem, AudioItem, ScaffoldItem, discover
from tests.convert_fakes import _backlog_entry, make_unreal_consumer, snapshot


def test_discover_lists_every_item_without_writing(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    before = snapshot(root)

    plan = discover(root)

    assert snapshot(root) == before
    assert plan.assets == [
        AssetItem("Characters", "Hero", "character", root / "SourceArt/Characters/HERO.blend"),
        AssetItem("Props", "Crate", "standard_prop", root / "SourceArt/Props/crate.blend"),
    ]
    assert plan.audio == [
        AudioItem("SFX", "Click", root / "SourceArt/Audio/SFX/Click.wav", False),
        AudioItem("Music", "Theme", root / "SourceArt/Audio/Music/Theme.wav", True),
    ]
    assert plan.scaffolds == [
        ScaffoldItem("mission", "Intro"),
        ScaffoldItem("region", "Harbor"),
        ScaffoldItem("system", "Inventory"),
    ]
    assert [item.key for item in plan.items] == [
        "asset:Characters/Hero",
        "asset:Props/Crate",
        "audio:SFX/Click",
        "audio:Music/Theme",
        "scaffold:mission/Intro",
        "scaffold:region/Harbor",
        "scaffold:system/Inventory",
    ]


def test_manual_port_lists_source_levels_and_unfinalized_uassets(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    rows = {row.path: row.reason for row in discover(root).manual_port}
    assert rows == {
        "Source/Game/Game.cpp": "C++ game code",
        "Source/Game/Game.h": "C++ game code",
        "Content/Maps/Main.umap": "level",
        "Content/Misc/Stray.uasset": "asset that finalize did not produce",
    }


def test_deletions_name_only_existing_unreal_paths(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    assert discover(root).deletions == [
        "Content/",
        "Source/",
        "Config/",
        "Plugins/",
        "Game.uproject",
        "scripts/start-unreal-mcp.sh",
    ]
    (root / "scripts" / "start-unreal-mcp.sh").unlink()
    for name in ("Config", "Plugins"):
        for path in sorted((root / name).rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        (root / name).rmdir()
    assert discover(root).deletions == ["Content/", "Source/", "Game.uproject"]


def test_missing_source_is_an_item_problem(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    (root / "SourceArt" / "Props" / "crate.blend").unlink()
    calls: list[Path] = []

    def reader(path: Path) -> frozenset[str]:
        calls.append(path)
        return frozenset({"Hero"})

    crate = next(
        item for item in discover(root, list_collections=reader).assets if item.name == "Crate"
    )
    assert crate.source is None
    assert crate.problem is not None
    assert crate.problem.code == "convert.source_missing"
    assert "Crate.blend" in crate.problem.message
    assert "Crate_rigged.blend" in crate.problem.message
    assert "Crate.blend" in crate.problem.remediation
    assert "Crate_rigged.blend" in crate.problem.remediation
    # Only Hero's candidate was inspected; Crate had no candidates.
    assert [path.name for path in calls] == ["HERO.blend"]


def test_several_sources_are_ambiguous(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    other = root / "SourceArt" / "Old" / "CRATE.blend"
    other.parent.mkdir()
    other.write_bytes(b"blend")
    crate = next(item for item in discover(root).assets if item.name == "Crate")
    assert crate.problem is not None
    assert crate.problem.code == "convert.source_ambiguous"
    assert "SourceArt/Old/CRATE.blend" in crate.problem.message
    assert "SourceArt/Props/crate.blend" in crate.problem.message


def test_blend_backups_do_not_count_as_sources(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    (root / "SourceArt" / "Props" / "crate.blend1").write_bytes(b"backup")
    crate = next(item for item in discover(root).assets if item.name == "Crate")
    assert crate.problem is None


def test_unreadable_sidecar_is_an_item_problem(tmp_path: Path) -> None:
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    (root / "Content" / "Props" / "Crate" / "Mobile" / "nmg-asset.json").write_text("{")
    crate = next(item for item in discover(root).assets if item.name == "Crate")
    assert crate.problem is not None and crate.problem.code == "convert.sidecar_invalid"


def test_empty_project_plans_nothing(tmp_path: Path) -> None:
    plan = discover(tmp_path)
    assert plan.items == [] and plan.manual_port == [] and plan.deletions == []


def test_discover_includes_planned_audio_systems_only(tmp_path: Path) -> None:
    """#313 FR3: planned Audio/template:audio systems are planned; other planned entries are not."""
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    path = root / "docs" / "design" / "backlog.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"].extend(
        [
            _backlog_entry("system", "Audio", "planned"),
            _backlog_entry("system", "Sound", "planned", template="audio"),
            _backlog_entry("system", "Unused", "planned"),
            _backlog_entry("system", "OldAudio", "orphaned", template="audio"),
            _backlog_entry("region", "Audio", "planned"),
        ]
    )
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    scaffolds = discover(root).scaffolds
    assert scaffolds == [
        ScaffoldItem("mission", "Intro"),
        ScaffoldItem("region", "Harbor"),
        ScaffoldItem("system", "Audio"),
        ScaffoldItem("system", "Inventory"),
        ScaffoldItem("system", "Sound"),
    ]


def test_selects_rigged_candidate_containing_collection_over_stale_exact_name(
    tmp_path: Path,
) -> None:
    """#311 AC1: stale Hero.blend without collection is skipped in favor of Hero_rigged.blend."""
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    rigged = root / "SourceArt" / "Characters" / "hero_rigged.blend"
    rigged.write_bytes(b"blend")
    stale = root / "SourceArt" / "Characters" / "HERO.blend"
    collections: dict[Path, frozenset[str]] = {
        stale: frozenset({"OldScene"}),
        rigged: frozenset({"Hero", "Rig"}),
        root / "SourceArt" / "Props" / "crate.blend": frozenset({"Crate"}),
    }

    plan = discover(root, list_collections=collections.__getitem__)
    hero = next(item for item in plan.assets if item.name == "Hero")
    crate = next(item for item in plan.assets if item.name == "Crate")
    assert hero.problem is None and hero.source == rigged
    assert crate.problem is None and crate.source == root / "SourceArt" / "Props" / "crate.blend"


def test_no_candidate_containing_collection_reports_source_collection_missing(
    tmp_path: Path,
) -> None:
    """#311 AC3: candidates without the <Name> collection fail up front naming each checked."""
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    rigged = root / "SourceArt" / "Characters" / "hero_rigged.blend"
    rigged.write_bytes(b"blend")
    calls: list[Path] = []

    def reader(path: Path) -> frozenset[str]:
        calls.append(path)
        return frozenset({"Crate"}) if path.name == "crate.blend" else frozenset({"Other"})

    hero = next(
        item for item in discover(root, list_collections=reader).assets if item.name == "Hero"
    )
    assert hero.source is None
    assert hero.problem is not None
    assert hero.problem.code == "convert.source_collection_missing"
    assert "SourceArt/Characters/HERO.blend" in hero.problem.message
    assert "SourceArt/Characters/hero_rigged.blend" in hero.problem.message
    assert "Hero" in hero.problem.remediation
    # Each candidate file is inspected at most once per discover().
    assert len(calls) == len(set(calls))


def test_multiple_candidates_with_collection_remain_ambiguous(tmp_path: Path) -> None:
    """#311 AC5: two candidates that both contain <Name> fail with convert.source_ambiguous."""
    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    rigged = root / "SourceArt" / "Characters" / "hero_rigged.blend"
    rigged.write_bytes(b"blend")

    hero = next(
        item
        for item in discover(root, list_collections=lambda _p: frozenset({"Hero", "Crate"})).assets
        if item.name == "Hero"
    )
    assert hero.source is None
    assert hero.problem is not None
    assert hero.problem.code == "convert.source_ambiguous"
    assert "SourceArt/Characters/HERO.blend" in hero.problem.message
    assert "SourceArt/Characters/hero_rigged.blend" in hero.problem.message


def test_audio_plan_resolves_loop_from_audio_json_then_name_then_folder_default(
    tmp_path: Path,
) -> None:
    """#312 AC4: audio.json overrides name/folder defaults; *loop suffix overrides SFX default."""
    from nmg_game_dev.audio import settings as sound_settings

    root = make_unreal_consumer(tmp_path / "Game", commit=False)
    sfx_dir = root / "SourceArt" / "Audio" / "SFX"
    (sfx_dir / "EngineLoop.wav").write_bytes(b"RIFFengine")
    (sfx_dir / "Loophole.wav").write_bytes(b"RIFFhole")
    (sfx_dir / "OverriddenLoop.wav").write_bytes(b"RIFFover")
    music_dir = root / "SourceArt" / "Audio" / "Music"
    (music_dir / "Fanfare.wav").write_bytes(b"RIFFfanfare")
    sound_settings.save(
        root,
        "OverriddenLoop",
        "sfx",
        False,
        sound_settings.FinishSettings(loudness_lufs=-16.0),
    )
    sound_settings.save(
        root,
        "Fanfare",
        "music",
        False,
        sound_settings.FinishSettings(loudness_lufs=-18.0),
    )

    audio = {item.name: item.loop for item in discover(root).audio}
    assert audio == {
        "Click": False,
        "EngineLoop": True,
        "Loophole": False,
        "OverriddenLoop": False,
        "Fanfare": False,
        "Theme": True,
    }
