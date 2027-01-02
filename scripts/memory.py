"""Offline safe MEMORY.md tidy & archive helper. Never touches SOUL.md or IDENTITY.md."""
import datetime as dt
import difflib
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from group import exclusive, Failure

DAY = 86400
TZ_CST = dt.timezone(dt.timedelta(hours=8))
TZ_OFFSET = 8 * 3600
KEEP = 6
POINTER_TAG = '<!-- muse-memory:index -->'
KEEP_START = '<!-- keep:start -->'
KEEP_END = '<!-- keep:end -->'
DEFAULT_WHITELIST = ['<!-- keep -->', '[核心]', '[永不归档]']
JOB = ('独立常驻记忆整理。只在本账号空闲且未与当日成长同夜冲突时按 '
       '~/workspace/custom-skills/muse-telegram/references/memory.md 操作。先执行 begin，'
       '非 ready 就结束。只整理 ~/MEMORY.md，绝不触碰 SOUL.md 或 IDENTITY.md，不删白名单与珍贵共同记忆，'
       '单次瘦身不超过 30%，只生成待确认提案与逐行 diff 预览，绝不私自落盘或发群消息。')


def require(ok, label):
    if not ok:
        raise Failure(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.memtidy-')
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


def safe_memory_file(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1
            and path.stat().st_size <= 262144, 'unsafe_or_missing_file')
    data = path.read_bytes()
    require(b'\x00' not in data and data.decode('utf8').strip(), 'empty_or_invalid')
    return data


def idle(base, bot, now):
    state = read_json(base / 'state.json')
    require(state.get('bot') == bot, 'wrong_account')
    last = max([state.get('last_send', 0)] + [r.get('date', 0) for r in state.get('history', [])])
    turn = state.get('turn')
    active_turn = bool(turn and not turn.get('free'))
    require(not active_turn and not state.get('pending_send') and
            now - last >= 600 and not (base / 'invite').exists(), 'defer_busy')


DEBUG_LINE_RE = re.compile(
    r'build|ssh_|voice-test|stt-test|自测|排障|报错|调试|webhook|测试通过|v2\.\d|2\.\d\.\d|git\s+push|脚本.*冲突|连接器参数|临时日志',
    re.I,
)
ISO_DATE_RE = re.compile(r'\b(20\d{2}-\d{2}-\d{2})\b')


def scan_hints(text, whitelist, now):
    """Zero-cost pre-scan highlighting likely duplicates, debug noise, and old dated lines."""
    prot = {norm_line(x) for x in protected_lines(text, whitelist)}
    body, _ = strip_pointer(text)
    cutoff_day = dt.datetime.fromtimestamp(now - 14 * DAY, TZ_CST).date()
    seen = {}
    dups = []
    debug_lines = []
    old_dated = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith('#') or s.startswith('<!--'):
            continue
        nl = norm_line(s)
        if nl in prot:
            continue
        seen[nl] = seen.get(nl, 0) + 1
        if seen[nl] == 2 and len(dups) < 8:
            dups.append(s[:100])
        if DEBUG_LINE_RE.search(s):
            debug_lines.append(s[:100])
        m = ISO_DATE_RE.search(s)
        if m:
            try:
                y, mo, d = (int(x) for x in m.group(1).split('-'))
                if dt.date(y, mo, d) < cutoff_day:
                    old_dated.append(s[:100])
            except ValueError:
                pass
    return dict(
        duplicate_lines=dups,
        stale_debug_count=len(debug_lines),
        stale_debug_samples=debug_lines[:8],
        old_dated_count=len(old_dated),
        old_dated_samples=old_dated[:8],
    )


def search_archives(home, d):
    """Lock-free keyword search across ~/memory/archive-*.md, archive-index.md, and optional daily memory files."""
    query = d.get('query', '')
    if not isinstance(query, str):
        raise Failure('invalid_config')
    include_daily = d.get('include_daily', True)
    if type(include_daily) is not bool:
        raise Failure('invalid_config')
    try:
        cap = max(1, min(int(d.get('limit', 15)), 50))
    except Exception:
        raise Failure('invalid_config') from None
    mdir = home / 'memory'
    if not mdir.is_dir() or mdir.is_symlink():
        return dict(status='ok', count=0, matches=[])
    tokens = [tok for tok in query.strip().lower().split() if tok]
    files = sorted((p for p in mdir.glob('archive-????-??.md') if p.is_file() and not p.is_symlink()), reverse=True)
    if include_daily:
        files += sorted((p for p in mdir.glob('????-??-??.md') if p.is_file() and not p.is_symlink()), reverse=True)[:30]
    matches = []
    for f in files:
        section = ''
        for raw in f.read_text('utf8', errors='replace').splitlines():
            s = raw.strip()
            if not s:
                continue
            if s.startswith('#'):
                section = s.lstrip('#').strip()[:80]
                continue
            low = (section + ' ' + s).lower()
            if tokens and not all(tok in low for tok in tokens):
                continue
            matches.append(dict(file=f.name, section=section, line=s[:240]))
            if len(matches) >= cap:
                return dict(status='ok', count=len(matches), matches=matches)
    return dict(status='ok', count=len(matches), matches=matches)


def extract_appended_tail(current_text, before_body):
    if not before_body:
        return None
    cur_body, _ = strip_pointer(current_text)
    base = before_body.rstrip('\r\n')
    cur = cur_body.rstrip('\r\n')
    if not cur.startswith(base):
        return None
    tail = cur[len(base):].lstrip('\r\n')
    return tail if tail.strip() else None


def growth_ran_today(base, bot, day, now):
    gfile = base / 'growth' / 'state.json'
    if not gfile.is_file() or gfile.is_symlink():
        return False
    try:
        gs = read_json(gfile)
    except Exception:
        return False
    if gs.get('bot') != bot:
        return False
    if gs.get('last_review') == day:
        return True
    sess = gs.get('session')
    if isinstance(sess, dict) and sess.get('day') == day and 0 <= now - sess.get('started', 0) <= 900:
        return True
    return False


def existing_archive_norms(mem_dir):
    out = set()
    if not mem_dir.is_dir() or mem_dir.is_symlink():
        return out
    for f in mem_dir.glob('archive-????-??.md'):
        if not f.is_file() or f.is_symlink():
            continue
        try:
            for raw in f.read_text('utf8', errors='replace').splitlines():
                s = raw.strip()
                if s and not s.startswith('#') and not s.startswith('<!--'):
                    out.add(norm_line(s))
        except Exception:
            continue
    return out


def norm_line(s):
    return re.sub(r'\s+', ' ', s.strip())


def verify_accounting(old_body, new_body, clean_items, merged_raw, mem_dir):
    """Hard check 4: full forward & reverse line accounting (no silent drops, no fabricated archive lines)."""
    old_norms = {norm_line(x) for x in old_body.splitlines() if x.strip()}
    new_norms = {norm_line(x) for x in new_body.splitlines() if x.strip()}
    archived_norms = {norm_line(ln) for item in (clean_items or []) for ln in (item.get('lines') or [])}
    orphan_archived = [ln for item in (clean_items or []) for ln in (item.get('lines') or [])
                       if norm_line(ln) not in old_norms]
    if orphan_archived:
        raise Failure('archive_source_missing', detail=orphan_archived[:10])
    merged_from_norms = set()
    clean_merged = []
    for mrec in (merged_raw or []):
        require(isinstance(mrec, dict) and isinstance(mrec.get('from'), str) and isinstance(mrec.get('into'), str)
                and 1 <= len(mrec['from'].strip()) <= 4000 and 1 <= len(mrec['into'].strip()) <= 4000
                and '\n' not in mrec['from'] and '\n' not in mrec['into'],
                'invalid_merged_items')
        nf, ni = norm_line(mrec['from']), norm_line(mrec['into'])
        require(nf in old_norms and ni in new_norms and nf != ni and ni not in old_norms, 'invalid_merged_items')
        merged_from_norms.add(nf)
        clean_merged.append({'from': mrec['from'].strip(), 'into': mrec['into'].strip()})
    already_archived = existing_archive_norms(mem_dir)
    accounted = archived_norms | already_archived | merged_from_norms
    unaccounted = []
    seen_un = set()
    for raw_ln in old_body.splitlines():
        s_ln = raw_ln.strip()
        if not s_ln:
            continue
        nl = norm_line(s_ln)
        if nl not in new_norms and nl not in accounted and nl not in seen_un:
            seen_un.add(nl)
            unaccounted.append(s_ln[:160])
    if unaccounted:
        raise Failure('unaccounted_removed', detail=unaccounted[:10])
    return clean_merged


def protected_lines(text, whitelist):
    out = []
    in_keep = False
    for raw in text.splitlines():
        s = raw.strip()
        if KEEP_START in s:
            in_keep = True
            out.append(s)
            continue
        if KEEP_END in s:
            out.append(s)
            in_keep = False
            continue
        if not s or s == POINTER_TAG or s.startswith('归档索引见 ~/memory/archive-index.md'):
            continue
        if in_keep or any(w and w in s for w in whitelist):
            out.append(s)
    return out


def strip_pointer(text):
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    cleaned = []
    skip_next = False
    for line in lines:
        if skip_next:
            skip_next = False
            if line.strip().startswith('归档索引见 ~/memory/archive-index.md'):
                continue
        if line.strip() == POINTER_TAG:
            skip_next = True
            continue
        cleaned.append(line)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    return nl.join(cleaned) + nl, nl


def extract_pointer_block(text):
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == POINTER_TAG:
            nxt = lines[i + 1] if i + 1 < len(lines) and lines[i + 1].strip().startswith('归档索引见 ~/memory/archive-index.md') else ''
            return (POINTER_TAG + nl + nxt + nl) if nxt else (POINTER_TAG + nl)
    return None


def preserve_existing_pointer(body, existing_ptr, nl):
    return (body + nl + existing_ptr) if existing_ptr else body


def attach_pointer(text, archive_name, date_str):
    body, nl = strip_pointer(text)
    ptr = f'{POINTER_TAG}{nl}归档索引见 ~/memory/archive-index.md（最近归档：{date_str}，见 {archive_name}）{nl}'
    return body + nl + ptr


def make_diff(before_text, after_text):
    lines = list(difflib.unified_diff(
        before_text.splitlines(keepends=True),
        after_text.splitlines(keepends=True),
        fromfile='MEMORY.md (before)',
        tofile='MEMORY.md (after)',
        n=2,
    ))
    text = ''.join(lines)
    return text[:12000]


class MemoryTidy:
    def __init__(self, home, base, root, bot, now):
        self.home, self.base, self.root, self.bot, self.now = home, base, root, bot, now
        self.mem_path = home / 'MEMORY.md'
        self.mem_dir = home / 'memory'
        self.file = root / 'state.json'
        self.intent = root / 'pending.json'
        self.day = int((now + TZ_OFFSET) // DAY)
        self.s = read_json(self.file) if self.file.exists() else dict(
            bot=bot, enabled=False, min_bytes=4000, min_lines=80, max_shrink_pct=30,
            proposal_ttl_hours=72, whitelist=list(DEFAULT_WHITELIST),
            proposal=None, log=[], stack=[])
        require(self.s['bot'] == bot, 'wrong_account')
        if self.intent.exists():
            plan = read_json(self.intent)
            require(plan['state']['bot'] == bot, 'wrong_account')
            actual = digest(safe_memory_file(self.mem_path))
            if actual == plan['after']:
                self.s = plan['state']
                self.save()
            else:
                require(actual == plan['before'], 'recovery_conflict')
            self.intent.unlink()

    def save(self):
        write_json(self.file, self.s)

    def prune(self):
        keep = {row['backup'] for row in self.s['log']}
        for path in self.root.glob('*-MEMORY.md'):
            if (re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{12}-MEMORY\.md', path.name)
                    and path.name not in keep and not path.is_symlink()):
                path.unlink(missing_ok=True)

    def expire_proposal(self):
        prop = self.s.get('proposal')
        if prop and self.now > prop.get('expires_at', 0):
            self.s['proposal'] = None
            self.save()
            return True
        return False

    def configure(self, d):
        s = self.s
        if 'min_bytes' in d:
            v = d['min_bytes']
            require(type(v) is int and 500 <= v <= 65536, 'invalid_config')
            s['min_bytes'] = v
        if 'min_lines' in d:
            v = d['min_lines']
            require(type(v) is int and 10 <= v <= 2000, 'invalid_config')
            s['min_lines'] = v
        if 'max_shrink_pct' in d:
            v = d['max_shrink_pct']
            require(type(v) is int and 5 <= v <= 30, 'invalid_config')
            s['max_shrink_pct'] = v
        if 'proposal_ttl_hours' in d:
            v = d['proposal_ttl_hours']
            require(type(v) is int and 1 <= v <= 168, 'invalid_config')
            s['proposal_ttl_hours'] = v
        if 'whitelist' in d:
            wl = d['whitelist']
            require(isinstance(wl, list) and len(wl) <= 20 and
                    all(isinstance(x, str) and 1 <= len(x.strip()) <= 40 for x in wl), 'invalid_config')
            merged = list(DEFAULT_WHITELIST)
            for item in wl:
                item = item.strip()
                if item not in merged:
                    merged.append(item)
            s['whitelist'] = merged

    def append_archive(self, archive_name, date_str, summary, items):
        require(not self.mem_dir.is_symlink(), 'unsafe_or_missing_file')
        self.mem_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        arch_path = self.mem_dir / archive_name
        idx_path = self.mem_dir / 'archive-index.md'
        require(not arch_path.is_symlink() and not idx_path.is_symlink(), 'unsafe_or_missing_file')
        existing = arch_path.read_text('utf8') if arch_path.is_file() else f'# 常驻记忆归档 · {archive_name[8:15]}\n'
        existing_norms = {norm_line(x) for x in existing.splitlines() if x.strip()}
        blocks = [f'\n## {date_str} · {summary}\n']
        added = 0
        for item in items:
            topic = item['topic']
            lines = [ln for ln in item['lines'] if norm_line(ln) not in existing_norms]
            if not lines:
                continue
            blocks.append(f'### {topic}\n')
            for ln in lines:
                blocks.append(ln + '\n')
                existing_norms.add(norm_line(ln))
                added += 1
        if added:
            replace(arch_path, (existing.rstrip('\n') + '\n' + ''.join(blocks)).encode('utf8'))
        idx_old = idx_path.read_text('utf8') if idx_path.is_file() else '# 常驻记忆归档索引\n\n| 日期 | 归档文件 | 条数 | 摘要 |\n| --- | --- | ---: | --- |\n'
        topics = '、'.join(i['topic'] for i in items[:4])
        row = f'| {date_str} | {archive_name} | {added} | {summary}（{topics}） |\n'
        replace(idx_path, (idx_old.rstrip('\n') + '\n' + row).encode('utf8'))
        return str(arch_path), str(idx_path), added

    def commit(self, before, after, entry):
        require(before != after, 'no_change')
        stamp = dt.datetime.fromtimestamp(self.now, dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup = stamp + '-' + secrets.token_hex(6) + '-MEMORY.md'
        replace(self.root / backup, before)
        require(safe_memory_file(self.root / backup) == before, 'backup_failed')
        item = dict(before=digest(before), after=digest(after), backup=backup,
                    timestamp=int(self.now), **entry)
        self.s['log'].append(item)
        if entry['op'] != 'undo':
            self.s['stack'].append(len(self.s['log']) - 1)
        self.s['stack'] = self.s['stack'][-KEEP:]
        indices = sorted(set(self.s['stack']) | set(range(max(0, len(self.s['log']) - KEEP), len(self.s['log']))))
        self.s['log'] = [self.s['log'][i] for i in indices]
        self.s['stack'] = [indices.index(i) for i in self.s['stack']]
        self.s.pop('session', None)
        self.s['proposal'] = None
        if entry['op'] != 'undo':
            self.s['last_tidy'] = self.now
        write_json(self.intent, dict(state=self.s, before=item['before'], after=item['after']))
        if safe_memory_file(self.mem_path) != before:
            self.intent.unlink()
            raise Failure('file_changed')
        replace(self.mem_path, after, stat.S_IMODE(self.mem_path.stat().st_mode))
        require(safe_memory_file(self.mem_path) == after, 'verify_failed')
        self.save()
        self.intent.unlink()
        self.prune()
        return dict(status='verified', file='MEMORY.md', op=item['op'], backup=backup)

    def undo(self):
        require(self.s['stack'], 'nothing_to_restore')
        item = self.s['log'][self.s['stack'].pop()]
        before = safe_memory_file(self.mem_path)
        require(digest(before) == item['after'], 'file_changed')
        after = safe_memory_file(self.root / item['backup'])
        require(digest(after) == item['before'], 'bad_backup')
        self.s['enabled'] = False
        return self.commit(before, after, dict(op='undo', summary='主人撤回常驻记忆整理'))

    def run(self, cmd, d):
        require(cmd in ('enable', 'pause', 'config', 'status', 'begin', 'propose', 'apply', 'reject', 'undo'),
                'bad_command')
        s = self.s
        expired = self.expire_proposal()
        if cmd in ('enable', 'pause'):
            if cmd == 'enable':
                self.configure(d)
            s['enabled'] = cmd == 'enable'
            s.pop('session', None)
            self.save()
            minute = self.bot % 60
            return dict(status=cmd, bot=self.bot, timezone='Asia/Shanghai',
                        local_time='04:%02d (周日)' % minute,
                        cron='%d 4 * * 0' % minute if s['enabled'] else None,
                        job_name='muse-memory-' + str(self.bot),
                        job=JOB if s['enabled'] else None,
                        min_bytes=s['min_bytes'], min_lines=s['min_lines'],
                        max_shrink_pct=s['max_shrink_pct'], whitelist=s['whitelist'])
        if cmd == 'config':
            self.configure(d)
            self.save()
            return dict(status='configured', min_bytes=s['min_bytes'], min_lines=s['min_lines'],
                        max_shrink_pct=s['max_shrink_pct'], proposal_ttl_hours=s['proposal_ttl_hours'],
                        whitelist=s['whitelist'])
        if cmd == 'status':
            raw = safe_memory_file(self.mem_path) if self.mem_path.is_file() else b''
            lines = len(raw.decode('utf8', 'ignore').splitlines()) if raw else 0
            above = len(raw) >= s['min_bytes'] or lines >= s['min_lines']
            prop = s.get('proposal')
            prop_view = None
            if prop:
                fc = bool(raw and digest(raw) != prop.get('before_hash'))
                can_pa = bool(fc and extract_appended_tail(raw.decode('utf8', 'ignore'), prop.get('before_body')) is not None)
                prop_view = dict(id=prop['id'], summary=prop['summary'], old_bytes=prop['old_bytes'],
                                 new_bytes=prop['new_bytes'], shrink_pct=prop['shrink_pct'],
                                 archived_count=prop['archived_count'], expires_at=prop['expires_at'],
                                 diff=prop['diff'])
                if fc:
                    prop_view['file_changed'] = True
                    prop_view['can_preserve_appended'] = can_pa
            return dict(status='ok', bot=self.bot, enabled=s['enabled'],
                        memory_bytes=len(raw), memory_lines=lines, above_threshold=above,
                        min_bytes=s['min_bytes'], min_lines=s['min_lines'],
                        max_shrink_pct=s['max_shrink_pct'], whitelist=s['whitelist'],
                        proposal=prop_view, expired_cleared=expired,
                        undo_count=len(s['stack']),
                        recent=[r.get('summary', r['op']) for r in s['log'][-KEEP:]])
        if cmd == 'undo':
            require(d.get('owner_confirmed') is True, 'owner_required')
            return self.undo()
        if cmd == 'reject':
            prop = s.get('proposal')
            require(prop and d.get('proposal_id') == prop['id'], 'no_matching_proposal')
            s['proposal'] = None
            self.save()
            return dict(status='rejected')
        if cmd == 'apply':
            prop = s.get('proposal')
            require(prop and d.get('proposal_id') == prop['id'] and d.get('reviewed') is True, 'no_matching_proposal')
            require(self.now <= prop['expires_at'], 'proposal_expired')
            before = safe_memory_file(self.mem_path)
            before_str = before.decode('utf8')
            arch_items = list(prop.get('archived_items') or [])
            merged_list = list(prop.get('merged_items') or [])
            if merged_list:
                arch_items.append(dict(topic='合并前原文备份', lines=[m['from'] for m in merged_list]))
            preserved = 0
            if digest(before) == prop['before_hash']:
                after_str = prop['after_text']
                after_prot = {norm_line(x) for x in protected_lines(after_str, s['whitelist'])}
                for pl in protected_lines(before_str, s['whitelist']):
                    require(norm_line(pl) in after_prot, 'protected_line_removed')
                after = after_str.encode('utf8')
            elif d.get('preserve_appended') is True:
                cur_text = before_str
                tail = extract_appended_tail(cur_text, prop.get('before_body'))
                require(tail is not None, 'file_changed')
                after_body, nl = strip_pointer(prop['after_text'])
                combined_body = after_body.rstrip('\r\n') + nl + tail + nl
                if arch_items:
                    merged = attach_pointer(combined_body, prop['archive_file'], prop['date_str'])
                else:
                    merged = preserve_existing_pointer(
                        combined_body,
                        extract_pointer_block(cur_text) or extract_pointer_block(prop['after_text']),
                        nl,
                    )
                merged_prot = {norm_line(x) for x in protected_lines(merged, s['whitelist'])}
                for pl in protected_lines(cur_text, s['whitelist']):
                    require(norm_line(pl) in merged_prot, 'protected_line_removed')
                after = merged.encode('utf8')
                preserved = len([ln for ln in tail.splitlines() if ln.strip()])
            else:
                raise Failure('file_changed')
            cur_body, _ = strip_pointer(before_str)
            fin_body, _ = strip_pointer(after.decode('utf8'))
            verify_accounting(cur_body, fin_body, prop.get('archived_items') or [],
                              merged_list, self.mem_dir)
            arch_path, idx_path, added = ('', '', 0)
            if arch_items:
                arch_path, idx_path, added = self.append_archive(
                    prop['archive_file'], prop['date_str'], prop['summary'], arch_items)
            res = self.commit(before, after, dict(op='tidy', summary=prop['summary'],
                                                  archive_file=prop['archive_file'], archived_added=added))
            res.update(archive_file=arch_path, index_file=idx_path, archived_added=added,
                       shrink_pct=prop['shrink_pct'])
            if preserved:
                res['preserved_appended_lines'] = preserved
            return res
        manual = d.get('manual') is True
        if not manual:
            require(s['enabled'], 'paused')
        idle(self.base, self.bot, self.now)
        if cmd == 'begin':
            if not manual and growth_ran_today(self.base, self.bot, self.day, self.now):
                return dict(status='defer_growth_day')
            if s.get('proposal'):
                prop = s['proposal']
                return dict(status='proposal_pending', proposal=dict(
                    id=prop['id'], summary=prop['summary'], shrink_pct=prop['shrink_pct'],
                    expires_at=prop['expires_at'], diff=prop['diff']))
            if not manual and self.now - s.get('last_tidy', -10 * DAY) < 5 * DAY:
                return dict(status='cooldown')
            raw = safe_memory_file(self.mem_path)
            text = raw.decode('utf8')
            lines = text.splitlines()
            if not manual and len(raw) < s['min_bytes'] and len(lines) < s['min_lines']:
                return dict(status='below_threshold', memory_bytes=len(raw), memory_lines=len(lines),
                            min_bytes=s['min_bytes'], min_lines=s['min_lines'])
            now_cst = dt.datetime.fromtimestamp(self.now, TZ_CST)
            archive_file = 'archive-' + now_cst.strftime('%Y-%m') + '.md'
            s['session'] = dict(token=secrets.token_hex(12), started=self.now,
                                before_hash=digest(raw), archive_file=archive_file,
                                date_str=now_cst.strftime('%Y-%m-%d'))
            self.save()
            return dict(status='ready', ticket=s['session']['token'], memory_bytes=len(raw),
                        memory_lines=len(lines), max_shrink_pct=s['max_shrink_pct'],
                        whitelist=s['whitelist'], archive_file=archive_file,
                        protected_count=len(protected_lines(text, s['whitelist'])),
                        hints=scan_hints(text, s['whitelist'], self.now))
        # cmd == 'propose'
        session = s.get('session', {})
        require(session.get('token') and d.get('ticket') == session['token']
                and 0 <= self.now - session['started'] <= 900, 'stale_session')
        before_raw = safe_memory_file(self.mem_path)
        require(digest(before_raw) == session['before_hash'], 'file_changed')
        before_text = before_raw.decode('utf8')
        new_content = d.get('new_content')
        summary = d.get('summary', '').strip()
        items = d.get('archived_items', [])
        merged_raw = d.get('merged_items', [])
        require(isinstance(new_content, str) and new_content.strip() and len(new_content.encode('utf8')) <= 262144,
                'invalid_content')
        require(isinstance(summary, str) and 1 <= len(summary) <= 80 and '\n' not in summary, 'invalid_summary')
        require(isinstance(items, list) and len(items) <= 20, 'invalid_archive_items')
        require(isinstance(merged_raw, list) and len(merged_raw) <= 20, 'invalid_merged_items')
        clean_items = []
        archived_norms = set()
        for item in items:
            require(isinstance(item, dict) and isinstance(item.get('topic'), str)
                    and 1 <= len(item['topic'].strip()) <= 40 and '\n' not in item['topic']
                    and isinstance(item.get('lines'), list) and len(item['lines']) >= 1, 'invalid_archive_items')
            dedup_lines = []
            for ln in item['lines']:
                require(isinstance(ln, str) and 1 <= len(ln.strip()) <= 4000 and '\n' not in ln, 'invalid_archive_items')
                nl = norm_line(ln)
                if nl not in archived_norms:
                    archived_norms.add(nl)
                    dedup_lines.append(ln.strip())
            if dedup_lines:
                clean_items.append(dict(topic=item['topic'].strip(), lines=dedup_lines))
        old_body, _ = strip_pointer(before_text)
        new_body_raw, new_nl = strip_pointer(new_content)
        # Hard check 1: every whitelist / <!-- keep --> protected line must remain protected (cannot escape keep block).
        raw_after_prot = {norm_line(x) for x in protected_lines(new_body_raw, s['whitelist'])}
        for pl in protected_lines(before_text, s['whitelist']):
            require(norm_line(pl) in raw_after_prot, 'protected_line_removed')
        # Hard check 4 (run before attaching pointer so we know whether any archive/merge backup will be written).
        clean_merged = verify_accounting(old_body, new_body_raw, clean_items, merged_raw, self.mem_dir)
        require(clean_items or clean_merged or (len(old_body.splitlines()) > len(new_body_raw.splitlines())), 'invalid_archive_items')
        will_archive = bool(clean_items or clean_merged)
        final_text = (attach_pointer(new_content, session['archive_file'], session['date_str'])
                      if will_archive else preserve_existing_pointer(new_body_raw, extract_pointer_block(before_text), new_nl))
        final_lines_norm = {norm_line(x) for x in final_text.splitlines() if x.strip()}
        # Hard check 2: archived lines (len >= 12) must not also remain duplicated in MEMORY.md.
        for item in clean_items:
            for ln in item['lines']:
                if len(norm_line(ln)) >= 12:
                    require(norm_line(ln) not in final_lines_norm, 'duplicate_in_both')
        # Hard check 3: single-pass shrink cap (<= max_shrink_pct, hard max 30%).
        new_body, _ = strip_pointer(final_text)
        old_chars = max(1, len(old_body.strip()))
        new_chars = len(new_body.strip())
        shrink_pct = round(max(0.0, (old_chars - new_chars) * 100.0 / old_chars), 1)
        require(shrink_pct <= s['max_shrink_pct'], 'shrink_limit_exceeded')
        require(final_text != before_text, 'no_change')
        diff_text = make_diff(before_text, final_text)
        prop = dict(
            id=secrets.token_hex(8),
            summary=summary,
            before_hash=session['before_hash'],
            before_body=old_body,
            after_text=final_text,
            archive_file=session['archive_file'],
            date_str=session['date_str'],
            archived_items=clean_items,
            merged_items=clean_merged,
            archived_count=sum(len(i['lines']) for i in clean_items),
            old_bytes=len(before_raw),
            new_bytes=len(final_text.encode('utf8')),
            shrink_pct=shrink_pct,
            diff=diff_text,
            created=int(self.now),
            expires_at=int(self.now + s.get('proposal_ttl_hours', 72) * 3600),
        )
        s['proposal'] = prop
        s.pop('session', None)
        self.save()
        return dict(status='proposed', proposal=dict(
            id=prop['id'], summary=summary, old_bytes=prop['old_bytes'], new_bytes=prop['new_bytes'],
            shrink_pct=shrink_pct, archived_count=prop['archived_count'],
            expires_at=prop['expires_at'], diff=diff_text))


def run(home, cmd, d, now=None):
    if cmd == 'search':
        return search_archives(home, d if isinstance(d, dict) else {})
    base = home / 'workspace/muse-telegram-data'
    require(base.is_dir() and not base.is_symlink() and (base / 'state.json').is_file(), 'bind_first')
    bot = read_json(base / 'state.json').get('bot')
    require(type(bot) is int and bot > 0, 'bind_first')
    root = base / 'memory-tidy'
    require(not root.is_symlink(), 'invalid_directory')
    root.mkdir(mode=0o700, exist_ok=True)
    with exclusive(root):
        return MemoryTidy(home, base, root, bot, time.time() if now is None else now).run(cmd, d)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        cmd = sys.argv[1]
        data = {}
        if cmd in ('enable', 'config', 'begin', 'propose', 'apply', 'reject', 'undo', 'search'):
            raw = sys.stdin.buffer.read(524289) if not sys.stdin.isatty() else b''
            require(len(raw) <= 524288, 'input_size')
            data = json.loads(raw or b'{}')
        result = run(Path.home(), cmd, data)
    except Failure as exc:
        result = dict(status=exc.code)
        if exc.detail is not None:
            result['detail'] = exc.detail
    except Exception:
        result = dict(status='invalid_input_or_local_error')
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + '\n').encode('utf-8'))
