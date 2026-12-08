# Design: Signal nmg-plugins on each push to main so releases reach claude.ai

**Issue**: #335
**Date**: 2026-12-08
**Status**: Approved
**Author**: Claude Code

## Overview

A workflow on `push` to `main` (and manual dispatch) reads `.claude-plugin/plugin.json`'s version and posts `repos/Nunley-Media-Group/nmg-plugins/dispatches` with `event_type: nmg-game-dev-main-updated`. nmg-plugins' `record-plugin-release.yml` records a changed version and pins the commit; that catalog change starts claude.ai's sync. It mirrors nmg-sdlc's `sync-marketplace-pointer.yml`.

## Error and State Paths

- No `NMG_PLUGINS_DISPATCH_TOKEN`: the step exits 0 with a notice; nmg-plugins' scheduled poll records the release.
- An unchanged version: nmg-plugins records nothing.

## Change History

| Issue | Date | Summary |
|-------|------|---------|
| #335 | 2026-12-08 | Initial design |
