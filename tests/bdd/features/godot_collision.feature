# File: tests/bdd/features/godot_collision.feature
# Acceptance criteria for issue #314: per-class collision generation and verification in Godot.
Feature: Per-class collision for finalized assets in Godot

  Scenario: Environment pieces import with concave collision
    Given an asset "Hall" finalized with asset_class "environment_piece"
    When finalize runs the import_godot step
    Then both variants configure ConcavePolygonShape3D collision in .glb.import
    And the step result reports ConcavePolygonShape3D collision with count 1 per variant

  Scenario Outline: Props import with convex collision
    Given an asset "Crate" finalized with asset_class "<asset_class>"
    When finalize runs the import_godot step
    Then both variants configure ConvexPolygonShape3D collision in .glb.import
    And the step result reports ConvexPolygonShape3D collision with count 1 per variant

    Examples:
      | asset_class   |
      | small_prop    |
      | standard_prop |
      | hero_prop     |

  Scenario: Characters generate no collision shapes
    Given an asset "Guard" finalized with asset_class "character"
    When finalize runs the import_godot step
    Then neither variant has collision physics configured in .glb.import
    And the step result reports no collision with count 0 per variant

  Scenario: Terrain keeps its HeightMapShape3D collision
    Given an asset "Hills" finalized with asset_class "terrain"
    When finalize runs the import_godot step
    Then both variant scenes contain HeightMapShape3D collision and no .glb.import collision settings

  Scenario: Collision does not disturb mesh verification
    Given an asset "Hall" finalized with asset_class "environment_piece"
    When finalize runs the import_godot step
    Then the mesh names, triangle counts, material slots, and bounds match nmg-asset.json unchanged

  Scenario: Missing collision fails with import_godot.collision_mismatch
    Given an asset "Hall" finalized with asset_class "environment_piece"
    And the Mobile import produces no collision shape for "Hall"
    When finalize runs the import_godot step
    Then it fails with import_godot.collision_mismatch naming "Mobile", "Hall", "ConcavePolygonShape3D", and "none"
    And the remediation instructs rerunning import_godot with force

  Scenario: Upgrading a legacy import rewrites .glb.import and rerunning hits cache
    Given an asset "Crate" finalized with asset_class "standard_prop" and a legacy .glb.import without collision
    When finalize runs the import_godot step twice
    Then the first run rewrites .glb.import with ConvexPolygonShape3D collision
    And the second run hits the cache and leaves .glb.import unchanged

  Scenario: convert-to-godot passes asset_class so converted assets inherit per-class collision
    Given a convert-to-godot AssetItem "Wall" with asset_class "environment_piece"
    When default_finalize runs for the item
    Then finalize receives asset_class "environment_piece"
