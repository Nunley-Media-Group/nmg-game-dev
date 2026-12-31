# nmg-game-dev

Blender-first, Godot-shipped content pipeline for NMG games. Cross-harness plugin (Claude Code, Antigravity, Codex), Blender add-on, and Godot 4 add-on; consumer setup runs via `/onboard-consumer`.

## Delivery & Verification

- **Freeflow delivery**: Use `sdlc-deliver` (`Plan → Build → Tier 1 + Hooks → Fresh Review (HEAD stamp) → Tier 2 → Bump & Merge`). Start new work with `/sdlc-draft-issue` — GitHub issues with Given/When/Then ACs and official `blocked-by` edges are the spec; never commit `specs/`.
- **Tier 1 (always)**: `uv run pytest tests/unit tests/bdd -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, plus `claude plugin validate .` and `node /home/rnunley/src/nmg-plugins/plugins/nmg-sdlc/scripts/validate-plugin.mjs --root .` when plugin manifests, skills, or hooks change.
- **Tier 2 (runtime/boundary changes, see `steering/test-selection.md`)**: `scripts/run-blender-tests.sh`, `scripts/run-godot-tests.sh`, `scripts/ship-smoke.sh`, `uv run python scripts/validate-mcp-tools.py`.
- **Tier 3 (pre-release / explicit only)**: `uv run pytest tests/e2e --runslow`.
- **Repo hooks & pre-push**: Deterministic lifecycle hooks live in `.agents/sdlc-hooks.json` and run via `<plugin-root>/scripts/run-hooks.mjs` (`verify:tier1`, `before:review`, `verify:tier2`, `after:version`, `before:pr`, `pre-push`), enforced locally by `.githooks/pre-push` (`git config core.hooksPath .githooks`) and plugin `PreToolUse` guards.
- **Review**: Run an independent read-only review against `REVIEW.md` and issue ACs *after* Tier 1 and *before* Tier 2, recording `--record-review --verdict PASS`. Any post-review code edit invalidates the stamp.

## Hard Invariants

- **Blender-first, headless Godot**: Author assets freeform in Blender 5.2 LTS (`uvx mcp-for-blender@latest`) and compose levels in Godot 4 (`latest stable`, never pinned). Every Godot stage runs `godot --headless` only via `src/nmg_game_dev/godot/` — never add a live Godot editor bridge or Godot MCP server. GDScript probes (`extends SceneTree`) print one `NMG_RESULT {json}` line.
- **Consumer-only SessionStart hook**: Keep repo-root `.claude/settings.json` absent (this repo is a library, not a game). Consumer templates live in `templates/consumer/` (`.claude/settings.json` for Claude Code; `.agents/hooks.json` for Antigravity, where CWD is `.agents/`). `scripts/start-blender-mcp.sh` must stay idempotent, detached (`nohup … & disown`), and env-overridable (`BLENDER_BIN`, `BLENDER_APP`, `BLENDER_MCP_PORT`).
- **Long-running Blender work**: Run bakes, variants, and finalize detached via `python -m nmg_game_dev.finalize run-job` against a checkpoint (never inline inside a 180 s MCP call); load back only if the session collection hash is unchanged.
- **Split-variant asset contract**: Consumer `game/assets/<Category>/<Name>/{Desktop,Mobile}/` variants share logical names; cross-platform gameplay code loads variant-free paths through `NmgAssets.resolve_variant_path` or `NmgVariantScene` and never hard-links across `Desktop/` and `Mobile/`.
- **Tool & provider boundaries**: Never pin Blender MCP or Godot versions. Keep `pyproject.toml` `project.version` dynamic (derived from `VERSION` via hatchling) so bumps never stale `uv.lock`. Never ship ElevenLabs/Meshy keys or declare an ElevenLabs MCP server.
- **Contracts & guides**: `docs/asset-contract.md`, `docs/design-contract.md`, `docs/onboarding/index.md`, `steering/test-selection.md`.

## Instruction Hygiene (`/learn` Routing)

- Recurring defect classes & review blind spots → `REVIEW.md` (≤ 120 lines / ≤ 30 rules).
- Non-obvious repo workflow/tooling invariants → `AGENTS.md` (≤ 150 lines) or scoped subdir `AGENTS.md`.
- Personal habits → user global rules. Reject generic model patches and file-discoverable facts; prefer automated checks in `.agents/sdlc-hooks.json` over prose.

## Versioning

`VERSION` is the single source of truth (`pyproject.toml` derives `version` dynamically via hatchling; the Blender add-on's `bl_info.version` reads `VERSION` at import time; `nmg-sdlc`'s `bump-version.mjs` syncs all mirrors and `CHANGELOG.md`).

| File | Field |
| --- | --- |
| `VERSION` | raw semver |
| `plugin.json` | `version` |
| `.claude-plugin/plugin.json` | `version` |
| `.codex-plugin/plugin.json` | `version` |
| `plugins/nmg-game-dev-blender-addon/blender_manifest.toml` | `version` |
| `plugins/nmg-game-dev-godot-addon/addons/nmg_game_dev/plugin.cfg` | `version` |
