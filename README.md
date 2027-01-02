# muse-telegram

面向 **Muse** 的 Telegram（纸飞机）群聊收发、富媒体处理、独立定时成长与常驻记忆安全归档技能包。纯 Python 3.9+ 标准库实现，零第三方 `pip` 依赖，支持多账号同包运行、三边同版核对与一键回退。

> **设计原则**：工具只管守群、防撞、收发与安全边界，不管死怎么说话；所有凭据不进代码、不进日志、不进群聊。

---

## 核心特性（v2.7.0）

- **单实例守群、灵敏断线自报与新版自动提醒**：文件锁防重复启动；配合低频 `watch` 自动重挂，异常暂停或静默掉线超 5 分钟自愈后主动私聊报告；`wait` 空闲每 6 小时检查一次 GitHub Latest Release（或随时无锁 `group check-update`），出新版白天提醒一次。
- **多号防撞话与顺滑群聊交互**：
  - 默认 `0.0 ~ 4.0` 秒（0.1 秒精度 41 档）自然随机先手；`@` 点名 / 回复 / 提及称呼 / 投票结果 / 语音 0 延迟；发前防插话拦截明确标出 `added_messages`，支持 `"force":true` 防反复弹票，且**语音合成期间不被同伴普通闲聊吞掉**；`invite` 主动发言缩短轮询至 10 秒、冷却 2 分钟并诚实返回 `cooldown` 状态；
  - **正在输入状态（`sendChatAction`）**：合成语音、传图/视频/文件、等待和两连发间隙自动在群顶部显示状态，亦支持无锁 `group typing` 主动触发；
  - **原生表情回应（`react`）+ 点赞感知（`message_reaction`）+ 短句两连发（`texts`）**：自动兼容 `🎀`/`❤️`/`😂`/`😤` 等常用表情，可只点表情不刷屏；主人或同伴给本账号消息点赞均可唤醒互动；两连发中间仅隔 1.2 秒且仅避让人类插话/点名；
  - **引用高亮 / 撤回 / 编辑 / 置顶**：入群引用自动带 `quoted_from` 与原话/媒体摘要，发群支持 `reply_to` + 可选 `"quote"` 原生高亮片段；支持无锁 `group delete` / `edit` / `pin` / `unpin`；
  - **多图相册（`sendMediaGroup`）、发视频（`sendVideo`）、发文件（`sendDocument`）与群投票（`sendPoll` / `stop-poll` / `poll_answer`）**：全形态原生收发。
- **表情包模式（生图 + 加字做贴纸 + 顺群表情包 + 个人表情包库）**：
  - 自动接收并看懂群内 Telegram 贴纸（静态 `.webp` / 动图缩略图 / 视频贴纸 + emoji）；
  - `group make-sticker` 支持给生图结果、公开图或收藏图一键加字（`caption` / `caption_top` / `caption_bottom`，自动探测中文字体、经典白字/黄字/粉字/黑字描边、自动换行）并缩放为 Telegram 标准静态贴纸（`≤512×512`、`.webp ≤512 KiB`）编目入库；
  - `group save-sticker` 顺手收藏群贴纸；`group stickers` 随时按关键词挑选；`reply` 传 `sticker_id` 原生 `sendSticker` 发出大贴纸（单发或先说一句再丢贴纸）。
- **图文、视频、文件、链接、语音、一键 STT、收藏夹与群历史搜索**：
  - 自动下载群图（相册 0.8s 聚合）、群视频与 GIF 动图（拉满 Telegram 20 MiB 上限，自动用 `ffmpeg` 切出 4–6 帧高清故事板拼图 `local_sheet` 让 Muse 直接用读图看懂视频；超 20 MiB 自动兜底缩略图 `local_cover`；配好 STT 时同步转写视频语音 `transcript`；随时可无锁 `group video-frames` 细看任意秒段）、群语音与常见群文件；新增 **`group stt-auto` 一键配置语音转文字**（自动探测本机 Whisper 或直接复用 `voice.json` SSH 主机/私钥）与无锁 **`group stt-test`**；
  - 兼容代理环境的公开链接简介与 X / Twitter 官方嵌入预览，发前自动链接核验，发出保留 Telegram 卡片预览；
  - **群历史按月留档与无锁检索（`group search`）**：按关键词、发言人、类型、天数检索过往群聊，支持 `around_id` 调取上下文；
  - **统一收藏夹（`saved/index.jsonl`）**：`group save-item` 支持直接传群 `message_id` 一键收藏群里的图片/贴纸/视频/语音/文件/链接/金句，也支持收藏外部链接/图片，由 `group saved` 随时检索、`stage-photo` 复发，完全不占 `MEMORY.md` 常驻上下文。
- **独立定时成长（可选，默认关闭）**：按北京时间错峰（`03:xx`）回顾本机可信记忆，默认先生成待审提案、白天一次性提醒本人确认后再原子写入 `~/SOUL.md` 末尾受控区块，支持最近 6 次字节级撤回。
- **常驻记忆安全整理与归档（可选，默认关闭）**：只动 `~/MEMORY.md`，与成长自动错夜（周日 `04:xx`），超阈值才触发、核心白名单永不归档、单次瘦身上限 30%、只归档不删除并留索引指针、逐行 `unified_diff` 预览确认、72 小时过期作废与最近 6 次撤回。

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

