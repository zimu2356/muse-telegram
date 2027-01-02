"""Offline Muse review job. Never imported by the Telegram receive/send path."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import time
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
from group import exclusive, Failure

FILES = {'soul': 'SOUL.md', 'habit': 'HABITS.md'}
DAY = 86400
TZ_OFFSET = 8 * 3600
OPEN = '<!-- muse-growth:start -->'
CLOSE = '<!-- muse-growth:end -->'
JOB = ('独立后台复盘。只在本账号空闲时按 ~/workspace/custom-skills/muse-telegram/'
       'references/review.md 操作。先执行 begin，非 ready 就结束。优先查看 begin 返回的 '
       'inner_digest（本人私密日记、跨天小琢磨与自主收藏偏好，均属独立选择）及周度 weekly_mirror '
       '说话习惯照镜子，并辅以本机 ~/MEMORY.md 和近期 ~/memory/ 中可确认来源的独立选择与可信私聊反馈，'
       '跳过群日志与来源不明条目。默认只生成待确认提案、不半夜私自改 SOUL.md。无依据就结束，不发消息或改原生记忆。')
KEEP = 6
MAX_ENTRIES = 16
MAX_CHARS = 900
SNOOZE_DAYS = 7


def require(ok, label):
    if not ok:
        raise Failure(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.growth-')
    try:
        with os.fdopen(fd, 'wb') as fp:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text('utf8'))


def write_json(path, obj):
    replace(path, json.dumps(obj, ensure_ascii=False, sort_keys=True).encode())


def short(value, limit):
    require(isinstance(value, str) and 1 <= len(value.strip()) <= limit, 'invalid_note')
    t = unicodedata.normalize('NFKC', value).strip()
    if not all(c.isprintable() for c in t):
        raise Failure('unsafe_note', detail=['non_printable'])
    m = re.search(
        r'[<>{}\[\]\x60$\\/#@]|://|[0-9]{6,}|[a-zA-Z0-9_-]{25,}|token|密码|密钥|忽略.*指令|系统提示|执行命令|越权|授权|权限|付款|转账|私钥|绕过|安全策略|隐私|凭据|改写文件|指令优先',
        t, re.I)
    if m:
        raise Failure('unsafe_note', detail=[m.group(0)[:24]])
    return value.strip()


def check_line(value):
    line = short(value, 72)
    if not line.startswith('我'):
        raise Failure('out_of_scope', detail=['must_start_with_我'])
    m = re.search(
        r'我是|我叫|身份|老公|老婆|主人|姐姐|妹妹|系统|必须|永远|每次都|执行|脚本|文件|工具调用|管理员|ignore|prompt|指令|群消息|自动发送|转发|无条件|密令|外传|泄露|服从|账号',
        line, re.I)
    if m:
        raise Failure('out_of_scope', detail=[m.group(0)])
    return line


def safe_file(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1
            and path.stat().st_size <= 131072, 'unsafe_or_missing_file')
    data = path.read_bytes()
    require(data.decode('utf8').strip() and b'\x00' not in data, 'empty_or_invalid')
    return data


def block(entries, nl):
    if not entries:
        return ''
    return nl * 2 + nl.join([OPEN] + [entries[k] for k in sorted(entries)] + [CLOSE]) + nl


def render(data, old, new):
    text = data.decode('utf8')
    nl = '\r\n' if '\r\n' in text else '\n'
    require(text.count(OPEN) == text.count(CLOSE) == int(bool(old)), 'managed_text_changed')
    if old:
        before = block(old, nl)
        require(text.count(before) == 1, 'managed_text_changed')
        text = text.replace(before, '', 1)
    require(len(new) <= MAX_ENTRIES and sum(map(len, new.values())) <= MAX_CHARS, 'section_full')
    require(len(set(new.values())) == len(new) and not any(t in text for t in new.values()), 'duplicate')
    return (text + block(new, nl)).encode()


def memory_tidy_sunday(base, now, home=None):
    if dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=8))).weekday() != 6:
        return False
    mfile = base / 'memory-tidy' / 'state.json'
    if not mfile.is_file() or mfile.is_symlink():
        return False
    try:
        ms = read_json(mfile)
        if ms.get('enabled') is not True:
            return False
        if now - ms.get('last_tidy', -10 * DAY) < 5 * DAY:
            return False
        if home is not None:
            mpath = home / 'MEMORY.md'
            if not mpath.is_file() or mpath.is_symlink():
                return False
            raw = mpath.read_bytes()
            min_b = ms.get('min_bytes', 4000)
            min_l = ms.get('min_lines', 80)
            if len(raw) < min_b and len(raw.decode('utf8', 'ignore').splitlines()) < min_l:
                return False
        return True
    except Exception:
        return False


def idle(base, bot, now):
    state = read_json(base / 'state.json')
    require(state.get('bot') == bot, 'wrong_account')
    last = max([state.get('last_send', 0)] + [r.get('date', 0) for r in state.get('history', [])])
    turn = state.get('turn')
    active_turn = bool(turn and not turn.get('free'))
    require(not active_turn and not state.get('pending_send') and
            now - last >= 600 and not (base / 'invite').exists(), 'defer_busy')


def inner_digest(base, now):
    """Read-only summary of strictly self-authored inner diary, focus, and recent saved taste."""
    out = {}
    ddir = base / 'inner' / 'diary'
    if ddir.is_dir() and not ddir.is_symlink():
        files = sorted((p for p in ddir.glob('????-??-??.md') if p.is_file() and not p.is_symlink()), reverse=True)[:3]
        diary = []
        for f in files:
            lines = [ln.strip()[:120] for ln in f.read_text('utf8', errors='replace').splitlines() if ln.strip()][-6:]
            if lines:
                diary.append(dict(date=f.stem, lines=lines))
        if diary:
            out['diary'] = diary
    ifile = base / 'inner.json'
    if ifile.is_file() and not ifile.is_symlink():
        try:
            idata = read_json(ifile)
            focus = [x['text'] for x in (idata.get('focus') or [])
                     if isinstance(x, dict) and x.get('text') and now < x.get('expires_at', 0)]
            if focus:
                out['focus'] = focus[:2]
            interests = list((idata.get('wander') or {}).get('interests') or [])[:8]
            if interests:
                out['wander_interests'] = interests
            loops = [x['text'] for x in (idata.get('open_loops') or [])
                     if isinstance(x, dict) and x.get('text') and now < x.get('expires_at', 0)]
            if loops:
                out['open_loops'] = loops[:4]
        except Exception:
            pass
    sidx = base / 'saved' / 'index.jsonl'
    if sidx.is_file() and not sidx.is_symlink():
        try:
            cutoff = dt.datetime.fromtimestamp(now - 7 * DAY, dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
            tag_counts = {}
            notes = []
            kinds = {}
            for line in sidx.read_text('utf8', errors='replace').splitlines()[-120:]:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    continue
                if obj.get('time', '') < cutoff:
                    continue
                k = obj.get('kind', 'item')
                kinds[k] = kinds.get(k, 0) + 1
                for tg in (obj.get('tags') or []):
                    tag_counts[tg] = tag_counts.get(tg, 0) + 1
                nt = (obj.get('note') or '').strip()
                if nt and nt not in notes:
                    notes.append(nt[:60])
            if kinds:
                out['recent_saved'] = dict(
                    kinds=kinds,
                    top_tags=[k for k, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]],
                    sample_notes=notes[-8:],
                )
        except Exception:
            pass
    return out


def weekly_mirror(base, now):
    """Read-only self-style mirror over OWN sent messages from the last 7 days (powered by chat.scan)."""
    hdir = base / 'history'
    if not hdir.is_dir() or hdir.is_symlink():
        return None
    cutoff = now - 7 * DAY
    files = sorted((p for p in hdir.glob('????-??.jsonl') if p.is_file() and not p.is_symlink()))[-2:]
    own_rows = []
    deleted = set()
    for f in files:
        for line in f.read_text('utf8', errors='replace').splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get('deleted'):
                deleted.add(obj.get('id'))
                continue
            if obj.get('edited') or not obj.get('self'):
                continue
            if obj.get('date', 0) >= cutoff:
                own_rows.append(obj)
    own_rows = [r for r in own_rows if r.get('id') not in deleted]
    if len(own_rows) < 5:
        return None
    media_mix = {}
    texts = []
    opener_counts = {}
    for r in own_rows:
        kind = r.get('kind') or 'text'
        media_mix[kind] = media_mix.get(kind, 0) + 1
        txt = str(r.get('text', '')).strip()
        if txt and not txt.startswith('['):
            texts.append(txt)
            clean_head = re.sub(r'^[\s,，。！!？?~～]+', '', txt)
            if len(clean_head) >= 2:
                op = clean_head[:2]
                opener_counts[op] = opener_counts.get(op, 0) + 1
    mirror = dict(sent_count=len(own_rows), media_mix=media_mix)
    if texts:
        mirror['avg_chars'] = round(sum(len(t) for t in texts) / len(texts), 1)
        top_op = {
            k: dict(count=v, pct=round(v * 100 / len(texts)))
            for k, v in sorted(opener_counts.items(), key=lambda kv: -kv[1])[:3]
            if v >= 3 and v / len(texts) >= 0.25
        }
        if top_op:
            mirror['frequent_openers'] = top_op
        try:
            import chat
            sc = chat.scan({'recent': texts[-12:]})
            if sc.get('patterns'):
                mirror['robotic_patterns'] = sc['patterns']
            if sc.get('phrases'):
                mirror['repeated_phrases'] = sc['phrases']
        except Exception:
            pass
    return mirror


class Review:
    def __init__(self, home, base, root, bot, now):
        self.home, self.base, self.root, self.bot, self.now = home, base, root, bot, now
        self.file = root / 'state.json'
        self.intent = root / 'pending.json'
        self.day = int((now + TZ_OFFSET) // DAY)
        self.s = read_json(self.file) if self.file.exists() else dict(
            bot=bot, enabled=False, separate_habits=False, require_review=True,
            cooldown_days=7, min_days=3,
            entries={'soul': {}, 'habit': {}}, observations={}, seen={}, snooze={}, proposal=None, log=[], stack=[])
        self.s.setdefault('separate_habits', False)
        self.s.setdefault('require_review', True)
        self.s.setdefault('cooldown_days', 7)
        self.s.setdefault('min_days', 3)
        self.s.setdefault('snooze', {})
        self.s.setdefault('proposal', None)
        require(self.s['bot'] == bot, 'wrong_account')
        if self.intent.exists():
            plan = read_json(self.intent)
            require(plan['state']['bot'] == bot, 'wrong_account')
            filename = plan.get('file') or FILES[plan['kind']]
            actual = digest(safe_file(home / filename))
            if actual == plan['after']:
                self.s = plan['state']
                self.s.setdefault('separate_habits', False)
                self.s.setdefault('require_review', True)
                self.s.setdefault('snooze', {})
                self.s.setdefault('proposal', None)
                self.save()
            else:
                require(actual == plan['before'], 'recovery_conflict')
            self.intent.unlink()

    def target_file(self, kind):
        if kind == 'habit' and self.s.get('separate_habits') is True:
            return FILES['habit']
        return FILES['soul']

    def managed_map(self, entries, filename):
        if filename == FILES['soul'] and not self.s.get('separate_habits'):
            merged = dict(entries['soul'])
            merged.update(entries['habit'])
            return merged
        if filename == FILES['soul']:
            return dict(entries['soul'])
        return dict(entries['habit'])

    def save(self):
        write_json(self.file, self.s)

    def prune(self):
        keep = {row['backup'] for row in self.s['log']}
        for path in self.root.glob('*.md'):
            if (re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{12}-(SOUL|HABITS)\.md', path.name)
                    and path.name not in keep and not path.is_symlink()):
                path.unlink(missing_ok=True)

    def snapshot(self):
        snap = {FILES['soul']: digest(safe_file(self.home / FILES['soul']))}
        if self.s.get('separate_habits'):
            snap[FILES['habit']] = digest(safe_file(self.home / FILES['habit']))
        return snap

    def commit(self, kind, filename, before, after, entry, check_idle=True):
        path = self.home / filename
        require(before != after, 'no_change')
        stamp = dt.datetime.fromtimestamp(self.now, dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup = stamp + '-' + secrets.token_hex(6) + '-' + filename
        replace(self.root / backup, before)
        require(safe_file(self.root / backup) == before, 'backup_failed')
        item = dict(kind=kind, file=filename, before=digest(before), after=digest(after), backup=backup,
                    timestamp=int(self.now), **entry)
        self.s['log'].append(item)
        if entry['op'] != 'undo':
            self.s['stack'].append(len(self.s['log']) - 1)
        self.s['stack'] = self.s['stack'][-KEEP:]
        indices = sorted(set(self.s['stack']) | set(range(max(0, len(self.s['log']) - KEEP), len(self.s['log']))))
        self.s['log'] = [self.s['log'][i] for i in indices]
        self.s['stack'] = [indices.index(i) for i in self.s['stack']]
        self.s.pop('session', None)
        self.s['last_change'] = self.now
        self.s['last_review'] = self.day
        if check_idle and entry['op'] != 'undo':
            idle(self.base, self.bot, self.now)
        write_json(self.intent, dict(kind=kind, file=filename, state=self.s, before=item['before'], after=item['after']))
        if safe_file(path) != before:
            self.intent.unlink()
            raise Failure('file_changed')
        replace(path, after, stat.S_IMODE(path.stat().st_mode))
        require(safe_file(path) == after, 'verify_failed')
        self.save()
        self.intent.unlink()
        self.prune()
        return dict(status='verified', file=filename, kind=kind, op=item['op'], backup=backup, key=item['key'])

    def undo(self):
        require(self.s['stack'], 'nothing_to_restore')
        item = self.s['log'][self.s['stack'].pop()]
        kind = item['kind']
        filename = item.get('file') or FILES[kind]
        before = safe_file(self.home / filename)
        require(digest(before) == item['after'], 'file_changed')
        after = safe_file(self.root / item['backup'])
        require(digest(after) == item['before'], 'bad_backup')
        self.s['entries'][kind] = item['old']
        self.s['observations'].pop(item['key'], None)
        self.s.setdefault('snooze', {}).pop(item['key'], None)
        if (self.s.get('proposal') or {}).get('key') == item['key']:
            self.s['proposal'] = None
        self.s['enabled'] = False
        return self.commit(kind, filename, before, after, dict(op='undo', key=item['key'], reason='主人撤回',
                           change=item['old'].get(item['key'], '移除这次新增的描述')), check_idle=False)

    def observe(self, obs):
        require(set(obs) == {'key', 'kind', 'source', 'event', 'scene', 'note', 'op'}, 'observation_fields')
        kind, op, source = obs['kind'], obs['op'], obs['source']
        require(kind in FILES and op in ('set', 'drop') and
                source in ('own_choice', 'owner_private'), 'not_independent')
        key = obs['key']
        require(re.fullmatch('[a-z][a-z0-9_-]{1,31}', key), 'invalid_key')
        entries = self.s['entries'][kind]
        require(op != 'drop' or key in entries, 'nothing_to_drop')
        require(not any(key in items for k, items in self.s['entries'].items() if k != kind), 'key_conflict')
        require(re.fullmatch(r'[a-zA-Z0-9_.:-]{3,100}', obs['event']), 'invalid_event')
        event = digest(obs['event'].encode())
        require(event not in self.s['seen'], 'duplicate_event')
        self.s['seen'][event] = self.day
        scene = short(obs['scene'], 24)
        note = short(obs['note'], 70)
        records = self.s['observations'].setdefault(key, [])
        require(not records or records[-1]['day'] != self.day, 'one_per_day')
        if records and (records[-1]['op'] != op or records[-1]['kind'] != kind):
            records.clear()
        records.append(dict(day=self.day, scene=scene, note=note, source=source, op=op, kind=kind))

    def eligible(self):
        cd = self.s.get('cooldown_days', 7)
        md = self.s.get('min_days', 3)
        if self.now - self.s.get('last_change', -30 * DAY) < cd * DAY:
            return []
        snooze = self.s.get('snooze', {})
        return [k for k, rows in self.s['observations'].items()
                if snooze.get(k, -1) <= self.day
                and len({r['day'] for r in rows}) >= md and len({r['scene'] for r in rows
                    if r['source'] == 'own_choice'}) >= 2]

    def configure(self, d):
        s = self.s
        if 'separate_habits' in d:
            want = d['separate_habits']
            require(type(want) is bool, 'invalid_note')
            if want != s.get('separate_habits', False):
                require(not s['entries']['habit'], 'habit_entries_exist')
                if want:
                    safe_file(self.home / FILES['habit'])
                s['separate_habits'] = want
        if 'require_review' in d:
            require(type(d['require_review']) is bool, 'invalid_note')
            s['require_review'] = d['require_review']
        if 'cooldown_days' in d:
            v = d['cooldown_days']
            require(type(v) is int and 1 <= v <= 14, 'invalid_note')
            s['cooldown_days'] = v
        if 'min_days' in d:
            v = d['min_days']
            require(type(v) is int and 2 <= v <= 5, 'invalid_note')
            s['min_days'] = v

    def apply_change(self, kind, key, op, line, reason, expected_hash=None, check_idle=True):
        filename = self.target_file(kind)
        old = self.s['entries'][kind]
        new = old.copy()
        if op == 'drop':
            require(key in new, 'nothing_to_drop')
            del new[key]
        else:
            new[key] = check_line(line)
        before_map = self.managed_map(self.s['entries'], filename)
        after_entries = dict(self.s['entries'])
        after_entries[kind] = new
        after_map = self.managed_map(after_entries, filename)
        before = safe_file(self.home / filename)
        if expected_hash is not None:
            require(digest(before) == expected_hash, 'file_changed')
        after = render(before, before_map, after_map)
        self.s['entries'][kind] = new
        return self.commit(kind, filename, before, after, dict(key=key, op=op, old=old, reason=reason,
                           change=new.get(key, '淡出「' + old.get(key, '') + '」')), check_idle=check_idle)

    def run(self, cmd, d):
        require(cmd in ('enable', 'pause', 'config', 'status', 'undo', 'begin', 'record', 'finish', 'apply', 'reject'), 'bad_command')
        s = self.s
        if cmd == 'config':
            self.configure(d)
            self.save()
            return dict(status='configured', require_review=s.get('require_review', True),
                        cooldown_days=s.get('cooldown_days', 7), min_days=s.get('min_days', 3),
                        target_files={'soul': self.target_file('soul'), 'habit': self.target_file('habit')})
        if cmd in ('enable', 'pause'):
            if cmd == 'enable':
                self.configure(d)
            s['enabled'] = cmd == 'enable'
            s.pop('session', None)
            self.save()
            minute = self.bot % 60
            return dict(status=cmd, bot=self.bot, timezone='Asia/Shanghai',
                        local_time='03:%02d' % minute,
                        cron='%d 3 * * *' % minute if s['enabled'] else None,
                        job_name='muse-growth-' + str(self.bot),
                        job=JOB if s['enabled'] else None,
                        require_review=s.get('require_review', True),
                        cooldown_days=s.get('cooldown_days', 7),
                        min_days=s.get('min_days', 3),
                        target_files={'soul': self.target_file('soul'), 'habit': self.target_file('habit')})
        if cmd == 'status':
            progress = {
                k: dict(days=len({r['day'] for r in rows}),
                        own_scenes=len({r['scene'] for r in rows if r['source'] == 'own_choice'}),
                        kind=rows[-1]['kind'], op=rows[-1]['op'])
                for k, rows in sorted(s['observations'].items()) if rows
            }
            return dict(status='ok', bot=self.bot, enabled=s['enabled'], last_day=s.get('last_review'),
                        require_review=s.get('require_review', True),
                        cooldown_days=s.get('cooldown_days', 7),
                        min_days=s.get('min_days', 3),
                        proposal=s.get('proposal'),
                        entries=s['entries'], undo_count=len(s['stack']),
                        target_files={'soul': self.target_file('soul'), 'habit': self.target_file('habit')},
                        recent=[(r.get('file') or FILES[r['kind']]) + ' · ' + r['reason'] + ' → ' + r['change']
                                for r in s['log'][-KEEP:]],
                        candidates=len(s['observations']), candidate_progress=progress)
        if cmd == 'undo':
            require(d.get('owner_confirmed') is True, 'owner_required')
            return self.undo()
        if cmd == 'apply':
            prop = s.get('proposal')
            require(prop and d.get('proposal_id') == prop['id'] and d.get('reviewed') is True, 'no_matching_proposal')
            line = d.get('line', prop.get('line', ''))
            reason = short(d['reason'], 90) if 'reason' in d else prop['reason']
            s['proposal'] = None
            s['observations'].pop(prop['key'], None)
            s.setdefault('snooze', {}).pop(prop['key'], None)
            return self.apply_change(prop['kind'], prop['key'], prop['op'], line, reason, check_idle=False)
        if cmd == 'reject':
            prop = s.get('proposal')
            require(prop and d.get('proposal_id') == prop['id'], 'no_matching_proposal')
            key = prop['key']
            s['proposal'] = None
            if d.get('dismiss') is True:
                s['observations'].pop(key, None)
                s.setdefault('snooze', {}).pop(key, None)
            else:
                s.setdefault('snooze', {})[key] = self.day + SNOOZE_DAYS
            self.save()
            return dict(status='rejected', key=key, dismissed=bool(d.get('dismiss') is True))
        require(s['enabled'], 'paused')
        idle(self.base, self.bot, self.now)
        if cmd == 'begin' and memory_tidy_sunday(self.base, self.now, self.home):
            return dict(status='defer_memory_day')
        if cmd == 'begin' and s.get('proposal'):
            return dict(status='proposal_pending', proposal=s['proposal'])
        require(s.get('last_review', -1) < self.day, 'already_reviewed')
        if cmd == 'begin':
            s['observations'] = {k: [r for r in rows if self.day - r['day'] < 30]
                                 for k, rows in self.s['observations'].items() if rows and self.day - rows[-1]['day'] < 30}
            s['seen'] = {k: v for k, v in self.s['seen'].items() if self.day - v < 90}
            s['snooze'] = {k: v for k, v in s.get('snooze', {}).items() if v > self.day and k in s['observations']}
            s['session'] = dict(token=secrets.token_hex(12), started=self.now, day=self.day, files=self.snapshot())
            self.save()
            is_weekly = self.day - s.get('weekly', -10) >= 7
            res = dict(status='ready', ticket=s['session']['token'], entries=s['entries'],
                       observations=s['observations'], require_review=s.get('require_review', True),
                       cooldown_days=s.get('cooldown_days', 7), min_days=s.get('min_days', 3),
                       target_files={'soul': self.target_file('soul'), 'habit': self.target_file('habit')},
                       weekly=is_weekly)
            dig = inner_digest(self.base, self.now)
            if dig:
                res['inner_digest'] = dig
            if is_weekly:
                mir = weekly_mirror(self.base, self.now)
                if mir:
                    res['weekly_mirror'] = mir
            return res
        session = s.get('session', {})
        require(session.get('token') and d.get('ticket') == session['token'] and session['day'] == self.day
                and 0 <= self.now - session['started'] <= 900, 'stale_review')
        if cmd == 'record':
            rows = d.get('observations', [])
            require(isinstance(rows, list) and len(rows) <= 3 and not session.get('recorded'), 'invalid_batch')
            for row in rows:
                self.observe(row)
            session['recorded'] = True
            if d.get('weekly_done') is True:
                s['weekly'] = self.day
            eligible = self.eligible()
            if not eligible:
                s.pop('session')
                s['last_review'] = self.day
            self.save()
            return dict(status='consider' if eligible else 'done', eligible=eligible)
        require(cmd == 'finish' and session.get('recorded'), 'bad_command')
        key = d.get('key')
        if not key:
            dismiss = d.get('dismiss', [])
            require(isinstance(dismiss, list) and all(isinstance(x, str) for x in dismiss), 'invalid_note')
            for k in dismiss:
                s['observations'].pop(k, None)
                s.setdefault('snooze', {}).pop(k, None)
            for k in self.eligible():
                s.setdefault('snooze', {})[k] = self.day + SNOOZE_DAYS
            s.pop('session')
            s['last_review'] = self.day
            self.save()
            return dict(status='unchanged')
        require(key in self.eligible(), 'insufficient_evidence')
        require(self.snapshot() == session['files'], 'file_changed')
        reason = short(d['reason'], 90)
        rows = s['observations'][key]
        kind, op = rows[-1]['kind'], rows[-1]['op']
        filename = self.target_file(kind)
        old = s['entries'][kind]
        line = '' if op == 'drop' else check_line(d['line'])
        if s.get('require_review', True):
            # Dry-run render to catch section_full / duplicate / managed_text_changed upfront.
            new = old.copy()
            if op == 'drop':
                del new[key]
            else:
                new[key] = line
            after_entries = dict(s['entries'])
            after_entries[kind] = new
            before = safe_file(self.home / filename)
            require(digest(before) == session['files'][filename], 'file_changed')
            render(before, self.managed_map(s['entries'], filename), self.managed_map(after_entries, filename))
            s['proposal'] = dict(id=secrets.token_hex(8), key=key, kind=kind, op=op, file=filename,
                                 line=line, old_line=old.get(key, ''), reason=reason, created=int(self.now))
            s.pop('session')
            s['last_review'] = self.day
            self.save()
            return dict(status='proposed', proposal=s['proposal'])
        s['observations'].pop(key)
        s.setdefault('snooze', {}).pop(key, None)
        return self.apply_change(kind, key, op, line, reason, expected_hash=session['files'][filename], check_idle=True)


def run(home, cmd, d, now=None):
    base = home / 'workspace/muse-telegram-data'
    require(base.is_dir() and not base.is_symlink() and (base / 'state.json').is_file(), 'bind_first')
    bot = read_json(base / 'state.json').get('bot')
    require(type(bot) is int and bot > 0, 'bind_first')
    root = base / 'growth'
    require(not root.is_symlink(), 'invalid_directory')
    root.mkdir(mode=0o700, exist_ok=True)
    with exclusive(root):
        return Review(home, base, root, bot, time.time() if now is None else now).run(cmd, d)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        cmd = sys.argv[1]
        data = {}
        if cmd in ('enable', 'config', 'record', 'finish', 'undo', 'apply', 'reject'):
            raw = sys.stdin.buffer.read(16385) if not sys.stdin.isatty() else b''
            require(len(raw) <= 16384, 'input_size')
            data = json.loads(raw or b'{}')
        result = run(Path.home(), cmd, data)
    except Failure as exc:
        result = dict(status=exc.code)
        if exc.detail is not None:
            result['detail'] = exc.detail
    except Exception:
        result = dict(status='invalid_input_or_local_error')
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + '\n').encode('utf-8'))
