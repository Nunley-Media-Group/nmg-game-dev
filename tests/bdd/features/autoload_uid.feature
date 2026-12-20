Feature: Accept editor-written uid:// autoload paths matching script sidecars

  @AC1 @AC2
  Scenario: Matching uid:// autoload values are unchanged and kept on refresh
    Given an onboarded Godot project with uid sidecars matching its uid:// autoload entries
    When onboarding checks project.godot without refresh and with refresh
    Then godot_project reports unchanged and preserves the uid:// entries

  @AC4
  Scenario: A mismatched uid:// autoload reports drift and refresh restores res://
    Given an onboarded Godot project whose NmgAssets uses another script's uid://
    When onboarding checks project.godot without refresh
    Then godot_project reports drift naming NmgAssets
    And running with refresh restores NmgAssets to its res:// path

  @AC5
  Scenario: A missing uid:// sidecar reports drift without raising
    Given an onboarded Godot project with a uid:// NmgAssets and no sidecar file
    When onboarding checks project.godot without refresh
    Then godot_project reports drift naming NmgAssets

  @AC7
  Scenario: A uid:// autoload missing its leading asterisk reports drift
    Given an onboarded Godot project whose NmgAssets uid:// value lacks a leading asterisk
    When onboarding checks project.godot without refresh
    Then godot_project reports drift naming NmgAssets
