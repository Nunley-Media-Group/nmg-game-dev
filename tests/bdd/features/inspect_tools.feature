# File: tests/bdd/features/inspect_tools.feature
# Acceptance criteria for issue #394: blocking interpenetration, BVH/SDF penetration gate,
# receiving cavity, bone-local slices, 2D cross-section slices, and clay orthographic suite.
Feature: Blocking spatial interpenetration and geometry inspection tools

  Scenario: Unwhitelisted interpenetration blocks inspect_asset while whitelisted pairs pass
    Given an asset collection with two interpenetrating parts and no overlap whitelist
    When inspect_asset runs with default settings and then with an explicit pair whitelist
    Then unwhitelisted interpenetration is blocking and passes only when whitelisted

  Scenario: Penetration summary catches partial vertex impalement and passes with clearance
    Given source vertices where two penetrate a target beyond tolerance
    When summarize_penetration evaluates the hits and a cleared hit list
    Then the penetrating run reports passed false with max_penetration_mm and sorted samples
    And the cleared run reports penetrating_verts 0, max_penetration_mm 0.0, and passed true

  Scenario: Receiving cavity reports inner radius and diameter for a C-shaped pocket
    Given a C-shaped pocket point cloud of inner radius 10.6 mm with a thick outer shell
    When compute_receiving_cavity runs along the pocket axis
    Then it reports radius_mm within 0.5 mm of 10.6 and diameter_mm within 1.0 mm of 21.2

  Scenario: Bone-local slices report extents and surface tilt within 1 degree
    Given bone-local vertices forming a slab tilted 18 degrees around the bone Y axis
    When compute_bone_local_slices slices along the Y axis
    Then each slice reports extents and overall_tilt_deg is within 1 degree of 18 degrees

  Scenario: 2D cross-section slice detects overlapping contours and highlights intersections
    Given two overlapping closed 2D slice contours and two separated contours
    When rasterize_slice_plot renders each pair to an RGBA buffer
    Then the overlapping plot reports crossings and overlap pixels while the separated plot does not

  Scenario: Pre-bake clay ortho suite renders baseline and sibling comparison sheets without Cycles
    Given a target collection, a pre-edit baseline collection, and a sibling collection
    When render_clay_orthos runs in BLENDER_WORKBENCH mode
    Then pure ortho clay PNGs and labeled comparison sheets are produced and the scene is untouched
