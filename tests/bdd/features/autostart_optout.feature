Feature: Durable opt-out for the Blender autostart SessionStart hook

  @AC1
  Scenario: Re-running onboarding with the opt-out keeps the hook off without rewriting settings
    Given a consumer project with the autostart opt-out saved and no Blender hook
    When onboarding runs again without refresh and with refresh
    Then settings_hooks is skipped with an opt-out detail and settings.json stays absent

  @AC3
  Scenario: Enabling the opt-out removes only the framework Blender hook
    Given an onboarded consumer project that has both the Blender hook and a custom hook
    When onboarding runs with the autostart opt-out flag
    Then nmg-onboard.json disables autostart_hooks, only the framework hook is removed, and settings_hooks is refreshed

  @AC4
  Scenario: Clearing the opt-out restores the Blender hook
    Given a consumer project with the autostart opt-out saved
    When onboarding runs with the autostart opt-in flag
    Then nmg-onboard.json no longer disables autostart_hooks and the Blender hook is merged back

  @AC6
  Scenario: A malformed opt-out stops onboarding before modifying settings.json
    Given a consumer project with a malformed nmg-onboard.json and an existing settings.json
    When onboarding runs
    Then onboarding fails with onboard.config_invalid and settings.json is unchanged
