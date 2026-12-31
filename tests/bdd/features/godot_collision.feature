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

  Scenario Outline: Per-asset collision none strips stale physics keys and passes verification
    Given a "<asset_class>" asset "<category>/<name>" with stale physics in .glb.import and collision "none" via "<source>"
    When finalize runs the import_godot step
    Then both variants strip physics keys from .glb.import and preserve uid
    And the step result reports no collision with count 0 per variant

    Examples:
      | category | name         | asset_class       | source            |
      | Vehicles | Lowboy       | hero_prop         | nmg-budgets.json  |
      | Props    | BurnedGarage | environment_piece | nmg-asset.json    |
      | Props    | BurnedGarage | environment_piece | nmg-variants.json |
      | Vehicles | Lowboy       | hero_prop         | request           |

  Scenario Outline: Per-asset convex and trimesh overrides apply across classes
    Given an asset "Crate" finalized with asset_class "<asset_class>" and collision override "<policy>"
    When finalize runs the import_godot step
    Then both variants configure <shape_class> collision in .glb.import
    And the step result reports <shape_class> collision with count 1 per variant

    Examples:
      | asset_class       | policy  | shape_class           |
      | environment_piece | convex  | ConvexPolygonShape3D  |
      | standard_prop     | trimesh | ConcavePolygonShape3D |
      | character         | convex  | ConvexPolygonShape3D  |

  Scenario: Per-asset collision override precedence follows request > sidecar > nmg-budgets.json > class default
    Given a "hero_prop" asset "Vehicles/Lowboy" with nmg-budgets.json collision "none", sidecar collision "trimesh", and request collision "convex"
    When finalize runs the import_godot step
    Then both variants configure ConvexPolygonShape3D collision in .glb.import
    And the step result reports ConvexPolygonShape3D collision with count 1 per variant

  Scenario: Changing nmg-budgets.json collision override invalidates only import_godot
    Given a finalized "hero_prop" asset "Vehicles/Lowboy" with no collision override
    When nmg-budgets.json adds collision "none" for "Vehicles/Lowboy" and finalize re-runs without force
    Then upstream Blender steps remain cache hits while import_godot misses cache and reports no collision with count 0

  Scenario: Invalid collision override values fail fast without modifying .glb.import or running Godot
    Given a "hero_prop" asset "Vehicles/Lowboy" with an existing .glb.import file
    When invalid collision overrides are validated in nmg-budgets.json, sidecars, and requests
    Then every source fails immediately listing allowed values none, convex, and trimesh without modifying .glb.import or running Godot
