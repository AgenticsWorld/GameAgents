"""代码作曲 / 代码音效脚本的运行环境。

LIB = modules/codeaudio/lib(脚本里 `sys.path.insert(0, os.environ["LIB"])` 后 `from core.audio import sampler as S`、
`from core.audio import sfx`);CODE_AUDIO_OUT = 必须写出的 wav;CODE_AUDIO_DURATION = 目标秒数(可无);
CODEAUDIO_INSTRUMENTS = 采样库目录;CODEAUDIO_AUTO_FETCH = 1 时缺库自动下载(「生成模型」页代码作曲开关)。
audio_run.py 在脚本跑完后读出用到的采样乐器,写 <输出>.credits.json。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import CLI, INSTRUMENTS_DIR, LIB_DIR, ROOT, CodeAudioError, ffmpeg

SCRIPT_TIMEOUT_S = 3600


def auto_fetch_enabled() -> bool:
    """「生成模型」页代码作曲「缺采样库时自动下载」(genconfig music.code.auto_fetch,默认开)。"""
    from . import DATA_DIR
    path = Path(os.environ.get("GAMEAGENTS_CONFIG_PATH") or DATA_DIR / ".gameagents" / "genconfig.json")
    try:
        sec = json.loads(path.read_text(encoding="utf-8")).get("music") or {}
        return bool((sec.get("code") or {}).get("auto_fetch", True))
    except (OSError, ValueError, AttributeError):
        return True


def lib_env(extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env["LIB"] = str(LIB_DIR)
    env["PYTHONPATH"] = os.pathsep.join([str(LIB_DIR), str(ROOT), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    env["CODEAUDIO_INSTRUMENTS"] = str(INSTRUMENTS_DIR)
    env["CODEAUDIO_FETCH_CLI"] = str(CLI)
    env["CODEAUDIO_PYTHON"] = sys.executable
    env.setdefault("CODEAUDIO_AUTO_FETCH", "1" if auto_fetch_enabled() else "0")
    env["PYTHONUNBUFFERED"] = "1"
    env.update({k: str(v) for k, v in (extra or {}).items() if v is not None})
    return env


def audio_stats(path: Path) -> dict:
    import numpy as np
    import soundfile as sf
    data, sr = sf.read(str(path), always_2d=True, dtype="float32")
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(data)))) if data.size else 0.0
    to_db = (lambda v: round(float(20 * np.log10(v)), 1) if v > 0 else None)
    return {"duration_s": round(len(data) / sr, 3), "sr": sr, "channels": data.shape[1],
            "peak_db": to_db(peak), "rms_db": to_db(rms)}


def run_script(script: Path, out_wav: Path, duration: float | None = None, cwd: Path | None = None,
               extra_env: dict | None = None, log=print) -> dict:
    """在宿主库环境里跑作曲 / 音效脚本;脚本必须写出 out_wav(或它自己声明的路径,经 CODE_AUDIO_OUT 传入)。"""
    script = script.resolve()
    if not script.is_file():
        raise CodeAudioError(f"脚本不存在:{script}")
    out_wav = out_wav.resolve()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    stale = out_wav.stat().st_mtime if out_wav.is_file() else None
    env = lib_env({"CODE_AUDIO_OUT": out_wav, "CODE_AUDIO_DURATION": duration, **(extra_env or {})})
    t0 = time.time()
    r = subprocess.run([sys.executable, "-m", "modules.codeaudio.audio_run", str(script), str(out_wav)],
                       cwd=str(cwd or script.parent), env=env, capture_output=True, text=True, timeout=SCRIPT_TIMEOUT_S)
    if r.stdout.strip():
        log(r.stdout.strip()[-2000:])
    if r.returncode:
        raise CodeAudioError(f"{script.name} 运行失败(退出码 {r.returncode}):{r.stderr.strip()[-1500:]}")
    if not out_wav.is_file() or (stale is not None and out_wav.stat().st_mtime <= stale and out_wav.stat().st_mtime < t0):
        raise CodeAudioError(f"{script.name} 跑完了但没有写出 {out_wav}(脚本要把结果写到环境变量 CODE_AUDIO_OUT 指的路径)")
    st = audio_stats(out_wav)
    if st["peak_db"] is None:
        raise CodeAudioError(f"{out_wav.name} 是全静音")
    credits = out_wav.with_name(out_wav.name + ".credits.json")
    st["credits"] = json.loads(credits.read_text()) if credits.is_file() else []
    st["seconds"] = round(time.time() - t0, 1)
    return st


def convert(src: Path, dst: Path):
    if src.resolve() == dst.resolve():
        return
    r = subprocess.run([ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *(
        ["-c:a", "libmp3lame", "-b:a", "256k"] if dst.suffix.lower() == ".mp3" else
        ["-c:a", "flac"] if dst.suffix.lower() == ".flac" else
        ["-c:a", "libopus", "-b:a", "192k"] if dst.suffix.lower() == ".opus" else []), str(dst)],
        capture_output=True, text=True)
    if r.returncode:
        raise CodeAudioError(f"转格式失败:{r.stderr[-400:]}")
