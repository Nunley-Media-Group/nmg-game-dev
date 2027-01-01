"""Unit tests for the on-demand game screenshot (#251 FR4, AC5, AC6)."""

from __future__ import annotations

import stat
import struct
from pathlib import Path

import pytest

from nmg_game_dev.godot.__main__ import main as godot_main
from nmg_game_dev.godot.runner import CommandResult, SubprocessGodotRunner
from nmg_game_dev.godot.shot import (
    NO_IMAGE_TAIL,
    SHOT_GRACE_S,
    VisualShotSpec,
    extract_exit_warnings,
    load_visual_manifest,
    png_size,
    shot_args,
    shot_output_path,
    take_shot,
    validate_shot_names,
    verify_visuals,
)
from nmg_game_dev.pipeline.errors import PipelineError
from tests.godot_fakes import FakeGodotRunner


def _png(width: int, height: int) -> bytes:
    """A PNG header with an IHDR chunk; only the first 24 bytes are read."""
    ihdr = struct.pack(">II", width, height) + bytes([8, 6, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


def _writes_png(width: int, height: int) -> FakeGodotRunner:
    """A fake windowed Godot that writes a PNG to the path named by --nmg-shot."""

    def run(args: list[str], project: Path) -> CommandResult:
        target = next(arg for arg in args if arg.startswith("--nmg-shot=")).removeprefix(
            "--nmg-shot="
        )
        Path(target).write_bytes(_png(width, height))
        return CommandResult(0)

    return FakeGodotRunner({"--": run})


def test_shot_args_pass_options_then_the_shot_flags(tmp_path: Path) -> None:
    target = tmp_path / "forest.png"
    assert shot_args(target, 3, ["--at=Forest", "--hour=18"]) == [
        "--",
        "--at=Forest",
        "--hour=18",
        "--nmg-test-saves",
        f"--nmg-shot={target}",
        "--nmg-shot-after=3",
    ]


def test_a_saved_png_is_reported_with_its_size(tmp_path: Path) -> None:
    target = tmp_path / "build" / "shots" / "forest.png"
    runner = _writes_png(1280, 720)
    result = take_shot(tmp_path, target, 3, ["--at=Forest", "--hour=18"], runner=runner)
    assert result == {
        "path": str(target.absolute()),
        "width": 1280,
        "height": 720,
        "exit_warnings": [],
    }
    assert runner.calls[0] == shot_args(target.absolute(), 3, ["--at=Forest", "--hour=18"])
    assert runner.timeouts == [3 + SHOT_GRACE_S]
    assert runner.projects == [tmp_path]


def test_a_relative_path_becomes_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = take_shot(tmp_path, Path("shots/a.png"), 0, [], runner=_writes_png(4, 2))
    assert result["path"] == str((tmp_path / "shots" / "a.png").absolute())


def test_a_stale_file_is_removed_before_the_run(tmp_path: Path) -> None:
    target = tmp_path / "old.png"
    target.write_bytes(_png(1, 1))
    seen: dict[str, bool] = {}

    def run(args: list[str], project: Path) -> CommandResult:
        seen["existed"] = target.exists()
        target.write_bytes(_png(2, 3))
        return CommandResult(0)

    result = take_shot(tmp_path, target, 1, [], runner=FakeGodotRunner({"--": run}))
    assert seen == {"existed": False}
    assert (result["width"], result["height"]) == (2, 3)


def test_no_png_is_shot_no_image_with_the_last_output_lines(tmp_path: Path) -> None:
    output = "".join(f"out-{index:02d}\n" for index in range(30))
    runner = FakeGodotRunner({"--": CommandResult(1, stdout=output)})
    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, tmp_path / "a.png", 3, [], runner=runner)
    error = caught.value
    assert error.code == "shot.no_image"
    assert error.stage == "shot"
    assert "Godot exited 1" in error.message
    assert "out-29" in error.message
    assert "out-09" not in error.message
    assert sum(1 for line in error.message.splitlines() if line.startswith("out-")) == (
        NO_IMAGE_TAIL
    )
    assert "NmgLaunch" in error.remediation


def test_a_non_png_file_is_shot_no_image(tmp_path: Path) -> None:
    target = tmp_path / "a.png"

    def run(args: list[str], project: Path) -> CommandResult:
        target.write_bytes(b"not a png at all, just text")
        return CommandResult(0)

    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, target, 3, [], runner=FakeGodotRunner({"--": run}))
    assert caught.value.code == "shot.no_image"


