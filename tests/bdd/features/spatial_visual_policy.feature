@issue395
Feature: Spatial clipping, visual reference, assertion, critique, and forearm-roll arm IK policy

  @AC1
  Scenario: Zero-tolerance clipping and macro contact verification are enforced
    Given the model-asset skill and always-on rules
    When an agent checks the clipping and contact verification requirements
    Then unwhitelisted interpenetration is treated as a blocking defect
    And macro, end-on, and 2D cross-section slice views are required for contact points

  @AC2
  Scenario: Visual references, cavity/slice inspection, and orthogonal basis math are required
    Given the model-asset skill and rigging documentation
    When an agent prepares proportions and pose orientation math
    Then captured visual reference photos must be inspected directly with read_file
    And receiving cavities, bone-local slices, and orthogonal basis frames are mandated

  @AC3
  Scenario: Hard-fail biomechanical assertions and pre-bake clay orthos gate rendering and baking
    Given the model-asset skill and always-on rules
    When an agent validates an asset edit prior to baking
    Then hard-fail assertions are required before rendering without rationalizing failures
    And fast clay orthos compared against baseline and sibling assets precede 4K bakes

  @AC4
  Scenario: Isolated adversarial visual critique precedes final presentation
    Given the model-asset skill and consumer documentation
    When an agent reaches final visual review
    Then an isolated adversarial visual critic pass checks the explicit defect checklist

  @AC5
  Scenario: Godot add-on ships typed NmgArmIkModifier with left and right arm tests
    Given the Godot add-on scripts and tests
    When checking NmgArmIkModifier and its headless test suite
    Then NmgArmIkModifier implements swing-twist forearm roll distribution with static typing
    And test_nmg_arm_ik_modifier.gd exercises both left and right arms
