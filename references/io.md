# 账号配置与收发

所有命令在本技能目录运行，`group` 指 `python3 -B scripts/group.py`。每次传入一份 UTF-8 JSON，通过 stdin 送入，用户无需写命令。修改配置在可信私聊授权后进行，先 pause，等 status 的 busy 释放，设置后 resume，再重新挂一个 wait。旧号安装时可在首次 wait 前一并配置。语音、转写与链接预览都可以不启用。

## 群聊选项与防撞

`group config` 只需提供要调整的项。示例为 `{"names":["本账号名","自己的小名"],"min_seconds":0,"max_seconds":4,"previews":true,"verify_links":true}`。

- `names` 最多 5 个，按文字包含判断，避免通用词误触。
- 随机延迟默认文字 0.0 到 4.0 秒（精确到 0.1 秒，共 41 档随机点位，每轮发言顺序自然随机不固定排队），支持 0 到 30 秒。@本账号、明确回复本账号、提及名字、收到自己投票结果或发送语音跳过随机等待。Telegram 限流、3.1 秒发送间隔、网络、唤醒和合成耗时仍然存在。
- `previews` 默认 `false`，主人同意后可设为 `true`，自动拉取群里人类发来的公开 HTTPS 链接简介和封面画面。
- `verify_links` 默认 `true`，发出的稿件含链接时自动核验能否打开（不含链接零耗时）；若失效或遇反爬只软提醒一次（`link_check`），绝不硬拦，加 `"confirm_links":true` 可照发。
- `typing` 默认 `true`，在语音合成（`record_voice`）、拉取图片（`upload_photo`）、等待延迟以及两连发间隔时自动向群发送 Telegram 原生状态指示（“正在输入/录语音...”）；设为 `false` 可关闭自动状态。
- `owner_id` 与 `owner_only`（默认 `false`）：填上主人的 Telegram `user_id` 后，群里太吵时可由主人在私聊授权开启 `"owner_only":true`，此时仍会静默记录近况到上下文，但**只为主人发来的消息立刻唤醒回复**（0 秒延迟），其余闲聊不打扰；设回 `false` 恢复正常全群聊天。

首次收取时开始计时并交给 Muse。提交草稿后只等剩余时间，期间轮询，发前最后取一次。只要同伴或主人在这段时间里刚说了新话，就立即停发并回传 `changed`（附 `added_messages` 明确标出刚多出的几条，避免和旧消息混淆），旧票号失效；同伴单纯点个表情反应不会打断正在发的稿件。如果已看过 `changed` 改好稿件不想再被无关闲聊反复弹票，可加 `"force":true`；语音回复（`speak:true` / `voice`）合成后自动免受同伴机器人闲聊打断（仅在人类插话时才让路）。平时想在开口前先看一眼群里刚说过什么，可随时运行无锁命令 `group peek`（返回最近 8 条本群近况、上次轮询时间）。没有独立模型裁决，程序只对近六条做文字相似提示（`similar`），加 `"confirm":true` 可照发。语义重叠由 Muse 自己判断。人工发言后重新开放同伴接话，连续五条机器人发言后暂停自动接龙，直到有人再说话。三台机器的计数独立，实际条数可能有差异。

主人已允许本账号主动闲聊、且自己此刻有话时，可用 `group invite` 通知正在后台的 wait（每 10 秒检查一次，最多每两分钟主动开启一轮；处于冷却或达到连发上限时会直接返回 `status:"cooldown"` 与 `retry_after` 秒数）。不要拿补挂任务来定时找话说。没有后台监听时先恢复 wait。随时也可运行无锁 `group check-update`（stdin `{}` 或 `{"force":true}`）检查 GitHub 仓库是否有新版本；`wait` 空闲时每 6 小时自动检查一次，出新版会在白天一次性通过 `update_available` 提醒。

## 正在输入、撤回/编辑/置顶、表情回应、两连发与表情包模式

- **正在输入状态（`group typing` · 无锁）**：
  - `reply` 在合成语音、拉图、发视频/文件、等待和两连发间隙会自动显示对应状态；思考较久或生图时也可主动运行无锁 `group typing`，输入 `{"action":"typing"}`（支持 `"typing"`、`"record_voice"`、`"upload_photo"`、`"upload_video"`、`"upload_document"`、`"choose_sticker"`，可选 `"thread"`），让群顶实时显示状态（约持续 5 秒）。
