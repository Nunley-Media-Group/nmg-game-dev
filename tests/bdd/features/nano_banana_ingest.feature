Feature: Nano Banana (Antigravity + Gemini API) textures and 2D game art

  @AC1
  Scenario: Importing an external texture repairs seams, derives maps, and sequences takes
    Given an externally generated non-tiling image file
    When import_texture runs twice under the same texture name with wood maps
    Then both takes are saved sequentially as seamless 256 px PNGs with contact sheet cells

  @AC2 @AC3
  Scenario: Importing transparent 2D art preserves RGBA alpha and finish_art uses native alpha
    Given a transparent RGBA icon image and an opaque flat-background RGBA icon image
    When import_art stages both takes and finish_art finishes each
    Then the transparent take uses native alpha and the opaque take uses corner flood-fill

  @AC4 @AC5
  Scenario: Native Gemini API image generation pipes into ingest and fails closed on 429
    Given an injected fake Gemini image generator
    When generate_texture_gemini runs with a valid image
    Then it invokes gemini-nano-banana-3 once and produces a seamless texture set
    When the generator returns HTTP 429 RESOURCE_EXHAUSTED
    Then it fails fast with gemini.credits_depleted without retrying or writing files

  @AC6 @AC7
  Scenario: Skills enforce mode routing and backend_status reports nano-banana available
    Given the generate-texture and generate-art skills
    When both skills and backend_status are inspected
    Then both skills handle auto, antigravity, and gemini-api modes with zero browser automation
    And backend_status reports nano-banana as available without mflux or API keys