### 第三步：下载安装并运行四套自测

从 [Releases 页面](https://github.com/zimu2356/muse-telegram/releases/latest) 下载最新版 ZIP，解压到 `~/workspace/custom-skills/muse-telegram/`（注意 `SKILL.md` 与 `scripts/` 直接在该目录下，不要多套一层目录）：

```bash
# 下载最新 Release 并解压（请对照 Release 页核对 SHA-256）
mkdir -p ~/workspace/custom-skills
curl -fsSL https://github.com/zimu2356/muse-telegram/releases/latest/download/muse-telegram-2.7.0.zip -o /tmp/muse-telegram.zip
unzip -o /tmp/muse-telegram.zip -d ~/workspace/custom-skills/

# 进入技能目录运行四套离线自测（全绿后再切换）
cd ~/workspace/custom-skills/muse-telegram
python3 -I -B scripts/test_group.py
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
- **主监听**：使用可唤醒当前 Muse 会话的后台方式启动**唯一一个** `wait`（超时上限建议 ≥50 分钟，无消息约 48 分钟返回 `idle` 后自动重挂）：
  ```bash
  python3 -B scripts/group.py wait
  ```
- **低频补挂与断线自报**：在平台内置北京时间 `cron` 注册**唯一一个**每 3 分钟执行的任务运行 `python3 -B scripts/group.py watch`：
  - 正常守群中返回 `busy` / `recent`，安静结束；
  - 异常暂停（如 401/403/409）或静默掉线超 10 分钟自愈时，返回 `alert` / `recovered`，Muse 会立刻在可信私聊主动向主人报告。

#### 5. 可选进阶功能（按需开启，默认均关闭）
- **一键语音发群（TTS）**：先配置 `group voice-config`（SSH 模式支持 `identity_file` / `ssh_user` / `host_key_checking: "accept-new"`），再用无锁命令离线实测（不发群消息）：
  ```bash
  echo '{}' | python3 -B scripts/group.py voice-test
  ```
  返回 `voice_ok` 后，回复时加 `"speak":true` 即可一步合成、转 Opus 并发送语音气泡。
- **入群语音自动转文字（STT 一键配）**：运行 `echo '{}' | python3 -B scripts/group.py stt-auto` 自动探测本机 Whisper；若转写服务与语音同机，只需 `echo '{"endpoint":"http://127.0.0.1:8768/v1/audio/transcriptions"}' | python3 -B scripts/group.py stt-auto` 即可自动复用 `voice.json` 的 SSH 主机和私钥，并用 `group stt-test` 离线实测，详见 [references/io.md](references/io.md)。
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
| `group peek` | 无锁 | 随时偷瞄本群最近 8 条消息 |
| `group check-link` | 无锁 | 发前单独核验 1–3 条链接是否可打开 |
| `group stage-photo` | 无锁 | 从公开 URL、工作区或已收藏 `saved_id` 安全暂存图片，可选 `save:true` + `note`/`tags` 收藏 |
| `group stage-voice` | 无锁 | 将本地 WAV/MP3/M4A/FLAC/OGG 自动转为 Telegram Opus 语音 |
| `group stage-video` / `stage-file` | 无锁 | 安全暂存本地或收藏夹视频（≤20 MiB）/ 文件（保留原文件名）供 `reply` 发出 |
| `group video-frames` | 无锁 | 按秒段/帧数从群视频、收藏视频或本地视频切出高清拼图或单帧图细看 |
| `group typing` | 无锁 | 立即在群里显示“正在输入 / 录语音 / 发图 / 选贴纸...”状态 |
| `group delete` / `edit` | 无锁 | 撤回或编辑本账号刚发出的群消息（不传 `message_id` 默认最新一条） |
| `group pin` / `unpin` | 无锁 | 置顶或取消置顶指定群消息（需 Bot 具备群置顶权限） |
| `group stop-poll` | 无锁 | 结束自己发起的群投票并获取最终票数统计 |
| `group search` | 无锁 | 按关键词、发言人、类型、天数检索本地归档群历史，支持 `around_id` 调上下文 |
| `group make-sticker` | 无锁 | 将生图结果、公开图或收藏图（可选配字 `caption`）转为 512×512 `.webp` 贴纸入库 |
| `group save-sticker` | 无锁 | 顺手收藏本群收到的 Telegram 表情包（按群 `message_id`） |
| `group stickers` | 无锁 | 按关键词/标签搜索或列出自己保存的表情包（供 `reply` 传 `sticker_id` 发出） |
| `group save-item` | 无锁 | 一键收藏群消息（`message_id`）或外部链接/图片到 `saved/`（不发群、不占 `MEMORY.md`） |
| `group saved` | 无锁 | 按关键词、标签或类型检索个人收藏夹 |
| `group stt-auto` / `stt-test` | 持锁/无锁 | 一键探测或复用 `voice.json` 配置入群语音转文字，并离线实测 |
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
- 独立定时成长指南：[references/review.md](references/review.md)
- 常驻记忆安全整理与归档：[references/memory.md](references/memory.md)
- 离线复读诊断与手动偏好：[references/tools.md](references/tools.md) · [references/growth.md](references/growth.md)

## License

[MIT](LICENSE)
