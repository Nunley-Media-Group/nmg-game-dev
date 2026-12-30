"""Contract for the /generate-audio skill: frontmatter, one take, instrumental music, prompts.

FR1 (frontmatter and flow), AC5 (music is instrumental unless vocals come with lyrics), and AC6
(prompts come only from the brief, one take, import_audio). The hook that enforces one take is
covered by tests/unit/test_generate_audio_guard_hook.py.
"""

from __future__ import annotations

import runpy

import pytest

from tests.ship_fakes import REPO_ROOT, parse_frontmatter

SKILL = REPO_ROOT / "skills" / "generate-audio" / "SKILL.md"
DOCS = REPO_ROOT / "docs" / "mcp" / "elevenlabs.md"
HOOK = REPO_ROOT / "hooks" / "generate_audio_guard.py"
# Every identifier the hook guards (#285 FR4). Read from the hook source so the skill cannot drift.
GUARDED_NODE_TYPES: tuple[str, ...] = tuple(runpy.run_path(str(HOOK))["AUDIO_NODE_TYPES"])

# Body phrases the contract requires. Each must appear in the SKILL.md body.
REQUIRED_PHRASES = [
    "nmg-providers.json",
    "get_provider_config",
    "creative_get_model_schema",
    "instrumental",
    "lyrics",
    "creative_get_model_guide",
    "docs/design/systems/audio.md",
    "generations_count: 1",
    "import_audio",
    "Add no genre, instrument, mood, or vocal element",
    "name ending in `Loop`",
]

FORBIDDEN_PHRASES = [
    "lyria-4",
    "gemini-3.8-flash-tts",
    "gemini-tts",
    "generate_gemini_music",
    "generate_gemini_speech",
    "gemini-audio.md",
]


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _flow(text: str) -> str:
    start = text.index("## Flow")
    end = text.index("## Failure modes and remediation")
    return text[start:end]


def _failure_modes(text: str) -> str:
    start = text.index("## Failure modes and remediation")
    end = text.index("## Test fixtures")
    return text[start:end]


def test_frontmatter_declares_the_fr1_contract() -> None:
    """FR1: name, a one-line trigger description, the MCPs, no env, and autonomy."""
    text = _text()
    fields = parse_frontmatter(text)
    assert fields["name"] == "generate-audio"
    description = fields["description"]
    assert description
    assert "\n" not in description
    # A colon followed by a space ends a YAML plain scalar, so the frontmatter would not parse.
    assert ": " not in description
    assert "ElevenLabs" in description
    assert "sound effect" in description
    assert "music" in description
    assert "speech" in description
    assert "Lyria" not in description
    assert "Gemini" not in description
    assert fields["required_mcp"] == "[finalize]"
    assert fields["required_env"] == "[]"
    assert fields["unattended_safe"] == "true"


def test_body_carries_the_required_rules() -> None:
    """AC5, AC6: the body names the schema, guide, instrumental, lyrics, one take, and import."""
    text = _text()
    for phrase in REQUIRED_PHRASES:
        assert phrase in text, f"SKILL.md does not contain {phrase!r}"
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in text, f"SKILL.md must not contain {phrase!r}"


def test_flow_reads_the_schema_before_generating() -> None:
    """AC5: the model schema, and its instrumental option, are read before any generation call."""
    flow = _flow(_text())
    schema = flow.index("creative_get_model_schema")
    instrumental = flow.index("instrumental")
    generate = flow.index("Generate and wait")
    assert schema < generate
    assert instrumental < generate


def test_music_is_instrumental_unless_vocals_come_with_lyrics() -> None:
    """AC5: instrumental stays set unless vocals are asked for with lyrics; then only lyrics."""
    flow = _flow(_text())
    assert "unless the developer explicitly asked for vocals and supplied lyrics" in flow
    assert "only the developer's lyrics" in flow


def test_prompt_comes_only_from_the_brief() -> None:
    """AC6: the prompt is built from the request and the design-doc entry, and nothing else."""
    flow = _flow(_text())
    read_brief = flow.index("Read the brief")
    write_prompt = flow.index("Write the prompt")
    assert read_brief < write_prompt
    assert "docs/design/systems/audio.md" in flow
    assert "Add no genre, instrument, mood, or vocal element" in flow


def test_flow_routes_providers_and_forbids_browser_automation() -> None:
    """#342 AC1, AC2, AC5: resolve per role from nmg-providers.json; zero browser automation."""
    text = _text()
    flow = _flow(text)
    assert "Resolve the provider" in flow
    assert "python -m nmg_game_dev.providers resolve" in flow
    assert "per-request substitution" in flow
    assert "without modifying `nmg-providers.json`" in flow
    assert "gemini.google.com" in text  # explicitly says there is no automation of it
    assert "wake-antigravity-browser.sh" not in text
    assert "browser subagent" not in text.lower()
    assert "webview_browser" not in text


def test_flow_takes_one_take_then_downloads_and_imports() -> None:
    """AC6: one take on every call, then the save and import_audio step, in that order."""
    flow = _flow(_text())
    one_take = flow.index("generations_count: 1")
    download = flow.index("Save and import")
    assert one_take < download
    assert "import_audio" in flow[download:]
    assert "PascalCase" in flow[download:]


def test_failure_modes_cover_the_denial_and_the_missing_brief() -> None:
    """FR1: a denied call is retried once at 1, and a missing design entry adds nothing."""
    failures = _failure_modes(_text())
    assert "generations_count: 1" in failures
    assert "retry it once" in failures
    assert "design docs have no entry" in failures
    assert "add nothing" in failures


def test_import_step_reports_refresh_warning_and_says_the_sound_is_still_imported() -> None:
    """#302 AC4 / FR6: step 8 reports refresh_warning, and the sound stays imported."""
    text = _text()
    flow = _flow(text)
    step = flow[flow.index("8. **Save and import.**") :]
    assert "refresh_warning" in step
    assert "remediation" in step
    assert "still imported" in step
    assert "refresh_warning" in _failure_modes(text)


# --- AC4 / FR4 (#285): the skill and the docs name every guarded node type, one take each ---


def _one_take_step(text: str) -> str:
    start = text.index("6. **One take.**")
    end = text.index("7. **Generate and wait.**")
    return text[start:end]


def _guarded_docs_section() -> str:
    text = DOCS.read_text(encoding="utf-8")
    start = text.index("### Guarded node types")
    end = text.index("## Parameters")
    return text[start:end]


def test_intro_says_the_hook_covers_speech_and_every_audio_in_flow_node() -> None:
    """AC4: the intro names the hook's coverage: speech and every audio in-flow node type."""
    text = _text()
    intro = text[: text.index("## Flow")]
    assert "creative_generate_speech" in intro
    assert "creative_generate_in_flow" in intro


@pytest.mark.parametrize("node_type", GUARDED_NODE_TYPES)
def test_one_take_step_names_each_guarded_type_with_generations_count_1(node_type: str) -> None:
    """AC4 / FR4: step 5 names the identifier and says generations_count: 1 applies to it."""
    step = _one_take_step(_text())
    assert f"`{node_type}`" in step
    assert "generations_count: 1" in step


@pytest.mark.parametrize("node_type", GUARDED_NODE_TYPES)
def test_docs_guarded_section_names_each_type_with_generations_count_1(node_type: str) -> None:
    """AC4 / FR3: the docs' guarded section names the identifier and states generations_count: 1."""
    section = _guarded_docs_section()
    assert f"`{node_type}`" in section
    assert "generations_count: 1" in section
