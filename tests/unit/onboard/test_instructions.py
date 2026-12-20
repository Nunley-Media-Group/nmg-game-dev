"""The marked CLAUDE.md / AGENTS.md block is added once and replaced in place (#7 FR4, AC1, AC8;
#112 FR8, AC7)."""

from __future__ import annotations

from pathlib import Path

from nmg_game_dev.onboard.instructions import BEGIN, END, block_text, upsert_block


def test_claude_md_is_created_when_missing(tmp_path: Path) -> None:
    target = tmp_path / "CLAUDE.md"
    result = upsert_block("agent_instructions:CLAUDE.md", target, create=True)
    assert result is not None and result.status == "installed"
    text = target.read_text()
    assert text.count(BEGIN) == 1 and text.count(END) == 1
    assert "docs/nmg-game-dev/asset-contract.md" in text


def test_block_links_the_design_contract_and_design_dir() -> None:
    """AC7: the block links docs/nmg-game-dev/design-contract.md and docs/design/, inside the
    markers."""
    text = block_text()
    assert text.startswith(f"{BEGIN}\n") and text.endswith(f"\n{END}")
    assert "](docs/nmg-game-dev/design-contract.md)" in text
    assert "](docs/design/)" in text


def test_block_routes_blender_asset_work_to_model_asset() -> None:
    """AC2 (#130): the block tells the agent to run /model-asset for Blender asset authoring and
    editing, exempts scene inspection and /finalize-asset, and stays inside the markers."""
    text = block_text()
    assert text.startswith(f"{BEGIN}\n") and text.endswith(f"\n{END}")
    assert "Run `/model-asset` for any asset authoring or editing in Blender" in text
    assert "Scene inspection and `/finalize-asset` runs do not need it." in text


def test_block_keeps_the_asset_contract_link_with_the_routing() -> None:
    """AC5 (#130): the asset-contract and design-contract links remain beside the routing."""
    text = block_text()
    assert "](docs/nmg-game-dev/asset-contract.md)" in text
    assert "](docs/nmg-game-dev/design-contract.md)" in text


def test_block_documents_provider_routing_and_overrides() -> None:
    """AC7 (#340): the marked block points at nmg-providers.json and get_provider_config."""
    text = block_text()
    assert text.startswith(f"{BEGIN}\n") and text.endswith(f"\n{END}")
    assert "nmg-providers.json" in text
    assert "get_provider_config" in text
    assert "per-request provider substitutions" in text


def test_claude_md_created_with_block_links_both_design_paths(tmp_path: Path) -> None:
    target = tmp_path / "CLAUDE.md"
    upsert_block("agent_instructions:CLAUDE.md", target, create=True)
    text = target.read_text()
    assert text.count("](docs/nmg-game-dev/design-contract.md)") == 1
    assert text.count("](docs/design/)") == 1
    assert text.count(BEGIN) == 1 and text.count(END) == 1


def test_block_is_appended_once_and_keeps_existing_text(tmp_path: Path) -> None:
    target = tmp_path / "CLAUDE.md"
    target.write_text("# Game\n\nNotes.")
    upsert_block("agent_instructions:CLAUDE.md", target, create=True)
    once = target.read_text()

    again = upsert_block("agent_instructions:CLAUDE.md", target, create=True)

    assert again is not None and again.status == "unchanged"
    assert target.read_text() == once
    assert once.startswith("# Game\n\nNotes.")
    assert once.count(BEGIN) == 1


def test_stale_block_is_replaced_in_place(tmp_path: Path) -> None:
    target = tmp_path / "CLAUDE.md"
    target.write_text(f"Top\n{BEGIN}\nold text\n{END}\nBottom\n")
    result = upsert_block("agent_instructions:CLAUDE.md", target, create=True)
    assert result is not None and result.status == "refreshed"
    text = target.read_text()
    assert text.startswith("Top\n") and text.endswith("Bottom\n")
    assert "old text" not in text and text.count(BEGIN) == 1


def test_agents_md_is_touched_only_when_present(tmp_path: Path) -> None:
    missing = tmp_path / "AGENTS.md"
    assert upsert_block("agent_instructions:AGENTS.md", missing, create=False) is None
    assert not missing.exists()

    present = tmp_path / "AGENTS.md"
    present.write_text("Agents\n")
    result = upsert_block("agent_instructions:AGENTS.md", present, create=False)
    assert result is not None and result.status == "installed"
    assert present.read_text().count(BEGIN) == 1