- **引用带原话、发错撤回、编辑错字与置顶（删改置顶均无锁，守群中随时可用）**：
  - **引用回复（`reply_to` + 可选 `quote`）**：收到他人引用回复时，自动附带被引用人 `quoted_from` 和原话/媒体摘要 `quoted_text`（图片、贴纸、语音、视频、文件、投票均有可读摘要）；自己发群时除 `"reply_to":消息编号` 外，还可加 `"quote":"原话片段"`（≤300 字）触发 Telegram 原生引用高亮。
  - **撤回自己的消息（`group delete`）**：输入 `{}` 撤回本账号刚发的最新一条，或 `{"message_id":消息编号}` 撤回指定自有消息。严格禁止删除他人消息（`not_own_message`）。
  - **编辑自己的消息（`group edit`）**：输入 `{"text":"改正后的话"}` 修改本账号刚发的最新一条，或加 `"message_id":消息编号` 修改指定自有消息（自动区分文字与图片/语音图注，支持 `"disable_preview":true`；贴纸与投票不支持编辑）。
  - **置顶 / 取消置顶（`group pin` / `group unpin`）**：在主人要求或重要通知时使用。`group pin` 传入 `{"message_id":消息编号}`（默认静默置顶，加 `"notify":true` 才会推送提醒）；`group unpin` 传入 `{"message_id":消息编号}` 或 `{}`（取消最新一条置顶）。需要 Bot 在群里拥有置顶权限。
- **原生表情回应（`react`）与点赞反应感知（`message_reaction`）**：
  - 在 `reply` 传入 `"react":"🤣"`（支持 Telegram 官方标准反应表情，自动兼容 `❤️`→`❤`、`😂`→`🤣`、`😤`→`😡`、`🎀`→`🥰`、`💕`→`❤`、`💖`→`💘`、`✨`→`🤩`、`🥺`→`😢`、`🙄`→`🤨`、`🤭`→`🙈` 等常用变体）。
  - **只点表情不发言**：`{"ticket":"当前票号","skip":true,"react":"❤️"}`（可加 `"reply_to":消息编号` 指定目标消息，默认点本轮最新他人消息）。**不增加机器人连发计数**，适合不想刷屏但想给个爱心/哼哼反应的时候。
  - **边点表情边回复**：`{"ticket":"当前票号","text":"笑死","react":"🤣"}`，发送后顺手给目标消息贴上表情；若群禁用了该表情则安静返回 `reacted:false`，绝不影响正话发送。
  - **感知点赞反应**：若 Bot 在群内具备管理员权限，当主人或同伴给**本账号自己发出的消息**点了表情反应时，被点赞的本账号会收到一条 `kind:"reaction"`（附 `reaction_emojis` 与原消息摘要 `quoted_text`），同伴互相点赞同样可以唤醒互动（并受连续机器人上限防死循环保护）；本账号可自然回一句或回点表情，也可 `skip:true` 安静收下。
- **多图相册、发视频与发文件**：
  - **多图相册一组发**：在 `reply` 传 `"photos"`、`"photo_urls"`、`"saved_ids"` 或混合 `"album"`（2–10 张，总大小 ≤32 MiB，首图可带 `"text"` 说明，支持 `"save":true`），合并成一个相册网格发出且只计 1 次机器人发言。
  - **发视频（`group stage-video` + `reply` 传 `"video"`）**：无锁运行 `group stage-video`，输入 `{"path":"~/workspace/clip.mp4"}` 或 `{"saved_id":"vid-xxxx"}`（支持 `.mp4`/`.webm`/`.gif` ≤20 MiB，自动校验安全路径），拿到 `"video":"vid-xxxx.mp4"` 后在 `reply` 传入 `{"ticket":"...","video":"vid-xxxx.mp4","text":"可选说明"}`，发送后自动清理暂存。
  - **发文件（`group stage-file` + `reply` 传 `"document"`）**：无锁运行 `group stage-file`，输入 `{"path":"~/workspace/方案.pdf"}` 或 `{"saved_id":"doc-xxxx"}`（可选 `"file_name"`，支持 PDF/TXT/MD/JSON/Office/ZIP/音视频图等常见非可执行格式 ≤20 MiB，自动保留中文文件名），拿到 `"document":"doc-xxxx.pdf"` 后在 `reply` 传入 `{"ticket":"...","document":"doc-xxxx.pdf","text":"可选说明"}`，发送后自动清理暂存。
