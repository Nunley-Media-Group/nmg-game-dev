# File: tests/bdd/features/audio_stop_all.feature
# Issue: #325 Fix NmgAudio leaving players, streams, and fades active at quit by adding stop_all and exit cleanup
Feature: NmgAudio stops all playback cleanly via stop_all and on exit

  @AC1
  Scenario: Quitting mid-sound exits clean
    Given a running game with NmgAudio playing music, a crossfade, pooled sfx, positional sfx, and a stinger
    When the game quits
    Then no ObjectDB, resource, audio player, audio stream, or tween leak warning is printed

  @AC2
  Scenario: stop_all stops everything
    Given NmgAudio playing music, a crossfade, pooled sfx, positional sfx, and a stinger
    When stop_all is called
    Then all players stop, positional players are freed, fades are killed, streams are released, and track and duck state clear

  @AC3
  Scenario: Leaving the tree stops audio automatically
    Given an NmgAudio component that is playing
    When the component leaves the tree
    Then the same cleanup as stop_all runs automatically with no error

  @AC4
  Scenario: Music can start again afterwards
    Given stop_all was called on an NmgAudio component still in the tree
    When music is called with the same track along with sfx, ui, and stinger
    Then playback starts cleanly again

  @AC5
  Scenario: Stopped music does not restart itself
    Given a track was playing when stop_all was called
    When finished signals emit afterwards
    Then no player restarts playback

  @AC6
  Scenario: Normal playback is preserved
    Given an NmgAudio component on which stop_all has not been called
    When existing crossfade, loop, duck, volume, and region music tests run
    Then they behave identically
