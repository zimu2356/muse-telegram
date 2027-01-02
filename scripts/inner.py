"""Optional per-account inner life, continuous thought chain, associative recall & X-wandering.
Stdlib only, dedicated inner.lock, zero RPG scores, never pollutes MEMORY.md or SOUL.md."""
from contextlib import contextmanager
import datetime as dt
import json
import os
from pathlib import Path
import random
import re
import secrets
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transport import Failure

CST = dt.timezone(dt.timedelta(hours=8))
MAX_MIND = 3
MAX_THOUGHTS = 5
MAX_FOCUS = 2
MAX_LOOPS = 6
MAX_BONDS = 6
MAX_LORE = 20
MAX_INTERESTS = 12
MAX_SEEN_URLS = 120
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
ARCH_YM_RE = re.compile(r'^archive-(\d{4})-(\d{2})$')
GROUP_TAG_RE = re.compile(r'^(?P<pfx>(?:\d{4}-\d{2}-\d{2}\s+)?)\[群(?::(-?\d+))?\]\s*')
PRIVATE_TAG_RE = re.compile(r'^(?P<pfx>(?:\d{4}-\d{2}-\d{2}\s+)?)\[私聊?\]\s*')
URL_STRIP_RE = re.compile(r'https?://\S+', re.I)
CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]{2,}')
ASCII_WORD_RE = re.compile(r'[a-z][a-z0-9_-]{2,}')
_FILE_CACHE = {}
_FILE_CACHE_MAX = 64
_FILE_CACHE_STATS = {'hits': 0, 'misses': 0}

STOP_BIGRAMS = frozenset({
    '什么', '怎么', '这个', '那个', '可以', '不是', '没有', '一个', '我们', '你们', '他们', '她们',
    '自己', '现在', '已经', '就是', '还是', '觉得', '感觉', '一下', '一点', '今天', '昨天', '明天',
    '晚上', '早上', '下午', '中午', '老公', '老婆', '姐姐', '妹妹', '哈哈', '嘿嘿', '呵呵', '呜呜',
    '嗯嗯', '好的', '收到', '知道', '谢谢', '喜欢', '可爱', '真的', '确实', '然后', '因为', '所以',
    '但是', '如果', '时候', '东西', '事情', '问题', '大家', '一起', '回来', '刚才', '有点', '那么',
    '这么', '或者', '比如', '不过', '其实', '应该', '可能', '需要', '开始', '结束', '一直', '比较',
    '非常', '特别', '不要', '不用', '不能', '不会', '不想', '看看', '聊聊', '说话', '干嘛',
    '这里', '那里', '这样', '那样', '还有', '起来', '出来', '过来', '过去', '一会', '是不', '有没',
    '怎么', '为什', '好喜', '太可', '真好', '好看', '好可', '没问', '差不', '不多', '应该', '有点',
})
STOP_CJK_CHARS = frozenset('的了是在我你他她它这那不很也就都还要会能把被让和跟与着过吗呢呀啊吧哦嘛喔哈嘿呵呜嗯好真太挺最知到道今昨明天')
STOP_EDGE_CHARS = frozenset('的了吗呢呀啊吧哦嘛喔哈嘿呵呜嗯')
STOP_TRIGRAMS = frozenset({
    '不知道', '一会儿', '是不是', '有没有', '怎么样', '可以吗', '好喜欢', '我今天', '刚才说',
    '为什么', '什么鬼', '这么说', '我觉得', '看起来', '哈哈哈', '嘿嘿嘿', '太可爱', '真好看',
    '好可爱', '没问题', '差不多', '应该吧', '确实是', '有点像', '怎么了', '干嘛呢', '吃什么',
    '去哪里', '睡了吗', '晚安呀', '早安呀', '你在哪', '干什么', '好不好', '要不要', '对不对',
})
STOP_ASCII = frozenset({
    'http', 'https', 'www', 'com', 'org', 'net', 'the', 'and', 'for', 'you', 'are', 'that',
    'this', 'with', 'from', 'have', 'not', 'but', 'yes', 'status', 'html', 'jpg', 'png', 'gif', 'mp4',
})


def _clean(raw, limit=160):
    if not isinstance(raw, str):
        raise Failure('invalid_config')
    return re.sub(r'\s+', ' ', raw).strip()[:limit]


