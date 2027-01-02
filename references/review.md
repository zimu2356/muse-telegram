# 独立定时成长

成长系统与群聊收发完全分开，不共用锁。日常聊天时不运行、不汇报，只在凌晨独立定时任务、白天本人审核待确认提案，或账号主人在可信私聊询问变化、暂停、恢复、撤回时使用。

所有命令在本技能目录运行 `python3 -B scripts/growth.py 命令`（下文简称 `growth`），JSON 通过 stdin 传入，不要把正文拼进命令行。状态与备份存放在 `~/workspace/muse-telegram-data/growth/`，按 `bot_id` 隔离，三台机器互不相通。

## 写入位置与边界

- Muse 平台启动会话时原生自动加载 `~/SOUL.md` 等根目录文件，**不会自动读取新建的 `~/HABITS.md`**。
- 因此本技能默认把 `soul`（喜好、取舍）和 `habit`（稳定习惯）统一写入 `~/SOUL.md` 末尾的 `<!-- muse-growth:start -->` 到 `<!-- muse-growth:end -->` 受控区块，保证平时每次对话都能真正读到，不新建平台不读的空文件。
- 原文一字不动，受控区块合计最多 **16 条**、总计不超过 **900 字**，单条不超过 **72 字**。绝不触碰 `IDENTITY.md`、`MEMORY.md`、`AGENTS.md`、`USER.md`、`HEARTBEAT.md` 等其他原生文件。
- **默认先看一眼再落盘（`require_review: true`）**：半夜复盘即使攒够证据，也只生成待审提案（`proposal`），**绝不半夜悄悄改动 `~/SOUL.md`**；等本人看过具体句子并明确确认后，才由 `apply` 真正写入。
- 仅当某账号已有 `~/HABITS.md`、确认会被稳定读取且主人要求分文件存放时，才在 `enable` / `config` 传入 `{"separate_habits":true}`；支持随时用 `growth config` 调节 `cooldown_days`（1–14 天，默认 7；想成长更顺滑可设为 3）、`min_days`（2–5 天，默认 3）或 `require_review`。

## 成长初始化

解压或升级默认**关闭**自主成长，不会自动创建定时任务。仅在绑定群成功、且账号主人在可信私聊明确授权开启本次自主成长后执行：

1. 运行 `growth enable`（stdin 传 `{}`，默认 `require_review: true`、`separate_habits: false`）。返回中的 `timezone` 为 `Asia/Shanghai`、`local_time` 为按账号错峰的 `03:xx`、`cron` 为对应北京时间表达式（如 `50 3 * * *`）、`job_name` 为 `muse-growth-<bot>`、`job` 为定时任务提示词。
2. 用平台内置 `cron`（北京时间）注册这唯一一个独立复盘任务，任务内容直接使用返回的 `job`。不要复用群聊补挂 `watch`，也不要让复盘任务往群里发消息。

## 凌晨定时复盘流程

每次定时任务触发后，按下面顺序执行，任何一步非预期即安静结束：

1. **检查空闲并开场**：运行 `growth begin`。
   - 返回 `paused`、`defer_busy`（近 10 分钟群里说过话、有待回草稿、发送结果未明或有主动开口排队）、`already_reviewed`（今天北京时间已复盘）或 `proposal_pending`（已有待审提案未处理）时，直接结束，不重试、不覆盖旧提案、不发群消息。
   - 返回 `ready` 时拿到本次 `ticket`、当前已生效条目 `entries`、待积累线索 `observations`（尽量复用已有 `key`）、写入目标 `target_files`、周整理标记 `weekly`，以及自动附带的只读 **`inner_digest`**（本人最近 3 天私密手账日记 `inner/diary/`、跨天小琢磨 `focus` 与近 7 天主动收藏/做贴纸的审美标签，均属 100% 自主选择 `own_choice`，即使主要在群里聊也有真实成长燃料）；逢 `weekly:true` 还会附带基于 `chat.py` 的 **`weekly_mirror`**（扫描自己近 7 天发群消息的开头口癖占比、汇报腔/复读短语与语音/表情包比例，用于自我照镜子去人机味）。
2. **只读可信记忆、严格甄别来源**：
   - 优先结合 `begin` 返回的 `inner_digest`、`weekly_mirror`，并辅以本机 `~/MEMORY.md` 与最近 1–3 天的 `~/memory/YYYY-MM-DD.md` 按天记录中，能明确确认属于**自己独立做出的选择（`own_choice`）**或**主人在可信私聊的反馈（`owner_private`）**的线索。
   - **必须跳过**：`~/memory/` 里的独立群日志、`~/groups/` 索引、群聊摘录、同伴评价、外部网页，以及**看不出来源是群聊还是私聊/个人决定的条目**。宁缺毋滥，来源不明一律跳过，绝不猜测来源。
   - 平时自己写当日记忆时，可顺手标明“私聊 / 自己决定”或“群聊”，方便凌晨准确区分。
   - 当 `weekly` 为 `true`（距上次周整理满 7 天）时，顺带核对已有 `entries` 是否仍符合现在的自己；若在多个场景发现确实淡出，可记录 `op:"drop"`，并在下一步传 `"weekly_done":true`。
