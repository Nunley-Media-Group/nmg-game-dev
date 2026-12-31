# Selective Test & E2E Routing

Use this guide to keep Tier 2 verification fast and diff-scoped.

## Non-Runtime Paths (Skip Tier 2)

Changes confined to `docs/`, `steering/`, `README.md`, `CONTRIBUTING.md`, `REVIEW.md`,
`AGENTS.md`, `.github/workflows/`, or `.agents/` run no application code — skip heavy
integration/E2E cases.

## Targeted Tier 2 Selection

| Changed Area | Focused Verification Command |
| --- | --- |
| `plugins/nmg-game-dev-blender-addon/**`, `tests/blender/**`, `scripts/blender/**`, `scripts/run-blender-tests.sh` | `scripts/run-blender-tests.sh` |
| `plugins/nmg-game-dev-godot-addon/**`, `src/nmg_game_dev/godot/**`, `tests/godot/**`, `scripts/run-godot-tests.sh` | `scripts/run-godot-tests.sh` |
| `skills/ship/**`, `src/nmg_game_dev/ship/**`, `scripts/sign-macos.sh`, `scripts/notarize-macos.sh`, `scripts/ship-smoke.sh`, `src/nmg_game_dev/godot/presets.py`, `tests/godot/**` | `scripts/ship-smoke.sh` |
| `mcp-servers/**`, `scripts/validate-mcp-tools.py` | `uv run python scripts/validate-mcp-tools.py` |
| `.claude-plugin/**`, `.codex-plugin/**`, `plugin.json`, `.mcp.json`, `mcp_config.json`, `hooks.json`, `hooks/**`, `rules/**`, `skills/**`, `templates/consumer/**` | `claude plugin validate .` and `node /home/rnunley/src/nmg-plugins/plugins/nmg-sdlc/scripts/validate-plugin.mjs --root .` |

## When Full Suite (`Tier 3`) Is Justified

Reserve `uv run pytest tests/e2e --runslow` (drives live Blender and texture MCPs plus a real
Godot binary) for pre-release checks or explicit user requests.
