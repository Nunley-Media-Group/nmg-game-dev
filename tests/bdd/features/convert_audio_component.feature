# File: tests/bdd/features/convert_audio_component.feature
# Generated from: GitHub issue #313 (AC1-AC7)
Feature: Audio system component inference and table refresh during scaffold and conversion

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
