"""Kling 4.5 Preview 多图参考。模拟目录、上传与生成，不使用真实密钥。"""
import asyncio
import json
import re
from pathlib import Path

import pytest

from modules import genmedia, kling45, rh_models, shot_timing
from services.runtime import core

ROOT = Path(__file__).resolve().parents[1]
MODEL = "kling-v4.5-preview/reference-to-video"
LIMITS = dict(max_group_s=45, max_ref_images=9, max_ref_videos=0, max_ref_audios=0)


@pytest.mark.parametrize("model", ["kling-v4.5-preview/image-to-video", "kling-v4.5-preview/text-to-video",
                                   "kling-v4/omni-video", "kling-v4.50-preview/reference-to-video"])
def test_different_endpoints_do_not_inherit_reference_limits(model):
    assert core.video_family_for(model) == ""
    assert core.auto_prompt_skill_for_model(model) == ""
    assert core.video_model_caps(model) is None


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(rh_models, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(rh_models, "_CACHED_LIST_MEMO", {})
    index = b"- Standard Model API > image-to-video [Other](https://example.org/api-1.md)"
    monkeypatch.setattr(rh_models, "_http", lambda url, **kw: index if url.endswith("llms.txt") else b"doc")
    monkeypatch.setattr(rh_models, "_parse_doc", lambda text: ("other/image-to-video", {"required": [], "properties": {}}))
    return rh_models.catalog("ai")


def test_catalog_fallback_and_online_precedence(catalog, monkeypatch):
    assert [m["id"] for m in catalog].count(MODEL) == 1
    assert MODEL in {r["id"] for r in rh_models.cached_list("ai", "video")}
    assert MODEL not in {r["id"] for r in rh_models.list_models("cn", "video")}
    schema = {"required": [], "properties": {"prompt": {"type": "string", "description": "online"}}}
    monkeypatch.setattr(rh_models, "_parse_doc", lambda text: (MODEL, schema))
    assert [r["schema"] for r in rh_models.catalog("ai", refresh=True) if r["id"] == MODEL] == [schema]


def submit(prompt, refs, duration=3, resolution="480p", first="", last="", **kw):
    cfg = {"site": "ai", "model": MODEL, "api_key": "test"}
    return genmedia._video_rhapi(cfg, prompt, first, last, duration, resolution, "9:16", None, "out", refs=refs, **kw)


@pytest.mark.parametrize("n,seconds,res", [(1, 3, "480p"), (9, 45, "1080p")])
def test_reference_order_and_body(catalog, monkeypatch, n, seconds, res):
    monkeypatch.setattr(rh_models, "upload", lambda site, key, p: "url/" + p)
    monkeypatch.setattr(genmedia, "_rh_api_run", lambda cfg, entry, body, *args: ((entry["id"], body), {}))
    monkeypatch.setattr(genmedia, "_save", lambda data, output: data)
    refs = [f"{i}.png" for i in range(1, n + 1)]
    prompt = " ".join(f"[Image {i}]" for i in range(1, n + 1)) + ' 店员@Image 1：“{你好}”'
    mid, body = submit(prompt, refs, seconds, res)
    assert mid == MODEL
    assert body == {"prompt": " ".join(f"@image_{i}" for i in range(1, n + 1)) + " 店员@image_1：“你好”",
                    "imageUrls": ["url/" + p for p in refs], "duration": str(seconds),
                    "resolution": res, "aspectRatio": "9:16"}
    assert kling45.rh_prompt("@image_1 说{保留 [Image 2]}", 1) == "@image_1 说“保留 [Image 2]”"


@pytest.mark.parametrize("n,prompt,kwargs,reason", [
    (0, "无图", {}, "1–9"), (10, "超限", {}, "1–9"),
    (2, "[Image 1]", {}, "缺少 @image_2"), (1, "@image_2", {}, "引用了 @image_2"),
    (1, "[Image 0]", {}, "引用了 @image_0"), (1, "[Image 1]", {"first": "a"}, "首尾帧"),
    (1, "[Image 1]", {"last": "b"}, "首尾帧"), (1, "[Image 1]", {"audio_refs": ["a"]}, "参考音频"),
    (1, "[Image 1]", {"video_refs": ["v"]}, "参考视频"),
])
def test_invalid_refs_stop_before_upload(catalog, monkeypatch, n, prompt, kwargs, reason):
    monkeypatch.setattr(rh_models, "upload", lambda *a: pytest.fail("unexpected upload"))
    with pytest.raises(RuntimeError, match=reason):
        submit(prompt, ["img"] * n, **kwargs)
