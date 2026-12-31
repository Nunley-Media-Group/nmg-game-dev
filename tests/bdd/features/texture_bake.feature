Feature: Finalize bake step bakes authored materials through the one bake implementation (AC5, AC6 of #67)
  As an NMG game developer
  I want the finalize bake step to run the one bake implementation
  So that its outputs and its failures match the operator's result

  Scenario: The bake step outputs carry the texture paths, byte totals, proof, and summary
    Given an authored collection "Crate" of class "standard_prop" in category "Props"
    And the Blender runner returns a successful bake for "Crate"
    When the bake step runs
    Then the bake outputs carry the Desktop and Mobile texture paths
    And the bake outputs carry the texture byte totals, proof metrics, and summary

  Scenario: A material the bake cannot represent raises PipelineError for the bake step
    Given an authored collection "Crate" of class "standard_prop" in category "Props"
    And the Blender runner reports a texture.bake_failed error for a material with alpha 0.5
    When the bake step runs
    Then a PipelineError is raised with code "bake.texture.bake_failed" and stage "bake"
    And the PipelineError remediation names the transparency fix

  Scenario: Already-baked PBR material with misnamed image datablocks fails before Cycles (AC1)
    Given an authored collection "Lowboy" of class "hero_prop" in category "Vehicles"
    And the Blender runner reports a bake.misnamed_image_datablocks error naming "LowboySrc_BC -> T_Lowboy_Body_BC"
    When the bake step runs
    Then a PipelineError is raised with code "bake.misnamed_image_datablocks" and stage "bake"
    And the PipelineError message lists "LowboySrc_BC -> T_Lowboy_Body_BC"

  Scenario: Rename-only request propagates through finalize and preserves channel means (AC2)
    Given an authored collection "Lowboy" of class "hero_prop" in category "Vehicles" with rename_only enabled
    And the Blender runner returns a successful bake for "Lowboy"
    When the bake step runs
    Then the bake request carries rename_only true
    And identical pre and post channel arrays produce zero deltas

  Scenario: Flat AO is rejected on a non-flat mesh and allowed on a flat 2D plane (AC3)
    Given a flat AO channel array with mean 1.0 and std 0.0
    When channel proof evaluates AO with non-flat mesh checking enabled
    Then AO fails the flat-AO gate with a message reporting mean and std
    When channel proof evaluates AO with non-flat mesh checking disabled
    Then AO passes the flat-AO gate

  Scenario: Shifted PBR channel means beyond tolerance fail channel-delta verification (AC4)
    Given pre-bake PBR arrays with BC 0.307, R 0.500, and M 0.251
    And post-bake PBR arrays with BC 0.423, R 0.650, and M 0.364
    When channel proof compares pre-bake and post-bake arrays
    Then channels "BC,R,M" fail the delta tolerance gate
    And the formatted channel failure reports pre, post, and delta values

  Scenario: Mirror-white metallic over 15 percent emits an advisory washout warning (#393 AC1)
    Given baked texture buffers with 20 percent mirror-white metallic texels
    When advisory PBR washout lint evaluates the material "M_Lowboy_Body"
    Then an advisory warning "pbr.mirror_metallic_washout" is emitted with coverage percentage and Godot remediation

  Scenario: Mirror-white metallic at or below 15 percent emits no washout warning (#393 AC2)
    Given baked texture buffers with 15 percent mirror-white metallic texels
    When advisory PBR washout lint evaluates the material "M_Crate_Trim"
    Then no advisory washout warning is emitted