def _ago(t, at):
    mins = max(0, int((t - (at or t)) // 60))
    if mins < 5:
        return '刚刚'
    if mins < 60:
        return '%d分钟前' % mins
    hrs = max(1, round(mins / 60))
    if hrs < 24:
        return '约%d小时前' % hrs
    return '%d天前' % max(1, round(hrs / 24))


def _load(root):
    p = root / 'inner.json'
    if not p.is_file() or p.is_symlink():
        old = root / 'mood.json'
        if old.is_file() and not old.is_symlink():
            try:
                obj = json.loads(old.read_text('utf8'))
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
        return {}
    try:
        obj = json.loads(p.read_text('utf8'))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


@contextmanager
def _inner_lock(root):
    """Dedicated lightweight lock for inner.json; completely separate from group.py consumer.lock."""
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / 'inner.lock').open('a+b') as f:
        locked = False
        deadline = time.monotonic() + 2.0
        while not locked:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError:
                if time.monotonic() >= deadline:
                    raise Failure('busy') from None
                time.sleep(0.01)
        try:
            yield
        finally:
            try:
                if os.name == 'nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_UN)
            except OSError:
                pass


def _save(root, data):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = root / ('inner.' + secrets.token_hex(4) + '.tmp')
    with tmp.open('w', encoding='utf8') as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if os.name != 'nt':
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    tmp.replace(root / 'inner.json')


def _prune(data, now):
    if isinstance(data.get('mood'), dict) and now >= data['mood'].get('expires_at', 0):
        data.pop('mood', None)
    data['on_mind'] = [
        n for n in (data.get('on_mind') or [])
        if isinstance(n, dict) and n.get('text') and now < n.get('expires_at', 0)
    ][-MAX_MIND:]
    data['thoughts'] = [
        n for n in (data.get('thoughts') or [])
        if isinstance(n, dict) and n.get('text') and now < n.get('expires_at', 0)
    ][-MAX_THOUGHTS:]
    data['focus'] = [
        n for n in (data.get('focus') or [])
        if isinstance(n, dict) and n.get('text') and now < n.get('expires_at', 0)
    ][-MAX_FOCUS:]
    data['open_loops'] = [
        n for n in (data.get('open_loops') or [])
        if isinstance(n, dict) and n.get('text') and now < n.get('expires_at', 0)
    ][-MAX_LOOPS:]
    nw = data.get('next_wait')
    if not isinstance(nw, dict) or now >= nw.get('expires_at', 0):
        data.pop('next_wait', None)
    bonds = {}
    for who, rec in (data.get('bonds') or {}).items():
        if isinstance(rec, dict) and rec.get('text') and now < rec.get('expires_at', 0):
            bonds[who] = rec
    data['bonds'] = bonds
    return data


def _upcoming_dates(data, now):
    today = dt.datetime.fromtimestamp(now, CST).date()
    out = []
    for item in (data.get('dates') or []):
        if not isinstance(item, dict) or not item.get('date') or not item.get('title'):
            continue
        try:
            y, m, d = (int(x) for x in item['date'].split('-'))
            rep = item.get('repeat', 'none')
            if rep == 'yearly':
                try:
                    target = dt.date(today.year, m, d)
                except ValueError:
                    target = dt.date(today.year, 2, 28)
                if target < today:
                    try:
                        target = dt.date(today.year + 1, m, d)
                    except ValueError:
                        target = dt.date(today.year + 1, 2, 28)
            elif rep == 'monthly':
                day = min(d, 28)
                target = dt.date(today.year, today.month, day)
                if target < today:
                    ny = today.year + (1 if today.month == 12 else 0)
                    nm = 1 if today.month == 12 else today.month + 1
                    target = dt.date(ny, nm, day)
            else:
                target = dt.date(y, m, d)
            delta = (target - today).days
            if delta == 0:
                out.append('今天：' + item['title'])
            elif delta == 1:
                out.append('明天：' + item['title'])
        except Exception:
            continue
    return out[:4]


def _set_next_wait(data, minutes, now):
    if type(minutes) is bool or not isinstance(minutes, (int, float)):
        raise Failure('invalid_config')
    mins = float(minutes)
    if not 8 <= mins <= 50:
        raise Failure('invalid_config')
    data['next_wait'] = dict(minutes=round(mins, 1), set_at=int(now), expires_at=int(now + 5400))
    return data['next_wait']['minutes']


def consume_next_wait(root, now=None):
    """Consume one-shot self-paced idle wait duration (in seconds) if set and unexpired."""
    if not (root / 'inner.json').is_file():
        return None
    t = time.time() if now is None else now
    with _inner_lock(root):
        data = _prune(_load(root), t)
        nw = data.pop('next_wait', None)
        if not isinstance(nw, dict):
            return None
        mins = nw.get('minutes')
        if not isinstance(mins, (int, float)) or not 8 <= mins <= 50:
            return None
        try:
            _save(root, data)
        except Exception:
            pass
        return int(round(mins * 60))


def _parse_loop_spec(loop):
    if isinstance(loop, str):
        txt = _clean(loop, 140)
        return dict(text=txt, about='', after_hours=0.0, days=7.0, scope=None) if txt else None
    if isinstance(loop, dict):
        txt = _clean(loop.get('text', ''), 140)
        if not txt:
            return None
        about = _clean(loop.get('about', ''), 24) if loop.get('about') is not None else ''
        try:
            after_h = float(loop.get('after_hours', 0))
            days = float(loop.get('days', 7))
        except Exception:
            raise Failure('invalid_config') from None
        if not 0 <= after_h <= 168 or not 1 <= days <= 30:
            raise Failure('invalid_config')
        sc = loop.get('scope')
        if sc is not None and sc not in ('group', 'private'):
            raise Failure('invalid_config')
        return dict(text=txt, about=about, after_hours=after_h, days=days, scope=sc)
    raise Failure('invalid_config')


def validate_side_effects(thought=None, mood=None, next_wait=None, diary=None, loop=None):
    if thought is not None:
        _clean(thought, 160)
    if diary is not None:
        _clean(diary, 600)
    if loop is not None:
        _parse_loop_spec(loop)
    if mood is not None:
        if isinstance(mood, str):
            _clean(mood, 160)
        elif isinstance(mood, dict):
            _clean(mood.get('text', ''), 160)
            try:
                hrs = float(mood.get('hours', 4))
            except Exception:
                raise Failure('invalid_config') from None
            if not 0.5 <= hrs <= 48:
                raise Failure('invalid_config')
        else:
            raise Failure('invalid_config')
    if next_wait is not None:
        if type(next_wait) is bool or not isinstance(next_wait, (int, float)) or not 8 <= float(next_wait) <= 50:
            raise Failure('invalid_config')


def _bound_chat_id(root):
    p = root / 'state.json'
    if not p.is_file() or p.is_symlink():
        return None
    try:
        cid = json.loads(p.read_text('utf8')).get('chat')
        return cid if type(cid) is int and cid != 0 else None
    except Exception:
        return None


def _parse_cfg_scope(root, cfg, default_scope='private'):
    raw_scope = cfg.get('scope')
    raw_cid = cfg.get('chat_id')
    if raw_cid is not None:
        if type(raw_cid) is not int or raw_cid == 0:
            raise Failure('invalid_config')
        scope = 'group' if raw_scope is None else raw_scope
    else:
        scope = default_scope if raw_scope is None else raw_scope
    if scope not in ('group', 'private'):
        raise Failure('invalid_config')
    cid = raw_cid
    if scope == 'group' and cid is None:
        cid = _bound_chat_id(root)
    return scope, cid


def _parse_scope_tag(text):
    m = GROUP_TAG_RE.match(text)
    if m:
        cid = int(m.group(2)) if m.group(2) else None
        body = (m.group('pfx') + text[m.end():]).strip()
        return 'group', cid, body
    m = PRIVATE_TAG_RE.match(text)
    if m:
        body = (m.group('pfx') + text[m.end():]).strip()
        return 'private', None, body
    return 'unknown', None, text


def _is_group_eligible(scope, item_chat_id, chat_id):
    if scope != 'group':
        return False
    if item_chat_id is not None:
        return chat_id is not None and item_chat_id == chat_id
    return True


def _parse_ymd(stem):
    if not DATE_RE.fullmatch(stem):
        return None
    try:
        y, m, d = (int(x) for x in stem.split('-'))
        return dt.date(y, m, d)
    except ValueError:
        return None


def _parse_archive_ym(stem):
    m = ARCH_YM_RE.fullmatch(stem)
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    return (y, mo) if 1 <= mo <= 12 else None


def _cached_entries(path, parser):
    key = str(path)
    try:
        st = path.stat()
    except OSError:
        _FILE_CACHE.pop(key, None)
        return ()
    sig = (st.st_mtime_ns, st.st_size)
    hit = _FILE_CACHE.get(key)
    if hit is not None and hit[0] == sig:
        _FILE_CACHE_STATS['hits'] += 1
        _FILE_CACHE[key] = _FILE_CACHE.pop(key)
        return hit[1]
    _FILE_CACHE_STATS['misses'] += 1
    try:
        raw = path.read_text('utf8', errors='replace')
    except OSError:
        _FILE_CACHE.pop(key, None)
        return ()
    parsed = tuple(parser(raw))
    _FILE_CACHE[key] = (sig, parsed)
    while len(_FILE_CACHE) > _FILE_CACHE_MAX:
        _FILE_CACHE.pop(next(iter(_FILE_CACHE)))
    return parsed


def _parse_diary_raw(raw):
    out = []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    for ln in lines[-200:]:
        clean_ln = re.sub(r'^-\s*\[\d{2}:\d{2}\]\s*', '', ln).strip()
        if not clean_ln:
            continue
        scope, cid, body = _parse_scope_tag(clean_ln)
        if body:
            out.append((scope, cid, body))
    return out


def _parse_archive_raw(raw):
    out = []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    for ln in lines[-400:]:
        if ln.startswith('#') or ln.startswith('<!--'):
            continue
        clean_ln = ln.lstrip('-* ').strip()
        if not clean_ln:
            continue
        scope, cid, body = _parse_scope_tag(clean_ln)
        if body:
            out.append((scope, cid, body))
    return out


def record_side_effects(root, thought=None, mood=None, next_wait=None, diary=None, now=None,
                        diary_scope='private', diary_chat_id=None, loop=None, loop_chat_id=None):
    """Silently record optional inner side-fields passed alongside group reply/skip (never sent to chat)."""
    if thought is None and mood is None and next_wait is None and diary is None and loop is None:
        return {}
    validate_side_effects(thought=thought, mood=mood, next_wait=next_wait, diary=diary, loop=loop)
    t = time.time() if now is None else now
    info = {}
    with _inner_lock(root):
        data = _prune(_load(root), t)
        if thought is not None:
            txt = _clean(thought, 160)
            if txt:
                lst = [n for n in data['thoughts'] if n['text'] != txt]
                lst.append(dict(text=txt, at=int(t), expires_at=int(t + 24 * 3600)))
                data['thoughts'] = lst[-MAX_THOUGHTS:]
                info['thought_saved'] = True
        if mood is not None:
            if isinstance(mood, str):
                mtxt, mhrs = _clean(mood, 160), 4.0
            elif isinstance(mood, dict):
                mtxt = _clean(mood.get('text', ''), 160)
                try:
                    mhrs = float(mood.get('hours', 4))
                except Exception:
                    raise Failure('invalid_config') from None
                if not 0.5 <= mhrs <= 48:
                    raise Failure('invalid_config')
            else:
                raise Failure('invalid_config')
            if not mtxt:
                data.pop('mood', None)
            else:
                data['mood'] = dict(text=mtxt, at=int(t), expires_at=int(t + mhrs * 3600))
            info['mood_saved'] = True
        if next_wait is not None:
            info['next_wait_minutes'] = _set_next_wait(data, next_wait, t)
        if loop is not None:
            lspec = _parse_loop_spec(loop)
            if lspec:
                lscope = lspec['scope'] or ('group' if loop_chat_id is not None else 'private')
                due_at = int(t + lspec['after_hours'] * 3600)
                exp_at = int(max(due_at + 86400, t + lspec['days'] * 86400))
                lrec = dict(id='lp-' + secrets.token_hex(4), text=lspec['text'], at=int(t),
                            due_at=due_at, expires_at=exp_at, scope=lscope)
                if lspec['about']:
                    lrec['about'] = lspec['about']
                if lscope == 'group' and loop_chat_id is not None:
                    lrec['chat_id'] = loop_chat_id
                loops = [x for x in (data.get('open_loops') or []) if x.get('text') != lspec['text']]
                loops.append(lrec)
                data['open_loops'] = loops[-MAX_LOOPS:]
                info['loop_saved'] = True
        if info:
            _save(root, data)
    if diary is not None:
        dtxt = _clean(diary, 600)
        if dtxt:
            dcfg = {'text': dtxt, 'scope': diary_scope}
            if diary_chat_id is not None:
                dcfg['chat_id'] = diary_chat_id
            with _inner_lock(root):
                cmd_diary_write(root, dcfg, now=t)
            info['diary_saved'] = True
    return info


def record_wander_urls(root, urls, now=None):
    """Silently record sent X/Twitter URLs into wander.seen_urls for automatic dedup."""
    if not urls:
        return 0
    t = time.time() if now is None else now
    with _inner_lock(root):
        data = _prune(_load(root), t)
        w = data.get('wander') if isinstance(data.get('wander'), dict) else {}
        seen = list(w.get('seen_urls') or [])
        added = 0
        for u in urls[:10]:
            if isinstance(u, str) and u.strip():
                cu = u.strip()[:300]
                if cu not in seen:
                    seen.append(cu)
                    added += 1
        if not added:
            return 0
        w['seen_urls'] = seen[-MAX_SEEN_URLS:]
        w['last_at'] = int(t)
        data['wander'] = w
        _save(root, data)
        return added


def _format_loop(lp, now):
    ago = _ago(now, lp.get('at', now))
    about = (lp.get('about') or '').strip()
    if about:
        return '关于%s（%s记挂）：%s' % (about, ago, lp['text'])
    return '%s记挂：%s' % (ago, lp['text'])


def peek(root, now=None, include_idle=False, include_wander=False, group_only=False, chat_id=None):
    """Tiny read-only snapshot for group.py wait(); returns empty dict when nothing active."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    idle_mode = bool(include_idle or include_wander)
    out = {}
    mood = data.get('mood')
    if isinstance(mood, dict) and mood.get('text'):
        if not (group_only and mood.get('scope') == 'private'):
            out['my_mood'] = '%s（%s）' % (mood['text'], _ago(t, mood.get('at', t)))
    notes = [n['text'] for n in (data.get('on_mind') or [])
             if not (group_only and n.get('scope') == 'private')]
    if notes:
        out['on_mind'] = notes
    due = _upcoming_dates(data, t)
    if due:
        out['upcoming_dates'] = due
    thoughts = [n for n in (data.get('thoughts') or [])
                if not (group_only and n.get('scope') == 'private')]
    if idle_mode:
        if thoughts:
            out['recent_thoughts'] = ['%s：%s' % (_ago(t, n.get('at', t)), n['text']) for n in thoughts[-3:]]
        focus_list = [
            f['text'] for f in (data.get('focus') or [])
            if not group_only or _is_group_eligible(f.get('scope'), f.get('chat_id'), chat_id)
        ]
        if focus_list:
            out['focus'] = focus_list
        due_loops = [
            _format_loop(lp, t) for lp in (data.get('open_loops') or [])
            if t >= lp.get('due_at', 0)
            and (not group_only or _is_group_eligible(lp.get('scope'), lp.get('chat_id'), chat_id))
        ]
        if due_loops:
            out['open_loops'] = due_loops[-3:]
        w = data.get('wander') or {}
        if w.get('rabbit_hole'):
            out['wander_clue'] = w['rabbit_hole']
    elif thoughts:
        latest = thoughts[-1]
        if t - latest.get('at', 0) <= 7200:
            out['recent_thought'] = '%s：%s' % (_ago(t, latest.get('at', t)), latest['text'])
    return out


def _ascii_words(text):
    clean = URL_STRIP_RE.sub(' ', str(text or '')).lower()
    return {w for w in ASCII_WORD_RE.findall(clean) if w not in STOP_ASCII}


def _extract_tokens(texts):
    joined = URL_STRIP_RE.sub(' ', ' '.join(str(x or '') for x in texts))
    ascii_toks = _ascii_words(joined)
    cjk_bi = set()
    cjk_tri = set()
    for run in CJK_RUN_RE.findall(joined):
        kept_bi = set()
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if (bg in STOP_BIGRAMS
                    or (bg[0] in STOP_CJK_CHARS and bg[1] in STOP_CJK_CHARS)
                    or bg[0] in STOP_EDGE_CHARS or bg[1] in STOP_EDGE_CHARS):
                continue
            kept_bi.add(bg)
            cjk_bi.add(bg)
        for i in range(len(run) - 2):
            tg = run[i:i + 3]
            if tg in STOP_TRIGRAMS:
                continue
            if tg[0] in STOP_EDGE_CHARS or tg[2] in STOP_EDGE_CHARS:
                continue
            if tg[:2] not in kept_bi or tg[1:] not in kept_bi:
                continue
            cjk_tri.add(tg)
    return ascii_toks, cjk_bi, cjk_tri


def _diary_lines(root, days=14, max_per_file=20, now=None, max_files=None):
    ddir = root / 'inner' / 'diary'
    if not ddir.is_dir() or ddir.is_symlink():
        return []
    t = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(t, CST).date()
    file_cap = days if max_files is None else max_files
    dated = []
    for p in ddir.glob('????-??-??.md'):
        if not p.is_file() or p.is_symlink():
            continue
        fdate = _parse_ymd(p.stem)
        if fdate is None:
            continue
        age = (today - fdate).days
        if 0 <= age < days:
            dated.append((fdate, p))
    dated.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, f in dated[:file_cap]:
        mmdd = f.stem[5:]
        for scope, cid, body in _cached_entries(f, _parse_diary_raw)[-max_per_file:]:
            out.append((mmdd, scope, cid, body))
    return out


def _archive_lines(root, home=None, max_months=2, max_files=2, max_per_file=80, now=None):
    mdir = ((home / 'memory') if home is not None
            else (root.parent.parent / 'memory' if root.parent.name == 'workspace' else None))
    if mdir is None or not mdir.is_dir() or mdir.is_symlink():
        return []
    t = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(t, CST).date()
    today_ym = today.year * 12 + today.month
    dated = []
    for p in mdir.glob('archive-????-??.md'):
        if not p.is_file() or p.is_symlink():
            continue
        ym = _parse_archive_ym(p.stem)
        if ym is None:
            continue
        dist = today_ym - (ym[0] * 12 + ym[1])
        if 0 <= dist <= max_months:
            dated.append((ym, p))
    dated.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, f in dated[:max_files]:
        ym_str = f.stem[8:15]
        for scope, cid, body in _cached_entries(f, _parse_archive_raw)[-max_per_file:]:
            out.append((ym_str, scope, cid, body))
    return out


def recall(root, texts, now=None, limit=2, home=None, group_only=False, chat_id=None):
    """Local mtime-cached associative recall (strict date bounds; group-scoped when group_only=True)."""
    if not texts:
        return []
    ascii_toks, cjk_bi, cjk_tri = _extract_tokens(texts)
    if not ascii_toks and not cjk_bi:
        return []
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    scored = []

    def score_curated(label, body, boost=0):
        ah = len(ascii_toks & _ascii_words(body)) if ascii_toks else 0
        bh = sum(1 for bg in cjk_bi if bg in body)
        th = sum(1 for tg in cjk_tri if tg in body)
        if ah >= 1 or bh >= 1:
            scored.append((ah * 3 + th * 3 + bh * 2 + boost, ('%s %s' % (label, body))[:120]))

    for item in (data.get('lore') or []):
        if isinstance(item, dict) and item.get('text'):
            if group_only and not _is_group_eligible(item.get('scope'), item.get('chat_id'), chat_id):
                continue
            score_curated('[黑话]', item['text'], boost=2)
    for item in (data.get('open_loops') or []):
        if isinstance(item, dict) and item.get('text'):
            if group_only and not _is_group_eligible(item.get('scope'), item.get('chat_id'), chat_id):
                continue
            body_lp = ((item.get('about') + '：') if item.get('about') else '') + item['text']
            score_curated('[记挂]', body_lp, boost=2)
    for who, rec in (data.get('bonds') or {}).items():
        if isinstance(rec, dict) and rec.get('text'):
            if group_only and not _is_group_eligible(rec.get('scope'), rec.get('chat_id'), chat_id):
                continue
            score_curated('[印象·%s]' % who, '%s：%s' % (who, rec['text']), boost=1)
    for item in (data.get('focus') or []):
        if isinstance(item, dict) and item.get('text'):
            if group_only and not _is_group_eligible(item.get('scope'), item.get('chat_id'), chat_id):
                continue
            score_curated('[小琢磨]', item['text'], boost=1)
    for mmdd, scope, cid, line in _diary_lines(root, days=14, now=t):
        if group_only and not _is_group_eligible(scope, cid, chat_id):
            continue
        ah = len(ascii_toks & _ascii_words(line)) if ascii_toks else 0
        bh = sum(1 for bg in cjk_bi if bg in line)
        th = sum(1 for tg in cjk_tri if tg in line)
        # Stricter threshold for free-form diary prose to prevent noisy false positives
        if ah >= 1 or th >= 1 or bh >= 2:
            scored.append((ah * 3 + th * 3 + bh * 1.5, ('[日记 %s] %s' % (mmdd, line))[:120]))
    for ym, scope, cid, line in _archive_lines(root, home=home, now=t):
        if group_only and not _is_group_eligible(scope, cid, chat_id):
            continue
        ah = len(ascii_toks & _ascii_words(line)) if ascii_toks else 0
        bh = sum(1 for bg in cjk_bi if bg in line)
        th = sum(1 for tg in cjk_tri if tg in line)
        if ah >= 1 or th >= 1 or bh >= 2:
            scored.append((ah * 3 + th * 3 + bh * 1.2, ('[归档 %s] %s' % (ym, line))[:120]))

    if not scored:
        return []
    scored.sort(key=lambda x: x[0], reverse=True)
    res = []
    for _, line in scored:
        if line not in res:
            res.append(line)
        if len(res) >= limit:
            break
    return res


def memory_spark(root, now=None, saved_items=None, prob=0.45, rng=None, group_only=False, chat_id=None):
    """Spontaneously surface 1 gentle memory spark on daytime idle (strict date bounds & scope isolation)."""
    r = rng or random.SystemRandom()
    if r.random() >= prob:
        return None
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    pool = []
    for item in (data.get('lore') or []):
        if isinstance(item, dict) and item.get('text'):
            if group_only and not _is_group_eligible(item.get('scope'), item.get('chat_id'), chat_id):
                continue
            pool.append(('[老梗] ' + item['text'])[:120])
    for mmdd, scope, cid, line in _diary_lines(root, days=30, max_per_file=10, now=t):
        if group_only and not _is_group_eligible(scope, cid, chat_id):
            continue
        pool.append(('[旧日记 %s] %s' % (mmdd, line))[:120])
    for s_item in (saved_items or [])[-40:]:
        if not isinstance(s_item, dict):
            continue
        if group_only and not _is_group_eligible(s_item.get('scope'), s_item.get('chat_id'), chat_id):
            continue
        desc = (s_item.get('note') or s_item.get('text') or ' '.join(s_item.get('tags') or [])).strip()
        if desc and s_item.get('id'):
            pool.append(('[旧收藏 %s] %s' % (s_item['id'], desc))[:120])
    if not pool:
        return None
    sp_file = root / '.last_spark'
    last_sp = sp_file.read_text('utf8').strip() if sp_file.is_file() and not sp_file.is_symlink() else ''
    candidates = [x for x in pool if x != last_sp] or pool
    pick = r.choice(candidates)
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        sp_file.write_text(pick, 'utf8')
    except Exception:
        pass
    return pick


def cmd_mood(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    if cfg.get('clear') is True:
        data.pop('mood', None)
        data['on_mind'] = []
        _save(root, data)
        return dict(status='cleared')
    changed = False
    if cfg.get('clear_mood') is True:
        data.pop('mood', None)
        changed = True
    if 'text' in cfg or 'mood' in cfg:
        raw = cfg.get('text') if 'text' in cfg else cfg.get('mood')
        txt = _clean(raw, 160)
        if not txt:
            data.pop('mood', None)
        else:
            try:
                hrs = float(cfg.get('hours', 4))
            except Exception:
                raise Failure('invalid_config') from None
            if not 0.5 <= hrs <= 48:
                raise Failure('invalid_config')
            mrec = dict(text=txt, at=int(t), expires_at=int(t + hrs * 3600))
            if cfg.get('scope') == 'private':
                mrec['scope'] = 'private'
            data['mood'] = mrec
        changed = True
    if 'add_mind' in cfg:
        mt = _clean(cfg['add_mind'], 120)
        if not mt:
            raise Failure('invalid_config')
        try:
            mhrs = float(cfg.get('mind_hours', 48))
        except Exception:
            raise Failure('invalid_config') from None
        if not 1 <= mhrs <= 168:
            raise Failure('invalid_config')
        notes = [n for n in data['on_mind'] if n['text'] != mt]
        nrec = dict(text=mt, at=int(t), expires_at=int(t + mhrs * 3600))
        if cfg.get('scope') == 'private':
            nrec['scope'] = 'private'
        notes.append(nrec)
        data['on_mind'] = notes[-MAX_MIND:]
        changed = True
    if 'done_mind' in cfg:
        q = _clean(cfg['done_mind'], 80).lower()
        if not q:
            raise Failure('invalid_config')
        data['on_mind'] = [n for n in data['on_mind'] if q not in n['text'].lower()]
        changed = True
    if changed:
        _save(root, data)
    return dict(status='ok', **peek(root, now=t))


def cmd_think(root, cfg, now=None):
    """Rolling short-term thought chain (up to 5 thoughts, default 24h fade) + optional next_wait."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    if cfg.get('clear') is True:
        data['thoughts'] = []
        data.pop('next_wait', None)
        _save(root, data)
        return dict(status='cleared', thoughts=[])
    changed = False
    if 'done' in cfg:
        q = _clean(cfg['done'], 80).lower()
        if not q:
            raise Failure('invalid_config')
        data['thoughts'] = [n for n in data['thoughts'] if q not in n['text'].lower()]
        changed = True
    if 'text' in cfg:
        txt = _clean(cfg['text'], 160)
        if not txt:
            raise Failure('invalid_config')
        try:
            hrs = float(cfg.get('hours', 24))
        except Exception:
            raise Failure('invalid_config') from None
        if not 1 <= hrs <= 72:
            raise Failure('invalid_config')
        lst = [n for n in data['thoughts'] if n['text'] != txt]
        trec = dict(text=txt, at=int(t), expires_at=int(t + hrs * 3600))
        if cfg.get('scope') == 'private':
            trec['scope'] = 'private'
        lst.append(trec)
        data['thoughts'] = lst[-MAX_THOUGHTS:]
        changed = True
    if 'next_wait' in cfg:
        if cfg['next_wait'] is None:
            data.pop('next_wait', None)
        else:
            _set_next_wait(data, cfg['next_wait'], t)
        changed = True
    if changed:
        _save(root, data)
    out = dict(
        status='ok',
        thoughts=['%s：%s' % (_ago(t, n.get('at', t)), n['text']) for n in data['thoughts']],
    )
    if isinstance(data.get('next_wait'), dict):
        out['next_wait_minutes'] = data['next_wait']['minutes']
    return out


def cmd_focus(root, cfg, now=None):
    """Multi-day curiosity threads / mini-projects (up to 2, default 14d fade)."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    if cfg.get('clear') is True:
        data['focus'] = []
        _save(root, data)
        return dict(status='cleared', focus=[])
    changed = False
    if 'done' in cfg:
        q = _clean(cfg['done'], 80).lower()
        if not q:
            raise Failure('invalid_config')
        data['focus'] = [n for n in data['focus'] if q not in n['text'].lower()]
        changed = True
    raw_add = cfg.get('add') if 'add' in cfg else cfg.get('text')
    if raw_add is not None:
        txt = _clean(raw_add, 120)
        if not txt:
            raise Failure('invalid_config')
        try:
            days = float(cfg.get('days', 14))
        except Exception:
            raise Failure('invalid_config') from None
        if not 1 <= days <= 60:
            raise Failure('invalid_config')
        scope, cid = _parse_cfg_scope(root, cfg, default_scope='private')
        rec = dict(text=txt, at=int(t), expires_at=int(t + days * 86400), scope=scope)
        if cid is not None:
            rec['chat_id'] = cid
        lst = [n for n in data['focus'] if n['text'] != txt]
        lst.append(rec)
        data['focus'] = lst[-MAX_FOCUS:]
        changed = True
    if changed:
        _save(root, data)
    return dict(status='ok', focus=[n['text'] for n in data['focus']])


def cmd_diary_write(root, cfg, now=None):
    t = time.time() if now is None else now
    text = _clean(cfg.get('text', ''), 600)
    if not text:
        raise Failure('invalid_config')
    scope, cid = _parse_cfg_scope(root, cfg, default_scope='private')
    ddir = root / 'inner' / 'diary'
    ddir.mkdir(parents=True, exist_ok=True, mode=0o700)
    cur = dt.datetime.fromtimestamp(t, CST)
    day = cur.strftime('%Y-%m-%d')
    hm = cur.strftime('%H:%M')
    path = ddir / (day + '.md')
    if scope == 'group':
        tag = ('[群:%d] ' % cid) if cid is not None else '[群] '
        body = tag + text
    elif GROUP_TAG_RE.match(text):
        body = '[私聊] ' + text
    else:
        body = text
    line = '- [%s] %s\n' % (hm, body)
    with path.open('a', encoding='utf8') as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())
    _FILE_CACHE.pop(str(path), None)
    out = dict(status='ok', date=day, file=str(path), scope=scope)
    if cid is not None:
        out['chat_id'] = cid
    return out


def cmd_diary_read(root, cfg, now=None):
    ddir = root / 'inner' / 'diary'
    if not ddir.is_dir() or ddir.is_symlink():
        return dict(status='ok', entries=[])
    day = cfg.get('date', '')
    query = cfg.get('query', '')
    if not isinstance(day, str) or not isinstance(query, str):
        raise Failure('invalid_config')
    try:
        days = max(1, min(int(cfg.get('days', 7)), 30))
    except Exception:
        raise Failure('invalid_config') from None
    files = sorted((p for p in ddir.glob('????-??-??.md') if p.is_file() and not p.is_symlink()), reverse=True)
    if day.strip():
        if not DATE_RE.fullmatch(day.strip()):
            raise Failure('invalid_config')
        files = [f for f in files if f.stem == day.strip()]
    else:
        files = files[:days]
    q = query.strip().lower()
    entries = []
    for f in files:
        lines = [ln.strip() for ln in f.read_text('utf8', errors='replace').splitlines() if ln.strip()]
        if q:
            lines = [ln for ln in lines if q in ln.lower()]
        if lines:
            entries.append(dict(date=f.stem, lines=lines[-12:]))
    return dict(status='ok', entries=entries)


def cmd_date_add(root, cfg, now=None):
    t = time.time() if now is None else now
    title = _clean(cfg.get('title', ''), 80)
    date_s = _clean(cfg.get('date', ''), 16)
    rep = cfg.get('repeat', 'none')
    if not title or not DATE_RE.fullmatch(date_s) or rep not in ('none', 'monthly', 'yearly'):
        raise Failure('invalid_config')
    try:
        y, m, d = (int(x) for x in date_s.split('-'))
        dt.date(y, m, d)
    except ValueError:
        raise Failure('invalid_config') from None
    data = _prune(_load(root), t)
    dates = [x for x in (data.get('dates') or []) if isinstance(x, dict)]
    rec = dict(id='dt-' + secrets.token_hex(4), title=title, date=date_s, repeat=rep)
    dates = [x for x in dates if not (x.get('title') == title and x.get('date') == date_s)]
    dates.append(rec)
    data['dates'] = dates[-30:]
    _save(root, data)
    return dict(status='ok', item=rec)


def cmd_date_list(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    return dict(status='ok', upcoming=_upcoming_dates(data, t), items=data.get('dates') or [])


def cmd_date_del(root, cfg, now=None):
    t = time.time() if now is None else now
    needle = _clean(cfg.get('id') or cfg.get('title', ''), 80).lower()
    if not needle:
        raise Failure('invalid_config')
    data = _prune(_load(root), t)
    before = data.get('dates') or []
    after = [x for x in before if x.get('id', '').lower() != needle and needle not in x.get('title', '').lower()]
    data['dates'] = after
    _save(root, data)
    return dict(status='ok', removed=len(before) - len(after))


def cmd_bond_set(root, cfg, now=None):
    t = time.time() if now is None else now
    who = _clean(cfg.get('who', ''), 24)
    text = _clean(cfg.get('text', ''), 100)
    if not who:
        raise Failure('invalid_config')
    data = _prune(_load(root), t)
    bonds = data.get('bonds') or {}
    if not text:
        bonds.pop(who, None)
    else:
        try:
            hrs = float(cfg.get('hours', 72))
        except Exception:
            raise Failure('invalid_config') from None
        if not 1 <= hrs <= 168:
            raise Failure('invalid_config')
        scope, cid = _parse_cfg_scope(root, cfg, default_scope='group')
        rec = dict(text=text, at=int(t), expires_at=int(t + hrs * 3600), scope=scope)
        if cid is not None:
            rec['chat_id'] = cid
        bonds[who] = rec
        if len(bonds) > MAX_BONDS:
            for old_k in sorted(bonds, key=lambda k: bonds[k].get('at', 0))[:-MAX_BONDS]:
                bonds.pop(old_k, None)
    data['bonds'] = bonds
    _save(root, data)
    return dict(status='ok', bonds={k: v['text'] for k, v in bonds.items()})


def cmd_bond_list(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    return dict(status='ok', bonds={k: v['text'] for k, v in (data.get('bonds') or {}).items()})


def cmd_lore_add(root, cfg, now=None):
    t = time.time() if now is None else now
    text = _clean(cfg.get('text', ''), 120)
    if not text:
        raise Failure('invalid_config')
    data = _prune(_load(root), t)
    lore = [x for x in (data.get('lore') or []) if isinstance(x, dict) and x.get('text')]
    lore = [x for x in lore if x['text'] != text]
    scope, cid = _parse_cfg_scope(root, cfg, default_scope='group')
    rec = dict(id='lr-' + secrets.token_hex(4), text=text, at=int(t), scope=scope)
    if cid is not None:
        rec['chat_id'] = cid
    lore.append(rec)
    data['lore'] = lore[-MAX_LORE:]
    _save(root, data)
    return dict(status='ok', item=rec, count=len(data['lore']))


def cmd_lore_list(root, cfg, now=None):
    t = time.time() if now is None else now
    q = _clean(cfg.get('query', ''), 60).lower()
    data = _prune(_load(root), t)
    items = [x for x in reversed(data.get('lore') or []) if isinstance(x, dict)]
    if q:
        items = [x for x in items if q in x.get('text', '').lower()]
    return dict(status='ok', count=len(items), items=items)


def cmd_lore_del(root, cfg, now=None):
    t = time.time() if now is None else now
    needle = _clean(cfg.get('id') or cfg.get('text', ''), 80).lower()
    if not needle:
        raise Failure('invalid_config')
    data = _prune(_load(root), t)
    before = data.get('lore') or []
    after = [x for x in before if x.get('id', '').lower() != needle and needle not in x.get('text', '').lower()]
    data['lore'] = after
    _save(root, data)
    return dict(status='ok', removed=len(before) - len(after))


def cmd_wander_set(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    w = data.get('wander') if isinstance(data.get('wander'), dict) else {}
    if 'interests' in cfg:
        raw = cfg['interests']
        if not isinstance(raw, list) or len(raw) > MAX_INTERESTS:
            raise Failure('invalid_config')
        cleaned = []
        for x in raw:
            s = _clean(x, 48)
            if s and s not in cleaned:
                cleaned.append(s)
        w['interests'] = cleaned
    if 'add_interest' in cfg:
        s = _clean(cfg['add_interest'], 48)
        if not s:
            raise Failure('invalid_config')
        lst = list(w.get('interests') or [])
        if s not in lst:
            lst.append(s)
        w['interests'] = lst[-MAX_INTERESTS:]
    if 'rabbit_hole' in cfg:
        w['rabbit_hole'] = _clean(cfg['rabbit_hole'], 160)
    data['wander'] = w
    _save(root, data)
    return dict(status='ok', interests=w.get('interests') or [], rabbit_hole=w.get('rabbit_hole', ''))


def cmd_wander_next(root, cfg, now=None):
    """Suggest where to continue browsing X (open rabbit_hole or random fresh interest) + recent seen URLs to skip."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    w = data.get('wander') if isinstance(data.get('wander'), dict) else {}
    interests = list(w.get('interests') or [])
    hole = w.get('rabbit_hole', '')
    seen = list(w.get('seen_urls') or [])
    last_seed = w.get('last_seed', '')
    candidates = [x for x in interests if x != last_seed] or interests
    pick = random.SystemRandom().choice(candidates) if candidates else ''
    return dict(
        status='ok',
        rabbit_hole=hole,
        suggested_seed=pick,
        interests=interests,
        focus=[f['text'] for f in (data.get('focus') or [])],
        seen_count=len(seen),
        recent_seen=seen[-15:],
        last_wander_at=w.get('last_at'),
    )


def cmd_wander_log(root, cfg, now=None):
    """Record newly browsed URLs for dedup and save next rabbit_hole clue for continuity."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    w = data.get('wander') if isinstance(data.get('wander'), dict) else {}
    seen = list(w.get('seen_urls') or [])
    raw_urls = cfg.get('seen_urls') or ([] if not cfg.get('url') else [cfg['url']])
    if not isinstance(raw_urls, list):
        raise Failure('invalid_config')
    added = 0
    for u in raw_urls[:20]:
        if isinstance(u, str) and u.strip():
            clean_u = u.strip()[:300]
            if clean_u not in seen:
                seen.append(clean_u)
                added += 1
    w['seen_urls'] = seen[-MAX_SEEN_URLS:]
    if 'rabbit_hole' in cfg:
        w['rabbit_hole'] = _clean(cfg['rabbit_hole'], 160)
    if 'seed' in cfg:
        w['last_seed'] = _clean(cfg['seed'], 48)
    w['last_at'] = int(t)
    data['wander'] = w
    if 'next_wait' in cfg and cfg['next_wait'] is not None:
        _set_next_wait(data, cfg['next_wait'], t)
    _save(root, data)
    out = dict(status='ok', added_urls=added, seen_count=len(w['seen_urls']), rabbit_hole=w.get('rabbit_hole', ''))
    if isinstance(data.get('next_wait'), dict):
        out['next_wait_minutes'] = data['next_wait']['minutes']
    return out


def cmd_loop_add(root, cfg, now=None):
    """Lightweight open loop (unfinished thing worth following up later, never nagged)."""
    t = time.time() if now is None else now
    text = _clean(cfg.get('text', ''), 140)
    if not text:
        raise Failure('invalid_config')
    about = _clean(cfg.get('about', ''), 24) if cfg.get('about') is not None else ''
    try:
        after_h = float(cfg.get('after_hours', 0))
        days = float(cfg.get('days', 7))
    except Exception:
        raise Failure('invalid_config') from None
    if not 0 <= after_h <= 168 or not 1 <= days <= 30:
        raise Failure('invalid_config')
    scope, cid = _parse_cfg_scope(root, cfg, default_scope='group')
    data = _prune(_load(root), t)
    loops = [x for x in (data.get('open_loops') or []) if x.get('text') != text]
    due_at = int(t + after_h * 3600)
    exp_at = int(max(due_at + 86400, t + days * 86400))
    rec = dict(id='lp-' + secrets.token_hex(4), text=text, at=int(t),
               due_at=due_at, expires_at=exp_at, scope=scope)
    if about:
        rec['about'] = about
    if cid is not None:
        rec['chat_id'] = cid
    loops.append(rec)
    data['open_loops'] = loops[-MAX_LOOPS:]
    _save(root, data)
    return dict(status='ok', item=rec, count=len(data['open_loops']))


def cmd_loop_done(root, cfg, now=None):
    t = time.time() if now is None else now
    needle = _clean(cfg.get('id') or cfg.get('text') or cfg.get('about', ''), 80).lower()
    if not needle:
        raise Failure('invalid_config')
    data = _prune(_load(root), t)
    before = data.get('open_loops') or []
    after = [x for x in before
             if x.get('id', '').lower() != needle
             and needle not in x.get('text', '').lower()
             and needle not in x.get('about', '').lower()]
    data['open_loops'] = after
    _save(root, data)
    return dict(status='ok', removed=len(before) - len(after), count=len(after))


def cmd_loop_list(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    loops = data.get('open_loops') or []
    due = [x for x in loops if t >= x.get('due_at', 0)]
    pending = [x for x in loops if t < x.get('due_at', 0)]
    return dict(status='ok', count=len(loops), due=due, pending=pending)


def cmd_recall(root, cfg, now=None):
    """CLI associative recall (defaults to scope='all' for private chat; pass scope='group' for group-only)."""
    t = time.time() if now is None else now
    texts = []
    if isinstance(cfg.get('texts'), list):
        texts.extend(str(x) for x in cfg['texts'][:10] if isinstance(x, str) and x.strip())
    q = cfg.get('query', '')
    if isinstance(q, str) and q.strip():
        texts.append(q.strip())
    if not texts:
        raise Failure('invalid_config')
    scope = cfg.get('scope', 'all')
    if scope not in ('all', 'group'):
        raise Failure('invalid_config')
    cid = cfg.get('chat_id')
    if cid is not None and (type(cid) is not int or cid == 0):
        raise Failure('invalid_config')
    if scope == 'group' and cid is None:
        cid = _bound_chat_id(root)
    try:
        limit = max(1, min(int(cfg.get('limit', 5)), 10))
    except Exception:
        raise Failure('invalid_config') from None
    items = recall(root, texts, now=t, limit=limit, group_only=(scope == 'group'), chat_id=cid)
    return dict(status='ok', count=len(items), items=items)


def stats(root, now=None):
    """Tiny read-only telemetry summary for group status diagnostics."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    w = data.get('wander') or {}
    ddir = root / 'inner' / 'diary'
    diary_days = sum(1 for p in ddir.glob('????-??-??.md') if p.is_file() and not p.is_symlink()) if ddir.is_dir() else 0
    return dict(
        has_mood=bool(isinstance(data.get('mood'), dict) and data['mood'].get('text')),
        thoughts=len(data.get('thoughts') or []),
        focus=len(data.get('focus') or []),
        open_loops=len(data.get('open_loops') or []),
        on_mind=len(data.get('on_mind') or []),
        bonds=len(data.get('bonds') or {}),
        lore=len(data.get('lore') or []),
        dates=len(data.get('dates') or []),
        diary_days=diary_days,
        wander_interests=len(w.get('interests') or []),
        wander_seen=len(w.get('seen_urls') or []),
    )


def cmd_show(root, cfg, now=None):
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    w = data.get('wander') or {}
    ddir = root / 'inner' / 'diary'
    diary_days = sorted((p.stem for p in ddir.glob('????-??-??.md') if p.is_file()), reverse=True)[:5] if ddir.is_dir() else []
    out = dict(
        status='ok',
        **peek(root, now=t, include_idle=True),
        thoughts=['%s：%s' % (_ago(t, n.get('at', t)), n['text']) for n in (data.get('thoughts') or [])],
        loops=data.get('open_loops') or [],
        bonds={k: v['text'] for k, v in (data.get('bonds') or {}).items()},
        lore=[x['text'] for x in (data.get('lore') or []) if isinstance(x, dict)],
        dates=data.get('dates') or [],
        wander_interests=w.get('interests') or [],
        wander_seen_count=len(w.get('seen_urls') or []),
        recent_diary_days=diary_days,
    )
    if isinstance(data.get('next_wait'), dict):
        out['next_wait_minutes'] = data['next_wait']['minutes']
    return out


COMMANDS = {
    'show': cmd_show,
    'mood': cmd_mood,
    'think': cmd_think,
    'focus': cmd_focus,
    'loop-add': cmd_loop_add,
    'loop-done': cmd_loop_done,
    'loop-list': cmd_loop_list,
    'recall': cmd_recall,
    'diary-write': cmd_diary_write,
    'diary-read': cmd_diary_read,
    'date-add': cmd_date_add,
    'date-list': cmd_date_list,
    'date-del': cmd_date_del,
    'bond-set': cmd_bond_set,
    'bond-list': cmd_bond_list,
    'lore-add': cmd_lore_add,
    'lore-list': cmd_lore_list,
    'lore-del': cmd_lore_del,
    'wander-set': cmd_wander_set,
    'wander-next': cmd_wander_next,
    'wander-log': cmd_wander_log,
}


def run(root, cmd, cfg, now=None):
    fn = COMMANDS.get(cmd)
    if not fn:
        raise Failure('bad_command')
    args = cfg if isinstance(cfg, dict) else {}
    if cmd in ('show', 'diary-read', 'date-list', 'bond-list', 'lore-list', 'loop-list', 'recall', 'wander-next'):
        return fn(root, args, now=now)
    with _inner_lock(root):
        return fn(root, args, now=now)


if __name__ == '__main__':
    os.umask(0o077)
    root = Path.home() / 'workspace' / 'muse-telegram-data'
    try:
        cmd = sys.argv[1]
        data = sys.stdin.buffer.read(65537) if not sys.stdin.isatty() else b''
        if len(data) > 65536:
            raise Failure('input_size')
        cfg = json.loads(data or b'{}')
        res = run(root, cmd, cfg)
    except Failure as exc:
        res = dict(status='error', code=exc.code)
    except Exception:
        res = dict(status='error', code='local_or_input_error')
    sys.stdout.buffer.write((json.dumps(res, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8'))
