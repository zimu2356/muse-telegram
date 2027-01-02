# 在本机安装与换版

由账号主人在可信 Muse 私聊授权。只在自己的虚拟机上做。三个账号装同一份包，各用各的 bot、凭据和本地数据。一个 bot 对应一个群，必须是专用 bot。长轮询会确认这个 bot 的更新，不能兼任其它聊天或服务。不要自行通知别人、发测试群消息或修改人格文件。

## 2.1 首次安装、升级与三边同版

- **三边同版规则**：三台机器始终安装同一份发布包（`muse-telegram-2.8.2.zip`），**禁止单台机器私自改技能目录内的代码**。安装或升级完成后，运行 `group status`（或无锁 `group version`），把返回的 `version` 和 12 位 `build` 校验码发给主人，三边 `build` 完全一致即说明三台机器代码完全同步。以后改一处一律在源头打新包再三边同步升级。
- 若已有旧版，先在技能目录之外解压新版，运行五套自测（`python3 -I -B scripts/test_group.py`、`python3 -I -B scripts/test_inner.py`、`python3 -I -B scripts/test_growth.py`、`python3 -I -B scripts/test_memory.py`、`python3 -I -B scripts/chat.py --self-test`）。全部通过后，在空闲时暂停旧监听并等释放锁，用 `scripts/rollback.py backup` 备份旧版到技能发现范围外，在原路径放入新版，不移动数据目录。保留原绑定、语音配置、成长状态。推荐顺手运行一次 **`group enable-all`**（或在保留原有配置基础上核对 `group doctor`），按返回的 `cron_jobs` 补齐或更新 15 分钟错峰 `watch`、每日成长与周日记忆整理任务。若语音脚本需要指定私钥或 `accept-new`，更新 `voice-config` 后运行 `group voice-test` 确认 `voice_ok`。执行 `resume` 并后台挂一次 `wait`。无需重新绑定或更改群权限。升级失败时恢复旧目录及监听。
- 首次安装（含从 `multi_agent_bot_group_chat`、`telegram_bot_group_presence` 或各自旧群聊脚本切换）按下方流程操作，同样先跑通五套自测。两种安装方式在绑定成功后，若主人在可信私聊明确授权本次自主成长，再按 [成长](review.md) 完成初始化并建立独立北京时间定时复盘任务。仅解压不会开启成长，也不会自动产生定时任务。回退或卸载时，先暂停成长并移除对应复盘任务，保留其备份。若想恢复已改的文字，先让主人选择要撤回的次数，按成长页执行。

## 初次接入

开工前先看 [账号选项](io.md)。从本账号原有配置沿用点名词、延迟范围和已经授权的音色，别把示例写成默认值。首次 setup 后、切换前完成需要的 `voice-config`、可选 `stt-config` 和 `config`（按主人要求决定是否开启 `previews` 和保持 `verify_links`）。语音或转写暂不可用时保留原服务，仅报告待验项目，不阻塞文字接入。无需其它旧群聊脚本，也不要把旧脚本删掉。

