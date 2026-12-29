"""网页游戏项目的接口:游戏策划 / 试玩 / 美术与音频三个预览页的数据、构建与测试任务、签字前检查,
以及「设置 → 游戏开发工具」(Blender / Unreal / Unity / Godot)。"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import threading
import time
from pathlib import Path

from modules import game_tools
from modules.webgame import WebGameError, read_json
from modules.webgame import project as wg

ROOT = Path(__file__).resolve().parents[2]

# 游戏策划页的分区:目录 → 标题;文件按 FIRST 的顺序排在前面
DESIGN_SECTIONS = (("design", "策划"), ("bible", "世界规则"), ("narrative", "叙事"), ("systems", "玩法系统"), ("levels", "关卡"),
                   ("tech", "技术"), ("balance", "数值平衡"))
FIRST = ("gdd.md", "concept.md", "core_loop.md", "architecture.json", "architecture.md", "difficulty_curve.json")
# 各预览页负责展示的签字点
PAGE_GATES = {"design": ("GH1", "GH2"), "play": ("GH3", "GH5"), "assets": ("GH4",)}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
AUDIO_EXT = {".mp3", ".ogg", ".wav", ".m4a", ".aac", ".flac"}
MODEL_EXT = {".glb", ".gltf"}
_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


def _core():
    from services.runtime import core
    return core


def _base(project: str) -> Path:
    return _core()._proj_base(_core().require_project_slug(project))


def _url(project: str, rel: str, base: Path | None = None) -> str:
    from urllib.parse import quote
    v = ""
    if base:
        try:
            v = f"?v={int((base / rel).stat().st_mtime)}"
        except OSError:
            pass
    return f"/projects/{project}/{quote(rel)}{v}"


def _json(path: Path, default=None):
    try:
        return read_json(path, default)
    except (WebGameError, OSError):
        return default


def _gates(project: str, page: str) -> list[dict]:
    """这个页面对应的待签字单。"""
    core = _core()
    out = []
    for c in core.CONFIRMS.values():
        if c.get("kind") != "sign" or c.get("answer") is not None or core._approval_project(c) != project:
            continue
        code = core._gate_code({"id": c.get("gate_id") or "", "checkpoint": c.get("checkpoint")})
        if code in PAGE_GATES[page]:
            out.append({"id": c["id"], "code": code, "question": c["question"],
                        "title": core._gate_display_by_id(project, c.get("gate_id")) or c.get("checkpoint") or code})
    return out


# ---------------------------------------------------------------- 游戏策划
def _design(project: str) -> dict:
    base = _base(project)
    sections = []
    for sub, title in DESIGN_SECTIONS:
        root = base / "game" / sub
        files = []
        for f in root.rglob("*") if root.is_dir() else ():
            if f.is_file() and f.suffix.lower() in (".md", ".json") and not f.name.startswith("."):
                rel = f.relative_to(base).as_posix()
                st = f.stat()
                files.append({"path": rel, "name": f.relative_to(root).as_posix(), "kind": f.suffix[1:].lower(),
                              "bytes": st.st_size, "updated": st.st_mtime, "url": _url(project, rel, base)})
        files.sort(key=lambda r: (FIRST.index(r["name"]) if r["name"] in FIRST else len(FIRST), r["name"].count("/"), r["name"]))
        if files:
            sections.append({"key": sub, "title": title, "files": files})
    return {"project": project, "sections": sections, "gates": _gates(project, "design"),
            "settings": _core().load_project_settings(project)["project"]}


# ---------------------------------------------------------------- 试玩
def _build_state(base: Path) -> dict:
    info = _json(base / "game/dist/build.json")
    smoke = _json(base / "game/qa/smoke.json")
    build = info.get("build") if isinstance(info, dict) else None
    tested = isinstance(smoke, dict) and smoke.get("build") == build
    return {"info": info, "smoke": smoke, "build": build, "tested": bool(build and tested), "passed": bool(build and tested and smoke.get("ok"))}


def _play(project: str) -> dict:
    base = _base(project)
    st = _build_state(base)
    info, smoke = st["info"] or {}, st["smoke"] or {}
    app = base / "game/app"
    newer = False
    if st["build"] and app.is_dir():
        built = (base / "game/dist/build.json").stat().st_mtime
        newer = any(f.is_file() and f.stat().st_mtime > built + 1 for f in app.rglob("*") if not f.name.startswith("."))
    views = [{**{k: v.get(k) for k in ("view", "problems", "steps", "load_ms", "frame_ms")},
              "shots": [{"path": s, "url": _url(project, s, base)} for s in v.get("shots") or [] if (base / s).is_file()]}
             for v in smoke.get("views") or []]
    rel = _json(base / "game/release/release.json")
    if isinstance(rel, dict):
        rel = {**{k: rel.get(k) for k in ("file", "bytes", "build", "packaged_at", "sha256")},
               "url": _url(project, f"game/release/{rel.get('file')}", base), "current": rel.get("build") == st["build"]}
    return {"project": project, "has_app": (app / "index.html").is_file(), "build": st["build"], "title": info.get("title"),
            "engine": info.get("engine"), "bytes": info.get("bytes"), "built_at": info.get("built_at"), "stale": newer,
            "tested": st["tested"], "passed": st["passed"], "tested_at": smoke.get("tested_at"), "tested_build": smoke.get("build"),
            "views": views, "release": rel, "report": (base / "game/qa/report.json").is_file(), "gates": _gates(project, "play"),
            "job": _JOBS.get(project), "settings": _core().load_project_settings(project)["project"]}


def _run_job(project: str, action: str, job: dict) -> None:
    steps = [["build"], ["test"]] if action == "test" else [["build"]]
    out = []
    try:
        for args in steps:
            job["step"] = args[0]
            r = subprocess.run([sys.executable, str(ROOT / "code/webgame.py"), *args, "--project", project], cwd=ROOT, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=600, stdin=subprocess.DEVNULL)
            out.append(((r.stdout or "") + (r.stderr or "")).strip())
            if r.returncode:
                job.update(state="error", output="\n".join(out)[-6000:])
                return
        job.update(state="done", output="\n".join(out)[-6000:])
    except (OSError, subprocess.SubprocessError) as e:
        job.update(state="error", output="\n".join([*out, str(e)])[-6000:])
    finally:
        job["ended"] = time.time()


async def job(project: str, action: str) -> dict:
    core = _core()
    if action not in ("build", "test"):
        raise core.ServiceError(400, "action must be build or test")
    base = _base(project)
    if not (base / "game/app/index.html").is_file():
        raise core.ServiceError(409, "还没有游戏代码")
    with _LOCK:
        cur = _JOBS.get(project)
        if cur and cur["state"] == "running":
            raise core.ServiceError(409, "正在构建或测试,请稍候")
        _JOBS[project] = row = {"action": action, "state": "running", "step": "build", "started": time.time()}
    threading.Thread(target=_run_job, args=(project, action, row), daemon=True).start()
    return row


# ---------------------------------------------------------------- 美术与音频
def _assets(project: str) -> dict:
    base = _base(project)
    doc = _json(base / "game/assets/manifest.json", {"assets": []})
    rows = doc.get("assets") if isinstance(doc, dict) else doc
    items = []
    for r in rows or []:
        if not isinstance(r, dict) or not isinstance(r.get("path"), str):
            continue
        rel = "game/app/" + r["path"].removeprefix("game/app/").removeprefix("./")
        f = base / rel
        if ".." in Path(rel).parts:
            continue
        ext = f.suffix.lower()
        kind = "image" if ext in IMAGE_EXT else "audio" if ext in AUDIO_EXT else "model" if ext in MODEL_EXT else "other"
        items.append({"id": str(r.get("id") or ""), "name": str(r.get("name") or r.get("id") or f.name), "path": rel, "kind": kind,
                      "group": f.relative_to(base / "game/app").parts[1] if len(f.relative_to(base / "game/app").parts) > 2 else "",
                      "source": r.get("source"), "license": r.get("license"), "model": r.get("model"), "prompt": r.get("prompt"),
                      "exists": f.is_file(), "bytes": f.stat().st_size if f.is_file() else 0, "url": _url(project, rel, base)})
    boards = [{"path": p.relative_to(base).as_posix(), "name": p.relative_to(base / "game/art/style_boards").as_posix(),
               "url": _url(project, p.relative_to(base).as_posix(), base)}
              for p in sorted((base / "game/art/style_boards").rglob("*")) if p.is_file() and p.suffix.lower() in IMAGE_EXT]
    docs = [{"path": f"game/{rel}", "name": Path(rel).name, "kind": Path(rel).suffix[1:], "url": _url(project, f"game/{rel}", base)}
            for rel in ("art/art_bible.md", "art/style.json", "art/asset_list.json", "art/ui_style.json", "audio/audio_bible.md",
                        "audio/sound_list.json", "audio/music_states.json", "audio/casting.json") if (base / "game" / rel).is_file()]
    check = {"errors": [], "warnings": []}
    if (base / "game/app").is_dir():
        try:
            check = wg.check_assets(base)
        except (WebGameError, OSError) as e:
            check = {"errors": [str(e)], "warnings": []}
    return {"project": project, "items": items, "boards": boards, "docs": docs, "errors": check["errors"][:50],
            "warnings": check["warnings"][:50], "gates": _gates(project, "assets")}


async def preview_design(project: str) -> dict:
    return await asyncio.to_thread(_design, project)


async def preview_play(project: str) -> dict:
    return await asyncio.to_thread(_play, project)


async def preview_assets(project: str) -> dict:
    return await asyncio.to_thread(_assets, project)


# ---------------------------------------------------------------- 签字前检查
def sign_guard(project: str, code: str) -> str:
    """灰盒与发布签字前必须有「当前构建通过浏览器测试」的记录;返回拒签原因,空串 = 可以签。"""
    base = _base(project)
    if code not in ("GH3", "GH5"):
        return ""
    st = _build_state(base)
    if not st["build"]:
        return "还没有可以试玩的构建,先完成一次构建"
    try:
        wg.verify_dist(base)
    except WebGameError as e:
        return str(e)
    if not st["tested"]:
        return f"当前构建还没有测试记录,先运行测试:{st['build']}"
    if not st["passed"]:
        return f"当前构建的浏览器测试没有通过:{st['build']}"
    if code == "GH5":
        rel = _json(base / "game/release/release.json")
        if not isinstance(rel, dict) or rel.get("build") != st["build"]:
            return f"发布包和当前构建不一致,先重新打包:{st['build']}"
    return ""


# ---------------------------------------------------------------- 本机游戏软件
async def tools_get() -> dict:
    return {"tools": await asyncio.to_thread(game_tools.status)}


async def tools_set(body: dict) -> dict:
    core = _core()
    try:
        await asyncio.to_thread(game_tools.save_config, str(body.get("id") or ""), body.get("enabled"), body.get("path"))
    except (game_tools.ToolError, ValueError) as e:
        raise core.ServiceError(400, str(e)) from None
    return await tools_get()


async def tools_test(body: dict) -> dict:
    core = _core()
    log = core.RUNTIME_DIR / "gametools-logs"
    try:
        res = await asyncio.to_thread(game_tools.test, str(body.get("id") or ""), log)
    except game_tools.ToolError as e:
        return {"ok": False, "message": str(e)}
    return res if isinstance(res, dict) else {"ok": True, "message": str(res)}
