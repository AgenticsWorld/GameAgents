"""The creator loads real task material without launching an external engine."""
import asyncio
import hashlib
import json

import pytest

from services.runtime import core, studio, task_context

SD25 = core.PROMPT_SKILL_SD25
SD20 = core.PROMPT_SKILL_SD20
PERFORMANCE = core.PERFORMANCE_SKILL_ID
DEV = "25-dev/game-developer"
ART = "27-art/prop-design"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(core, "USER_SKILLS_DIR", tmp_path / "skills")
    monkeypatch.setattr(core, "_SKILLS_CACHE", (0, []))
    monkeypatch.setattr(core, "STATE", {})
    monkeypatch.setattr(core, "RUNS", {})
    monkeypatch.setattr(core, "GENCONFIG_PATH", tmp_path / "genconfig.json")
    monkeypatch.setattr(core, "publish_run", lambda run: None)
    monkeypatch.setattr(core, "episode_parallel_setting", lambda: False)
    monkeypatch.delenv("GAMEAGENTS_SOUL_SLIM", raising=False)
    base = core.PROJECTS_DIR / "demo"
    (base / "runs").mkdir(parents=True)
    settings()
    return base


def settings(overrides=None):
    core.project_settings_path("demo").write_text(json.dumps({
        "prompt_skill": {"mode": "manual", "skill_id": SD25},
        "project_skills": {"overrides": overrides or {}},
    }))


def dag(project, *nodes):
    (project / "runs/dag.json").write_text(json.dumps({"nodes": nodes}))


def turn(task=studio.CHAT, message="继续", target=None, **extra):
    run = dict(id="ctx", agent=studio.CHAT, agent_name="主创", project="demo", task_role=task,
               execution_mode="single", status="running", created=1, message=message, target=target, **extra)
    core.init_skill_records(run)
    core.RUNS["ctx"] = run
    return run, core.build_role_prompt(task, "demo", target, run=run)


def test_continue_loads_ready_only_and_refreshes_queued_turn(project):
    dag(project, dict(id="w-ep01", agent=DEV, state="pending"),
        dict(id="g-ep01", human=True, state="pending", agent=ART),
        dict(id="p-ep01", state="pending", agent=ART, depends_on=["g-ep01"]),
        dict(id="p-ep02", state="pending", agent=ART))
    run, text = turn()
    assert run["loaded_roles"] == [DEV]
    assert core.load_soul(DEV) in text
    assert not run["_skill_records"] and core.load_soul(ART) not in text
    dag(project, dict(id="p-ep01", agent=ART, state="pending"))
    core.init_skill_records(run)
    assert run["loaded_roles"] == [ART]
    assert turn(message="查看项目状态")[0]["loaded_roles"] == []
    assert turn(message="看下p-ep01")[0]["loaded_roles"] == [ART]
    assert turn(message="检查一下", source="watchdog")[0]["loaded_roles"] == [ART]


def test_revision_includes_all_roles_and_respects_specific_target(project):
    run, text = turn(target=dict(kind="prop", agents=[DEV, "11-qa/game-qa"]))
    assert len(run["loaded_roles"]) == 3
    for aid in run["loaded_roles"]:
        assert core.load_soul(aid) in text
    for aid in (studio.CHAT, core.REVISER_ID):
        assert core.load_soul(aid) not in text
    run, text = turn(target=dict(kind="group_media", agents=[DEV]))
    assert run["loaded_roles"] == [DEV]


def test_runtime_endpoint_binds_new_roles_without_reset_or_dispatch(project):
    import httpx
    from services.api.app import app
    run, text = turn(message="核对工作流")
    assert "task_context.py --node" in text
    dag(project, dict(id="p8-code", agent=DEV), dict(id="g8", agent=ART, human=True))

    async def probe():
        url = "/api/v1/runs/ctx/task-context"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for body in ({"node": "g8"}, {"role": "../bad"}, {"role": DEV, "node": "g8"}, {"role": DEV, "ep": "../bad"}):
                assert (await client.post(url, json=body)).status_code in (400, 404)
            response = await client.post(url, json={"node": "p8-code"})
            assert response.status_code == 200, response.text
            assert core.load_soul(DEV) in response.json()["text"]
            assert run["task_role"] == studio.CHAT and list(core.RUNS) == ["ctx"]
            assert (await client.post(url, json={"role": ART})).status_code == 200
            run["status"] = "done"
            assert (await client.post(url, json={"role": DEV})).status_code == 409
    asyncio.run(probe())


