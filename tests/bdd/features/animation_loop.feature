# File: tests/bdd/features/animation_loop.feature
# Acceptance criteria for issue #315: per-clip loop flag and Godot loop_mode import.
Feature: Animation clip loop flag

  Scenario: Built-in looping clips loop in Godot and non-looping clips do not
    Given a rigged character with built-in clips "Idle", "Walk", "Run", "Ride", and "Punch1"
    When finalize runs export_anims and import_anims
    Then nmg-animations.json records loop true for "Idle", "Walk", "Run", "Ride" and false for "Punch1"
    And Godot imports each looping clip with LOOP_LINEAR and "Punch1" with LOOP_NONE

  Scenario Outline: Authored and library clips default from their bare clip name
    Given a rigged character with an authored clip "<clip>" without an explicit loop setting
    When finalize runs export_anims and import_anims
    Then nmg-animations.json records loop <expected> for "<clip>"

    Examples:
      | clip      | expected |
      | Idle      | true     |
      | FightIdle | true     |
      | Walk      | true     |
      | Run       | true     |
      | Ride      | true     |
      | Punch1    | false    |

  Scenario: An explicit per-clip loop setting overrides defaults
    Given a rigged character with clip "Walk" explicitly set to loop false and "Punch1" explicitly set to loop true
    When finalize runs export_anims and import_anims
    Then nmg-animations.json records loop false for "Walk" and true for "Punch1"
    And Godot imports "Walk" with LOOP_NONE and "Punch1" with LOOP_LINEAR

  Scenario: Changing only one clip's loop setting re-finalizes only that clip
    Given a rigged character whose clips "Idle" and "Walk" are already cached
    When only "Walk" changes its explicit loop setting to false and finalize runs again
    Then only "Walk" misses the export_anims and import_anims caches
    And nmg-animations.json records loop false for "Walk" and Godot imports it with LOOP_NONE

  Scenario: Mismatched imported loop_mode fails import_anims verification
    Given a rigged character with clip "Walk" expecting loop true
    And Godot reports loop_mode LOOP_NONE for "Walk"
    When finalize runs import_anims
    Then it fails with import_anims.clip_mismatch naming "Walk", "LOOP_LINEAR (1)", and "LOOP_NONE (0)"

  Scenario: Non-boolean explicit loop setting fails export_anims without writing files
    Given a rigged character whose clip "Walk" fails export_anims with finalize.clip_loop_invalid
    When finalize runs export_anims
    Then it fails with finalize.clip_loop_invalid naming "Walk" and a remediation
    And no clip file or sidecar is written
