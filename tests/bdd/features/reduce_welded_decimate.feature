Feature: UV-preserving quantized welding and boundary-ratio gate in reduce_core
  Reducing UV-split or pinhole high-poly meshes welds quantized 3D positions
  while preserving per-loop UVs before quadric decimation, supports optional
  small-hole filling, and enforces max_boundary_ratio across all entry points.

  Scenario: Quantized welding preserves per-loop UVs before quadric decimation
    Given a high-poly mesh with duplicated vertices along UV seams
    When reduce_asset fits and decimates the copy
    Then seams are welded preserving per-loop UVs and stay manifold

  Scenario: Hard post-decimate max_boundary_ratio gate rejects shredded output
    Given a reduced non-sheet part whose boundary-edge ratio exceeds max_boundary_ratio
    When reduce_asset validates post-decimate boundary ratios
    Then it fails with reduce.shredded_mesh naming the part, ratio, and limit
    And open sheets marked nmg_open_sheet = True are exempt

  Scenario: Optional small-hole fill seals micro-pinholes cleanly
    Given a source mesh with small pinhole boundary loops
    When reduce_asset runs with fill_holes_sides enabled
    Then small holes are filled before final triangulation and boundary ratio drops

  Scenario: CLI, MCP, and host validation reject invalid max_boundary_ratio values
    Given an invalid max_boundary_ratio outside 0 to 1 or boolean
    When the reduce request is validated
    Then it fails with reduce.invalid_override before any job starts