def test_context_cli_read_in_pages(monkeypatch, capsys):
    monkeypatch.setattr(task_context, "post", lambda endpoint, args: json.dumps({"text": "首" * 6000 + "末"}))
    assert task_context.main(["--role", ART]) == 0
    assert "--offset 6000" in capsys.readouterr().out
    assert task_context.main(["--role", ART, "--offset", "6000"]) == 0
    assert "末" in capsys.readouterr().out


def test_plugin_soul_namespace_and_skill_resolve_from_enabled_plugin(project, monkeypatch):
    aid = "plugin-demo/writer"
    path = project.parent / "extension"
    role_dir = path / "agents" / aid
    skill_dir = role_dir / "skills/polish"
    skill_dir.mkdir(parents=True)
    (role_dir / "SOUL.md").write_text("# Plugin-specific writing instructions")
    (skill_dir / "SKILL.md").write_text("# Unique plugin editing instructions")
    plugin = dict(name="demo-plugin", description="", path=str(path), categories={"plugin-demo": "demo"},
                  agents=[dict(id=aid, dispatcher=False)], workflows=["workflow.yaml"], outputs_ns="demo-data")
    monkeypatch.setattr(core, "active_plugins", lambda: [plugin])
    monkeypatch.setattr(core, "_AGENTS_CACHE", (0, []))
    settings({aid + "/polish": True})
    run, text = turn(message="检查插件 plugin-demo/writer")
    assert run["loaded_roles"] == [aid] and run["_skill_bound_ids"] == [aid + "/polish"]
    assert str(role_dir / "SOUL.md") in text and core.load_soul(aid) in text
    assert str(skill_dir / "SKILL.md") in text and "Unique plugin editing instructions" in text
    assert "demo-data/" in text


def test_common_request_and_project_skill_isolation(project):
    settings({PERFORMANCE: True})
    run, text = turn(message="请继续生成道具图")
    assert run["loaded_roles"] == [ART] and not run["_skill_records"]
    assert core.load_soul(ART) in text and core.load_soul(DEV) not in text
    assert "专业规范索引" in text and "18-code-video/scene-coder" not in text
    assert not any(f"### 技能原文 {sid}" in text for sid in (SD25, PERFORMANCE))


@pytest.mark.parametrize("shape", ["tasks", "dict", "nodes"])
def test_old_dependencies_not_bypassed_when_resuming(project, shape):
    from services.runtime import dagcheck

    rows = [
        dict(id="prepare", state="blocked"),
        dict(id="export", state="pending", deps=["prepare"], agent=DEV),
        dict(id="sign", state="pending", human=True, deps=["prepare"], gate={"checkpoint": "GH3"}),
    ]
    if shape == "tasks":
        doc = {"tasks": [dict(task_id=row.pop("id"), **row) for row in rows]}
    elif shape == "dict":
        doc = {"nodes": {row["id"]: dict(row, id="stale") for row in rows}}
    else:
        doc = {"nodes": rows}
    path = project / "runs/dag.json"
    path.write_text(json.dumps(doc))
    before = path.read_bytes()
    assert core._dag_runnable("demo") == ([], [])
    assert not core._ready_human_gates("demo")
    assert turn()[0]["loaded_roles"] == []
    errors, warnings = dagcheck.validate(doc)
    assert not errors and any("deps" in w for w in warnings)
    assert dagcheck.ready_nodes(dagcheck.normalize_nodes(doc)[0]) == ([], [])
    view = core._preview_workflow("demo")
    assert view["nodes"][1]["depends_on"] == ["prepare"]
    assert view["nodes"][2]["checkpoint"] == "GH3"
    assert path.read_bytes() == before
    path.write_text(before.decode().replace('"blocked"', '"done"'))
    assert core._dag_runnable("demo") == (["export"], ["sign"])
    assert turn()[0]["loaded_roles"] == [DEV]
    assert asyncio.run(core.api_task_context("ctx", {"node": "export"}))["role"] == DEV
    assert core.revision_agents_for({"kind": "group_media", "agents": [DEV]}) == [DEV]


