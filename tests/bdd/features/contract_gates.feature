Feature: Contract gates for stray vertex color attributes and shredded meshes
  Finalize and contract validation reject unreferenced vertex color attributes
  and closed-solid meshes exceeding open boundary-edge ratio thresholds while
  allowing explicit open-sheet opt-outs and stripping stray color layers during
  Desktop cleanup.

  Scenario: Flag unreferenced vertex color attributes on non-terrain meshes
    Given a non-terrain mesh carrying an unreferenced color attribute "Dirt"
    When contract validation inspects the mesh color attributes
    Then it reports geometry.unexpected_color_attribute naming the mesh and "Dirt"

  Scenario: Strip unreferenced color attributes during Desktop cleanup
    Given a non-terrain mesh carrying an unreferenced color attribute "Dirt"
    When Desktop cleanup runs prior to GLB export
    Then "Dirt" is removed, recorded in the cleanup result, and absent from the GLB

  Scenario: Fail closed-solid meshes exceeding the open boundary-edge ratio threshold
    Given a closed-solid mesh whose welded boundary-edge ratio exceeds 0.05
    When contract validation runs geometry checks
    Then validation fails with geometry.shredded_mesh reporting counts, ratio, and samples
    And ratios between 0.02 and 0.05 emit a non-blocking warning

  Scenario: Honor explicit nmg_open_sheet opt-out
    Given an open-sheet mesh opted out via object or material nmg_open_sheet = True
    When contract validation runs geometry checks
    Then geometry.shredded_mesh is skipped while geometry.normals still runs
