"""BDD acceptance tests for Nano Banana ingestion and Gemini API (#341)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image as PILImage
from pytest_bdd import given, scenarios, then, when

from nmg_game_dev.gemini import GeminiError
from nmg_game_dev.texture import art_finish, generate, ingest
from nmg_game_dev.texture.gemini_image import GEMINI_IMAGE_MODEL, generate_texture_gemini
from nmg_game_dev.texture.seamless import is_seamless

REPO_ROOT = Path(__file__).resolve().parents[2]
scenarios("nano_banana_ingest.feature")


def _png_bytes(image: PILImage.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


class _FakeGen:
    def __init__(self, payload: bytes | Exception) -> None:
        self.payload = payload
        self.calls = 0
        self.models: list[str] = []

    def generate_image(
        self,
        prompt: str,
        *,
        model: str,
        aspect_ratio: str | None = None,
        transparent: bool = False,
    ) -> bytes:
        self.calls += 1
        self.models.append(model)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture
def ctx(tmp_path: Path) -> dict[str, Any]:
    return {"root": tmp_path}


@given("an externally generated non-tiling image file")
def _non_tiling(ctx: dict[str, Any]) -> None:
    arr = np.full((128, 128, 3), 100, dtype=np.uint8)
    arr[:, :64] = (10, 20, 220)
    arr[:, 64:] = (240, 200, 10)
    path = ctx["root"] / "raw.png"
    PILImage.fromarray(arr, mode="RGB").save(path)
    ctx["raw"] = path


@when("import_texture runs twice under the same texture name with wood maps")
def _import_twice(ctx: dict[str, Any]) -> None:
    out = ctx["root"] / "SourceArt" / "Textures" / "Generated"
    ctx["t1"] = ingest.import_texture(
        ctx["raw"],
        "rough oak",
        name="oak",
        resolution=256,
        maps="wood",
        project_root_override=ctx["root"],
        output_root_override=out,
    )
    ctx["t2"] = ingest.import_texture(
        ctx["raw"],
        "rough oak",
        name="oak",
        resolution=256,
        maps="wood",
        project_root_override=ctx["root"],
        output_root_override=out,
    )


@then("both takes are saved sequentially as seamless 256 px PNGs with contact sheet cells")
def _assert_takes(ctx: dict[str, Any]) -> None:
    assert ctx["t1"]["take"] == 1 and ctx["t2"]["take"] == 2
    assert ctx["t1"]["seamless"] is True and ctx["t2"]["seamless"] is True
    assert ctx["t2"]["contact_sheet"]["cells"] == 2
    with PILImage.open(ctx["t1"]["path"]) as img:
        assert img.size == (256, 256)
        assert is_seamless(np.asarray(img.convert("RGB")))


@given("a transparent RGBA icon image and an opaque flat-background RGBA icon image")
def _two_icons(ctx: dict[str, Any]) -> None:
    trans = np.zeros((96, 96, 4), dtype=np.uint8)
    trans[20:76, 20:76] = (200, 40, 40, 255)
    t_path = ctx["root"] / "trans.png"
    PILImage.fromarray(trans, mode="RGBA").save(t_path)

    opaque = np.full((96, 96, 4), (210, 210, 210, 255), dtype=np.uint8)
    opaque[20:76, 20:76] = (40, 180, 60, 255)
    o_path = ctx["root"] / "opaque.png"
    PILImage.fromarray(opaque, mode="RGBA").save(o_path)
    ctx["icons"] = [t_path, o_path]


@when("import_art stages both takes and finish_art finishes each")
def _stage_and_finish(ctx: dict[str, Any]) -> None:
    ctx["staged"] = ingest.import_art(
        "icon", "ShieldIcon", "shield", ctx["icons"], project_root_override=ctx["root"]
    )
    ctx["f1"] = art_finish.finish(ctx["root"], "icon", "ShieldIcon", 1)
    ctx["f2"] = art_finish.finish(ctx["root"], "icon", "ShieldIcon", 2)


@then("the transparent take uses native alpha and the opaque take uses corner flood-fill")
def _assert_finished(ctx: dict[str, Any]) -> None:
    for res in (ctx["f1"], ctx["f2"]):
        assert [f["width"] for f in res["files"]] == [512, 64]
        with PILImage.open(res["files"][0]["path"]) as img:
            assert img.mode == "RGBA"
            assert int(np.asarray(img.getchannel("A"))[0, 0]) == 0


@given("an injected fake Gemini image generator")
def _fake_gen(ctx: dict[str, Any]) -> None:
    arr = np.full((64, 64, 3), 128, dtype=np.uint8)
    ctx["gen"] = _FakeGen(_png_bytes(PILImage.fromarray(arr, mode="RGB")))


@when("generate_texture_gemini runs with a valid image")
def _run_gem_tex(ctx: dict[str, Any]) -> None:
    ctx["gem_res"] = generate_texture_gemini(
        "basalt tile",
        name="basalt",
        resolution=256,
        project_root_override=ctx["root"],
        output_root_override=ctx["root"] / "out",
        generator=ctx["gen"],
    )


@then("it invokes gemini-nano-banana-3 once and produces a seamless texture set")
def _assert_gem_tex(ctx: dict[str, Any]) -> None:
    assert ctx["gen"].calls == 1
    assert ctx["gen"].models == [GEMINI_IMAGE_MODEL]
    assert ctx["gem_res"]["seamless"] is True


@when("the generator returns HTTP 429 RESOURCE_EXHAUSTED")
def _run_gem_429(ctx: dict[str, Any]) -> None:
    empty = ctx["root"] / "empty"
    empty.mkdir()
    gen = _FakeGen(RuntimeError("HTTP 429 RESOURCE_EXHAUSTED"))
    ctx["depleted_gen"] = gen
    ctx["depleted_dir"] = empty
    try:
        generate_texture_gemini("marble", project_root_override=empty, generator=gen)
    except GeminiError as exc:
        ctx["depleted_err"] = exc


@then("it fails fast with gemini.credits_depleted without retrying or writing files")
def _assert_gem_429(ctx: dict[str, Any]) -> None:
    assert ctx["depleted_err"].code == "gemini.credits_depleted"
    assert ctx["depleted_gen"].calls == 1
    assert not (ctx["depleted_dir"] / "SourceArt").exists()


@given("the generate-texture and generate-art skills")
def _load_skills(ctx: dict[str, Any]) -> None:
    ctx["tex_skill"] = (REPO_ROOT / "skills" / "generate-texture" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    ctx["art_skill"] = (REPO_ROOT / "skills" / "generate-art" / "SKILL.md").read_text(
        encoding="utf-8"
    )


@when("both skills and backend_status are inspected")
def _inspect(ctx: dict[str, Any]) -> None:
    ctx["status"] = generate.backend_status(env={})


@then("both skills handle auto, antigravity, and gemini-api modes with zero browser automation")
def _assert_skills(ctx: dict[str, Any]) -> None:
    for text in (ctx["tex_skill"], ctx["art_skill"]):
        assert 'mode: "auto"' in text
        assert 'mode: "antigravity"' in text
        assert 'mode: "gemini-api"' in text
        assert "gemini.google.com" not in text
        assert "Google Flow" not in text
    assert "native transparent background" in ctx["art_skill"]


@then("backend_status reports nano-banana as available without mflux or API keys")
def _assert_status(ctx: dict[str, Any]) -> None:
    assert ctx["status"]["nano-banana"] == "available"