def test_a_negative_after_is_shot_invalid_after(tmp_path: Path) -> None:
    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, tmp_path / "a.png", -1, [], runner=FakeGodotRunner())
    assert caught.value.code == "shot.invalid_after"


def test_a_folder_path_is_shot_invalid_path_and_godot_never_runs(tmp_path: Path) -> None:
    folder = tmp_path / "shots"
    folder.mkdir()
    runner = FakeGodotRunner()
    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, folder, 3, [], runner=runner)
    assert caught.value.code == "shot.invalid_path"
    assert str(folder) in caught.value.message
    assert runner.calls == []


def test_a_missing_godot_is_godot_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _missing(env: object = None, *args: object, **kwargs: object) -> Path:
        raise PipelineError(
            code="godot.not_found",
            message="Godot was not found.",
            remediation="Install Godot 4.",
            stage="godot",
        )

    monkeypatch.setattr("nmg_game_dev.godot.shot.resolve_godot", _missing)
    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, tmp_path / "a.png", 3, [], env={})
    assert caught.value.code == "godot.not_found"


def test_png_size_reads_the_ihdr_dimensions(tmp_path: Path) -> None:
    target = tmp_path / "a.png"
    target.write_bytes(_png(640, 360))
    assert png_size(target) == (640, 360)
    assert png_size(tmp_path / "absent.png") is None


def test_the_windowed_runner_argv_omits_headless(tmp_path: Path) -> None:
    binary = tmp_path / "godot"
    binary.write_text("#!/bin/sh\n")
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    windowed = SubprocessGodotRunner(binary, headless=False).argv(
        ["--", "--nmg-shot=x"], project=tmp_path
    )
    assert "--headless" not in windowed
    assert windowed[1:5] == ["--audio-driver", "Dummy", "--path", str(tmp_path)]
    headless = SubprocessGodotRunner(binary).argv(["--import"], project=tmp_path)
    assert headless[1] == "--headless"


def test_exit_warnings_reports_leak_lines_from_stdout_and_stderr_without_failing(
    tmp_path: Path,
) -> None:
    target = tmp_path / "shot.png"

    def run(args: list[str], project: Path) -> CommandResult:
        target.write_bytes(_png(320, 180))
        return CommandResult(
            0,
            stdout=(
                "Godot Engine v4\n"
                "WARNING: 3 ObjectDB instances were leaked at exit.\n"
                "Some harmless line\n"
            ),
            stderr="ERROR: 2 resources still in use at exit.\n",
        )

    result = take_shot(tmp_path, target, 1, [], runner=FakeGodotRunner({"--": run}))
    assert result == {
        "path": str(target.absolute()),
        "width": 320,
        "height": 180,
        "exit_warnings": [
            "WARNING: 3 ObjectDB instances were leaked at exit.",
            "ERROR: 2 resources still in use at exit.",
        ],
    }
    assert extract_exit_warnings("all clean\n", "") == []


def test_shot_args_and_output_path_with_on_names(tmp_path: Path) -> None:
    target = tmp_path / "ride.png"
    assert shot_args(target, 20, ["--at=Track"], on=["rider_thrown", "impact_word"]) == [
        "--",
        "--at=Track",
        "--nmg-test-saves",
        f"--nmg-shot={target}",
        "--nmg-shot-after=20",
        "--nmg-shot-on=rider_thrown,impact_word",
    ]
    assert shot_output_path(target, "rider_thrown", 1) == target
    assert shot_output_path(target, "rider_thrown", 2) == tmp_path / "ride-rider_thrown.png"
    assert validate_shot_names(["a", "b", "a"]) == ["a", "b"]


