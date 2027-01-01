# File: tests/bdd/features/model_asset_routing.feature
#
# Generated from: specs/130-route-blender-asset-authoring-to-model-asset-automatically/requirements.md
# Issue: #130

Feature: Route Blender asset authoring to /model-asset

  @SCN001 @regression
  Scenario: The skill description states its trigger
    Given the frontmatter of skills/model-asset/SKILL.md
    When its description is read
    Then it is one line that says the skill is used whenever creating or changing an asset's geometry or materials in Blender
    And it contains "freeform" and "Blender MCP"

  @SCN002 @regression
  Scenario: Onboarding refreshes the block with the /model-asset routing
    Given a consumer CLAUDE.md holding the 0.21.0 nmg-game-dev block
    When onboarding writes the agent-instructions block
    Then the step reports "refreshed"
    And the block tells the agent to run /model-asset for asset authoring or editing in Blender
    And the block exempts scene inspection and /finalize-asset

  @SCN003 @regression
  Scenario: Unmarked execute_blender_code calls are denied until model-asset is loaded
    Given an empty hook state directory
    When the reminder hook receives an execute_blender_code PreToolUse event for session "s-1"
    Then it exits 0
    And it denies with permissionDecisionReason naming "model-asset" and exempting inspection and finalize

  @SCN004 @regression
  Scenario: Loading model-asset allows subsequent calls only for that session
    Given the reminder hook has recorded model-asset for session "s-1"
    When it receives another execute_blender_code event for session "s-1"
    Then it exits 0 with no output
    And an event for session "s-2" is denied naming "model-asset"

  @SCN005 @regression
  Scenario: Existing behavior is kept and the hook fails open
    Given the onboarding block and the reminder hook
    When the block is generated and the hook receives invalid JSON, an event without a session id, or an unwritable state directory
    Then the block still links the asset contract and the design contract
    And the hook exits 0 with no output in each case

  @AC1 @issue392
  Scenario: Broadened rules and skill frontmatter cover headless Blender, gen scripts, and texture scope
    Given rules/AGENTS.md and the model-asset, finalize-asset, and generate-texture SKILL.md files
    When their text is checked for routing triggers
    Then headless Blender edits, gen/*.py scripts, and visual-bug fixes route to model-asset
    And partial re-exports route to finalize-asset without ad-hoc GLB export scripts
    And generate-texture clarifies standalone tileable textures vs baked object-space UV atlas maps

  @AC2 @issue392
  Scenario: Antigravity PreToolUse gate blocks headless Blender and gen edits until skill marker exists
    Given an empty hook state directory
    When Antigravity sends a run_command for "blender --background" and a write_file for "gen/bike.py"
    Then both calls receive decision "deny" with reason naming "model-asset"
    And after reading "skills/model-asset/SKILL.md" both calls are allowed

  @AC3 @issue392
  Scenario: skip_rebake skips bake while keeping variants, export, reimport, and import_godot
    Given a finalized asset request with skip_rebake enabled
    When finalize computes and runs the step chain
    Then bake is skipped and validate, variants, export, reimport, and import_godot run cleanly

  @AC4 @issue392
  Scenario: export_only skips bake and variants while keeping validate, export, reimport, and import_godot
    Given a finalized asset request with export_only enabled
    When finalize computes and runs the step chain
    Then bake and variants are skipped and validate, export, reimport, and import_godot run cleanly
