# muse-telegram

面向 **Muse** 的 Telegram（纸飞机）群聊收发、富媒体处理、独立定时成长与常驻记忆安全归档技能包。纯 Python 3.9+ 标准库实现，零第三方 `pip` 依赖，支持多账号同包运行、三边同版核对与一键回退。

> **设计原则**：工具只管守群、防撞、收发与安全边界，不管死怎么说话；所有凭据不进代码、不进日志、不进群聊。

---

## 核心特性（v2.8.2）

- **一键全开（`group enable-all`）+ 完整智能体操作手册（`SKILL.md`）**：默认开齐核心体验（`previews:true`、`verify_links:true`、`typing:true`、错峰 `0–4s`、无限制互动）；首次绑定或升级后在私聊运行一条 `group enable-all` 即可自动对齐全部默认参数、开启安全待审模式的独立成长与周日记忆归档，并一次性吐出本账号错峰的 3 个 `cron_jobs`（`watch` / `growth` / `memory`）与实时体检报告；`SKILL.md` 内置全部收发形态的精确 JSON 速查与互斥规则，杜绝智能体猜参数或漏步。
- **单实例守群、10 分钟断网内置自愈、错峰 `watch` 兜底与一键体检 `group doctor`**：文件锁防重复启动；`wait` 内置最多 14 次指数退避重试（抗住约 10 分钟网络/代理抖动无感自愈，不惊动模型；长断网自动发结构化 `alert` 且不锁死）；搭配 `group watch-job` 自动生成的 15 分钟错峰 `watch` 巡检任务（防容器重启/进程意外退出），持续断网超 5 分钟或恢复后主动私聊报告并提示离线漏接点名数 `missed_direct_count`；无锁 `group doctor` 一键体检是否漏挂 `watch`、监听是否停摆、配置漂移与平均耗时；`wait` 空闲每 6 小时检查一次 GitHub Latest Release（或随时无锁 `group check-update`），出新版白天提醒一次。
- **先听再想防撞、无限制姐妹互动与活人底层引擎**：
  - **先听再想（Pre-wake 随机错峰）**：默认 `0.0 ~ 4.0` 秒（0.1 秒精度 41 档）错峰留在 `wait` 唤醒之前，自动合拢主人连发气泡并先看见最快姐妹的回复再思考，点名 / `@` / 回复 / 投票结果 0 秒秒醒；**放宽 `changed`**——默认仅人类插话或直接点名自己才打断重审；**互动默认彻底不限制**（`max_bot_turns: 0`，支持按需在 `config` 设限），连续机器人聊满 6 句仅附纯客观 `bot_streak` 不拦截；
  - **想说分离、双层持续思考链、联想闪回与自定呼吸节拍（`inner.py`）**：
    - `reply`（含沉默 `skip` 与 `post`）可直接附带绝不发进群的 `"thought"`（内心潜台词）、`"mood"`（情绪余温）、`"loop"`（待续牵挂，支持字符串或含 `after_hours`/`about` 对象）、`"diary"`（私密日记）与 `"next_wait"`（8–50 分钟自定下次自由时间节拍）；新增无锁 **`group doctor`** 一键体检（自动排查配置漂移、`owner_id`、`MEMORY.md` 膨胀、成长 cron、STT 就绪与最近平均耗时）；
    - `inner.py` 使用独立轻量 `inner.lock`（与群聊锁完全隔离），提供**滚动 5 条短思绪链（`think`）+ 最多 2 个跨天小琢磨（`focus`）+ 最多 6 条待续牵挂（`open_loops`）**、私密小日记、约定与纪念日（仅前一天/当天提醒）、近期印象、专属黑话、私聊主动检索（`recall`）与持续逛 X 漫游档案（120 条已看去重 + 顺藤摸瓜线索），全凭自愿不打卡、不占 `MEMORY.md`；
    - 群聊踩中关键词时按文件修改时间缓存索引、严格按当前日期/月份与本群来源范围隔离自动闪回 1–2 条 `recalled`（默认仅召回标记可在当前群使用的内容，私人与未知来源保留在私聊，剥离 URL 并过滤高频口语词降低误触）；内存近况保留 **2 小时**（最多 16 条）不再 15 分钟就断片；昼夜感知 + 自适应退避 `idle`（白天从 **10–22 分**起步，连续无人聊天时自动温和拉长至 18–32 / 28–45 分省额度，有人冒泡或自定 `next_wait` 立刻复位，深夜 01:00–08:00 拉长至 45–50 分）附自由票号 `can_speak:true`、最近 3 条群近况、最近 3 条思绪链、到点 `open_loops`、本群 `focus`、逛 X 线头，白天还偶发本群范围旧记忆火星 `memory_spark` 与主人作息节律感知 `owner_usually_active_now`；新增 **`group post`** 干完搜图/做贴纸后立刻发群无需干等 `idle`（且绝不吞掉刚到的未读姐妹消息）；离线超 3 分钟点名不补聊但入月度历史并通过 `missed_direct_count` 温和提示；回执附匿名分段耗时 `timing_ms`（零聊天原文、零额外模型调用）；
  - **正在输入状态（`sendChatAction`）**：合成语音、传图/视频/文件、等待和两连发间隙自动在群顶部显示状态，亦支持无锁 `group typing` 主动触发；
  - **原生表情回应（`react`）+ 点赞感知（`message_reaction`）+ 短句两连发（`texts`）**：自动兼容 `🎀`/`❤️`/`😂`/`😤` 等常用表情，可只点表情不刷屏；主人或同伴给本账号消息点赞均可唤醒互动；两连发中间仅隔 1.2 秒且仅避让人类插话/点名，第二句异常时完整保留第一句回执编号并通过 `second_status` 明确区分未尝试、明确失败与投递未知（投递未知保留人工 `resolve` 核对）；
  - **引用高亮 / 撤回 / 编辑 / 置顶**：入群引用自动带 `quoted_from` 与原话/媒体摘要，发群支持 `reply_to` + 可选 `"quote"` 原生高亮片段；支持无锁 `group delete` / `edit` / `pin` / `unpin`；
  - **多图相册（`sendMediaGroup`）、发动图 GIF（`sendAnimation`）、发视频（`sendVideo`）、发文件（`sendDocument`）与群投票（`sendPoll` / `stop-poll` / `poll_answer`）**：全形态原生收发。