def test_take_shot_single_event_name_returns_flat_result(tmp_path: Path) -> None:
    target = tmp_path / "ride.png"
    runner = _writes_png(800, 600)
    result = take_shot(tmp_path, target, 20, ["--at=Track"], on=["rider_thrown"], runner=runner)
    assert result == {
        "path": str(target.absolute()),
        "width": 800,
        "height": 600,
        "exit_warnings": [],
    }
    assert "--nmg-shot-on=rider_thrown" in runner.calls[0]
    assert "--nmg-shot-after=20" in runner.calls[0]
    assert runner.timeouts == [20 + SHOT_GRACE_S]


def test_take_shot_multiple_event_names_returns_shots_list(tmp_path: Path) -> None:
    base = tmp_path / "ride.png"
    first = tmp_path / "ride-rider_thrown.png"
    second = tmp_path / "ride-impact_word.png"
    first.write_bytes(_png(1, 1))
    second.write_bytes(_png(1, 1))
    stale_removed: dict[str, bool] = {}

    def run(args: list[str], project: Path) -> CommandResult:
        stale_removed["first"] = not first.exists()
        stale_removed["second"] = not second.exists()
        first.write_bytes(_png(640, 360))
        second.write_bytes(_png(640, 360))
        return CommandResult(0, stderr="WARNING: 1 ObjectDB instances were leaked at exit.\n")

    result = take_shot(
        tmp_path,
        base,
        20,
        [],
        on=["rider_thrown", "impact_word"],
        runner=FakeGodotRunner({"--": run}),
    )
    assert stale_removed == {"first": True, "second": True}
    assert result == {
        "shots": [
            {"name": "rider_thrown", "path": str(first.absolute()), "width": 640, "height": 360},
            {"name": "impact_word", "path": str(second.absolute()), "width": 640, "height": 360},
        ],
        "exit_warnings": ["WARNING: 1 ObjectDB instances were leaked at exit."],
    }


def test_take_shot_missing_event_shot_raises_shot_not_requested(tmp_path: Path) -> None:
    base = tmp_path / "ride.png"
    first = tmp_path / "ride-first.png"

    def run(args: list[str], project: Path) -> CommandResult:
        first.write_bytes(_png(32, 32))
        return CommandResult(1, stdout="NmgLaunch: timed out waiting for shots: second\n")

    with pytest.raises(PipelineError) as caught:
        take_shot(
            tmp_path,
            base,
            10,
            [],
            on=["first", "second"],
            runner=FakeGodotRunner({"--": run}),
        )
    error = caught.value
    assert error.code == "shot.not_requested"
    assert "second" in error.message
    assert "timed out waiting for shots: second" in error.message
    assert 'NmgLaunch.request_shot("second")' in error.remediation
    assert "after" in error.remediation


@pytest.mark.parametrize(
    "bad_on",
    [[""], ["bad name"], ["bad/name"], ["bad.name"], ["any", "other"]],
)
def test_take_shot_invalid_on_fails_before_launch(tmp_path: Path, bad_on: list[str]) -> None:
    runner = FakeGodotRunner()
    with pytest.raises(PipelineError) as caught:
        take_shot(tmp_path, tmp_path / "ride.png", 5, [], on=bad_on, runner=runner)
    assert caught.value.code == "shot.invalid_on"
    assert runner.calls == []


