# Contributing

## Project Context

`nmg-game-dev` is a Blender-first content-generation framework for Godot 4 games.
It ships as a cross-harness plugin (Claude Code, Google Antigravity, OpenAI Codex),
Blender add-on, and Godot 4 add-on, with consumer-side onboarding handled by
framework skills and templates.

Before changing behavior, read:

- [`AGENTS.md`](AGENTS.md) for architecture summary, delivery commands, hard invariants,
  and the `## Versioning` mirror table.
- [`REVIEW.md`](REVIEW.md) for the fresh-context review checklist and repo-specific
  defect classes.
- [`docs/asset-contract.md`](docs/asset-contract.md) and
  [`docs/design-contract.md`](docs/design-contract.md) for asset and design contracts.
- [`steering/test-selection.md`](steering/test-selection.md) for targeted Tier 2
  verification routing.

## nmg-sdlc v6 Workflow

GitHub issues are the spec — define behavior with observable Given/When/Then
acceptance criteria and official `blocked-by` edges via REST API. Never commit a
`specs/` directory.

Core skills:

- `/sdlc-draft-issue [need]` — analyze code/UX impact, check overlapping issues,
  and draft or update a GitHub issue with Given/When/Then ACs.
- `/sdlc-deliver [#N …]` — freeflow end-to-end delivery: Tier 1 + diff hygiene →
  fresh-context review (`HEAD` stamp) → live Tier 2 proof (`HEAD` stamp) →
  label-driven `VERSION`/`CHANGELOG.md` bump → pre-push/PR → auto-merge.
- `/sdlc-onboard` — onboard or upgrade repo `nmg-sdlc` v6 configuration.
- `/sdlc-retro` — prune stale rules from `AGENTS.md`/`REVIEW.md` and capture new
  high-signal rules from recent merged PRs.

## Local Hooks & Pre-Push

Deterministic lifecycle hooks live in [`.agents/sdlc-hooks.json`](.agents/sdlc-hooks.json)
and run via `nmg-sdlc`'s `scripts/run-hooks.mjs`. Enable the local pre-push hook once
per clone:

```bash
git config core.hooksPath .githooks
```

## Implementation and Verification

Keep edits scoped to the issue. Update code, tests, consumer templates, and docs
together when a contract spans both framework and consumer projects.

- **Tier 1 (always)**: `uv run pytest tests/unit tests/bdd -q`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy src tests`, plus
  `claude plugin validate .` and `nmg-sdlc`'s `validate-plugin.mjs --root .` when
  plugin manifests, skills, or hooks change.
- **Tier 2 (runtime/boundary changes)**: run the matching gate(s) from
  [`steering/test-selection.md`](steering/test-selection.md) (`scripts/run-blender-tests.sh`,
  `scripts/run-godot-tests.sh`, `scripts/ship-smoke.sh`,
  `uv run python scripts/validate-mcp-tools.py`).
- **Tier 3 (pre-release / explicit only)**: `uv run pytest tests/e2e --runslow`.

`VERSION` is the single source of truth for versioning. Do not bump `VERSION` manually
in feature branches — `sdlc-deliver` runs `bump-version.mjs` using the issue labels
and updates `VERSION`, `CHANGELOG.md`, and every mirror listed in `AGENTS.md`.
`pyproject.toml` derives `project.version` dynamically from `VERSION` via hatchling.