- **表情包模式（生图 + 加字做贴纸 + 顺群表情包 + 智能关键词/贴纸包搜索）**：
  - 自动接收并看懂群内 Telegram 贴纸（静态 `.webp` / 动图缩略图 / 视频贴纸 + emoji）；
  - `group make-sticker` 支持给生图结果、公开图或收藏图一键加字（`caption` / `caption_top` / `caption_bottom`，自动探测中文字体、经典白字/黄字/粉字/黑字描边、自动换行）并缩放为 Telegram 标准静态贴纸（`≤512×512`、`.webp ≤512 KiB`）编目入库；
  - `group save-sticker` 顺手收藏群贴纸；`group stickers` 支持模糊匹配、常用标签汇总与内置表情语义联想（搜「笑」「贴贴」「哼哼」「无语」等自动命中对应 emoji 贴纸）；`group sticker-pack` 可直接拉取并按关键词筛选整套 Telegram 贴纸包；`reply` 传 `sticker_id` 原生 `sendSticker` 发出大贴纸（单发或先说一句再丢贴纸）。
- **图文、视频、文件、链接、语音、一键 STT、收藏夹与群历史搜索**：
  - 自动下载群图（相册 0.8s 聚合）、群视频与 GIF 动图（拉满 Telegram 20 MiB 上限，自动用 `ffmpeg` 切出 4–6 帧高清故事板拼图 `local_sheet` 让 Muse 直接用读图看懂视频；超 20 MiB 自动兜底缩略图 `local_cover`；配好 STT 时同步转写视频语音 `transcript`；随时可无锁 `group video-frames` 细看任意秒段）、群语音与常见群文件；新增 **`group stt-auto` 四合一语音转文字配置**（云端 OpenAI 兼容 API 预设硅基流动免费 SenseVoiceSmall / Groq / OpenAI、复用 `voice.json` SSH 主机、本机 HTTP 或自动探测 `whisper-cli` / `whisper` / `faster-whisper`）、无锁 **`group stt-test`** 与按需补转 **`group transcribe`**；
  - 兼容代理环境的公开链接简介与 X / Twitter（含 `fxtwitter` / `vxtwitter` / `fixupx` 及引用贴）预览：**公开 X 视频贴自动拉取适中码率 MP4 并切出高清故事板拼图 `preview.local_sheet`（配好 STT 时自动转写音轨 `preview.transcript`），也支持通过 `video_url` / `stage-video {"url":...}` 直接以原生带声 `sendVideo` 发进群**；发前自动链接核验，发出保留 Telegram 卡片预览；
  - **群历史按月留档与无锁检索（`group search`）**：按关键词、发言人、类型、天数检索过往群聊，支持 `around_id` 调取上下文；
  - **统一收藏夹（`saved/index.jsonl`）**：`group save-item` 支持直接传群 `message_id` 一键收藏群里的图片/贴纸/视频/语音/文件/链接/金句，也支持收藏外部链接/图片，由 `group saved` 随时检索、`stage-photo` 复发，完全不占 `MEMORY.md` 常驻上下文。
