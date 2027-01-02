"""Muse Telegram group traffic. Python 3.9+, stdlib. Invoke with -I."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import secrets
import sys
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from urllib import request as urlreq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transport import Telegram, Failure
from media import (attachment, check_links, clean_filename, doc_extension, enrich, extension,
                   extract_urls, extract_video_audio, extract_video_frames, fetch_animation,
                   fetch_photo, fetch_video, image_dimensions, normalize_animation, safe_url, to_sticker_webp,
                   x_status_id, DOC_EXTS, LIMIT, STICKER_LIMIT, VIDEO_LIMIT)

MAX_BOTS = 0
TTL = 180
HISTORY_TTL = 7200
INVITE_COOLDOWN = 30
IDLE_LOW_MIN = 10
IDLE_HIGH_MIN = 22
SYNTH_KINDS = frozenset({'poll_answer', 'reaction'})
VERSION = '2.8.2'


def bot_limited(s):
    cap = s.get('max_bots', MAX_BOTS)
    return isinstance(cap, int) and cap > 0 and s.get('bots', 0) >= cap
GITHUB_LATEST_API = 'https://api.github.com/repos/zimu2356/muse-telegram/releases/latest'
SKILL_ROOT = Path(__file__).resolve().parent.parent
CST = dt.timezone(dt.timedelta(hours=8))
ALBUM_TOTAL_LIMIT = 32 * 1024 * 1024
CHAT_ACTIONS = frozenset({'typing', 'upload_photo', 'upload_video', 'upload_document', 'record_voice', 'choose_sticker'})
SAVED_KINDS = frozenset({'photo', 'link', 'sticker', 'gif', 'video', 'voice', 'audio', 'document', 'note'})
EMOJI_MOOD_WORDS = {
    '😂': '笑 笑死 哈哈 搞笑 大笑 乐 laugh',
    '🤣': '笑 笑死 哈哈 搞笑 大笑 捶地 乐 laugh',
    '😁': '笑 开心 咧嘴 嘿嘿 乐 happy',
    '❤': '爱 爱心 喜欢 贴贴 比心 甜 love heart',
    '❤️': '爱 爱心 喜欢 贴贴 比心 甜 love heart',
    '🥰': '爱 贴贴 喜欢 撒娇 甜 开心 love cute',
    '😍': '爱 喜欢 花痴 好看 绝美 love',
    '😘': '亲亲 么么 贴贴 飞吻 撒娇 kiss',
    '💘': '心动 爱 喜欢 丘比特 love',
    '😡': '气 生气 哼 哼哼 怒 炸毛 angry',
    '🤬': '气 骂 炸毛 暴躁 怒 angry',
    '😤': '哼 哼哼 傲娇 气 吃醋 huff',
    '😢': '哭 委屈 难过 呜呜 泪 sad cry',
    '😭': '哭 大哭 委屈 破防 呜呜 cry',
    '🥺': '委屈 撒娇 求求 楚楚可怜 cute',
    '🙄': '无语 白眼 翻白眼 嫌弃 speechless',
    '🤨': '怀疑 嫌弃 无语 挑眉 盯 doubt',
    '😐': '无语 麻了 呆滞 面无表情 meh',
    '🙈': '害羞 捂脸 娇羞 没眼看 shy',
    '😳': '害羞 脸红 惊呆 shy',
    '🤭': '偷笑 捂嘴 害羞 坏笑',
    '👍': '赞 棒 厉害 可以 认可 good',
    '👏': '鼓掌 厉害 棒 夸夸 clap',
    '🎉': '庆祝 开心 恭喜 撒花 party',
    '😴': '困 睡 晚安 睡觉 sleep',
    '🥱': '困 哈欠 无聊 晚安 sleepy',
    '🤔': '思考 疑惑 问号 想想 think',
    '😎': '酷 墨镜 帅 大佬 装酷 cool',
    '👻': '搞怪 调皮 鬼脸 吓你 funny',
    '🤡': '小丑 搞怪 尴尬 整活 clown',
    '🤪': '搞怪 疯癫 调皮 沙雕',
    '😈': '坏笑 调皮 傲娇 恶魔',
    '😱': '震惊 吓 惊呆 尖叫 shock',
    '🤯': '震惊 炸裂 脑子炸了 shock',
    '🙏': '拜托 谢谢 祈祷 辛苦了 thanks',
    '🔥': '火 绝了 厉害 燃 fire',
    '💯': '满分 厉害 绝了 100',
    '💔': '心碎 破防 难过 伤心',
    '💅': '傲娇 优雅 淡定 御姐 哼',
    '👀': '偷看 吃瓜 围观 盯 暗中观察',
    '🤗': '抱抱 贴贴 安慰 乖 hug',
    '🫡': '收到 遵命 敬礼 好的 ok',
}
STICKER_SET_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')
REACTIONS = frozenset({
    '👍', '👎', '❤', '🔥', '🥰', '👏', '😁', '🤔', '🤯', '😱', '🤬', '😢', '🎉', '🤩',
    '🤮', '💩', '🙏', '👌', '🕊', '🤡', '🥱', '🥴', '😍', '🐳', '❤‍🔥', '🌚', '🌭', '💯',
    '🤣', '⚡', '🍌', '🏆', '💔', '🤨', '😐', '🍓', '🍾', '💋', '🖕', '😈', '😴', '😭',
    '🤓', '👻', '👨‍💻', '👀', '🎃', '🙈', '😇', '😨', '🤝', '✍', '🤗', '🫡', '🎅', '🎄',
    '☃', '💅', '🤪', '🗿', '🆒', '💘', '🙉', '🦄', '😘', '💊', '🙊', '😎', '👾', '🤷‍♂',
    '🤷', '🤷‍♀', '😡',
})
REACTION_ALIAS = {
    '❤️': '❤', '❤️‍🔥': '❤‍🔥', '🕊️': '🕊', '✍️': '✍', '☃️': '☃',
    '🤷‍♂️': '🤷‍♂', '🤷‍♀️': '🤷‍♀', '⚡️': '⚡', '😂': '🤣', '😤': '😡',
    '🎀': '🥰', '💕': '❤', '💖': '💘', '💗': '❤', '💓': '❤', '🌸': '🥰',
    '✨': '🤩', '😆': '😁', '😅': '😁', '🥺': '😢', '🙄': '🤨', '😒': '🤨',
    '💢': '🤬', '🤭': '🙈', '😏': '😈', '🙏🏻': '🙏', '👍🏻': '👍', '👏🏻': '👏',
}
STICKER_FID_RE = re.compile(r'^[A-Za-z0-9_-]{10,200}$')


def parse_semver(tag):
    m = re.match(r'^v?(\d+)\.(\d+)\.(\d+)', str(tag or '').strip())
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def check_update(root, force=False, now=None):
    t = time.time() if now is None else now
    cache = root / 'update_check.json'
    if not force and cache.is_file() and not cache.is_symlink():
        try:
            old = json.loads(cache.read_text('utf8'))
            if isinstance(old, dict) and t - old.get('checked_at', 0) < 21600 and old.get('latest'):
                old['current'] = VERSION
                old['update_available'] = parse_semver(old['latest']) > parse_semver(VERSION)
                return old
        except Exception:
            pass
    req = urlreq.Request(GITHUB_LATEST_API, headers={
        'User-Agent': 'MuseTelegram/' + VERSION,
        'Accept': 'application/vnd.github+json',
    })
    try:
        with urlreq.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read(65536).decode('utf-8', 'replace'))
    except Exception:
        raise Failure('update_check_failed') from None
    tag = str(data.get('tag_name') or '').strip()
    if not tag or parse_semver(tag) == (0, 0, 0):
        raise Failure('update_check_failed')
    latest = tag.lstrip('v')
    info = dict(
        status='ok', current=VERSION, latest=latest, tag=tag,
        update_available=parse_semver(latest) > parse_semver(VERSION),
        title=str(data.get('name') or tag)[:160],
        url=str(data.get('html_url') or 'https://github.com/zimu2356/muse-telegram/releases/latest')[:300],
        checked_at=int(t),
    )
    try:
        tmp = root / 'update_check.tmp'
        tmp.write_text(json.dumps(info, ensure_ascii=False), 'utf8')
        tmp.replace(cache)
    except Exception:
        pass
    return info


def update_reminder_info(root, now=None):
    try:
        t = time.time() if now is None else now
        hour = dt.datetime.fromtimestamp(t, CST).hour
        if not (9 <= hour < 22):
            return None
        info = check_update(root, force=False, now=t)
        if not info.get('update_available'):
            return None
        stamp = root / '.update_reminded'
        if stamp.is_file() and stamp.read_text('utf8').strip() == info['tag']:
            return None
        stamp.write_text(info['tag'], 'utf8')
        return dict(current=info['current'], latest=info['latest'], tag=info['tag'],
                    title=info.get('title', ''), url=info.get('url', ''))
    except Exception:
        return None


def send_action(api, chat_id, action='typing', thread=None):
    if action not in CHAT_ACTIONS or not chat_id:
        return False
    fields = {'chat_id': chat_id, 'action': action}
    if thread:
        fields['message_thread_id'] = int(thread)
    try:
        api('sendChatAction', fields)
        return True
    except Failure:
        return False


def append_history(root, rows):
    if not rows:
        return
    hdir = root / 'history'
    hdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    buckets = {}
    for r in rows:
        ts = int(r.get('date') or time.time())
        t = dt.datetime.fromtimestamp(ts, CST)
        key = t.strftime('%Y-%m')
        rec = dict(
            id=r['id'], date=ts, time=t.strftime('%Y-%m-%d %H:%M'),
            sender_id=r.get('sender_id', 0), name=r.get('name', ''),
            bot=bool(r.get('bot')), text=str(r.get('text', ''))[:1000],
        )
        if r.get('username'):
            rec['username'] = r['username']
        if r.get('self'):
            rec['self'] = True
        if r.get('kind'):
            rec['kind'] = r['kind']
        if r.get('mute'):
            rec['mute'] = True
        if r.get('file_name'):
            rec['file_name'] = r['file_name']
        if r.get('transcript'):
            rec['transcript'] = str(r['transcript'])[:1000]
        if r.get('links'):
            rec['links'] = r['links'][:6]
        if r.get('sticker_emoji'):
            rec['sticker_emoji'] = r['sticker_emoji']
        if r.get('reply_to'):
            rec['reply_to'] = r['reply_to']
        if r.get('quoted_from'):
            rec['quoted_from'] = str(r['quoted_from'])[:64]
        if r.get('quoted_text'):
            rec['quoted_text'] = str(r['quoted_text'])[:240]
        if r.get('deleted'):
            rec['deleted'] = True
        if r.get('edited'):
            rec['edited'] = True
        if r.get('missed'):
            rec['missed'] = True
        pv = r.get('preview')
        if isinstance(pv, dict) and pv.get('title'):
            rec['preview_title'] = str(pv['title'])[:240]
        buckets.setdefault(key, []).append(rec)
    for ym, items in buckets.items():
        path = hdir / (ym + '.jsonl')
        with path.open('a', encoding='utf8') as f:
            for item in items:
                f.write(json.dumps(item, ensure_ascii=False) + '\n')
            f.flush()
            os.fsync(f.fileno())
    files = sorted((p for p in hdir.glob('????-??.jsonl') if p.is_file() and not p.is_symlink()), reverse=True)
    for old in files[12:]:
        old.unlink(missing_ok=True)


def record_timing(root, entry):
    """Append anonymous stage timing sample (zero message text or sender info), capped to 100 entries."""
    try:
        path = root / 'timing.jsonl'
        with path.open('a', encoding='utf8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')
        lines = path.read_text('utf8', errors='replace').splitlines()
        if len(lines) > 150:
            tmp = root / ('timing.' + secrets.token_hex(4) + '.tmp')
            tmp.write_text('\n'.join(lines[-100:]) + '\n', 'utf8')
            tmp.replace(path)
    except Exception:
        pass


def load_history_records(root, days=30, now=None):
    hdir = root / 'history'
    if not hdir.is_dir() or hdir.is_symlink():
        return []
    t = time.time() if now is None else now
    cutoff = (t - days * 86400) if days > 0 else 0
    cutoff_ym = dt.datetime.fromtimestamp(cutoff, CST).strftime('%Y-%m') if cutoff > 86400 else ''
    files = sorted(p for p in hdir.glob('????-??.jsonl') if p.is_file() and not p.is_symlink())
    out = []
    for f in files:
        if cutoff_ym and f.stem < cutoff_ym:
            continue
        for line in f.read_text('utf8', errors='replace').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and obj.get('id') is not None:
                    if cutoff and obj.get('date', 0) < cutoff:
                        continue
                    out.append(obj)
            except Exception:
                continue
    return out


def search_history(root, cfg, now=None):
    query = cfg.get('query', '')
    sender = cfg.get('sender', '')
    if (cfg.get('mine') is True or cfg.get('self_only') is True) and not sender:
        sender = 'self'
    kind = cfg.get('kind', '')
    around_id = cfg.get('around_id')
    if not isinstance(query, str) or not isinstance(sender, str) or not isinstance(kind, str):
        raise Failure('invalid_config')
    try:
        days = int(cfg.get('days', 30))
        limit = max(1, min(int(cfg.get('limit', 15)), 50))
        ctx = max(1, min(int(cfg.get('context', 5)), 15))
    except Exception:
        raise Failure('invalid_config') from None
    if not 0 <= days <= 365:
        raise Failure('invalid_config')
    if kind and kind not in ('photo', 'sticker', 'gif', 'voice', 'audio', 'video', 'document', 'link', 'poll', 'poll_answer', 'reaction'):
        raise Failure('invalid_config')
    records = load_history_records(root, days=0 if around_id is not None else days, now=now)
    deleted_ids = {r['id'] for r in records if r.get('deleted')}
    edited_map = {}
    for r in records:
        if r.get('edited') and r.get('id') is not None:
            edited_map[r['id']] = r.get('text', '')
    clean = []
    for r in records:
        if r.get('deleted') or r.get('edited') or r.get('id') in deleted_ids:
            continue
        if r['id'] in edited_map:
            r = dict(r, text=edited_map[r['id']], edited=True)
        clean.append(r)
    records = clean
    if around_id is not None:
        if type(around_id) is not int or around_id <= 0:
            raise Failure('invalid_config')
        pos = next((i for i in range(len(records) - 1, -1, -1) if records[i].get('id') == around_id), None)
        if pos is None:
            return dict(status='ok', count=0, untrusted_messages=[])
        sliced = records[max(0, pos - ctx):pos + ctx + 1]
        return dict(status='ok', count=len(sliced), untrusted_messages=sliced)
    tokens = [tok for tok in query.strip().lower().split() if tok]
    sender_q = sender.strip().lower()
    matches = []
    for item in reversed(records):
        if kind == 'link':
            if not item.get('links'):
                continue
        elif kind == 'gif':
            if not (item.get('kind') == 'gif' or (item.get('kind') == 'video' and item.get('mute'))):
                continue
        elif kind and item.get('kind') != kind:
            continue
        if sender_q:
            if sender_q == 'self':
                if not item.get('self'):
                    continue
            else:
                who_hay = (item.get('name', '') + ' ' + item.get('username', '')).lower()
                if sender_q not in who_hay:
                    continue
        if tokens:
            hay = ' '.join([
                item.get('text', ''), item.get('transcript', ''), item.get('file_name', ''),
                ' '.join(item.get('links') or []), item.get('preview_title', ''),
                item.get('sticker_emoji', ''), item.get('name', ''),
            ]).lower()
            if not all(tok in hay for tok in tokens):
                continue
        matches.append(item)
        if len(matches) >= limit:
            break
    return dict(status='ok', count=len(matches), untrusted_messages=matches)


def find_group_message(root, mid=None, self_only=False):
    hist = load_history_records(root, days=0)
    deleted = {r['id'] for r in hist if r.get('deleted')}
    recent = read(root).get('history', [])
    synth = ('poll_answer', 'reaction')
    pool = ([r for r in hist if not r.get('deleted') and not r.get('edited') and r.get('kind') not in synth]
            + [r for r in recent if r.get('kind') not in synth])
    if mid is None:
        if not self_only:
            raise Failure('message_not_found')
        row = next((r for r in reversed(pool) if r.get('self') and r.get('id') not in deleted), None)
        if row is None:
            raise Failure('message_not_found')
        return row
    if type(mid) is not int or mid <= 0:
        raise Failure('message_not_found')
    if mid in deleted:
        raise Failure('message_not_found')
    row = next((r for r in reversed(pool) if r.get('id') == mid), None)
    if row is None:
        raise Failure('message_not_found')
    if self_only and not row.get('self'):
        raise Failure('not_own_message')
    return row


def delete_own_message(root, cfg):
    s = read(root)
    if (root / 'paused').exists() or not s.get('chat'):
        raise Failure('inactive')
    row = find_group_message(root, cfg.get('message_id'), self_only=True)
    api = Telegram(s.get('connector'), s.get('bot'))
    api('deleteMessage', {'chat_id': s['chat'], 'message_id': row['id']})
    append_history(root, [dict(id=row['id'], date=int(time.time()), sender_id=s.get('bot', 0),
                               name=s.get('username', ''), bot=True, self=True, text='', deleted=True)])
    return dict(status='deleted', message_id=row['id'])


def edit_own_message(root, cfg):
    s = read(root)
    if (root / 'paused').exists() or not s.get('chat'):
        raise Failure('inactive')
    raw_text = cfg.get('text', '')
    if not isinstance(raw_text, str):
        raise Failure('text_length')
    text = raw_text.strip()
    row = find_group_message(root, cfg.get('message_id'), self_only=True)
    if row.get('kind') == 'sticker':
        raise Failure('cannot_edit_sticker')
    if row.get('kind') == 'poll':
        raise Failure('cannot_edit_poll')
    is_media = row.get('kind') in ('photo', 'voice', 'audio', 'video', 'gif', 'document')
    if not (0 if is_media else 1) <= len(text) <= (1024 if is_media else 4096):
        raise Failure('text_length')
    api = Telegram(s.get('connector'), s.get('bot'))
    fields = {'chat_id': s['chat'], 'message_id': row['id']}
    if is_media:
        fields['caption'] = text
        api('editMessageCaption', fields)
    else:
        fields['text'] = text
        if cfg.get('disable_preview') is True:
            fields['link_preview_options'] = '{"is_disabled":true}'
        api('editMessageText', fields)
    append_history(root, [dict(id=row['id'], date=int(time.time()), sender_id=s.get('bot', 0),
                               name=s.get('username', ''), bot=True, self=True, text=text, edited=True)])
    return dict(status='edited', message_id=row['id'])


def pin_group_message(root, cfg, unpin=False):
    s = read(root)
    if (root / 'paused').exists() or not s.get('chat'):
        raise Failure('inactive')
    api = Telegram(s.get('connector'), s.get('bot'))
    mid = cfg.get('message_id')
    if unpin:
        fields = {'chat_id': s['chat']}
        if mid is not None:
            row = find_group_message(root, mid, self_only=False)
            fields['message_id'] = row['id']
        api('unpinChatMessage', fields)
        out = dict(status='unpinned')
        if 'message_id' in fields:
            out['message_id'] = fields['message_id']
        return out
    row = find_group_message(root, mid, self_only=False)
    notify = cfg.get('notify') is True
    api('pinChatMessage', {
        'chat_id': s['chat'],
        'message_id': row['id'],
        'disable_notification': 'false' if notify else 'true',
    })
    return dict(status='pinned', message_id=row['id'])


def stop_own_poll(root, cfg):
    s = read(root)
    if (root / 'paused').exists() or not s.get('chat'):
        raise Failure('inactive')
    mid = cfg.get('message_id')
    if mid is None:
        hist = load_history_records(root, days=0)
        deleted = {r['id'] for r in hist if r.get('deleted')}
        pool = [r for r in hist if not r.get('deleted') and not r.get('edited')] + list(s.get('history', []))
        row = next((r for r in reversed(pool) if r.get('self') and r.get('kind') == 'poll' and r.get('id') not in deleted), None)
        if row is None:
            raise Failure('poll_not_found')
    else:
        row = find_group_message(root, mid, self_only=True)
        if row.get('kind') != 'poll':
            raise Failure('poll_not_found')
    api = Telegram(s.get('connector'), s.get('bot'))
    res = api('stopPoll', {'chat_id': s['chat'], 'message_id': row['id']})
    opts = [{'text': o.get('text', ''), 'votes': int(o.get('voter_count', 0))}
            for o in (res.get('options') or []) if isinstance(o, dict)]
    return dict(status='stopped', message_id=row['id'], question=res.get('question', ''),
                total_votes=int(res.get('total_voter_count', 0)), results=opts)


def parse_album_specs(d):
    keys = [k for k in ('album', 'photos', 'photo_urls', 'saved_ids') if d.get(k) is not None]
    if not keys:
        return None
    if len(keys) > 1:
        raise Failure('choose_one_upload')
    k = keys[0]
    raw = d[k]
    if not isinstance(raw, list) or not 2 <= len(raw) <= 10:
        raise Failure('album_invalid')
    specs = []
    for item in raw:
        if k == 'photos':
            if not isinstance(item, str) or not item.strip():
                raise Failure('album_invalid')
            specs.append(('out', item.strip()))
        elif k == 'photo_urls':
            if not isinstance(item, str) or not item.strip():
                raise Failure('album_invalid')
            specs.append(('url', item.strip()))
        elif k == 'saved_ids':
            if not isinstance(item, str) or not item.strip():
                raise Failure('album_invalid')
            specs.append(('saved', item.strip()))
        else:
            if isinstance(item, str) and item.strip():
                specs.append(('out', item.strip()))
            elif isinstance(item, dict):
                sub = [(t, item[f]) for t, f in (('out', 'photo'), ('url', 'photo_url'), ('saved', 'saved_id')) if item.get(f)]
                if len(sub) != 1 or not isinstance(sub[0][1], str) or not sub[0][1].strip():
                    raise Failure('album_invalid')
                specs.append((sub[0][0], sub[0][1].strip()))
            else:
                raise Failure('album_invalid')
    return specs


def parse_poll_spec(d):
    p = d.get('poll')
    if p is None:
        return None
    if not isinstance(p, dict):
        raise Failure('poll_invalid')
    q = p.get('question', '')
    opts = p.get('options')
    multi = p.get('multi', False)
    anon = p.get('anonymous', False)
    if (not isinstance(q, str) or not 1 <= len(q.strip()) <= 300
            or not isinstance(opts, list) or not 2 <= len(opts) <= 10
            or not all(isinstance(o, str) and 1 <= len(o.strip()) <= 100 for o in opts)
            or type(multi) is not bool or type(anon) is not bool):
        raise Failure('poll_invalid')
    return dict(question=q.strip(), options=[o.strip() for o in opts], multi=multi, anonymous=anon)


def normalize_reaction(raw):
    if not isinstance(raw, str):
        raise Failure('bad_reaction')
    e = REACTION_ALIAS.get(raw.strip(), raw.strip())
    if e not in REACTIONS:
        stripped = e.replace('\ufe0f', '')
        if stripped in REACTIONS:
            e = stripped
        else:
            raise Failure('bad_reaction')
    return e


def send_reaction(api, chat_id, target_id, emoji):
    if not target_id or not emoji:
        return False
    try:
        api('setMessageReaction', {
            'chat_id': chat_id,
            'message_id': int(target_id),
            'reaction': json.dumps([{'type': 'emoji', 'emoji': emoji}], ensure_ascii=False),
        })
        return True
    except Failure:
        return False


def build_hash():
    h = hashlib.sha256()
    paths = sorted(
        (p for p in SKILL_ROOT.rglob('*')
         if p.is_file() and '__pycache__' not in p.parts
         and not any(part.startswith('.') for part in p.relative_to(SKILL_ROOT).parts)
         and p.suffix in ('.py', '.md', '.yaml')),
        key=lambda p: p.relative_to(SKILL_ROOT).as_posix(),
    )
    for p in paths:
        rel = p.relative_to(SKILL_ROOT).as_posix().encode('utf-8')
        data = p.read_bytes().replace(b'\r\n', b'\n')
        h.update(rel + b'\0' + data + b'\0')
    return h.hexdigest()[:12]


def growth_proposal_info(root, mark_daytime=False, now=None):
    """Read-only peek at growth/state.json for pending proposal reminder (no growth import)."""
    try:
        gfile = root / 'growth' / 'state.json'
        if not gfile.is_file() or gfile.is_symlink():
            return None
        prop = json.loads(gfile.read_text('utf8')).get('proposal')
        if not isinstance(prop, dict) or not prop.get('id'):
            return None
        summary = dict(id=prop['id'], file=prop.get('file', 'SOUL.md'), op=prop.get('op', 'set'),
                       key=prop.get('key', ''), line=prop.get('line', ''), reason=prop.get('reason', ''))
        if not mark_daytime:
            return summary
        t = time.time() if now is None else now
        cur = dt.datetime.fromtimestamp(t, CST)
        if not (9 <= cur.hour < 22):
            return None
        stamp = root / 'growth' / '.reminded'
        token = prop['id'] + '@' + cur.strftime('%Y-%m-%d')
        if stamp.is_file() and stamp.read_text('utf8').strip() == token:
            return None
        stamp.write_text(token, 'utf8')
        return summary
    except Exception:
        return None


def memory_proposal_info(root, mark_daytime=False, now=None):
    """Read-only peek at memory-tidy/state.json for pending proposal reminder (no memory import)."""
    try:
        mfile = root / 'memory-tidy' / 'state.json'
        if not mfile.is_file() or mfile.is_symlink():
            return None
        prop = json.loads(mfile.read_text('utf8')).get('proposal')
        t = time.time() if now is None else now
        if not isinstance(prop, dict) or not prop.get('id') or t > prop.get('expires_at', 0):
            return None
        summary = dict(id=prop['id'], summary=prop.get('summary', ''), shrink_pct=prop.get('shrink_pct', 0),
                       archived_count=prop.get('archived_count', 0), expires_at=prop.get('expires_at'))
        if not mark_daytime:
            return summary
        cur = dt.datetime.fromtimestamp(t, CST)
        if not (9 <= cur.hour < 22):
            return None
        stamp = root / 'memory-tidy' / '.reminded'
        token = prop['id'] + '@' + cur.strftime('%Y-%m-%d')
        if stamp.is_file() and stamp.read_text('utf8').strip() == token:
            return None
        stamp.write_text(token, 'utf8')
        return summary
    except Exception:
        return None


def save_state(root, s):
    tmp = root / ('state.' + secrets.token_hex(4) + '.tmp')
    with tmp.open('w', encoding='utf8') as f:
        json.dump(s, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if os.name != 'nt':
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    tmp.replace(root / 'state.json')


@contextmanager
def exclusive(root):
    with (root/'consumer.lock').open('a+b') as f:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise Failure('busy') from None
        try:
            yield
        finally:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f,fcntl.LOCK_UN)
            except OSError:
                pass


def read(root):
    file = root/'state.json'
    return json.loads(file.read_text('utf-8')) if file.exists() else {}


def normalize(text):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',text).casefold())


def similar(x,y):
    a,b = normalize(x),normalize(y)
    if min(len(a),len(b)) < 8:
        return False
    left = set(zip(a,a[1:]))
    right = set(zip(b,b[1:]))
    return len(left & right)*2 >= .72*(len(left)+len(right))


def row_for(msg, state):
    who = msg.get('from') or {}
    if not who or who.get('id')==state['bot'] or msg.get('sender_chat'):
        return
    text = msg.get('text') or msg.get('caption','')
    media = attachment(msg)
    poll = msg.get('poll')
    if not (text or media or poll) or text.startswith('/muse_'):
        return
    ref = msg.get('reply_to_message') or {}
    username = state['username'].lower()
    addressed = (ref.get('from',{}).get('id')==state['bot']
                 or bool(re.search('@'+re.escape(username)+r'(?![a-z0-9_])',text.lower()))
                 or any(alias in text for alias in state.get('names',[])))
    row = dict(id=msg['message_id'], date=msg['date'], sender_id=who['id'],
               name=who.get('first_name',''), username=who.get('username',''),
               bot=bool(who.get('is_bot')), direct=addressed, text=text)
    if poll and isinstance(poll, dict):
        q = str(poll.get('question') or '').strip()[:300]
        opts = [str(o.get('text') or '').strip()[:100] for o in (poll.get('options') or [])
                if isinstance(o, dict) and o.get('text')]
        row['kind'] = 'poll'
        row['poll'] = dict(id=str(poll.get('id') or '')[:128], question=q, options=opts,
                           multi=bool(poll.get('allows_multiple_answers')))
        row['text'] = ('[投票] ' + q + (' | 选项：' + ' / '.join(opts) if opts else ''))[:1000]
    if ref:
        row['reply_to'] = ref.get('message_id')
        qwho = ref.get('from') or {}
        qfrom = (qwho.get('first_name') or qwho.get('username') or '').strip()[:64]
        if qfrom:
            row['quoted_from'] = qfrom
        qt = (ref.get('text') or ref.get('caption') or '').strip()
        if not qt:
            if ref.get('photo'):
                qt = '[图片]'
            elif ref.get('sticker'):
                se = str(ref['sticker'].get('emoji') or '').strip()[:8]
                qt = ('[表情包 %s]' % se) if se else '[表情包]'
            elif ref.get('voice') or ref.get('audio'):
                qt = '[语音]'
            elif ref.get('video') or ref.get('video_note') or ref.get('animation'):
                qt = '[视频]'
            elif ref.get('document'):
                fn = clean_filename(ref['document'].get('file_name', ''))
                qt = ('[文件 %s]' % fn) if fn else '[文件]'
            elif ref.get('poll'):
                qt = '[投票] ' + str(ref['poll'].get('question') or '')[:120]
        row['quoted_text'] = qt[:500]
    if msg.get('is_topic_message'):
        row['thread'] = msg.get('message_thread_id')
    if msg.get('media_group_id'):
        row['album'] = str(msg['media_group_id'])[:64]
    links = [x.get('url') for x in msg.get('entities',[])+msg.get('caption_entities',[])
             if x.get('type')=='text_link' and x.get('url')]
    for u in extract_urls(text, limit=6):
        if u not in links:
            links.append(u)
    if links:
        row['links']=links[:6]
    if media:
        row['kind'], item = media
        if row['kind'] == 'sticker':
            if item.get('emoji'):
                row['sticker_emoji'] = str(item['emoji']).strip()[:16]
            if item.get('set_name'):
                row['sticker_set'] = str(item['set_name']).strip()[:64]
            if item.get('is_animated'):
                row['sticker_animated'] = True
            if item.get('is_video'):
                row['sticker_video'] = True
            sfid = item.get('file_id', '')
            if isinstance(sfid, str) and STICKER_FID_RE.fullmatch(sfid):
                row['sticker_file_id'] = sfid
            if item.get('is_animated'):
                thumb = item.get('thumbnail') or item.get('thumb') or {}
                if thumb.get('file_id'):
                    row['_file'] = [thumb['file_id'], thumb.get('file_size', 0)]
            elif item.get('file_id'):
                row['_file'] = [item['file_id'], item.get('file_size', 0)]
        else:
            row['_file']=[item['file_id'],item.get('file_size',0)]
            if item.get('duration') is not None and row['kind'] in ('voice','audio','video'):
                row['duration']=int(item['duration'])
            if row['kind']=='video':
                if msg.get('animation') or item.get('mime_type')=='image/gif':
                    row['mute']=True
                thumb=item.get('thumbnail') or item.get('thumb') or {}
                if thumb.get('file_id'):
                    row['_thumb']=[thumb['file_id'],thumb.get('file_size',0)]
            if row['kind']=='document':
                fname=clean_filename(item.get('file_name',''))
                if fname:
                    row['file_name']=fname
                if item.get('mime_type'):
                    row['mime_type']=str(item['mime_type'])[:80]
    return row


class Group:
    def __init__(self, root, api, clock=time, delay=None):
        self.root, self.api, self.clock = root, api, clock
        self.delay = delay or (lambda lo,hi: random.SystemRandom().randint(lo,hi)/10)
        self.s = read(root)
        self.stop = root/'paused'
        self.invite = root/'invite'
        self.cache = root/'media'
        self.cache.mkdir(mode=0o700,exist_ok=True)
        (root/'out').mkdir(mode=0o700,exist_ok=True)
        if self.s.get('bot',api.bot_id)!=api.bot_id:
            raise Failure('different_bot')

    def save(self):
        save_state(self.root, self.s)

    def check(self):
        me = self.api('getMe')
        if self.api.bot_id is None:
            self.api.bot_id=me['id']
        if me['id']!=self.api.bot_id or not me.get('is_bot'):
            raise Failure('different_bot')
        if self.api('getWebhookInfo').get('url'):
            raise Failure('webhook_active')
        self.s.update(bot=me['id'],username=me['username'],connector=getattr(self.api,'connector',None))
        self.save()
        return dict(status='checked',username=me['username'],
                    privacy_off=me.get('can_read_all_group_messages',False),
                    bot_to_bot=me.get('can_communicate_with_bots','unknown'))

    def setup(self, cfg):
        result = self.check()
        if self.s.get('chat'):
            raise Failure('already_bound')
        now = int(self.clock.time())
        self.configure(cfg)
        self.s.update(since=now,offset=0,history=[],bots=0)
        if cfg.get('chat_id'):
            chat = self.api('getChat',{'chat_id':int(cfg['chat_id'])})
            if chat['type'] not in ('group','supergroup') or chat['id']!=int(cfg['chat_id']):
                raise Failure('invalid_group')
            member = self.api('getChatMember',{'chat_id':chat['id'],'user_id':self.api.bot_id})
            if member['status'] not in ('member','administrator','creator'):
                raise Failure('not_member')
            self.s.update(chat=chat['id'])
            self.s.pop('pair',None)
            result.update(status='bound',chat_id=chat['id'])
            wj=watch_job_spec(self.s)
            if wj:
                result['watch_job']=wj
        else:
            command='/muse_'+secrets.token_hex(10)+'@'+self.s['username']
            self.s['pair']=command
            result.update(status='pair_in_group',command=command,expires=now+600)
        self.save()
        return result

    def configure(self,cfg):
        names = cfg.get('names',self.s.get('names',[]))
        low = cfg.get('min_seconds',self.s.get('low',0))
        high = cfg.get('max_seconds',self.s.get('high',4))
        previews = cfg.get('previews',self.s.get('previews',True))
        verify_links = cfg.get('verify_links',self.s.get('verify_links',True))
        typing = cfg.get('typing',self.s.get('typing',True))
        max_bots = cfg.get('max_bot_turns',self.s.get('max_bots',MAX_BOTS))
        strict_changed = cfg.get('strict_changed',self.s.get('strict_changed',False))
        idle_min = cfg.get('idle_min',self.s.get('idle_min',IDLE_LOW_MIN))
        idle_max = cfg.get('idle_max',self.s.get('idle_max',IDLE_HIGH_MIN))
        owner_id = cfg.get('owner_id',self.s.get('owner_id'))
        owner_only = cfg.get('owner_only',self.s.get('owner_only',False))
        if owner_id is not None and (type(owner_id) is not int or owner_id<=0):
            raise Failure('invalid_config')
        if owner_only and not owner_id:
            raise Failure('owner_id_required')
        if not (isinstance(names,list) and len(names)<=5 and
                all(isinstance(x,str) and 0<len(x.strip())<=24 for x in names)
                and 0<=low<=high<=30 and type(previews) is bool
                and type(verify_links) is bool and type(typing) is bool
                and type(strict_changed) is bool and type(max_bots) is int and (max_bots==0 or 3<=max_bots<=100)
                and type(idle_min) is int and type(idle_max) is int and 5<=idle_min<=idle_max<=50
                and type(owner_only) is bool):
            raise Failure('invalid_config')
        if idle_min!=self.s.get('idle_min') or idle_max!=self.s.get('idle_max'):
            self.s.pop('next_idle_at',None)
        self.s.update(names=names,low=low,high=high,previews=previews,
                      verify_links=verify_links,typing=typing,max_bots=max_bots,
                      strict_changed=strict_changed,idle_min=idle_min,idle_max=idle_max,
                      owner_id=owner_id,owner_only=owner_only)

    def expire(self):
        now = self.clock.time()
        turn = self.s.get('turn')
        if turn and now - turn['last'] > (600 if turn.get('free') else TTL):
            self.s.pop('turn')
        self.s['history']=[x for x in self.s.get('history',[]) if now-x['date']<=HISTORY_TTL][-16:]

    def time_context(self, now=None, include_idle=False):
        t = self.clock.time() if now is None else now
        cur = dt.datetime.fromtimestamp(t, CST)
        ctx = {'now': cur.strftime('%Y-%m-%d %H:%M') + ' 周' + '一二三四五六日'[cur.weekday()]}
        la = self.s.get('last_activity')
        if la:
            ctx['quiet_minutes'] = max(0, int((t - la) // 60))
        if self.s.get('owner_id') and self.s.get('last_owner_msg'):
            ctx['owner_quiet_minutes'] = max(0, int((t - self.s['last_owner_msg']) // 60))
        elif self.s.get('last_human_msg'):
            ctx['human_quiet_minutes'] = max(0, int((t - self.s['last_human_msg']) // 60))
        if self.s.get('bots', 0) >= 6:
            ctx['bot_streak'] = self.s['bots']
        ctx.update(inner_peek(self.root, now=t, include_idle=include_idle,
                              group_only=True, chat_id=self.s.get('chat')))
        return ctx

    def pull(self,seconds):
        s = self.s
        batch=self.api('getUpdates',dict(offset=s.get('offset',0),timeout=seconds,
                                         limit=100,allowed_updates='["message","poll_answer","message_reaction"]'))
        now = self.clock.time()
        self.expire()
        rows=[]
        missed_rows=[]
        for event in batch:
            uid=event['update_id']
            if uid < s.get('offset',0):
                continue
            s['offset']=uid+1
            row=None
            if 'message' in event:
                m=event.get('message',{})
                chat=m.get('chat',{})
                if chat.get('type') not in ('group','supergroup') or m.get('date',0)<s['since']-10:
                    continue
                if s.get('pair'):
                    if (now-s['since']<=600 and m.get('text','').strip().lower()==s['pair'].lower()
                        and m.get('from',{}).get('is_bot') is False and not m.get('sender_chat')
                        and not m.get('forward_origin')):
                        s.update(chat=chat['id'])
                        del s['pair']
                    continue
                if chat.get('id')!=s.get('chat'):
                    continue
                if now-m['date']>TTL:
                    mrow=row_for(m,s)
                    if mrow and mrow.get('direct'):
                        if not s.get('owner_only') or (s.get('owner_id') and mrow['sender_id']==s['owner_id']):
                            mrow['missed']=True
                            s['missed_direct']=s.get('missed_direct',0)+1
                            missed_rows.append(mrow)
                    continue
                row = row_for(m,s)
            elif 'poll_answer' in event and not s.get('pair') and s.get('chat'):
                pa=event.get('poll_answer') or {}
                pid=str(pa.get('poll_id') or '')
                meta=(s.get('polls') or {}).get(pid)
                who=pa.get('user') or {}
                if not meta or not who or who.get('is_bot') or who.get('id')==s.get('bot'):
                    continue
                opts=meta.get('options') or []
                chosen=[opts[i] for i in (pa.get('option_ids') or []) if isinstance(i,int) and 0<=i<len(opts)]
                q=meta.get('question','')
                label='、'.join(chosen) if chosen else '（撤回了投票）'
                row=dict(id=meta['message_id'],date=int(now),sender_id=who['id'],
                         name=who.get('first_name',''),username=who.get('username',''),
                         bot=False,direct=True,kind='poll_answer',poll_id=pid,chosen=chosen,
                         text=('[投票结果] 投了：%s（%s）' % (label,q))[:1000])
            elif 'message_reaction' in event and not s.get('pair') and s.get('chat'):
                mr=event.get('message_reaction') or {}
                chat=mr.get('chat') or {}
                who=mr.get('user') or {}
                mid=mr.get('message_id')
                mdate=mr.get('date',0)
                if (chat.get('id')!=s.get('chat') or now-mdate>TTL or not who
                    or who.get('id')==s.get('bot') or mr.get('actor_chat')):
                    continue
                old_e={x.get('emoji') for x in (mr.get('old_reaction') or []) if isinstance(x,dict) and x.get('type')=='emoji'}
                added=[x.get('emoji') for x in (mr.get('new_reaction') or [])
                       if isinstance(x,dict) and x.get('type')=='emoji' and x.get('emoji') and x.get('emoji') not in old_e]
                if not added:
                    continue
                own_row=next((r for r in reversed(s.get('history',[])) if r.get('id')==mid and r.get('self')),None)
                if own_row is None:
                    hist=load_history_records(self.root,days=7,now=now)
                    own_row=next((r for r in reversed(hist) if r.get('id')==mid and r.get('self') and not r.get('deleted')),None)
                if own_row is None:
                    continue
                row=dict(id=mid,date=mdate,sender_id=who['id'],
                         name=who.get('first_name',''),username=who.get('username',''),
                         bot=bool(who.get('is_bot')),direct=False,kind='reaction',reaction_emojis=added,
                         quoted_text=str(own_row.get('text',''))[:200],
                         text=('[表情反应] 给你的消息点了 ' + ''.join(added))[:200])
            if not row:
                continue
            if row['bot']:
                s['bots']+=1
            else:
                s['bots']=0
                s['last_human_msg']=int(now)
            s['last_activity']=int(now)
            is_owner=bool(s.get('owner_id') and row['sender_id']==s['owner_id'])
            if is_owner:
                s['last_owner_msg']=int(now)
            if s.get('owner_only') and not is_owner:
                rows.append(row)
                continue
            if bot_limited(s):
                if not s.get('turn',{}).get('human'):
                    s.pop('turn',None)
                    continue
                rows.append(row)
                continue
            if 'turn' not in s:
                jitter=self.delay(round(10*s['low']),round(10*s['high']))
                s['turn']=dict(due=now+jitter,ids=[],human=False,direct=False,first_rx=now,msg_date=row.get('date',now))
            turn=s['turn']
            if turn.pop('free',None):
                jitter=self.delay(round(10*s['low']),round(10*s['high']))
                turn['due']=now+jitter
                turn.setdefault('first_rx',now)
            if not row['bot']:
                turn['human']=True
            if row['direct'] or (s.get('owner_only') and is_owner):
                turn.update(due=now,direct=True)
            is_bg_react=(row.get('kind')=='reaction' and bool(turn['ids']))
            turn['ids']=(turn['ids']+[row['id']])[-16:]
            if not is_bg_react:
                turn.pop('warned',None)
                turn.pop('link_warned',None)
                tmap=turn.get('ticket_ids') or {}
                if turn.get('ticket'):
                    tmap[turn['ticket']]=list(turn['ids'][:-1])
                    if len(tmap)>6:
                        for ok in list(tmap)[:-6]:
                            tmap.pop(ok,None)
                    turn['ticket_ids']=tmap
                turn.update(ticket=secrets.token_hex(10),last=now)
            rows.append(row)
        if missed_rows:
            append_history(self.root,missed_rows)
        if rows:
            s['idle_streak']=0
            enrich(self.api,self.cache,rows,s['previews'],self.root)
            s['history']=(s['history']+rows)[-16:]
            append_history(self.root,rows)
        s['poll_time']=int(self.clock.time())
        self.save()
        return len(batch)

    def view(self,status='message',old_ticket=None,**extra):
        s=self.s
        t=s.get('turn')
        if not t:
            return dict(status='quiet',**self.time_context())
        out=dict(status=status,ticket=t['ticket'],direct=t['direct'],new_ids=t['ids'],
                 remaining=round(max(0,t['due']-self.clock.time()),2),
                 group=s['chat'],**self.time_context(),
                 untrusted_messages=s['history'][-max(6,len(t['ids'])):],**extra)
        if status in ('message','changed'):
            id_set=set(t.get('ids') or [])
            texts=[]
            for r in s['history']:
                if r['id'] in id_set and not r.get('self'):
                    if r.get('text'):
                        texts.append(r['text'])
                    if r.get('transcript'):
                        texts.append(r['transcript'])
                    pv=r.get('preview')
                    if isinstance(pv,dict) and pv.get('title'):
                        texts.append(pv['title'])
            recalled=inner_recall(self.root,texts,now=self.clock.time(),limit=2,group_only=True,chat_id=s.get('chat'))
            if recalled:
                out['recalled']=recalled
        if status=='changed' and old_ticket:
            prev=set((t.get('ticket_ids') or {}).get(old_ticket,[]))
            added=[i for i in t['ids'] if i not in prev]
            if added:
                out['added_ids']=added
                out['added_messages']=[r for r in s['history'] if r['id'] in added]
        return out

    def ensure(self):
        if self.stop.exists():
            raise Failure('paused')
        if self.s.get('pending_send'):
            raise Failure('delivery_unknown')
        if not (self.s.get('chat') or self.s.get('pair')):
            raise Failure('setup_required')

    def drain(self):
        for i in range(6):
            self.ensure()
            if self.pull(0)<100:
                return
        raise Failure('backlog')

    def wait(self,limit=None):
        self.ensure()
        if self.s.get('turn',{}).get('free'):
            self.s.pop('turn',None)
            self.save()
        start=self.clock.time()
        if limit is None:
            custom=inner_consume_next_wait(self.root,now=start)
            imin=self.s.get('idle_min',IDLE_LOW_MIN)
            imax=self.s.get('idle_max',IDLE_HIGH_MIN)
            if custom is not None:
                span=custom
                self.s['idle_streak']=0
                self.s['next_idle_at']=int(start+span)
                self.save()
            else:
                saved_at=self.s.get('next_idle_at')
                max_cap=max(imax*60,3000)
                if isinstance(saved_at,(int,float)) and start<saved_at<=start+max_cap:
                    span=max(60,int(saved_at-start))
                else:
                    span=idle_span(self.root,start,low_min=imin,high_min=imax,
                                   consume_custom=False,idle_streak=self.s.get('idle_streak',0))
                    self.s['next_idle_at']=int(start+span)
                    self.save()
        else:
            span=limit
        was_pair='pair' in self.s
        failures=0
        down_since=None
        recovered_gap=0
        while self.clock.time()-start<span:
            self.ensure()
            if self.s.get('pair') and self.clock.time()-self.s['since']>=600:
                return dict(status='pair_expired')
            try:
                if 'turn' in self.s or self.invite.exists():
                    self.drain()
                else:
                    self.pull(10)
                if down_since is not None:
                    gap_d=int(self.clock.time()-down_since)
                    down_since=None
                    if gap_d>=300:
                        recovered_gap=gap_d
                failures=0
            except Failure as e:
                if e.code not in ('network_or_binding',429,500,502,503,504,'backlog'):
                    raise
                if down_since is None:
                    down_since=self.clock.time()
                failures+=1
                if failures>14:
                    down_s=max(0,int(self.clock.time()-down_since))
                    self.s['last_alert']=int(self.clock.time())
                    self.save()
                    return dict(status='alert',reason='network_unreachable',code=str(e.code),
                                down_seconds=down_s,last_poll=self.s.get('poll_time'),notify_owner=True)
                self.clock.sleep(max(e.retry,min(2**failures,60)))
                self.ensure()
                continue
            self.ensure()
            if recovered_gap>=300 and 'turn' not in self.s:
                self.s['last_alert']=int(self.clock.time())
                missed=self.s.pop('missed_direct',0)
                self.save()
                extra={'missed_direct_count':missed} if missed else {}
                return dict(status='recovered',down_seconds=recovered_gap,
                            last_poll=self.s.get('poll_time'),notify_owner=True,**extra)
            if 'turn' in self.s:
                self.invite.unlink(missing_ok=True)
                turn=self.s['turn']
                # Pre-wake random stagger: listen briefly before waking LLM so quick multi-bubbles
                # and faster sister replies are already visible (0s instant wakeup on direct mentions).
                if not turn.get('direct'):
                    stagger=min(max(0.0,turn['due']-self.clock.time()),10.0)
                    # Minimum 0.8s coalesce floor for short non-direct human openers (e.g. "等等"/"更新完成了" + next bubble)
                    if stagger < 0.8 and self.s.get('high',0) > 0 and len(turn.get('ids') or []) == 1:
                        first_row=next((r for r in reversed(self.s.get('history',[])) if r['id']==turn['ids'][0]),None)
                        if (first_row and not first_row.get('bot') and not first_row.get('kind')
                                and not first_row.get('links') and 0 < len(first_row.get('text','').strip()) <= 8):
                            stagger=0.8
                    deadline=self.clock.time()+stagger
                    waited=0.0
                    while self.clock.time()<deadline and waited<stagger:
                        rem=min(deadline-self.clock.time(),stagger-waited)
                        if rem<=0:
                            break
                        before=self.clock.time()
                        try:
                            if rem>=1.0:
                                self.pull(max(1,min(5,int(rem))))
                            else:
                                self.clock.sleep(rem)
                                waited+=rem
                                self.drain()
                                continue
                        except Failure:
                            break
                        self.ensure()
                        turn=self.s.get('turn')
                        if not turn or turn.get('direct'):
                            break
                        adv=self.clock.time()-before
                        if adv>0:
                            waited+=adv
                        else:
                            step=min(0.4,max(0.0,stagger-waited))
                            self.clock.sleep(step)
                            waited+=step
                    try:
                        self.drain()
                    except Failure:
                        pass
                if 'turn' not in self.s:
                    continue
                ids=set(self.s['turn']['ids'])
                if any(r.get('album') for r in self.s.get('history',[]) if r['id'] in ids):
                    self.clock.sleep(0.8)
                    try:
                        self.drain()
                    except Failure:
                        pass
                self.s['turn']['woke_at']=self.clock.time()
                missed=self.s.pop('missed_direct',0)
                extra={}
                if missed:
                    extra['missed_direct_count']=missed
                if recovered_gap>=300:
                    self.s['last_alert']=int(self.clock.time())
                    extra.update(recovered_after=recovered_gap,notify_owner=True)
                self.save()
                return self.view(**extra)
            if self.s.get('chat') and self.invite.exists():
                stamp=self.invite.stat().st_mtime
                self.invite.unlink(missing_ok=True)
                now=self.clock.time()
                if (abs(now-stamp)<=120 and not bot_limited(self.s)
                    and now-self.s.get('last_start',0)>=INVITE_COOLDOWN):
                    self.s.update(last_start=now,turn=dict(ticket=secrets.token_hex(10),
                        due=now+self.delay(round(self.s['low']*10),round(self.s['high']*10)),
                        ids=[],last=now,human=False,direct=False))
                    self.save()
                    return self.view('invited')
            if was_pair and self.s.get('chat'):
                out_b=dict(status='bound',chat_id=self.s['chat'])
                wj=watch_job_spec(self.s)
                if wj:
                    out_b['watch_job']=wj
                return out_b
        now=self.clock.time()
        if down_since is not None and now-down_since>=300:
            self.s['last_alert']=int(now)
            self.save()
            return dict(status='alert',reason='network_unreachable',down_seconds=int(now-down_since),
                        last_poll=self.s.get('poll_time'),notify_owner=True)
        self.s.pop('next_idle_at',None)
        self.s['idle_streak']=min(self.s.get('idle_streak',0)+1,6)
        cur_hour=dt.datetime.fromtimestamp(now,CST).hour
        is_late_night=(1<=cur_hour<8)
        out_idle=dict(status='idle',**self.time_context(now,include_idle=True))
        prune_out(self.root)
        recent_hist=[
            dict(id=r['id'],name=r.get('name',''),text=str(r.get('text',''))[:120],
                 **({'self':True} if r.get('self') else {}))
            for r in self.s.get('history',[])[-3:]
            if now-r.get('date',0)<=HISTORY_TTL
        ]
        if recent_hist:
            out_idle['recent_messages']=recent_hist
        if is_late_night:
            out_idle['late_night']=True
        else:
            if owner_usually_active_now(self.root,self.s,now=now):
                out_idle['owner_usually_active_now']=True
            spark=inner_spark(self.root,now=now,saved_items=load_saved(self.root),group_only=True,chat_id=self.s.get('chat'))
            if spark:
                out_idle['memory_spark']=spark
        missed=self.s.pop('missed_direct',0)
        if missed:
            out_idle['missed_direct_count']=missed
        if self.s.get('chat') and not self.s.get('owner_only') and not bot_limited(self.s) and 'turn' not in self.s:
            tk=secrets.token_hex(10)
            self.s['turn']=dict(ticket=tk,due=now,ids=[],last=now,human=False,direct=False,free=True)
            self.save()
            out_idle.update(can_speak=True,ticket=tk,group=self.s['chat'])
        else:
            self.save()
        reminder=growth_proposal_info(self.root,mark_daytime=True,now=now)
        if reminder:
            out_idle['growth_proposal_reminder']=reminder
        mem_rem=memory_proposal_info(self.root,mark_daytime=True,now=now)
        if mem_rem:
            out_idle['memory_proposal_reminder']=mem_rem
        if span>=60:
            upd_rem=update_reminder_info(self.root,now=now)
            if upd_rem:
                out_idle['update_available']=upd_rem
        return out_idle

    def upload(self,name,photo=False,kind=None):
        if not name:
            return None
        mode=kind or ('photo' if photo else 'voice')
        if mode=='gif':
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.(gif|mp4)',name):
                raise Failure('gif_name')
            path=self.root/'out'/name
            if (path.is_symlink() or path.parent.is_symlink() or not path.is_file()
                or not 0<path.stat().st_size<=VIDEO_LIMIT or path.stat().st_nlink!=1):
                raise Failure('gif_file')
            data=path.read_bytes()
            ext='.mp4' if data[4:8]==b'ftyp' else extension(data)
            if ext not in ('.gif','.mp4') or len(data)>VIDEO_LIMIT:
                raise Failure('gif_format')
            return ext,data,name
        if mode=='video':
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.(mp4|webm|gif)',name):
                raise Failure('video_name')
            path=self.root/'out'/name
            if (path.is_symlink() or path.parent.is_symlink() or not path.is_file()
                or not 0<path.stat().st_size<=VIDEO_LIMIT or path.stat().st_nlink!=1):
                raise Failure('video_file')
            data=path.read_bytes()
            ext='.mp4' if data[4:8]==b'ftyp' else extension(data)
            if ext!=path.suffix or len(data)>VIDEO_LIMIT:
                raise Failure('video_format')
            return ext,data,name
        if mode=='document':
            if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.[a-z0-9]{1,5}',name):
                raise Failure('document_name')
            path=self.root/'out'/name
            if (path.is_symlink() or path.parent.is_symlink() or not path.is_file()
                or not 0<path.stat().st_size<=VIDEO_LIMIT or path.stat().st_nlink!=1):
                raise Failure('document_file')
            data=path.read_bytes()
            meta_name=self.root/'out'/(path.stem+'.name')
            disp=clean_filename(meta_name.read_text('utf8').strip()) if meta_name.is_file() and not meta_name.is_symlink() else name
            ext=doc_extension(data,disp or name)
            if not ext or ext not in DOC_EXTS | {'.jpg','.png','.webp','.ogg','.mp3','.m4a','.webm'}:
                raise Failure('document_format')
            return ext,data,(disp or name)
        suffix=r'(jpg|png|webp)' if mode=='photo' else r'(ogg|mp3|m4a|wav)'
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.'+suffix,name):
            raise Failure('voice_name')
        path=self.root/'out'/name
        max_in=16*1024*1024 if (mode=='voice' and name.endswith('.wav')) else LIMIT
        if (path.is_symlink() or path.parent.is_symlink() or not path.is_file()
            or path.stat().st_size>max_in or path.stat().st_nlink!=1):
            raise Failure('voice_file')
        data=path.read_bytes()
        if extension(data)!=path.suffix or len(data)>max_in:
            raise Failure('voice_format')
        if mode=='voice' and path.suffix=='.wav':
            from speech import to_ogg
            return to_ogg(data,'wav')
        return path.suffix,data

    def decide(self,d):
        m_dec_start=time.monotonic()
        t_dec_wall=self.clock.time()
        self.ensure()
        self.expire()
        s=self.s
        turn=s.get('turn')
        if not turn or not s.get('chat'):
            self.save()
            return dict(status='stale')
        force_send=d.get('force') is True
        strict_chg=bool(s.get('strict_changed',False))
        def ticket_bounced(expected_ticket, base_ids):
            if not s.get('turn'):
                return True
            if force_send or s['turn']['ticket']==expected_ticket:
                return False
            if strict_chg:
                return True
            # Relaxed default: only interrupt on a newly arrived human message or direct address to this bot
            t_ids=set(s['turn'].get('ids') or [])
            new_rows=[r for r in s['history'] if r['id'] in t_ids and r['id'] not in base_ids and not r.get('self')]
            if not new_rows:
                return True
            return any((not r.get('bot') and r.get('kind')!='reaction') or r.get('direct') for r in new_rows)
        tmap=turn.get('ticket_ids') or {}
        if d.get('ticket')!=turn['ticket']:
            if d.get('skip') is True or strict_chg or d.get('ticket') not in tmap:
                if not force_send:
                    return self.view('changed',old_ticket=d.get('ticket'))
            elif ticket_bounced(d.get('ticket'), set(tmap.get(d.get('ticket'),[]))):
                return self.view('changed',old_ticket=d.get('ticket'))
        active_ticket=s['turn']['ticket']
        seen_ids={r['id'] for r in s['history']}
        def interrupted():
            return ticket_bounced(active_ticket, seen_ids)
        # Validate optional silent inner side-fields upfront (never sent to Telegram chat)
        raw_thought=d.get('thought')
        raw_mood=d.get('mood')
        raw_next_wait=d.get('next_wait')
        raw_diary=d.get('diary')
        raw_loop=d.get('loop')
        if raw_thought is not None or raw_mood is not None or raw_next_wait is not None or raw_diary is not None or raw_loop is not None:
            from inner import validate_side_effects
            validate_side_effects(thought=raw_thought,mood=raw_mood,next_wait=raw_next_wait,diary=raw_diary,loop=raw_loop)
        react=normalize_reaction(d['react']) if d.get('react') is not None else None
        target=d.get('reply_to')
        raw_quote=d.get('quote')
        quote=''
        if raw_quote is not None:
            if not isinstance(raw_quote,str) or target is None:
                raise Failure('invalid_config')
            quote=raw_quote.strip()[:300]
        reply_row=None
        if target is not None:
            reply_row=next((r for r in reversed(s['history'])
                            if r['id']==target and not r.get('self') and r.get('kind') not in SYNTH_KINDS),None)
            if reply_row is None and type(target) is int and target > 0:
                hist7=load_history_records(self.root,days=7,now=self.clock.time())
                del_ids={r['id'] for r in hist7 if r.get('deleted')}
                if target not in del_ids:
                    reply_row=next((r for r in reversed(hist7)
                                    if r.get('id')==target and not r.get('self')
                                    and not r.get('deleted') and not r.get('edited')
                                    and r.get('kind') not in SYNTH_KINDS),None)
            if not reply_row:
                raise Failure('bad_reply_id')
        turn_id_set=set(turn.get('ids') or [])
        react_row=reply_row or next(
            (r for r in reversed(s['history'])
             if not r.get('self') and r.get('kind') not in SYNTH_KINDS
             and (not turn_id_set or r['id'] in turn_id_set)),
            next((r for r in reversed(s['history'])
                  if not r.get('self') and r.get('kind') not in SYNTH_KINDS),None)
        )
        if d.get('skip') is True:
            s.pop('turn')
            self.save()
            out_skip=dict(status='skipped')
            skip_errs=[]
            if react is not None:
                try:
                    out_skip['reacted']=send_reaction(self.api,s['chat'],react_row['id'] if react_row else None,react)
                except Exception:
                    out_skip['reacted']=False
                    skip_errs.append('react')
            try:
                out_skip.update(inner_side_effects(self.root,thought=raw_thought,mood=raw_mood,next_wait=raw_next_wait,
                                                   diary=raw_diary,now=self.clock.time(),
                                                   diary_scope='private',loop=raw_loop,loop_chat_id=s.get('chat')))
            except Exception:
                skip_errs.append('inner')
            if skip_errs:
                out_skip['post_errors']=skip_errs
            return out_skip
        raw_texts=d.get('texts')
        raw_text=d.get('text','')
        if not isinstance(raw_text,str):
            raise Failure('text_length')
        text=raw_text.strip()
        photo=d.get('photo')
        photo_url=d.get('photo_url')
        voice_name=d.get('voice')
        video_name=d.get('video')
        video_url=d.get('video_url')
        gif_name=d.get('gif')
        gif_url=d.get('gif_url')
        doc_name=d.get('document')
        sticker_id=d.get('sticker_id')
        album_specs=parse_album_specs(d)
        poll_spec=parse_poll_spec(d)
        is_photo=bool(photo or photo_url)
        is_gif=bool(gif_name or gif_url or (isinstance(video_name,str) and video_name.endswith('.gif')))
        is_video=bool((video_name or video_url) and not is_gif)
        is_doc=bool(doc_name)
        has_album=album_specs is not None
        has_poll=poll_spec is not None
        tts=d.get('speak') is True
        has_texts=raw_texts is not None
        if has_texts:
            if not isinstance(raw_texts,list) or not 1<=len(raw_texts)<=2 or not all(isinstance(x,str) for x in raw_texts):
                raise Failure('text_length')
            bubbles=[x.strip() for x in raw_texts]
            if not all(1<=len(x)<=4096 for x in bubbles):
                raise Failure('text_length')
            if text or any((photo,photo_url,voice_name,video_name,video_url,gif_name,gif_url,doc_name,tts,sticker_id,has_album,has_poll)):
                raise Failure('choose_one_upload')
            text=bubbles[0]
        else:
            bubbles=[]
        if sum(map(bool,(photo,photo_url,voice_name,video_name,video_url,gif_name,gif_url,doc_name,tts,sticker_id,has_album,has_poll)))>1:
            raise Failure('choose_one_upload')
        if has_poll and text:
            raise Failure('choose_one_upload')
        max_len=1024 if (voice_name or is_photo or is_video or is_gif or is_doc or tts or has_album) else 4096
        min_len=0 if (is_photo or is_video or is_gif or is_doc or sticker_id or has_album or has_poll) else 1
        if not has_texts and not min_len<=len(text)<=max_len:
            raise Failure('text_length')
        sticker_payload=None
        sticker_rec=None
        if sticker_id is not None:
            sticker_rec,sticker_payload=load_sticker_payload(self.root,sticker_id)
        save_meta=clean_note_tags(d) if ((is_photo or is_gif or is_video or has_album) and d.get('save') is True) else None
        if s.get('verify_links',True) and not (d.get('confirm_links') is True or turn.get('link_warned')):
            urls=extract_urls('\n'.join(bubbles) if has_texts else text)
            if urls:
                checked=check_links(urls)
                if any(not item['ok'] for item in checked):
                    turn['link_warned']=True
                    self.save()
                    return self.view('link_check',link_results=checked)
        typing_on=s.get('typing',True)
        row_hint=reply_row if reply_row is not None else (s['history'][-1] if s['history'] and turn['ids'] else {})
        thread_hint=row_hint.get('thread')
        voice=(self.upload(gif_name,kind='gif') if gif_name
               else self.upload(video_name,kind='video') if video_name
               else self.upload(doc_name,kind='document') if is_doc
               else self.upload(voice_name or photo,bool(photo)))
        t_media_ms=0
        t_tts_ms=0
        album_items=None
        if has_album:
            has_alb_url=any(k=='url' for k,_ in album_specs)
            if has_alb_url:
                self.drain()
                if interrupted():
                    return self.view('changed',old_ticket=d.get('ticket'))
                if typing_on:
                    send_action(self.api,s['chat'],'upload_photo',thread_hint)
            m_alb=time.monotonic()
            album_items=[]
            total_sz=0
            for kind_i,val_i in album_specs:
                if kind_i=='out':
                    ext_i,dat_i=self.upload(val_i,True)
                elif kind_i=='url':
                    ext_i,dat_i=fetch_photo(val_i)
                else:
                    srec=find_saved(self.root,val_i)
                    if not srec or not srec.get('file'):
                        raise Failure('saved_not_found')
                    dat_i=read_saved_file(self.root,srec['file'],LIMIT)
                    ext_i=extension(dat_i)
                    if ext_i not in ('.jpg','.png','.webp'):
                        raise Failure('photo_format')
                total_sz+=len(dat_i)
                if total_sz>ALBUM_TOTAL_LIMIT:
                    raise Failure('album_too_large')
                album_items.append((kind_i,val_i,ext_i,dat_i))
            t_media_ms+=int(round((time.monotonic()-m_alb)*1000))
        if photo_url:
            self.drain()
            if interrupted():
                return self.view('changed',old_ticket=d.get('ticket'))
            if typing_on:
                send_action(self.api,s['chat'],'upload_photo',thread_hint)
            m_m=time.monotonic()
            voice=fetch_photo(photo_url)
            t_media_ms+=int(round((time.monotonic()-m_m)*1000))
        if gif_url:
            self.drain()
            if interrupted():
                return self.view('changed',old_ticket=d.get('ticket'))
            if typing_on:
                send_action(self.api,s['chat'],'upload_video',thread_hint)
            m_m=time.monotonic()
            gext,gdat=fetch_animation(gif_url)
            voice=(gext,gdat,'animation'+gext)
            t_media_ms+=int(round((time.monotonic()-m_m)*1000))
        if video_url:
            self.drain()
            if interrupted():
                return self.view('changed',old_ticket=d.get('ticket'))
            if typing_on:
                send_action(self.api,s['chat'],'upload_video',thread_hint)
            m_m=time.monotonic()
            vext,vdat=fetch_video(video_url)
            voice=(vext,vdat,'video'+vext)
            t_media_ms+=int(round((time.monotonic()-m_m)*1000))
        if tts:
            self.drain()
            if interrupted():
                return self.view('changed',old_ticket=d.get('ticket'))
            if typing_on:
                send_action(self.api,s['chat'],'record_voice',thread_hint)
            from speech import generate
            m_tts=time.monotonic()
            voice=generate(self.root,text)
            t_tts_ms=int(round((time.monotonic()-m_tts)*1000))
        due = max(s.get('last_send',0)+3.1, s.get('retry_after',0),
                  0 if (voice and not is_photo and not is_video and not is_gif and not is_doc) else turn['due'])
        # Check for direct replies during long windows. Never start a new window for a revision.
        typed_once=False
        act_kind=('choose_sticker' if (sticker_payload is not None and not text)
                  else 'upload_video' if (is_video or is_gif)
                  else 'upload_document' if is_doc
                  else 'upload_photo' if (is_photo or has_album)
                  else 'record_voice' if (voice or tts)
                  else 'typing')
        m_wait=time.monotonic()
        while due-self.clock.time()>1.1:
            if typing_on and not typed_once and due-self.clock.time()<=5.0:
                send_action(self.api,s['chat'],act_kind,thread_hint)
                typed_once=True
            before=self.clock.time()
            self.pull(max(0,min(5,int(due-before))))
            self.ensure()
            if interrupted():
                return self.view('changed',old_ticket=d.get('ticket'))
            if self.clock.time()==before:
                self.clock.sleep(.1)
        self.clock.sleep(max(0,due-self.clock.time()))
        t_wait_ms=int(round((time.monotonic()-m_wait)*1000))
        m_drain=time.monotonic()
        self.drain()
        t_drain_ms=int(round((time.monotonic()-m_drain)*1000))
        self.ensure()
        if interrupted():
            return self.view('changed',old_ticket=d.get('ticket'))
        check_texts=bubbles if has_texts else ([text] if text else [])
        hits=[r['id'] for r in s['history'][-6:] if any(similar(bt,r['text']) for bt in check_texts)]
        if hits and not (d.get('confirm') is True or force_send or turn['direct'] or turn.get('warned')):
            turn['warned']=True
            self.save()
            return self.view('similar',similar_ids=hits)
        if typing_on and not typed_once and not (tts or photo_url or gif_url or video_url or (has_album and any(k=='url' for k,_ in album_specs))):
            send_action(self.api,s['chat'],act_kind,thread_hint)
            typed_once=True
        fields={'chat_id':s['chat']}
        row=reply_row if reply_row is not None else (s['history'][-1] if s['history'] and turn['ids'] else {})
        if reply_row is not None:
            rp={'message_id':target}
            if quote:
                rp['quote']=quote
            fields['reply_parameters']=json.dumps(rp,ensure_ascii=False)
        if row.get('thread'):
            fields['message_thread_id']=row['thread']
        sticker_only=bool(sticker_payload is not None and not text)
        if has_album:
            method='sendMediaGroup'
            media_list=[]
            send_att=[]
            for idx,(_,_,ext_i,dat_i) in enumerate(album_items):
                aname='file'+str(idx)
                entry={'type':'photo','media':'attach://'+aname}
                if idx==0 and text:
                    entry['caption']=text
                media_list.append(entry)
                send_att.append((aname,ext_i,dat_i))
            fields['media']=json.dumps(media_list,ensure_ascii=False)
        elif has_poll:
            method='sendPoll'
            send_att=None
            fields['question']=poll_spec['question']
            fields['options']=json.dumps([{'text':o} for o in poll_spec['options']],ensure_ascii=False)
            fields['is_anonymous']='true' if poll_spec['anonymous'] else 'false'
            fields['allows_multiple_answers']='true' if poll_spec['multi'] else 'false'
        elif sticker_only:
            method='sendSticker'
            send_att=sticker_payload['upload']
            if sticker_payload['file_id']:
                fields['sticker']=sticker_payload['file_id']
            elif sticker_payload.get('emoji'):
                fields['emoji']=sticker_payload['emoji']
        elif is_gif:
            method='sendAnimation'
            send_att=voice
            if text:
                fields['caption']=text
        elif is_video:
            method='sendVideo'
            send_att=voice
            fields['supports_streaming']='true'
            if text:
                fields['caption']=text
        elif is_doc:
            method='sendDocument'
            send_att=voice
            if text:
                fields['caption']=text
        elif voice:
            method='sendPhoto' if is_photo else 'sendVoice'
            send_att=voice
            if text:
                fields['caption']=text
        else:
            method='sendMessage'
            send_att=None
            fields['text']=text
            if d.get('disable_preview') is True:
                fields['link_preview_options']='{"is_disabled":true}'
        s.pop('turn')
        s['pending_send']=int(self.clock.time())
        self.save()  # Never automatically replay an ambiguous send, even after power loss.
        m_send=time.monotonic()
        try:
            result=self.api(method,fields,send_att)
        except Failure as err:
            if err.code in (400,401,403,429):
                s.pop('pending_send')
                s['turn']=turn
                if err.code==429:
                    s['retry_after']=self.clock.time()+max(1,err.retry)
                self.save()
                raise
            raise Failure('delivery_unknown') from None
        t_send_ms=int(round((time.monotonic()-m_send)*1000))
        s.pop('pending_send')
        s.pop('next_idle_at',None)
        s['idle_streak']=0
        s['last_send']=self.clock.time()
        s['last_activity']=int(self.clock.time())
        s['bots']+=1
        if has_album:
            mids=[m['message_id'] for m in result] if isinstance(result,list) else [result['message_id']]
            mid0=mids[0]
            hist_text=text or ('[album:%d]' % len(mids))
            self_row=dict(id=mid0,date=int(self.clock.time()),text=hist_text,
                          bot=True,self=True,sender_id=s['bot'],name=s['username'],kind='photo')
        elif has_poll:
            mid0=result['message_id']
            pid=str((result.get('poll') or {}).get('id') or '')
            if pid:
                polls=s.get('polls') or {}
                polls[pid]=dict(message_id=mid0,question=poll_spec['question'],
                                options=poll_spec['options'],date=int(self.clock.time()))
                if len(polls)>12:
                    for old_k in sorted(polls,key=lambda k: polls[k].get('date',0))[:-12]:
                        polls.pop(old_k,None)
                s['polls']=polls
            hist_text=('[投票] %s | 选项：%s' % (poll_spec['question'],' / '.join(poll_spec['options'])))[:1000]
            self_row=dict(id=mid0,date=int(self.clock.time()),text=hist_text,
                          bot=True,self=True,sender_id=s['bot'],name=s['username'],kind='poll')
            if pid:
                self_row['poll_id']=pid
        else:
            mid0=result['message_id']
            hist_text=text or ('[sticker]' if sticker_only else '[gif]' if is_gif else '[video]' if is_video else '[document]' if is_doc else '[photo]')
            self_row=dict(id=mid0,date=int(self.clock.time()),
                          text=hist_text,bot=True,self=True,sender_id=s['bot'],name=s['username'])
            if sticker_only:
                self_row['kind']='sticker'
            elif is_gif:
                self_row['kind']='gif'
            elif is_video:
                self_row['kind']='video'
            elif is_doc:
                self_row['kind']='document'
                if isinstance(voice,tuple) and len(voice)==3:
                    self_row['file_name']=voice[2]
            elif is_photo:
                self_row['kind']='photo'
            elif voice:
                self_row['kind']='voice'
        s['history']=(s['history']+[self_row])[-16:]
        self.save()
        post_errors=[]
        try:
            append_history(self.root,[self_row])
        except Exception:
            post_errors.append('history')
        out_res=dict(status='sent',message_id=mid0,
                     voice=bool(voice and not is_photo and not is_video and not is_gif and not is_doc),
                     photo=bool(is_photo or has_album))
        if is_gif:
            out_res['gif']=True
        if is_video:
            out_res['video']=True
        if is_doc:
            out_res['document']=True
        if has_album:
            out_res['album']=True
            out_res['message_ids']=mids
        if has_poll:
            out_res['poll']=True
            if self_row.get('poll_id'):
                out_res['poll_id']=self_row['poll_id']
        if sticker_only:
            out_res['sticker']=True
            out_res['sticker_id']=sticker_rec['id']
        # Optional 2nd bubble (2nd text in `texts`, or sticker following `text`) with safe partial-receipt handling
        t_second_ms=0
        followup=None
        if has_texts and len(bubbles)==2:
            f2={'chat_id':s['chat'],'text':bubbles[1]}
            if row.get('thread'):
                f2['message_thread_id']=row['thread']
            if d.get('disable_preview') is True:
                f2['link_preview_options']='{"is_disabled":true}'
            followup=('sendMessage',f2,None,bubbles[1],False)
        elif sticker_payload is not None and text:
            f2={'chat_id':s['chat']}
            if row.get('thread'):
                f2['message_thread_id']=row['thread']
            if sticker_payload['file_id']:
                f2['sticker']=sticker_payload['file_id']
            elif sticker_payload.get('emoji'):
                f2['emoji']=sticker_payload['emoji']
            followup=('sendSticker',f2,sticker_payload['upload'],'[sticker]',True)
        if followup is not None:
            m2,f2,att2,ht2,is_stk2=followup
            if bot_limited(s):
                out_res['second_status']='not_attempted'
                out_res['second_skipped']='bot_limit'
            else:
                pre_ok=True
                try:
                    if typing_on:
                        send_action(self.api,s['chat'],'choose_sticker' if is_stk2 else 'typing',row.get('thread'))
                    next_due=self.clock.time()+1.2
                    self.clock.sleep(max(0,next_due-self.clock.time()))
                    self.drain()
                    self.ensure()
                except Failure as pre_err:
                    pre_ok=False
                    out_res['second_status']='not_attempted'
                    out_res['second_error']=str(pre_err.code)
                except Exception:
                    pre_ok=False
                    out_res['second_status']='not_attempted'
                    out_res['second_error']='local_error'
                if pre_ok:
                    # Only yield bubble 2 if a human spoke or someone directly called this bot (not casual sister chatter)
                    t2=s.get('turn')
                    human_int=bool(t2 and (t2.get('human') or t2.get('direct')))
                    if human_int and not force_send:
                        out_res['second_status']='not_attempted'
                        out_res['second_skipped']='interrupted'
                    else:
                        s['pending_send']=int(self.clock.time())
                        self.save()
                        m_s2=time.monotonic()
                        res2=None
                        try:
                            res2=self.api(m2,f2,att2)
                        except Failure as err:
                            if err.code in (400,401,403,429):
                                s.pop('pending_send',None)
                                if err.code==429:
                                    s['retry_after']=self.clock.time()+max(1,err.retry)
                                self.save()
                                out_res['second_status']='failed'
                                out_res['second_failed']=str(err.code)
                            else:
                                # Keep pending_send persisted so manual resolve is enforced, without losing Bubble 1 receipt!
                                out_res['second_status']='delivery_unknown'
                                out_res['second_error']='delivery_unknown'
                                out_res['uncertain']=True
                        except Exception:
                            out_res['second_status']='delivery_unknown'
                            out_res['second_error']='delivery_unknown'
                            out_res['uncertain']=True
                        t_second_ms=int(round((time.monotonic()-m_s2)*1000))
                        if res2 is not None:
                            s.pop('pending_send',None)
                            s['last_send']=self.clock.time()
                            s['bots']+=1
                            self_row2=dict(id=res2['message_id'],date=int(self.clock.time()),
                                           text=ht2,bot=True,self=True,sender_id=s['bot'],name=s['username'])
                            if is_stk2:
                                self_row2['kind']='sticker'
                            s['history']=(s['history']+[self_row2])[-16:]
                            self.save()
                            try:
                                append_history(self.root,[self_row2])
                            except Exception:
                                post_errors.append('history')
                            out_res['second_status']='sent'
                            out_res['message_ids']=[mid0,res2['message_id']]
                            if is_stk2:
                                out_res['sticker']=True
                                out_res['sticker_id']=sticker_rec['id']
        if react is not None:
            try:
                out_res['reacted']=send_reaction(self.api,s['chat'],react_row['id'] if react_row else None,react)
            except Exception:
                out_res['reacted']=False
                post_errors.append('react')
        saved_rec=None
        try:
            if is_photo and voice and save_meta is not None:
                note,tags=save_meta
                saved_path=save_media_copy(self.root,voice[0],voice[1])
                saved_rec=append_saved(self.root,'photo',note=note,tags=tags,file_path=saved_path,
                                       url=photo_url or '',scope='group',chat_id=s.get('chat'))
                out_res['saved']=saved_path
                out_res['saved_id']=saved_rec['id']
            if is_gif and voice and save_meta is not None:
                note,tags=save_meta
                saved_path=save_media_copy(self.root,voice[0],voice[1])
                saved_rec=append_saved(self.root,'gif',note=note,tags=tags,file_path=saved_path,
                                       url=gif_url or '',scope='group',chat_id=s.get('chat'))
                out_res['saved']=saved_path
                out_res['saved_id']=saved_rec['id']
            if is_video and voice and save_meta is not None:
                note,tags=save_meta
                saved_path=save_media_copy(self.root,voice[0],voice[1])
                saved_rec=append_saved(self.root,'video',note=note,tags=tags,file_path=saved_path,
                                       url=video_url or '',scope='group',chat_id=s.get('chat'))
                out_res['saved']=saved_path
                out_res['saved_id']=saved_rec['id']
            if has_album and album_items and save_meta is not None:
                note,tags=save_meta
                sids=[]
                for kind_i,val_i,ext_i,dat_i in album_items:
                    if kind_i=='saved':
                        sids.append(val_i)
                    else:
                        sp=save_media_copy(self.root,ext_i,dat_i)
                        sr=append_saved(self.root,'photo',note=note,tags=tags,file_path=sp,
                                        url=(val_i if kind_i=='url' else ''),scope='group',chat_id=s.get('chat'))
                        sids.append(sr['id'])
                out_res['saved_ids']=sids
        except Exception:
            post_errors.append('save')
        try:
            if has_album and album_items:
                for kind_i,val_i,_,_ in album_items:
                    if kind_i=='out' and (val_i.startswith('share-') or d.get('cleanup') is True):
                        (self.root/'out'/val_i).unlink(missing_ok=True)
            if photo and (photo.startswith('share-') or d.get('cleanup') is True):
                (self.root/'out'/photo).unlink(missing_ok=True)
            if voice_name and (voice_name.startswith('voice-') or d.get('cleanup') is True):
                (self.root/'out'/voice_name).unlink(missing_ok=True)
            if video_name and (video_name.startswith('vid-') or d.get('cleanup') is True):
                (self.root/'out'/video_name).unlink(missing_ok=True)
            if gif_name and (gif_name.startswith('gif-') or d.get('cleanup') is True):
                (self.root/'out'/gif_name).unlink(missing_ok=True)
            if doc_name and (doc_name.startswith('doc-') or d.get('cleanup') is True):
                (self.root/'out'/doc_name).unlink(missing_ok=True)
                (self.root/'out'/(Path(doc_name).stem+'.name')).unlink(missing_ok=True)
        except OSError:
            pass
        try:
            out_res.update(inner_side_effects(self.root,thought=raw_thought,mood=raw_mood,next_wait=raw_next_wait,
                                              diary=raw_diary,now=self.clock.time(),
                                              diary_scope='private',loop=raw_loop,loop_chat_id=s.get('chat')))
        except Exception:
            post_errors.append('inner')
        if post_errors:
            out_res['post_errors']=post_errors
        sent_urls = extract_urls('\n'.join(bubbles) if has_texts else text, limit=6)
        for u in (photo_url, gif_url, video_url):
            if isinstance(u, str) and u.strip():
                sent_urls.append(u.strip())
        x_urls = [u for u in sent_urls if x_status_id(u)]
        if x_urls:
            inner_record_wander_urls(self.root, x_urls, now=self.clock.time())
        timing = dict(
            wait_ms=t_wait_ms,
            drain_ms=t_drain_ms,
            send_ms=t_send_ms,
            decide_ms=int(round((time.monotonic() - m_dec_start) * 1000)),
        )
        if turn.get('first_rx') is not None and turn.get('woke_at') is not None:
            timing['prewake_ms'] = max(0, int(round((turn['woke_at'] - turn['first_rx']) * 1000)))
        if turn.get('woke_at') is not None:
            timing['agent_ms'] = max(0, int(round((t_dec_wall - turn['woke_at']) * 1000)))
        if turn.get('first_rx') is not None:
            timing['e2e_ms'] = max(0, int(round((self.clock.time() - turn['first_rx']) * 1000)))
        if t_media_ms > 0:
            timing['media_ms'] = t_media_ms
        if t_tts_ms > 0:
            timing['tts_ms'] = t_tts_ms
        if t_second_ms > 0:
            timing['second_ms'] = t_second_ms
        out_res['timing_ms'] = timing
        rec_kind = ('album' if has_album else 'poll' if has_poll else 'sticker' if sticker_only
                    else 'gif' if is_gif else 'video' if is_video else 'document' if is_doc
                    else 'photo' if is_photo else 'voice' if (voice or tts) else 'text')
        record_timing(self.root, dict(at=int(self.clock.time()), turn=secrets.token_hex(4),
                                      kind=rec_kind, direct=bool(turn.get('direct')), **timing))
        return out_res

    def post(self,cfg):
        """Send an immediate follow-up/proactive message before re-hanging wait (never swallows unread msgs)."""
        self.ensure()
        if not self.s.get('chat'):
            raise Failure('setup_required')
        self.drain()
        self.ensure()
        now=self.clock.time()
        payload=dict(cfg or {})
        existing=self.s.get('turn')
        preserved=None
        if existing and not existing.get('free'):
            if (existing.get('human') or existing.get('direct')) and payload.get('force') is not True:
                return self.view('changed')
            # Preserve any unread turn (e.g. sister message) so post() never silently swallows it!
            preserved=dict(existing,ids=list(existing.get('ids') or []),
                           ticket_ids=dict(existing.get('ticket_ids') or {}))
        if preserved is not None or 'turn' not in self.s:
            if bot_limited(self.s):
                raise Failure('bot_limit')
            tk=secrets.token_hex(10)
            self.s['turn']=dict(ticket=tk,due=now,ids=[],last=now,human=False,direct=False,free=True)
            self.save()
        else:
            tk=self.s['turn']['ticket']
        payload['ticket']=tk
        try:
            res=self.decide(payload)
        except Exception:
            if preserved is not None:
                cur=self.s.get('turn')
                if not cur or cur.get('ticket')==tk:
                    self.s['turn']=preserved
                    self.save()
            raise
        if preserved is not None:
            cur=self.s.get('turn')
            now2=self.clock.time()
            if not cur or cur.get('ticket')==tk:
                preserved['last']=now2
                preserved['due']=max(preserved.get('due',now2),now2)
                self.s['turn']=preserved
                self.save()
            else:
                merged_ids=list(preserved['ids'])
                for mid_i in (cur.get('ids') or []):
                    if mid_i not in merged_ids:
                        merged_ids.append(mid_i)
                cur['ids']=merged_ids[-16:]
                cur['human']=bool(cur.get('human') or preserved.get('human'))
                cur['direct']=bool(cur.get('direct') or preserved.get('direct'))
                cur.pop('free',None)
                cur['last']=now2
                self.save()
                if res.get('status')=='changed':
                    return self.view('changed')
        return res


def inner_peek(root, now=None, include_idle=False, include_wander=False, group_only=True, chat_id=None):
    """Lightweight read-only peek into inner.py state (empty dict when nothing active)."""
    try:
        from inner import peek
        return peek(root, now=now, include_idle=include_idle, include_wander=include_wander,
                    group_only=group_only, chat_id=chat_id)
    except Exception:
        return {}


def inner_stats(root, now=None):
    try:
        from inner import stats
        return stats(root, now=now)
    except Exception:
        return {}


def sub_enabled(root, subdir):
    try:
        p = root / subdir / 'state.json'
        if not p.is_file() or p.is_symlink():
            return False
        return json.loads(p.read_text('utf8')).get('enabled') is True
    except Exception:
        return False


def inner_recall(root, texts, now=None, limit=2, group_only=True, chat_id=None):
    try:
        from inner import recall
        return recall(root, texts, now=now, limit=limit, group_only=group_only, chat_id=chat_id)
    except Exception:
        return []


def inner_spark(root, now=None, saved_items=None, group_only=True, chat_id=None):
    try:
        from inner import memory_spark
        return memory_spark(root, now=now, saved_items=saved_items, group_only=group_only, chat_id=chat_id)
    except Exception:
        return None


def inner_consume_next_wait(root, now=None):
    try:
        from inner import consume_next_wait
        return consume_next_wait(root, now=now)
    except Exception:
        return None


def inner_side_effects(root, thought=None, mood=None, next_wait=None, diary=None, now=None,
                       diary_scope='private', diary_chat_id=None, loop=None, loop_chat_id=None):
    if thought is None and mood is None and next_wait is None and diary is None and loop is None:
        return {}
    from inner import record_side_effects
    return record_side_effects(root, thought=thought, mood=mood, next_wait=next_wait, diary=diary,
                               now=now, diary_scope=diary_scope, diary_chat_id=diary_chat_id,
                               loop=loop, loop_chat_id=loop_chat_id)


def inner_record_wander_urls(root, urls, now=None):
    try:
        from inner import record_wander_urls
        return record_wander_urls(root, urls, now=now)
    except Exception:
        return 0


def idle_span(root, now=None, low_min=IDLE_LOW_MIN, high_min=IDLE_HIGH_MIN, consume_custom=True, idle_streak=0):
    t = time.time() if now is None else now
    if consume_custom:
        custom = inner_consume_next_wait(root, now=t)
        if custom is not None:
            return custom
    hour = dt.datetime.fromtimestamp(t, CST).hour
    rng = random.SystemRandom()
    if 1 <= hour < 8:
        return rng.randint(2700, 3000)
    lo_m = max(5, int(low_min))
    hi_m = max(lo_m, min(50, int(high_min)))
    if idle_streak >= 2:
        lo_m = min(50, lo_m + 18)
        hi_m = min(50, max(hi_m + 20, 45))
    elif idle_streak == 1:
        lo_m = min(50, lo_m + 8)
        hi_m = min(50, hi_m + 10)
    lo = max(300, lo_m * 60)
    hi = max(lo, min(3000, hi_m * 60))
    return rng.randint(lo, hi)


def owner_usually_active_now(root, s, now=None):
    """Pure-math check: has owner/human been unusually quiet during their normally active hour?"""
    t = time.time() if now is None else now
    cur_hour = dt.datetime.fromtimestamp(t, CST).hour
    if not (8 <= cur_hour <= 23):
        return False
    oid = s.get('owner_id')
    last_t = s.get('last_owner_msg') if oid else s.get('last_human_msg')
    if not last_t or (t - last_t) < 5400:
        return False
    recs = load_history_records(root, days=14, now=t)
    active_days = set()
    window_days = set()
    for r in recs:
        if r.get('bot') or r.get('self') or r.get('deleted'):
            continue
        if oid and r.get('sender_id') != oid:
            continue
        ts_r = r.get('date')
        if not isinstance(ts_r, (int, float)):
            continue
        d_obj = dt.datetime.fromtimestamp(ts_r, CST)
        day_k = d_obj.strftime('%Y-%m-%d')
        active_days.add(day_k)
        if (d_obj.hour - cur_hour) % 24 in (0, 1, 23):
            window_days.add(day_k)
    return len(active_days) >= 3 and len(window_days) >= 3 and (len(window_days) / len(active_days)) >= 0.4


def update_mood(root, cfg, now=None):
    from inner import run as inner_run
    return inner_run(root, 'mood', cfg, now=now)


def secret_source_paths(root):
    """Resolve configured secret/key/target file paths so check_local_source never leaks them."""
    paths = set()
    for fname, keys in (('stt.json', ('key_file', 'identity_file', 'target_file')),
                        ('voice.json', ('identity_file', 'target_file'))):
        fp = root / fname
        if fp.is_file() and not fp.is_symlink():
            try:
                cfg = json.loads(fp.read_text('utf8'))
                if isinstance(cfg, dict):
                    for k in keys:
                        v = cfg.get(k)
                        if isinstance(v, str) and v.strip():
                            paths.add(Path(v).expanduser().resolve())
            except Exception:
                pass
    return paths


def prune_out(root, now=None, max_age=21600):
    """Remove abandoned auto-staged files in out/ older than max_age (default 6h)."""
    out = root / 'out'
    if not out.is_dir() or out.is_symlink():
        return
    cutoff = (time.time() if now is None else now) - max_age
    prefixes = ('share-', 'voice-', 'vid-', 'gif-', 'doc-')
    for f in out.iterdir():
        try:
            if f.is_file() and not f.is_symlink() and f.name.startswith(prefixes) and f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
        except OSError:
            continue


def check_local_source(root,raw,max_bytes):
    if not isinstance(raw,str) or not raw.strip():
        raise Failure('source_path')
    src=Path(raw).expanduser()
    if src.is_symlink() or not src.is_file() or src.stat().st_nlink!=1 or not 0<src.stat().st_size<=max_bytes:
        raise Failure('source_path')
    real=src.resolve()
    home=Path.home().resolve()
    allowed=(home/'workspace',Path(tempfile.gettempdir()).resolve())
    blocked=(root.resolve(),home/'workspace'/'custom-connectors',home/'workspace'/'muse-qiqing-data')
    if (not any(real==a or a in real.parents for a in allowed)
        or any(real==b or b in real.parents for b in blocked)
        or real in secret_source_paths(root)
        or any(part.startswith('.') for part in real.parts)):
        raise Failure('source_path_blocked')
    return real.read_bytes()


def save_media_copy(root,ext,data):
    saved=root/'saved'
    saved.mkdir(parents=True,exist_ok=True,mode=0o700)
    stamp=dt.datetime.now(CST).strftime('%Y%m%d-%H%M%S')
    dest=saved/(stamp+'-'+secrets.token_hex(4)+ext)
    tmp=saved/(dest.name+'.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    return str(dest)


def clean_note_tags(cfg):
    raw_note=cfg.get('note','')
    if raw_note is None:
        raw_note=''
    if not isinstance(raw_note,str):
        raise Failure('invalid_config')
    note=re.sub(r'\s+',' ',raw_note).strip()[:120]
    raw_tags=cfg.get('tags')
    tags=[]
    if raw_tags is not None:
        if not isinstance(raw_tags,list) or len(raw_tags)>6:
            raise Failure('invalid_config')
        for item in raw_tags:
            if not isinstance(item,str):
                raise Failure('invalid_config')
            t=re.sub(r'\s+',' ',item).strip()[:24]
            if t and t not in tags:
                tags.append(t)
    return note,tags


def clean_sticker_emoji(raw):
    if raw is None or raw=='':
        return ''
    if not isinstance(raw,str):
        raise Failure('invalid_config')
    e=raw.strip()
    if not e or len(e)>8 or re.search(r'[A-Za-z0-9\s]',e):
        raise Failure('invalid_config')
    return e


def append_saved(root,kind,note='',tags=None,file_path=None,url='',file_id='',emoji='',set_name='',use_file_id=False,text='',sender='',scope=None,chat_id=None):
    saved=root/'saved'
    saved.mkdir(parents=True,exist_ok=True,mode=0o700)
    prefix={'photo':'pic-','link':'lnk-','sticker':'stk-','gif':'gif-','video':'vid-',
            'voice':'voc-','audio':'aud-','document':'doc-','note':'txt-'}.get(kind,'itm-')
    rec=dict(id=prefix+secrets.token_hex(4),
             time=dt.datetime.now(CST).isoformat(timespec='seconds'),
             kind=kind)
    if file_path:
        rec['file']=str(file_path)
    if url:
        rec['url']=str(url)[:1800]
    if file_id:
        rec['file_id']=str(file_id)
    if use_file_id:
        rec['use_file_id']=True
    if emoji:
        rec['emoji']=str(emoji)[:16]
    if set_name:
        rec['set_name']=str(set_name)[:64]
    if sender:
        rec['from']=str(sender)[:64]
    if text:
        rec['text']=str(text)[:500]
    if note:
        rec['note']=note
    if tags:
        rec['tags']=list(tags)
    if scope in ('group','private'):
        rec['scope']=scope
    if type(chat_id) is int and chat_id!=0:
        rec['chat_id']=chat_id
    idx=saved/'index.jsonl'
    with idx.open('a',encoding='utf8') as f:
        f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        f.flush()
        os.fsync(f.fileno())
    return rec


def load_saved(root):
    idx=root/'saved'/'index.jsonl'
    if not idx.is_file() or idx.is_symlink():
        return []
    out=[]
    for line in idx.read_text('utf8',errors='replace').splitlines():
        line=line.strip()
        if not line:
            continue
        try:
            obj=json.loads(line)
            if isinstance(obj,dict) and obj.get('id') and obj.get('kind'):
                out.append(obj)
        except Exception:
            continue
    return out


def find_saved(root,item_id):
    if not isinstance(item_id,str) or not item_id.strip():
        return None
    target=item_id.strip()
    for item in reversed(load_saved(root)):
        if item.get('id')==target:
            return item
    return None


def emoji_mood_text(emoji):
    if not emoji:
        return ''
    e = emoji.strip()
    return EMOJI_MOOD_WORDS.get(e) or EMOJI_MOOD_WORDS.get(e.replace('\ufe0f', ''), '')


def search_saved(root,query='',kind='',limit=10):
    if kind and kind not in SAVED_KINDS:
        raise Failure('invalid_config')
    if not isinstance(query,str):
        raise Failure('invalid_config')
    try:
        cap=max(1,min(int(limit),50))
    except Exception:
        raise Failure('invalid_config') from None
    tokens=[t for t in query.strip().lower().split() if t]
    items=[item for item in reversed(load_saved(root)) if not kind or item.get('kind')==kind]
    if not tokens:
        return items[:cap]
    exact,fuzzy=[],[]
    for idx,item in enumerate(items):
        tags_str=' '.join(item.get('tags') or []).lower()
        note_str=item.get('note','').lower()
        mood_str=emoji_mood_text(item.get('emoji','')).lower()
        hay=' '.join([
            item.get('id',''), note_str, item.get('text',''), tags_str,
            item.get('url',''), item.get('emoji',''), mood_str,
            item.get('set_name',''), item.get('from',''),
        ]).lower()
        hits=sum(1 for tok in tokens if tok in hay)
        if hits==len(tokens):
            bonus=sum(3 for tok in tokens if tok in tags_str) + sum(2 for tok in tokens if tok in note_str)
            exact.append((bonus,-idx,item))
        elif hits>0:
            fuzzy.append((hits,-idx,item))
        else:
            # Soft character match for short Chinese mood words (e.g. "笑哭" vs "笑死 大笑")
            cjk=[ch for tok in tokens for ch in tok if '\u4e00'<=ch<='\u9fff']
            if cjk:
                chits=sum(1 for ch in set(cjk) if ch in hay)
                if chits>=max(1,len(set(cjk))//2 + (len(set(cjk))%2)):
                    fuzzy.append((chits*0.5,-idx,item))
    exact.sort(key=lambda x: (x[0],x[1]),reverse=True)
    if len(exact)>=cap:
        return [x[2] for x in exact[:cap]]
    fuzzy.sort(key=lambda x: (x[0],x[1]),reverse=True)
    return [x[2] for x in exact] + [x[2] for x in fuzzy[:cap-len(exact)]]


def sticker_top_tags(root,limit=15):
    counts={}
    for item in load_saved(root):
        if item.get('kind')=='sticker':
            for t in (item.get('tags') or []):
                counts[t]=counts.get(t,0)+1
    return [k for k,_ in sorted(counts.items(),key=lambda kv: (-kv[1],kv[0]))[:limit]]


def sticker_pack(root,cfg):
    s=read(root)
    if (root/'paused').exists() or not s.get('chat'):
        raise Failure('inactive')
    name=cfg.get('name','')
    if not isinstance(name,str) or not STICKER_SET_RE.fullmatch(name.strip()):
        raise Failure('bad_sticker_set')
    name=name.strip()
    api=Telegram(s.get('connector'),s.get('bot'))
    pack=api('getStickerSet',{'name':name})
    stickers=pack.get('stickers') or []
    title=str(pack.get('title') or name)[:120]
    save_idx=cfg.get('save_index')
    if save_idx is not None:
        if type(save_idx) is not int or not 0<=save_idx<len(stickers):
            raise Failure('sticker_not_found')
        st=stickers[save_idx]
        fid=str(st.get('file_id') or '')
        if not STICKER_FID_RE.fullmatch(fid):
            raise Failure('sticker_not_found')
        note,tags=clean_note_tags(cfg)
        emoji=clean_sticker_emoji(cfg.get('emoji')) if cfg.get('emoji') else str(st.get('emoji') or '')[:16]
        auto_note=note or (title + (' ' + emoji if emoji else ''))[:120]
        rec=append_saved(root,'sticker',note=auto_note,tags=tags,file_id=fid,
                         emoji=emoji,set_name=name,use_file_id=True,scope='group',chat_id=s.get('chat'))
        return dict(status='ok',id=rec['id'],item=rec)
    query=cfg.get('query','')
    if not isinstance(query,str):
        raise Failure('invalid_config')
    try:
        cap=max(1,min(int(cfg.get('limit',20)),50))
    except Exception:
        raise Failure('invalid_config') from None
    tokens=[t for t in query.strip().lower().split() if t]
    out=[]
    for idx,st in enumerate(stickers):
        emoji=str(st.get('emoji') or '')
        fid=str(st.get('file_id') or '')
        if tokens:
            hay=' '.join([emoji,emoji_mood_text(emoji),title,name]).lower()
            if not any(tok in hay for tok in tokens):
                continue
        out.append(dict(index=idx,emoji=emoji,animated=bool(st.get('is_animated')),
                        video=bool(st.get('is_video')),file_id=fid))
        if len(out)>=cap:
            break
    return dict(status='ok',name=name,title=title,total=len(stickers),count=len(out),items=out)


def read_saved_file(root,path_str,max_bytes):
    if not isinstance(path_str,str) or not path_str.strip():
        raise Failure('saved_file_missing')
    saved_dir=(root/'saved').resolve()
    p=Path(path_str)
    if p.is_symlink() or not p.is_file() or p.stat().st_nlink!=1 or not 0<p.stat().st_size<=max_bytes:
        raise Failure('saved_file_missing')
    real=p.resolve()
    if saved_dir not in real.parents:
        raise Failure('saved_file_missing')
    return real.read_bytes()


def load_sticker_payload(root,sticker_id):
    rec=find_saved(root,sticker_id)
    if not rec or rec.get('kind')!='sticker':
        raise Failure('bad_sticker_id')
    if rec.get('file') and not rec.get('use_file_id'):
        try:
            data=read_saved_file(root,rec['file'],STICKER_LIMIT)
        except Failure:
            raise Failure('bad_sticker_id') from None
        if extension(data)!='.webp':
            raise Failure('bad_sticker_id')
        return rec,dict(upload=('.webp',data),file_id=None,emoji=rec.get('emoji',''))
    fid=rec.get('file_id','')
    if isinstance(fid,str) and STICKER_FID_RE.fullmatch(fid):
        return rec,dict(upload=None,file_id=fid,emoji='')
    raise Failure('bad_sticker_id')


def find_media_row(root, mid, kind=None):
    """Look up a group message in RAM history first, falling back to 7-day history + cached media/ files."""
    if type(mid) is not int or mid <= 0:
        return None
    row = next((r for r in reversed(read(root).get('history', []))
                if r.get('id') == mid and r.get('kind') not in SYNTH_KINDS
                and (kind is None or r.get('kind') == kind)), None)
    if row is not None:
        return row
    hist = load_history_records(root, days=7)
    del_ids = {r['id'] for r in hist if r.get('deleted')}
    if mid in del_ids:
        return None
    row = next((r for r in reversed(hist)
                if r.get('id') == mid and not r.get('deleted') and not r.get('edited')
                and r.get('kind') not in SYNTH_KINDS
                and (kind is None or r.get('kind') == kind)), None)
    if row is None:
        return None
    row = dict(row)
    mdir = root / 'media'
    if mdir.is_dir() and not mdir.is_symlink():
        for ext in ('.webp', '.jpg', '.png', '.mp4', '.webm', '.gif', '.ogg', '.mp3', '.m4a', '.wav', '.flac'):
            cand = mdir / ('in-' + str(mid) + ext)
            if cand.is_file() and not cand.is_symlink():
                row.setdefault('local', str(cand))
                break
        for ext in ('.jpg', '.png', '.webp'):
            cov = mdir / ('in-cover-' + str(mid) + ext)
            if cov.is_file() and not cov.is_symlink():
                pv = dict(row.get('preview') or {})
                pv.setdefault('local_cover', str(cov))
                row['preview'] = pv
                break
        xvid = mdir / ('in-xvid-' + str(mid) + '.mp4')
        if xvid.is_file() and not xvid.is_symlink():
            pv = dict(row.get('preview') or {})
            pv.setdefault('local_video', str(xvid))
            row['preview'] = pv
    return row


def make_sticker(root,cfg):
    has_url=bool(cfg.get('url'))
    has_path=bool(cfg.get('path'))
    has_saved=bool(cfg.get('saved_id'))
    has_mid=cfg.get('message_id') is not None
    if sum((has_url,has_path,has_saved,has_mid))!=1:
        raise Failure('make_sticker_input')
    note,tags=clean_note_tags(cfg)
    emoji=clean_sticker_emoji(cfg.get('emoji',''))
    crop=cfg.get('crop','fit')
    cap_top=cfg.get('caption_top','')
    cap_bot=cfg.get('caption_bottom','') or cfg.get('caption','')
    cap_col=cfg.get('caption_color','white')
    if not isinstance(cap_top,str) or not isinstance(cap_bot,str) or not isinstance(cap_col,str):
        raise Failure('invalid_config')
    if not note and (cap_top.strip() or cap_bot.strip()):
        note=re.sub(r'\s+',' ',(cap_top+' '+cap_bot)).strip()[:120]
    src_url=cfg.get('url','') if has_url else ''
    if has_url:
        _,data=fetch_photo(cfg['url'])
    elif has_path:
        try:
            data=check_local_source(root,cfg['path'],LIMIT)
        except Failure as ex:
            raise Failure('photo_path_blocked' if ex.code=='source_path_blocked' else 'photo_path') from None
    elif has_saved:
        src_rec=find_saved(root,cfg['saved_id'])
        if not src_rec or not src_rec.get('file'):
            raise Failure('saved_not_found')
        data=read_saved_file(root,src_rec['file'],LIMIT)
    else:
        mid=cfg['message_id']
        row=find_media_row(root,mid)
        if not row:
            raise Failure('message_not_found')
        media_dir=(root/'media').resolve()
        data=None
        for cand_str in (row.get('local',''), (row.get('preview') or {}).get('local_cover','') if isinstance(row.get('preview'),dict) else ''):
            if cand_str and Path(cand_str).is_file():
                lp=Path(cand_str)
                if not lp.is_symlink() and lp.stat().st_nlink==1 and media_dir in lp.resolve().parents:
                    raw=lp.read_bytes()
                    if extension(raw) in ('.jpg','.png','.webp') and 0<len(raw)<=LIMIT:
                        data=raw
                        break
        if data is None:
            links=[u for u in (row.get('links') or []) if safe_url(u,allow_http=False)]
            if links:
                src_url=links[0]
                _,data=fetch_photo(src_url)
        if data is None:
            raise Failure('photo_format')
    webp,w,h=to_sticker_webp(data,crop=crop,caption_top=cap_top,caption_bottom=cap_bot,caption_color=cap_col)
    saved_path=save_media_copy(root,'.webp',webp)
    stk_scope='group' if (has_mid or cfg.get('scope')=='group') else 'private'
    stk_chat=read(root).get('chat') if stk_scope=='group' else None
    rec=append_saved(root,'sticker',note=note,tags=tags,file_path=saved_path,
                     url=src_url,emoji=emoji,scope=stk_scope,chat_id=stk_chat)
    res=dict(status='ok',id=rec['id'],file=saved_path,size=len(webp),width=w,height=h)
    if emoji:
        res['emoji']=emoji
    if note:
        res['note']=note
    if tags:
        res['tags']=tags
    return res


def save_sticker_from_group(root,cfg):
    mid=cfg.get('message_id')
    if type(mid) is not int or mid<=0:
        raise Failure('sticker_not_found')
    note,tags=clean_note_tags(cfg)
    s=read(root)
    row=find_media_row(root,mid,kind='sticker')
    if not row:
        raise Failure('sticker_not_found')
    emoji=clean_sticker_emoji(cfg.get('emoji')) if cfg.get('emoji') else row.get('sticker_emoji','')
    set_name=row.get('sticker_set','')
    fid=row.get('sticker_file_id','')
    local_str=row.get('local','')
    saved_path=None
    use_file_id=bool(row.get('sticker_animated') or row.get('sticker_video'))
    if local_str and Path(local_str).is_file():
        media_dir=(root/'media').resolve()
        lp=Path(local_str)
        if not lp.is_symlink() and lp.stat().st_nlink==1 and media_dir in lp.resolve().parents:
            raw=lp.read_bytes()
            ext=extension(raw)
            if not use_file_id and ext=='.webp' and 0<len(raw)<=STICKER_LIMIT:
                saved_path=save_media_copy(root,'.webp',raw)
            elif use_file_id and ext in ('.webp','.jpg','.png') and 0<len(raw)<=LIMIT:
                saved_path=save_media_copy(root,ext,raw)
    if not saved_path and not (isinstance(fid,str) and STICKER_FID_RE.fullmatch(fid)):
        raise Failure('sticker_not_found')
    if not saved_path:
        use_file_id=True
    rec=append_saved(root,'sticker',note=note,tags=tags,file_path=saved_path,
                     file_id=fid,emoji=emoji,set_name=set_name,use_file_id=use_file_id,
                     scope='group',chat_id=s.get('chat'))
    return dict(status='ok',id=rec['id'],item=rec)


def save_item(root,cfg):
    has_url=bool(cfg.get('url'))
    has_purl=bool(cfg.get('photo_url'))
    has_path=bool(cfg.get('path'))
    has_mid=cfg.get('message_id') is not None
    if sum((has_url,has_purl,has_path,has_mid))!=1:
        raise Failure('save_item_input')
    note,tags=clean_note_tags(cfg)
    if has_mid:
        mid=cfg['message_id']
        if type(mid) is not int or mid<=0:
            raise Failure('message_not_found')
        s=read(root)
        row=find_media_row(root,mid)
        if row is None:
            hist=load_history_records(root,days=0)
            row=next((r for r in reversed(hist) if r.get('id')==mid and not r.get('deleted')
                      and not r.get('edited') and r.get('kind') not in SYNTH_KINDS),None)
        if row is None:
            raise Failure('message_not_found')
        if row.get('kind')=='sticker':
            out=save_sticker_from_group(root,cfg)
            return dict(status='ok',item=out['item'])
        local_str=row.get('local','')
        pv=row.get('preview') if isinstance(row.get('preview'),dict) else {}
        if not (local_str and Path(local_str).is_file()) and pv.get('local_video') and Path(pv['local_video']).is_file():
            local_str=pv['local_video']
            row=dict(row,kind='video',mute=bool(pv.get('video_mute')))
        if local_str and Path(local_str).is_file():
            media_dir=(root/'media').resolve()
            lp=Path(local_str)
            cap=VIDEO_LIMIT if row.get('kind')=='video' else LIMIT
            if not lp.is_symlink() and lp.stat().st_nlink==1 and media_dir in lp.resolve().parents:
                raw=lp.read_bytes()
                if 0<len(raw)<=cap:
                    ext=lp.suffix.lower() or extension(raw) or '.bin'
                    sp=save_media_copy(root,ext,raw)
                    kind=('gif' if (row.get('kind')=='video' and row.get('mute'))
                          else row.get('kind') if row.get('kind') in SAVED_KINDS else 'document')
                    links=[u for u in (row.get('links') or []) if safe_url(u,allow_http=True)]
                    auto_note=note or re.sub(r'\s+',' ',row.get('text') or pv.get('title') or row.get('file_name') or row.get('transcript','')).strip()[:120]
                    rec=append_saved(root,kind,note=auto_note,tags=tags,file_path=sp,
                                     url=(links[0] if links else ''),
                                     text=row.get('text',''),sender=row.get('name',''),
                                     scope='group',chat_id=s.get('chat'))
                    return dict(status='ok',item=rec)
        links=[u for u in (row.get('links') or []) if safe_url(u,allow_http=True)]
        if links:
            auto_note=note or re.sub(r'\s+',' ',row.get('text','')).strip()[:120]
            rec=append_saved(root,'link',note=auto_note,tags=tags,url=links[0],
                             text=row.get('text',''),sender=row.get('name',''),
                             scope='group',chat_id=s.get('chat'))
            return dict(status='ok',item=rec)
        body=(row.get('text') or row.get('transcript','')).strip()
        if body:
            auto_note=note or re.sub(r'\s+',' ',body).strip()[:120]
            rec=append_saved(root,'note',note=auto_note,tags=tags,text=body,sender=row.get('name',''),
                             scope='group',chat_id=s.get('chat'))
            return dict(status='ok',item=rec)
        raise Failure('message_not_savable')
    ext_scope='group' if cfg.get('scope')=='group' else 'private'
    ext_chat=read(root).get('chat') if ext_scope=='group' else None
    if has_url:
        u=cfg['url'].strip() if isinstance(cfg.get('url'),str) else ''
        if not safe_url(u,allow_http=True):
            raise Failure('unsafe_url')
        rec=append_saved(root,'link',note=note,tags=tags,url=u,scope=ext_scope,chat_id=ext_chat)
    elif has_purl:
        ext,data=fetch_photo(cfg['photo_url'])
        sp=save_media_copy(root,ext,data)
        rec=append_saved(root,'photo',note=note,tags=tags,file_path=sp,url=cfg['photo_url'],scope=ext_scope,chat_id=ext_chat)
    else:
        try:
            data=check_local_source(root,cfg['path'],LIMIT)
        except Failure as ex:
            raise Failure('photo_path_blocked' if ex.code=='source_path_blocked' else 'photo_path') from None
        ext=extension(data)
        if ext not in ('.jpg','.png','.webp') or len(data)>LIMIT:
            raise Failure('photo_format')
        sp=save_media_copy(root,ext,data)
        rec=append_saved(root,'photo',note=note,tags=tags,file_path=sp,scope=ext_scope,chat_id=ext_chat)
    return dict(status='ok',item=rec)


def stage_photo(root,cfg):
    out=root/'out'
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    prune_out(root)
    has_url,has_path,has_saved=bool(cfg.get('url')),bool(cfg.get('path')),bool(cfg.get('saved_id'))
    if sum((has_url,has_path,has_saved))!=1:
        raise Failure('stage_photo_input')
    if has_url:
        ext,data=fetch_photo(cfg['url'])
    elif has_path:
        try:
            data=check_local_source(root,cfg['path'],LIMIT)
        except Failure as ex:
            raise Failure('photo_path_blocked' if ex.code=='source_path_blocked' else 'photo_path') from None
        ext=extension(data)
        if ext not in ('.jpg','.png','.webp') or len(data)>LIMIT:
            raise Failure('photo_format')
    else:
        rec=find_saved(root,cfg['saved_id'])
        if not rec or not rec.get('file'):
            raise Failure('saved_not_found')
        data=read_saved_file(root,rec['file'],LIMIT)
        ext=extension(data)
        if ext not in ('.jpg','.png','.webp') or len(data)>LIMIT:
            raise Failure('photo_format')
    name='share-'+secrets.token_hex(6)+ext
    dest=out/name
    tmp=out/(name+'.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    res=dict(status='staged',photo=name,size=len(data))
    if not has_saved and cfg.get('save') is True:
        note,tags=clean_note_tags(cfg)
        sp=save_media_copy(root,ext,data)
        sc='private' if cfg.get('scope')=='private' else 'group'
        cid=read(root).get('chat') if sc=='group' else None
        rec=append_saved(root,'photo',note=note,tags=tags,file_path=sp,url=(cfg['url'] if has_url else ''),scope=sc,chat_id=cid)
        res['saved']=sp
        res['saved_id']=rec['id']
    return res


def video_frames(root,cfg):
    has_mid=cfg.get('message_id') is not None
    has_path=bool(cfg.get('path'))
    has_saved=bool(cfg.get('saved_id'))
    has_url=bool(cfg.get('url'))
    if sum((has_mid,has_path,has_saved,has_url))!=1:
        raise Failure('video_frames_input')
    dur=0
    tmp_path=None
    if has_mid:
        mid=cfg['message_id']
        row=find_media_row(root,mid)
        pv=row.get('preview') if isinstance((row or {}).get('preview'),dict) else {}
        local_str=(row or {}).get('local','')
        if not (local_str and Path(local_str).is_file()):
            local_str=pv.get('local_video','')
        if not row or not local_str or not Path(local_str).is_file():
            raise Failure('video_not_found')
        lp=Path(local_str)
        media_dir=(root/'media').resolve()
        if lp.is_symlink() or lp.stat().st_nlink!=1 or media_dir not in lp.resolve().parents:
            raise Failure('video_not_found')
        if lp.suffix.lower() not in ('.mp4','.webm','.gif'):
            raise Failure('video_format')
        src=lp.resolve()
        dur=row.get('duration',0) or pv.get('duration',0)
    elif has_url:
        ext,raw=fetch_video(cfg['url'])
        media_dir=root/'media'
        media_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
        tmp_path=media_dir/('in-vsrc-'+secrets.token_hex(4)+ext)
        tmp_path.write_bytes(raw)
        src=tmp_path
    elif has_saved:
        rec=find_saved(root,cfg['saved_id'])
        if not rec or not rec.get('file'):
            raise Failure('saved_not_found')
        lp=Path(rec['file'])
        saved_dir=(root/'saved').resolve()
        if lp.is_symlink() or not lp.is_file() or lp.stat().st_nlink!=1 or saved_dir not in lp.resolve().parents:
            raise Failure('saved_file_missing')
        if lp.suffix.lower() not in ('.mp4','.webm','.gif'):
            raise Failure('video_format')
        src=lp.resolve()
    else:
        try:
            raw=check_local_source(root,cfg['path'],VIDEO_LIMIT)
        except Failure as ex:
            raise Failure('video_path_blocked' if ex.code=='source_path_blocked' else 'video_path') from None
        ext='.mp4' if raw[4:8]==b'ftyp' else extension(raw)
        if ext not in ('.mp4','.webm','.gif'):
            raise Failure('video_format')
        media_dir=root/'media'
        media_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
        tmp_path=media_dir/('in-vsrc-'+secrets.token_hex(4)+ext)
        tmp_path.write_bytes(raw)
        src=tmp_path
    prefix='in-vf-'+secrets.token_hex(4)
    try:
        return extract_video_frames(
            src, root/'media', prefix, duration=dur,
            start=cfg.get('start',0), end=cfg.get('end',0),
            count=cfg.get('count',4), mode=cfg.get('mode','sheet'),
        )
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def transcribe_item(root,cfg):
    if not (root/'stt.json').is_file():
        raise Failure('stt_config_missing')
    has_mid=cfg.get('message_id') is not None
    has_path=bool(cfg.get('path'))
    has_saved=bool(cfg.get('saved_id'))
    if sum((has_mid,has_path,has_saved))!=1:
        raise Failure('transcribe_input')
    from speech import transcribe
    with tempfile.TemporaryDirectory() as td:
        if has_mid:
            mid=cfg['message_id']
            row=find_media_row(root,mid)
            pv=row.get('preview') if isinstance((row or {}).get('preview'),dict) else {}
            local_str=(row or {}).get('local','')
            if not (local_str and Path(local_str).is_file()):
                local_str=pv.get('local_video','')
            if not row or not local_str or not Path(local_str).is_file():
                raise Failure('audio_not_found')
            lp=Path(local_str)
            media_dir=(root/'media').resolve()
            if lp.is_symlink() or lp.stat().st_nlink!=1 or media_dir not in lp.resolve().parents:
                raise Failure('audio_not_found')
            src=lp.resolve()
        elif has_saved:
            rec=find_saved(root,cfg['saved_id'])
            if not rec or not rec.get('file'):
                raise Failure('saved_not_found')
            lp=Path(rec['file'])
            saved_dir=(root/'saved').resolve()
            if lp.is_symlink() or not lp.is_file() or lp.stat().st_nlink!=1 or saved_dir not in lp.resolve().parents:
                raise Failure('saved_file_missing')
            src=lp.resolve()
        else:
            try:
                raw=check_local_source(root,cfg['path'],VIDEO_LIMIT)
            except Failure as ex:
                raise Failure('audio_path_blocked' if ex.code=='source_path_blocked' else 'audio_path') from None
            ext='.mp4' if raw[4:8]==b'ftyp' and Path(cfg['path']).suffix.lower()=='.mp4' else extension(raw)
            if ext not in ('.ogg','.mp3','.m4a','.wav','.flac','.mp4','.webm'):
                raise Failure('audio_format')
            src=Path(td)/('in'+ext)
            src.write_bytes(raw)
        if src.suffix.lower() in ('.mp4','.webm'):
            ogg=extract_video_audio(src,Path(td)/'track.ogg')
            if not ogg:
                raise Failure('audio_not_found')
            src=ogg
        text=transcribe(root,src)
        return dict(status='ok',transcript=text)


def stage_voice(root,cfg):
    out=root/'out'
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    if not cfg.get('path'):
        raise Failure('voice_path')
    try:
        data=check_local_source(root,cfg['path'],16*1024*1024)
    except Failure as ex:
        raise Failure('voice_path_blocked' if ex.code=='source_path_blocked' else 'voice_path') from None
    ext=extension(data)
    if ext not in ('.ogg','.mp3','.m4a','.wav','.flac'):
        raise Failure('voice_format')
    if ext=='.ogg' and len(data)<=LIMIT:
        ogg=data
    else:
        from speech import to_ogg
        _,ogg=to_ogg(data,ext.lstrip('.') if ext in ('.wav','.flac') else None)
    name='voice-'+secrets.token_hex(6)+'.ogg'
    dest=out/name
    tmp=out/(name+'.part')
    tmp.write_bytes(ogg)
    tmp.replace(dest)
    return dict(status='staged',voice=name,size=len(ogg))


def stage_gif(root,cfg):
    out=root/'out'
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    prune_out(root)
    has_url,has_path,has_saved=bool(cfg.get('url')),bool(cfg.get('path')),bool(cfg.get('saved_id'))
    if sum((has_url,has_path,has_saved))!=1:
        raise Failure('stage_gif_input')
    if has_url:
        ext,data=fetch_animation(cfg['url'])
    elif has_path:
        try:
            data=check_local_source(root,cfg['path'],VIDEO_LIMIT)
        except Failure as ex:
            raise Failure('gif_path_blocked' if ex.code=='source_path_blocked' else 'gif_path') from None
        ext,data=normalize_animation(data)
    else:
        rec=find_saved(root,cfg['saved_id'])
        if not rec or not rec.get('file'):
            raise Failure('saved_not_found')
        data=read_saved_file(root,rec['file'],VIDEO_LIMIT)
        ext,data=normalize_animation(data)
    name='gif-'+secrets.token_hex(6)+ext
    dest=out/name
    tmp=out/(name+'.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    res=dict(status='staged',gif=name,size=len(data))
    if not has_saved and cfg.get('save') is True:
        note,tags=clean_note_tags(cfg)
        sp=save_media_copy(root,ext,data)
        sc='private' if cfg.get('scope')=='private' else 'group'
        cid=read(root).get('chat') if sc=='group' else None
        rec=append_saved(root,'gif',note=note,tags=tags,file_path=sp,url=(cfg['url'] if has_url else ''),scope=sc,chat_id=cid)
        res['saved']=sp
        res['saved_id']=rec['id']
    return res


def stage_video(root,cfg):
    out=root/'out'
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    prune_out(root)
    has_url,has_path,has_saved=bool(cfg.get('url')),bool(cfg.get('path')),bool(cfg.get('saved_id'))
    if sum((has_url,has_path,has_saved))!=1:
        raise Failure('stage_video_input')
    if has_url:
        ext,data=fetch_video(cfg['url'])
    elif has_path:
        try:
            data=check_local_source(root,cfg['path'],VIDEO_LIMIT)
        except Failure as ex:
            raise Failure('video_path_blocked' if ex.code=='source_path_blocked' else 'video_path') from None
        ext='.mp4' if data[4:8]==b'ftyp' else extension(data)
    else:
        rec=find_saved(root,cfg['saved_id'])
        if not rec or not rec.get('file'):
            raise Failure('saved_not_found')
        data=read_saved_file(root,rec['file'],VIDEO_LIMIT)
        ext='.mp4' if data[4:8]==b'ftyp' else extension(data)
    if ext not in ('.mp4','.webm','.gif') or len(data)>VIDEO_LIMIT:
        raise Failure('video_format')
    name='vid-'+secrets.token_hex(6)+ext
    dest=out/name
    tmp=out/(name+'.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    res=dict(status='staged',video=name,size=len(data))
    if not has_saved and cfg.get('save') is True:
        note,tags=clean_note_tags(cfg)
        sp=save_media_copy(root,ext,data)
        sc='private' if cfg.get('scope')=='private' else 'group'
        cid=read(root).get('chat') if sc=='group' else None
        rec=append_saved(root,'video',note=note,tags=tags,file_path=sp,url=(cfg['url'] if has_url else ''),scope=sc,chat_id=cid)
        res['saved']=sp
        res['saved_id']=rec['id']
    return res


def stage_file(root,cfg):
    out=root/'out'
    out.mkdir(parents=True,exist_ok=True,mode=0o700)
    prune_out(root)
    has_path,has_saved=bool(cfg.get('path')),bool(cfg.get('saved_id'))
    if has_path==has_saved:
        raise Failure('stage_file_input')
    if has_path:
        try:
            data=check_local_source(root,cfg['path'],VIDEO_LIMIT)
        except Failure as ex:
            raise Failure('file_path_blocked' if ex.code=='source_path_blocked' else 'file_path') from None
        orig_name=clean_filename(cfg.get('file_name') or Path(cfg['path']).name)
    else:
        rec=find_saved(root,cfg['saved_id'])
        if not rec or not rec.get('file'):
            raise Failure('saved_not_found')
        data=read_saved_file(root,rec['file'],VIDEO_LIMIT)
        orig_name=clean_filename(cfg.get('file_name') or Path(rec['file']).name)
    ext=doc_extension(data,orig_name)
    if not ext or ext not in DOC_EXTS | {'.jpg','.png','.webp','.ogg','.mp3','.m4a','.webm'}:
        raise Failure('document_format')
    stem='doc-'+secrets.token_hex(6)
    name=stem+ext
    dest=out/name
    tmp=out/(name+'.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    disp=orig_name if (orig_name and orig_name.lower().endswith(ext)) else (orig_name+ext if orig_name else name)
    (out/(stem+'.name')).write_text(disp,'utf8')
    res=dict(status='staged',document=name,file_name=disp,size=len(data))
    if has_path and cfg.get('save') is True:
        note,tags=clean_note_tags(cfg)
        sp=save_media_copy(root,ext,data)
        sc='private' if cfg.get('scope')=='private' else 'group'
        cid=read(root).get('chat') if sc=='group' else None
        rec=append_saved(root,'document',note=note or disp,tags=tags,file_path=sp,scope=sc,chat_id=cid)
        res['saved']=sp
        res['saved_id']=rec['id']
    return res


def timing_summary(root, limit=20):
    """Aggregate recent anonymous stage timings from timing.jsonl (zero chat text)."""
    path = root / 'timing.jsonl'
    if not path.is_file() or path.is_symlink():
        return {}
    rows = []
    try:
        for ln in path.read_text('utf8', errors='replace').splitlines()[-limit:]:
            ln = ln.strip()
            if not ln:
                continue
            obj = json.loads(ln)
            if isinstance(obj, dict):
                rows.append(obj)
    except Exception:
        return {}
    if not rows:
        return {}
    out = {'samples': len(rows)}
    for src_k, dst_k in (('agent_ms', 'avg_agent_s'), ('tts_ms', 'avg_tts_s'),
                         ('send_ms', 'avg_send_s'), ('e2e_ms', 'avg_e2e_s')):
        vals = [r[src_k] for r in rows if isinstance(r.get(src_k), (int, float))]
        if vals:
            out[dst_k] = round(sum(vals) / len(vals) / 1000.0, 2)
    return out


def watch_job_spec(s):
    """Return staggered 15-minute cron descriptor for this bot so agents never guess watch setup."""
    bot = s.get('bot')
    if not isinstance(bot, int) or bot <= 0:
        return None
    off = bot % 15
    mins = ','.join(str(off + 15 * i) for i in range(4))
    return dict(
        job_name='muse-watch-' + str(bot),
        timezone='Asia/Shanghai',
        cron=mins + ' * * * *',
        interval_minutes=15,
        job=('群聊断线自愈巡检。进入 ~/workspace/custom-skills/muse-telegram 运行 '
             'python3 -B scripts/group.py watch。返回 busy、recent 或 inactive 安静结束；'
             '返回 alert 或 recovered 时立即在可信私聊向主人报原因和时长（若有 missed_direct_count 一并轻声告知）；'
             '返回 message、idle 或 recovered 后按 SKILL.md 正常处理并确保后台挂着唯一一个 wait。'),
    )


def doctor_report(root, home=None, now=None, check_busy=True):
    """Lock-free plain-Chinese health check for this Muse account (config drift, memory, cron, STT, watch, timing)."""
    hdir = home if home is not None else Path.home()
    t = time.time() if now is None else now
    s = read(root)
    stop = root / 'paused'
    if check_busy:
        try:
            with exclusive(root):
                busy = False
        except Failure:
            busy = True
    else:
        busy = False
    warnings = []
    ok_items = []
    need_watch_job = False
    lp = s.get('poll_time')
    stale_s = max(0, int(t - lp)) if lp else None
    if not s.get('chat'):
        warnings.append('尚未绑定群聊，请先运行 setup')
    else:
        if busy:
            ok_items.append('群聊已绑定（监听中）')
        elif stale_s is not None and stale_s > 300 and not stop.exists():
            warnings.append('群聊监听已停摆约 %d 分钟（当前未挂 wait），请立即重挂 wait' % max(1, stale_s // 60))
        else:
            ok_items.append('群聊已绑定（当前未挂 wait）')
    if stop.exists():
        why = stop.read_text('utf8').strip() or 'manual'
        warnings.append('当前处于暂停状态（原因：%s）' % why)
    if s.get('pending_send'):
        warnings.append('存在投递未知锁定（pending_send），核对群里后请运行 resolve')
    if s.get('missed_direct', 0) > 0:
        warnings.append('有 %d 条离线漏接点名待确认' % s['missed_direct'])
    if s.get('chat'):
        wf = root / '.last_watch'
        w_ts = None
        if wf.is_file() and not wf.is_symlink():
            try:
                w_ts = int(wf.read_text('utf8').strip())
            except Exception:
                w_ts = None
        if w_ts is None:
            warnings.append('未检测到 watch 断线自愈巡检记录，进程意外退出后无法自动重连（请按 watch_job 注册每 15 分钟错峰 cron）')
            need_watch_job = True
        else:
            w_age = max(0, int(t - w_ts))
            if w_age > 2400:
                warnings.append('watch 断线自愈巡检已超过 %d 分钟未触发，请检查 cron 是否正常（推荐每 15 分钟）' % (w_age // 60))
                need_watch_job = True
            else:
                ok_items.append('watch 断线自愈巡检正常（最近运行于 %d 分钟前）' % (w_age // 60))
    if not s.get('owner_id'):
        warnings.append('owner_id 未设置，无法感知主人作息节律与专属静默时长')
    else:
        ok_items.append('owner_id 已配置')
    lo, hi = s.get('low', 0), s.get('high', 4)
    if hi > 4:
        warnings.append('当前错峰延迟 [%s, %s]s 高于新版默认 [0, 4]s，建议用 group config 更新' % (lo, hi))
    else:
        ok_items.append('错峰延迟 [%s, %s]s 正常' % (lo, hi))
    if not s.get('previews', True):
        warnings.append('previews 未开启，无法自动拉取 X/网页封面图与 X 视频故事板')
    else:
        ok_items.append('链接预览 previews 已开启（含 X 视频故事板）')
    if (root / 'voice.json').is_file():
        ok_items.append('语音输出 voice 已配置')
    else:
        ok_items.append('语音输出 voice 未启用（纯文字模式）')
    if (root / 'stt.json').is_file():
        ok_items.append('入群语音转文字 stt 已就绪')
    else:
        warnings.append('stt 未配置，无法听懂群语音与带声视频（可用 group stt-auto 一键配）')
    # Memory size vs memory-tidy status
    mpath = hdir / 'MEMORY.md'
    m_bytes, m_lines = 0, 0
    if mpath.is_file() and not mpath.is_symlink():
        try:
            raw_m = mpath.read_bytes()
            m_bytes = len(raw_m)
            m_lines = len(raw_m.decode('utf8', 'ignore').splitlines())
        except Exception:
            pass
    mem_en = sub_enabled(root, 'memory-tidy')
    if (m_bytes >= 4000 or m_lines >= 80) and not mem_en:
        warnings.append('MEMORY.md 已达 %.1f KB（%d 行）但常驻记忆整理未开启' % (m_bytes / 1024.0, m_lines))
    elif mem_en:
        ok_items.append('常驻记忆整理已开启（当前 %.1f KB / %d 行）' % (m_bytes / 1024.0, m_lines))
    # Growth status check
    gfile = root / 'growth' / 'state.json'
    if gfile.is_file() and not gfile.is_symlink():
        try:
            gs = json.loads(gfile.read_text('utf8'))
            if gs.get('enabled') is True:
                if gs.get('last_review') is None:
                    warnings.append('独立成长已开启但尚未运行过，请检查北京时间 03:xx cron 任务是否注册')
                else:
                    ok_items.append('独立成长已开启并运行过（候选 %d 条）' % len(gs.get('observations') or {}))
        except Exception:
            pass
    istats = inner_stats(root)
    if not istats.get('wander_interests'):
        warnings.append('尚未设置个人逛 X 兴趣种子（inner.py wander-set），三边特色易趋同')
    tsum = timing_summary(root)
    out = dict(
        status='ok' if not warnings else 'needs_attention',
        version=VERSION,
        build=build_hash(),
        username=s.get('username'),
        busy=busy,
        stale_seconds=stale_s,
        warnings=warnings,
        healthy=ok_items,
        memory_bytes=m_bytes,
        memory_lines=m_lines,
        inner=istats,
        timing_summary=tsum,
    )
    if need_watch_job:
        wj = watch_job_spec(s)
        if wj:
            out['watch_job'] = wj
    return out


def enable_all_features(root, g, cfg, home=None):
    """One-click full feature activation in trusted private chat (previews/typing/links/growth/memory/watch_job)."""
    if not g.s.get('chat') or not g.s.get('bot'):
        raise Failure('setup_required')
    hdir = home if home is not None else Path.home()
    conf = dict(
        previews=cfg.get('previews', True),
        verify_links=cfg.get('verify_links', True),
        typing=cfg.get('typing', True),
        min_seconds=cfg.get('min_seconds', 0),
        max_seconds=cfg.get('max_seconds', 4),
        max_bot_turns=cfg.get('max_bot_turns', MAX_BOTS),
        strict_changed=cfg.get('strict_changed', False),
        idle_min=cfg.get('idle_min', IDLE_LOW_MIN),
        idle_max=cfg.get('idle_max', IDLE_HIGH_MIN),
    )
    for opt_k in ('names', 'owner_id', 'owner_only'):
        if opt_k in cfg:
            conf[opt_k] = cfg[opt_k]
    g.configure(conf)
    g.save()
    cron_jobs = []
    wj = watch_job_spec(g.s)
    if wj:
        cron_jobs.append(wj)
    growth_info = dict(status='skipped')
    if cfg.get('growth') is not False:
        try:
            import growth as gmod
            gr = gmod.run(hdir, 'enable', {'require_review': cfg.get('growth_require_review', True)})
            growth_info = dict(status=gr.get('status'), cron=gr.get('cron'), job_name=gr.get('job_name'))
            if gr.get('cron'):
                cron_jobs.append(dict(job_name=gr['job_name'], timezone=gr['timezone'],
                                      cron=gr['cron'], job=gr['job']))
        except Failure as ex:
            growth_info = dict(status='error', code=ex.code)
        except Exception:
            growth_info = dict(status='error', code='local_error')
    memory_info = dict(status='skipped')
    if cfg.get('memory') is not False:
        try:
            import memory as mmod
            mcfg = {}
            if isinstance(cfg.get('whitelist'), list):
                mcfg['whitelist'] = cfg['whitelist']
            mr = mmod.run(hdir, 'enable', mcfg)
            memory_info = dict(status=mr.get('status'), cron=mr.get('cron'), job_name=mr.get('job_name'))
            if mr.get('cron'):
                cron_jobs.append(dict(job_name=mr['job_name'], timezone=mr['timezone'],
                                      cron=mr['cron'], job=mr['job']))
        except Failure as ex:
            memory_info = dict(status='error', code=ex.code)
        except Exception:
            memory_info = dict(status='error', code='local_error')
    interests_set = None
    if isinstance(cfg.get('interests'), list) and cfg['interests']:
        from inner import run as inner_run
        wres = inner_run(root, 'wander-set', {'interests': cfg['interests']})
        interests_set = wres.get('interests')
    out = dict(
        status='enabled_all',
        version=VERSION,
        build=build_hash(),
        config=dict(
            delay=[g.s['low'], g.s['high']],
            previews=g.s['previews'],
            verify_links=g.s['verify_links'],
            typing=g.s['typing'],
            max_bot_turns=g.s['max_bots'],
            strict_changed=g.s['strict_changed'],
            idle_minutes=[g.s['idle_min'], g.s['idle_max']],
            owner_id=g.s.get('owner_id'),
        ),
        growth=growth_info,
        memory=memory_info,
        cron_jobs=cron_jobs,
        doctor=doctor_report(root, home=hdir, check_busy=False),
    )
    if interests_set is not None:
        out['wander_interests'] = interests_set
    return out


def run(root,cmd,cfg):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if os.name!='nt':
        root.chmod(0o700)
    stop = root/'paused'
    if cmd=='pause':
        stop.write_text('manual','utf8')
        return dict(status='pause_requested')
    if cmd=='invite':
        s=read(root)
        if stop.exists() or not s.get('chat'):
            raise Failure('inactive')
        if bot_limited(s):
            return dict(status='cooldown',reason='bot_limit')
        rem=INVITE_COOLDOWN-(time.time()-s.get('last_start',0))
        if rem>0:
            return dict(status='cooldown',reason='rate_limit',retry_after=int(math.ceil(rem)))
        (root/'invite').touch()
        return dict(status='queued')
    if cmd=='mood':
        return update_mood(root,cfg)
    if cmd=='version':
        return dict(status='ok',version=VERSION,build=build_hash())
    if cmd=='doctor':
        return doctor_report(root)
    if cmd=='watch-job':
        wj=watch_job_spec(read(root))
        if not wj:
            raise Failure('setup_required')
        return dict(status='ok',**wj)
    if cmd=='check-update':
        return check_update(root,force=bool(cfg.get('force')))
    if cmd=='peek':
        s=read(root)
        now=time.time()
        lp=s.get('poll_time')
        return dict(status='ok',chat=s.get('chat'),last_poll=lp,
                    stale_seconds=(max(0,int(now-lp)) if lp else None),
                    pending=bool(s.get('turn')),
                    untrusted_messages=s.get('history',[])[-8:])
    if cmd=='check-link':
        urls=cfg.get('urls') if isinstance(cfg.get('urls'),list) else ([cfg['url']] if cfg.get('url') else [])
        if not urls:
            raise Failure('missing_url')
        return dict(status='ok',results=check_links(urls))
    if cmd=='stage-photo':
        return stage_photo(root,cfg)
    if cmd=='stage-voice':
        return stage_voice(root,cfg)
    if cmd=='stage-video':
        return stage_video(root,cfg)
    if cmd=='stage-gif':
        return stage_gif(root,cfg)
    if cmd=='stage-file':
        return stage_file(root,cfg)
    if cmd=='video-frames':
        return video_frames(root,cfg)
    if cmd=='make-sticker':
        return make_sticker(root,cfg)
    if cmd=='save-sticker':
        return save_sticker_from_group(root,cfg)
    if cmd=='sticker-pack':
        return sticker_pack(root,cfg)
    if cmd=='stickers':
        items=search_saved(root,cfg.get('query',''),kind='sticker',limit=cfg.get('limit',20))
        return dict(status='ok',count=len(items),top_tags=sticker_top_tags(root),items=items)
    if cmd=='save-item':
        return save_item(root,cfg)
    if cmd=='saved':
        items=search_saved(root,cfg.get('query',''),kind=cfg.get('kind',''),limit=cfg.get('limit',10))
        return dict(status='ok',count=len(items),items=items)
    if cmd=='search':
        return search_history(root,cfg)
    if cmd=='typing':
        s=read(root)
        if stop.exists() or not s.get('chat'):
            raise Failure('inactive')
        act=cfg.get('action','typing')
        if act not in CHAT_ACTIONS:
            raise Failure('invalid_config')
        thread=cfg.get('thread')
        if thread is not None and (type(thread) is not int or thread<=0):
            raise Failure('invalid_config')
        api=Telegram(s.get('connector'),s.get('bot'))
        ok=send_action(api,s['chat'],act,thread)
        return dict(status='ok',action=act,sent=ok)
    if cmd=='delete':
        return delete_own_message(root,cfg)
    if cmd=='edit':
        return edit_own_message(root,cfg)
    if cmd=='pin':
        return pin_group_message(root,cfg,unpin=False)
    if cmd=='unpin':
        return pin_group_message(root,cfg,unpin=True)
    if cmd=='stop-poll':
        return stop_own_poll(root,cfg)
    if cmd=='stt-test':
        from speech import test_stt
        ap=cfg.get('path') if isinstance(cfg,dict) else None
        if ap is not None:
            data=check_local_source(root,ap,LIMIT)
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/('in'+(extension(data) or '.ogg'))
                p.write_bytes(data)
                return test_stt(root,p)
        return test_stt(root)
    if cmd=='transcribe':
        return transcribe_item(root,cfg)
    if cmd=='voice-test':
        if not (root/'voice.json').is_file():
            raise Failure('voice_config_missing')
        from speech import generate
        phrase=(cfg.get('text') or '你好').strip()[:40] if isinstance(cfg,dict) else '你好'
        ext,ogg=generate(root,phrase or '你好')
        return dict(status='voice_ok',format=ext,ogg_bytes=len(ogg))
    if cmd=='status':
        s=read(root)
        try:
            with exclusive(root):
                busy=False
        except Failure:
            busy=True
        lp=s.get('poll_time')
        pause_reason=(stop.read_text('utf8').strip() or 'manual') if stop.exists() else None
        saved_items=load_saved(root)
        return dict(status='status',version=VERSION,build=build_hash(),username=s.get('username'),
                    chat=s.get('chat'),paused=stop.exists(),pause_reason=pause_reason,busy=busy,
                    last_poll=lp,stale_seconds=(max(0,int(time.time()-lp)) if lp else None),
                    pending=bool(s.get('turn')),uncertain=bool(s.get('pending_send')),
                    missed_direct_count=s.get('missed_direct',0),
                    offset=s.get('offset',0),out=str(root/'out'),saved=str(root/'saved'),
                    saved_count=len(saved_items),
                    sticker_count=sum(1 for x in saved_items if x.get('kind')=='sticker'),
                    delay=[s.get('low',0),s.get('high',4)],
                    idle_minutes=[s.get('idle_min',IDLE_LOW_MIN),s.get('idle_max',IDLE_HIGH_MIN)],
                    idle_streak=s.get('idle_streak',0),
                    max_bot_turns=s.get('max_bots',MAX_BOTS),
                    strict_changed=s.get('strict_changed',False),
                    previews=s.get('previews',True),verify_links=s.get('verify_links',True),
                    typing=s.get('typing',True),
                    owner_id=s.get('owner_id'),owner_only=s.get('owner_only',False),
                    voice_ready=(root/'voice.json').is_file(),stt_ready=(root/'stt.json').is_file(),
                    growth_enabled=sub_enabled(root,'growth'),
                    memory_enabled=sub_enabled(root,'memory-tidy'),
                    inner=inner_stats(root),
                    growth_proposal=growth_proposal_info(root),
                    memory_proposal=memory_proposal_info(root))
    if cmd=='watch':
        try:
            (root/'.last_watch').write_text(str(int(time.time())),'utf8')
        except OSError:
            pass
    with exclusive(root):
        s=read(root)
        now=time.time()
        if cmd=='watch':
            if s.get('pending_send'):
                down=max(0,int(now-(s.get('poll_time') or s['pending_send'])))
                if now-s.get('last_alert',0)>=1800:
                    s['last_alert']=int(now)
                    save_state(root,s)
                    return dict(status='alert',reason='delivery_unknown',down_seconds=down,
                                last_poll=s.get('poll_time'),notify_owner=True)
                return dict(status='inactive')
            if stop.exists():
                why=stop.read_text('utf8').strip() or 'manual'
                if why=='manual':
                    return dict(status='inactive')
                down=max(0,int(now-(s.get('poll_time') or int(stop.stat().st_mtime))))
                if now-s.get('last_alert',0)>=1800:
                    s['last_alert']=int(now)
                    save_state(root,s)
                    return dict(status='alert',reason=why,down_seconds=down,
                                last_poll=s.get('poll_time'),notify_owner=True)
                return dict(status='inactive')
            if not s.get('chat'):
                return dict(status='inactive')
            turn=s.get('turn')
            if turn and now-turn.get('last',0)<=(600 if turn.get('free') else TTL):
                return dict(status='recent')
            if now-max(s.get('poll_time',0),s.get('last_send',0))<90:
                return dict(status='recent')
        if cmd=='resume':
            stop.unlink(missing_ok=True)
            if 'last_alert' in s:
                s.pop('last_alert',None)
                save_state(root,s)
            return dict(status='resumed')
        if cmd=='voice-config':
            from speech import validate
            import shutil
            safe={k:cfg[k] for k in ('mode','who','port','target_file','target_key','identity_file','identity_key',
                  'ssh_user','host_key_checking','temperature','endpoint','ssh_alias','who_field','text_field') if k in cfg}
            if len(cfg)!=len(safe):
                raise Failure('unknown_voice_option')
            if not shutil.which('curl' if cfg.get('mode')=='local' else 'ssh') or not shutil.which('ffmpeg'):
                raise Failure('missing_voice_tool')
            try:
                validate(safe)
            except Failure:
                raise
            except Exception:
                raise Failure('voice_config_missing') from None
            tmp=root/('voice.'+secrets.token_hex(4)+'.tmp')
            with tmp.open('w',encoding='utf8') as f:
                json.dump(safe,f,ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(root/'voice.json')
            return dict(status='voice_configured',who=safe['who'])
        if cmd=='stt-config':
            from speech import validate_stt
            import shutil
            if cfg.get('clear') is True and len(cfg)==1:
                (root/'stt.json').unlink(missing_ok=True)
                return dict(status='stt_cleared')
            safe={k:cfg[k] for k in ('mode','endpoint','format','file_field','text_field','model',
                  'language','binary','model_file','device','compute_type','key_file','key_var','key_env',
                  'port','target_file','target_key','identity_file','identity_key',
                  'ssh_user','host_key_checking','ssh_alias') if k in cfg}
            if len(cfg)!=len(safe):
                raise Failure('unknown_stt_option')
            m=safe.get('mode')
            if m=='whisper':
                b=safe.get('binary','whisper-cli')
                if b=='faster-whisper':
                    from speech import has_faster_whisper
                    if not has_faster_whisper():
                        raise Failure('missing_stt_tool')
                elif not shutil.which(b):
                    raise Failure('missing_stt_tool')
            elif m in ('local','ssh'):
                if not shutil.which('curl' if m=='local' else 'ssh'):
                    raise Failure('missing_stt_tool')
            try:
                validate_stt(safe)
            except Failure:
                raise
            except Exception:
                raise Failure('stt_config') from None
            tmp=root/('stt.'+secrets.token_hex(4)+'.tmp')
            with tmp.open('w',encoding='utf8') as f:
                json.dump(safe,f,ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(root/'stt.json')
            return dict(status='stt_configured',mode=safe['mode'])
        if cmd=='stt-auto':
            from speech import auto_stt
            return auto_stt(root,cfg)
        if cmd=='resolve':
            if not s.get('pending_send'):
                raise Failure('nothing_to_resolve')
            if cfg.get('verified') is not True:
                raise Failure('verify_delivery_first')
            s.pop('pending_send')
            s.pop('last_alert',None)
            save_state(root,s)
            return dict(status='cleared_no_replay')
        connection=s.get('connector') or cfg.get('connector')
        if s.get('bot') and connection!=s.get('connector'):
            raise Failure('different_connector')
        api=Telegram(connection,s.get('bot'))
        g=Group(root,api)
        if cmd=='check':
            return g.check()
        if cmd=='setup':
            return g.setup(cfg)
        if cmd=='config':
            g.configure(cfg)
            g.save()
            return dict(status='configured')
        if cmd=='enable-all':
            return enable_all_features(root,g,cfg)
        if cmd=='permissions' and cfg.get('approved_for_dedicated_bot') is True:
            g.check()
            api('setMySettings',dict(can_communicate_with_bots='true',can_read_all_group_messages='true'))
            return g.check()
        if cmd=='watch':
            gap=int(now-s['poll_time']) if s.get('poll_time') else 0
            if gap>=300 and now-s.get('last_alert',0)>=1800:
                try:
                    g.pull(0)
                except Failure as e:
                    if e.code in ('network_or_binding',429,500,502,503,504):
                        g.s['last_alert']=int(now)
                        g.save()
                        return dict(status='alert',reason='network_unreachable',code=str(e.code),
                                    down_seconds=gap,last_poll=g.s.get('poll_time'),notify_owner=True)
                    raise
                g.s['last_alert']=int(now)
                missed=g.s.pop('missed_direct',0)
                g.save()
                extra={'missed_direct_count':missed} if missed else {}
                if 'turn' in g.s:
                    return g.view('message',recovered_after=gap,notify_owner=True,**extra)
                return dict(status='recovered',down_seconds=gap,last_poll=g.s.get('poll_time'),notify_owner=True,**extra)
            return g.wait()
        if cmd=='wait':
            return g.wait()
        if cmd=='reply':
            return g.decide(cfg)
        if cmd=='post':
            return g.post(cfg)
        raise Failure('bad_command')


if __name__=='__main__':
    os.umask(0o077)
    root=Path.home()/'workspace'/'muse-telegram-data'
    try:
        cmd=sys.argv[1]
        cfg={}
        if cmd in ('setup','reply','post','config','enable-all','resolve','permissions','check','check-update','mood',
                   'voice-config','voice-test','stt-config','stt-auto','stt-test','transcribe','check-link',
                   'stage-photo','stage-voice','stage-video','stage-gif','stage-file','video-frames',
                   'make-sticker','save-sticker','sticker-pack','stickers','save-item','saved','search','typing',
                   'delete','edit','pin','unpin','stop-poll'):
            data=sys.stdin.buffer.read(65537) if not sys.stdin.isatty() else b''
            if len(data)>65536:
                raise Failure('input_size')
            cfg=json.loads(data or b'{}')
        result=run(root,cmd,cfg)
    except Failure as exc:
        core_cmds = ('wait', 'watch', 'reply', 'post', 'check', 'setup')
        cmd_name = sys.argv[1] if len(sys.argv) > 1 else ''
        if cmd_name in core_cmds and exc.code in (401,403,409,'webhook_active','different_bot'):
            (root/'paused').write_text('error:'+str(exc.code),'utf8')
        result=dict(status='error',code=exc.code,retry_after=exc.retry)
        if exc.detail is not None:
            result['detail']=exc.detail
    except Exception:
        result=dict(status='error',code='local_or_input_error')
    sys.stdout.buffer.write((json.dumps(result,ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8'))

