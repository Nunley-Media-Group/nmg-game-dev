Feature: Import each finalized texture once (#332)
  As a game developer finalizing mesh assets into a Godot project
  I want the imported .glb to use the T_*.png files beside it
  So that each finalized texture is imported once without duplicate extracted copies

  @AC1 @AC2 @AC8 @AC9
  Scenario: Fresh import uses sibling T_*.png files with VRAM compression and no extracted copies
    Given a mesh asset whose Desktop and Mobile .glb files reference sibling T_*.png textures
    When import_godot runs on the asset
    Then neither variant folder holds an extracted copy and every material uses its sibling T_*.png
    And every T_*.png keeps its VRAM compression and normal-map import settings

  @AC3
  Scenario: A material pointing to an extracted copy or embedded image fails with import_godot.mismatch
    Given a mesh asset whose Desktop and Mobile .glb files reference sibling T_*.png textures
    When the asset probe reports an extracted copy instead of the sibling T_*.png
    Then import_godot fails with import_godot.mismatch naming the variant, mesh, material, and texture

  @AC4
  Scenario: A missing T_*.png fails with import_godot.texture_missing before changing the project
    Given a mesh asset whose Mobile folder is missing T_Crate_Body_N.png
    When import_godot runs on the asset
    Then it fails with import_godot.texture_missing naming Mobile and T_Crate_Body_N.png without running Godot

  @AC5 @AC6 @AC11
  Scenario: Re-finalizing removes only legacy extracted copies and a repeat import removes nothing
    Given a mesh asset whose variant folders contain legacy extracted copies and unrelated files
    When import_godot runs twice on the asset
    Then the first run deletes only the legacy extracted copies and lists them in removed_files
    And the second run removes no file while preserving all contract and unrelated files
