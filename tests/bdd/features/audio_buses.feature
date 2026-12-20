# File: tests/bdd/features/audio_buses.feature
# Issue: #323 Route NmgAudio through Master, Music, and SFX audio buses
Feature: NmgAudio routes output through Master, Music, and SFX audio buses

  @AC1
  Scenario: The framework provides Master, Music, and SFX buses
    Given an NmgAudio component enters the scene tree
    When the component is ready
    Then AudioServer has Master, Music, and SFX buses with Music and SFX sending to Master

  @AC2
  Scenario: Players are routed by kind
    Given Master, Music, and SFX buses exist
    When game code calls music, sfx (pooled and positional), ui, and stinger
    Then music plays on Music and pooled, positional, ui, and stinger players play on SFX

  @AC3
  Scenario: set_volumes drives the buses
    Given music and sound effects are playing through NmgAudio
    When game code calls set_volumes(master, music, sfx)
    Then the Master, Music, and SFX bus volumes reflect the linear values without changing player volume_db

  @AC4
  Scenario: Saved volumes keep working
    Given a settings_path file written with master, music, and sfx values
    When a new NmgAudio component loads it
    Then the properties and the Master, Music, and SFX bus volumes match the saved values

  @AC5
  Scenario: A game's own bus settings affect NmgAudio output
    Given music and sound effects are playing through NmgAudio
    When game code mutes Music or adds an effect to SFX through AudioServer
    Then the players feed the mutated buses with no call into NmgAudio

  @AC6
  Scenario: Stinger ducking still works
    Given a track is playing with a non-unity Music bus volume
    When a stinger plays and then finishes
    Then music drops by duck_db and returns while the Music bus volume stays unchanged

  @AC7
  Scenario: A missing bus falls back to Master with one warning
    Given Music or SFX is missing from AudioServer
    When NmgAudio plays sounds of that kind repeatedly
    Then players fall back to Master and one NmgAudio warning naming each missing bus is pushed

  @AC8
  Scenario: An existing project's bus layout is kept
    Given an existing bus layout with custom buses, sends, volumes, and effects
    When NmgAudio ensures the buses
    Then existing buses and effects are unchanged and only missing buses are appended
