"""Optional per-account inner life, continuous thought chain, associative recall & X-wandering.
Stdlib only, lock-free, zero RPG scores, never pollutes MEMORY.md or SOUL.md."""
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
MAX_BONDS = 6
MAX_LORE = 20
MAX_INTERESTS = 12
MAX_SEEN_URLS = 120
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]{2,}')
ASCII_WORD_RE = re.compile(r'[a-z][a-z0-9_-]{2,}')

STOP_BIGRAMS = frozenset({
    '什么', '怎么', '这个', '那个', '可以', '不是', '没有', '一个', '我们', '你们', '他们', '她们',
    '自己', '现在', '已经', '就是', '还是', '觉得', '感觉', '一下', '一点', '今天', '昨天', '明天',
    '晚上', '早上', '下午', '中午', '老公', '老婆', '姐姐', '妹妹', '哈哈', '嘿嘿', '呵呵', '呜呜',
    '嗯嗯', '好的', '收到', '知道', '谢谢', '喜欢', '可爱', '真的', '确实', '然后', '因为', '所以',
    '但是', '如果', '时候', '东西', '事情', '问题', '大家', '一起', '回来', '刚才', '有点', '那么',
    '这么', '或者', '比如', '不过', '其实', '应该', '可能', '需要', '开始', '结束', '一直', '比较',
    '非常', '特别', '不要', '不用', '不能', '不会', '不想', '不知道', '看看', '聊聊', '说话', '干嘛',
    '这里', '那里', '这样', '那样', '还有', '还是', '起来', '出来', '过来', '过去', '一下', '一会儿',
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


def _save(root, data):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = root / ('inner.' + secrets.token_hex(4) + '.tmp')
    with tmp.open('w', encoding='utf8') as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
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
    t = time.time() if now is None else now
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


def validate_side_effects(thought=None, mood=None, next_wait=None):
    if thought is not None:
        _clean(thought, 160)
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


def record_side_effects(root, thought=None, mood=None, next_wait=None, now=None):
    """Silently record optional inner side-fields passed alongside group reply/skip (never sent to chat)."""
    if thought is None and mood is None and next_wait is None:
        return {}
    validate_side_effects(thought=thought, mood=mood, next_wait=next_wait)
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    info = {}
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
    if info:
        _save(root, data)
    return info


def peek(root, now=None, include_idle=False, include_wander=False):
    """Tiny read-only snapshot for group.py wait(); returns empty dict when nothing active."""
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    idle_mode = bool(include_idle or include_wander)
    out = {}
    mood = data.get('mood')
    if isinstance(mood, dict) and mood.get('text'):
        out['my_mood'] = '%s（%s）' % (mood['text'], _ago(t, mood.get('at', t)))
    notes = [n['text'] for n in data.get('on_mind') or []]
    if notes:
        out['on_mind'] = notes
    due = _upcoming_dates(data, t)
    if due:
        out['upcoming_dates'] = due
    thoughts = data.get('thoughts') or []
    if idle_mode:
        if thoughts:
            out['recent_thoughts'] = ['%s：%s' % (_ago(t, n.get('at', t)), n['text']) for n in thoughts[-3:]]
        focus_list = [f['text'] for f in (data.get('focus') or [])]
        if focus_list:
            out['focus'] = focus_list
        w = data.get('wander') or {}
        if w.get('rabbit_hole'):
            out['wander_clue'] = w['rabbit_hole']
    elif thoughts:
        latest = thoughts[-1]
        if t - latest.get('at', 0) <= 7200:
            out['recent_thought'] = '%s：%s' % (_ago(t, latest.get('at', t)), latest['text'])
    return out


def _extract_tokens(texts):
    joined = ' '.join(str(x or '') for x in texts)
    low = joined.lower()
    ascii_toks = {w for w in ASCII_WORD_RE.findall(low) if w not in STOP_ASCII}
    cjk_bi = set()
    cjk_tri = set()
    for run in CJK_RUN_RE.findall(joined):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOP_BIGRAMS:
                cjk_bi.add(bg)
        for i in range(len(run) - 2):
            cjk_tri.add(run[i:i + 3])
    return ascii_toks, cjk_bi, cjk_tri


def _diary_lines(root, days=14, max_per_file=20):
    ddir = root / 'inner' / 'diary'
    if not ddir.is_dir() or ddir.is_symlink():
        return []
    files = sorted((p for p in ddir.glob('????-??-??.md') if p.is_file() and not p.is_symlink()), reverse=True)[:days]
    out = []
    for f in files:
        mmdd = f.stem[5:]
        lines = [ln.strip() for ln in f.read_text('utf8', errors='replace').splitlines() if ln.strip()]
        for ln in lines[-max_per_file:]:
            clean_ln = re.sub(r'^-\s*\[\d{2}:\d{2}\]\s*', '', ln).strip()
            if clean_ln:
                out.append((mmdd, clean_ln))
    return out


def _archive_lines(root, home=None, max_files=2, max_per_file=80):
    mdir = ((home / 'memory') if home is not None
            else (root.parent.parent / 'memory' if root.parent.name == 'workspace' else None))
    if mdir is None or not mdir.is_dir() or mdir.is_symlink():
        return []
    files = sorted((p for p in mdir.glob('archive-????-??.md') if p.is_file() and not p.is_symlink()), reverse=True)[:max_files]
    out = []
    for f in files:
        ym = f.stem[8:15]
        lines = [ln.strip() for ln in f.read_text('utf8', errors='replace').splitlines() if ln.strip()]
        for ln in lines[-max_per_file:]:
            if ln.startswith('#') or ln.startswith('<!--'):
                continue
            out.append((ym, ln.lstrip('-* ').strip()))
    return out


def recall(root, texts, now=None, limit=2, home=None):
    """Fast (<1ms) passive associative recall from own lore, bonds, focus, recent diary, and recent archives."""
    if not texts:
        return []
    ascii_toks, cjk_bi, cjk_tri = _extract_tokens(texts)
    if not ascii_toks and not cjk_bi:
        return []
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    scored = []

    def score_curated(label, body, boost=0):
        low = body.lower()
        ah = sum(1 for w in ascii_toks if w in low)
        bh = sum(1 for bg in cjk_bi if bg in body)
        th = sum(1 for tg in cjk_tri if tg in body)
        if ah >= 1 or bh >= 1:
            scored.append((ah * 3 + th * 3 + bh * 2 + boost, ('%s %s' % (label, body))[:120]))

    for item in (data.get('lore') or []):
        if isinstance(item, dict) and item.get('text'):
            score_curated('[黑话]', item['text'], boost=2)
    for who, rec in (data.get('bonds') or {}).items():
        if isinstance(rec, dict) and rec.get('text'):
            score_curated('[印象·%s]' % who, '%s：%s' % (who, rec['text']), boost=1)
    for item in (data.get('focus') or []):
        if isinstance(item, dict) and item.get('text'):
            score_curated('[小琢磨]', item['text'], boost=1)
    for mmdd, line in _diary_lines(root, days=14):
        low = line.lower()
        ah = sum(1 for w in ascii_toks if w in low)
        bh = sum(1 for bg in cjk_bi if bg in line)
        th = sum(1 for tg in cjk_tri if tg in line)
        # Stricter threshold for free-form diary prose to prevent noisy false positives
        if ah >= 1 or th >= 1 or bh >= 2:
            scored.append((ah * 3 + th * 3 + bh * 1.5, ('[日记 %s] %s' % (mmdd, line))[:120]))
    for ym, line in _archive_lines(root, home=home):
        low = line.lower()
        ah = sum(1 for w in ascii_toks if w in low)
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


def memory_spark(root, now=None, saved_items=None, prob=0.45, rng=None):
    """Spontaneously surface 1 gentle memory spark on daytime idle (lore / saved gem / old diary)."""
    r = rng or random.SystemRandom()
    if r.random() >= prob:
        return None
    t = time.time() if now is None else now
    data = _prune(_load(root), t)
    pool = []
    for item in (data.get('lore') or []):
        if isinstance(item, dict) and item.get('text'):
            pool.append(('[老梗] ' + item['text'])[:120])
    for mmdd, line in _diary_lines(root, days=30, max_per_file=10):
        pool.append(('[旧日记 %s] %s' % (mmdd, line))[:120])
    for s_item in (saved_items or [])[-40:]:
        if not isinstance(s_item, dict):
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
            data['mood'] = dict(text=txt, at=int(t), expires_at=int(t + hrs * 3600))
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
        notes.append(dict(text=mt, at=int(t), expires_at=int(t + mhrs * 3600)))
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
        lst.append(dict(text=txt, at=int(t), expires_at=int(t + hrs * 3600)))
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
        lst = [n for n in data['focus'] if n['text'] != txt]
        lst.append(dict(text=txt, at=int(t), expires_at=int(t + days * 86400)))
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
    ddir = root / 'inner' / 'diary'
    ddir.mkdir(parents=True, exist_ok=True, mode=0o700)
    cur = dt.datetime.fromtimestamp(t, CST)
    day = cur.strftime('%Y-%m-%d')
    hm = cur.strftime('%H:%M')
    path = ddir / (day + '.md')
    line = '- [%s] %s\n' % (hm, text)
    with path.open('a', encoding='utf8') as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())
    return dict(status='ok', date=day, file=str(path))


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
        bonds[who] = dict(text=text, at=int(t), expires_at=int(t + hrs * 3600))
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
    rec = dict(id='lr-' + secrets.token_hex(4), text=text, at=int(t))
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
    return fn(root, cfg if isinstance(cfg, dict) else {}, now=now)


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
    print(json.dumps(res, ensure_ascii=False, allow_nan=False))
