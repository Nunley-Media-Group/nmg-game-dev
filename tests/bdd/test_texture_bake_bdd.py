"""pytest-bdd bindings for texture_bake.feature: bake step (#67 AC5/AC6, #69) and #387 AC1-AC4."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
from pytest_bdd import given, parsers, scenario, then, when

from nmg_game_dev.pipeline import FinalizeRequest, PipelineError, StepResult, run_step
from tests.finalize_fakes import FakeStepRunner

_TRANSPARENCY_REMEDIATION = "Set Alpha to 1 and Transmission Weight to 0, then rerun the bake."
_CHANNEL_PROOF_PATH = (
    Path(__file__).resolve().parents[2]
    / "plugins"
    / "nmg-game-dev-blender-addon"
    / "bake_core"
    / "channel_proof.py"
)


def _load_channel_proof() -> Any:
    name = "nmg_channel_proof_bdd"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _CHANNEL_PROOF_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_channel_proof = _load_channel_proof()
_PBR_LINT_PATH = _CHANNEL_PROOF_PATH.with_name("pbr_lint.py")


def _load_pbr_lint() -> Any:
    name = "nmg_pbr_lint_bdd"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _PBR_LINT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_pbr_lint = _load_pbr_lint()


@scenario(
    "texture_bake.feature",
    "The bake step outputs carry the texture paths, byte totals, proof, and summary",
)
def test_bake_outputs_carry_bake_fields() -> None:
    """AC5: the bake step reports the same texture paths, byte totals, proof, and summary."""


@scenario(
    "texture_bake.feature",
    "A material the bake cannot represent raises PipelineError for the bake step",
)
def test_unrepresentable_material_raises() -> None:
    """AC6: a bake error becomes a PipelineError with stage bake and a remediation."""


@scenario(
    "texture_bake.feature",
    "Already-baked PBR material with misnamed image datablocks fails before Cycles (AC1)",
)
def test_misnamed_datablocks_raises() -> None:
    """#387 AC1: misnamed image datablocks surface as bake.misnamed_image_datablocks."""


@scenario(
    "texture_bake.feature",
    "Rename-only request propagates through finalize and preserves channel means (AC2)",
)
def test_rename_only_propagates() -> None:
    """#387 AC2: rename_only reaches the bake request and keeps zero channel deltas."""


@scenario(
    "texture_bake.feature",
    "Flat AO is rejected on a non-flat mesh and allowed on a flat 2D plane (AC3)",
)
def test_flat_ao_gate() -> None:
    """#387 AC3: flat AO fails on non-flat meshes and passes on flat 2D planes."""


@scenario(
    "texture_bake.feature",
    "Shifted PBR channel means beyond tolerance fail channel-delta verification (AC4)",
)
def test_channel_delta_gate() -> None:
    """#387 AC4: BC/R/M shifts beyond tolerance fail with pre/post/delta diagnostics."""


@given(
    parsers.parse(
        'an authored collection "{collection}" of class "{asset_class}" in category "{category}"'
    ),
    target_fixture="request_obj",
)
def _request(collection: str, asset_class: str, category: str, tmp_path: Path) -> FinalizeRequest:
    blend = tmp_path / f"{collection.lower()}.blend"
    blend.write_bytes(b"authored")
    return FinalizeRequest(
        collection=collection,
        category=category,
        asset_class=asset_class,  # type: ignore[arg-type]
        export_root=tmp_path / "export",
        blend=blend,
    )


@given(
    parsers.parse(
        'an authored collection "{collection}" of class "{asset_class}" '
        'in category "{category}" with rename_only enabled'
    ),
    target_fixture="request_obj",
)
def _request_rename_only(
    collection: str, asset_class: str, category: str, tmp_path: Path
) -> FinalizeRequest:
    blend = tmp_path / f"{collection.lower()}.blend"
    blend.write_bytes(b"authored")
    return FinalizeRequest.model_validate(
        {
            "collection": collection,
            "category": category,
            "asset_class": asset_class,
            "export_root": tmp_path / "export",
            "blend": blend,
            "rename_only": True,
        }
    )


@given(
    parsers.parse('the Blender runner returns a successful bake for "{collection}"'),
    target_fixture="runner",
)
def _successful_bake(request_obj: FinalizeRequest) -> FakeStepRunner:
    return FakeStepRunner(request_obj)


