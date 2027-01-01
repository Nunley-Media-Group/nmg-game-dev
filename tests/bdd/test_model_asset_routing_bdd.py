# ruff: noqa: E501  -- step decorators repeat the Gherkin text verbatim, so they run long.
"""pytest-bdd bindings for model_asset_routing.feature: SCN001-SCN005 of #130.

The reminder hook runs as a real subprocess (``sys.executable hooks/model_asset_reminder.py``) with
``NMG_GAME_DEV_HOOK_STATE_DIR`` under ``tmp_path``, so nothing touches the real temp directory. The
onboarding block is written into a temp ``CLAUDE.md``. ``OLD_BLOCK`` is the 0.21.0 block text.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.onboard.instructions import BEGIN, END, block_text, upsert_block
from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, finalize
from nmg_game_dev.pipeline.steps import STEP_ORDER, effective_steps
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot
from tests.ship_fakes import parse_frontmatter

FEATURE = "model_asset_routing.feature"
REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "skills" / "model-asset" / "SKILL.md"
HOOK = REPO_ROOT / "hooks" / "model_asset_reminder.py"

# The nmg-game-dev block /onboard-consumer wrote at 0.21.0, before the #130 routing paragraph.
OLD_BLOCK = (
    f"{BEGIN}\n"
    "## nmg-game-dev asset contract\n\n"
    "Assets authored for this project follow [the asset contract](docs/nmg-game-dev/asset-contract.md). Read it "
    "before you author, finalize, or import an asset.\n"
    "Design docs in [docs/design/](docs/design/) follow [the design contract]"
    "(docs/nmg-game-dev/design-contract.md). Read it before you write or change a design doc.\n"
    f"{END}"
)


@pytest.fixture
def state(tmp_path: Path) -> dict[str, Any]:
    return {"tmp": tmp_path, "state_dir": tmp_path / "hook-state", "results": [], "fields": {}}


def _run_hook(stdin_text: str, state_dir: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, NMG_GAME_DEV_HOOK_STATE_DIR=str(state_dir))
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=30,
    )


def _execute_blender_code_event(session_id: str) -> str:
    return json.dumps(
        {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "mcp__blender__execute_blender_code",
        }
    )


# --- SCN001: the skill description states its trigger ---


@given("the frontmatter of skills/model-asset/SKILL.md")
def _skill_frontmatter(state: dict[str, Any]) -> None:
    state["text"] = SKILL.read_text(encoding="utf-8")
    state["fields"] = parse_frontmatter(state["text"])


@when("its description is read")
def _read_description(state: dict[str, Any]) -> None:
    state["description"] = state["fields"]["description"]


@then(
    "it is one line that says the skill is used whenever creating or changing an asset's geometry or materials in Blender"
)
def _description_one_line_trigger(state: dict[str, Any]) -> None:
    raw = [line for line in state["text"].splitlines() if line.startswith("description:")]
    assert len(raw) == 1, "the description must be a single frontmatter line"
    description = state["description"]
    assert description
    assert "\n" not in description
    # A colon followed by a space ends a YAML plain scalar, so the frontmatter would not parse.
    assert ": " not in description, "description has ': ', which breaks the YAML frontmatter"
    assert (
        "whenever you create or change an asset's geometry or materials in Blender" in description
    )


@then('it contains "freeform" and "Blender MCP"')
def _description_keeps_terms(state: dict[str, Any]) -> None:
    description = state["description"]
    assert "freeform" in description
    assert "Blender MCP" in description


# --- SCN002: onboarding refreshes the block with the /model-asset routing ---


@given("a consumer CLAUDE.md holding the 0.21.0 nmg-game-dev block")
def _old_block_claude_md(state: dict[str, Any]) -> None:
    path = state["tmp"] / "CLAUDE.md"
    path.write_text("# Game\n\n" + OLD_BLOCK + "\n", encoding="utf-8")
    state["claude"] = path


@when("onboarding writes the agent-instructions block")
def _onboarding_writes_block(state: dict[str, Any]) -> None:
    state["result"] = upsert_block("agent_instructions:CLAUDE.md", state["claude"], create=True)
    state["claude_text"] = state["claude"].read_text(encoding="utf-8")


@then('the step reports "refreshed"')
def _reports_refreshed(state: dict[str, Any]) -> None:
    result = state["result"]
    assert result is not None and result.status == "refreshed"


@then("the block tells the agent to run /model-asset for asset authoring or editing in Blender")
def _block_routes_to_model_asset(state: dict[str, Any]) -> None:
    assert (
        "Run `/model-asset` for any asset authoring or editing in Blender" in state["claude_text"]
    )


@then("the block exempts scene inspection and /finalize-asset")
def _block_exempts_inspection(state: dict[str, Any]) -> None:
    assert "Scene inspection and `/finalize-asset` runs do not need it." in state["claude_text"]


# --- SCN003: the first execute_blender_code call in a session gets the reminder ---


@given("an empty hook state directory")
def _empty_state_dir(state: dict[str, Any]) -> None:
    state["state_dir"].mkdir(parents=True, exist_ok=True)


@when('the reminder hook receives an execute_blender_code PreToolUse event for session "s-1"')
def _first_event(state: dict[str, Any]) -> None:
    state["results"].append(_run_hook(_execute_blender_code_event("s-1"), state["state_dir"]))


@then("it exits 0")
def _exits_zero(state: dict[str, Any]) -> None:
    assert state["results"][-1].returncode == 0, state["results"][-1].stderr


@then(
    'it denies with permissionDecisionReason naming "model-asset" and exempting inspection and finalize'
)
def _denies_naming_model_asset(state: dict[str, Any]) -> None:
    payload = json.loads(state["results"][-1].stdout)
    specific = payload["hookSpecificOutput"]
    assert specific["hookEventName"] == "PreToolUse"
    assert specific["permissionDecision"] == "deny"
    reason = specific["permissionDecisionReason"]
    assert "model-asset" in reason
    assert "inspect_asset" in reason
    assert "finalize" in reason
    assert "exempt" in reason


# --- SCN004: loading model-asset allows subsequent calls only for that session ---


@given('the reminder hook has recorded model-asset for session "s-1"')
def _already_reminded(state: dict[str, Any]) -> None:
    state["state_dir"].mkdir(parents=True, exist_ok=True)
    read_event = json.dumps(
        {
            "session_id": "s-1",
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": "/repo/skills/model-asset/SKILL.md"},
        }
    )
    loaded = _run_hook(read_event, state["state_dir"])
    assert loaded.returncode == 0


@when('it receives another execute_blender_code event for session "s-1"')
def _second_event(state: dict[str, Any]) -> None:
    state["results"].append(_run_hook(_execute_blender_code_event("s-1"), state["state_dir"]))


@then("it exits 0 with no output")
def _silent_repeat(state: dict[str, Any]) -> None:
    repeat = state["results"][-1]
    assert repeat.returncode == 0
    assert repeat.stdout == ""


@then('an event for session "s-2" is denied naming "model-asset"')
def _other_session_denied(state: dict[str, Any]) -> None:
    other = _run_hook(_execute_blender_code_event("s-2"), state["state_dir"])
    assert other.returncode == 0
    specific = json.loads(other.stdout)["hookSpecificOutput"]
    assert specific["permissionDecision"] == "deny"
    assert "model-asset" in specific["permissionDecisionReason"]


# --- SCN005: existing behavior is kept and the hook fails open ---


@given("the onboarding block and the reminder hook")
def _block_and_hook(state: dict[str, Any]) -> None:
    state["state_dir"].mkdir(parents=True, exist_ok=True)


@when(
    "the block is generated and the hook receives invalid JSON, an event without a session id, or an unwritable state directory"
)
def _fail_open_cases(state: dict[str, Any]) -> None:
    state["block"] = block_text()
    blocked = state["tmp"] / "not-a-directory"
    blocked.write_text("a regular file where the state directory should be", encoding="utf-8")
    state["results"] = [
        _run_hook("this is not json", state["state_dir"]),
        _run_hook(json.dumps({"hook_event_name": "PreToolUse"}), state["state_dir"]),
        _run_hook(_execute_blender_code_event("s-3"), blocked),
    ]


@then("the block still links the asset contract and the design contract")
def _block_links_contracts(state: dict[str, Any]) -> None:
    block = state["block"]
    assert "](docs/nmg-game-dev/asset-contract.md)" in block
    assert "](docs/nmg-game-dev/design-contract.md)" in block


@then("the hook exits 0 with no output in each case")
def _fails_open(state: dict[str, Any]) -> None:
    for result in state["results"]:
        assert result.returncode == 0, result.stderr
        assert result.stdout == ""


@scenario(FEATURE, "The skill description states its trigger")
def test_skill_description_states_its_trigger() -> None:
    """SCN001 (AC1): the one-line description names the Blender asset trigger and keeps freeform and Blender MCP."""


@scenario(FEATURE, "Onboarding refreshes the block with the /model-asset routing")
def test_onboarding_refreshes_the_block_with_the_routing() -> None:
    """SCN002 (AC2): a 0.21.0 block is replaced in place, reports refreshed, and routes to /model-asset."""


@scenario(FEATURE, "Unmarked execute_blender_code calls are denied until model-asset is loaded")
def test_unmarked_execute_blender_code_is_denied() -> None:
    """SCN003 (#392 AC2): unmarked execute_blender_code exits 0 with deny naming model-asset."""


@scenario(FEATURE, "Loading model-asset allows subsequent calls only for that session")
def test_loading_model_asset_allows_only_that_session() -> None:
    """SCN004 (#392 AC2): loading marker allows s-1 while s-2 stays denied."""


@scenario(FEATURE, "Existing behavior is kept and the hook fails open")
def test_existing_behavior_is_kept_and_the_hook_fails_open() -> None:
    """SCN005 (AC5): the block still links both contracts; bad input or an unwritable state dir exits 0 silently."""


@scenario(
    FEATURE,
    "Broadened rules and skill frontmatter cover headless Blender, gen scripts, and texture scope",
)
def test_392_ac1_broadened_triggers() -> None:
    """#392 AC1/FR1/FR4: rules and skills cover headless, gen/*.py, partial re-exports, textures."""


@scenario(
    FEATURE,
    "Antigravity PreToolUse gate blocks headless Blender and gen edits until skill marker exists",
)
def test_392_ac2_antigravity_gate() -> None:
    """#392 AC2: Antigravity payloads receive decision=deny until SKILL.md is read."""


@scenario(
    FEATURE,
    "skip_rebake skips bake while keeping variants, export, reimport, and import_godot",
)
def test_392_ac3_skip_rebake() -> None:
    """#392 AC3: skip_rebake skips bake and runs the rest of the chain."""


@scenario(
    FEATURE,
    "export_only skips bake and variants while keeping validate, export, reimport, and import_godot",
)
def test_392_ac4_export_only() -> None:
    """#392 AC4: export_only skips bake and variants and runs the rest of the chain."""


# --- #392 step bindings ---


@given("rules/AGENTS.md and the model-asset, finalize-asset, and generate-texture SKILL.md files")
def _load_rules_and_skills(state: dict[str, Any]) -> None:
    state["rules"] = (REPO_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    state["model_skill"] = (REPO_ROOT / "skills" / "model-asset" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    state["finalize_skill"] = (REPO_ROOT / "skills" / "finalize-asset" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    state["texture_skill"] = (REPO_ROOT / "skills" / "generate-texture" / "SKILL.md").read_text(
        encoding="utf-8"
    )


@when("their text is checked for routing triggers")
def _check_triggers_noop(state: dict[str, Any]) -> None:
    pass


@then("headless Blender edits, gen/*.py scripts, and visual-bug fixes route to model-asset")
def _check_model_asset_triggers(state: dict[str, Any]) -> None:
    for text in (state["rules"], state["model_skill"]):
        assert "blender --background" in text
        assert "gen/*.py" in text
        assert "visual/geometry bug" in text


@then("partial re-exports route to finalize-asset without ad-hoc GLB export scripts")
def _check_finalize_triggers(state: dict[str, Any]) -> None:
    for text in (state["rules"], state["finalize_skill"]):
        assert "--skip-rebake" in text
        assert "--export-only" in text
        assert "ad-hoc" in text


@then("generate-texture clarifies standalone tileable textures vs baked object-space UV atlas maps")
def _check_texture_scope(state: dict[str, Any]) -> None:
    for text in (state["rules"], state["texture_skill"]):
        assert "object-space" in text
        assert "UV atlas" in text
        assert "tileable" in text


@when(
    'Antigravity sends a run_command for "blender --background" and a write_file for "gen/bike.py"'
)
def _antigravity_events(state: dict[str, Any]) -> None:
    state["ag_shell"] = json.dumps(
        {
            "conversationId": "ag-1",
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "blender --background bike.blend --python fix.py"},
            },
        }
    )
    state["ag_edit"] = json.dumps(
        {
            "conversationId": "ag-1",
            "toolCall": {
                "name": "write_file",
                "args": {"Path": "/game/gen/bike.py", "Content": "import bpy\n"},
            },
        }
    )
    state["results"] = [
        _run_hook(state["ag_shell"], state["state_dir"]),
        _run_hook(state["ag_edit"], state["state_dir"]),
    ]


@then('both calls receive decision "deny" with reason naming "model-asset"')
def _antigravity_denied(state: dict[str, Any]) -> None:
    for result in state["results"]:
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["decision"] == "deny"
        assert "model-asset" in payload["reason"]


@then('after reading "skills/model-asset/SKILL.md" both calls are allowed')
def _antigravity_allowed_after_read(state: dict[str, Any]) -> None:
    read_ev = json.dumps(
        {
            "conversationId": "ag-1",
            "toolCall": {
                "name": "read_file",
                "args": {"Path": "/plugin/skills/model-asset/SKILL.md"},
            },
        }
    )
    assert json.loads(_run_hook(read_ev, state["state_dir"]).stdout) == {}
    assert json.loads(_run_hook(state["ag_shell"], state["state_dir"]).stdout) == {}
    assert json.loads(_run_hook(state["ag_edit"], state["state_dir"]).stdout) == {}


@given("a finalized asset request with skip_rebake enabled")
def _skip_rebake_req(state: dict[str, Any]) -> None:
    tmp: Path = state["tmp"]
    blend = tmp / "Crate.blend"
    blend.write_bytes(b"authored")
    state["request"] = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp / "game" / "assets",
        blend=blend,
        skip_rebake=True,
    )


@given("a finalized asset request with export_only enabled")
def _export_only_req(state: dict[str, Any]) -> None:
    tmp: Path = state["tmp"]
    blend = tmp / "Crate.blend"
    blend.write_bytes(b"authored")
    state["request"] = FinalizeRequest(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp / "game" / "assets",
        blend=blend,
        export_only=True,
    )


@when("finalize computes and runs the step chain")
def _run_fast_path(state: dict[str, Any]) -> None:
    request: FinalizeRequest = state["request"]
    state["chain"] = effective_steps(
        STEP_ORDER,
        skip_rebake=request.skip_rebake,
        export_only=request.export_only,
    )
    runner = FakeStepRunner(request)
    state["finalize_result"] = finalize(
        request,
        cache_dir=state["tmp"] / "cache",
        runner=runner,
        job_dir=state["tmp"] / "job",
        clients=FinalizeClients(godot=FinalizeGodot(state["tmp"] / "game")),
    )
    state["steps_run"] = [step.step for step in state["finalize_result"].steps]


@then("bake is skipped and validate, variants, export, reimport, and import_godot run cleanly")
def _verify_skip_rebake_chain(state: dict[str, Any]) -> None:
    assert "bake" not in state["chain"]
    assert "bake" not in state["steps_run"]
    for step in ("validate", "variants", "export", "reimport", "import_godot"):
        assert step in state["steps_run"]


@then("bake and variants are skipped and validate, export, reimport, and import_godot run cleanly")
def _verify_export_only_chain(state: dict[str, Any]) -> None:
    assert "bake" not in state["chain"]
    assert "variants" not in state["chain"]
    assert "bake" not in state["steps_run"]
    assert "variants" not in state["steps_run"]
    for step in ("validate", "export", "reimport", "import_godot"):
        assert step in state["steps_run"]