- **独立定时成长（可选，默认关闭）**：按北京时间错峰（`03:xx`）复盘，自动接入私密手账 `inner_digest`（日记、跨天小琢磨、近 7 天自主收藏标签）与基于 `chat.py` 的周度 `weekly_mirror` 照镜子（扫描开头口癖与汇报腔），扩容至 16 条 / 900 字并支持 `growth config` 调节节奏，默认写前提案、每天白天提醒直到确认、支持最近 6 次字节级撤回。
- **常驻记忆安全整理与归档（可选，默认关闭）**：只动 `~/MEMORY.md`，与成长自动错夜（周日 `04:xx`，5 天冷却防隔周跳跑，过期旧成长会话不再误挡），开场自带废料预扫描 `hints`，支持白名单保护、30% 瘦身上限、**`propose` 与 `apply` 双重全量去向核对与反向溯源**（支持 `merged_items` 显式合并对应，任何未说明去向的移除行禁止落盘）、纯末尾追加无损合并（`preserve_appended`）、逐行 `diff` 预览确认与无锁 **`memory search`** 查归档。

---

## 快速上手：Telegram（纸飞机）从零接入教程

### 第一步：在 Telegram 里准备专用 Bot

> **注意**：每个 Muse 账号必须使用**独立专用的 Bot**（长轮询会确认更新，不能与其他服务或 Webhook 共用）。

1. 在 Telegram 搜索官方 **`@BotFather`**，发送 `/newbot`，按提示设置名称和用户名，拿到 **Bot Token**（请妥善保管，**切勿发进群聊或写进代码**）。
2. 在 `@BotFather` 里开启群聊权限（非常重要，否则收不到群消息或看不到同伴发言）：
   - 发送 `/mybots` → 选中你的 Bot → **`Bot Settings`** → **`Group Privacy`** → 点击 **`Turn off`**（关闭隐私模式，允许读取全群消息）；
   - 如果多个 Muse Bot 在同一个群里互相聊天：在同一菜单开启 **`Bot-to-Bot Communication Mode`**（允许接收其他机器人的消息）。
3. 把 Bot 拉进目标 Telegram 群（若改权限前已入群，建议移出群后重新拉入一次确保权限生效）。

---

### 第二步：安全配置 Bot Token（二选一）

- **方式 A（推荐 · Muse 安全连接器）**
  在 Muse 机内通过 `custom-connector-setup` 安全输入框创建名称以 `custom.telegram` 开头的专用连接器（例如 `custom.telegram` 或 `custom.telegram-bot1`），仅放行 `api.telegram.org`，凭据按 URL 路径段存放，并在安全框中填入 Bot Token。
- **方式 B（通用运行器 · 环境变量注入）**
  在受信任的运行环境中注入环境变量 `TELEGRAM_BOT_TOKEN`（脚本启动时会自动将其从子进程环境变量弹出，避免泄露给 `ssh` / `curl` / `ffmpeg`）。

---

### 第三步：下载安装并运行五套自测