def test_archives_are_project_scoped_read_only_and_skip_truncated_lines(project, monkeypatch):
    monkeypatch.setattr(core, "CHATS_DIR", project.parent.parent / "chats")
    old = "00-orchestration/context"
    path = core.chat_path(old, "demo")
    path.write_text('{"text":"a"}\n{"text":"b"}\n{"partial":')
    core.chat_path(studio.CHAT, "demo").write_text('{"text":"main"}\n')
    core.chat_path("06-art/prop", "other").write_text('{"text":"private"}\n')
    assert [r["agent"] for r in asyncio.run(core.api_studio_archives("demo"))] == [old]
    assert asyncio.run(core.api_history(old, "demo", 1)) == [{"text": "b"}]
    assert asyncio.run(core.api_history(old, "demo", 1, 1)) == [{"text": "a"}]
    assert asyncio.run(core.api_history(studio.CHAT, "demo")) == [{"text": "main"}]
    assert path.read_text().endswith('{"partial":')
    assert not core.RUNS


def test_old_approval_project_inferred_guards_kept_and_duplicate_scoped(project, monkeypatch):
    monkeypatch.setattr(core, "CONFIRMS", {})
    monkeypatch.setattr(core, "notify_user", lambda *a: None)
    monkeypatch.setattr(core.HUB, "publish", lambda *_: None)
    core.RUNS["old"] = dict(id="old", project="demo", agent="06-art/prop", status="done")
    dag(project, dict(id="g8", state="pending", human=True))
    args = dict(kind="sign", question="GH3", gate_id="g8")
    key = asyncio.run(core.api_confirm_create(dict(args, parent="old")))["confirm_id"]
    card = core.CONFIRMS[key]
    card.pop("project")
    card.pop("checkpoint", None)
    assert core.confirm_public(card)["project"] == "demo"
    other = project.parent / "other"
    (other / "runs").mkdir(parents=True)
    dag(other, dict(id="g8", state="pending", human=True))
    assert asyncio.run(core.api_confirm_create(dict(args, project="other")))["confirm_id"] != key

    from services.runtime import game_api
    monkeypatch.setattr(game_api, "sign_guard", lambda proj, code: "hold" if (proj, code) == ("demo", "GH3") else "")
    with pytest.raises(core.ServiceError, match="hold"):
        asyncio.run(core.api_confirm_answer(key, {"answer": "签字"}))
    assert card["answer"] is None


def test_old_revisions_provided_on_continue_without_consuming_on_read(project):
    path = project / "runs/revisions/rev1.json"
    path.parent.mkdir()
    path.write_text(json.dumps(dict(id="rev1", status="done", target=dict(kind="prop", id="P1"),
                                    record={"dirty_nodes": ["p7"]}, rerun_downstream=False)))
    assert "runs/revisions/rev1.json" in turn()[1]
    assert "runs/revisions/rev1.json" not in turn(message="查看制作状态")[1]
    assert not json.loads(path.read_text()).get("consumed")


