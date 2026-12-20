"""BDD tests for shared finalize request resolution and effective budget cache keys (#318)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenario, then, when

from nmg_game_dev.convert import runner as convert_runner
from nmg_game_dev.convert.plan import AssetItem
from nmg_game_dev.finalize import FinalizeService, mcp_tools
from nmg_game_dev.finalize import __main__ as finalize_cli
from nmg_game_dev.pipeline import (
    STEP_ORDER,
    FinalizeClients,
    FinalizeRequest,
    PipelineError,
    finalize,
)
from tests.finalize_fakes import FakeStepRunner, FinalizeGodot

FEATURE = "finalize_request_parity.feature"


class _CapturingService(FinalizeService):
    """Records the FinalizeRequest passed by CLI or MCP without running Blender."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[FinalizeRequest] = []

    def run(
        self,
        request: FinalizeRequest,
        steps: Any = STEP_ORDER,
        *,
        force: bool = False,
        wait_for_lock: bool = False,
        lock_wait_s: float | None = None,
    ) -> dict[str, Any]:
        del steps, force, wait_for_lock, lock_wait_s
        self.requests.append(request)
        return {"state": "succeeded", "result": {"steps": []}}

    def start(
        self,
        request: FinalizeRequest,
        steps: Any = STEP_ORDER,
        *,
        force: bool = False,
        wait_for_lock: bool = False,
        lock_wait_s: float | None = None,
    ) -> str:
        del steps, force, wait_for_lock, lock_wait_s
        self.requests.append(request)
        return "job-1"

    def status(self, job_id: str) -> dict[str, Any]:
        return {"job_id": job_id, "state": "succeeded", "result": {"steps": []}}


def _run_with_fakes(
    request: FinalizeRequest,
    cache_dir: Path,
    job_dir: Path,
) -> tuple[Any, FakeStepRunner]:
    runner = FakeStepRunner(request)
    result = finalize(
        request,
        steps=STEP_ORDER,
        force=False,
        cache_dir=cache_dir,
        job_dir=job_dir,
        runner=runner,
        clients=FinalizeClients(godot=FinalizeGodot(request.export_root)),
    )
    return result, runner


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    project = tmp_path / "consumer"
    other = tmp_path / "other"
    (project / "SourceArt").mkdir(parents=True)
    other.mkdir()
    blend = project / "SourceArt" / "Crate.blend"
    blend.write_bytes(b"authored")
    cache_dir = tmp_path / "cache"
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    return {
        "tmp": tmp_path,
        "project": project,
        "other": other,
        "blend": blend,
        "export_root": project / "game" / "assets",
        "budgets": project / "nmg-budgets.json",
        "variants": project / "SourceArt" / "Crate.material-variants.json",
        "cache_dir": cache_dir,
        "job_n": 0,
        "requests": {},
        "results": [],
    }


def _next_job(ctx: dict[str, Any]) -> Path:
    ctx["job_n"] += 1
    return Path(ctx["tmp"]) / "jobs" / f"job-{ctx['job_n']}"


@scenario(FEATURE, "Convert, CLI, and MCP build the same finalize request (AC1)")
def test_ac1_request_parity() -> None:
    pass


@scenario(FEATURE, "Re-finalize after convert hits the cache across CLI and MCP (AC2)")
def test_ac2_refinalize_hits_cache() -> None:
    pass


@scenario(FEATURE, "Editing another asset class's budget preserves the cache (AC3)")
def test_ac3_other_class_preserves_cache() -> None:
    pass


@scenario(
    FEATURE,
    "Editing the asset class's own budget invalidates the budget-dependent steps (AC4)",
)
def test_ac4_own_class_invalidates_cache() -> None:
    pass


@scenario(
    FEATURE,
    "Invalid material variants and invalid budget files fail before any step runs (AC5)",
)
def test_ac5_invalid_inputs_fail_before_steps() -> None:
    pass


@given("a consumer project with nmg-budgets.json and a Crate material-variants declaration")
def given_project_with_budgets_and_variants(ctx: dict[str, Any]) -> None:
    ctx["budgets"].write_text('{"standard_prop": {"tris": 3500}}', encoding="utf-8")
    ctx["variants"].write_text('{"material_variants": []}', encoding="utf-8")


