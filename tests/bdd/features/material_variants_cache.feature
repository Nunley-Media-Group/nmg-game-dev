Feature: import_godot cache follows the material-variants declaration (#333)
  As a developer iterating on material variants after finalizing an asset
  I want adding, changing, or removing the declaration or its textures to rerun import_godot
  So that Godot materials stay in sync without forcing a full re-bake

  Scenario: Adding a material-variants declaration reruns import_godot and keeps bake cached (AC1, AC5)
    Given Crate is finalized through import_godot with no material-variants declaration
    When a declaration with the Red variant is added and finalize runs without force
    Then bake and variants are cache hits while validate, export, and import_godot re-run
    And M_Crate_Body_Red.tres exists in Desktop and Mobile and is listed in material_variants

  Scenario: Changing the declaration updates variant materials without re-baking (AC2, AC5)
    Given Crate is finalized through import_godot with the Red variant
    When the declaration changes to the Blue variant and finalize runs without force
    Then bake and variants are cache hits while import_godot re-runs
    And M_Crate_Body_Blue.tres replaces M_Crate_Body_Red.tres in Desktop and Mobile

  Scenario: Changing a declared base_color texture byte reruns import_godot (AC3, AC5)
    Given Crate is finalized through import_godot with the Red variant
    When only the bytes of Red.png change and finalize runs without force
    Then bake and variants are cache hits while import_godot re-runs

  Scenario: Removing the declaration deletes variant materials without re-baking (AC4, AC5)
    Given Crate is finalized through import_godot with the Red variant
    When the declaration file is deleted and finalize runs without force
    Then bake and variants are cache hits while import_godot re-runs
    And no variant .tres remains in Desktop or Mobile and material_variants is empty

  Scenario: An unchanged declaration is a full whole-step cache hit (AC6)
    Given Crate is finalized through import_godot with the Red variant
    When finalize runs again without force and nothing changed
    Then validate, bake, variants, export, reimport, and import_godot are cache hits
