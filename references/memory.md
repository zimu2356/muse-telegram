# 常驻记忆安全整理与归档（MEMORY.md）

本模块用于给长期积累的 `~/MEMORY.md` 安全瘦身，清走过期插件调试记录与一次性流水，减轻上下文膨胀和“班味”。与群聊和自主成长完全分锁，日常聊天不运行、不发进群。

所有命令在技能目录运行 `python3 -B scripts/memory.py 命令`（下文简称 `memory`），JSON 通过 stdin 传入。状态与备份存在 `~/workspace/muse-telegram-data/memory-tidy/`，按 `bot_id` 隔离。

## 硬性安全边界（代码层强制执行）

1. **只动 `~/MEMORY.md`**：绝不触碰 `SOUL.md`、`IDENTITY.md`、`AGENTS.md`、`USER.md` 等任何其他文件。
2. **只归档不删除 + 归档进索引 + 常驻留指针**：
   - 移出的内容先原子写入 `~/memory/archive-YYYY-MM.md`（自动去重）；
   - 同步写入 `~/memory/archive-index.md` 索引表；
   - 在 `~/MEMORY.md` 末尾自动保留一行归档指针（`<!-- muse-memory:index -->`），方便随时回查。
3. **全量去向核对 + 反向溯源 + 绝不两边都留（`propose` 与 `apply` 双重校验）**：
   - 每条从 `MEMORY.md` 移除的非空行，都必须有明确去向之一：① 写入本次 `archived_items`；② 已存在于 `~/memory/archive-YYYY-MM.md`；③ 在可选 `merged_items` 中标明 `{"from":"原行","into":"改写后的合并新行"}`（`into` 须为新增/改写行，不能指向未改动旧行，且 `apply` 时会自动把 `from` 原行一并备份进当月归档）；否则拒绝并附 `detail` 列出遗漏行（`unaccounted_removed`），绝不静默丢行；
   - 反向核对每条 `archived_items` 都源自原 `MEMORY.md`（杜绝编造归档行 `archive_source_missing`）；纯去重未产生归档写入时保留原指针不变，不改写指向不存在的归档文件；
   - 被归档的条目（≥12 字）若仍原样留在 `MEMORY.md` 中也会拒绝（`duplicate_in_both`），确保归档和常驻不重复留两份（纯重复行去重自动允许）。
4. **核心白名单永不归档（且不可移出保护块）**：凡是带 `<!-- keep -->`、`[核心]`、`[永不归档]`、位于 `<!-- keep:start -->` 到 `<!-- keep:end -->` 之间，或命中自定义 `whitelist` 关键词的行，**整理后必须仍处于受保护状态**（既不能删除也不能移出保护区块），否则拒绝（`protected_line_removed`）。
5. **单次瘦身上限 30%**：单次整理最多缩减 30% 字符量（`shrink_limit_exceeded`），彻底防一次性清空失忆。
6. **超阈值才触发**：默认仅当 `~/MEMORY.md` 达到 `≥4000` 字节或 `≥80` 行时才启动自动整理，平时返回 `below_threshold` 安静结束。
7. **逐行 diff 预览 + 72 小时过期作废 + 哈希防并发覆盖**：必须先生成提案（含 `unified_diff` 逐行对比），本人（或主人）确认后再 `apply`；提案超过 72 小时自动作废（`proposal_expired`）；若期间平台后台改过 `MEMORY.md`，落盘前立即中止（`file_changed`）。
8. **与成长错开**：默认每周日北京时间 `04:xx` 执行（`cron: "<m> 4 * * 0"`）。启用本模块后，周日凌晨的 `growth begin` 会自动让路（`defer_memory_day`），同时本模块仅在检测到**同账号当天已完成成长复盘或存在 900 秒有效期内活跃成长会话**时让路（`defer_growth_day`），过期中断的旧成长会话不会误挡周日整理。
9. **字节级备份与撤回**：每次 `apply` 自动保留最近 6 次原文件备份并支持 `pending.json` 崩溃恢复，可随时按倒序 `undo`。

## 初始化与配置

默认关闭，须主人在可信私聊明确授权后开启：