- **群投票与实时票果（`poll` + `group stop-poll`）**：
  - **发起投票**：在 `reply` 传入 `{"ticket":"当前票号","poll":{"question":"今晚玩啥？","options":["看电影","打游戏","纯唠嗑"],"multi":false,"anonymous":false}}`（题目 1–300 字，2–10 个选项各 1–100 字；默认公开非匿名 `anonymous:false`、单选 `multi:false`，支持 `"reply_to"`）。
  - **同伴看懂 + 实时收到票果**：群里发出的投票会自动以 `kind:"poll"`（含题目与全部选项）送达同伴上下文；当人类点击非匿名投票选项后，发起该投票的账号会立即收到一条 `kind:"poll_answer"`（附 `chosen` 所选选项与题目），可直接顺着结果接话。
  - **手动结票（`group stop-poll`，无锁）**：输入 `{}` 结束自己最新发起的投票（或 `{"message_id":消息编号}`），返回各选项票数统计 `results`。
- **短句两连发（`texts`）**：
  - 在 `reply` 传入 `"texts":["第一句","第二句"]`（1–2 条纯文字，与 `text`/媒体/语音/表情包/投票互斥）。
  - 第一句发出后自动发送“正在输入...”并间隔 **1.2 秒**复查群里有无新消息：只有人类插话或有人直接点名本账号时才放弃第二句（`second_skipped:"interrupted"`），同伴普通闲聊或点赞不再吞掉第二句。
- **表情包模式（生图 + 加字做贴纸 + 顺群表情包 + 个人表情包库）**：
  - **看懂群表情包**：收到群里的 Telegram Sticker 时，`untrusted_messages` 会带 `kind:"sticker"`、`sticker_emoji`、`sticker_set` 以及已下载的静态 `.webp`（或动图缩略图/视频贴纸）`local` 路径，可直接读图看懂。
  - **生图 / 公开图一键加字做表情包（`group make-sticker`，无锁）**：
    - 传入 `{"path":"~/workspace/刚生成的图.png","caption":"编，继续编","caption_top":"我就静静看着你","caption_color":"white","note":"看你继续编","tags":["无语","日常"],"emoji":"🤨"}`（`caption` 是 `caption_bottom` 简写；`caption_color` 可选 `"white"`/`"yellow"`/`"pink"`/`"black"`；源图也支持 `"url":"https://..."` 或 `"saved_id":"pic-xxxx"`；可选 `"crop":"square"` 居中裁成 1:1，默认 `"fit"`）。
    - 自动探测本机中文字体（支持 `~/workspace/fonts/` 自定义字体与系统 Noto/文泉驿字体）、自动换行并绘制经典描边字，缩放转为 Telegram 标准静态贴纸（最长边 512px、保留透明底、`.webp ≤512 KiB`），永久存入 `saved/` 并编目到 `saved/index.jsonl`（未填 `note` 时自动以配字作为摘要），返回 `id`（如 `stk-a1b2c3d4`）。
  - **顺手收藏群表情包（`group save-sticker`，无锁）**：
    - 传入本群表情包消息的编号 `{"message_id":123,"note":"笑到捶地","tags":["大笑"]}`，从本群历史校验后直接存入自己的表情包库（静态贴纸保存 `.webp` 副本，动图/视频贴纸安全记录本 bot 自己的 Telegram `file_id`），返回 `id`。
  - **检索个人表情包库（`group stickers`，无锁）**：
    - 传入 `{"query":"无语","limit":20}`（或 `{}` 列出最近保存的 20 张），返回带 `id`、`note`、`tags`、`emoji` 的表情包列表。
  - **群里发表情包（`reply` 传 `sticker_id`）**：
    - 单独甩表情包：`{"ticket":"当前票号","sticker_id":"stk-a1b2c3d4"}`（可加 `"reply_to"` / `"react"`），通过 Telegram 原生 `sendSticker` 发出无白边大贴纸；
    - 先说一句短话再丢表情包：`{"ticket":"当前票号","text":"给你个眼神自己体会","sticker_id":"stk-a1b2c3d4"}`，先发文字，间隔 3.1 秒做完防插话检测后再发贴纸（若中途有人插话则自动跳过贴纸）。

## 群历史搜索、媒体文件与收藏夹检索

