# nmg-game-dev

Blender-first, Godot-shipped content pipeline for NMG games. Harness-agnostic plugin (Claude Code, Antigravity, Codex), Blender add-on, and Godot add-on; consumer setup runs via `/onboard-consumer`.

## Where to start

- **Product direction**: `steering/snippets/project-product.md`
- **Technical standards + gates**: `steering/snippets/project-tech.md`
- **Code organization**: `steering/snippets/project-structure.md`
- **Asset & design contracts**: `docs/asset-contract.md`, `docs/design-contract.md`
- **Start a new unit of work**: `/sdlc-draft-issue`
- **Consumer onboarding**: `docs/onboarding/index.md`

## Session-start hook — consumer-only

`scripts/start-blender-mcp.sh` runs in consumer game projects via `.claude/settings.json` (Claude Code) and `.agents/hooks.json` (Antigravity). Keep repo-root `.claude/settings.json` absent — this repo is a library, not a game. Templates live in `templates/consumer/`.

## Verification

- Manifest & skill check: `node ../nmg-sdlc/scripts/validate-plugin.mjs --root .`
- Unit & BDD tests: `.venv/bin/pytest`

## Versioning

| File | Field |
| --- | --- |
| `VERSION` | raw semver |
| `plugin.json` | `version` |
| `.claude-plugin/plugin.json` | `version` |
| `.codex-plugin/plugin.json` | `version` |
| `plugins/nmg-game-dev-blender-addon/blender_manifest.toml` | `version` |
| `plugins/nmg-game-dev-godot-addon/addons/nmg_game_dev/plugin.cfg` | `version` |
