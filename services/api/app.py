from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from services.runtime import codeaudio_api, core, feishu, game_api, harness, media_push, netcheck, wechat, whatsapp

from . import __version__
from .runtime_bridge import install_runtime_store
from .schemas import (
    ApprovalAnswer,
    CapabilityResponse,
    HealthResponse,
    ProviderProbe,
)
from .state import RuntimeStore


ROOT = Path(__file__).resolve().parents[2]
STORE = RuntimeStore(core.RUNTIME_DIR / "runtime.sqlite3")
_bridge_installed = False
_shutdown_event: asyncio.Event | None = None


def request_shutdown() -> None:
    """Wake long-lived responses before Uvicorn starts draining connections."""
    if _shutdown_event is not None:
        _shutdown_event.set()


def _body(model: Any, **extra: Any) -> dict[str, Any]:
    return {**model.model_dump(exclude_none=True), **extra}


def _artifact_urls(value: Any, project: str) -> Any:
    slug = core.safe_slug(project)
    old, new = f"/projects/{slug}/", f"/api/v1/projects/{slug}/artifacts/"
    cut = len(old)

    # 前缀只算一次:预览接口一次返回几 MB、几十万个节点,逐节点重算 slug 在人物预览上要多花 0.2 秒
    def walk(item: Any) -> Any:
        if isinstance(item, str):
            return new + item[cut:] if item.startswith(old) else item
        if isinstance(item, dict):
            return {key: walk(sub) for key, sub in item.items()}
        if isinstance(item, list):
            return [walk(sub) for sub in item]
        return item

    return walk(value)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _bridge_installed, _shutdown_event
    _shutdown_event = asyncio.Event()
    if not _bridge_installed:
        install_runtime_store(STORE)
        _bridge_installed = True
    # 旧版升级一次性迁移:顶栏「语言模型」默认智能分配,按当前引擎完成各 Agent 设置
    try:
        core.migrate_agentmodel_smart_default()
    except Exception as error:  # noqa: BLE001
        print(f"[migrate] 智能分配默认策略迁移失败(忽略):{error}", flush=True)
    # 旧版升级一次性迁移:≤v1.0.20 的对话记忆布尔开关统一重置为缺省额度 16KB
    try:
        core.migrate_agent_memory_default()
    except Exception as error:  # noqa: BLE001
        print(f"[migrate] 对话记忆缺省额度迁移失败(忽略):{error}", flush=True)
    # 服务停机期间 DAG 可能被外部 Agent 更新；启动即补核对一次，不依赖自动运行开关。
    # ensure 只创建持久签字单，不会把人工 gate 自动置为 passed。
    for project_dir in sorted(core.PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir() or project_dir.name.startswith("."):
            continue
        try:
            await core.ensure_human_gate_approvals(project_dir.name)
        except Exception as error:  # noqa: BLE001
            print(f"[approval] 启动核对 {project_dir.name} 失败(忽略):{error}", flush=True)
    watchdog = asyncio.create_task(core.idle_watchdog())
    relays = [asyncio.create_task(m.relay_loop())
              for m in (wechat, feishu, whatsapp, media_push)]
    try:
        yield
    finally:
        request_shutdown()
        watchdog.cancel()
        for task in relays:
            task.cancel()
        await asyncio.gather(watchdog, *relays, return_exceptions=True)
        await core.shutdown_runtime()


app = FastAPI(
    title="GameAgents API",
    version=__version__,
    lifespan=lifespan,
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
)
api = APIRouter(prefix="/api/v1")


@app.exception_handler(core.ServiceError)
async def service_error_handler(_: Request, exc: core.ServiceError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@api.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse(version=__version__)


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _is_local_request(request: Request) -> bool:
    """请求是否来自本机:直连须回环地址;经 Web 代理转发时(代理恒为回环)再看代理
    覆写的 X-Forwarded-For(代理丢弃客户端自带的同名头,无法伪造)。"""
    host = request.client.host if request.client else ""
    if host not in _LOOPBACK_HOSTS:
        return False
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    return not forwarded or forwarded in _LOOPBACK_HOSTS


def _require_local(request: Request) -> None:
    if not _is_local_request(request):
        raise core.ServiceError(403, "local_only")


@api.get("/capabilities", response_model=CapabilityResponse, tags=["system"])
async def capabilities(request: Request) -> CapabilityResponse:
    return CapabilityResponse(local_backend=_is_local_request(request))


@api.get("/projects", tags=["projects"])
async def projects() -> list[str]:
    return await core.api_projects()


@api.get("/projects/overview", tags=["projects"])
async def projects_overview() -> dict[str, Any]:
    """顶栏项目选择弹窗:各项目类型 / 自动运行 / 运行中 Agent 数 / 最近更新 / 所属源项目(备份折叠)。"""
    return await core.api_projects_overview()


@api.get("/projects/disk", tags=["projects"])
async def projects_disk(names: str = "") -> dict[str, Any]:
    """顶栏项目选择弹窗:逗号分隔的项目目录磁盘占用(字节,缓存 10 分钟)。"""
    return await core.api_projects_disk(names)


@api.post("/projects", tags=["projects"])
async def create_project(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_create(body)


@api.post("/projects/import", tags=["projects"])
async def import_project(request: Request, filename: str = "", name: str = "") -> dict[str, Any]:
    """顶栏项目下拉「› 导入项目…」:请求体即 zip 原始字节,流式落盘后解压到 data/projects/<name>/。
    须注册在 /projects/{project} 之前,否则 "import" 会被当项目名路由到删除接口。"""
    return await core.api_projects_import(request.stream(), filename, name)


@api.post("/projects/{project}", tags=["projects"])
async def delete_project(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_delete(body)


@api.post("/projects/{project}/init", tags=["projects"])
async def init_project(project: str) -> dict[str, Any]:
    """以 defer_init 建出的项目:素材放好后派总制片初始化(只能调一次)。"""
    return await core.api_projects_init(project)


@api.post("/projects/{project}/copy", tags=["projects"])
async def copy_project(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_copy(body)


@api.get("/projects/{project}/copy", tags=["projects"])
async def copy_project_status(project: str) -> dict[str, Any]:
    return await core.api_projects_copy_status(project)


@api.get("/config/auto-backup", tags=["projects"])
async def auto_backup_get(project: str = "") -> dict[str, Any]:
    """版本管理页「自动备份」:全局开关 + 备份目录;带 project 时附该项目的打包状态与最近几份备份。"""
    return await core.api_auto_backup_get(project)


@api.post("/config/auto-backup", tags=["projects"])
async def auto_backup_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_auto_backup_set(body)


@api.post("/config/auto-backup/pick-dir", tags=["projects"])
async def auto_backup_pick_dir(body: dict[str, Any]) -> dict[str, Any]:
    """在服务所在电脑上弹系统「选择文件夹」窗口,返回 {path} 或 {cancelled: true}(只选不存)。"""
    return await core.api_auto_backup_pick_dir(body)


@api.get("/projects/{project}/brief", tags=["projects"])
async def get_brief(project: str) -> dict[str, Any]:
    return await core.api_brief_get(project)


@api.post("/projects/{project}/brief", tags=["projects"])
async def set_brief(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_brief_set(body)


@api.get("/projects/{project}/config", tags=["projects"])
async def get_project_config(project: str) -> dict[str, Any]:
    return await core.api_projconfig_get(project)


@api.post("/projects/{project}/config", tags=["projects"])
async def set_project_config(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projconfig_set({**body, "project": project})


@api.get("/projects/{project}/skills", tags=["projects"])
async def project_skills_get(project: str) -> dict[str, Any]:
    return await core.api_project_skills_get(project)


@api.get("/projects/{project}/skills/records", tags=["projects"])
async def project_skill_records(project: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    return await core.api_project_skill_records(project, offset, limit)


@api.post("/runs/{run_id}/task-context", tags=["automation"])
async def task_context(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_task_context(run_id, body)


@api.post("/runs/{run_id}/skills", tags=["automation"])
async def skill_report(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_skill_report(run_id, body)


@api.post("/projects/{project}/skills", tags=["projects"])
async def project_skills_set(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_project_skills_set(project, body)


@api.get("/projects/{project}/references", tags=["artifacts"])
async def references(project: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refs_list(project), project)


@api.get("/projects/{project}/novel", tags=["artifacts"])
async def novel_files(project: str) -> dict[str, Any]:
    """小说文本页:novel/ 下所有 .md 文件清单(正文按 url 经 artifacts 接口取)。"""
    return _artifact_urls(await core.api_novel_list(project), project)


@api.post("/projects/{project}/references", tags=["artifacts"])
async def upload_reference(
    project: str,
    request: Request,
    category: str = "style",
    filename: str = "",
) -> dict[str, Any]:
    data = await request.body()
    return _artifact_urls(
        await core.api_refs_upload(data, project, category, filename), project
    )


@api.post("/projects/{project}/references/note", tags=["artifacts"])
async def note_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_refs_note(body)


@api.post("/projects/{project}/references/delete", tags=["artifacts"])
async def delete_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_refs_delete(body)


@api.post("/projects/{project}/references/import", tags=["artifacts"])
async def import_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考文件页「🔎 图库」:把选中的一张图下载进 refs/<分类>/。{provider, id, category, note?, query?}"""
    return _artifact_urls(await core.api_refs_import({**body, "project": project}), project)


@api.post("/projects/{project}/references/generate", tags=["artifacts"])
async def generate_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考文件页「✨ 生成」:按页面顶部的图像模型出一张待选图。{prompt, category, aspect?, style?, discard?}"""
    return _artifact_urls(await core.api_refgen_start({**body, "project": project}), project)


@api.get("/projects/{project}/references/generate/{job}", tags=["artifacts"])
async def generate_reference_status(project: str, job: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refgen_status(project, job), project)


@api.post("/projects/{project}/references/generate/{job}/adopt", tags=["artifacts"])
async def adopt_generated_reference(project: str, job: str, body: dict[str, Any]) -> dict[str, Any]:
    """把生成好的图加入 refs/<分类>/。{category?}"""
    return _artifact_urls(await core.api_refgen_adopt({**body, "project": project, "job": job}), project)


@api.get("/projects/{project}/references/generate3d/options", tags=["artifacts"])
async def generate3d_options(project: str) -> dict[str, Any]:
    """参考文件页「🧊 3D 模型」→「✨ 生成」窗口的模型下拉(各渠道是否已配置、每个模型是否收多视图、默认模型)。"""
    return await core.api_refgen3d_options(project)


@api.post("/projects/{project}/references/generate3d/upload", tags=["artifacts"])
async def generate3d_upload(project: str, request: Request, filename: str = "") -> dict[str, Any]:
    """生成 3D 模型窗口里本地上传的参考图(请求体即图片字节),回项目内相对路径。"""
    data = await request.body()
    return _artifact_urls(await core.api_refgen3d_upload(data, project, filename), project)


@api.post("/projects/{project}/references/generate3d", tags=["artifacts"])
async def generate3d_start(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """按参考图生成 3D 模型(GLB 待选)。{images: {front, left?, back?, right?}, names?, provider?, model?, texture?, discard?}"""
    return _artifact_urls(await core.api_refgen3d_start({**body, "project": project}), project)


@api.get("/projects/{project}/references/generate3d/{job}", tags=["artifacts"])
async def generate3d_status(project: str, job: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refgen3d_status(project, job), project)


@api.post("/projects/{project}/references/generate3d/{job}/adopt", tags=["artifacts"])
async def generate3d_adopt(project: str, job: str, body: dict[str, Any]) -> dict[str, Any]:
    """把生成好的 GLB 加入 refs/models3d/。"""
    return _artifact_urls(await core.api_refgen3d_adopt({**body, "project": project, "job": job}), project)


@api.get("/projects/{project}/previews/{kind}", tags=["artifacts"])
async def preview(project: str, kind: str, ep: str = "") -> dict[str, Any]:
    handlers = {
        "characters": lambda: core.api_preview_characters(project),
        "props": lambda: core.api_preview_props(project),
        "creatures": lambda: core.api_preview_creatures(project),
        "scenes": lambda: core.api_preview_scenes(project),
        "worldview": lambda: core.api_preview_worldview(project),
        "defects": lambda: core.api_preview_defects(project),
        "music-library": lambda: core.api_preview_music_library(project),
        "workflow": lambda: core.api_preview_workflow(project),
        "design": lambda: game_api.preview_design(project),
        "play": lambda: game_api.preview_play(project),
        "assets": lambda: game_api.preview_assets(project),
    }
    if kind not in handlers:
        raise HTTPException(404, "unknown preview type")
    return _artifact_urls(await handlers[kind](), project)


@api.post("/projects/{project}/music-library/sync", tags=["artifacts"])
async def music_library_sync(project: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """音乐库页「同步入库」(2026-09-27):按各集 cue sheet 把没入库的 BGM 入库并重算使用记录;{ep?} 缺省 = 全部集。"""
    return _artifact_urls(await core.api_music_library_sync(project, body or {}), project)


# ---------------- 画板(2026-10-10,docs/image_canvas.md):/preview/canvas 的数据与动作 ----------------
@api.get("/projects/{project}/canvas", tags=["artifacts"])
async def canvas_get(project: str, file: str = "", kind: str = "", label: str = "", oid: str = "") -> dict[str, Any]:
    """画板页面数据:图片信息、全部历史版本、最终版、参考图托盘、进行中的任务、图像渠道清单、保真超分可选项。"""
    return _artifact_urls(await core.api_canvas_get(project, file, kind, label, oid), project)


@api.get("/projects/{project}/canvas/limits", tags=["artifacts"])
async def canvas_limits(project: str, file: str = "", version: str = "", provider: str = "", model: str = "") -> dict[str, Any]:
    """「放大」页:所选图像渠道 / 模型在这张图的画幅下能出多大(具体宽高 / 分辨率档 / 上限未知)。"""
    return await core.api_canvas_limits(project, file, version, provider, model)


@api.get("/projects/{project}/canvas/library", tags=["artifacts"])
async def canvas_library(project: str, q: str = "") -> dict[str, Any]:
    """「从项目库选」参考图的候选清单。"""
    return _artifact_urls(await core.api_canvas_library(project, q), project)


@api.get("/projects/{project}/canvas/impact", tags=["artifacts"])
async def canvas_impact(project: str, file: str = "") -> dict[str, Any]:
    """「设为最终版」之前的影响清单:谁在用这张图 + 提示代号。"""
    return await core.api_canvas_impact(project, file)


@api.post("/projects/{project}/canvas/edit", tags=["artifacts"])
async def canvas_edit(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「编辑」发送:圈选区域 + 文字 + 参考图 + 图像渠道 / 模型;经画板修图 Agent 整理提示词,或直接发送。"""
    return _artifact_urls(await core.api_canvas_edit(project, body), project)


@api.post("/projects/{project}/canvas/confirm", tags=["artifacts"])
async def canvas_confirm(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """待确认的提示词:确认后出图,或取消任务。"""
    return _artifact_urls(await core.api_canvas_confirm(project, body), project)


@api.post("/projects/{project}/canvas/upscale", tags=["artifacts"])
async def canvas_upscale(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「放大」:图像模型重绘放大 / 保真超分,结果进历史。"""
    return _artifact_urls(await core.api_canvas_upscale(project, body), project)


@api.post("/projects/{project}/canvas/motion", tags=["artifacts"])
async def canvas_motion(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「动图」:以当前查看的版本为首帧生成一段视频(或只让 Agent 看图写一段视频提示词)。"""
    return _artifact_urls(await core.api_canvas_motion(project, body), project)


@api.post("/projects/{project}/canvas/motion/delete", tags=["artifacts"])
async def canvas_motion_delete(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """从这张图的动图列表里删一段(挪进回收目录,不真删)。"""
    return _artifact_urls(await core.api_canvas_motion_delete(project, body), project)


@api.post("/projects/{project}/canvas/transform", tags=["artifacts"])
async def canvas_transform(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板非 AI 操作:裁剪 / 翻转 / 旋转 / 缩放,同样记为一个版本。"""
    return _artifact_urls(await core.api_canvas_transform(project, body), project)


@api.post("/projects/{project}/canvas/version", tags=["artifacts"])
async def canvas_version(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """历史版本:删除(挪进 trash)/ 圈外锁定的版本改用整图。"""
    return _artifact_urls(await core.api_canvas_version(project, body), project)


@api.post("/projects/{project}/canvas/adopt", tags=["artifacts"])
async def canvas_adopt(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「设为最终版」:固定路径的图写回原路径;分镜背景图登记为 <key>_revN 并改指引用它的分镜。"""
    return _artifact_urls(await core.api_canvas_adopt(project, body), project)


@api.post("/projects/{project}/canvas/refs", tags=["artifacts"])
async def canvas_ref(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考图托盘:从项目库选一张 / 改注释 / 移出托盘。"""
    return _artifact_urls(await core.api_canvas_ref(project, body), project)


@api.post("/projects/{project}/canvas/refs/upload", tags=["artifacts"])
async def canvas_ref_upload(request: Request, project: str, file: str = "", filename: str = "") -> dict[str, Any]:
    """参考图上传:请求体就是图片字节。"""
    data = await request.body()
    return _artifact_urls(await core.api_canvas_ref_upload(data, project, file, filename), project)


@api.post("/projects/{project}/game/{action}", tags=["game"])
async def game_job(project: str, action: str) -> dict[str, Any]:
    """试玩页的「重新构建 / 运行测试」;进度在 previews/play 的 job 字段。"""
    return await game_api.job(project, action)


@api.get("/config/game-tools", tags=["game"])
async def game_tools_get() -> dict[str, Any]:
    return await game_api.tools_get()


@api.post("/config/game-tools", tags=["game"])
async def game_tools_set(body: dict[str, Any]) -> dict[str, Any]:
    return await game_api.tools_set(body)


@api.post("/config/game-tools/test", tags=["game"])
async def game_tools_test(body: dict[str, Any]) -> dict[str, Any]:
    return await game_api.tools_test(body)


@api.get("/projects/{project}/artifacts/{artifact_path:path}", tags=["artifacts"])
async def artifact(project: str, artifact_path: str) -> FileResponse:
    base = core.PROJECTS_DIR / core.safe_slug(project)
    path = (base / artifact_path).resolve()
    try:
        path.relative_to(base.resolve())
    except ValueError as exc:
        raise HTTPException(400, "invalid artifact path") from exc
    if not path.is_file():
        raise HTTPException(404, "artifact not found")
    return FileResponse(path)


@api.get("/sfx-library/{sfx_path:path}", tags=["artifacts"])
async def sfx_library_file(sfx_path: str) -> FileResponse:
    """data/sfx/ 音效素材库文件(后期处理页音效点位随播用;只放音频)。"""
    base = (core.DATA_DIR / "sfx").resolve()
    path = (base / sfx_path).resolve()
    try:
        path.relative_to(base)
    except ValueError as exc:
        raise HTTPException(400, "invalid sfx path") from exc
    if not path.is_file() or path.suffix.lower() not in core.AUDIO_EXTS:
        raise HTTPException(404, "sfx not found")
    return FileResponse(path)


@api.get("/agents", tags=["agents"])
async def agents(refresh: bool = False) -> list[dict[str, Any]]:
    return await core.api_agents(refresh)


@api.get("/plugins", tags=["plugins"])
async def plugins() -> list[dict[str, Any]]:
    return await core.api_plugins()


@api.post("/plugins", tags=["plugins"])
async def install_plugin(request: Request) -> dict[str, Any]:
    return await core.api_plugins_upload(await request.body())


@api.post("/plugins/{name}", tags=["plugins"])
async def update_plugin(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_plugins_toggle(body)


@api.post("/plugins/{name}/delete", tags=["plugins"])
async def delete_plugin(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_plugins_delete(body)


@api.get("/agents/models", tags=["agents"])
async def agent_models() -> dict[str, Any]:
    return await core.api_agentmodels()


@api.post("/agents/models", tags=["agents"])
async def set_agent_model(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agentmodels_set(body)


@api.get("/agents/{agent:path}/soul", tags=["agents"])
async def agent_soul(agent: str) -> dict[str, Any]:
    return await core.api_soul(agent)


@api.get("/projects/{project}/agents/{agent:path}/messages", tags=["runs"])
async def history(project: str, agent: str, limit: int = 200, offset: int = 0) -> list[dict[str, Any]]:
    return await core.api_history(agent, project, limit, offset)


@api.get("/projects/{project}/studio/archives", tags=["runs"])
async def studio_archives(project: str) -> list[dict[str, Any]]:
    return await core.api_studio_archives(project)


@api.get("/projects/{project}/studio/handoff", tags=["runs"])
async def studio_handoff(project: str, lang: str = "zh") -> JSONResponse:
    return JSONResponse(await core.api_studio_handoff(project, lang), headers={"Cache-Control": "no-store"})


@api.get("/projects/{project}/studio/external", tags=["runs"])
async def external_progress(project: str) -> JSONResponse:
    base = core._proj_base(core.require_project_slug(project))
    snapshot = await asyncio.to_thread(harness.snapshot, core.RUNTIME_DIR, base)
    return JSONResponse(snapshot, headers={"Cache-Control": "no-store"})


@api.get("/projects/{project}/studio/tasks", tags=["runs"])
async def studio_tasks(project: str) -> dict[str, Any]:
    return await core.api_studio_tasks(project)


@api.get("/runs", tags=["runs"])
async def runs() -> list[dict[str, Any]]:
    return await core.api_runs()


@api.get("/projects/{project}/revisions", tags=["runs"])
async def revisions(project: str, limit: int = 100) -> list[dict[str, Any]]:
    """项目主创完成的修改记录,最新在前(runs/revisions/*.json)。"""
    return await core.api_revisions(project, limit)


@api.post("/runs", tags=["runs"])
async def create_run(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_chat(body)


@api.post("/runs/steer", tags=["runs"])
async def steer_run(body: dict[str, Any]) -> dict[str, Any]:
    """控制台 Ctrl+Enter 插话:追加进该 Agent 正在执行的任务(引擎不支持时并进排队单或照常新建)。"""
    return await core.api_steer(body)


@api.get("/runs/{run_id}", tags=["runs"])
async def run(run_id: str) -> dict[str, Any]:
    return await core.api_run(run_id)


@api.post("/runs/{run_id}/progress", tags=["runs"])
async def run_progress(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_run_progress(run_id, body)


@api.post("/runs/cancel", tags=["runs"])
async def cancel_runs() -> dict[str, Any]:
    return await core.api_stop_all()


@api.post("/runs/{run_id}/cancel", tags=["runs"])
async def cancel_run(run_id: str) -> dict[str, Any]:
    return await core.api_stop_run(run_id)


@api.get("/approvals", tags=["approvals"])
async def approvals() -> list[dict[str, Any]]:
    return await core.api_confirms()


@api.post("/approvals", tags=["approvals"])
async def create_approval(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_confirm_create(body)


@api.get("/approvals/{approval_id}", tags=["approvals"])
async def approval(approval_id: str) -> dict[str, Any]:
    return await core.api_confirm_get(approval_id)


@api.post("/approvals/{approval_id}/answer", tags=["approvals"])
async def answer_approval(approval_id: str, body: ApprovalAnswer) -> dict[str, Any]:
    return await core.api_confirm_answer(approval_id, _body(body))


@api.get("/config/generation", tags=["configuration"])
async def generation_config() -> dict[str, Any]:
    return await core.api_genconfig_get()


@api.get("/config/global-model", tags=["configuration"])
async def global_model() -> dict[str, Any]:
    return await core.api_globalmodel_get()


@api.post("/config/global-model", tags=["configuration"])
async def set_global_model(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_globalmodel_set(body)


@api.get("/config/video-model", tags=["configuration"])
async def video_model() -> dict[str, Any]:
    return await core.api_video_model_get()


@api.get("/config/image-model/{kind}", tags=["configuration"])
async def image_model(kind: str) -> dict[str, Any]:
    """预览页按类别单独选的图像渠道/模型(kind: sketch|scenes|panos|characters|creatures|props;空=跟随全局;panos=场景预览页「全景模型」)+ 各图像渠道配置状态。"""
    return await core.api_image_model_get(kind)


@api.post("/config/image-model/{kind}", tags=["configuration"])
async def set_image_model(kind: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_image_model_set(kind, body)


@api.get("/config/ui-prefs", tags=["configuration"])
async def ui_prefs() -> dict[str, Any]:
    return await core.api_uiprefs_get()


@api.post("/config/ui-prefs", tags=["configuration"])
async def set_ui_prefs(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_uiprefs_set(body)


@api.post("/config/generation", tags=["configuration"])
async def set_generation_config(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_genconfig_set(body)


@api.get("/engines/{engine}/availability", tags=["configuration"])
async def engine_availability(engine: str, request: Request) -> dict[str, Any]:
    out = await core.api_enginecheck(engine)
    out["local_backend"] = _is_local_request(request)   # 一键安装 / 登录只对本机开放
    return out


@api.post("/engines/{engine}/install", tags=["configuration"])
async def engine_install(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """一键安装执行引擎 CLI(官方安装脚本;mode=terminal 改为弹出终端运行)。仅本机。"""
    _require_local(request)
    return await core.api_engine_install(engine, body)


@api.get("/engines/{engine}/install", tags=["configuration"])
async def engine_install_status(engine: str) -> dict[str, Any]:
    return await core.api_engine_install_status(engine)


@api.post("/engines/{engine}/login", tags=["configuration"])
async def engine_login(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """弹出终端运行执行引擎 CLI 自己的登录命令。仅本机。"""
    _require_local(request)
    return await core.api_engine_login(engine)


@api.get("/engines/{engine}/version", tags=["configuration"])
async def engine_version_check(engine: str, request: Request, refresh: bool = False) -> dict[str, Any]:
    """执行引擎 CLI 本机版本 vs 官方最新版本(最新版本缓存 6 小时,refresh=true 重查)。"""
    out = await core.api_engine_version(engine, refresh)
    out["local_backend"] = _is_local_request(request)   # 一键更新只对本机开放
    return out


@api.post("/engines/{engine}/update", tags=["configuration"])
async def engine_update(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """一键更新执行引擎 CLI(该 CLI 自带的更新命令;mode=terminal 改为弹出终端运行)。仅本机。"""
    _require_local(request)
    return await core.api_engine_update(engine, body)


@api.get("/engines/{engine}/update", tags=["configuration"])
async def engine_update_status(engine: str) -> dict[str, Any]:
    return await core.api_engine_update_status(engine)


@api.get("/engines/pi/models", tags=["configuration"])
async def pi_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_pi_models(refresh)


@api.get("/engines/codex/models", tags=["configuration"])
async def codex_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_codex_models(refresh)


@api.get("/engines/kimi/models", tags=["configuration"])
async def kimi_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_kimi_models(refresh)


@api.get("/engines/opencode/models", tags=["configuration"])
async def opencode_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_opencode_models(refresh)


@api.get("/engines/grok/models", tags=["configuration"])
async def grok_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_grok_models(refresh)


@api.get("/engines/antigravity/models", tags=["configuration"])
async def antigravity_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_antigravity_models(refresh)


@api.get("/providers/openrouter/models", tags=["providers"])
async def openrouter_models(modality: str = "image", refresh: bool = False) -> dict[str, Any]:
    return await core.api_openrouter_models(modality, refresh)


@api.get("/providers/agentics/models", include_in_schema=False)
@api.get("/providers/gameagents/models", tags=["providers"])
async def gameagents_models(modality: str = "image", refresh: bool = False) -> dict[str, Any]:
    return await core.api_gameagents_models(modality, refresh)


@api.post("/providers/openrouter/test", tags=["providers"])
async def test_openrouter(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_openrouter(body.model_dump())


@api.post("/providers/comfyui/test", tags=["providers"])
async def test_comfyui(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_comfyui(body.model_dump())


@api.post("/providers/digital-human/test", tags=["providers"])
async def test_digital_human(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_digitalhuman(body.model_dump())


@api.post("/providers/worldlabs/test", tags=["providers"])
async def test_worldlabs(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_worldlabs(body.model_dump())


@api.post("/providers/hunyuan/test", tags=["providers"])
async def test_hunyuan(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_hunyuan(body.model_dump())


@api.post("/providers/tripo/test", tags=["providers"])
async def test_tripo(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › Tripo:{site: ai|cn, api_key} → 余额(credits)。"""
    return await core.api_test_tripo(body.model_dump())


@api.post("/providers/tencent3d/test", tags=["providers"])
async def test_tencent3d(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › 腾讯云:{site: cn|intl, api_key} → Key 能否通过 TokenHub 鉴权(不建任务)。"""
    return await core.api_test_tencent3d(body.model_dump())


@api.post("/providers/hunyuan3d/test", tags=["providers"])
async def test_hunyuan3d(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › 本地 Hunyuan3D:{base_url} → 核对 Hunyuan3D-2 api_server 接口。"""
    return await core.api_test_hunyuan3d(body.model_dump())


@api.post("/providers/runninghub/workflow", tags=["providers"])
async def rh_workflow_verify(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_rh_workflow_verify(body.model_dump())


@api.get("/comfy/workflows", tags=["providers"])
async def comfy_workflows() -> dict[str, Any]:
    return await core.api_comfy_workflows()


@api.get("/comfy/workflows/doc", tags=["providers"])
async def comfy_workflow_doc(name: str) -> dict[str, Any]:
    return await core.api_comfy_workflow_doc(name)


@api.get("/providers/deepagents/models", include_in_schema=False)
@api.get("/providers/gameagents/endpoint-models", tags=["providers"])
async def gameagents_endpoint_models(provider: str = "") -> dict[str, Any]:
    return await core.api_gameagents_endpoint_models(provider)


@api.post("/providers/deepagents/test", include_in_schema=False)
@api.post("/providers/gameagents/test", tags=["providers"])
async def test_gameagents(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_gameagents(body.model_dump())


@api.post("/providers/moderation/test", tags=["providers"])
async def test_moderation(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_moderation(body.model_dump())


@api.post("/providers/elevenlabs/voices", tags=["providers"])
async def elevenlabs_voices(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_elevenlabs_voices(body.model_dump())


@api.post("/providers/elevenlabs/voices/add", tags=["providers"])
async def add_elevenlabs_voice(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_elevenlabs_voice_add(body.model_dump())


@api.post("/providers/volcengine/speakers", tags=["providers"])
async def volcengine_speakers(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_volc_speakers(body.model_dump())


@api.get("/providers/rhapi/models", tags=["providers"])
async def rhapi_models(site: str = "ai", kind: str = "video", refresh: bool = False) -> dict[str, Any]:
    return await core.api_rhapi_models(site, kind, refresh)


@api.get("/providers/fal/models", tags=["providers"])
async def fal_models(kind: str = "video", q: str = "", refresh: bool = False) -> dict[str, Any]:
    return await core.api_fal_models(kind, q, refresh)


@api.post("/providers/openverse/search", tags=["providers"])
async def openverse_search(body: dict[str, Any]) -> dict[str, Any]:
    """音效 › Openverse 标签页「搜索测试」:{q, license?, source?, client_id?, client_secret?},缺项用已保存的配置。"""
    return await core.api_openverse_search(body)


@api.get("/stock/providers", tags=["providers"])
async def stock_providers() -> dict[str, Any]:
    """参考文件页「🔎 图库」的图源:Openverse 免 Key;Pexels / Pixabay 有 Key 才可用。"""
    return await core.api_stock_providers()


@api.post("/stock/test", tags=["providers"])
async def stock_test(body: dict[str, Any]) -> dict[str, Any]:
    """「存储与图库」页图库 Key 测试:{provider: pexels|pixabay, api_key?} → {ok, total}(真搜一次,不缓存)。"""
    return await core.api_stock_test(body)


@api.post("/stock/search", tags=["providers"])
async def stock_search(body: dict[str, Any]) -> dict[str, Any]:
    """{provider, q, page?, orientation?, kind?} → 一页图片(服务端代理,结果缓存 24 小时)。"""
    return await core.api_stock_search(body)


@api.post("/stock/translate", tags=["providers"])
async def stock_translate(body: dict[str, Any]) -> dict[str, Any]:
    """{text} → 英文检索关键词(GameAgents 引擎当前文本模型,每次调用计费按该渠道)。"""
    return await core.api_stock_translate(body)


@api.get("/codeaudio/packs", tags=["providers"])
async def codeaudio_packs() -> dict[str, Any]:
    """「生成模型」页代码作曲 / 代码音效:采样库状态(含下载进度)。"""
    return await asyncio.to_thread(codeaudio_api.packs_status)


@api.post("/codeaudio/packs/{name}/fetch", tags=["providers"])
async def codeaudio_pack_fetch(name: str) -> dict[str, Any]:
    """后台下载一个采样库(sha256 校验);完成发 SSE codeaudio_pack。"""
    return codeaudio_api.packs_fetch(name)


@api.delete("/codeaudio/packs/{name}", tags=["providers"])
async def codeaudio_pack_remove(name: str) -> dict[str, Any]:
    return await asyncio.to_thread(codeaudio_api.packs_remove, name)


@api.post("/codeaudio/demo/{kind}", tags=["providers"])
async def codeaudio_demo(kind: str) -> dict[str, Any]:
    """「试听」:跑内置示范脚本(与 Agent 写的脚本同一条链路),返回音频地址。"""
    return await asyncio.to_thread(codeaudio_api.audio_demo, kind)


@api.get("/codeaudio/demo/{kind}.wav", tags=["providers"])
async def codeaudio_demo_file(kind: str):
    return FileResponse(codeaudio_api.audio_demo_file(kind), media_type="audio/wav")


@api.post("/providers/minimax/voices", tags=["providers"])
async def minimax_voices(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_minimax_voices(body.model_dump())


@api.get("/resources", tags=["resources"])
async def resources(fresh: bool = False) -> dict[str, Any]:
    return await core.api_resources(fresh)


@api.get("/resources/usage", tags=["resources"])
async def usage() -> dict[str, Any]:
    return await core.api_usage()


@api.get("/resources/config", tags=["resources"])
async def resource_config() -> dict[str, Any]:
    return await core.api_resources_config_get()


@api.post("/resources/config", tags=["resources"])
async def set_resource_config(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_resources_config_set(body)


@api.get("/watchdog/policy", tags=["automation"])
async def watchdog_policy() -> dict[str, Any]:
    return await core.api_watchdog_threshold_get()


@api.post("/watchdog/policy", tags=["automation"])
async def set_watchdog_policy(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_watchdog_threshold_set(body)


@api.get("/config/agent-advanced", tags=["automation"])
async def agent_advanced_get() -> dict[str, Any]:
    return await core.api_agent_advanced_get()


@api.post("/config/agent-advanced", tags=["automation"])
async def agent_advanced_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_advanced_set(body)


@api.get("/config/skills", tags=["automation"])
async def skills_get(refresh: bool = False) -> dict[str, Any]:
    return await core.api_skills_get(refresh)


@api.get("/config/skills/text", tags=["automation"])
async def skills_text(id: str) -> dict[str, Any]:
    return await core.api_skills_text(id)


@api.post("/config/skills", tags=["automation"])
async def skills_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_skills_set(body)


@api.post("/config/skills/upload", tags=["automation"])
async def skills_upload(request: Request, agent: str, filename: str = "") -> dict[str, Any]:
    return await core.api_skills_upload(agent, await request.body(), filename)


@api.delete("/config/skills", tags=["automation"])
async def skills_delete(id: str) -> dict[str, Any]:
    return await core.api_skills_delete(id)


@api.get("/config/agent-tools", tags=["automation"])
async def agent_tools_get() -> dict[str, Any]:
    return await core.api_agent_tools_get()


@api.post("/config/agent-tools", tags=["automation"])
async def agent_tools_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_tools_set(body)


@api.get("/config/agent-tools/source", tags=["automation"])
async def agent_tools_source(id: str) -> dict[str, Any]:
    return await core.api_agent_tools_source(id)


@api.delete("/config/agent-tools", tags=["automation"])
async def agent_tools_delete(id: str) -> dict[str, Any]:
    return await core.api_agent_tools_delete(id)


@api.get("/config/concurrency", tags=["automation"])
async def agent_concurrency() -> dict[str, Any]:
    return await core.api_agent_concurrency_get()


@api.post("/config/concurrency", tags=["automation"])
async def set_agent_concurrency(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_concurrency_set(body)


@api.get("/config/agent-memory", tags=["automation"])
async def agent_memory() -> dict[str, Any]:
    return await core.api_agent_memory_get()


@api.post("/config/agent-memory", tags=["automation"])
async def set_agent_memory(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_memory_set(body)


@api.get("/config/nsfw", tags=["nsfw"])
async def nsfw_get() -> dict[str, Any]:
    return await core.api_nsfw_get()


@api.post("/config/nsfw", tags=["nsfw"])
async def nsfw_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_nsfw_set(body)


@api.get("/voice-input", tags=["voice-input"])
async def voice_input_get() -> dict[str, Any]:
    return await core.api_voice_input_get()


@api.post("/config/voice-input", tags=["voice-input"])
async def voice_input_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_voice_input_set(body)


@api.post("/voice-input/download", tags=["voice-input"])
async def voice_input_download(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_voice_input_download(body)


@api.post("/voice-input/transcribe", tags=["voice-input"])
async def voice_input_transcribe(request: Request, lang: str = "") -> dict[str, Any]:
    return await core.api_voice_input_transcribe(
        await request.body(), request.headers.get("content-type", ""), lang)


@api.get("/config/diagnostics", tags=["diagnostics"])
async def get_diagnostics_flags() -> dict[str, Any]:
    return await core.api_diagnostics_flags()


@api.post("/config/diagnostics", tags=["diagnostics"])
async def set_diagnostics(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_diagnostics_set(body)


@api.get("/issue-feedback", tags=["diagnostics"])
async def issue_feedback_list() -> dict[str, Any]:
    return await core.api_issue_feedback_get()


@api.get("/issue-feedback/{issue_id}/body", tags=["diagnostics"])
async def issue_feedback_body(issue_id: str) -> dict[str, Any]:
    return await core.api_issue_feedback_body(issue_id)


@api.post("/issue-feedback/{issue_id}/submitted", tags=["diagnostics"])
async def issue_feedback_submitted(issue_id: str) -> dict[str, Any]:
    return await core.api_issue_feedback_submitted(issue_id)


@api.post("/issue-feedback/publish", tags=["diagnostics"])
async def issue_feedback_publish() -> dict[str, Any]:
    return await core.api_issue_feedback_publish()


@api.get("/network/proxy", tags=["network"])
async def network_proxy() -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_proxy)


@api.post("/network/probe", tags=["network"])
async def network_probe(body: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_probe, body)


@api.post("/network/ip", tags=["network"])
async def network_ip(body: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_ip, body)


@api.get("/projects/{project}/watchdog", tags=["automation"])
async def watchdog(project: str) -> dict[str, Any]:
    return await core.api_watchdog_get(project)


@api.post("/projects/{project}/watchdog", tags=["automation"])
async def set_watchdog(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_watchdog_set(body)


@api.get("/projects/{project}/full-auto", tags=["automation"])
async def full_auto(project: str) -> dict[str, Any]:
    """全自动模式(工作流预览页勾选,按项目,默认关)。"""
    return await core.api_full_auto_get(project)


@api.post("/projects/{project}/full-auto", tags=["automation"])
async def set_full_auto(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """{enabled}:开启后签字卡由宿主代签、确认卡按默认项代答,Agent 按保证出片的标准自行决定各项选择。"""
    return await core.api_full_auto_set(project, body or {})


@api.post("/draw-sessions", tags=["storyboard"])
async def draw_session(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_draw_session(body)


@api.get("/draw-sessions/{token}", tags=["storyboard"])
async def draw_info(token: str) -> dict[str, Any]:
    return await core.api_draw_info(token)


@api.post("/draw-sessions/{token}", tags=["storyboard"])
async def submit_draw(token: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_draw_submit(token, body)


@api.get("/wechat/status", tags=["wechat"])
async def wechat_status() -> dict[str, Any]:
    return await wechat.api_wechat_status()


@api.post("/wechat/bind", tags=["wechat"])
async def wechat_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await wechat.api_wechat_bind_start()


@api.get("/wechat/bind", tags=["wechat"])
async def wechat_bind_poll(qrcode: str = "") -> dict[str, Any]:
    return await wechat.api_wechat_bind_poll(qrcode)


@api.post("/wechat/unbind", tags=["wechat"])
async def wechat_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await wechat.api_wechat_unbind()


@api.get("/feishu/status", tags=["feishu"])
async def feishu_status() -> dict[str, Any]:
    return await feishu.api_feishu_status()


@api.post("/feishu/bind", tags=["feishu"])
async def feishu_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_bind(body)


@api.post("/feishu/unbind", tags=["feishu"])
async def feishu_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_unbind()


@api.post("/feishu/settings", tags=["feishu"])
async def feishu_settings(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_settings(body)


@api.get("/whatsapp/status", tags=["whatsapp"])
async def whatsapp_status() -> dict[str, Any]:
    return await whatsapp.api_whatsapp_status()


@api.post("/whatsapp/bind", tags=["whatsapp"])
async def whatsapp_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await whatsapp.api_whatsapp_bind()


@api.post("/whatsapp/unbind", tags=["whatsapp"])
async def whatsapp_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await whatsapp.api_whatsapp_unbind()


@api.get("/events", tags=["events"])
async def events() -> StreamingResponse:
    queue = core.HUB.subscribe()
    shutdown = _shutdown_event or asyncio.Event()

    async def stream():
        try:
            yield 'data: {"type":"hello"}\n\n'
            while not shutdown.is_set():
                event_task = asyncio.create_task(queue.get())
                stop_task = asyncio.create_task(shutdown.wait())
                waiters = {event_task, stop_task}
                try:
                    done, _ = await asyncio.wait(
                        waiters, timeout=15,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    pending = {task for task in waiters if not task.done()}
                    for task in pending:
                        task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                if stop_task in done:
                    break
                if event_task in done:
                    event = event_task.result()
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                else:
                    yield ": ping\n\n"
        finally:
            core.HUB.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# 导演模式(minimax/h3-max/director,Fal WMA 实时 WebRTC):页面直连媒体,这里只代附 Key 转发信令 + 记账 + 收录像


app.include_router(api)


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
async def unknown_api(path: str) -> JSONResponse:
    return JSONResponse({"detail": f"Unknown API endpoint: /api/{path}"}, status_code=404)


def create_app() -> FastAPI:
    return app