1. 运行 `memory enable`，可一并设置自定义白名单与阈值，例如：
   `{"whitelist":["核心称呼","重要约定"],"min_bytes":4000,"min_lines":80,"max_shrink_pct":30}`
2. 返回值含北京时间每周日错峰 `cron`（如 `50 4 * * 0`）、`job_name`（`muse-memory-<bot>`）和 `job` 提示词。用平台内置北京时间 `cron` 注册这一个任务，不要与群聊补挂或成长任务混用。
3. 随时可通过 `memory config` 调整 `whitelist`、`min_bytes`、`min_lines`、`max_shrink_pct`（5–30）或 `proposal_ttl_hours`（1–168）。

## 整理流程（`begin` → `propose` → 审核 `diff` → `apply` / `reject`）

1. **开场**：运行 `memory begin`（定时自动传 `{}`，周冷却 5 天避免白天晚确认导致隔周跳过；主人私聊临时手动要求整理可传 `{"manual":true}` 跳过冷却与阈值检查）。返回 `paused`、`defer_busy`（自动忽略闲置 `free:true` 空闲票）、`defer_growth_day`、`below_threshold`、`cooldown` 或 `proposal_pending` 即安静结束。返回 `ready` 时还会自动附带 **`hints` 预扫描**（站内重复行、疑似旧插件排障/报错流水、超 14 天非白名单旧日期行），方便一眼锁定废料。
2. **生成待审提案**：结合 `hints` 读取 `~/MEMORY.md`，只挑出真正过期的调试流水、已完成一次性任务或冗余旧记录放入 `archived_items`（若有多行内容被合写进保留行，把原行与合并后目标行写入可选 `merged_items`），其余整理为 `new_content`（不碰白名单与珍贵共同记忆，单次瘦身 ≤30%），调用 `memory propose`：

```json
{"ticket":"本次ticket","summary":"归档旧版群聊插件排障记录","new_content":"整理后的MEMORY正文...","archived_items":[{"topic":"旧插件调试","lines":["- 2026-12-30 调试旧版脚本日志"]}],"merged_items":[{"from":"- 旧条目A","into":"- 合并后的条目A+B"}]}
```

返回 `status:"proposed"` 和完整逐行 `diff`（此时 `~/MEMORY.md` 尚未被修改）。提案有效期内每天北京时间 09:00–22:00 首次空闲唤醒时 `wait` 都会附带 `memory_proposal_reminder` 提醒查看，`group status` 与 `memory status` 随时可见。

3. **确认落盘或驳回**：
   - 亲眼看完 `diff` 确认无误：运行 `memory apply`，stdin 传 `{"proposal_id":"提案id","reviewed":true}`。返回 `verified` 表示已归档、更新索引、备份并原子更新 `~/MEMORY.md`。若等待确认期间平台仅在 `MEMORY.md` **末尾纯追加了新行**（`memory status` 显示 `can_preserve_appended:true`），可传 `{"proposal_id":"提案id","reviewed":true,"preserve_appended":true}` 无损保留新增行并完成归档；若原文中间已被改过则依然安全中止。
   - 觉得删多了或不想动：运行 `memory reject`，stdin 传 `{"proposal_id":"提案id"}`。
4. **随时秒查归档（`memory search` · 无锁）**：
   - 归档出去的记忆绝不会沉海底：随时可无锁运行 `memory search`，stdin 传 `{"query":"关键词","limit":15,"include_daily":true}` 检索 `~/memory/archive-*.md` 与近期按天记录；私人归档默认保留在私聊，仅带 `[群]` / `[群:<chat_id>]` 标记的近 2 个月归档行可进入对应群聊的被动联想闪回（`recalled`），兼顾**瘦身不失忆**与**私聊不串群**。
5. **撤回与暂停**：
   - 主人私聊要求撤回：先确认次数，运行 `memory undo`，stdin 传 `{"owner_confirmed":true}`（字节级恢复原 `~/MEMORY.md`，归档文件保留不删，并自动暂停整理）。
   - 暂停：运行 `memory pause` 并停用 `muse-memory-<bot>` 定时任务。
