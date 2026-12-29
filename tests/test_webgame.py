"""网页游戏工具链:骨架、检查、构建、打包、流程图和试玩服务。真实浏览器测试在缺 Chromium 时跳过。"""
import json
import urllib.error
import urllib.request
import zipfile

import pytest

from modules import webgame
from modules.webgame import WebGameError, dag, project, serve


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("GAMEAGENTS_DATA_DIR", str(tmp_path))
    b = tmp_path / "projects/hop"
    b.mkdir(parents=True)
    (b / "settings.json").write_text(json.dumps({"project": {"type": "web-game", "engine": "canvas2d", "scale": "small"}}))
    return b


@pytest.fixture
def built(base):
    project.init("hop", base)
    project.build(base)
    return base


@pytest.mark.parametrize("engine", webgame.ENGINES)
def test_every_template_checks_and_builds(base, engine):
    project.init("hop", base, engine)
    res = project.check(base)
    assert res["ok"], res
    project.build(base)
    info = json.loads((base / "game/dist/build.json").read_text())
    assert info["engine"] == engine and info["build"].startswith("0.1.0+")
    assert project.verify_dist(base)
    if engine == "canvas2d":
        assert not (base / "game/dist/vendor").exists()


def test_init_never_overwrites_a_game(built):
    main = built / "game/app/src/main.js"
    main.write_text(main.read_text() + "\n// mine\n")
    with pytest.raises(WebGameError):
        project.init("hop", built)
    assert "// mine" in main.read_text()


@pytest.mark.parametrize("code,word", [
    ("fetch('https://example.com/a.json');", "example.com"), ("import './missing.js';", "missing.js"), ("const k='AKIAABCDEFGHIJKLMNOP';", "main.js")])
def test_check_rejects_unsafe_or_broken_source(built, code, word):
    f = built / "game/app/src/main.js"
    f.write_text(code + "\n" + f.read_text())
    res = project.check(built)
    assert not res["ok"] and word in " ".join(res["errors"])
    with pytest.raises(WebGameError):
        project.build(built)


def test_same_source_gives_same_build_and_edits_change_it(built):
    first = json.loads((built / "game/dist/build.json").read_text())["build"]
    project.build(built)
    assert json.loads((built / "game/dist/build.json").read_text())["build"] == first
    f = built / "game/app/src/main.js"
    f.write_text(f.read_text() + "\n// tweak\n")
    project.build(built)
    assert json.loads((built / "game/dist/build.json").read_text())["build"] != first


def test_package_needs_a_passing_test_of_this_build(built):
    with pytest.raises(WebGameError):
        project.package(built)
    build = json.loads((built / "game/dist/build.json").read_text())["build"]
    webgame.write_json(built / "game/qa/smoke.json", {"build": build, "ok": True, "views": []})
    res = project.package(built)
    names = zipfile.ZipFile(built / "game/release" / res["file"]).namelist()
    assert "index.html" in names and not any(n.startswith("/") or ".." in n for n in names)
    (built / "game/dist/index.html").write_text("changed by hand")
    with pytest.raises(WebGameError):
        project.package(built)


def test_assets_need_source_and_licence(built):
    webgame.write_json(built / "game/assets/manifest.json", {"assets": [{"id": "A", "path": "assets/none.png", "source": "", "license": ""}]})
    res = project.check_assets(built)
    assert not res["ok"] and any("A" in e for e in res["errors"])


@pytest.mark.parametrize("scale,source", [("small", "idea"), ("standard", "idea"), ("full", "novel")])
def test_dag_matches_scale_and_source(base, scale, source):
    (base / "settings.json").write_text(json.dumps({"project": {"type": "web-game", "engine": "phaser", "scale": scale, "source": source}}))
    dag.init("hop", base)
    nodes = {n["id"]: n for n in json.loads((base / "runs/dag.json").read_text())["nodes"]}
    assert (nodes["p1-events"]["state"] == "skipped") is (source == "idea")
    human = {n["id"] for n in nodes.values() if n.get("human")}
    assert {"g4", "g7", "g8", "g9", "g13"} <= human
    for n in nodes.values():
        assert all(d in nodes for d in n.get("depends_on") or []), n["id"]
    with pytest.raises(WebGameError):
        dag.init("hop", base)


def test_dag_from_generated_file_is_valid(base):
    from services.runtime import dagcheck
    dag.init("hop", base)
    errors, _ = dagcheck.validate(json.loads((base / "runs/dag.json").read_text()))
    assert not errors


def _get(url, **headers):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=5) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_play_server_serves_only_the_game(built):
    srv = serve.PlayServer(projects=built.parent, host="127.0.0.1", port=0).start()
    try:
        root = f"http://127.0.0.1:{srv.port}"
        code, headers, body = _get(root + "/@play/hop/")
        assert code == 200 and b"<html" in body.lower() and "default-src" in headers["Content-Security-Policy"]
        for path in ("/@play/hop/../../settings.json", "/@play/hop/%2e%2e/%2e%2e/settings.json", "/@play/ghost/", "/settings.json"):
            assert _get(root + path)[0] in (400, 403, 404), path
        assert _get(root + "/@play/hop/", Host="evil.example")[0] in (400, 403, 404, 421)
    finally:
        srv.stop()


def test_real_browser_plays_the_template(built):
    pytest.importorskip("playwright")
    from modules.webgame import smoke
    try:
        res = smoke.run("hop", built, views=["desktop"])
    except Exception as e:  # noqa: BLE001
        if "Executable doesn't exist" in str(e):
            pytest.skip("Chromium is not installed")
        raise
    assert res["ok"], res
    assert res["views"][0]["shots"]
