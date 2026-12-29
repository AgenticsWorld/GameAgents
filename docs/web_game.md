# 网页游戏:工具链说明

网页游戏项目的源码是原生 ES 模块,不需要打包器,也不需要安装 Node.js。所有命令都从 `code/webgame.py` 进入,项目名用 `--project <slug>` 传入,也可以用环境变量 `GAMEAGENTS_PROJECT`。

退出码:`0` 通过,`1` 不通过,`2` 用法错误。

## 三种引擎

| 引擎 | 适合 | 运行库 |
|---|---|---|
| `canvas2d` | 规则简单、体积要小的 2D 游戏 | 无 |
| `phaser` | 需要物理、瓦片地图、动画和粒子的 2D 游戏 | Phaser 3,随程序附带 |
| `threejs` | 3D 游戏 | Three.js r170,随程序附带 |

建项目时选「由架构师决定」的,由 `25-dev/web-game-architect` 在技术架构阶段选定,写进 `game/tech/architecture.md`。骨架建好后不能在设置里换引擎。

## 目录

```
game/
├── app/            源码,只有这里手写
│   ├── index.html
│   ├── game.json   id、title、version、engine
│   ├── src/        代码
│   ├── data/       数值和关卡数据
│   ├── assets/     图片、模型、音频、字体
│   └── vendor/     第三方库,由 webgame.py 放入
├── dist/           build 的结果,不手改
├── qa/             playtest.json、smoke.json、report.json、shots/
└── release/        package 的结果
```

## 常用流程

```bash
python3 code/webgame.py doctor  --project demo
python3 code/webgame.py init    --project demo --engine canvas2d --title "小狐狸送信"
python3 code/webgame.py check   --project demo
python3 code/webgame.py build   --project demo
python3 code/webgame.py test    --project demo
python3 code/webgame.py package --project demo
```

- `doctor` 检查测试浏览器和本机游戏软件,写 `game/tech/toolchain.json`。
- `init` 生成可以直接玩的灰盒骨架。`game/app` 已有内容时拒绝执行,不会覆盖。
- `vendor` 按源码的引用补齐第三方库。新引用了 `three/addons/…` 之后运行一次。
- `check` 做静态检查,`build` 之前会自动再查一次。
- `build` 把 `game/app` 复制成 `game/dist`,写 `build.json`。同样的源码得到同样的版本号,例如 `0.1.0+3fa9c1d27b40`。
- `test` 用真实的 Chromium 打开构建产物,结果写 `game/qa/smoke.json`,截图放 `game/qa/shots/`。
- `package` 只打包「当前构建、且测试通过」的那一份,生成 zip 和 `release.json`。构建后手改过 `dist` 会被拒绝。

首次使用需要安装测试浏览器:

```bash
python3 -m playwright install chromium
```

## check 查什么

- 引用的脚本、图片、音频和数据文件都存在,大小写一致。
- 不请求外部网址,不含密钥,不使用符号链接。
- 文件名只用英文字母、数字和 `-` `_` `.`。
- `game.json` 字段齐全,版本号是 `主.次.修订`。
- 源码里有 `window.__GAME__` 契约。
- 单个文件超过 25 MB 时不通过,总体积超过 50 MB 时提示。

另外三个检查各管一块:

| 命令 | 查什么 |
|---|---|
| `data` | `game/` 下的策划 JSON:能解析、ID 不重复、地图尺寸对得上、解锁条件引用的关卡存在 |
| `systems` | `game/systems/architecture.json` 里启用了哪些系统;小游戏启用太多时提示 |
| `assets` | `game/assets/manifest.json` 与 `game/app/assets` 互相对得上,每条都有来源和授权,图片不超过 4096 像素 |

## `window.__GAME__` 契约

「试玩」页和浏览器测试都通过它读取状态和控制游戏。骨架里的 `src/core/contract.js` 已经实现,改代码时不要删字段。

| 成员 | 含义 |
|---|---|
| `version` | 版本号 |
| `ready` | 素材载入完、可以开始时变成 `true`;30 秒内没有变就算测试失败 |
| `scene` | 当前场景名,如 `menu`、`play`、`over` |
| `paused` | 是否暂停 |
| `state()` | 返回普通 JSON 对象,供测试断言,如分数、生命、位置 |
| `start()` | 从菜单开始一局 |
| `reset(seed)` | 用给定随机种子重新开始 |
| `pause()` / `resume()` | 暂停和继续;在菜单里暂停不起作用 |

随机数统一走 `src/core/rng.js`,同一个种子要得到同一局,否则测试和数值模拟无法重现。

## 试玩脚本

不带 `--script` 时跑默认步骤:开始、左右移动、点一下、暂停、继续、重来。要测具体玩法,写 `game/qa/playtest.json`:

```json
{
  "steps": [
    {"call": "start"},
    {"press": "ArrowRight", "hold": 800},
    {"press": "Space"},
    {"expect": ["score", ">=", 1], "within": 3000},
    {"shot": "first-letter"},
    {"call": "reset", "args": [7]}
  ]
}
```

| 步骤 | 作用 |
|---|---|
| `{"wait": 毫秒}` | 等待 |
| `{"press": 键名, "hold": 毫秒}` | 按键 |
| `{"tap": [x, y], "hold": 毫秒}` | 点屏幕,坐标是 0–1 的比例 |
| `{"click": CSS 选择器}` | 点界面元素 |
| `{"call": "start\|reset\|pause\|resume", "args": []}` | 调用契约 |
| `{"expect": [字段, 比较符, 值], "within": 毫秒}` | 断言;字段可以写成 `player.hp` |
| `{"shot": 名称}` | 截图 |

以下任一情况算不通过:控制台报错、脚本异常、请求失败、画面是纯色、页面超出视口、断言不成立。

`--view desktop|mobile` 只测一种尺寸;不写时按项目的「运行平台」决定。`--perf` 另外记录三秒的帧时间。无头浏览器用软件渲染,**帧时间不代表真机表现**,只用来发现明显变慢。

## 工作流任务

`runs/dag.json` 由工具生成,不手写节点:

```bash
python3 code/webgame.py dag init          --project demo
python3 code/webgame.py dag apply-systems --project demo
python3 code/webgame.py dag expand        --project demo --dimension level
python3 code/webgame.py dag show          --project demo
```

- `init` 按项目的规模和来源取舍任务。不需要的任务标成 `skipped`,依赖视为已满足。
- `apply-systems` 在玩法系统架构定稿后运行,按启用的系统再取舍一次。
- `expand` 把「每关一份」的任务展开成具体的关卡。

## 试玩服务

控制台启动时会同时启动一个只读服务(默认端口 8662),与控制台不同源,所以游戏代码读不到控制台的数据。游戏页面不能访问外部网络。端口用 `GAMEAGENTS_PLAY_PORT` 修改,设为 `0` 时不启动。

## 签字前的检查

GH3(可玩灰盒)和 GH5(发布版)签字前,宿主会核对当前构建有没有通过浏览器测试,`dist` 有没有被改过。GH5 还要求发布包就是这一份构建。不满足时签不了字,全自动模式也一样。