@given("a consumer project where Crate has been finalized as standard_prop")
def given_crate_finalized(ctx: dict[str, Any]) -> None:
    ctx["budgets"].write_text("{}", encoding="utf-8")
    item = AssetItem("Props", "Crate", "standard_prop", ctx["blend"])
    seen: list[FinalizeRequest] = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("nmg_game_dev.pipeline.finalize", seen.append)
        convert_runner.default_finalize(item, ctx["export_root"])
    ctx["base_request"] = seen[0]
    _run_with_fakes(seen[0], ctx["cache_dir"], _next_job(ctx))


@given("a consumer project with Crate ready to finalize")
def given_crate_ready(ctx: dict[str, Any]) -> None:
    ctx["budgets"].write_text("{}", encoding="utf-8")


@when("convert, the finalize CLI, and the finalize_asset MCP tool each build a request for Crate")
def when_all_three_build_request(ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    captured_convert: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", captured_convert.append)
    monkeypatch.chdir(ctx["other"])
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(ctx["other"]))
    convert_runner.default_finalize(
        AssetItem("Props", "Crate", "standard_prop", ctx["blend"]),
        ctx["export_root"],
    )

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(ctx["project"]))
    cli_service = _CapturingService()
    code = finalize_cli.main(
        [
            "all",
            "--collection",
            "Crate",
            "--category",
            "Props",
            "--class",
            "standard_prop",
            "--blend",
            str(ctx["blend"]),
        ],
        service=cli_service,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )
    assert code == 0

    mcp_service = _CapturingService()
    response = mcp_tools.finalize_asset(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        blend=str(ctx["blend"]),
        service=mcp_service,
    )
    assert "error" not in response

    ctx["requests"] = {
        "convert": captured_convert[0],
        "cli": cli_service.requests[0],
        "mcp": mcp_service.requests[0],
    }


@then(
    "all three requests share the same budgets_path, material_variants_path, category, "
    "asset_class, and export_root"
)
def then_all_three_match(ctx: dict[str, Any]) -> None:
    convert_req: FinalizeRequest = ctx["requests"]["convert"]
    cli_req: FinalizeRequest = ctx["requests"]["cli"]
    mcp_req: FinalizeRequest = ctx["requests"]["mcp"]
    for req in (cli_req, mcp_req):
        assert req.budgets_path == convert_req.budgets_path == ctx["budgets"]
        assert (
            req.material_variants_path
            == convert_req.material_variants_path
            == ctx["variants"].resolve()
        )
        assert req.category == convert_req.category == "Props"
        assert req.asset_class == convert_req.asset_class == "standard_prop"
        assert req.export_root == convert_req.export_root == ctx["export_root"]


