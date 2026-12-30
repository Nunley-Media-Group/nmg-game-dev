"""Unit tests for nmg_game_dev.providers and onboarding provider routing (#340)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nmg_game_dev.onboard import run_onboard
from nmg_game_dev.onboard.__main__ import main as onboard_main
from nmg_game_dev.onboard.commands import HostFacts
from nmg_game_dev.providers import (
    ALLOWED_OPTIONS,
    ALLOWED_PROVIDERS,
    DEFAULT_OPTIONS,
    DEFAULT_PROVIDERS,
    ProviderError,
    default_providers_path,
    load_providers,
    parse_providers_input,
    resolve_provider,
    save_providers,
)
from nmg_game_dev.providers.__main__ import main as providers_main
from tests.onboard_fakes import (
    APPLE_SILICON,
    FakeRunner,
    all_tools_present,
    make_consumer,
    make_framework,
    small_disk,
)


def _framework_tree(root: Path) -> Path:
    framework = make_framework(root)
    (framework / "docs" / "design-contract.md").write_text("# Design\n", encoding="utf-8")
    return framework


def test_default_providers_path_prefers_project_dir_then_claude_project_dir(
    tmp_path: Path,
) -> None:
    first = tmp_path / "one"
    second = tmp_path / "two"
    cwd = tmp_path / "cwd"
    assert (
        default_providers_path(env={"PROJECT_DIR": str(first), "CLAUDE_PROJECT_DIR": str(second)})
        == first / "nmg-providers.json"
    )
    assert (
        default_providers_path(env={"CLAUDE_PROJECT_DIR": str(second)}, cwd=cwd)
        == second / "nmg-providers.json"
    )
    assert default_providers_path(env={}, cwd=cwd) == cwd / "nmg-providers.json"


def test_missing_files_return_builtin_defaults(tmp_path: Path) -> None:
    config = load_providers(tmp_path)
    assert config.version == 1
    assert config.defaults == DEFAULT_PROVIDERS
    assert config.options == DEFAULT_OPTIONS
    assert config.sources == ()
    assert config.as_json()["allowed"] == {k: list(v) for k, v in ALLOWED_PROVIDERS.items()}
    for role in ("music", "sfx", "speech"):
        assert ALLOWED_PROVIDERS[role] == ("elevenlabs", "none")
        assert DEFAULT_PROVIDERS[role] == "elevenlabs"
    assert "lyria" not in ALLOWED_OPTIONS
    assert "gemini-tts" not in ALLOWED_OPTIONS
    assert "lyria" not in DEFAULT_OPTIONS
    assert "gemini-tts" not in DEFAULT_OPTIONS


def test_layering_merges_project_and_local_overrides(tmp_path: Path) -> None:
    save_providers(
        tmp_path / "nmg-providers.json",
        defaults={"textures": "nano-banana", "music": "none", "speech": "none"},
        options={"nano-banana": {"mode": "antigravity"}},
    )
    (tmp_path / "nmg-providers.local.json").write_text(
        json.dumps(
            {
                "defaults": {"music": "elevenlabs"},
                "options": {
                    "local-mflux": {"model": "z-image-turbo"},
                    "nano-banana": {"mode": "gemini-api"},
                },
            }
        ),
        encoding="utf-8",
    )
    config = load_providers(tmp_path)
    assert config.defaults["textures"] == "nano-banana"
    assert config.defaults["music"] == "elevenlabs"
    assert config.defaults["speech"] == "none"
    assert config.defaults["art_2d"] == "local-mflux"
    assert config.options == {
        "local-mflux": {"model": "z-image-turbo"},
        "nano-banana": {"mode": "gemini-api"},
    }
    assert config.sources == ("nmg-providers.json", "nmg-providers.local.json")


def test_save_providers_writes_sorted_indented_json_with_trailing_newline(tmp_path: Path) -> None:
    path = tmp_path / "nmg-providers.json"
    save_providers(path, defaults={"textures": "procedural", "models_3d": "meshy"})
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    parsed = json.loads(text)
    assert text == json.dumps(parsed, indent=2, sort_keys=True) + "\n"
    assert parsed["version"] == 1
    assert parsed["defaults"]["textures"] == "procedural"
    assert parsed["defaults"]["models_3d"] == "meshy"
    assert parsed["defaults"]["sfx"] == "elevenlabs"


def test_resolve_provider_override_does_not_mutate_files(tmp_path: Path) -> None:
    project_file = tmp_path / "nmg-providers.json"
    local_file = tmp_path / "nmg-providers.local.json"
    save_providers(project_file, defaults={"music": "none"})
    local_file.write_text(
        json.dumps({"options": {"nano-banana": {"mode": "gemini-api"}}}), encoding="utf-8"
    )
    before_project = project_file.read_bytes()
    before_local = local_file.read_bytes()

    resolved = resolve_provider("music", override="elevenlabs", project_root=tmp_path)
    assert resolved.provider == "elevenlabs"
    assert resolved.default == "none"
    assert resolved.overridden is True
    assert resolved.source == "override"
    assert project_file.read_bytes() == before_project
    assert local_file.read_bytes() == before_local


@pytest.mark.parametrize(
    ("filename", "payload", "expected_code"),
    [
        ("nmg-providers.json", "{not json", "providers.config_invalid"),
        ("nmg-providers.local.json", "[]", "providers.config_invalid"),
        (
            "nmg-providers.json",
            json.dumps({"defaults": {"music": "none"}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 2, "defaults": {}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.local.json",
            json.dumps({"version": True, "defaults": {}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "extra": True}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "defaults": {"video": "veo"}}),
            "providers.unknown_role",
        ),
        (
            "nmg-providers.local.json",
            json.dumps({"defaults": {"music": "nano-banana"}}),
            "providers.unknown_provider",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "defaults": {"sfx": "lyria"}}),
            "providers.unknown_provider",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "defaults": {"music": "lyria"}}),
            "providers.unknown_provider",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "defaults": {"speech": "gemini-tts"}}),
            "providers.unknown_provider",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "options": {"meshy": {"tier": "pro"}}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.local.json",
            json.dumps({"options": {"lyria": {"model": "lyria-4"}}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "options": {"gemini-tts": {"voice": "Kore"}}}),
            "providers.config_invalid",
        ),
        (
            "nmg-providers.json",
            json.dumps({"version": 1, "options": {"nano-banana": {"mode": "browser"}}}),
            "providers.config_invalid",
        ),
    ],
)
def test_invalid_configs_raise_structured_errors_without_writing(
    tmp_path: Path, filename: str, payload: str, expected_code: str
) -> None:
    target = tmp_path / filename
    target.write_text(payload, encoding="utf-8")
    before = target.read_bytes()
    with pytest.raises(ProviderError) as caught:
        load_providers(tmp_path)
    assert caught.value.code == expected_code
    assert filename in caught.value.message
    assert caught.value.remediation
    assert target.read_bytes() == before


def test_resolve_rejects_unknown_role_and_disallowed_override(tmp_path: Path) -> None:
    with pytest.raises(ProviderError) as bad_role:
        resolve_provider("video", project_root=tmp_path)
    assert bad_role.value.code == "providers.unknown_role"

    for role, provider in (("sfx", "lyria"), ("music", "lyria"), ("speech", "gemini-tts")):
        with pytest.raises(ProviderError) as bad_provider:
            resolve_provider(role, override=provider, project_root=tmp_path)
        assert bad_provider.value.code == "providers.unknown_provider"
        assert "elevenlabs" in bad_provider.value.remediation
        assert "none" in bad_provider.value.remediation


def test_cli_show_resolve_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    save_providers(tmp_path / "nmg-providers.json", defaults={"music": "none"})
    assert providers_main(["show", "--project", str(tmp_path)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["defaults"]["music"] == "none"

    assert (
        providers_main(
            ["resolve", "--role", "music", "--override", "elevenlabs", "--project", str(tmp_path)]
        )
        == 0
    )
    resolved = json.loads(capsys.readouterr().out)
    assert resolved["provider"] == "elevenlabs"
    assert resolved["overridden"] is True

    assert providers_main(["resolve", "--role", "music", "--override", "nano-banana"]) == 1
    stderr = capsys.readouterr().err
    assert "providers.unknown_provider" in stderr
    assert "Remediation:" in stderr


def test_parse_providers_input_accepts_inline_json_and_file_path(tmp_path: Path) -> None:
    inline = parse_providers_input('{"defaults": {"textures": "nano-banana"}}')
    assert inline["defaults"]["textures"] == "nano-banana"
    assert inline["defaults"]["art_2d"] == "local-mflux"

    file_path = tmp_path / "p.json"
    file_path.write_text('{"version": 1, "defaults": {"models_3d": "meshy"}}', encoding="utf-8")
    from_file = parse_providers_input(str(file_path))
    assert from_file["defaults"]["models_3d"] == "meshy"


def test_onboard_skip_local_models_skips_disk_platform_and_mflux_checks(tmp_path: Path) -> None:
    consumer = make_consumer(tmp_path / "consumer")
    framework = _framework_tree(tmp_path / "framework")
    linux = HostFacts(system="Linux", machine="x86_64")
    results = {
        r.name: r
        for r in run_onboard(
            consumer,
            framework=framework,
            models_dir=None,
            providers='{"defaults": {"textures": "nano-banana", "art_2d": "nano-banana"}}',
            skip_local_models=True,
            env={"BLENDER_EXTENSIONS_DIR": str(tmp_path / "ext")},
            run=FakeRunner(),
            which=all_tools_present,
            host=linux,
            free_bytes=small_disk,
            godot_app=tmp_path / "no-godot",
        )
    }
    assert results["providers_config"].status == "installed"
    assert results["texture_models"].status == "skipped"
    assert results["texture_env"].status == "skipped"
    assert results["texture_env_local"].status == "skipped"
    assert load_providers(consumer).defaults["textures"] == "nano-banana"


def test_onboard_preserves_existing_providers_unless_flag_passed(tmp_path: Path) -> None:
    consumer = make_consumer(tmp_path / "consumer")
    framework = _framework_tree(tmp_path / "framework")
    ext = tmp_path / "ext"
    providers_path = consumer / "nmg-providers.json"
    save_providers(
        providers_path,
        defaults={"textures": "procedural", "models_3d": "meshy", "music": "elevenlabs"},
        options={"nano-banana": {"mode": "antigravity"}},
    )
    before = providers_path.read_bytes()

    for refresh in (False, True):
        results = {
            r.name: r
            for r in run_onboard(
                consumer,
                framework=framework,
                skip_local_models=True,
                refresh=refresh,
                env={"BLENDER_EXTENSIONS_DIR": str(ext)},
                run=FakeRunner(),
                which=all_tools_present,
                host=APPLE_SILICON,
                godot_app=tmp_path / "no-godot",
            )
        }
        assert results["providers_config"].status == "unchanged"
        assert providers_path.read_bytes() == before

    updated = {
        r.name: r
        for r in run_onboard(
            consumer,
            framework=framework,
            providers='{"defaults": {"music": "none"}}',
            skip_local_models=True,
            env={"BLENDER_EXTENSIONS_DIR": str(ext)},
            run=FakeRunner(),
            which=all_tools_present,
            host=APPLE_SILICON,
            godot_app=tmp_path / "no-godot",
        )
    }
    assert updated["providers_config"].status == "refreshed"
    assert load_providers(consumer).defaults["music"] == "none"


def test_onboard_cli_surfaces_invalid_providers_error_before_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    consumer = make_consumer(tmp_path / "consumer")
    framework = _framework_tree(tmp_path / "framework")
    monkeypatch.setenv("PLUGIN_ROOT", str(framework))
    rc = onboard_main(
        [
            "install",
            "--consumer",
            str(consumer),
            "--providers",
            '{"defaults": {"music": "nano-banana"}}',
            "--skip-local-models",
        ]
    )
    assert rc == 1
    stderr = capsys.readouterr().err
    assert "providers.unknown_provider" in stderr
    assert not (consumer / "nmg-providers.json").exists()