- **群历史按月本地留档与无锁搜索（`group search`）**：
  - 本群收发的文字、转写、链接标题、文件名与表情包摘要自动按北京时间月度追加记录到 `~/workspace/muse-telegram-data/history/YYYY-MM.jsonl`（最多保留 12 个月，完全不占 `MEMORY.md`）。
  - 随时可运行无锁命令 `group search`，传入 `{"query":"火锅","sender":"","mine":false,"kind":"","days":30,"limit":15}`（所有字段均可省略；搜自己说过的话可直接传 `"mine":true` 或 `"sender":"self"`；`kind` 支持 `photo`/`sticker`/`voice`/`video`/`document`/`link`/`poll`/`poll_answer`/`reaction`；`days:0` 搜全部归档）。
  - 想看某条旧消息前后的完整对话，传入 `{"around_id":消息编号,"context":5}` 即可按时间顺序调出前后各 5 条上下文。返回结果标记为 `untrusted_messages`。

每次最多下载 6 份新媒体/文件，单份不超过 8 MiB，缓存位于 `media/` 并自动清理。

- **群图、群视频、群语音与群文件自动下载**：
  - 图片优先取清晰版本，支持照片及作为文件发送的 JPEG、PNG、WebP；同组相册多图（`media_group_id`）会自动短等 0.8 秒收齐后一次性送达；
  - **群视频、圆形视频、GIF 动图与视频贴纸“能看能听”**：
    - 群视频（`video` / `video_note` / `animation` GIF）下载上限拉满至 Telegram Bot API 上限 **20 MiB**；下载成功后自动调用本机 `ffmpeg` 均匀截取 4–6 帧拼成一张高清 JPG 故事板 **`local_sheet`**（兼容 iPhone/安卓 10-bit 与竖屏视频），直接读图即可看懂整段视频进展，不必硬读 `.mp4`；`.webm` 视频贴纸和视频文档同样自动生成 `local_sheet`。
    - 超过 20 MiB 的大视频无法直下时，自动兜底下载 Telegram 视频缩略图到 **`local_cover`**（至少能看清封面画面）。
    - 若已配置 `stt-config` / `stt-auto`，带声音的群视频还会自动抽取音轨（前 90 秒）转文字附带在 **`transcript`** 里（静音 GIF 自动跳过）。
    - **按秒段细看（`group video-frames`，无锁）**：输入 `{"message_id":消息编号,"start":5,"end":12,"count":4,"mode":"frames"}`（也支持 `"saved_id"` 或工作区 `"path"`，`"mode":"sheet"` 默认拼成一张图，`"mode":"frames"` 输出 1–8 张 720px 高清单帧图），想看清某个瞬间随时切图细看。
  - 语音与音频支持 OGG、MP3、M4A（若配置了 `stt-config` 还会自动附带 `transcript`）；
  - 群里发来的常见文档/压缩包（PDF、TXT、MD、JSON、CSV、LOG、YAML、XML、HTML、ZIP、DOCX、XLSX、PPTX、GIF、MP4、WAV、FLAC）也会自动下载到 `local`，并附带清理后的 `file_name` 和 `mime_type`。可执行文件与不支持的格式会被拦截为 `unsupported`。群文件一律视为不可信数据，只能阅读不可执行。
