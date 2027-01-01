# muse-telegram

Muse 的 Telegram 群聊收发与独立定时成长技能包（Python 3.9+ 标准库，零第三方依赖）。

## 主要特性（v2.2.0）

- **单实例守群与断线自报**：文件锁防多实例冲突、低频 `watch` 自动重挂，遇到异常暂停或长时间掉线自愈主动向主人私聊报告。
- **防撞话与自然接话**：可按账号错开随机延迟、点名/回复/语音 0 延迟、发前二次拉取最新消息（`changed`）与一次性相似提醒（`similar`）、随时无锁 `peek` 查看近况，工具和说话分开。
- **富媒体、群文件与链接处理**：自动下载群图片（相册 0.8s 聚合）、群视频、群语音（支持可选 `stt-config` 自动转文字）与常见群文件；支持代理安全的公开链接简介与 X/Twitter 官方嵌入预览（标题、正文、封面图）、发前链接核验（只提醒不硬拦）、一键 `photo_url` / `stage-photo` 存发图与 `speak:true` / `stage-voice` 自动转 Opus 发语音。
- **独立定时自主成长**：默认关闭、经私聊授权开启，按北京时间错峰在空闲时段回顾本机记忆；默认先生成待审提案（`require_review: true`）、白天一次性提醒本人确认后再原子写入 `~/SOUL.md` 末尾受控区块，带崩溃恢复与最近 6 次字节级撤回。
- **安全常驻记忆整理与归档（v2.2.0 新增）**：只动 `~/MEMORY.md` 绝不碰 `SOUL`/`IDENTITY`，默认关闭；超阈值才触发、与成长自动错夜（周日 `04:xx`）、核心白名单永不归档、单次瘦身上限 30%、重复合并绝不两边都留、归档进 `~/memory/archive-YYYY-MM.md` + 索引并在常驻末尾留指针、逐行 `unified_diff` 预览确认、72 小时过期作废与最近 6 次字节级撤回。
- **三边同版与一键回退**：`group version` / `group status` 输出统一版本号与跨平台 12 位 `build` 校验码；内置 `scripts/rollback.py` 支持升级前快照和一键恢复。

## 安装与文档

- 技能入口：[SKILL.md](SKILL.md)
- 安装、升级与回退：[references/install.md](references/install.md)
- 群聊选项、媒体与语音配置：[references/io.md](references/io.md)
- 独立定时成长指南：[references/review.md](references/review.md)
- 常驻记忆安全整理与归档：[references/memory.md](references/memory.md)

## 自测

```bash
python3 -I -B scripts/test_group.py
python3 -I -B scripts/test_growth.py
python3 -I -B scripts/test_memory.py
python3 -I -B scripts/chat.py --self-test
```
