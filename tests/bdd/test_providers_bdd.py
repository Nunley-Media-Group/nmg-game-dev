"""BDD acceptance tests for project provider routing (#340)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from nmg_game_dev.finalize import get_provider_config
from nmg_game_dev.gemini import (
    GeminiError,
    api_key,
    credits_depleted_error,
    redact,
)
from nmg_game_dev.onboard import run_onboard
from nmg_game_dev.onboard.commands import HostFacts
from nmg_game_dev.onboard.instructions import block_text
from nmg_game_dev.providers import (
    DEFAULT_OPTIONS,
    DEFAULT_PROVIDERS,
    ProviderError,
    load_providers,
    resolve_provider,
    save_providers,
)
from nmg_game_dev.providers.__main__ import main as providers_main
from tests.onboard_fakes import (
    FakeRunner,
    all_tools_present,
    make_consumer,
    make_framework,
    small_disk,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
scenarios("providers.feature")


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"tmp_path": tmp_path, "consumer": tmp_path / "consumer"}


@given("a consumer project with nmg-providers.json and nmg-providers.local.json")
def _project_with_both_files(ctx: dict[str, Any]) -> None:
    root: Path = ctx["consumer"]
    root.mkdir()
    save_providers(
        root / "nmg-providers.json",
        defaults={"textures": "nano-banana", "music": "none", "speech": "none"},
        options={"nano-banana": {"mode": "antigravity"}},
    )
    (root / "nmg-providers.local.json").write_text(
        json.dumps(
            {
                "defaults": {"music": "elevenlabs"},
                "options": {
                    "nano-banana": {"mode": "gemini-api"},
                },
            }
        ),
        encoding="utf-8",
    )


@given("a consumer project with no provider config files")
def _empty_project(ctx: dict[str, Any]) -> None:
    ctx["consumer"].mkdir()


@when("the provider config is queried via CLI and get_provider_config")
def _query_config(ctx: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    assert providers_main(["show", "--project", str(ctx["consumer"])]) == 0
    ctx["cli_config"] = json.loads(capsys.readouterr().out)
    ctx["mcp_config"] = get_provider_config(str(ctx["consumer"]))


@then("both return the deep-merged effective defaults, options, and allowed providers")
def _assert_merged(ctx: dict[str, Any]) -> None:
    for payload in (ctx["cli_config"], ctx["mcp_config"]):
        assert payload["defaults"]["textures"] == "nano-banana"
        assert payload["defaults"]["music"] == "elevenlabs"
        assert payload["defaults"]["speech"] == "none"
        assert payload["options"]["nano-banana"]["mode"] == "gemini-api"
        assert "lyria" not in payload["options"]
        assert "gemini-tts" not in payload["options"]
        assert payload["allowed"]["models_3d"] == ["blender", "meshy"]
        for role in ("music", "sfx", "speech"):
            assert payload["allowed"][role] == ["elevenlabs", "none"]
        assert payload["sources"] == ["nmg-providers.json", "nmg-providers.local.json"]


@then("it returns the documented built-in defaults and options")
def _assert_defaults(ctx: dict[str, Any]) -> None:
    for payload in (ctx["cli_config"], ctx["mcp_config"]):
        assert payload["defaults"] == DEFAULT_PROVIDERS
        assert payload["options"] == DEFAULT_OPTIONS
        assert payload["sources"] == []


@given(parsers.parse('a consumer project whose effective music default is "{provider}"'))
def _project_music_default(ctx: dict[str, Any], provider: str) -> None:
    root: Path = ctx["consumer"]
    root.mkdir()
    save_providers(root / "nmg-providers.json", defaults={"music": provider})
    (root / "nmg-providers.local.json").write_text("{}", encoding="utf-8")
    ctx["before_project"] = (root / "nmg-providers.json").read_bytes()
    ctx["before_local"] = (root / "nmg-providers.local.json").read_bytes()


@when(parsers.parse('role "{role}" is resolved with override "{override}"'))
def _resolve_with_override(ctx: dict[str, Any], role: str, override: str) -> None:
    ctx["resolved"] = resolve_provider(role, override=override, project_root=ctx["consumer"])


@then(parsers.parse('the resolved provider is "{provider}" with overridden true'))
def _assert_overridden(ctx: dict[str, Any], provider: str) -> None:
    assert ctx["resolved"].provider == provider
    assert ctx["resolved"].overridden is True


@then("neither provider config file is modified")
def _assert_unmodified(ctx: dict[str, Any]) -> None:
    root: Path = ctx["consumer"]
    assert (root / "nmg-providers.json").read_bytes() == ctx["before_project"]
    assert (root / "nmg-providers.local.json").read_bytes() == ctx["before_local"]


@given("a consumer project with an invalid provider mapping in nmg-providers.json")
def _invalid_project_file(ctx: dict[str, Any]) -> None:
    root: Path = ctx["consumer"]
    root.mkdir()
    (root / "nmg-providers.json").write_text(
        json.dumps({"version": 1, "defaults": {"music": "nano-banana"}}),
        encoding="utf-8",
    )


@given('a consumer project with legacy "lyria" and "gemini-tts" audio config')
def _legacy_gemini_audio_config(ctx: dict[str, Any]) -> None:
    root: Path = ctx["consumer"]
    root.mkdir()
    (root / "nmg-providers.json").write_text(
        json.dumps({"version": 1, "defaults": {"music": "lyria", "speech": "gemini-tts"}}),
        encoding="utf-8",
    )


@when("the provider config is loaded")
def _try_load(ctx: dict[str, Any]) -> None:
    try:
        load_providers(ctx["consumer"])
    except ProviderError as exc:
        ctx["error"] = exc


@then(parsers.parse('it fails with code "{code}" and names the offending field and valid choices'))
def _assert_provider_error(ctx: dict[str, Any], code: str) -> None:
    err: ProviderError = ctx["error"]
    assert err.code == code
    assert "defaults.music" in err.message
    assert "elevenlabs" in err.remediation and "none" in err.remediation
    assert "lyria" not in err.remediation
    assert "gemini-tts" not in err.remediation


@given("a fresh consumer project on a non-Apple host with little free disk")
def _fresh_consumer_non_apple(ctx: dict[str, Any]) -> None:
    tmp_path: Path = ctx["tmp_path"]
    ctx["consumer"] = make_consumer(tmp_path / "consumer")
    framework = make_framework(tmp_path / "framework")
    (framework / "docs" / "design-contract.md").write_text("# Design\n", encoding="utf-8")
    ctx["framework"] = framework
    ctx["ext"] = tmp_path / "ext"
    ctx["host"] = HostFacts(system="Linux", machine="x86_64")


@when(
    parsers.parse(
        'onboarding installs with --providers setting textures to "{tex}" and --skip-local-models'
    )
)
def _onboard_skip(ctx: dict[str, Any], tex: str) -> None:
    ctx["results"] = {
        r.name: r
        for r in run_onboard(
            ctx["consumer"],
            framework=ctx["framework"],
            providers=json.dumps({"defaults": {"textures": tex, "art_2d": tex}}),
            skip_local_models=True,
            env={"BLENDER_EXTENSIONS_DIR": str(ctx["ext"])},
            run=FakeRunner(),
            which=all_tools_present,
            host=ctx["host"],
            free_bytes=small_disk,
            godot_app=ctx["tmp_path"] / "no-godot",
        )
    }


@then(parsers.parse('nmg-providers.json is written with textures "{tex}"'))
def _assert_providers_written(ctx: dict[str, Any], tex: str) -> None:
    path = ctx["consumer"] / "nmg-providers.json"
    assert path.is_file()
    assert load_providers(ctx["consumer"]).defaults["textures"] == tex
    ctx["saved_bytes"] = path.read_bytes()


@then("texture_models, texture_env, and texture_env_local report skipped")
def _assert_texture_steps_skipped(ctx: dict[str, Any]) -> None:
    for step in ("texture_models", "texture_env", "texture_env_local"):
        assert ctx["results"][step].status == "skipped"


@then(parsers.parse('.gitignore includes "{entry}"'))
def _assert_gitignore_entry(ctx: dict[str, Any], entry: str) -> None:
    lines = (ctx["consumer"] / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert entry in lines


@when("onboarding re-runs without --providers and with --refresh")
def _onboard_refresh(ctx: dict[str, Any]) -> None:
    ctx["refresh_results"] = {
        r.name: r
        for r in run_onboard(
            ctx["consumer"],
            framework=ctx["framework"],
            skip_local_models=True,
            refresh=True,
            env={"BLENDER_EXTENSIONS_DIR": str(ctx["ext"])},
            run=FakeRunner(),
            which=all_tools_present,
            host=ctx["host"],
            free_bytes=small_disk,
            godot_app=ctx["tmp_path"] / "no-godot",
        )
    }


@then("providers_config reports unchanged and nmg-providers.json is untouched")
def _assert_providers_preserved(ctx: dict[str, Any]) -> None:
    assert ctx["refresh_results"]["providers_config"].status == "unchanged"
    assert (ctx["consumer"] / "nmg-providers.json").read_bytes() == ctx["saved_bytes"]


@given("the repository skills and agent instruction block")
def _repo_skills(ctx: dict[str, Any]) -> None:
    ctx["onboard_skill"] = (REPO_ROOT / "skills" / "onboard-consumer" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    ctx["model_skill"] = (REPO_ROOT / "skills" / "model-asset" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    ctx["block"] = block_text()


@when("onboard-consumer, model-asset, and the agent instruction block are inspected")
def _inspect_skills() -> None:
    pass


@then("onboard-consumer interviews for all six roles and conditional local model skip")
def _assert_onboard_skill(ctx: dict[str, Any]) -> None:
    text = ctx["onboard_skill"]
    for role in ("textures", "art_2d", "music", "sfx", "speech", "models_3d"):
        assert role in text
    assert "--skip-local-models" in text
    assert "--providers" in text


@then(
    "model-asset routes new 3D assets via models_3d with prompt override "
    "without mutating nmg-providers.json"
)
def _assert_model_skill(ctx: dict[str, Any]) -> None:
    text = ctx["model_skill"]
    assert "models_3d" in text
    assert "generate_model" in text
    assert "meshy.api_key_missing" in text
    assert "retexture_model" in text
    assert "without modifying `nmg-providers.json`" in text


@then("the agent instruction block points agents at nmg-providers.json and get_provider_config")
def _assert_block(ctx: dict[str, Any]) -> None:
    assert "nmg-providers.json" in ctx["block"]
    assert "get_provider_config" in ctx["block"]


@given("a project with GEMINI_API_KEY in .env")
def _gemini_dotenv(ctx: dict[str, Any]) -> None:
    root: Path = ctx["consumer"]
    root.mkdir()
    ctx["secret"] = "AIzaSyTESTKEY1234567890"
    (root / ".env").write_text(f"GEMINI_API_KEY={ctx['secret']}\n", encoding="utf-8")


@when("nmg_game_dev.gemini loads the key and redacts it from an error message")
def _gemini_load_and_redact(ctx: dict[str, Any]) -> None:
    ctx["loaded_key"] = api_key({}, ctx["consumer"])
    ctx["redacted"] = redact(f"request failed with {ctx['loaded_key']}", ctx["loaded_key"])


@then("the key matches .env and redacted text never leaks it")
def _assert_gemini_redacted(ctx: dict[str, Any]) -> None:
    assert ctx["loaded_key"] == ctx["secret"]
    assert ctx["secret"] not in ctx["redacted"]
    assert "***" in ctx["redacted"]


@when("no GEMINI_API_KEY is set")
def _gemini_missing(ctx: dict[str, Any]) -> None:
    empty = ctx["tmp_path"] / "empty-gemini"
    empty.mkdir()
    try:
        api_key({}, empty)
    except GeminiError as exc:
        ctx["gemini_err"] = exc


@then("it raises gemini.api_key_missing with Prepay and Auto-Reload OFF guidance")
def _assert_gemini_missing(ctx: dict[str, Any]) -> None:
    err: GeminiError = ctx["gemini_err"]
    assert err.code == "gemini.api_key_missing"
    assert "Prepay" in err.remediation
    assert "Auto-Reload OFF" in err.remediation


@then("credits_depleted_error returns gemini.credits_depleted with no auto-retry")
def _assert_credits_depleted() -> None:
    err = credits_depleted_error("HTTP 429")
    assert err.code == "gemini.credits_depleted"
    assert "no auto-retry" in err.message.lower() or "without auto-retry" in err.message.lower()
