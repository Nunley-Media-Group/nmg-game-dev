# File: tests/bdd/features/audio_helpers.feature
# Issue: #324 Add node-following sfx, caller-owned looping players, stream lookup, and a current-track query to NmgAudio
Feature: NmgAudio node-following sfx, caller-owned looping players, stream lookup, and current track query

  @AC1
  Scenario: A sound effect follows a node
    Given a Node3D inside the tree and a sound named in the table
    When sfx_on plays that sound attached to the node and the node moves
    Then the player follows the node on the SFX bus with pitch_jitter and frees when finished

  @AC2
  Scenario: The following sound cleans up when its node leaves
    Given a sound playing attached to a Node3D
    When the node leaves the tree or is freed before the sound finishes
    Then the sound stops, the player is freed, and no error or leak warning is logged

  @AC3
  Scenario: A caller-owned looping player
    Given a sound named in the table
    When loop_player is called with or without a Node3D target
    Then it returns a stopped looping player on the SFX bus with a duplicated stream owned by the caller

  @AC4
  Scenario: Caller-owned players follow volume changes
    Given a caller-owned looping player playing outside NmgAudio
    When set_volumes changes master or sfx volume before and after the player is freed
    Then the SFX and Master buses update with no error after the caller frees the player

  @AC5
  Scenario: Public stream lookup
    Given a table naming DoorCreak and not Missing
    When stream_for is called for both names
    Then DoorCreak returns its AudioStream and Missing returns null with one shared warning

  @AC6
  Scenario: Current music query
    Given no track has started, then ForestTheme starts, then an unknown track is requested
    When current_music is called at each point
    Then it returns empty, then ForestTheme, then still ForestTheme

  @AC7
  Scenario: Unknown names are safe in the new helpers
    Given a name the table does not hold
    When sfx_on and loop_player are called with that name
    Then nothing plays, loop_player returns null, and the name warns once in total