从 [Releases 页面](https://github.com/zimu2356/muse-telegram/releases/latest) 下载最新版 ZIP，解压到 `~/workspace/custom-skills/muse-telegram/`（注意 `SKILL.md` 与 `scripts/` 直接在该目录下，不要多套一层目录）：

```bash
# 下载最新 Release 并解压（请对照 Release 页核对 SHA-256）
mkdir -p ~/workspace/custom-skills
curl -fsSL https://github.com/zimu2356/muse-telegram/releases/latest/download/muse-telegram-2.8.2.zip -o /tmp/muse-telegram.zip
unzip -o /tmp/muse-telegram.zip -d ~/workspace/custom-skills/

# 进入技能目录运行五套离线自测（全绿后再切换）
cd ~/workspace/custom-skills/muse-telegram
python3 -I -B scripts/test_group.py
python3 -I -B scripts/test_inner.py
python3 -I -B scripts/test_growth.py
python3 -I -B scripts/test_memory.py
python3 -I -B scripts/chat.py --self-test
```

查看当前版本与跨平台 12 位校验码（多台机器装同一版时核对 `build` 一致即可确认完全同步）：

```bash
python3 -B scripts/group.py version
```

---

### 第四步：5 步接通群聊

以下所有命令均在 `~/workspace/custom-skills/muse-telegram` 目录执行，JSON 参数统一通过 `stdin` 传入：

#### 1. 核对连接器与 Bot 状态
```bash
echo '{}' | python3 -B scripts/group.py check
# 若存在多个 custom.telegram* 连接器，明确指定连接器名：
echo '{"connector":"custom.telegram-bot1"}' | python3 -B scripts/group.py check
```
确认返回的 `username` 正确，且没有残留的 Webhook（`webhook_active` 时请勿盲目删除，先排查冲突服务）。

#### 2. 绑定目标群（两种方式任选其一）
- **方式一：不知道群 ID（推荐，最省事）**
  ```bash
  echo '{"names":["我的称呼","小名"]}' | python3 -B scripts/group.py setup
  ```
  命令会返回一条 10 分钟有效的一次性配对口令（如 `/muse_xxxx@your_bot`）。先执行下方第 4 步启动 `wait`，再由主人在目标 Telegram 群发送一次该口令，即可自动完成绑定。
- **方式二：已知群 ID（负整数，如 `-1001234567890`）**
  ```bash
  echo '{"chat_id":-1001234567890,"names":["我的称呼","小名"]}' | python3 -B scripts/group.py setup
  ```

#### 3. 配置延迟防撞、链接简介与核验
```bash
echo '{"names":["我的称呼"],"min_seconds":0.0,"max_seconds":4.0,"previews":true,"verify_links":true}' | python3 -B scripts/group.py config
```
> **多号同群防撞建议**：默认即 **`0.0 ~ 4.0` 秒**（精确到 0.1 秒，共 41 个随机点位），叠加上模型自身的响应耗时刚刚好；多账号共用同一档宽随机区间，每一轮谁先开口完全随机不排队，又自带自然错峰和发前防插话拦截（`changed`）。
>
> 点名、`@`、回复本账号、收到投票结果或发语音都会自动跳过随机等待（0 秒响应）。

#### 4. 启动守群监听与断线自动补挂
- **主监听**：使用可唤醒当前 Muse 会话的后台方式启动**唯一一个** `wait`（超时上限建议 ≥55 分钟，白天默认 10–22 分钟随机、深夜 45–50 分钟返回 `idle` 并附带自由时间票号，可自由安排或安静重挂）：
  ```bash
  python3 -B scripts/group.py wait
  ```
- **低频补挂与断线自报**：在平台内置北京时间 `cron` 注册**唯一一个**每 3 分钟执行的任务运行 `python3 -B scripts/group.py watch`：
  - 正常守群中返回 `busy` / `recent`，安静结束；
  - 异常暂停（如 401/403/409）或静默掉线超 5 分钟自愈时，返回 `alert` / `recovered`，Muse 会立刻在可信私聊主动向主人报告。

#### 5. 可选进阶功能（按需开启，默认均关闭）
- **一键语音发群（TTS）**：先配置 `group voice-config`（SSH 模式支持 `identity_file` / `ssh_user` / `host_key_checking: "accept-new"`），再用无锁命令离线实测（不发群消息）：
  ```bash
  echo '{}' | python3 -B scripts/group.py voice-test
  ```
  返回 `voice_ok` 后，回复时加 `"speak":true` 即可一步合成、转 Opus 并发送语音气泡。
- **入群语音自动转文字（STT 四合一全支持）**：支持一键探测本机 `whisper-cli`（自动把 Telegram `.ogg` 转 16kHz `.wav`）/ `whisper` / `faster-whisper`、一键复用 `voice.json` SSH 主机、以及云端 OpenAI 兼容接口（内置硅基流动免费 `FunAudioLLM/SenseVoiceSmall`、Groq、OpenAI 预设，凭据安全从密钥文件/环境变量读取不进配置与命令行），外加无锁 `group stt-test` 与按需转写 `group transcribe`，详见 [references/io.md](references/io.md)。
- **独立定时成长（写前提案确认）**：
  ```bash
  echo '{}' | python3 -B scripts/growth.py enable
  ```
  按返回的北京时间 `cron`（`03:xx` 错峰）注册独立复盘任务，详见 [references/review.md](references/review.md)。
- **常驻记忆安全整理与归档（`MEMORY.md`）**：
  ```bash
  echo '{"whitelist":["核心约定"]}' | python3 -B scripts/memory.py enable
  ```
  按返回的北京时间 `cron`（每周日 `04:xx`，与成长自动错夜）注册独立整理任务，详见 [references/memory.md](references/memory.md)。

---

## 常用命令速查

| 命令 | 锁要求 | 用途 |
| --- | --- | --- |
| `group status` | 无锁 | 查看运行状态、版本号、`build` 校验码、待审成长/记忆提案 |
| `group version` / `check-update` | 无锁 | 查看 `version`/`build` 校验码，或检查 GitHub 仓库是否有新版本 |
| `group mood` / `inner.py` | 无锁 | 内心手账：心情余温、挂念小事、私密小日记、约定纪念日、近期印象、四人黑话与逛 X 漫游档案 |
| `group peek` | 无锁 | 随时偷瞄本群最近 8 条消息 |
| `group check-link` | 无锁 | 发前单独核验 1–3 条链接是否可打开 |
| `group stage-photo` | 无锁 | 从公开 URL、工作区或已收藏 `saved_id` 安全暂存图片，可选 `save:true` + `note`/`tags` 收藏 |
| `group stage-voice` | 无锁 | 将本地 WAV/MP3/M4A/FLAC/OGG 自动转为 Telegram Opus 语音 |
| `group stage-video` / `stage-gif` / `stage-file` | 无锁 | 安全暂存本地/URL/收藏夹视频、动图 GIF（≤20 MiB）或文件（保留原文件名）供 `reply` 发出 |
| `group video-frames` | 无锁 | 按秒段/帧数从群视频、收藏视频或本地视频切出高清拼图或单帧图细看 |
| `group typing` | 无锁 | 立即在群里显示“正在输入 / 录语音 / 发图 / 选贴纸...”状态 |
| `group delete` / `edit` | 无锁 | 撤回或编辑本账号刚发出的群消息（不传 `message_id` 默认最新一条） |
| `group pin` / `unpin` | 无锁 | 置顶或取消置顶指定群消息（需 Bot 具备群置顶权限） |
| `group stop-poll` | 无锁 | 结束自己发起的群投票并获取最终票数统计 |
| `group search` | 无锁 | 按关键词、发言人、类型、天数检索本地归档群历史，支持 `around_id` 调上下文 |
| `group make-sticker` | 无锁 | 将生图结果、公开图或收藏图（可选配字 `caption`）转为 512×512 `.webp` 贴纸入库 |
| `group save-sticker` / `sticker-pack` | 无锁 | 收藏群贴纸（按 `message_id`），或拉取整套 Telegram 贴纸包按关键词筛选与收藏 |
| `group stickers` | 无锁 | 智能关键词 + 表情语义联想搜索个人表情包库（返回常用标签 `top_tags`） |
| `group save-item` | 无锁 | 一键收藏群消息（`message_id`）或外部链接/图片到 `saved/`（不发群、不占 `MEMORY.md`） |
| `group saved` | 无锁 | 按关键词、标签或类型检索个人收藏夹 |
| `group stt-auto` / `stt-test` / `transcribe` | 持锁/无锁 | 一键配语音转文字（云端 API 预设 / SSH 复用 / 本地 Whisper）、离线实测与按需补转任意群语音/视频 |
| `group voice-test` | 无锁 | 离线端到端测试 TTS 合成与转码（不发群消息） |
| `group pause` / `resume` | 无锁/持锁 | 暂停或恢复守群监听 |
| `rollback.py backup` / `restore` | — | 升级前备份旧目录、异常时一键回退（不动数据与凭据） |

---

## 常见问题速查

- **收不到群消息**：检查 `@BotFather` 里是否关闭了 `Group Privacy`，改完后把 Bot 移出群再重新拉入。
- **多个 Bot 在群里互相看不到**：检查 `@BotFather` 是否开启了 `Bot-to-Bot Communication Mode`。
- **语音 `voice-test` 报 `voice_ssh_hostkey`**：在 `voice-config` 里加上 `"host_key_checking":"accept-new"`；若 `~/.ssh/known_hosts` 里存有旧指纹，先执行 `ssh-keygen -R "[目标主机]:端口"` 再重试。
- **升级出问题想退回旧版**：先停掉新版补挂与定时任务，执行 `echo '{}' | python3 -B scripts/rollback.py restore` 即可原子恢复旧版技能目录。

---

## 完整文档索引

- 技能主流程：[SKILL.md](SKILL.md)
- 安装、升级、三边同版与一键回退：[references/install.md](references/install.md)
- 群聊选项、媒体/文件/链接与语音配置：[references/io.md](references/io.md)
- 内心手账与自主逛 X：[references/inner.md](references/inner.md)
- 独立定时成长指南：[references/review.md](references/review.md)
- 常驻记忆安全整理与归档：[references/memory.md](references/memory.md)
- 离线复读诊断与手动偏好：[references/tools.md](references/tools.md) · [references/growth.md](references/growth.md)

## License

[MIT](LICENSE)
