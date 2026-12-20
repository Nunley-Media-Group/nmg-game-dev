Feature: Native Gemini audio generation and multi-provider routing (#342)

  @AC1
  Scenario: /generate-audio resolves music, sfx, and speech per role from nmg-providers.json
    Given a consumer project with music "lyria", sfx "elevenlabs", and speech "gemini-tts"
    When providers are resolved for music, sfx, and speech without overrides
    Then music resolves to "lyria", sfx resolves to "elevenlabs", and speech resolves to "gemini-tts"

  @AC2
  Scenario: Per-request substitution overrides the default without modifying config
    Given a consumer project with music "lyria" and speech "gemini-tts"
    When the caller overrides music to "elevenlabs" for a single request
    Then the resolved provider is "elevenlabs" with overridden true
    And nmg-providers.json still sets music to "lyria"

  @AC3
  Scenario: Lyria 4 generates instrumental 48 kHz WAV music in one take and never retries on 429
    Given GEMINI_API_KEY is configured in the project .env file
    When generate_gemini_music is called with a brief prompt and a fake Lyria client
    Then it uses api_version "v1beta", 300s timeout, instrumental default, and saves a WAV file
    When the fake Lyria client raises HTTP 429 containing the API key
    Then it returns gemini.credits_depleted with the key redacted and only one SDK call

  @AC4
  Scenario: Gemini 3.8 Flash TTS generates speech WAV with voice, style, and inline tags
    Given GEMINI_API_KEY is configured in the environment
    When generate_gemini_speech is called with inline tag "<laugh>", voice "Kore", and style "warm"
    Then it preserves "<laugh>", sends voice and style config, and writes a valid .wav file

  @AC5
  Scenario: Unsupported SFX providers and disabled roles fail before generating
    Given a request for discrete sfx with provider "lyria"
    When audio provider validation runs
    Then it raises audio.unsupported_provider naming elevenlabs in remediation
    And a role configured as "none" raises audio.provider_disabled