def test_handoff_reads_legacy_frontier_without_dispatch(project, monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.app import app

    monkeypatch.setattr(core, "DATA_DIR", project.parent.parent)
    monkeypatch.setattr(core, "RUNTIME_DIR", project.parent.parent / "runtime with spaces")
    monkeypatch.setenv("GAMEAGENTS_API_TOKEN", "private-token")
    (project / "brief.md").write_text("private-brief")
    (project / "settings.json").write_text(json.dumps({"project": {"type": "code-video"}}))
    path = project / "runs/dag.json"
    path.write_text(json.dumps({"tasks": [
        dict(task_id="old", state="done"), dict(task_id="work-ep01", state="pending", deps=["old"]),
        dict(task_id="gate-ep01", state="pending", human=True, deps=["old"]),
        dict(task_id="later-ep01", state="pending", deps=["gate-ep01"]),
        dict(task_id="held-ep02", state="pending"), dict(task_id="paused", state="blocked"),
        dict(task_id="bad\nprivate-command", state="pending"),
    ]}))
    before = path.read_bytes()
    client = TestClient(app)
    url = "/api/v1/projects/demo/studio/handoff"
    response = client.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["path"] == str(project.resolve().as_posix()) and not data["busy"] and not data["automatic"]
    text = data["prompt"]
    for value in ("work-ep01", "gate-ep01", "agents/workflow.yaml", "docs/web_game.md",
                  "task_context.py --project=demo", "dagcheck.py --project=demo --frontier", "runtime with spaces"):
        assert value in text
    for value in ("held-ep02", "later-ep01", "paused", "private-token", "private-brief", "private-command"):
        assert value not in text
    assert not core.RUNS
    core.RUNS["busy"] = dict(project="other", status="running")
    assert not client.get(url).json()["busy"]
    core.RUNS["busy"] = dict(project="demo", status="queued")
    core.STATE["watchdog"] = {"demo": True}
    refreshed = client.get(url + "?lang=en").json()
    assert refreshed["busy"] and refreshed["automatic"] and "Awaiting sign-off" in refreshed["prompt"]
    assert path.read_bytes() == before and list(core.RUNS) == ["busy"] and core.STATE["watchdog"]["demo"]
    assert client.get(url.replace("demo", "ghost")).status_code == 404
    assert client.get(url.replace("demo", "bad.name")).status_code == 400
    assert not (project.parent / "ghost").exists()


def test_handoff_without_or_with_broken_dag(project):
    def prompt():
        return asyncio.run(core.api_studio_handoff("demo", "zh"))["prompt"]

    assert "尚无 DAG" in prompt()
    (project / "runs/dag.json").write_text("{")
    assert "勿覆盖" in prompt()


def test_external_context_loads_project_and_node_offline(project, monkeypatch, capsys):
    monkeypatch.setattr(task_context, "post", lambda *args: pytest.fail("must not post to the console"))
    monkeypatch.setattr(core, "persist_skill_records", lambda *args: pytest.fail("must not create a ledger"))
    dag(project, dict(id="p7", state="pending", agent=ART),
        dict(id="sign", state="pending", human=True, agent=ART))
    (project / "brief.md").write_text("Read this locally.")
    core.STATE["full_auto"] = {"demo": True}
    text = core.external_task_context("demo", {})
    assert "Read this locally." in text and "task_context.py --project=demo --node" in text
    assert "skill_report.py" not in text and "## 全自动模式" not in text
    material = core.external_task_context("demo", {"node": "p7"})
    assert core.load_soul(ART) in material
    assert task_context.main(["--project=demo", "--node", "p7"]) == 0
    assert "专业规范 0–" in capsys.readouterr().out
    assert task_context.main(["--project=demo", "--node", "p7", "--offset", "1000"]) == 0
    assert material[1000:1200] in capsys.readouterr().out
    for args in (["--project=demo", "--node", "sign"], ["--project=demo", "--role", "../bad"],
                 ["--project=ghost"], ["--project=../demo"]):
        assert task_context.main(args) == 1
    assert not core.RUNS and not (project.parent / "ghost").exists()


def test_external_live_progress_artifacts_and_media(project, monkeypatch, capsys):
    from fastapi.testclient import TestClient
    from modules import studio_tasks
    from services.api.app import app

    monkeypatch.setattr(core, "RUNTIME_DIR", project.parent.parent / "runtime")
    monkeypatch.setattr(core, "DATA_DIR", project.parent.parent)
    client = TestClient(app)
    url = "/api/v1/projects/demo/studio"
    response = client.get(url + "/handoff").json()
    env, _ = json.JSONDecoder().raw_decode(response["prompt"][response["prompt"].index("{\n"):])
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert "--report running" in response["prompt"]
    assert client.get(url + "/external").json()["session"] is None
    (project / "old.md").write_text("before this session")
    dag(project, dict(id="work", agent=DEV, state="running", run_id=env["GAMEAGENTS_RUN_ID"]))
    args = ["--project=demo"]
    assert task_context.main(args + ["--node", "work"]) == 0
    capsys.readouterr()
    assert not core._preview_workflow("demo")["nodes"][0]["needs_review"]
    assert task_context.main(args + ["--report", "running", "--note", "制作中"]) == 0
    (project / "story").mkdir()
    (project / "story/ep01.md").write_text("unpublished")
    (project / "story/.private.json").write_text("private")
    (project / "story/incomplete.tmp").write_text("temp")
    (project / "story/untrusted.html").write_text("unsafe")
    (project / "runs/work").mkdir()
    (project / "runs/work/result.json").write_text('{"status":"completed"}')
    live = client.get(url + "/external").json()
    assert live["session"]["node"] == "work" and live["session"]["note"] == "制作中"
    assert {f["path"] for f in live["files"]} == {"story/ep01.md", "runs/work/result.json"}
    assert "unpublished" not in str(live)
    assert client.get("/api/v1/projects/demo/artifacts/story/ep01.md").text == "unpublished"
    assert client.get(url + "/handoff").json()["external_id"] == env["GAMEAGENTS_RUN_ID"]
    (project.parent / "other").mkdir()
    assert client.get(url.replace("demo", "other") + "/external").json()["session"] is None
    assert client.get(url.replace("demo", "ghost") + "/external").status_code == 404

    @studio_tasks.track("image")
    def image(prompt, output):
        assert client.get(url + "/tasks").json()["counts"]["running"] == 1
        assert not client.get(url + "/handoff").json()["busy"]  # own media job

    image("private", "story/image.png")
    assert client.get(url + "/tasks").json()["counts"]["done"] == 1
    dag(project, dict(id="work", agent=DEV, state="done", run_id=env["GAMEAGENTS_RUN_ID"]))
    assert task_context.main(args + ["--report", "done"]) == 0
    final = client.get(url + "/external").json()
    assert final["session"]["status"] == "done" and final["dag"] != live["dag"]
    assert len(final["files"]) == 2 and not core.RUNS
    assert client.get(url + "/handoff").json()["external_id"] is None


def test_external_stale_conflicts_and_corrupt_records(project, monkeypatch):
    from services.runtime import harness
    runtime = project.parent.parent / "runtime"
    monkeypatch.setattr(core, "RUNTIME_DIR", runtime)
    monkeypatch.setenv("GAMEAGENTS_PROJECT", "demo")
    monkeypatch.setenv("GAMEAGENTS_RUN_ID", "123456abcdef")
    harness.report(runtime, project, "running", "work")
    dag(project, dict(id="work", agent=DEV, state="running", run_id="123456abcdef"))
    monkeypatch.setenv("GAMEAGENTS_RUN_ID", "112233445566")
    with pytest.raises(ValueError):
        harness.report(runtime, project, "running")
    record = runtime / "external/demo/current.json"
    data = json.loads(record.read_text())
    data["updated"] -= harness.SILENCE + 1
    record.write_text(json.dumps(data))
    assert harness.snapshot(runtime, project)["session"]["status"] == "stale"
    assert core._preview_workflow("demo")["nodes"][0]["needs_review"]
    harness.report(runtime, project, "running")
    for status in ("waiting", "error"):
        harness.report(runtime, project, status)
        assert harness.snapshot(runtime, project)["session"]["status"] == status
    for corrupt in ("{", json.dumps(dict(data, id="../bad")), json.dumps(dict(data, node=[]))):
        record.write_text(corrupt)
        assert harness.snapshot(runtime, project)["session"] is None
