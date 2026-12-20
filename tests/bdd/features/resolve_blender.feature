Feature: Resolve Blender from project settings and common install paths (#319)
  As a developer running the finalize or contract CLI outside Claude Code
  I want Blender resolved from .claude/settings.local.json and PATH as well as env vars
  So that scripted and background finalize runs find a non-default Blender install

  Scenario: Resolve Blender from settings.local.json when env vars are unset (AC1)
    Given BLENDER_BIN and BLENDER_APP are unset in the environment
    And the project's .claude/settings.local.json sets BLENDER_APP to a custom install
    When finalize resolves Blender
    Then it returns the custom Blender executable

  Scenario: Exported environment variables beat settings.local.json (AC2)
    Given BLENDER_APP is exported in the environment pointing to an installed Blender
    And the project's .claude/settings.local.json sets BLENDER_BIN to a different Blender
    When finalize resolves Blender
    Then it returns the Blender from the exported environment variable

  Scenario: Fall back to PATH after /Applications/Blender.app (AC3)
    Given no Blender location is set in the environment or settings.local.json
    And /Applications/Blender.app is missing while blender is on PATH
    When finalize resolves Blender
    Then it returns the blender executable from PATH

  Scenario: Not-found error lists every tried location and remediation (AC4)
    Given no Blender executable exists in env, settings.local.json, default bundle, or PATH
    When finalize resolves Blender
    Then it fails with finalize.blender_not_found listing the settings file and all sources
    And the remediation names BLENDER_BIN, BLENDER_APP, and .claude/settings.local.json

  Scenario: Malformed settings.local.json is skipped without crashing (AC5)
    Given the project's .claude/settings.local.json contains invalid JSON
    And blender is available on PATH
    When finalize resolves Blender
    Then it skips the settings file and returns the blender executable from PATH
