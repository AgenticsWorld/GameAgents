# 修改师(00-orchestration/reviser)

> 修改单现在由项目主创直接处理,`reviser` 只作为接口的旧名保留,见 [single_creator.md](single_creator.md)。

预览页「✏️ 修改 / 反馈 / 编辑」按钮的默认收件人。目标:用户指着一个对象提修改意见时,一个 Agent 当场把相关改动全做完,不再经总制片写工单、派专业工位、轮询等待、评分收尾。

## 为什么

原链路:弹窗 → 总制片(有状态串行,排在正在跑的流水线后面)→ 定位 → 写工单 → dispatch 专业工位(每个都是新进程 + 读 SOUL/WORKFLOW)→ 5 s 轮询 → evaluation → 收尾。跨两三个工位的修改 = 三到六次进程冷启动串行。

新链路:弹窗 → 修改师(无状态、可并发、占普通工人槽)→ 一个进程改完关单 → 变更记录交总制片只做标脏。

## 链路

1. **页面**(`apps/web/static/edit-popup.js`):`EditPopup.open({project, compose, agent, dispatcher, target, onSent})`。
   - 无 `agent` → 修改师;`dispatcher:true` → 总制片(工作流页改 dag.json);`agent` 指定 → 直发。
   - `target = {kind, id, ep, files[], agents[], label}`,各页按钮用 `data-kind` / `data-id`(缺省取页面默认 kind、从定位文本抓 `epNN`)。
   - 目标为修改师时显示「顺带重跑受影响的下游任务」勾选(默认不勾),并查一次 `/api/v1/runs`,同项目在跑任务的消息含本对象 id/集号/文件名即提示冲突(不拦发送)。
2. **服务端**(`services/runtime/core.py`):
   - `sanitize_revision_target` 白名单字段限长;`_revision_header` 在用户原话前拼 `[修改单]` 头(kind/id/ep/rerun_downstream、files、代行工位、同对象最近 3 条修改记录路径)。
   - `build_role_prompt(..., target)`:修改师的「只做 SOUL 职责内的事」改为「可代行」,末尾附 `revision_agents_for(target)` 得到的一到两个工位 SOUL 正文(`REVISION_KIND_AGENTS` 映射,页面 `agents[]` 优先;单个 SOUL 截断 60k 字符)。
   - 关单钩子 `_finish_revision`:解析回执末尾 `## 变更记录`(`changed_files / dirty_nodes / signature_expired / checks / notes`,一行一键)写 `runs/revisions/<run_id>.json`;`signature_expired` 非空发本机通知;`rerun_downstream=true` 且成功 → 立即 `api_chat` 投递总制片(`source=reviser`)并标记已消化。
   - 自动运行看门狗:每条唤醒消息附 `pending_revisions_note(proj)`,消息确已发出后 `mark_revisions_consumed`。
   - `GET /api/v1/projects/{project}/revisions` 列出记录(最新在前)。
3. **规约**:`agents/00-orchestration/reviser/SOUL.md`;WORKFLOW.md §5 reviser 行、§7 返工规则第 6 条;总制片 SOUL 第 16 条(只标脏不重做);`workflow.yaml` services `on_user_revision`。

## kind → 代行工位

| kind | 页面 | 专业规范 |
|---|---|---|
| character / voice | 角色 | appearance + character-concept / voiceprint + voice |
| scene | 场景 | scene + environment-concept |
| prop / creature | 物品 / 生物 | prop-design / creature + creature-design |
| worldview | 世界观 | world |
| design / narrative / system / level | 游戏策划 | game-concept + core-loop / narrative-designer / gameplay-systems-architect / level-designer + game-developer |
| game | 试玩 | game-developer |
| game_asset / game_audio | 美术与音频 | art-director + game-developer / audio-director + game-developer |

对应表在 `services/runtime/core.py` 的 `REVISION_KIND_AGENTS`。未映射的 kind:修改师按 WORKFLOW §2 自行定位归属工位并 Read 其 SOUL。

## 修改记录文件

`data/projects/<slug>/runs/revisions/<run_id>.json`:

```json
{"id":"…","project":"…","created":0,"ended":0,"status":"done","target":{…},"message":"用户原话",
 "files":["运行期间写过的文件"],"record":{"changed_files":[],"dirty_nodes":[],"signature_expired":"","checks":[],"notes":""},
 "rerun_downstream":false,"consumed":null|{"by":"watchdog|reviser:<run_id>","at":0}}
```

## 红线

已签字的内容改动后要说明签字已过期;不改 dag.json 的结构;改了代码、数据或素材要重新 build 和 test。

## 已知边界

- 冲突提示是启发式(只看 `/api/v1/runs` 最近 100 条消息前 120 字符),不拦发送。
- 修改师无状态:连续两条修改互不知情,靠头里列出的上次修改记录衔接。
- `rerun_downstream=否` 且项目未开自动运行时,记录会留到下次任一唤醒消息才交总制片。
