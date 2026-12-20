"""Exit codes and printed lines of the design sync and scaffold commands (#112, #249).

Every test passes ``--project`` as ``tmp_path``, so no test touches the real repo.
"""

from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest

from nmg_game_dev.design.__main__ import main
from nmg_game_dev.design.paths import backlog_path

REGION_FILE = "game/levels/OldTown/OldTown.tscn"

REGION = """\
---
type: region
name: Old Town
---
"""

PROP = """\
---
type: prop
name: Crate
asset_class: standard_prop
category: Props
---
"""


def _cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def _write(root: Path, relative: str, text: str) -> None:
    path = root / "docs" / "design" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sync(root: Path) -> None:
    code, _out, err = _cli(["sync", "--project", str(root)])
    assert code == 0, err


def test_sync_on_a_fresh_project_prints_planned_lines_and_exits_0(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _write(tmp_path, "props/crate.md", PROP)

    code, out, err = _cli(["sync", "--project", str(tmp_path)])

    assert code == 0
    assert err == ""
    assert out.splitlines() == [
        "planned prop Crate: docs/design/props/crate.md",
        "planned region OldTown: docs/design/regions/old-town.md",
    ]
    assert backlog_path(tmp_path).is_file()


def test_sync_with_design_errors_prints_every_error_and_keeps_the_backlog(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _sync(tmp_path)
    before = backlog_path(tmp_path).read_bytes()
    _write(tmp_path, "props/bad-type.md", "---\ntype: spaceship\nname: Ship\n---\n")
    _write(tmp_path, "regions/no-frontmatter.md", "# Old Town\n")

    code, out, _err = _cli(["sync", "--project", str(tmp_path)])

    assert code == 1
    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("error design.unknown_type docs/design/props/bad-type.md: type — ")
    assert lines[1].startswith(
        "error design.frontmatter_missing docs/design/regions/no-frontmatter.md: frontmatter — "
    )
    assert backlog_path(tmp_path).read_bytes() == before


def test_sync_without_a_design_directory_exits_1_with_dir_missing(tmp_path: Path) -> None:
    code, out, _err = _cli(["sync", "--project", str(tmp_path)])

    assert code == 1
    assert out.startswith("error design.dir_missing docs/design: directory — ")
    assert not backlog_path(tmp_path).exists()


def _godot_project(root: Path) -> None:
    (root / "game").mkdir(parents=True, exist_ok=True)
    (root / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")


def test_scaffold_exits_0_when_every_item_scaffolds(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _sync(tmp_path)
    _godot_project(tmp_path)

    code, out, err = _cli(["scaffold", "--project", str(tmp_path)])

    assert code == 0
    assert out == f"created region OldTown: {REGION_FILE}\n"
    assert err == ""
    assert (tmp_path / REGION_FILE).is_file()


def test_scaffold_exits_1_when_an_item_fails(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _sync(tmp_path)
    _godot_project(tmp_path)
    (tmp_path / "game" / "levels").write_text("not a folder", encoding="utf-8")

    code, out, _err = _cli(["scaffold", "--project", str(tmp_path)])

    assert code == 1
    assert out.startswith(f"error design.scaffold_failed OldTown: {REGION_FILE}: ")


def test_scaffold_exits_1_when_the_godot_project_is_missing(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _sync(tmp_path)

    code, out, err = _cli(["scaffold", "--project", str(tmp_path)])

    assert code == 1
    assert out == ""
    assert "ERROR [design.godot_project_missing] " in err
    assert "Remediation: Run /onboard-consumer" in err
    assert not (tmp_path / "game").exists()


def test_scaffold_exits_1_with_a_message_when_the_backlog_is_missing(tmp_path: Path) -> None:
    _write(tmp_path, "regions/old-town.md", REGION)
    _godot_project(tmp_path)

    code, _out, err = _cli(["scaffold", "--project", str(tmp_path)])

    assert code == 1
    assert "does not exist" in err
    assert "python -m nmg_game_dev.design sync" in err
    assert sorted(p.name for p in (tmp_path / "game").iterdir()) == ["project.godot"]


def test_scaffold_has_no_url_option(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as caught:
        _cli(["scaffold", "--project", str(tmp_path), "--url", "http://127.0.0.1:1/mcp"])
    assert caught.value.code == 2


def test_the_module_runs_as_a_script(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "nmg_game_dev.design", "scaffold", "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "--project" in result.stdout
    assert "NAME" in result.stdout
    assert "design.unknown_entry" in result.stdout
    assert "--url" not in result.stdout


# --- Named entries (#327 AC1-AC8, FR6) -----------------------------------------------------------


def _four_entry_project(root: Path) -> None:
    _write(root, "regions/old-town.md", REGION)
    _write(root, "regions/harbor.md", "---\ntype: region\nname: Harbor\n---\n")
    _write(root, "missions/first-delivery.md", "---\ntype: mission\nname: First Delivery\n---\n")
    _write(root, "systems/inventory.md", "---\ntype: system\nname: Inventory\n---\n")
    _sync(root)
    _godot_project(root)


def _statuses(root: Path) -> dict[str, str]:
    from nmg_game_dev.design import backlog

    return {entry.asset_name: entry.status for entry in backlog.load(backlog_path(root))}


def test_scaffold_named_entries_only_writes_and_marks_those_entries(tmp_path: Path) -> None:
    """#327 AC1 & AC2: named entries are created and marked; unnamed entries are untouched."""
    _four_entry_project(tmp_path)

    code, out, err = _cli(["scaffold", "--project", str(tmp_path), "FirstDelivery", "Inventory"])

    assert code == 0 and err == ""
    assert out.splitlines() == [
        "created mission FirstDelivery: game/missions/FirstDelivery.tres",
        "created system Inventory: game/systems/Inventory/inventory.gd",
    ]
    assert (tmp_path / "game/missions/FirstDelivery.tres").is_file()
    assert (tmp_path / "game/systems/Inventory/inventory.gd").is_file()
    assert not (tmp_path / "game/levels").exists()
    assert _statuses(tmp_path) == {
        "FirstDelivery": "scaffolded",
        "Harbor": "planned",
        "Inventory": "scaffolded",
        "OldTown": "planned",
    }


def test_scaffold_matches_entry_name_or_asset_name_and_deduplicates(tmp_path: Path) -> None:
    """#327 AC3: entry name and asset name resolve to the same entry and scaffold once."""
    _four_entry_project(tmp_path)

    code, out, err = _cli(["scaffold", "--project", str(tmp_path), "Old Town", "OldTown"])

    assert code == 0 and err == ""
    assert out.splitlines() == [f"created region OldTown: {REGION_FILE}"]
    assert (tmp_path / REGION_FILE).is_file()
    assert _statuses(tmp_path)["OldTown"] == "scaffolded"
    assert _statuses(tmp_path)["Harbor"] == "planned"


def test_scaffold_unknown_name_fails_before_writing_anything(tmp_path: Path) -> None:
    """#327 AC4: unknown name prints design.unknown_entry and writes neither files nor backlog."""
    _four_entry_project(tmp_path)
    before = backlog_path(tmp_path).read_bytes()

    code, out, err = _cli(["scaffold", "--project", str(tmp_path), "Harbor", "Harbour"])

    assert code == 1 and err == ""
    assert out.splitlines() == [
        "error design.unknown_entry Harbour: no backlog entry has this name or asset name"
    ]
    assert not (tmp_path / "game/levels").exists()
    assert backlog_path(tmp_path).read_bytes() == before


def test_scaffold_asset_entry_name_fails_before_writing_anything(tmp_path: Path) -> None:
    """#327 AC5: asset entries are rejected as non-scaffoldable with exit 1 and no writes."""
    _write(tmp_path, "props/crate.md", PROP)
    _sync(tmp_path)
    _godot_project(tmp_path)
    before = backlog_path(tmp_path).read_bytes()

    code, out, err = _cli(["scaffold", "--project", str(tmp_path), "Crate"])

    assert code == 1 and err == ""
    assert "error design.unknown_entry Crate: " in out
    assert "asset entries are not scaffolded" in out
    assert sorted(p.name for p in (tmp_path / "game").iterdir()) == ["project.godot"]
    assert backlog_path(tmp_path).read_bytes() == before


def test_scaffold_multiple_bad_names_reports_each_and_writes_nothing(tmp_path: Path) -> None:
    """#327 FR4: every bad name gets its own error line."""
    _write(tmp_path, "props/crate.md", PROP)
    _sync(tmp_path)
    _godot_project(tmp_path)

    code, out, _err = _cli(["scaffold", "--project", str(tmp_path), "Missing", "Crate", "Missing"])

    assert code == 1
    lines = out.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("error design.unknown_entry Missing: ")
    assert lines[1].startswith("error design.unknown_entry Crate: ")


def test_scaffold_named_entry_preserves_existing_error_unchanged_and_skipped_lines(
    tmp_path: Path,
) -> None:
    """#327 AC7: named unknown_reference, unchanged, and skipped behave as in all-entries runs."""
    import dataclasses

    from nmg_game_dev.design import backlog

    _four_entry_project(tmp_path)
    # 1. Invalid terrain reference on Harbor -> design.unknown_reference, exit 1.
    path = backlog_path(tmp_path)
    updated = [
        dataclasses.replace(entry, fields={**entry.fields, "terrain": "Ghost"})
        if entry.asset_name == "Harbor"
        else entry
        for entry in backlog.load(path)
    ]
    backlog.write_atomic(path, backlog.dump(updated))
    code, out, _err = _cli(["scaffold", "--project", str(tmp_path), "Harbor"])
    assert code == 1
    assert out.startswith("error design.unknown_reference Harbor: ")

    # 2. Already-present file on Inventory -> unchanged, exit 0.
    inv = tmp_path / "game/systems/Inventory/inventory.gd"
    inv.parent.mkdir(parents=True)
    inv.write_text("# existing\n", encoding="utf-8")
    code, out, _err = _cli(["scaffold", "--project", str(tmp_path), "Inventory"])
    assert code == 0
    assert out == "unchanged system Inventory: game/systems/Inventory/inventory.gd\n"
    assert inv.read_text(encoding="utf-8") == "# existing\n"

    # 3. Orphaned entry on OldTown -> skipped, exit 0.
    (tmp_path / "docs/design/regions/old-town.md").unlink()
    _sync(tmp_path)
    code, out, _err = _cli(["scaffold", "--project", str(tmp_path), "OldTown"])
    assert code == 0
    assert out == "skipped region OldTown: docs/design/regions/old-town.md\n"


def test_scaffold_named_audio_system_also_creates_audio_table(tmp_path: Path) -> None:
    """#327 FR6: scaffolding an Audio system by name writes audio.gd and audio_table.tres."""
    _four_entry_project(tmp_path)
    _write(tmp_path, "systems/audio.md", "---\ntype: system\nname: Audio\n---\n")
    _sync(tmp_path)

    code, out, err = _cli(["scaffold", "--project", str(tmp_path), "Audio"])

    assert code == 0 and err == ""
    assert out.splitlines() == [
        "created system Audio: game/systems/Audio/audio.gd",
        "created system Audio: game/systems/Audio/audio_table.tres",
    ]
    assert (tmp_path / "game/systems/Audio/audio.gd").is_file()
    assert (tmp_path / "game/systems/Audio/audio_table.tres").is_file()
    assert _statuses(tmp_path)["Audio"] == "scaffolded"
    assert _statuses(tmp_path)["Inventory"] == "planned"