@given(
    parsers.parse(
        "the Blender runner reports a texture.bake_failed error for a material with alpha 0.5"
    ),
    target_fixture="runner",
)
def _failed_bake(request_obj: FinalizeRequest) -> FakeStepRunner:
    return FakeStepRunner(
        request_obj,
        failures={
            "bake": (
                "texture.bake_failed",
                "Material 'Crate_Glass' has Alpha below 1 or linked on 'Principled BSDF'.",
                _TRANSPARENCY_REMEDIATION,
            )
        },
    )


@given(
    parsers.parse(
        'the Blender runner reports a bake.misnamed_image_datablocks error naming "{mapping}"'
    ),
    target_fixture="runner",
)
def _misnamed_bake(request_obj: FinalizeRequest, mapping: str) -> FakeStepRunner:
    return FakeStepRunner(
        request_obj,
        failures={
            "bake": (
                "bake.misnamed_image_datablocks",
                f"Misnamed image datablocks ({mapping}).",
                "Rename and pack the datablocks or rerun with --rename-only.",
            )
        },
    )


@given("a flat AO channel array with mean 1.0 and std 0.0", target_fixture="ao_state")
def _flat_ao() -> dict[str, Any]:
    return {"ao": np.ones((8, 8), dtype=np.float32)}


@given(
    parsers.parse("pre-bake PBR arrays with BC {bc:f}, R {r:f}, and M {m:f}"),
    target_fixture="delta_state",
)
def _pre_arrays(bc: float, r: float, m: float) -> dict[str, Any]:
    return {
        "pre": {
            "BC": np.full((8, 8, 3), bc, dtype=np.float32),
            "R": np.full((8, 8), r, dtype=np.float32),
            "M": np.full((8, 8), m, dtype=np.float32),
        }
    }


@given(parsers.parse("post-bake PBR arrays with BC {bc:f}, R {r:f}, and M {m:f}"))
def _post_arrays(delta_state: dict[str, Any], bc: float, r: float, m: float) -> None:
    delta_state["post"] = {
        "BC": np.full((8, 8, 3), bc, dtype=np.float32),
        "R": np.full((8, 8), r, dtype=np.float32),
        "M": np.full((8, 8), m, dtype=np.float32),
    }


@when("the bake step runs", target_fixture="stage_state")
def _run_bake(
    request_obj: FinalizeRequest, runner: FakeStepRunner, tmp_path: Path
) -> dict[str, Any]:
    state: dict[str, Any] = {}
    try:
        state["result"] = run_step(
            "bake",
            request_obj,
            runner=runner,
            cache_dir=tmp_path / "cache",
            job_dir=tmp_path / "job",
        )
    except PipelineError as error:
        state["error"] = error
    return state


@when("channel proof evaluates AO with non-flat mesh checking enabled")
def _eval_ao_nonflat(ao_state: dict[str, Any]) -> None:
    ao_state["nonflat"] = _channel_proof.evaluate_channel_metrics(
        {}, {"AO": ao_state["ao"]}, check_ao_flat=True
    )


@when("channel proof evaluates AO with non-flat mesh checking disabled")
def _eval_ao_flat(ao_state: dict[str, Any]) -> None:
    ao_state["flat"] = _channel_proof.evaluate_channel_metrics(
        {}, {"AO": ao_state["ao"]}, check_ao_flat=False
    )


@when("channel proof compares pre-bake and post-bake arrays")
def _compare_delta(delta_state: dict[str, Any]) -> None:
    delta_state["report"] = _channel_proof.compare_channels(delta_state["pre"], delta_state["post"])


@then("the bake outputs carry the Desktop and Mobile texture paths")
def _paths(stage_state: dict[str, Any]) -> None:
    result = stage_state["result"]
    assert isinstance(result, StepResult)
    bake = result.outputs["bake"]
    assert bake["desktop_textures"]
    assert bake["mobile_textures"]


@then("the bake outputs carry the texture byte totals, proof metrics, and summary")
def _totals(stage_state: dict[str, Any]) -> None:
    result = stage_state["result"]
    assert isinstance(result, StepResult)
    bake = result.outputs["bake"]
    assert bake["texture_bytes_desktop"] == 4096
    assert bake["texture_bytes_mobile"] == 1024
    assert bake["proof"]["mean_abs_diff"] == 0.012
    assert str(bake["summary"]).startswith("Baked 1 material")


@then(parsers.parse('a PipelineError is raised with code "{code}" and stage "{stage}"'))
def _error(stage_state: dict[str, Any], code: str, stage: str) -> None:
    error = stage_state.get("error")
    assert isinstance(error, PipelineError)
    assert error.code == code
    assert error.stage == stage


@then("the PipelineError remediation names the transparency fix")
def _remediation(stage_state: dict[str, Any]) -> None:
    error = stage_state["error"]
    assert "Alpha" in error.remediation


