"""Unit tests for texture/art ingestion, native alpha finish, and Gemini image API (#341)."""

from __future__ import annotations

import base64
import io
import json
import sys
import types as pytypes
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image as PILImage

from nmg_game_dev.gemini import GeminiError
from nmg_game_dev.texture import art_finish, generate, ingest
from nmg_game_dev.texture.__main__ import main as texture_main
from nmg_game_dev.texture.errors import TextureGenError
from nmg_game_dev.texture.gemini_image import (
    DEFAULT_TIMEOUT_MS,
    GEMINI_API_VERSION,
    GEMINI_IMAGE_MODEL,
    GoogleGenAIImageGenerator,
    generate_art_gemini,
    generate_texture_gemini,
)
from nmg_game_dev.texture.seamless import is_seamless


def _png_bytes(image: PILImage.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _make_rgb_image(size: int = 128, *, seam_bad: bool = False) -> PILImage.Image:
    arr = np.full((size, size, 3), 120, dtype=np.uint8)
    if seam_bad:
        arr[:, : size // 2] = (20, 40, 200)
        arr[:, size // 2 :] = (230, 180, 30)
    return PILImage.fromarray(arr, mode="RGB")


def _make_transparent_icon(size: int = 128, *, touch_edge: bool = False) -> PILImage.Image:
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    pad = 0 if touch_edge else 24
    arr[pad : size - pad, pad : size - pad] = (220, 50, 40, 255)
    return PILImage.fromarray(arr, mode="RGBA")


def _make_opaque_flat_icon(size: int = 128) -> PILImage.Image:
    arr = np.full((size, size, 4), (200, 200, 200, 255), dtype=np.uint8)
    arr[32:96, 32:96] = (30, 150, 60, 255)
    return PILImage.fromarray(arr, mode="RGBA")


class _FakeImageGenerator:
    def __init__(self, payload: bytes | Exception) -> None:
        self.payload = payload
        self.calls: list[dict[str, object]] = []

    def generate_image(
        self,
        prompt: str,
        *,
        model: str,
        aspect_ratio: str | None = None,
        transparent: bool = False,
    ) -> bytes:
        self.calls.append(
            {
                "prompt": prompt,
                "model": model,
                "aspect_ratio": aspect_ratio,
                "transparent": transparent,
            }
        )
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_import_texture_resizes_repairs_seam_derives_maps_and_sequences_takes(
    tmp_path: Path,
) -> None:
    src = tmp_path / "raw_wood.png"
    _make_rgb_image(128, seam_bad=True).save(src)
    out = tmp_path / "SourceArt" / "Textures" / "Generated"

    first = ingest.import_texture(
        src,
        "Oak wood planks",
        name="oak-planks",
        resolution=256,
        maps="wood",
        ao=True,
        project_root_override=tmp_path,
        output_root_override=out,
    )
    second = ingest.import_texture(
        src,
        "Oak wood planks",
        name="oak-planks",
        resolution=256,
        project_root_override=tmp_path,
        output_root_override=out,
    )

    assert first["take"] == 1 and second["take"] == 2
    assert first["provider"] == "nano-banana"
    assert first["seamless"] is True
    assert Path(first["path"]).name == "nano-banana_1_256.png"
    assert Path(second["path"]).name == "nano-banana_2_256.png"
    assert set(first["maps"]) == {"N", "R", "M", "AO"}
    for map_path in first["maps"].values():
        assert Path(map_path).is_file()
    with PILImage.open(first["path"]) as img:
        assert img.size == (256, 256)
        assert is_seamless(np.asarray(img.convert("RGB")))

    manifest = json.loads(Path(first["manifest"]).read_text(encoding="utf-8"))
    assert len(manifest["images"]) == 2
    assert manifest["images"][0]["backend"] == "nano-banana"
    assert manifest["images"][0]["seed"] == 1
    assert manifest["images"][1]["seed"] == 2
    assert Path(second["contact_sheet"]["pages"][0]).is_file()
    assert second["contact_sheet"]["cells"] == 2


def test_import_art_preserves_rgba_and_sequences_without_overwrite(tmp_path: Path) -> None:
    icon1 = tmp_path / "i1.png"
    icon2 = tmp_path / "i2.png"
    icon3 = tmp_path / "i3.png"
    _make_transparent_icon().save(icon1)
    _make_rgb_image(64).save(icon2)
    _make_transparent_icon().save(icon3)

    first = ingest.import_art(
        "icon",
        "HealthPotion",
        "red glass potion",
        [icon1, icon2],
        project_root_override=tmp_path,
    )
    second = ingest.import_art(
        "icon",
        "HealthPotion",
        "red glass potion",
        [icon3],
        project_root_override=tmp_path,
    )

    assert [t["take"] for t in first["images"]] == [1, 2]
    assert [t["take"] for t in second["images"]] == [3]
    assert first["images"][0]["has_alpha"] is True
    assert first["images"][1]["has_alpha"] is False
    with PILImage.open(first["images"][0]["path"]) as opened:
        assert opened.mode == "RGBA"
    assert Path(second["contact_sheet"]).is_file()
    assert len(second["takes"]) == 3


def test_finish_art_uses_native_alpha_and_keeps_flood_fill_fallback(tmp_path: Path) -> None:
    icon_native = tmp_path / "native.png"
    icon_opaque = tmp_path / "opaque.png"
    icon_cropped = tmp_path / "cropped.png"
    painting = tmp_path / "paint.png"
    _make_transparent_icon(128).save(icon_native)
    _make_opaque_flat_icon(128).save(icon_opaque)
    _make_transparent_icon(128, touch_edge=True).save(icon_cropped)
    _make_rgb_image(128).save(painting)

    ingest.import_art(
        "icon",
        "GemIcon",
        "ruby gem",
        [icon_native, icon_opaque, icon_cropped],
        project_root_override=tmp_path,
    )
    native_out = art_finish.finish(tmp_path, "icon", "GemIcon", 1)
    assert [f["width"] for f in native_out["files"]] == [512, 64]
    with PILImage.open(native_out["files"][0]["path"]) as finished:
        assert finished.mode == "RGBA"
        assert int(np.asarray(finished.getchannel("A"))[0, 0]) == 0

    opaque_out = art_finish.finish(tmp_path, "icon", "GemIcon", 2)
    assert [f["width"] for f in opaque_out["files"]] == [512, 64]
    with PILImage.open(opaque_out["files"][0]["path"]) as finished_opaque:
        assert finished_opaque.mode == "RGBA"
        assert int(np.asarray(finished_opaque.getchannel("A"))[0, 0]) == 0

    with pytest.raises(TextureGenError) as cropped:
        art_finish.finish(tmp_path, "icon", "GemIcon", 3)
    assert cropped.value.code == "art.subject_cropped"

    ingest.import_art(
        "painting",
        "ValleyView",
        "misty valley",
        [painting],
        project_root_override=tmp_path,
    )
    paint_out = art_finish.finish(tmp_path, "painting", "ValleyView", 1, width=256)
    with PILImage.open(paint_out["files"][0]["path"]) as p_img:
        assert p_img.mode == "RGB"
        assert p_img.size == (256, 256)


@pytest.mark.parametrize(
    ("fn_kind", "expected_code"),
    [
        ("missing_file", "texture.input_missing"),
        ("bad_res", "texture.invalid_request"),
        ("empty_prompt", "texture.invalid_request"),
        ("bad_maps", "texture.invalid_request"),
        ("bad_name", "texture.invalid_request"),
    ],
)
def test_validation_fails_atomically_without_writing(
    tmp_path: Path, fn_kind: str, expected_code: str
) -> None:
    valid = tmp_path / "ok.png"
    _make_rgb_image(64).save(valid)
    with pytest.raises(TextureGenError) as caught:
        if fn_kind == "missing_file":
            ingest.import_texture(tmp_path / "nope.png", "stone", project_root_override=tmp_path)
        elif fn_kind == "bad_res":
            ingest.import_texture(valid, "stone", resolution=300, project_root_override=tmp_path)
        elif fn_kind == "empty_prompt":
            ingest.import_texture(valid, "   ", project_root_override=tmp_path)
        elif fn_kind == "bad_maps":
            ingest.import_texture(valid, "stone", maps="lava", project_root_override=tmp_path)
        else:
            ingest.import_art("icon", "not_pascal", "gem", [valid], project_root_override=tmp_path)
    assert caught.value.code == expected_code
    assert not (tmp_path / "SourceArt").exists()


def test_gemini_texture_and_art_use_injected_fake_and_never_retry(tmp_path: Path) -> None:
    tex_fake = _FakeImageGenerator(_png_bytes(_make_rgb_image(128, seam_bad=True)))
    out = tmp_path / "SourceArt" / "Textures" / "Generated"
    tex = generate_texture_gemini(
        "mossy stone",
        name="mossy-stone",
        resolution=256,
        maps="stone",
        project_root_override=tmp_path,
        output_root_override=out,
        generator=tex_fake,
    )
    assert tex["model"] == GEMINI_IMAGE_MODEL
    assert tex["seamless"] is True
    assert tex_fake.calls[0]["model"] == GEMINI_IMAGE_MODEL
    assert len(tex_fake.calls) == 1

    art_fake = _FakeImageGenerator(_png_bytes(_make_transparent_icon(128)))
    staged = generate_art_gemini(
        "icon",
        "ManaPotion",
        "blue vial",
        count=2,
        project_root_override=tmp_path,
        generator=art_fake,
    )
    assert staged["model"] == GEMINI_IMAGE_MODEL
    assert len(staged["images"]) == 2
    assert art_fake.calls[0]["transparent"] is True
    assert "transparent" in str(art_fake.calls[0]["prompt"]).lower()

    # Credits depleted (HTTP 429) stops immediately with zero auto-retry and zero partial writes
    depleted_fake = _FakeImageGenerator(RuntimeError("HTTP 429 RESOURCE_EXHAUSTED"))
    empty_proj = tmp_path / "depleted"
    empty_proj.mkdir()
    with pytest.raises(GeminiError) as depleted:
        generate_texture_gemini(
            "brick",
            project_root_override=empty_proj,
            generator=depleted_fake,
        )
    assert depleted.value.code == "gemini.credits_depleted"
    assert len(depleted_fake.calls) == 1
    assert not (empty_proj / "SourceArt").exists()


def test_gemini_missing_key_fails_fast_without_writes(tmp_path: Path) -> None:
    with pytest.raises(GeminiError) as missing:
        generate_texture_gemini("granite", env={}, project_root_override=tmp_path)
    assert missing.value.code == "gemini.api_key_missing"
    assert not (tmp_path / "SourceArt").exists()


def test_cli_import_and_status_report_nano_banana(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "sample.png"
    _make_rgb_image(64).save(src)
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("NMG_GAME_DEV_TEXTURE_DIR", str(tmp_path / "tex"))
    assert (
        texture_main(
            [
                "import-texture",
                "--file",
                str(src),
                "--name",
                "slate",
                "--prompt",
                "slate tile",
                "--resolution",
                "256",
            ]
        )
        == 0
    )
    imported = json.loads(capsys.readouterr().out)
    assert imported["provider"] == "nano-banana" and imported["take"] == 1

    assert generate.backend_status(env={})["nano-banana"] == "available"


def test_google_genai_generator_timeout_retry_redaction_and_decoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "AIzaSySUPERSECRET999"
    captured: dict[str, Any] = {}
    png = _png_bytes(_make_rgb_image(32))
    b64_payload = base64.b64encode(png).decode("ascii")
    response_holder: dict[str, Any] = {}

    class _HttpRetryOptions:
        def __init__(self, *, attempts: int) -> None:
            self.attempts = attempts

    class _HttpOptions:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _ImageConfig:
        def __init__(self, *, aspect_ratio: str) -> None:
            self.aspect_ratio = aspect_ratio

    class _GenerateContentConfig:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _Models:
        def generate_content(self, *, model: str, contents: str, config: Any) -> Any:
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            outcome = response_holder["outcome"]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    class _Client:
        def __init__(self, *, api_key: str, http_options: Any) -> None:
            captured["api_key"] = api_key
            captured["http_options"] = http_options
            self.models = _Models()

    fake_genai = pytypes.SimpleNamespace(Client=_Client)
    fake_types = pytypes.SimpleNamespace(
        HttpRetryOptions=_HttpRetryOptions,
        HttpOptions=_HttpOptions,
        ImageConfig=_ImageConfig,
        GenerateContentConfig=_GenerateContentConfig,
    )
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    gen = GoogleGenAIImageGenerator(secret)

    # 1. Base64 string image bytes decode cleanly, and v1beta + timeout + attempts=1 are set.
    part = pytypes.SimpleNamespace(inline_data=pytypes.SimpleNamespace(data=b64_payload))
    response_holder["outcome"] = pytypes.SimpleNamespace(
        candidates=[pytypes.SimpleNamespace(content=pytypes.SimpleNamespace(parts=[part]))]
    )
    decoded = gen.generate_image(
        "red brick", model=GEMINI_IMAGE_MODEL, aspect_ratio="1:1", transparent=True
    )
    assert decoded == png
    assert captured["api_key"] == secret
    assert captured["http_options"].kwargs["api_version"] == GEMINI_API_VERSION
    assert captured["http_options"].kwargs["timeout"] == DEFAULT_TIMEOUT_MS
    assert captured["http_options"].kwargs["retry_options"].attempts == 1
    assert "transparent" in captured["contents"].lower()

    # 2. Empty response raises gemini.generation_failed.
    response_holder["outcome"] = pytypes.SimpleNamespace(candidates=[])
    with pytest.raises(GeminiError) as empty_err:
        gen.generate_image("red brick", model=GEMINI_IMAGE_MODEL)
    assert empty_err.value.code == "gemini.generation_failed"

    # 3. SDK error echoing the key is redacted to '***'.
    response_holder["outcome"] = RuntimeError(f"bad request using key {secret}")
    with pytest.raises(GeminiError) as leak_err:
        gen.generate_image("red brick", model=GEMINI_IMAGE_MODEL)
    assert leak_err.value.code == "gemini.generation_failed"
    assert secret not in leak_err.value.message
    assert "***" in leak_err.value.message

    # 4. SDK HTTP 429 error maps to gemini.credits_depleted with redacted key.
    response_holder["outcome"] = RuntimeError(f"HTTP 429 RESOURCE_EXHAUSTED key={secret}")
    with pytest.raises(GeminiError) as depleted_err:
        gen.generate_image("red brick", model=GEMINI_IMAGE_MODEL)
    assert depleted_err.value.code == "gemini.credits_depleted"
    assert secret not in depleted_err.value.message


def test_google_genai_generator_missing_sdk_raises_dependency_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib

    def _fail_import(name: str) -> Any:
        raise ImportError(f"No module named {name}")

    monkeypatch.setattr(importlib, "import_module", _fail_import)
    with pytest.raises(GeminiError) as caught:
        GoogleGenAIImageGenerator("dummy").generate_image("stone", model=GEMINI_IMAGE_MODEL)
    assert caught.value.code == "gemini.dependency_missing"
