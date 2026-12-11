# Review Checklist

Repo-specific defect classes and review checks for `nmg-game-dev`:

1. Keep root `plugin.json` strictly limited to Antigravity's allowlisted keys (`name`, `displayName`, `version`, `description`, `author`, `homepage`, `repository`, `logo`, `suggestedPrompts`, `disabled`).
2. Keep MCP server names prefixed (`nmg-game-dev-*`) and env interpolation harness-safe (`$PLUGIN_ROOT` in `mcp_config.json`, `${CLAUDE_PLUGIN_ROOT}` in `.mcp.json`).
3. Keep `hooks/*.py` supporting both Claude Code (`tool_input` / `hookSpecificOutput`) and Antigravity (`toolCall.args` / `decision`+`reason`) payloads without breaking exit-code or stderr behavior.
4. Keep repo-root `.claude/settings.json` absent (consumer `SessionStart` hooks belong only under `templates/consumer/`).
5. Ensure consumer onboarding templates and steps stay idempotent across reruns and never commit `.env`, `.env.local`, or secret scan targets.
6. Ensure Antigravity consumer `.agents/hooks.json` commands account for CWD being `.agents/` (`../scripts/start-blender-mcp.sh`).
