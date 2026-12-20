# File: tests/bdd/features/texture_imports.feature
# Acceptance criteria for issue #329: VRAM-compressed texture imports and refresh tool.
Feature: VRAM-compressed texture imports for finalized assets

  Scenario: Mesh textures and material variants import VRAM-compressed with normal flags
    Given a mesh asset "Crate" with BC, ORM, N, and BC_Red textures in Desktop and Mobile
    When import_godot runs
    Then BC, ORM, and BC_Red have compress/mode=2, high_quality=false, normal_map=0, and mipmaps=true
    And N has compress/mode=2, high_quality=false, normal_map=1, and mipmaps=true
    And project.godot enables import_s3tc_bptc and import_etc2_astc

  Scenario: Extracted GLB image copies are compressed on import
    Given a mesh asset "Crate" whose first Godot import extracts Crate_T_Crate_Body_BC.png and Crate_T_Crate_Body_N.png
    When import_godot runs
    Then Godot re-imports once so the extracted copies have VRAM compression and normal_map=1 on N

  Scenario: Terrain layer textures compress and data textures stay lossless
    Given a terrain asset "Hills" with layer BC, N, ORM textures plus Splat and Height PNGs
    When import_godot runs
    Then layer textures are VRAM-compressed with normal_map=1 on N
    And Splat and Height keep Lossless mode with mipmaps off

  Scenario: Refresh updates existing assets, skips UI art, and is idempotent
    Given a consumer project with a legacy Crate asset and a UI icon T_Coin.png
    When refresh_texture_imports runs twice
    Then the first run compresses Crate textures, leaves UI icon .import byte-identical, and runs Godot once
    And the second run reports no changes and skips Godot

  Scenario: Hand-edited compression settings are overwritten while unrelated keys stay
    Given a finalized texture whose .import was edited to Lossless with a custom key
    When refresh_texture_imports runs
    Then the four compression keys are restored and the custom key keeps its value
