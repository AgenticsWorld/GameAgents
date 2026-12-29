"""项目类型:新建项目向导第一步选择,决定项目走哪条流程 DAG。

目前只有一种:web-game(网页游戏),DAG 为 agents/workflow.yaml,由 code/webgame.py dag 实例化。
新增类型时在 TYPES 加一条,并提供对应的工作流文件和建项目设置。
类型存 settings.json#project.type,建项目时写定,之后不可改;缺失时按默认类型处理。
"""
from __future__ import annotations

from pathlib import Path

DEFAULT = "web-game"
# 影视类型的标识。GameAgents 不提供这个类型,只供共用模块判断「这是影视专用逻辑」时比较。
FILM = "film"

TYPES: dict[str, dict] = {
    "web-game": {
        "label": "网页游戏", "icon": "🎮", "workflow": "agents/workflow.yaml", "doc": "docs/web_game.md",
        "gates": "GH0–GH5", "first_node": "p0-init",
    },
}

ENGINE_LABELS = {"auto": "由架构师决定", "canvas2d": "Canvas 2D(轻量 2D)", "phaser": "Phaser 3(2D 引擎)", "threejs": "Three.js(3D)"}
SCALE_LABELS = {"small": "小游戏(一个核心机制,3–5 关或无尽)", "standard": "标准(多系统、任务与分支)", "full": "完整(另加动态难度等)"}
PLATFORM_LABELS = {"both": "桌面和手机", "desktop": "桌面浏览器", "mobile": "手机浏览器"}
ORIENTATION_LABELS = {"any": "横竖屏都支持", "landscape": "横屏", "portrait": "竖屏"}
SOURCE_LABELS = {"idea": "从创意开始", "novel": "由小说 / 世界观改编"}


def normalize(value) -> str:
    v = str(value or "").strip()
    return v if v in TYPES else DEFAULT


def infer(project_dir: Path) -> str:
    return DEFAULT


def settings(block, strict: bool = True) -> dict:
    """建项目时的游戏设置;strict 时非法值抛 ValueError。"""
    from modules import webgame
    return webgame.settings(block, strict=strict)


def resolve(saved, project_dir: Path) -> dict:
    """settings.json#project 段规范化:{"type", engine, scale, platform, source, orientation}。"""
    block = saved if isinstance(saved, dict) else {}
    return {"type": normalize(block.get("type")), **settings(block, strict=False)}


def label(type_id: str) -> str:
    return TYPES[normalize(type_id)]["label"]


def describe(block: dict) -> list[tuple[str, str]]:
    b = settings(block, strict=False)
    return [("引擎", ENGINE_LABELS[b["engine"]]), ("规模", SCALE_LABELS[b["scale"]]), ("平台", PLATFORM_LABELS[b["platform"]]),
            ("屏幕方向", ORIENTATION_LABELS[b["orientation"]]), ("来源", SOURCE_LABELS[b["source"]])]


def prompt_section(block: dict, proj_rel: str, project: str) -> str:
    """提示词里的项目类型与工具链。"""
    t = TYPES[normalize((block or {}).get("type"))]
    b = settings(block, strict=False)
    lines = [f"\n\n## 项目类型:{t['label']}",
             f"- 流程 DAG `{t['workflow']}`,工具链说明 `{t['doc']}`,本机游戏软件说明 `docs/game_tools.md`"]
    lines += [f"- {k}:{v}(`{key}`)" for (k, v), key in zip(describe(b), (b["engine"], b["scale"], b["platform"], b["orientation"], b["source"]))]
    lines += [
        f"- `runs/dag.json` 由宿主生成:`python3 code/webgame.py dag init --project {project}`,之后用 `dag apply-systems` 与 `dag expand`,不手写节点",
        f"- 游戏源码在 {proj_rel}/game/app/。改完依次运行 `python3 code/webgame.py check|build|test --project {project}`,"
        "全部通过后用户才能在「试玩」页看到新版本;game/dist/ 只由 build 生成",
        "- 本机 Blender / Unreal / Unity / Godot:先看 `python3 code/gametool.py status`,可用才用;没装或被用户关闭时换不依赖它的做法,不自行安装",
    ]
    return "\n".join(lines)