def test_verify_visuals_runs_cutscene_and_hero_shots_via_injected_runner(tmp_path: Path) -> None:
    call_index = 0

    def run(args: list[str], project: Path) -> CommandResult:
        nonlocal call_index
        call_index += 1
        target = next(arg for arg in args if arg.startswith("--nmg-shot=")).removeprefix(
            "--nmg-shot="
        )
        Path(target).write_bytes(_png(640, 360))
        stderr = f"WARNING: ObjectDB instances leaked at exit ({call_index})\n"
        return CommandResult(0, stderr=stderr)

    runner = FakeGodotRunner({"--": run})
    specs = [
        VisualShotSpec(
            name="cam_garage_settled",
            path=tmp_path / "garage.png",
            after=15.0,
            options=("--scene=cutscene_garage", "--verify-cam=cam_garage_settled"),
            on=("cam_garage_settled",),
        ),
        VisualShotSpec(
            name="hero_lowboy_asphalt",
            path=tmp_path / "lowboy.png",
            after=5.0,
            options=("--at=MainStreet", "--hero=Lowboy"),
        ),
    ]
    report = verify_visuals(tmp_path, specs, runner=runner)
    assert report["ok"] is True
    assert len(report["exit_warnings"]) == 2
    assert "leaked at exit (1)" in report["exit_warnings"][0]
    assert "leaked at exit (2)" in report["exit_warnings"][1]
    assert [row["name"] for row in report["shots"]] == [
        "cam_garage_settled",
        "hero_lowboy_asphalt",
    ]
    assert "--nmg-shot-on=cam_garage_settled" in runner.calls[0]
    assert not any(arg.startswith("--nmg-shot-on=") for arg in runner.calls[1])


def test_verify_visuals_rejects_empty_duplicate_and_invalid_specs(tmp_path: Path) -> None:
    with pytest.raises(PipelineError) as empty_err:
        verify_visuals(tmp_path, [], runner=FakeGodotRunner())
    assert empty_err.value.code == "shot.invalid_spec"

    dup = [
        VisualShotSpec(name="same", path=tmp_path / "a.png"),
        VisualShotSpec(name="same", path=tmp_path / "b.png"),
    ]
    with pytest.raises(PipelineError) as dup_err:
        verify_visuals(tmp_path, dup, runner=FakeGodotRunner())
    assert dup_err.value.code == "shot.invalid_spec"

    bad = [VisualShotSpec(name="bad name", path=tmp_path / "a.png")]
    with pytest.raises(PipelineError) as bad_err:
        verify_visuals(tmp_path, bad, runner=FakeGodotRunner())
    assert bad_err.value.code == "shot.invalid_spec"


def test_verify_visuals_manifest_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    project = tmp_path / "game" / "project.godot"
    project.parent.mkdir(parents=True)
    project.write_text("config_version=5\n", encoding="utf-8")
    manifest = tmp_path / "shots.json"
    manifest.write_text(
        json.dumps(
            {
                "shots": [
                    {
                        "name": "cam_intro",
                        "path": "out/cam_intro.png",
                        "after": 10,
                        "on": ["cam_intro"],
                        "options": ["--verify-cam=cam_intro"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    specs = load_visual_manifest(manifest)
    assert specs[0].path == tmp_path / "out" / "cam_intro.png"

    code = godot_main(
        ["verify-visuals", str(manifest), "--project", str(project)],
        runner=_writes_png(800, 600),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["shots"][0]["width"] == 800
    assert payload["exit_warnings"] == []

    bad_manifest = tmp_path / "bad.json"
    bad_manifest.write_text("not json", encoding="utf-8")
    with pytest.raises(PipelineError) as err:
        load_visual_manifest(bad_manifest)
    assert err.value.code == "shot.invalid_spec"

    empty_manifest = tmp_path / "empty.json"
    empty_manifest.write_text("[]", encoding="utf-8")
    with pytest.raises(PipelineError) as err2:
        load_visual_manifest(empty_manifest)
    assert err2.value.code == "shot.invalid_spec"


@pytest.mark.parametrize(
    "entry",
    [
        "not-an-object",
        {"name": "bad name", "path": "a.png"},
        {"name": "valid", "path": ""},
        {"name": "valid", "path": "a.png", "after": "soon"},
        {"name": "valid", "path": "a.png", "after": True},
        {"name": "valid", "path": "a.png", "after": -1},
        {"name": "valid", "path": "a.png", "after": float("nan")},
        {"name": "valid", "path": "a.png", "options": "--single-string"},
        {"name": "valid", "path": "a.png", "on": "single-shot"},
    ],
)
def test_load_visual_manifest_rejects_invalid_entries(tmp_path: Path, entry: object) -> None:
    import json

    manifest = tmp_path / "invalid.json"
    manifest.write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(PipelineError) as caught:
        load_visual_manifest(manifest)
    assert caught.value.code == "shot.invalid_spec"