@then(parsers.parse('the PipelineError message lists "{mapping}"'))
def _error_lists_mapping(stage_state: dict[str, Any], mapping: str) -> None:
    assert mapping in stage_state["error"].message


@then("the bake request carries rename_only true")
def _rename_only_true(request_obj: FinalizeRequest, stage_state: dict[str, Any]) -> None:
    assert request_obj.rename_only is True
    assert isinstance(stage_state["result"], StepResult)


@then("identical pre and post channel arrays produce zero deltas")
def _zero_deltas() -> None:
    arrays = {
        "BC": np.full((4, 4, 3), 0.307, dtype=np.float32),
        "R": np.full((4, 4), 0.42, dtype=np.float32),
        "M": np.full((4, 4), 0.251, dtype=np.float32),
        "AO": np.full((4, 4), 0.734, dtype=np.float32),
    }
    report = _channel_proof.compare_channels(arrays, arrays, check_ao_flat=True)
    assert report["BC"]["abs_delta"] == 0.0
    assert report["M"]["abs_delta"] == 0.0
    assert report["R"]["abs_delta"] == 0.0
    assert report["AO"]["passed"] is True


@then("AO fails the flat-AO gate with a message reporting mean and std")
def _ao_fails(ao_state: dict[str, Any]) -> None:
    entry = ao_state["nonflat"]["AO"]
    assert entry["flat"] is True
    assert entry["passed"] is False
    msg = _channel_proof.format_flat_ao_failure("M_Monkey_Body", entry)
    assert "mean=1.0000" in msg and "std=0.0000" in msg


@then("AO passes the flat-AO gate")
def _ao_passes(ao_state: dict[str, Any]) -> None:
    entry = ao_state["flat"]["AO"]
    assert entry["flat"] is True
    assert entry["passed"] is True


@then(parsers.parse('channels "{names}" fail the delta tolerance gate'))
def _channels_fail(delta_state: dict[str, Any], names: str) -> None:
    expected = [item.strip() for item in names.split(",")]
    assert _channel_proof.failing_deltas(delta_state["report"]) == expected


@then("the formatted channel failure reports pre, post, and delta values")
def _formatted_delta_failure(delta_state: dict[str, Any]) -> None:
    msg = _channel_proof.format_delta_failure("M_Lowboy_Body", delta_state["report"])
    for token in ("pre=", "post=", "delta="):
        assert token in msg


@scenario(
    "texture_bake.feature",
    "Mirror-white metallic over 15 percent emits an advisory washout warning (#393 AC1)",
)
def test_mirror_metallic_washout_warning() -> None:
    """#393 AC1: >15% mirror-white metallic triggers non-blocking pbr.mirror_metallic_washout."""


@scenario(
    "texture_bake.feature",
    "Mirror-white metallic at or below 15 percent emits no washout warning (#393 AC2)",
)
def test_mirror_metallic_washout_clean() -> None:
    """#393 AC2: <=15% mirror-white metallic emits no washout warning."""


@given(
    parsers.parse("baked texture buffers with {pct:d} percent mirror-white metallic texels"),
    target_fixture="pbr_state",
)
def _pbr_buffers(pct: int) -> dict[str, Any]:
    bc = np.full((100, 3), 0.3, dtype=np.float32)
    metal = np.zeros(100, dtype=np.float32)
    rough = np.full(100, 0.6, dtype=np.float32)
    bc[:pct] = (0.96, 0.96, 0.96)
    metal[:pct] = 1.0
    rough[:pct] = 0.14
    return {"bc": bc, "metal": metal, "rough": rough}


@when(parsers.parse('advisory PBR washout lint evaluates the material "{material_name}"'))
def _eval_pbr_lint(pbr_state: dict[str, Any], material_name: str) -> None:
    pbr_state["warning"] = _pbr_lint.check_mirror_metallic_washout(
        material_name,
        pbr_state["bc"],
        pbr_state["metal"],
        pbr_state["rough"],
    )


@then(
    parsers.parse(
        'an advisory warning "{rule}" is emitted with coverage percentage and Godot remediation'
    )
)
def _pbr_warning_emitted(pbr_state: dict[str, Any], rule: str) -> None:
    warning = pbr_state["warning"]
    assert warning is not None
    assert warning["rule"] == rule
    assert warning["coverage_pct"] == 20.0
    assert "ReflectionProbe" in warning["remediation"]


@then("no advisory washout warning is emitted")
def _pbr_warning_absent(pbr_state: dict[str, Any]) -> None:
    assert pbr_state["warning"] is None
