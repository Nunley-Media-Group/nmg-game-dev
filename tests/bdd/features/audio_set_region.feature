# File: tests/bdd/features/audio_set_region.feature
# Issue: #326 Add set_region to NmgAudio so a region's theme plays without matching the scene name
Feature: NmgAudio plays a region's theme explicitly via set_region

  @AC1
  Scenario: set_region plays the region's theme
    Given a table mapping Forest to ForestTheme and a current scene not named Forest
    When set_region("Forest") is called
    Then ForestTheme plays through music()

  @AC2
  Scenario: Switching regions crossfades, repeating does nothing
    Given set_region("Forest") started ForestTheme and Harbor maps to HarborTheme
    When set_region("Harbor") is called twice
    Then the first call crossfades to HarborTheme and the second does not restart it

  @AC3
  Scenario: A region with no theme warns once and keeps the music
    Given a track is playing and Cave has no theme entry
    When set_region("Cave") is called twice
    Then the playing track continues and one NmgAudio warning naming Cave is pushed

  @AC4
  Scenario: An explicit region is not overridden by the scene-name lookup
    Given a current scene named Forest with a theme
    When set_region("Harbor") is called in the same frame _ready runs
    Then HarborTheme keeps playing and ForestTheme does not start

  @AC5
  Scenario: region_music keeps its current behavior
    Given no explicit region has been set
    When _ready runs or region_music() is called directly
    Then matching scene themes play and scenes without a theme stay silent

  @AC6
  Scenario: Two regions sharing one track do not restart it
    Given Forest and ForestEdge both map to ForestTheme and ForestTheme is playing
    When set_region("ForestEdge") is called
    Then ForestTheme keeps playing without a crossfade or restart
