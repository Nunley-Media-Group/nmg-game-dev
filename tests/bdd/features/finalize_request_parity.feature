Feature: Shared finalize request resolution and effective per-class budget cache keying (#318)
  As a consumer project finalizing assets through convert, CLI, and MCP
  I want every entry point to resolve the same request and key the cache on effective per-class budgets
  So that unchanged re-finalizes hit the cache and editing one class only re-bakes that class

  Scenario: Convert, CLI, and MCP build the same finalize request (AC1)
    Given a consumer project with nmg-budgets.json and a Crate material-variants declaration
    When convert, the finalize CLI, and the finalize_asset MCP tool each build a request for Crate
    Then all three requests share the same budgets_path, material_variants_path, category, asset_class, and export_root

  Scenario: Re-finalize after convert hits the cache across CLI and MCP (AC2)
    Given a consumer project with nmg-budgets.json and a Crate material-variants declaration
    And convert has finalized Crate into the shared cache
    When Crate is re-finalized through the finalize CLI and through finalize_asset
    Then validate, bake, variants, and export are cache hits in both runs

  Scenario: Editing another asset class's budget preserves the cache (AC3)
    Given a consumer project where Crate has been finalized as standard_prop
    When only the character budget override is added, changed, and removed in nmg-budgets.json
    Then re-finalizing Crate hits the cache for validate, bake, variants, and export each time

  Scenario: Editing the asset class's own budget invalidates the budget-dependent steps (AC4)
    Given a consumer project where Crate has been finalized as standard_prop
    When the Desktop override for standard_prop changes in nmg-budgets.json
    Then re-finalizing Crate misses the cache for validate, bake, and variants

  Scenario: Invalid material variants and invalid budget files fail before any step runs (AC5)
    Given a consumer project with Crate ready to finalize
    When a missing explicit material-variants path is given to CLI or MCP
    Then both fail with finalize.material_variants_not_found and run no step
    And when nmg-budgets.json is invalid, finalizing fails with variants.budget_override_invalid and runs no step
