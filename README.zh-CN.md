<p align="center">
  <img src="docs/assets/readme/logo.png" alt="GameAgents" width="96" />
</p>

<h1 align="center">GameAgents</h1>

<p align="center">
  <strong>开源 AI 游戏工作室。</strong>
</p>

<p align="center">
  从一段创意或一部小说开始,由一个项目主创按工作流做出能在浏览器里玩的游戏。你在关键节点试玩、审阅和签字。
</p>

<p align="center">
  <a href="#quickstart"><strong>快速开始</strong></a> &middot;
  <a href="#works-with"><strong>支持的引擎与渠道</strong></a> &middot;
  <a href="https://gameagents.cc"><strong>官网</strong></a> &middot;
  <a href="README.md"><strong>English</strong></a>
</p>

<p align="center">
  <a href="docs/assets/readme/console.zh-CN.jpg"><img src="docs/assets/readme/console.zh-CN.jpg" alt="控制台:左侧是制作阶段,中间是和主创的对话,右侧是并行任务" width="1000" /></a>
</p>

<p align="center"><sub>界面截图使用演示项目。</sub></p>

## 从创意到能玩的游戏

|        | 步骤 | 做什么 |
| ------ | ---- | ------ |
| **01** | 新建项目 | 选「网页游戏」,写下创意,或粘贴要改编的小说。选引擎、规模、平台和屏幕方向,也可以让架构师决定。 |
| **02** | 先玩原型 | 策划 → 玩法系统 → 关卡 → 用几何图形做出可玩的灰盒。先确认好不好玩,再决定要不要投入美术。 |
| **03** | 完成并打包 | 美术与音频 → 完整开发 → 数值平衡 → 测试 → 打包成网页 zip,可以放到任何静态网站上。 |

工作流最多有 6 个签字点:世界与角色、概念与核心循环、设计冻结、可玩灰盒、美术方向、发布版。没有通过浏览器测试的版本签不了字。

## 功能

- **试玩页。** 在应用里直接运行当前版本,切换桌面和手机尺寸,看帧率和报错,一键重新构建并测试。
- **三种网页引擎。** Canvas 2D、Phaser 3、Three.js,源码是普通的 ES 模块,不需要打包器。
- **真实的浏览器测试。** 每次测试都用 Chromium 打开构建产物,实际开始、操作、暂停、重来,并保存截图。
- **策划文档和关卡。** 玩法系统、关卡、叙事和数值都写成项目里的文件,可以逐条提修改意见。
- **美术与音频。** 图像、三维模型、音乐、音效和语音各自选择生成渠道。每个素材都登记来源和授权。
- **本机游戏软件。** 需要时调用已经装好的 Blender、Unreal Engine、Unity 和 Godot,不装也能做完整的网页游戏。
- **小说改编。** 先把原文整理成事件、世界设定和角色,再转成物品、规则和关卡。
- **全程文件化。** 设定、提示词、代码、测试结果都在你自己的电脑上,可以打开、修改和回滚。

一位主创负责整个项目,按任务读取对应的专业规范 `SOUL.md` 和你启用的技能。独立的出图、音频等任务可以并行。详见[单主创执行说明](docs/single_creator.md)。

<a id="works-with"></a>

## 支持的引擎与渠道

执行引擎和生成渠道都由你选,每一类单独配置。

|                     | 支持 |
| ------------------- | ---- |
| 🤖 **执行引擎**     | GameAgents(内置,用 GameAgents 账号或本地 OpenAI 兼容模型)· Claude Code · Codex CLI · Kimi Code · Pi · OpenCode · Grok Build · Antigravity CLI |
| 🖼 **图像**         | GameAgents · OpenRouter · 火山引擎 · BytePlus · Fal · RunningHub · ComfyUI |
| 🎬 **视频**         | GameAgents · OpenRouter · 火山引擎 · BytePlus · Fal · RunningHub · ComfyUI |
| 🎙 **语音**         | GameAgents · OpenRouter · 火山引擎 · ElevenLabs · MiniMax · ComfyUI |
| 🎵 **音乐**         | 代码作曲 · GameAgents · OpenRouter · ElevenLabs · MiniMax · ComfyUI |
| 🔊 **音效**         | 代码音效 · Openverse · ElevenLabs · Fal |
| 🌍 **世界模型**     | World Labs Marble · HunyuanWorld(自有 GPU 部署),目前只能用命令行 |
| 🛠 **本机软件**     | Blender · Unreal Engine · Unity · Godot |
| 📱 **手机消息**     | 微信 · 飞书 · WhatsApp |

