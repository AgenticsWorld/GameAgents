"""代码作曲 / 代码音效:Agent 写 Python 脚本,宿主用采样乐器与合成器渲染成音频,不调用音乐模型。

- audio.py      在宿主库环境里运行脚本、转格式(genmedia music / sfx --script 的实现)
- audio_run.py  子进程入口,跑完后写采样署名
- fetch.py      采样乐器库按需下载(固定版本,sha256 校验)
- lib/          采样器与音效合成器,来自 lemo-opuscar(MIT,github.com/lemomo-ai/lemo-opuscar);upstream.json 记版本与下载清单
- demo/         「生成模型」页的试听脚本

命令行 code/codeaudio.py;可用乐器见 lib/core/audio/INSTRUMENTS.md。
"""
from __future__ import annotations

import json
import os
import shutil
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = Path(__file__).resolve().parent
LIB_DIR = PKG / "lib"
CLI = ROOT / "code" / "codeaudio.py"
DATA_DIR = Path(os.environ.get("GAMEAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
CACHE_DIR = DATA_DIR / ".gameagents" / "codeaudio"
MIRROR = CACHE_DIR / "lemo"               # 下载的采样库,保持上游仓库布局
INSTRUMENTS_DIR = MIRROR / "core" / "audio" / "instruments"


class CodeAudioError(RuntimeError):
    """可预期的失败(脚本出错、没写输出、下载失败):命令行打印原因并以 1 退出。"""


@lru_cache(maxsize=1)
def upstream() -> dict:
    return json.loads((LIB_DIR / "upstream.json").read_text(encoding="utf-8"))


def ffmpeg() -> str:
    try:
        from modules.captions import ffmpeg_bin
        return ffmpeg_bin()
    except Exception:  # noqa: BLE001 — 精简环境里 captions 依赖不全时退回 PATH
        return shutil.which("ffmpeg") or "ffmpeg"
