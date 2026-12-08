# Requirements: Signal nmg-plugins on each push to main so releases reach claude.ai

**Issue**: #335
**Date**: 2026-12-08
**Status**: Approved
**Author**: Claude Code

## User Story

**As a** maintainer of the nmg-plugins marketplace
**I want** nmg-game-dev to tell nmg-plugins about each push to `main`
**So that** its releases reach claude.ai without anyone touching nmg-plugins

## Acceptance Criteria

### AC1: Dispatch on every push to main

**Given** a push to `main`
**When** `.github/workflows/sync-marketplace-pointer.yml` runs
**Then** it dispatches `nmg-game-dev-main-updated` to Nunley-Media-Group/nmg-plugins with the `plugin.json` version and the commit SHA

### AC2: A missing token is not an error

**Given** no `NMG_PLUGINS_DISPATCH_TOKEN` secret
**When** the workflow runs
**Then** it exits 0 with a notice that nmg-plugins' scheduled poll records the release

## Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR1 | The dispatch carries only the repository, version, SHA and run URL | Must |

## Change History

| Issue | Date | Summary |
|-------|------|---------|
| #335 | 2026-12-08 | Initial requirements |
| #335 | 2026-12-08 | AC2: a missing token is a notice; nmg-plugins polls each plugin |
