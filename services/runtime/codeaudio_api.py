"""「生成模型」页的代码作曲 / 代码音效:采样库下载状态与试听。合成器见 modules/codeaudio/。"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from modules import codeaudio as CV
from services.runtime import core

PACK_JOBS: dict[str, dict] = {}
AUDIO_DEMO_KINDS = ("music", "sfx")


def _err(code: int, msg: str):
    raise core.ServiceError(code, msg)


# ---------------------------------------------------------------- 采样库

def packs_status() -> dict:
    from modules.codeaudio import fetch as F
    rows = F.pack_status()
    for r in rows:
        job = PACK_JOBS.get(r["name"]) or {}
        r["job"] = {k: job.get(k) for k in ("status", "done", "size", "error")} if job else None
    return {"packs": rows, "dir": str(CV.MIRROR), "rev": CV.upstream().get("rev"), "repo": CV.upstream().get("repo")}


def _pack_worker(name: str):
    from modules.codeaudio import fetch as F
    job = PACK_JOBS[name]

    def prog(done, size):
        job["done"], job["size"] = done, size

    try:
        F.fetch_pack(name, prog)
        job["status"] = "done"
    except Exception as e:  # noqa: BLE001
        job["status"], job["error"] = "error", str(e)[:400]
    job["finished_at"] = time.time()
    core.HUB.publish({"type": "codeaudio_pack", "name": name, "status": job["status"], "error": job.get("error", "")})


def packs_fetch(name: str) -> dict:
    from modules.codeaudio import fetch as F
    if name not in F.packs():
        _err(404, f"Unknown pack: {name}")
    if (PACK_JOBS.get(name) or {}).get("status") == "running":
        _err(409, f"{name} is already downloading")
    PACK_JOBS[name] = {"status": "running", "done": 0, "size": F.packs()[name]["size"], "error": "", "started_at": time.time()}
    threading.Thread(target=_pack_worker, args=(name,), daemon=True, name=f"codeaudio-pack-{name}").start()
    return {"ok": True, "name": name}


def packs_remove(name: str) -> dict:
    from modules.codeaudio import fetch as F
    if (PACK_JOBS.get(name) or {}).get("status") == "running":
        _err(409, f"{name} is downloading")
    try:
        return F.remove_pack(name)
    except CV.CodeAudioError as e:
        _err(404, str(e))


# ---------------------------------------------------------------- 试听

def _demo_path(kind: str) -> Path:
    return CV.CACHE_DIR / f"demo_{kind}.wav"


def audio_demo(kind: str) -> dict:
    """跑内置示范脚本(modules/codeaudio/demo/<kind>_demo.py),与 Agent 写的脚本走同一条运行链路。"""
    from modules.codeaudio import audio as A
    if kind not in AUDIO_DEMO_KINDS:
        _err(404, f"Unknown demo: {kind}")
    out = _demo_path(kind)
    log: list[str] = []
    try:
        st = A.run_script(CV.PKG / "demo" / f"{kind}_demo.py", out, extra_env={"CODEAUDIO_AUTO_FETCH": "0"},
                          log=log.append)
    except CV.CodeAudioError as e:
        _err(500, str(e))
    inst = next((l.split(":", 1)[1].strip() for l in "\n".join(log).splitlines() if l.startswith("demo instrument:")), "")
    return {"ok": True, "url": f"/api/v1/codeaudio/demo/{kind}.wav?v={int(out.stat().st_mtime)}",
            "duration_s": st["duration_s"], "peak_db": st["peak_db"], "seconds": st.get("seconds"), "instrument": inst}


def audio_demo_file(kind: str) -> Path:
    p = _demo_path(kind)
    if kind not in AUDIO_DEMO_KINDS or not p.is_file():
        _err(404, "demo not rendered yet")
    return p
