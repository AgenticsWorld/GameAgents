#!/usr/bin/env python3
"""Validate that the distributable WebUI is complete and uses only API v1."""

from __future__ import annotations

import re
from pathlib import Path


STATIC = Path(__file__).parent / "static"
REQUIRED = {
    "harness-live.js", "studio.js", "studio.css", "game-page.js", "game-page.css", "va-theme.css",
    "index.html", "models.html", "tools.html", "storage.html", "versions.html", "defects.html", "clawbot.html",
    "preview_refs.html", "preview_novel.html", "preview_characters.html", "preview_props.html", "preview_creatures.html",
    "preview_scenes.html", "preview_design.html", "preview_play.html", "preview_assets.html",
    "preview_workflow.html", "preview_worldview.html", "preview_canvas.html", "canvas-entry.js", "i18n/i18n.js",
    "glb-viewer.js", "styles/style_library.json", "vendor/three/three.module.js", "vendor/three/three.core.js",
    "vendor/three/OrbitControls.js", "vendor/three/LICENSE",
}


def main() -> None:
    missing = sorted(name for name in REQUIRED if not (STATIC / name).is_file())
    if missing:
        raise SystemExit("Missing WebUI assets: " + ", ".join(missing))
    legacy: list[str] = []
    for page in [*STATIC.glob("*.html"), *STATIC.rglob("*.js")]:
        text = page.read_text(encoding="utf-8")
        # External links are not application requests; only relative paths count.
        text = re.sub(r"https?://[^\s'\"<>]+", "", text)
        if re.search(r"/api/(?!v1(?:/|['\"]))", text):
            legacy.append(page.name)
    if legacy:
        raise SystemExit("Legacy API paths remain in: " + ", ".join(legacy))
    # 风格库:37 种游戏美术风格;封面数与条目数一致,且每条的封面都在
    import json
    lib = json.loads((STATIC / "styles" / "style_library.json").read_text(encoding="utf-8"))
    if (len(list((STATIC / "styles" / "images").glob("*.webp"))) != 37 or len(lib) != 37
            or any(not (STATIC / "styles" / s["image"]).is_file() for s in lib)):
        raise SystemExit("The game style library is incomplete")
    # 风格库多语言:每种界面语言(中文除外)一份 styles/i18n/<lang>.json,须覆盖全部风格 id
    ids = {s["id"] for s in lib}
    langs = sorted(p.stem for p in (STATIC / "i18n").glob("*.js") if p.stem != "i18n")
    for lang in langs:
        f = STATIC / "styles" / "i18n" / f"{lang}.json"
        if not f.is_file():
            raise SystemExit(f"Missing style library translation: styles/i18n/{lang}.json")
        tr = json.loads(f.read_text(encoding="utf-8"))
        bad = [k for k in ids if not (tr.get(k, {}).get("name") and tr.get(k, {}).get("prompt"))]
        if set(tr) != ids or bad:
            raise SystemExit(f"Style library translation styles/i18n/{lang}.json does not cover all styles")
    print("WebUI static package is complete; all application requests use /api/v1.")


if __name__ == "__main__":
    main()