@given("convert has finalized Crate into the shared cache")
def given_convert_finalized_into_cache(
    ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[FinalizeRequest] = []
    monkeypatch.setattr("nmg_game_dev.pipeline.finalize", seen.append)
    convert_runner.default_finalize(
        AssetItem("Props", "Crate", "standard_prop", ctx["blend"]),
        ctx["export_root"],
    )
    _run_with_fakes(seen[0], ctx["cache_dir"], _next_job(ctx))


@when("Crate is re-finalized through the finalize CLI and through finalize_asset")
def when_refinalized_via_cli_and_mcp(ctx: dict[str, Any]) -> None:
    cli_service = _CapturingService()
    assert (
        finalize_cli.main(
            [
                "all",
                "--collection",
                "Crate",
                "--category",
                "Props",
                "--class",
                "standard_prop",
                "--blend",
                str(ctx["blend"]),
            ],
            service=cli_service,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    mcp_service = _CapturingService()
    assert "error" not in mcp_tools.finalize_asset(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        blend=str(ctx["blend"]),
        service=mcp_service,
    )
    for req in (cli_service.requests[0], mcp_service.requests[0]):
        result, _ = _run_with_fakes(req, ctx["cache_dir"], _next_job(ctx))
        ctx["results"].append(result)


@then("validate, bake, variants, and export are cache hits in both runs")
def then_four_steps_are_hits(ctx: dict[str, Any]) -> None:
    assert len(ctx["results"]) == 2
    for result in ctx["results"]:
        by_step = {step.step: step.cache_hit for step in result.steps}
        for name in ("validate", "bake", "variants", "export"):
            assert by_step[name] is True


@when("only the character budget override is added, changed, and removed in nmg-budgets.json")
def when_other_class_edited(ctx: dict[str, Any]) -> None:
    for payload in (
        {"character": {"tris": 18000}},
        {"character": {"tris": 22000, "desktop": {"tris": 70000}}},
        {},
    ):
        ctx["budgets"].write_text(json.dumps(payload, indent=2), encoding="utf-8")
        result, _ = _run_with_fakes(ctx["base_request"], ctx["cache_dir"], _next_job(ctx))
        ctx["results"].append(result)


@then("re-finalizing Crate hits the cache for validate, bake, variants, and export each time")
def then_each_run_hits(ctx: dict[str, Any]) -> None:
    assert len(ctx["results"]) == 3
    for result in ctx["results"]:
        by_step = {step.step: step.cache_hit for step in result.steps}
        for name in ("validate", "bake", "variants", "export"):
            assert by_step[name] is True


@when("the Desktop override for standard_prop changes in nmg-budgets.json")
def when_own_desktop_override_changes(ctx: dict[str, Any]) -> None:
    ctx["budgets"].write_text('{"standard_prop": {"desktop": {"tris": 12000}}}', encoding="utf-8")
    result, runner = _run_with_fakes(ctx["base_request"], ctx["cache_dir"], _next_job(ctx))
    ctx["results"] = [result]
    ctx["runner"] = runner


@then("re-finalizing Crate misses the cache for validate, bake, and variants")
def then_budget_steps_miss(ctx: dict[str, Any]) -> None:
    by_step = {step.step: step.cache_hit for step in ctx["results"][0].steps}
    for name in ("validate", "bake", "variants"):
        assert by_step[name] is False


@when("a missing explicit material-variants path is given to CLI or MCP")
def when_missing_variants_given(ctx: dict[str, Any]) -> None:
    missing = ctx["project"] / "SourceArt" / "Missing.material-variants.json"
    cli_service = _CapturingService()
    err = io.StringIO()
    code = finalize_cli.main(
        [
            "all",
            "--collection",
            "Crate",
            "--category",
            "Props",
            "--class",
            "standard_prop",
            "--blend",
            str(ctx["blend"]),
            "--material-variants",
            str(missing),
        ],
        service=cli_service,
        stdout=io.StringIO(),
        stderr=err,
    )
    mcp_service = _CapturingService()
    mcp_res = mcp_tools.finalize_asset(
        collection="Crate",
        category="Props",
        asset_class="standard_prop",
        blend=str(ctx["blend"]),
        material_variants_path=str(missing),
        service=mcp_service,
    )
    ctx["missing_variants"] = (code, err.getvalue(), cli_service.requests, mcp_res, mcp_service)


@then("both fail with finalize.material_variants_not_found and run no step")
def then_missing_variants_fail(ctx: dict[str, Any]) -> None:
    code, stderr, cli_reqs, mcp_res, mcp_service = ctx["missing_variants"]
    assert code == 1
    assert "finalize.material_variants_not_found" in stderr
    assert cli_reqs == []
    assert mcp_res["error"]["code"] == "finalize.material_variants_not_found"
    assert mcp_service.requests == []


@then(
    "when nmg-budgets.json is invalid, finalizing fails with variants.budget_override_invalid "
    "and runs no step"
)
def then_invalid_budgets_fail(ctx: dict[str, Any]) -> None:
    ctx["budgets"].write_text('{"Unknown": {"tris": 100}}', encoding="utf-8")
    seen: list[FinalizeRequest] = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("nmg_game_dev.pipeline.finalize", seen.append)
        convert_runner.default_finalize(
            AssetItem("Props", "Crate", "standard_prop", ctx["blend"]),
            ctx["export_root"],
        )
    runner = FakeStepRunner(seen[0])
    with pytest.raises(PipelineError) as info:
        finalize(
            seen[0],
            steps=STEP_ORDER,
            force=False,
            cache_dir=ctx["cache_dir"],
            job_dir=_next_job(ctx),
            runner=runner,
            clients=FinalizeClients(godot=FinalizeGodot(ctx["export_root"])),
        )
    assert info.value.code == "variants.budget_override_invalid"
    assert runner.steps_run() == []
