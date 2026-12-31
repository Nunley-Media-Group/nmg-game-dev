# File: tests/bdd/features/gltf_occlusion.feature
# Acceptance criteria for issue #388: wire ORM red channel to glTF Material Output Occlusion
# so exported GLBs carry occlusionTexture and Godot imports with ao_enabled = true.
Feature: glTF Material Output occlusionTexture wiring and verification

  Scenario: Only the glTF Material Output group node is permitted as a GROUP node
    Given a glTF Material Output group node and a custom shader group node
    When is_gltf_output_group evaluates both nodes
    Then only the glTF Material Output group node is accepted

  Scenario: GLB occlusion check accepts shared ORM index and flags missing or mismatched refs
    Given a GLB whose occlusionTexture shares the ORM metallicRoughnessTexture index
    And a GLB whose material omits occlusionTexture
    And a GLB whose occlusionTexture points to a different image source
    When occlusion_defects validates each GLB
    Then the shared GLB has zero defects while missing and mismatched GLBs report defects

  Scenario: Godot texture verification requires ao_enabled true when an occlusionTexture is expected
    Given a GLB expecting an ao texture bound to the sibling ORM PNG
    When verify_mesh_textures checks a probed material with ao_enabled false and then true
    Then ao_enabled false fails with import_godot.mismatch and ao_enabled true passes
