# Review Instructions

Fresh-context review checklist. Keep concise (≤ 120 lines / ≤ 30 rules); graduate
mechanical rules to `.agents/sdlc-hooks.json` or linters/tests when possible.

## What Important Means

Reserve **Important** for defects that break issue ACs, violate SOLID/architecture boundaries,
introduce resilience/lifecycle or cold-start/upgrade bugs, corrupt data, leak secrets/auth,
break rollout compatibility, or let a gate pass on stale or mocked evidence.
Cap **Nits** at 5 per review with clear fixes.

## Always Check

- **AC & BDD coverage**: Every new/changed user-facing or API behavior has an executable
  BDD scenario or behavioral test matching the issue ACs.
- **Branch & error-path coverage**: Every new/changed conditional branch, fallback, or error
  handler has a test assertion exercising both outcomes.
- **SOLID & architecture**: Flag God-file/complexity creep, missing dependency injection,
  layer/import-cycle violations, duplicated logic clones, unjustified lint/type suppressions,
  and (when present on the issue) unaddressed `## Impact Analysis` code/UX surfaces or drift
  from `## Implementation Guidance` stack/SOLID boundaries.
- **Resilience & lifecycle**: Flag outbound HTTP/network calls missing wall-clock timeouts or
  cancellation, unguarded async callbacks after disposal/unmount, and blocking startup paths.
- **Cold-start & upgrade safety**: Verify cold-start empty-cache behavior and fresh-install vs.
  upgrade state/schema preservation (no silent data loss or stale in-memory-only assumptions).
- **Rollout & cutover safety**: Flag breaking IaC, secret/env, schema, or store-metadata changes
  that fail on staggered or unmigrated rollouts.
- **Runtime boundary proof**: New/changed HTTP, DB, UI, or native boundaries are scheduled/verified
  live in Tier 2 (and screenshots/videos/crash logs inspected when visual).
- **Injected test dependencies**: Tests sandbox env, clock, filesystem, git, and external processes.
- **Evidence**: Cite exact `file:line` for every finding.

## Repo-Specific Defect Classes

1. Keep root `plugin.json` strictly limited to Antigravity's allowlisted keys (`name`,
   `displayName`, `version`, `description`, `author`, `homepage`, `repository`, `logo`,
   `suggestedPrompts`, `disabled`).
2. Keep MCP server names prefixed (`nmg-game-dev-*`) and env interpolation harness-safe
   (`$PLUGIN_ROOT` in `mcp_config.json`, `${CLAUDE_PLUGIN_ROOT}` in `.mcp.json`).
3. Keep `hooks/*.py` supporting both Claude Code (`tool_input` / `hookSpecificOutput`) and
   Antigravity (`toolCall.args` / `decision`+`reason`) payloads without breaking exit-code or
   stderr behavior.
4. Keep repo-root `.claude/settings.json` absent (consumer `SessionStart` hooks belong only
   under `templates/consumer/`).
5. Ensure consumer onboarding templates and steps stay idempotent across reruns and never
   commit `.env`, `.env.local`, or secret scan targets; Antigravity consumer
   `.agents/hooks.json` commands must account for CWD being `.agents/`
   (`../scripts/start-blender-mcp.sh`).
6. No live Godot editor bridge or Godot MCP server; no pinned Godot or `mcp-for-blender`
   versions; no hard-coded local paths in shipped scripts; no cross-variant (`Desktop/` ↔
   `Mobile/`) hard links.
7. Long-running Blender work runs in detached background jobs with hash-checked load-back;
   Blender add-on uses only Blender-bundled deps; GDScript uses tabs and full static typing;
   MCP servers log to stderr only and return structured `{code, message, remediation}` errors.
8. Consumer-facing feature changes update onboarding/skill docs and templates in the same PR.
