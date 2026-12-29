"""项目类型:目前只有网页游戏;创建、默认值、锁定、提示词和流程图。"""
import asyncio
import json
from pathlib import Path

import pytest

from services.runtime import core, project_types

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path / "projects")
    core.PROJECTS_DIR.mkdir()
    out = []

    async def fake_chat(body):
        out.append(body)
        return {"ok": True}

    async def no_op(*args, **kwargs):
        return {"ok": True}
    monkeypatch.setattr(core, "api_chat", fake_chat)
    monkeypatch.setattr(core, "_notify_settings_change", no_op)
    return out


def create(**body):
    return asyncio.run(core.api_projects_create(body))


def change_game(name, **block):
    from fastapi.testclient import TestClient
    from services.api.app import app
    return TestClient(app).post(f"/api/v1/projects/{name}/config", json={"game": block})


def test_registry_and_workflow_point_to_real_files():
    yaml = pytest.importorskip("yaml")
    assert list(project_types.TYPES) == ["web-game"] and project_types.DEFAULT == "web-game"
    for t in project_types.TYPES.values():
        assert (ROOT / t["workflow"]).is_file() and (ROOT / t["doc"]).is_file()
        doc = yaml.safe_load((ROOT / t["workflow"]).read_text(encoding="utf-8"))
        ids = [task["id"] for ph in doc["phases"] for task in ph["tasks"]]
        assert len(ids) == len(set(ids)) and ids[0] == t["first_node"]
        for ph in doc["phases"]:
            for task in ph["tasks"]:
                if task.get("agent"):
                    assert (ROOT / "agents" / task["agent"] / "SOUL.md").is_file(), task["id"]
    assert (ROOT / "docs/game_tools.md").is_file()


def test_create_writes_settings_inputs_and_dispatches(sent):
    create(name="hop", project_type="web-game", brief="狐狸送信", novel="第一章", game={"engine": "phaser", "scale": "standard", "orientation": "landscape"})
    base = core.PROJECTS_DIR / "hop"
    block = core.load_project_settings("hop")["project"]
    assert block == {"type": "web-game", "engine": "phaser", "scale": "standard", "platform": "both", "orientation": "landscape", "source": "novel"}
    assert "狐狸送信" in (base / "brief.md").read_text(encoding="utf-8")
    assert (base / "novel/original.txt").read_text(encoding="utf-8") == "第一章"
    assert len(sent) == 1 and "hop" in json.dumps(sent[0], ensure_ascii=False)


def test_defaults_without_story(sent):
    create(name="tiny", brief="点一下就跳")
    block = core.load_project_settings("tiny")["project"]
    assert (block["type"], block["engine"], block["scale"], block["source"]) == ("web-game", "auto", "small", "idea")


@pytest.mark.parametrize("body", [
    {"project_type": "film", "brief": "x"}, {"brief": ""}, {"brief": "x", "game": {"engine": "unreal"}}, {"brief": "x", "game": {"scale": "huge"}}])
def test_invalid_requests_leave_nothing_behind(sent, body):
    with pytest.raises(core.ServiceError) as e:
        create(name="bad", **body)
    assert e.value.status_code == 400
    assert not (core.PROJECTS_DIR / "bad").exists() and not sent


def test_deferred_init_dispatches_after_uploads(sent):
    create(name="later", brief="x", defer_init=True)
    assert not sent
    asyncio.run(core.api_projects_init("later"))
    assert len(sent) == 1


def test_engine_and_scale_lock_once_work_started(sent):
    create(name="lock", brief="x", game={"engine": "canvas2d"}, defer_init=True)
    base = core.PROJECTS_DIR / "lock"
    got = asyncio.run(core.api_projconfig_get("lock"))
    assert not got["project_locked"]
    (base / "game/app").mkdir(parents=True)
    (base / "game/app/game.json").write_text("{}")
    (base / "runs").mkdir(exist_ok=True)
    (base / "runs/dag.json").write_text('{"nodes": []}')
    got = asyncio.run(core.api_projconfig_get("lock"))
    assert set(got["project_locked"]) == {"engine", "scale"}
    for change in ({"engine": "phaser"}, {"scale": "full"}):
        assert change_game("lock", **change).status_code == 409
    assert change_game("lock", platform="mobile", type="film", source="novel").status_code == 200
    assert change_game("lock", platform="fridge").status_code == 400
    block = core.load_project_settings("lock")["project"]
    assert (block["platform"], block["type"], block["source"], block["engine"]) == ("mobile", "web-game", "idea", "canvas2d")


def test_unknown_saved_type_falls_back(tmp_path):
    assert project_types.resolve({"type": "film", "engine": "nope"}, tmp_path) == project_types.resolve({}, tmp_path)


def test_prompt_section_names_the_tool_chain():
    text = project_types.prompt_section({"engine": "threejs"}, "data/projects/demo", "demo")
    for part in ("Three.js", "code/webgame.py dag init --project demo", "game/dist/", "code/gametool.py status", "Godot"):
        assert part in text