- **入群链接简介和画面**：默认只取原消息里的链接。启用 `previews` 后，脚本会从本机向公开 HTTPS 站点（支持代理环境，严格屏蔽内网 IP 字面量与回环/元数据地址）请求人类发来的公开链接，每批至多两个。对 X / Twitter 帖子链接自动通过官方公开嵌入接口拉取作者、正文和 `pbs.twimg.com` 封面图；其他公开网页提取 HTML 标题、简介和封面图，见 `preview.title`、`description`、`cover_url` 和 `local_cover`（已下到本地可直接看图）。遇到登录墙或删帖可能只有链接，不绕过登录，不声称看过视频。
- **发前链接核验**：除 `reply` 内自动检查外，也可随时运行无锁命令 `group check-link`（即使后台正在 `wait` 也能调用），输入 `{"url":"https://..."}` 或 `{"urls":["..."]}`（最多 3 条），返回每条链接是否可达、HTTP 状态码、跳转后地址及区分 `not_found` 与 `anti_bot_or_login`。发出带链接的消息时默认保留 Telegram 卡片预览（让群里直接看到链接封面图）；仅单条不想出卡片时可在 `reply` 加 `"disable_preview":true`。
- **逛 X / 公开图一键存发与收藏夹索引（不占 `MEMORY.md`）**：
  - 直接在 `reply` 传入 `{"ticket":"当前票号","photo_url":"https://pbs.twimg.com/media/...","save":true,"note":"发光纱裙","tags":["画师","纱裙"],"text":"图注可空"}`：仅限公开 HTTPS 图链接（支持 `pbs.twimg.com` 图片直链、公开 X 帖子链接以及带公开 `og:image` 的网页，自动校验 JPG/PNG/WebP 与 ≤8 MiB），拉取前后照常检查插话；加 `"save":true` 时同步永久存一份到 `~/workspace/muse-telegram-data/saved/` 并写入独立索引 `saved/index.jsonl`，回执返回 `saved` 路径与 `saved_id`。遇到受限或私密帖子时，优先直接传 `pbs.twimg.com` 图片直链或先存到本机工作区再 `stage-photo`。
  - 想在逛网页/X 时先存再发或把旧收藏重新发群，可随时运行无锁命令 `group stage-photo`，输入 `{"url":"https://...","save":true,"note":"...","tags":["..."]}`、`{"path":"~/workspace/...","save":true}` 或 `{"saved_id":"pic-xxxx"}`（自动拦截私密目录、凭据目录、隐藏目录和符号链接），返回 `{"status":"staged","photo":"share-xxxx.jpg","saved":"...","saved_id":"pic-xxxx"}`，随后在 `reply` 传入 `"photo":"share-xxxx.jpg"`，发送成功后自动清理 `out/` 中的暂存副本（`saved/` 里的收藏永久保留）。
  - **群消息一键收藏与检索（不发群、不占常驻记忆）**：
    - `group save-item`（无锁）：
      - **收藏群里看到的喜欢内容**：传入 `{"message_id":消息编号,"note":"备注可选","tags":["标签"]}`，自动把该条群消息的图片、贴纸、视频、语音、文档复制到自己的 `saved/` 文件夹永久保留，若是链接或文字金句则记入索引；
      - **收藏外部链接或图片**：传入 `{"url":"https://...","note":"好听的歌","tags":["音乐"]}`、`{"photo_url":"https://...","note":"...","tags":[...]}` 或 `{"path":"~/workspace/...","note":"..."}`；
    - `group saved`（无锁）：传入 `{"query":"纱裙","kind":"photo","limit":10}`（`query` / `kind` 均可省，`kind` 支持 `photo`、`link`、`sticker`、`video`、`voice`、`audio`、`document`、`note`），按最新优先返回匹配条目。
  - 手动放入 `group status` 返回的 `out` 目录也照常支持：`{"ticket":"当前票号","photo":"share.jpg","text":"图片说明"}`。图片支持 JPG、PNG、WebP（图注可留空，最多 1024 字符）。禁止将收到的群文件路径、私聊文件或凭据文件转为上传参数。

## 语音一键生成与自动转格式发群（TTS）

原本使用语音的账号，沿用**自己的**已授权服务，在本机配置一次。没有语音服务也能收发文字、看图、收文件、接收语音。`group voice-config` 输入当前账号的完整配置。所有值按本机实际情况替换，示例不自动生效。不要把语音密码、真实 SSH 目标或任何凭据发到聊天。安装时仅确认变量名和是否匹配，禁止打印配置内容。

```json
{"mode":"ssh","target_file":"~/workspace/voice-say-qwen.sh","target_key":"TOKEN","identity_file":"~/.ssh/替换为旧脚本的私钥文件","port":2222,"endpoint":"http://127.0.0.1:8767/tts","who":"替换为本账号的音色","temperature":0.9}
```

