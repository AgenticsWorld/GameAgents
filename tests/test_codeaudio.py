"""代码作曲 / 代码音效:脚本渲染、试听、采样库状态、默认渠道。不下载任何采样库。"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from modules import codeaudio, genmedia
from modules.codeaudio import fetch

ROOT = Path(__file__).resolve().parents[1]
SCORE = """
import os, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.environ['LIB'])
from core.audio import sfx
d = float(os.environ.get('CODE_AUDIO_DURATION') or 1.5)
t = np.arange(int(sfx.SR * d)) / sfx.SR
x = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
sf.write(os.environ['CODE_AUDIO_OUT'], np.stack([x, x], 1), sfx.SR)
"""


@pytest.fixture
def config(tmp_path, monkeypatch):
    p = tmp_path / "genconfig.json"
    p.write_text(json.dumps({"music": {"provider": "code", "code": {"auto_fetch": False}}, "sfx": {"provider": "code"}}))
    monkeypatch.setenv("GAMEAGENTS_CONFIG_PATH", str(p))
    monkeypatch.setattr(genmedia, "CONFIG_PATH", p)
    script = tmp_path / "score.py"
    script.write_text(SCORE)
    return script


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_music_and_sfx_from_script(tmp_path, config):
    out = genmedia.generate_music("test", str(tmp_path / "m.mp3"), duration_s=1.2, script=str(config))
    meta = json.loads((tmp_path / "m.meta.json").read_text(encoding="utf-8"))["music"]
    assert Path(out).is_file() and meta["provider"] == "code" and meta["audio"]["duration_s"] == 1.2
    outs = genmedia.generate_sfx("click", str(tmp_path / "fx.wav"), script=str(config))
    assert Path(outs[0]).is_file()
    with pytest.raises(RuntimeError, match="--script"):
        genmedia.generate_music("test", str(tmp_path / "x.wav"))
    config.write_text("raise SystemExit('oops')")
    with pytest.raises(RuntimeError, match="oops"):
        genmedia.generate_music("test", str(tmp_path / "x.wav"), script=str(config))


def test_demo_and_packs_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.app import app
    monkeypatch.setattr(codeaudio, "CACHE_DIR", tmp_path)
    client = TestClient(app)
    packs = client.get("/api/v1/codeaudio/packs").json()["packs"]
    assert len(packs) == 5 and all(p["kind"] == "instruments" and p["size"] for p in packs)
    res = client.post("/api/v1/codeaudio/demo/sfx")
    assert res.status_code == 200, res.text
    audio = client.get(res.json()["url"])
    assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
    assert client.post("/api/v1/codeaudio/demo/nope").status_code == 404
    assert client.post("/api/v1/codeaudio/packs/nope/fetch").status_code == 404


def test_cli_lists_packs():
    r = subprocess.run([sys.executable, "code/codeaudio.py", "packs"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and len(r.stdout.splitlines()) == len(fetch.packs())


@pytest.mark.parametrize("client_version, want", [("", "code"), ("1.0.40", "gameagents")])
def test_default_music_provider(tmp_path, client_version, want):
    env = {**os.environ, "GAMEAGENTS_DATA_DIR": str(tmp_path / "data"), "GAMEAGENTS_CLIENT_VERSION": client_version}
    env.pop("GAMEAGENTS_RUNTIME_DIR", None)
    out = subprocess.run([sys.executable, "-c", "from services.runtime import core; from modules import genmedia;"
                          "print(core.DEFAULT_GENCONFIG['music']['provider'], genmedia.MUSIC_DEFAULT_PROVIDER, core.DEFAULT_GENCONFIG['sfx']['provider'])"],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert out.stdout.split() == [want, want, "code"], out.stderr