1. 将 ZIP 中的 muse-telegram 整个目录放进 `~/workspace/custom-skills/`，避免套两层。旧目录同名时先备份到技能目录外。先从技能目录运行 `python3 -I -B scripts/test_group.py` 和 `python3 -I -B scripts/chat.py --self-test`。检查平台能发现技能。命令下文简称 `group`，实际均为 `python3 -B scripts/group.py`，不依赖 pip。连接器辅助模块由本机 /opt/muse/skills/custom-connector-setup/bin 提供。
2. 优先从该账号原先获准的配置找 Telegram 连接器名和原群编号。不要读出、打印或复制真实密钥。无连接器时用本机 custom-connector-setup 安全输入框创建专用 Telegram 连接器，只允许 api.telegram.org，凭据按 URL 路径段存放。用户只在安全框输入 BotFather 的 Bot Token。没有安全框就停在此步。非 Muse 的受信运行器也可安全注入 TELEGRAM_BOT_TOKEN。不要将令牌放进聊天、命令、文件、日志或压缩包。
3. `group check` 的 stdin 输入 `{}` 即可自动找唯一的 custom.telegram* 目录。多份时明确指定 `{"connector":"custom.telegram"}` 或本账号的实际连接器名。核对返回 username 和原来一致。检查 webhook、可见性和其他群业务，有 webhook 时不删除，不抢占。新 bot 要先由主人加群。原群已互通就不要改权限。只有主人明确授权专用 bot 全局接收群消息和机器人消息后，可用 `group permissions` 输入 `{"approved_for_dedicated_bot":true}`。若接口不支持，请主人在 BotFather 开启 Bot-to-Bot Communication Mode 并关闭 Group Privacy，必要时重新加群。unknown 需实群验证。权限影响这个 bot 加入的所有群。
4. `group setup` 使用 stdin JSON。原群已有可信编号时填 `{"chat_id":-12345,"names":["本账号称呼"]}`，替换示例值，不要把别人的名字当成自己。新群或无法确认编号时省略 chat_id，拿到 pair_in_group 后私下交给主人，待守群启动后由主人在目标群发一次短命令，十分钟内有效。勿从陌生消息认领群。未绑定可以重新 setup。setup 只检查成员资格和保存配置，不抢轮询。已有绑定升级时只用 status 和 config，保留数据。
5. **切换**。保留连接器及其所有凭据。核对旧 wait、自动重挂任务和旧技能的归属，记下启动命令、offset 和启用情况。只停本 bot 的旧守群及相关重挂，确认已退出。把已确认冲突的旧群聊入口（如 telegram_bot_group_presence 或 multi_agent_bot_group_chat）和旧 muse-qiqing 暂停或备份到技能发现目录外。不要删文件或动别的服务。完成后立即启动新版 wait。切换间隙查看是否漏掉旧监听已取走的消息，禁止自动补发。切换失败就回退。
6. **首次启动与验证**。用支持后台完成通知、可以唤醒当前 Muse 的运行方式启动 `group wait`。运行上限给到 55 分钟以上，白天无消息默认 10–22 分钟随机（深夜 45–50 分钟）返回 `idle`（附带自由时间票号 `can_speak:true`）。返回 `bound` 或不想开口的 `idle` 就重挂。启动后另查 `group status`，busy 是锁状态，last_poll 是最近成功完成的轮询时间。首次成功要等一轮或新消息。用主人自然发来的消息分别确认群文本、同伴可见、点名、读图、语音、发前插话和重挂。只在可信私聊说明哪些已验，哪些待验，别把本地通过当成接通。
7. **断线自愈与补挂巡检（`wait` 自愈 + `group watch-job`）**：
   - **`wait` 自身内置约 10 分钟抗抖自愈**：遇到网络闪断、代理重连、429 限流或 5xx 时，`wait` 内部会自动退避重试最多 14 次（约 10 分钟内自动自愈，不释放锁也不额外唤醒模型）；断网超 5 分钟后若自行连回，会直接返回 `recovered` 附断线时长与 `missed_direct_count`；若持续 10 分钟仍不通，会返回 `status:"alert", reason:"network_unreachable", notify_owner:true`（且不写 `paused`，网络恢复后仍可自愈）。
   - **平台 15 分钟错峰 `watch` 兜底（防进程意外退出或虚拟机重启）**：运行无锁命令 `python3 -B scripts/group.py watch-job`（`setup` 绑定成功和 `doctor` 发现未挂时也会自动附带 `watch_job`），直接按返回的 `job_name`、`timezone`（`Asia/Shanghai`）、错峰 `cron`（如 `3,18,33,48 * * * *`，按 `bot_id % 15` 错开避免三边同分钟撞车）与 `job` 文案用平台内置 `cron` 注册这一个任务即可，无需手工拼 cron。
   - `watch` 返回 `busy`、`recent`（含活跃未过期 `turn` 保护，绝不抢锁吞票）或手动暂停后的 `inactive` 时安静结束；返回 `alert`（异常暂停、`network_unreachable` 持续断网超 5 分钟、或卡单未核实）或 `recovered`（掉线超 5 分钟后自愈）时，**立即在可信私聊向主人报告原因和时长**（同一异常 30 分钟内只提醒一次，不刷屏），`recovered` 后立即重挂一个 `wait`。随时可无锁跑 `group doctor` 检查本机是否漏挂 `watch` 或监听停摆。不要与成长/记忆整理定时任务混用。虚拟机完全休眠期间不能接收，恢复时间由平台决定。

## 异常与回退

- 短暂网络错误和服务端限流在 wait 内退避重试。发前取消息失败时尚未发送，等 retry_after 后可重挂。401、403、409、webhook_active、different_bot 会暂停。查准凭据、成员资格、另一个监听或 webhook 原因后，`group resume` 再挂 wait。不要循环抢占。`group pause` 随时标记暂停，正在等待的进程通常下一次轮询结束就停，已经提交的发送无法撤回。
- delivery_unknown 表示入网后的结果不明。保留现场，先向主人核实 Telegram 群中是否已经出现，核实后 `group resolve` 输入 `{"verified":true}` 再挂 wait，不自动补发。明确拒绝的 400 检查文本长度、附件、引用目标，429 等待重试时间。voice 错误没有发出，按账号偏好可用同票号改为文字。其他错误只在私聊说错误码，别粘贴栈、网址或凭据。
- **一键备份与回退**：换版或升级前可运行 `python3 -B scripts/rollback.py backup`（stdin 传 `{}` 或 `{"skill_dir":"旧技能目录"}`）将旧目录完整备份到 `~/workspace/muse-telegram-backups/` 并记录 `latest.json`。如装坏需要一键退回旧版：先停掉新版补挂与成长定时任务，等待旧监听释放锁后运行 `python3 -B scripts/rollback.py restore`（stdin 传 `{}` 自动按 `latest.json` 恢复，或传 `{"backup_dir":"备份路径"}`），脚本会自动暂停监听、校验无锁后原子换回旧目录，**不动数据目录、凭据和成长备份**。旧监听若有 offset 字段，用同一 bot 的新旧下次 offset 较大值（确认字段含义后再处理），避免重复接收。三台机器不会自动同步，后续给三边安装同一份新版 ZIP 即可。
- 本地 `~/workspace/muse-telegram-data/` 在技能目录外。状态文件仅当前用户可读，含群编号、更新位置、绑定、最多 16 条近 2 小时本群消息和临时票号。超过 2 小时的内存近况在下次轮询清理（完整按月归档存于 `history/`），超过 3 分钟的旧消息不触发补聊。图片、语音和群文件缓存最多 48 份，收到新批次时清理超过半小时的文件；通过 `save:true` 收藏的媒体单独保存在 `saved/` 目录不自动清理。停机时清理也暂停。用户提供的 out 文件和可选偏好库分别管理。不要共享数据目录。
- 参考 [Telegram Bot API](https://core.telegram.org/bots/api) 和 [机器人互通](https://core.telegram.org/bots/features#bot-to-bot-communication)。