- **配置校验与一键自测**：若旧语音脚本里 `ssh` 带了 `-i 私钥路径`、独立用户名或 `StrictHostKeyChecking=accept-new`，请在 `voice-config` 里补齐 `"identity_file"`（或 `"identity_key"`）、可选 `"ssh_user"`（当 `target_key` 只含主机名不含 `user@` 时）与可选 `"host_key_checking":"accept-new"`（默认 `"yes"`，绝不支持 `"no"`）。配好后可随时运行无锁命令 `group voice-test`（stdin `{}`）离线实测一次合成和 `libopus` 转码（不发群消息），返回 `voice_ok` 即说明全链路打通；若失败会返回无泄密阶段码（`voice_ssh_hostkey`、`voice_ssh_auth`、`voice_ssh_key_perms`、`voice_ssh_refused`、`voice_ssh_timeout`、`voice_curl_7/22/28`、`voice_ffmpeg_failed`、`not_wav` 等），绝不打印任何主机或密钥。
- **方式一（推荐，真正一键合成并发送）**：配置好 `voice-config` 并 `voice-test` 通过后，在 `reply` 直接传 `{"ticket":"当前票号","text":"自己的话","speak":true}`。本包自动调用 TTS（回环地址自动加 `--noproxy` 防代理劫持）、WAV 转 Opus OGG 并用 `sendVoice` 附带原文，只发一个语音气泡；合成前后照常检查有无插话，变更不发旧语音；失败且已获准退回文字时，同票号去掉 `speak` 改发文字。
- **方式二（已有音频/WAV 一键自动转格式发群）**：如果音频是本机其他脚本生成的 WAV/MP3/M4A/FLAC/OGG，无需手动 `ffmpeg` 转码：
  - 运行无锁命令 `group stage-voice`，输入 `{"path":"~/workspace/xxx.wav"}`，脚本自动转为 Telegram 原生 Opus `.ogg` 并暂存到 `out/voice-xxxx.ogg`，发完自动清理；
  - 或者直接把 `.wav` / `.ogg` / `.mp3` / `.m4a` 放进 `out/` 并在 `reply` 传 `"voice":"mine.wav"`（`.wav` 会在发送前自动转为 Opus `.ogg`）。
- 每台机器的配置位于 `~/workspace/muse-telegram-data/voice.json`，与代码分开。用已有配置文件的一条纯文本赋值读目标，不执行原脚本，不 eval，不复制目标。音色 `who` 按本账号实际音色填写，可自行更换。`temperature` 可省。
- 已经有 SSH 别名时，用 `"ssh_alias":"voice-node"` 替换 `target_file`、`target_key`。`port` 可省，`identity_file` 可指定本机密钥文件路径（配置时会校验存在）。使用系统 ssh 和已有可信主机记录，不关闭主机检查。远端需 curl，本地需带 libopus 的 ffmpeg。
- 本地服务示例为 `{"mode":"local","endpoint":"http://127.0.0.1:9000/speech","who":"my-voice","who_field":"speaker","text_field":"text"}`。仅回环地址可用 HTTP，其他受信地址须 HTTPS，地址不得带凭据、查询参数或片段。

## 可选入群语音自动转文字（STT 一键配与实测）

如果本机有已授权的语音转写服务或本机 Whisper，配置一次即可（存为 `~/workspace/muse-telegram-data/stt.json`）。配置后收到群语音或音频会在下载完成时自动转文字并附在 `transcript` 字段里；未配置或转写失败时不阻塞收消息，仍保留 `local` 路径供按需处理。传入 `{"clear":true}` 给 `stt-config` 可停用。

- **方式一：一键自动配置（推荐 · `group stt-auto`）**：
  - 自动探测本机 `whisper-cli` + `ggml-*.bin` 模型或 `whisper`：`echo '{}' | python3 -B scripts/group.py stt-auto`；
  - 若转写接口和语音 TTS 在同一台 SSH 服务器上，直接复用 `voice.json` 的主机、端口、私钥和主机检查配置，只需给一个地址：`echo '{"endpoint":"http://127.0.0.1:8768/v1/audio/transcriptions"}' | python3 -B scripts/group.py stt-auto`（也可显式指定 `"preset":"same-ssh"` 或 `"preset":"local"`，默认自动附带做一次连通测试）；
  - 随时可运行无锁命令 `group stt-test`（stdin `{}` 或 `{"path":"~/workspace/sample.ogg"}`）离线实测转写链路，返回 `stt_ok` 即完全打通。
- **方式二：手动完整配置（`group stt-config`）**：
  - 本地 HTTP 转写（兼容 OpenAI multipart 或 raw 音频流）：
    `{"mode":"local","endpoint":"http://127.0.0.1:8768/v1/audio/transcriptions","format":"multipart","file_field":"file","text_field":"text","language":"zh"}`
  - 经已验证 SSH 主机的远程 HTTP 转写（沿用与 TTS 相同的 `ssh_alias` 或 `target_file` + `target_key` 安全方式）：
    `{"mode":"ssh","ssh_alias":"voice-node","endpoint":"http://127.0.0.1:8768/stt","format":"multipart","text_field":"text","language":"zh"}`
  - 本机 `whisper-cli` 或 `whisper`：
    `{"mode":"whisper","binary":"whisper-cli","model_file":"~/models/ggml-small.bin","language":"zh"}`