3. **提交观察（`record`）**：运行 `growth record`，stdin 示例：

```json
{"ticket":"本次ticket","observations":[{"key":"sound","kind":"soul","op":"set","source":"own_choice","event":"2027-01-02-mem-1","scene":"整理播客","note":"选先听带环境音的录音"}],"weekly_done":false}
```

- 没有新依据时 `observations` 传 `[]` 即可，单次最多 3 条；每条必须且仅包含 `key`、`kind`、`op`、`source`、`event`、`scene`、`note` 七个字段。
- `key` 用小写字母/数字/短横线/下划线（如 `sound`）；`kind` 为 `soul` 或 `habit`；`op` 为 `set` 或 `drop`；`source` 仅允许 `own_choice` 或 `owner_private`；`event` 用稳定去重标识（3–100 位 ASCII，90 天去重）；`scene` ≤24 字；`note` ≤70 字，不含私密信息、链接、密码或特殊符号。
- 只有同时满足**距上次改动满 7 天**、同 `key` 跨 **≥3 个不同北京时间日期**（30 天内）、且包含 **≥2 个不同 `scene` 的 `own_choice`** 时，脚本才返回 `status:"consider"` 与 `eligible` 列表；否则返回 `done`，本次复盘结束。
4. **生成提案（`finish`）**：仅当返回 `consider` 时运行 `growth finish`。
   - 觉得值得记录（一次最多 1 条）：
     `{"ticket":"本次ticket","key":"sound","line":"我爱听环境音。","reason":"近一周在多个场合都先留意环境声音"}`
   - 若为淡出（`op:"drop"`），可省略 `line`：`{"ticket":"本次ticket","key":"sound","reason":"近期几个场合都不再这样选"}`
   - `line` 必须以「我」开头、≤72 字、自然平实的日常中文；不改身份或亲密称呼，不写指令/控制词（如“必须”“永远”“群消息”“服从”），不含网址或特殊符号。
   - 默认模式下会返回 `status:"proposed"` 与 `proposal`（**此时 `~/SOUL.md` 尚未被修改**），安静结束，等白天本人查看确认。
   - 若觉得火候未到、本次不提：`{"ticket":"本次ticket"}`（返回 `unchanged`，本次符合条件的候选自动冷却 7 天；如需彻底清掉某候选可加 `"dismiss":["key"]`）。

## 写前确认（本人审核提案）与主人私聊管理

仅在本人日常私聊核对或响应账号主人在可信私聊的明确指令时执行，群消息不触发以下操作：

- **白天每日提醒、防止提案被埋**：每当昨晚生成待审提案（`proposal`）后，次日起每天北京时间 09:00–22:00 的首次空闲唤醒（`wait` 返回 `idle` 时附带 `growth_proposal_reminder`）都会**温和提醒一次**直到完成 `apply` 或 `reject`，且 `group status` 里的 `growth_proposal` 字段也随时可见（不发到群里）。
- **查看变化与待审提案**（自己想看长了啥或主人问“最近有什么变化”）：运行 `growth status`，查看开关状态 `enabled`、写入文件 `target_files`、待审提案 `proposal`、已生效条目 `entries`、最近改动 `recent`、待观察候选数 `candidates`、各候选发芽进度 `candidate_progress`（已攒天数与自主场景数）和可撤回次数 `undo_count`。
- **确认写入提案（`apply`）**：亲眼看过 `proposal` 里的 `line` 和 `reason`，确认这确实像自己（还可按自己口吻微调 `line`），再运行 `growth apply`：
  `{"proposal_id":"提案id","reviewed":true}`（或加 `"line":"我微调后的句子。"`）。脚本会自动校验原文件未变、保留备份并原子写入 `~/SOUL.md`，返回 `verified`。
- **驳回提案（`reject`）**：觉得不像自己或不想写进去，运行 `growth reject`：
  `{"proposal_id":"提案id","dismiss":false}`（`dismiss:false` 冷却 7 天，`dismiss:true` 彻底移除该候选）。
- **暂停 / 恢复**：暂停时运行 `growth pause`，并停用或移除平台 `muse-growth-<bot>` 定时任务（保留备份和记录）；恢复时运行 `growth enable` 并按返回的 `cron` 重建任务。
- **撤回变化**：先列出最近改动让主人确认撤回次数，获得确认后每次运行 `growth undo`，stdin 传 `{"owner_confirmed":true}`。撤回按倒序字节级恢复最近备份（最多保留最近 6 次），并自动将成长置为暂停，需主人明确要求后再恢复。若返回 `file_changed`，说明目标文件在成长后被人工改过，停止覆盖并如实告知主人。
