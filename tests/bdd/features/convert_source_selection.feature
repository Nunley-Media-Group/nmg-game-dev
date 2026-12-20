Feature: Select convert source .blend containing the asset collection (#311)
  As a developer running convert-to-godot
  I want planning to pick the candidate .blend that contains the asset collection
  So that stale same-named files do not fail late after Blender opens them

  Scenario: Rigged candidate containing the collection beats a stale exact-name file (AC1)
    Given a consumer with Hero sidecar, stale HERO.blend, and hero_rigged.blend containing Hero
    When conversion planning discovers assets
    Then Hero selects hero_rigged.blend with no error

  Scenario: No candidate containing the collection reports source_collection_missing (AC3)
    Given a consumer with Hero sidecar, HERO.blend, and hero_rigged.blend where neither contains Hero
    When conversion planning discovers assets
    Then Hero fails with convert.source_collection_missing naming both candidates

  Scenario: Multiple candidates containing the collection stay ambiguous (AC5)
    Given a consumer with Hero sidecar, HERO.blend, and hero_rigged.blend where both contain Hero
    When conversion planning discovers assets
    Then Hero fails with convert.source_ambiguous naming both candidates