<sub>控制台界面支持 12 种语言。本机软件的验证程度见 <a href="docs/game_tools.md">docs/game_tools.md</a>:Unity 和 Godot 还没有用真实的编辑器跑过。</sub>

## 界面一览

<table>
<tr>
<td align="center" width="50%"><a href="docs/assets/readme/play.jpg"><img src="docs/assets/readme/play.jpg" alt="试玩页" /></a><br/><sub><strong>试玩</strong>:运行当前版本,查看测试结果</sub></td>
<td align="center" width="50%"><a href="docs/assets/readme/workflow.jpg"><img src="docs/assets/readme/workflow.jpg" alt="工作流预览" /></a><br/><sub><strong>工作流预览</strong>:任务状态、依赖和签字点</sub></td>
</tr>
<tr>
<td align="center"><a href="docs/assets/readme/design.jpg"><img src="docs/assets/readme/design.jpg" alt="游戏策划" /></a><br/><sub><strong>游戏策划</strong>:系统、关卡、叙事与数值</sub></td>
<td align="center"><a href="docs/assets/readme/assets.jpg"><img src="docs/assets/readme/assets.jpg" alt="美术与音频" /></a><br/><sub><strong>美术与音频</strong>:风格样张与素材清单</sub></td>
</tr>
</table>

<a id="quickstart"></a>

## 快速开始

环境要求:Python 3.10 或更高版本、FFmpeg、至少一种执行引擎。只有开发或打包桌面客户端时才需要 Node.js 22.12 以上。

```bash
git clone https://github.com/AgenticsWorld/GameAgents.git
cd GameAgents
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m playwright install chromium
python apps/web/server.py
```

浏览器打开 <http://127.0.0.1:8660>,然后:

1. **选一个执行引擎。** 没装或没登录时会弹出引导。
2. **配置生成渠道。** 在 ⚙️ 设置 → 生成模型 里填入要用的服务。只做原型时可以先不配。
3. **新建项目,** 写下创意,等主创汇报计划后回复「开工」。

桌面客户端发布后会放在[官网](https://gameagents.cc)和 Releases 页面。使用 GameAgents 账号时,登录都在 <https://gameagents.cc/account/> 完成。

需要无人值守时用 `make run-auto` 启动。该模式下 Agent 可以执行任意命令,请只在可信的机器上使用。

## 仓库结构

```text
agents/           专业规范、任务技能、工作流文档和 DAG
code/             命令行工具:webgame.py(构建与测试)、gametool.py(本机软件)等
modules/          网页游戏工具链、媒体与音频适配器
services/api/     Python API 服务
services/runtime/ 主创会话、任务队列、项目服务和生成渠道
apps/web/         控制台页面、静态服务与同源 API 代理
apps/desktop/     Electron 客户端
tests/            回归测试
data/projects/    游戏项目,默认不入 Git
```

更多说明:[网页游戏工具链](docs/web_game.md) · [本机游戏软件](docs/game_tools.md) · [工作流](agents/WORKFLOW.md) · [架构](docs/ARCHITECTURE.md) · [开发指南](docs/DEVELOPMENT.zh-CN.md)

## 配置与安全

配置和运行状态保存在 `data/.gameagents/`,项目保存在 `data/projects/`。里面可能有 API Key、日志和你的素材,都不会入库。默认只监听 `127.0.0.1`,Agent 权限模式是 `acceptEdits`。试玩服务与控制台不同源,游戏代码读不到控制台的数据,也不能访问外部网络。

改动默认设置之前请先读 [`SECURITY.md`](SECURITY.md),不要把控制台直接暴露到公网。

## 开发

```bash
python -m pip install -e ".[dev]"
pytest
npm ci && npm test --workspace @gameagents/desktop
```

需要 FFmpeg 或 Chromium 的测试在缺少它们时自动跳过。参与贡献见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 许可证

Copyright 2026 AgenticsWorld.

采用 [GNU 通用公共许可证第 3 版](LICENSE)(`GPL-3.0-only`)。分发本项目或修改版时,必须以同一许可证发布并提供源代码,保留版权声明(含 [`NOTICE`](NOTICE))并标明修改。本软件不附带任何担保。你用它做出来的游戏归你所有;随游戏一起发布的 Phaser、Three.js 等第三方库保留各自的许可证。

GameAgents 由 [VideoAgents](https://github.com/AgenticsWorld/VideoAgents) 的代码发展而来。第三方组件见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md),引用信息见 [`CITATION.cff`](CITATION.cff)。第三方产品名称只用于说明可以对接的集成,权利归各自所有者。
