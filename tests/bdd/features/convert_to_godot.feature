# File: tests/bdd/features/convert_to_godot.feature
# Generated from: specs/249-replace-unreal-engine-with-godot-4-and-convert-existing-consumer-projects/requirements.md (AC11-AC13)
Feature: /convert-to-godot moves an Unreal consumer project to Godot

  @SCN011
  Scenario: Converting an Unreal consumer to Godot
    Given a clean Unreal consumer with finalized assets, SourceArt sources, WAVs, a scaffolded backlog, and an Unreal hook
    When /convert-to-godot runs
    Then every asset, audio file, and scaffolded entry is converted into game/
    And godot-conversion-report.md lists the converted and manual-port items
    And Content/, Source/, Config/, Plugins/, the .uproject, and the Unreal scripts are removed

  @SCN012
  Scenario: Partial conversion keeps Unreal and resumes
    Given a conversion in which one asset fails
    When /convert-to-godot finishes
    Then no Unreal file is deleted, the report lists the failure with its code and remediation, and the exit code is non-zero
    And a rerun converts only the failed asset

  @SCN013
  Scenario: Conversion guards and dry run
    Given a consumer with uncommitted changes
    When /convert-to-godot runs
    Then it stops with "convert.dirty_worktree" and writes nothing
    And on a clean consumer without a .uproject it stops with "convert.not_unreal"
    And with --dry-run on a valid consumer it prints every planned conversion and deletion and writes nothing

  @AC1
  Scenario: An Audio system entry scaffolds the Audio component without an explicit template
    Given a design project with an Audio system entry without template and sounds under game/assets/Audio/
    When design scaffold runs
    Then game/systems/Audio/audio.gd extends NmgAudio and loads res://systems/Audio/audio_table.tres
    And game/systems/Audio/audio_table.tres maps every sound stem to its res:// path

  @AC2
  Scenario: Other systems are unchanged
    Given a design project with a plain Inventory system and a Sound system with template "audio"
    When design scaffold runs
    Then game/systems/Inventory/inventory.gd extends Node with no audio table
    And game/systems/Sound/sound.gd extends NmgAudio with its audio table

  @AC3
  Scenario: Conversion creates the Audio component from the imported audio
    Given an Unreal consumer with SFX and Music WAVs, a region with music "Theme", and a planned Audio system entry
    When conversion runs with real scaffold and audio table refresh
    Then the conversion plan lists scaffold:system/Audio
    And game/systems/Audio/audio.gd extends NmgAudio
    And game/systems/Audio/audio_table.tres maps every imported sound and region theme

  @AC4
  Scenario: Conversion refreshes an existing table after importing audio
    Given an Unreal consumer with a partial game/systems/Audio/audio_table.tres and additional WAVs
    When conversion runs with real scaffold and audio table refresh
    Then game/systems/Audio/audio_table.tres maps every imported sound
    And godot-conversion-report.md names game/systems/Audio/audio_table.tres as refreshed
    And running table refresh again leaves the table byte-identical

  @AC5
  Scenario: No Audio system means no Audio files
    Given an Unreal consumer with no Audio system entry in its backlog
    When conversion runs with real scaffold and audio table refresh
    Then no game/systems/Audio/ files are created

  @AC6
  Scenario: A table that cannot be refreshed is reported, not silently skipped
    Given an Unreal consumer with an existing Audio table and colliding Theme.wav and Theme.ogg files
    When conversion runs with real scaffold and audio table refresh
    Then godot-conversion-report.md shows an audio.duplicate_sound row naming both files with remediation
    And the audio files conversion already imported stay imported

  @AC7
  Scenario: Docs describe the inferred Audio component
    Given docs/design-contract.md, docs/skills/design.md, and docs/skills/convert-to-godot.md
    When a reader looks up how the Audio component is created
    Then each doc describes the inferred Audio system component and conversion's scaffold and refresh

  @308
  Scenario: Convert honors the project nmg-budgets.json from another working directory
    Given a hero_prop asset with a 38216-triangle Mobile mesh and a project directory with no nmg-budgets.json
    When convert builds and runs the finalize request from another working directory
    Then the request has no budgets file and fails variants.budget_unreachable against the 10000-triangle default
    And after adding hero_prop tris 40000 to the project nmg-budgets.json convert passes with the same budgets path as finalize

  @317
  Scenario: Convert applies material variants declared beside the blend
    Given a character asset with a Hero.material-variants.json declaration beside its blend
    When convert finalizes the character using fake pipeline steps and Godot client
    Then the request carries the absolute declaration path matching finalize build_request
    And M_Hero_Body_Red.tres is written in both Desktop and Mobile asset folders
