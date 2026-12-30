Feature: Project provider routing configuration (nmg-providers.json)

  @AC1
  Scenario: Layering committed nmg-providers.json with git-ignored nmg-providers.local.json
    Given a consumer project with nmg-providers.json and nmg-providers.local.json
    When the provider config is queried via CLI and get_provider_config
    Then both return the deep-merged effective defaults, options, and allowed providers

  @AC1
  Scenario: Built-in defaults apply when neither provider file exists
    Given a consumer project with no provider config files
    When the provider config is queried via CLI and get_provider_config
    Then it returns the documented built-in defaults and options

  @AC2
  Scenario: Per-request provider override never mutates config files
    Given a consumer project whose effective music default is "none"
    When role "music" is resolved with override "elevenlabs"
    Then the resolved provider is "elevenlabs" with overridden true
    And neither provider config file is modified

  @AC3
  Scenario: Invalid provider config fails with structured remediation
    Given a consumer project with an invalid provider mapping in nmg-providers.json
    When the provider config is loaded
    Then it fails with code "providers.unknown_provider" and names the offending field and valid choices

  @AC3
  Scenario: Legacy Gemini audio providers fail fast with remediation
    Given a consumer project with legacy "lyria" and "gemini-tts" audio config
    When the provider config is loaded
    Then it fails with code "providers.unknown_provider" and names the offending field and valid choices

  @AC4 @AC5 @AC6
  Scenario: Onboarding writes nmg-providers.json, skips local models when requested, and preserves existing config
    Given a fresh consumer project on a non-Apple host with little free disk
    When onboarding installs with --providers setting textures to "nano-banana" and --skip-local-models
    Then nmg-providers.json is written with textures "nano-banana"
    And texture_models, texture_env, and texture_env_local report skipped
    And .gitignore includes "nmg-providers.local.json"
    When onboarding re-runs without --providers and with --refresh
    Then providers_config reports unchanged and nmg-providers.json is untouched

  @AC7
  Scenario: Skills and AGENTS.md document provider routing and overrides
    Given the repository skills and agent instruction block
    When onboard-consumer, model-asset, and the agent instruction block are inspected
    Then onboard-consumer interviews for all six roles and conditional local model skip
    And model-asset routes new 3D assets via models_3d with prompt override without mutating nmg-providers.json
    And the agent instruction block points agents at nmg-providers.json and get_provider_config

  @AC8
  Scenario: Shared Gemini foundation resolves, redacts, and fails closed on missing key or depleted credits
    Given a project with GEMINI_API_KEY in .env
    When nmg_game_dev.gemini loads the key and redacts it from an error message
    Then the key matches .env and redacted text never leaks it
    When no GEMINI_API_KEY is set
    Then it raises gemini.api_key_missing with Prepay and Auto-Reload OFF guidance
    And credits_depleted_error returns gemini.credits_depleted with no auto-retry

