Feature: Gamepad confirm and cancel bindings for ui_accept and ui_cancel

  @AC1
  Scenario: A new project defines ui_accept and ui_cancel with default keys and joypad buttons
    Given a consumer directory with no game/project.godot
    When onboarding creates game/project.godot
    Then ui_accept binds Enter, Kp Enter, Space, and joypad button 0 on any device
    And ui_cancel binds Escape and joypad button 1 on any device

  @AC2
  Scenario: An existing project missing both actions receives them without --refresh
    Given an existing game/project.godot with no [input] section
    When onboarding updates game/project.godot without refresh
    Then both ui_accept and ui_cancel are added and the step reports refreshed

  @AC3
  Scenario: Consumer-defined input actions are never overwritten or reported as drift
    Given an existing game/project.godot with a custom multi-line ui_accept block
    When onboarding updates game/project.godot with refresh
    Then ui_accept is kept untouched and ui_cancel is appended after the block

  @AC4
  Scenario: Re-running onboarding with both actions present changes nothing
    Given a newly onboarded game/project.godot
    When onboarding updates game/project.godot without refresh
    Then the step reports unchanged and the file bytes are identical
