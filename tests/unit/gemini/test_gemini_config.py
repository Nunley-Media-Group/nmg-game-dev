"""Unit tests for the shared nmg_game_dev.gemini foundation (#340)."""

from __future__ import annotations

from pathlib import Path

import pytest

from nmg_game_dev.gemini import (
    GeminiError,
    api_key,
    credits_depleted_error,
    has_api_key,
    is_credits_depleted,
    redact,
)


def test_api_key_prefers_env_then_dotenv_and_respects_project_dir(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".env").write_text('export GEMINI_API_KEY="dotenv-secret"\n', encoding="utf-8")

    assert api_key({"GEMINI_API_KEY": "env-secret"}, project) == "env-secret"
    assert api_key({"PROJECT_DIR": str(project)}, tmp_path) == "dotenv-secret"
    assert api_key({"CLAUDE_PROJECT_DIR": str(project)}, tmp_path) == "dotenv-secret"
    assert api_key({}, project) == "dotenv-secret"
    assert has_api_key({}, project) is True


def test_missing_api_key_raises_with_prepay_remediation(tmp_path: Path) -> None:
    assert has_api_key({}, tmp_path) is False
    with pytest.raises(GeminiError) as caught:
        api_key({}, tmp_path)
    err = caught.value
    assert err.code == "gemini.api_key_missing"
    assert err.stage == "gemini"
    assert "Prepay" in err.remediation
    assert "Auto-Reload OFF" in err.remediation
    assert "coding-agent LLM chat" in err.remediation


def test_redact_masks_every_occurrence() -> None:
    assert redact("k=abc and abc", "abc") == "k=*** and ***"
    assert redact("unchanged", "") == "unchanged"


def test_credits_depleted_error_and_detection() -> None:
    err = credits_depleted_error("RESOURCE_EXHAUSTED")
    assert err.code == "gemini.credits_depleted"
    assert err.stage == "gemini"
    assert "429" in err.message
    assert "without auto-retry" in err.message

    class _StatusError(Exception):
        status_code = 429

    class _CodeError(Exception):
        code = 429

    assert is_credits_depleted(_StatusError("boom")) is True
    assert is_credits_depleted(_CodeError("boom")) is True
    assert is_credits_depleted(RuntimeError("HTTP 429 RESOURCE_EXHAUSTED")) is True
    assert is_credits_depleted(RuntimeError("prepay credit exhausted")) is True
    assert is_credits_depleted(RuntimeError("unrelated 500 error")) is False
