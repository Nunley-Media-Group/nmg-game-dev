"""Unit tests for the ``python -m nmg_game_dev.finalize`` CLI (AC3, #69).

The CLI runs through the real job layer.  An in-process launcher runs the job body with the fake
step runner and a fake Godot runner, so no Blender or Godot process is started.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from io import StringIO
from pathlib import Path

import pytest

from nmg_game_dev.finalize import FinalizeService, build_request, default_budgets_path
from nmg_game_dev.finalize.__main__ import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_PREREQUISITE,
    build_parser,
    main,
)
from nmg_game_dev.pipeline import FinalizeClients, FinalizeRequest, PipelineError, jobs
from tests.finalize_fakes import (
    BatchRouter,
    Failure,
    FakeBlenderSession,
    FakeStepRunner,
    FinalizeGodot,
    batch_launcher,
)
from tests.finalize_records_support import asset_request, up_to_date_asset


def _dead_pid() -> int:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def _inproc_service(
    cache_root: Path,
    make_runner: Callable[[FinalizeRequest], object],
    clients: FinalizeClients | None = None,
) -> FinalizeService:
    def launch(job_dir: Path) -> int:
        request = FinalizeRequest.model_validate_json((job_dir / "request.json").read_text())
        jobs.run_job(
            job_dir,
            clients=clients
            or FinalizeClients(
                blender=FakeBlenderSession(), godot=FinalizeGodot(request.export_root.parent)
            ),
            runner=make_runner(request),  # type: ignore[arg-type]
        )
        return _dead_pid()

    return FinalizeService(cache_root, launcher=launch)


def _argv(tmp_path: Path, *extra: str, command: str = "all") -> list[str]:
    blend = tmp_path / "crate.blend"
    blend.write_bytes(b"authored")
    return [
        command,
        "--collection",
        "Crate",
        "--category",
        "Props",
        "--class",
        "standard_prop",
        "--export-root",
        str(tmp_path / "export"),
        "--blend",
        str(blend),
        *extra,
    ]


class _Streams:
    def __init__(self) -> None:
        self.out = StringIO()
        self.err = StringIO()


@pytest.fixture()
def streams() -> _Streams:
    return _Streams()


def _run(argv: list[str], service: FinalizeService, streams: _Streams) -> int:
    return main(argv, service=service, stdout=streams.out, stderr=streams.err)


def test_all_runs_every_step_and_prints_the_resource_paths(
    tmp_path: Path, streams: _Streams
) -> None:
    service = _inproc_service(
        tmp_path / "cache",
        lambda request: FakeStepRunner(request),
    )
    code = _run(_argv(tmp_path), service, streams)

    assert code == EXIT_OK
    out = streams.out.getvalue()
    assert "validate:" in out
    assert "import_godot:" in out
    assert "Desktop: res://export/Props/Crate/Desktop/Crate.glb" in out
    assert "Mobile: res://export/Props/Crate/Mobile/Crate.glb" in out


def test_json_flag_prints_the_result_as_json(tmp_path: Path, streams: _Streams) -> None:
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    code = _run(_argv(tmp_path, "--json"), service, streams)

    assert code == EXIT_OK
    result = json.loads(streams.out.getvalue())
    assert result["desktop_resource_path"] == "res://export/Props/Crate/Desktop/Crate.glb"
    assert result["mobile_resource_path"] == "res://export/Props/Crate/Mobile/Crate.glb"
    assert [step["step"] for step in result["steps"]][-1] == "import_anims"


def test_a_single_step_runs_its_prerequisites_only(tmp_path: Path, streams: _Streams) -> None:
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    code = _run(_argv(tmp_path, command="variants"), service, streams)

    assert code == EXIT_OK
    out = streams.out.getvalue()
    assert "variants:" in out
    assert "import_godot" not in out


def test_failed_step_exits_one_with_error_and_remediation(
    tmp_path: Path, streams: _Streams
) -> None:
    service = _inproc_service(
        tmp_path / "cache",
        lambda request: FakeStepRunner(
            request,
            failures={"bake": ("texture.bake_failed", "Alpha is linked.", "Set Alpha to 1.")},
        ),
    )
    code = _run(_argv(tmp_path), service, streams)

    assert code == EXIT_FAILED
    err = streams.err.getvalue()
    assert "ERROR [bake.texture.bake_failed] Alpha is linked." in err
    assert "Remediation: Set Alpha to 1." in err


def test_missing_blender_exits_two_as_a_prerequisite(tmp_path: Path, streams: _Streams) -> None:
    class _NoBlender:
        def run_step(self, step: str, **_: object) -> dict[str, object]:
            raise PipelineError(
                code="finalize.blender_not_found",
                message="Blender was not found.",
                remediation="Set BLENDER_APP.",
                stage="finalize",
            )

        def hash(self, **_: object) -> str:
            return "h"

    service = _inproc_service(tmp_path / "cache", lambda request: _NoBlender())
    code = _run(_argv(tmp_path), service, streams)

    assert code == EXIT_PREREQUISITE
    assert "finalize.blender_not_found" in streams.err.getvalue()


def test_invalid_class_is_refused_before_any_step(tmp_path: Path, streams: _Streams) -> None:
    argv = _argv(tmp_path)
    argv[argv.index("standard_prop")] = "not_a_class"
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    code = _run(argv, service, streams)

    assert code == EXIT_FAILED
    assert "finalize.invalid_request" in streams.err.getvalue()


def test_project_budget_file_is_used_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "nmg-budgets.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert default_budgets_path() == tmp_path / "nmg-budgets.json"

    request = build_request(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "export",
    )
    assert request.budgets_path == tmp_path / "nmg-budgets.json"


def test_no_budget_file_means_contract_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "empty"))
    assert default_budgets_path() is None
    request = build_request(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "export",
    )
    assert request.budgets_path is None


def test_explicit_budgets_flag_wins_over_the_project_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "nmg-budgets.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    explicit = tmp_path / "custom.json"
    request = build_request(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        export_root=tmp_path / "export",
        budgets_path=explicit,
    )
    assert request.budgets_path == explicit


def _collections_argv(tmp_path: Path, *names: str, extra: tuple[str, ...] = ()) -> list[str]:
    argv = ["all"]
    for name in names:
        argv += ["--collection", name]
    return [
        *argv,
        "--category",
        "Props",
        "--class",
        "standard_prop",
        "--export-root",
        str(tmp_path / "export"),
        *extra,
    ]


def _batch_file(tmp_path: Path, *names: str) -> Path:
    entries = [
        {
            "collection": name,
            "category": "Props",
            "asset_class": "standard_prop",
            "export_root": str(tmp_path / "export"),
        }
        for name in names
    ]
    path = tmp_path / "batch.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def _batch_service(
    cache: Path, *, failures: dict[str, dict[str, Failure]] | None = None
) -> tuple[FinalizeService, list[BatchRouter]]:
    routers: list[BatchRouter] = []

    def make_router(requests: dict[str, FinalizeRequest]) -> BatchRouter:
        router = BatchRouter(requests, failures=failures)
        routers.append(router)
        return router

    return FinalizeService(cache, launcher=batch_launcher(make_router)), routers


def test_repeated_collections_run_in_order_and_exit_after_the_last(
    tmp_path: Path, streams: _Streams
) -> None:
    service, routers = _batch_service(tmp_path / "cache")
    code = _run(_collections_argv(tmp_path, "Alpha", "Beta", "Gamma"), service, streams)

    assert code == EXIT_OK
    assert routers[0].order == ["Alpha", "Beta", "Gamma"]
    assert streams.out.getvalue().splitlines()[-1].startswith("Batch: 3 succeeded")
    assert "Gamma: succeeded" in streams.out.getvalue()


def test_a_batch_file_runs_its_entries_in_order(tmp_path: Path, streams: _Streams) -> None:
    service, routers = _batch_service(tmp_path / "cache")
    argv = ["all", "--batch", str(_batch_file(tmp_path, "Alpha", "Beta", "Gamma"))]
    code = _run(argv, service, streams)

    assert code == EXIT_OK
    assert routers[0].order == ["Alpha", "Beta", "Gamma"]


def test_batch_json_names_each_failed_item_and_exits_one(tmp_path: Path, streams: _Streams) -> None:
    failures = {"Beta": {"bake": ("texture.bake_failed", "Alpha is linked.", "Set it to 1.")}}
    service, _ = _batch_service(tmp_path / "cache", failures=failures)
    code = _run(
        _collections_argv(tmp_path, "Alpha", "Beta", "Gamma", extra=("--json",)), service, streams
    )

    assert code == EXIT_FAILED
    batch = json.loads(streams.out.getvalue())["batch"]
    assert (batch["succeeded"], batch["failed"], batch["skipped"]) == (2, 1, 0)
    beta = batch["items"][1]
    assert beta["collection"] == "Beta"
    assert beta["state"] == "failed"
    assert beta["error"]["code"] == "bake.texture.bake_failed"
    assert beta["error"]["stage"] == "bake"


def test_a_failed_item_prints_its_code_and_step_in_the_summary(
    tmp_path: Path, streams: _Streams
) -> None:
    failures = {"Beta": {"bake": ("texture.bake_failed", "Alpha is linked.", "Set it to 1.")}}
    service, _ = _batch_service(tmp_path / "cache", failures=failures)
    code = _run(_collections_argv(tmp_path, "Alpha", "Beta"), service, streams)

    assert code == EXIT_FAILED
    out = streams.out.getvalue()
    assert "Beta: failed" in out
    assert "[bake.texture.bake_failed] Alpha is linked. (bake)" in out
    assert "Batch: 1 succeeded, 1 failed, 0 skipped" in out


def test_fail_fast_reports_the_rest_of_the_batch_as_skipped(
    tmp_path: Path, streams: _Streams
) -> None:
    failures = {"Alpha": {"validate": ("contract.bad", "no", "fix")}}
    service, routers = _batch_service(tmp_path / "cache", failures=failures)
    code = _run(
        _collections_argv(tmp_path, "Alpha", "Beta", "Gamma", extra=("--fail-fast", "--json")),
        service,
        streams,
    )

    assert code == EXIT_FAILED
    batch = json.loads(streams.out.getvalue())["batch"]
    assert [item["state"] for item in batch["items"]] == ["failed", "skipped", "skipped"]
    assert routers[0].order == ["Alpha"]


def test_a_batch_file_that_is_not_json_is_invalid_batch(tmp_path: Path, streams: _Streams) -> None:
    path = tmp_path / "batch.json"
    path.write_text("[{", encoding="utf-8")
    service, _ = _batch_service(tmp_path / "cache")
    code = _run(["all", "--batch", str(path)], service, streams)

    assert code == EXIT_FAILED
    assert "ERROR [finalize.invalid_batch]" in streams.err.getvalue()
    assert not (tmp_path / "cache" / "jobs").exists()


def test_invalid_batch_entries_name_each_zero_based_index(
    tmp_path: Path, streams: _Streams
) -> None:
    entries = [
        {
            "collection": "Alpha",
            "category": "Props",
            "asset_class": "standard_prop",
            "export_root": str(tmp_path / "export"),
        },
        {
            "collection": "bad name",
            "category": "Props",
            "asset_class": "standard_prop",
            "export_root": str(tmp_path / "export"),
        },
        {
            "collection": "Beta",
            "category": "Props",
            "asset_class": "standard_prop",
            "export_root": str(tmp_path / "export"),
        },
        {
            "collection": "Gamma",
            "category": "Props",
            "asset_class": "not_a_class",
            "export_root": str(tmp_path / "export"),
        },
    ]
    path = tmp_path / "batch.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    service, _ = _batch_service(tmp_path / "cache")
    code = _run(["all", "--batch", str(path)], service, streams)

    assert code == EXIT_FAILED
    err = streams.err.getvalue()
    assert "index 1:" in err
    assert "index 3:" in err
    assert "index 0" not in err and "index 2" not in err
    assert not (tmp_path / "cache" / "jobs").exists()


def test_a_single_collection_passes_the_wait_flags_to_the_job(
    tmp_path: Path, streams: _Streams
) -> None:
    cache = tmp_path / "cache"
    service = _inproc_service(cache, lambda request: FakeStepRunner(request))
    argv = [
        "all",
        "--collection",
        "Crate",
        "--category",
        "Props",
        "--class",
        "standard_prop",
        "--export-root",
        str(tmp_path / "export"),
        "--wait",
        "--wait-limit",
        "5",
    ]
    code = _run(argv, service, streams)

    assert code == EXIT_OK
    (job_dir,) = [path for path in (cache / "jobs").iterdir() if path.is_dir()]
    job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    request = json.loads((job_dir / "request.json").read_text(encoding="utf-8"))
    assert job["wait_for_lock"] is True
    assert job["lock_wait_s"] == 5
    assert "pie_mode" not in request
    assert "pie_wait_seconds" not in request


@pytest.mark.parametrize("flag", ["--pie", "--pie-wait-limit"])
def test_the_removed_play_in_editor_flags_are_usage_errors(
    tmp_path: Path, streams: _Streams, flag: str
) -> None:
    with pytest.raises(SystemExit) as info:
        main(
            _argv(tmp_path, flag, "1"),
            service=_batch_service(tmp_path / "cache")[0],
            stdout=streams.out,
            stderr=streams.err,
        )
    assert info.value.code == 2


def test_wait_limit_without_wait_is_a_usage_error(tmp_path: Path, streams: _Streams) -> None:
    with pytest.raises(SystemExit) as info:
        main(
            _collections_argv(tmp_path, "Crate", extra=("--wait-limit", "5")),
            service=_batch_service(tmp_path / "cache")[0],
            stdout=streams.out,
            stderr=streams.err,
        )
    assert info.value.code == 2


def test_compatible_with_on_several_collections_is_a_usage_error(
    tmp_path: Path, streams: _Streams
) -> None:
    argv = _collections_argv(tmp_path, "Alpha", "Beta", extra=("--compatible-with", "Props/Gamma"))
    with pytest.raises(SystemExit) as info:
        main(
            argv,
            service=_batch_service(tmp_path / "cache")[0],
            stdout=streams.out,
            stderr=streams.err,
        )
    assert info.value.code == 2


def test_the_export_root_defaults_to_the_project_game_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    args = build_parser().parse_args(
        ["all", "--collection", "Alpha", "--category", "Props", "--class", "standard_prop"]
    )
    assert args.export_root is None

    request = build_request(
        collection="Alpha",
        category="Props",
        asset_class="standard_prop",
        export_root=args.export_root,
    )
    assert request.export_root == tmp_path / "game" / "assets"


def test_a_collection_without_export_root_lands_in_the_project_game_assets(
    tmp_path: Path, streams: _Streams, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    argv = _argv(tmp_path)
    index = argv.index("--export-root")
    del argv[index : index + 2]

    code = _run(argv, service, streams)

    assert code == EXIT_OK, streams.err.getvalue()
    assert "Desktop: res://assets/Props/Crate/Desktop/Crate.glb" in streams.out.getvalue()
    assert (tmp_path / "game" / "assets" / "Props" / "Crate" / "Desktop" / "Crate.glb").is_file()


def test_export_anims_runs_its_prerequisites_and_no_later_step(
    tmp_path: Path, streams: _Streams
) -> None:
    # AC9 and FR9: the CLI accepts export_anims, which runs validate, bake, variants, then itself.
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    code = _run(_argv(tmp_path, command="export_anims"), service, streams)

    assert code == EXIT_OK
    out = streams.out.getvalue()
    assert "export_anims:" in out
    assert "reimport" not in out
    assert "import_anims" not in out


def test_import_anims_is_a_command_and_runs_the_whole_chain(
    tmp_path: Path, streams: _Streams
) -> None:
    # FR9: import_anims is accepted, and it depends on every earlier step.
    service = _inproc_service(tmp_path / "cache", lambda request: FakeStepRunner(request))
    code = _run(_argv(tmp_path, command="import_anims"), service, streams)

    assert code == EXIT_OK
    assert "import_anims:" in streams.out.getvalue()
    assert "import_godot:" in streams.out.getvalue()


def test_compatible_with_repeats_into_the_request(tmp_path: Path) -> None:
    # FR12: --compatible-with may repeat, and each value lands in the request.
    args = build_parser().parse_args(
        [
            "import_anims",
            "--collection",
            "Hero",
            "--category",
            "Characters",
            "--class",
            "character",
            "--export-root",
            str(tmp_path),
            "--compatible-with",
            "Characters/Guard",
            "--compatible-with",
            "Characters/Villager",
        ]
    )
    assert args.compatible_with == ["Characters/Guard", "Characters/Villager"]

    request = build_request(
        collection="Hero",
        category="Characters",
        asset_class="character",
        export_root=tmp_path,
        compatible_with=args.compatible_with,
    )
    assert request.compatible_with == ("Characters/Guard", "Characters/Villager")


# The check subcommand and the batch skip flag (#247 AC5, FR4, AC11).


def _check_argv(export_root: Path, *extra: str) -> list[str]:
    return [
        "check",
        "--category",
        "Props",
        "--collection",
        "Crate",
        "--export-root",
        str(export_root),
        *extra,
    ]


def test_check_prints_up_to_date_and_exits_zero(tmp_path: Path) -> None:
    request = up_to_date_asset(tmp_path)
    out, err = StringIO(), StringIO()
    code = main(_check_argv(request.export_root), stdout=out, stderr=err)
    assert code == EXIT_OK
    assert out.getvalue() == "Props/Crate: up to date\n"


def test_check_prints_the_reason_and_exits_one_when_not_up_to_date(tmp_path: Path) -> None:
    request = asset_request(tmp_path)
    out = StringIO()
    code = main(_check_argv(request.export_root), stdout=out, stderr=StringIO())
    assert code == EXIT_FAILED
    assert out.getvalue() == "Props/Crate: not up to date (no_record)\n"


def test_check_json_holds_the_result_and_the_record(tmp_path: Path) -> None:
    request = up_to_date_asset(tmp_path)
    out = StringIO()
    code = main(_check_argv(request.export_root, "--json"), stdout=out, stderr=StringIO())
    payload = json.loads(out.getvalue())
    assert code == EXIT_OK
    assert payload["up_to_date"] is True
    assert payload["reason"] == "up_to_date"
    assert payload["record"]["collection"] == "Crate"
    assert (payload["category"], payload["collection"]) == ("Props", "Crate")


def test_check_json_for_a_missing_record_has_a_null_record_and_exits_one(tmp_path: Path) -> None:
    request = asset_request(tmp_path)
    out = StringIO()
    code = main(_check_argv(request.export_root, "--json"), stdout=out, stderr=StringIO())
    payload = json.loads(out.getvalue())
    assert code == EXIT_FAILED
    assert (payload["up_to_date"], payload["reason"], payload["record"]) == (
        False,
        "no_record",
        None,
    )


@pytest.mark.parametrize("category, collection", [("props", "Crate"), ("Props", "Crate Two")])
def test_check_refuses_a_name_that_is_not_pascal_case_with_exit_two(
    tmp_path: Path, category: str, collection: str
) -> None:
    err = StringIO()
    argv = ["check", "--category", category, "--collection", collection]
    code = main(argv, stdout=StringIO(), stderr=err)
    assert code == EXIT_PREREQUISITE
    assert "ERROR [finalize.invalid_request]" in err.getvalue()


def test_check_defaults_the_export_root_to_the_project_game_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    up_to_date_asset(tmp_path)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    out = StringIO()
    code = main(
        ["check", "--category", "Props", "--collection", "Crate"], stdout=out, stderr=StringIO()
    )
    assert code == EXIT_OK
    assert out.getvalue() == "Props/Crate: up to date\n"


def test_skip_up_to_date_with_one_collection_is_refused(tmp_path: Path) -> None:
    err = StringIO()
    argv = [
        "all",
        "--collection",
        "Crate",
        "--category",
        "Props",
        "--class",
        "standard_prop",
        "--export-root",
        str(tmp_path / "game" / "assets"),
        "--skip-up-to-date",
    ]
    code = main(argv, stdout=StringIO(), stderr=err)
    assert code == EXIT_FAILED
    assert "ERROR [finalize.invalid_request]" in err.getvalue()


def test_skip_up_to_date_parses_for_a_batch() -> None:
    args = build_parser().parse_args(
        ["all", "--collection", "Crate", "--collection", "Barrel", "--skip-up-to-date"]
    )
    assert args.skip_up_to_date is True
    assert build_parser().parse_args(["all", "--collection", "Crate"]).skip_up_to_date is False


def test_rename_only_flag_parses_and_propagates_to_request(tmp_path: Path) -> None:
    args = build_parser().parse_args(["bake", "--collection", "Crate", "--rename-only"])
    assert args.rename_only is True
    assert build_parser().parse_args(["bake", "--collection", "Crate"]).rename_only is False

    cache_root = tmp_path / "cache"
    service = _inproc_service(cache_root, FakeStepRunner)
    streams = _Streams()
    code = _run(_argv(tmp_path, "--rename-only", command="bake"), service, streams)
    assert code == EXIT_OK
    req_files = list((cache_root / "jobs").rglob("request.json"))
    assert len(req_files) == 1
    payload = json.loads(req_files[0].read_text(encoding="utf-8"))
    assert payload["rename_only"] is True
    assert (
        build_request(
            collection="Crate",
            category="Props",
            asset_class="standard_prop",
            export_root=tmp_path / "export",
            rename_only=True,
        ).rename_only
        is True
    )


def test_collision_flag_forwards_override_and_rejects_invalid_value(tmp_path: Path) -> None:
    assert (
        build_parser()
        .parse_args(["import_godot", "--collection", "Lowboy", "--collision", "none"])
        .collision
        == "none"
    )
    captured: list[FinalizeRequest] = []
    blend = tmp_path / "Lowboy.blend"
    blend.write_bytes(b"authored")

    def _capture(request: FinalizeRequest) -> FakeStepRunner:
        captured.append(request)
        return FakeStepRunner(request)

    service = _inproc_service(tmp_path / "cache", _capture)
    assert (
        main(
            [
                "import_godot",
                "--collection",
                "Lowboy",
                "--category",
                "Vehicles",
                "--class",
                "hero_prop",
                "--blend",
                str(blend),
                "--export-root",
                str(tmp_path / "game" / "assets"),
                "--collision",
                "none",
            ],
            service=service,
            stdout=StringIO(),
            stderr=StringIO(),
        )
        == EXIT_OK
    )
    assert captured[0].collision == "none"

    err = StringIO()
    out = StringIO()
    code = main(
        [
            "import_godot",
            "--collection",
            "Lowboy",
            "--category",
            "Vehicles",
            "--class",
            "hero_prop",
            "--export-root",
            str(tmp_path / "game" / "assets"),
            "--collision",
            "mesh",
            "--json",
        ],
        stdout=out,
        stderr=err,
    )
    assert code == EXIT_FAILED
    assert "ERROR [finalize.invalid_request]" in err.getvalue()
    payload = json.loads(out.getvalue())
    for allowed in ("none", "convex", "trimesh"):
        assert allowed in payload["error"]["message"]
        assert allowed in payload["error"]["remediation"]


def test_skip_rebake_and_export_only_cli_flags_and_mutual_exclusivity(tmp_path: Path) -> None:
    parsed_skip = build_parser().parse_args(["all", "--collection", "Crate", "--skip-rebake"])
    assert parsed_skip.skip_rebake is True and parsed_skip.export_only is False
    parsed_exp = build_parser().parse_args(["all", "--collection", "Crate", "--export-only"])
    assert parsed_exp.export_only is True and parsed_exp.skip_rebake is False

    err = StringIO()
    out = StringIO()
    code = main(
        [
            "all",
            "--collection",
            "Crate",
            "--category",
            "Props",
            "--class",
            "standard_prop",
            "--export-root",
            str(tmp_path / "game" / "assets"),
            "--skip-rebake",
            "--export-only",
            "--json",
        ],
        stdout=out,
        stderr=err,
    )
    assert code == EXIT_FAILED
    assert "mutually exclusive" in err.getvalue()
