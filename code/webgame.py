#!/usr/bin/env python3
"""网页游戏工具链(docs/web_game.md)。

  webgame.py doctor  --project X                       自检浏览器、模板、本机游戏软件
  webgame.py init    --project X --engine canvas2d     生成可运行的灰盒骨架到 game/app
  webgame.py vendor  --project X                       按源码引用补齐第三方库
  webgame.py check | data | systems | assets --project X
  webgame.py build   --project X                       game/app → game/dist
  webgame.py test    --project X [--script game/qa/playtest.json] [--perf] [--view desktop|mobile]
  webgame.py package --project X                       game/dist → game/release/*.zip
  webgame.py dag init | apply-systems | expand --dimension level | show --project X
退出码:0 通过,1 不通过,2 用法错误。
"""
import argparse
import json
import os
import sys
from pathlib import Path

import _common  # noqa: F401  (仓库根与 modules/ 入 sys.path,必要时换宿主解释器)
from modules import webgame
from modules.webgame import WebGameError, dag, project


def _show(res: dict) -> int:
    for e in res.get("errors") or []:
        print(f"✗ {e}")
    for w in res.get("warnings") or []:
        print(f"! {w}")
    ok = res.get("ok", True)
    print(("通过 " if ok else "不通过 ") + json.dumps({k: v for k, v in res.items() if k not in ("errors", "warnings", "ok")}, ensure_ascii=False))
    return 0 if ok else 1


def doctor(base: Path) -> int:
    from modules import game_tools
    report = {"engines": list(webgame.ENGINES), "browser": "", "tools": []}
    errors = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            report["browser"] = "chromium " + b.version
            b.close()
    except Exception as e:  # noqa: BLE001
        errors.append(f"测试浏览器不可用:{str(e).splitlines()[0]}。运行 python3 -m playwright install chromium")
    report["tools"] = game_tools.status()
    webgame.write_json(base / "game/tech/toolchain.json", report)
    for t in report["tools"]:
        print(f"{'✓' if t['usable'] else '–'} {t['label']}:{t['version'] or t['reason']}")
    return _show({"ok": not errors, "errors": errors, "report": "game/tech/toolchain.json"})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=os.environ.get("GAMEAGENTS_PROJECT"))
    for n in ("doctor", "vendor", "check", "data", "systems", "assets", "build", "package"):
        sub.add_parser(n, parents=[common])
    p = sub.add_parser("init", parents=[common])
    p.add_argument("--engine", choices=webgame.ENGINES)
    p.add_argument("--title")
    p.add_argument("--lang")
    p = sub.add_parser("test", parents=[common])
    p.add_argument("--script")
    p.add_argument("--perf", action="store_true")
    p.add_argument("--view", action="append", choices=("desktop", "mobile"))
    p = sub.add_parser("dag", parents=[common])
    p.add_argument("action", choices=("init", "apply-systems", "expand", "show"))
    p.add_argument("--dimension", choices=tuple(dag.DIMENSIONS))
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if not a.project:
        ap.error("需要 --project")
    try:
        base = webgame.project_dir(a.project)
        if a.cmd == "doctor":
            return doctor(base)
        if a.cmd == "init":
            return _show(project.init(a.project, base, a.engine, a.title, a.lang))
        if a.cmd == "vendor":
            return _show({"files": project.vendor(base)})
        if a.cmd in ("check", "data", "systems", "assets"):
            fn = {"check": project.check, "data": project.check_data, "systems": project.check_systems, "assets": project.check_assets}[a.cmd]
            return _show(fn(base))
        if a.cmd == "build":
            return _show(project.build(base))
        if a.cmd == "package":
            return _show(project.package(base))
        if a.cmd == "test":
            from modules.webgame import smoke
            script = None
            if a.script:
                script = (base / a.script).resolve()
                if base.resolve() not in script.parents:
                    raise WebGameError("--script 必须在项目目录内")
            res = smoke.run(a.project, base, script, a.perf, a.view)
            for v in res["views"]:
                extra = f",帧时间 {v['frame_ms']}" if v.get("frame_ms") else ""
                print(f"{'✗' if v['problems'] else '✓'} {v['view']}:{v['steps']} 步,加载 {v.get('load_ms', '—')} ms{extra}")
                for x in v["problems"]:
                    print(f"  - {x}")
            return _show({"ok": res["ok"], "build": res["build"], "report": "game/qa/smoke.json"})
        if a.action == "init":
            return _show(dag.init(a.project, base, a.force))
        if a.action == "apply-systems":
            return _show(dag.apply_conditions(base))
        if a.action == "expand":
            if not a.dimension:
                ap.error("expand 需要 --dimension")
            return _show(dag.expand(base, a.dimension))
        return _show(dag.summary(dag._load(base)))
    except WebGameError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
