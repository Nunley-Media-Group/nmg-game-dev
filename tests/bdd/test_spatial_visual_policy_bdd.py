"""BDD checks for issue #395 AC1–AC5 policy, docs, and Godot arm IK contracts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pytest_bdd import given, scenarios, then, when

from tests._scaffold_contract import REPO_ROOT

scenarios("spatial_visual_policy.feature")

SKILL_PATH = REPO_ROOT / "skills" / "model-asset" / "SKILL.md"
DOC_PATH = REPO_ROOT / "docs" / "skills" / "model-asset.md"
RULES_PATH = REPO_ROOT / "rules" / "AGENTS.md"
RIG_DOC_PATH = REPO_ROOT / "docs" / "rigging-and-animation.md"
MODIFIER_PATH = (
    REPO_ROOT
    / "plugins"
    / "nmg-game-dev-godot-addon"
    / "addons"
    / "nmg_game_dev"
    / "nmg_arm_ik_modifier.gd"
)
MODIFIER_TEST_PATH = (
    REPO_ROOT
    / "plugins"
    / "nmg-game-dev-godot-addon"
    / "addons"
    / "nmg_game_dev"
    / "tests"
    / "test_nmg_arm_ik_modifier.gd"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@given("the model-asset skill and always-on rules", target_fixture="ctx")
def given_skill_and_rules() -> dict[str, Any]:
    return {"skill": _read(SKILL_PATH), "rules": _read(RULES_PATH)}


@given("the model-asset skill and rigging documentation", target_fixture="ctx")
def given_skill_and_rig_doc() -> dict[str, Any]:
    return {"skill": _read(SKILL_PATH), "rig_doc": _read(RIG_DOC_PATH)}


@given("the model-asset skill and consumer documentation", target_fixture="ctx")
def given_skill_and_doc() -> dict[str, Any]:
    return {"skill": _read(SKILL_PATH), "doc": _read(DOC_PATH)}


@given("the Godot add-on scripts and tests", target_fixture="ctx")
def given_godot_addon() -> dict[str, Any]:
    return {"mod": _read(MODIFIER_PATH), "test": _read(MODIFIER_TEST_PATH)}


@when("an agent checks the clipping and contact verification requirements")
def when_check_clipping() -> None:
    pass


@when("an agent prepares proportions and pose orientation math")
def when_prepare_pose_math() -> None:
    pass


@when("an agent validates an asset edit prior to baking")
def when_validate_pre_bake() -> None:
    pass


@when("an agent reaches final visual review")
def when_final_review() -> None:
    pass


@when("checking NmgArmIkModifier and its headless test suite")
def when_check_modifier() -> None:
    pass


@then("unwhitelisted interpenetration is treated as a blocking defect")
def then_blocking_clipping(ctx: dict[str, Any]) -> None:
    assert "zero-tolerance blocking defect" in ctx["skill"]
    assert "blocking defect" in ctx["rules"]


@then("macro, end-on, and 2D cross-section slice views are required for contact points")
def then_contact_views(ctx: dict[str, Any]) -> None:
    for marker in ("macro", "end_on", "render_cross_section_slice", "Y-Z", "X-Z"):
        assert marker in ctx["skill"]


@then("captured visual reference photos must be inspected directly with read_file")
def then_visual_refs(ctx: dict[str, Any]) -> None:
    assert "search_web" in ctx["skill"]
    assert "read_file" in ctx["skill"]
    assert "prose-only summaries" in ctx["skill"]


@then("receiving cavities, bone-local slices, and orthogonal basis frames are mandated")
def then_cavity_slices_basis(ctx: dict[str, Any]) -> None:
    for text in (ctx["skill"], ctx["rig_doc"]):
        assert "measure_receiving_cavity" in text
        assert "inspect_bone_local_slices" in text
        assert "build_orthonormal_frame" in text
        assert "X × Y == Z" in text


@then("hard-fail assertions are required before rendering without rationalizing failures")
def then_hard_fail_assertions(ctx: dict[str, Any]) -> None:
    for marker in (
        "max_penetration_mm == 0",
        "wrist_bend_deg < 22°",
        "elbow_angle ∈ [100°, 145°]",
        "clearance `> 5 mm`",
        "gap <= 2 mm",
        "Never rationalize",
    ):
        assert marker in ctx["skill"]
    assert "never rationalize" in ctx["rules"].lower()


@then("fast clay orthos compared against baseline and sibling assets precede 4K bakes")
def then_clay_orthos(ctx: dict[str, Any]) -> None:
    assert "render_clay_orthos" in ctx["skill"]
    assert "render_comparison_sheet" in ctx["skill"]
    assert "4K Cycles bake" in ctx["skill"]
    assert "clay orthos" in ctx["rules"]


@then("an isolated adversarial visual critic pass checks the explicit defect checklist")
def then_adversarial_critic(ctx: dict[str, Any]) -> None:
    assert "isolated adversarial visual critique" in ctx["skill"]
    assert "isolated adversarial visual critic" in ctx["doc"]
    for item in ("silhouette match", "wrist", "zero interpenetration", "zero floating parts"):
        assert item in ctx["skill"]


@then("NmgArmIkModifier implements swing-twist forearm roll distribution with static typing")
def then_modifier_typed(ctx: dict[str, Any]) -> None:
    mod = ctx["mod"]
    assert "class_name NmgArmIkModifier" in mod
    assert "extends SkeletonModifier3D" in mod
    assert "func decompose_swing_twist(" in mod
    assert "func distribute_forearm_twist(" in mod
    assert "lowerarm_l" in mod
    assert "\t" in mod


@then("test_nmg_arm_ik_modifier.gd exercises both left and right arms")
def then_modifier_tests_both_arms(ctx: dict[str, Any]) -> None:
    test_src = ctx["test"]
    assert '["l", 1.0, 75.0]' in test_src
    assert '["r", -1.0, -75.0]' in test_src
    assert "test_distribute_forearm_twist_splits_combined_rotation" in test_src
