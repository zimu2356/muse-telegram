"""Local isolated MEMORY.md tidy & archive tests, no network and no real profiles."""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory as m
import growth as g


class MemoryTidyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.base = self.home / 'workspace/muse-telegram-data'
        self.base.mkdir(parents=True)
        # 2027-01-03 is Sunday 04:30 CST
        cst = dt.timezone(dt.timedelta(hours=8))
        self.clock = dt.datetime(2027, 1, 3, 4, 30, tzinfo=cst).timestamp()
        self.soul = self.home / 'SOUL.md'
        self.identity = self.home / 'IDENTITY.md'
        self.mem = self.home / 'MEMORY.md'
        self.soul_raw = '我是测试号。\n原人格绝不动。\n'.encode('utf8')
        self.soul.write_bytes(self.soul_raw)
        self.identity.write_bytes(self.soul_raw)
        # Build a realistic MEMORY.md (> 4000 bytes, with protected core lines + stale debug lines)
        self.core_lines = [
            '# 长期记忆',
            '<!-- keep:start -->',
            '- 关系锚点：共同的昵称与重要约定永远保留',
            '<!-- keep:end -->',
            '- [核心] 长期喜欢亮晶晶的透光画面',
            '- 自定义受保护行：小家秘密基地',
        ]
        self.body_lines = [f'- 2026-12-{i:02d} 保留的一段平时日常经历和感受，内容比较充实用于测试占比控制。' for i in range(1, 31)]
        self.stale_lines = [
            '- 2026-12-28 排查旧版脚本 1.0 路径冲突与临时日志流水记录一',
            '- 2026-12-29 调试旧版连接器参数与临时测试报错记录二',
            '- 2026-12-30 旧版群聊等待超时临时排查记录三',
        ]
        self.mem_raw = ('\n'.join(self.core_lines + self.body_lines + self.stale_lines) + '\n').encode('utf8')
        self.mem.write_bytes(self.mem_raw)
        m.write_json(self.base / 'state.json', {'bot': 110, 'chat': -20})
        self.runm('enable', whitelist=['小家秘密基地'], min_bytes=500, min_lines=10)

    def runm(self, cmd, **d):
        return m.run(self.home, cmd, d, self.clock)

    def test_full_propose_diff_apply_archive_index_pointer_and_undo(self):
        st = self.runm('status')
        self.assertTrue(st['enabled'])
        self.assertTrue(st['above_threshold'])
        beg = self.runm('begin')
        self.assertEqual(beg['status'], 'ready')
        new_text = '\n'.join(self.core_lines + self.body_lines) + '\n'
        prop = self.runm(
            'propose',
            ticket=beg['ticket'],
            summary='归档旧版脚本排障流水',
            new_content=new_text,
            archived_items=[dict(topic='旧插件调试', lines=self.stale_lines)],
        )
        self.assertEqual(prop['status'], 'proposed')
        self.assertLessEqual(prop['proposal']['shrink_pct'], 30)
        self.assertIn('-- 2026-12-28', prop['proposal']['diff'])
        self.assertIn('<!-- muse-memory:index -->', prop['proposal']['diff'])
        # MEMORY.md still untouched before apply
        self.assertEqual(self.mem.read_bytes(), self.mem_raw)
        # Apply after review
        pid = prop['proposal']['id']
        res = self.runm('apply', proposal_id=pid, reviewed=True)
        self.assertEqual(res['status'], 'verified')
        self.assertEqual(res['archived_added'], 3)
        after_mem = self.mem.read_text('utf8')
        self.assertIn('<!-- muse-memory:index -->', after_mem)
        self.assertIn('~/memory/archive-index.md', after_mem)
        self.assertNotIn('2026-12-28 排查旧版脚本', after_mem)
        # Archive file & index created
        arch = Path(res['archive_file']).read_text('utf8')
        idx = Path(res['index_file']).read_text('utf8')
        self.assertIn('2026-12-28 排查旧版脚本', arch)
        self.assertIn('归档旧版脚本排障流水', idx)
        # SOUL.md & IDENTITY.md completely untouched
        self.assertEqual(self.soul.read_bytes(), self.soul_raw)
        self.assertEqual(self.identity.read_bytes(), self.soul_raw)
        # Undo restores MEMORY.md byte-for-byte while preserving archive
        u = self.runm('undo', owner_confirmed=True)
        self.assertEqual(u['status'], 'verified')
        self.assertEqual(self.mem.read_bytes(), self.mem_raw)
        self.assertTrue(Path(res['archive_file']).is_file())
        self.assertFalse(self.runm('status')['enabled'])

    def test_below_threshold_skips(self):
        self.mem.write_text('# 简短记忆\n- 只有两行\n', 'utf8')
        self.runm('config', min_bytes=4000, min_lines=80)
        res = self.runm('begin')
        self.assertEqual(res['status'], 'below_threshold')
        # Manual override allowed when owner explicitly requests
        self.assertEqual(self.runm('begin', manual=True)['status'], 'ready')

    def test_whitelist_and_keep_block_protected(self):
        beg = self.runm('begin')
        # Remove custom whitelist line
        bad1 = '\n'.join(self.core_lines[:-1] + self.body_lines) + '\n'
        with self.assertRaisesRegex(m.Failure, 'protected_line_removed'):
            self.runm('propose', ticket=beg['ticket'], summary='误删白名单',
                      new_content=bad1, archived_items=[dict(topic='t', lines=self.stale_lines)])
        # Remove line inside <!-- keep:start --> ... <!-- keep:end -->
        bad2 = '\n'.join([l for l in self.core_lines if '共同的昵称' not in l] + self.body_lines) + '\n'
        with self.assertRaisesRegex(m.Failure, 'protected_line_removed'):
            self.runm('propose', ticket=beg['ticket'], summary='误删keep块',
                      new_content=bad2, archived_items=[dict(topic='t', lines=self.stale_lines)])

    def test_shrink_cap_30_percent(self):
        beg = self.runm('begin')
        too_small = '\n'.join(self.core_lines) + '\n'
        with self.assertRaisesRegex(m.Failure, 'shrink_limit_exceeded'):
            self.runm('propose', ticket=beg['ticket'], summary='瘦身过度',
                      new_content=too_small, archived_items=[dict(topic='t', lines=self.body_lines + self.stale_lines)])

    def test_duplicate_in_both_rejected(self):
        beg = self.runm('begin')
        # Keep stale_lines[0] in MEMORY.md while also listing it in archived_items
        kept_dup = '\n'.join(self.core_lines + self.body_lines + [self.stale_lines[0]]) + '\n'
        with self.assertRaisesRegex(m.Failure, 'duplicate_in_both'):
            self.runm('propose', ticket=beg['ticket'], summary='两边都留',
                      new_content=kept_dup, archived_items=[dict(topic='t', lines=self.stale_lines)])

    def test_proposal_expires_and_concurrent_file_changed(self):
        beg = self.runm('begin')
        new_text = '\n'.join(self.core_lines + self.body_lines) + '\n'
        prop = self.runm('propose', ticket=beg['ticket'], summary='测试过期',
                         new_content=new_text, archived_items=[dict(topic='t', lines=self.stale_lines)])
        pid = prop['proposal']['id']
        # Platform edits MEMORY.md concurrently -> apply must abort
        self.mem.write_bytes(self.mem_raw + '- 平台刚写入的新记忆\n'.encode('utf8'))
        with self.assertRaisesRegex(m.Failure, 'file_changed'):
            self.runm('apply', proposal_id=pid, reviewed=True)
        # Restore and advance 73 hours -> proposal expires automatically
        self.mem.write_bytes(self.mem_raw)
        self.clock += 73 * 3600
        with self.assertRaisesRegex(m.Failure, 'no_matching_proposal'):
            self.runm('apply', proposal_id=pid, reviewed=True)
        self.assertIsNone(self.runm('status')['proposal'])

    def test_staggered_away_from_growth_night(self):
        # On Sunday when memory-tidy is enabled, growth.begin yields (defer_memory_day)
        g.run(self.home, 'enable', {}, self.clock)
        self.assertEqual(g.run(self.home, 'begin', {}, self.clock)['status'], 'defer_memory_day')
        # On Monday, growth runs normally; if growth ran today, memory-tidy yields (defer_growth_day)
        self.clock += m.DAY
        gt = g.run(self.home, 'begin', {}, self.clock)
        self.assertEqual(gt['status'], 'ready')
        g.run(self.home, 'record', dict(ticket=gt['ticket'], observations=[]), self.clock)
        self.assertEqual(self.runm('begin')['status'], 'defer_growth_day')

    def test_crash_recovery_after_memory_write(self):
        beg = self.runm('begin')
        new_text = '\n'.join(self.core_lines + self.body_lines) + '\n'
        prop = self.runm('propose', ticket=beg['ticket'], summary='崩溃恢复测试',
                         new_content=new_text, archived_items=[dict(topic='t', lines=self.stale_lines)])
        with mock.patch.object(m.MemoryTidy, 'save', side_effect=OSError):
            with self.assertRaises(OSError):
                self.runm('apply', proposal_id=prop['proposal']['id'], reviewed=True)
        # Next run recovers state from pending.json cleanly and allows undo
        self.assertEqual(self.runm('status')['undo_count'], 1)
        self.runm('undo', owner_confirmed=True)
        self.assertEqual(self.mem.read_bytes(), self.mem_raw)

    def test_v28_free_idle_hints_search_5day_cooldown_and_preserve_appended(self):
        # 1. Unused free=True idle ticket in state.json does NOT trigger defer_busy
        m.write_json(self.base / 'state.json', {'bot': 110, 'chat': -20, 'turn': {'ticket': 't', 'free': True}})
        # Add a duplicate line + long paragraph (>500 chars) + debug line to verify begin hints & long-line archival
        dup = '- 2026-12-10 重复记录测试行内容一模一样'
        long_stale = '- 2026-12-01 ' + ('旧版长段落排障' * 90)
        extra_keep = [f'- 保留长段记忆补充说明编号{k}，用于保证单次归档瘦身比例不超过安全上限。' for k in range(25)]
        self.mem.write_text(self.mem.read_text('utf8') + '\n'.join(extra_keep) + '\n' + dup + '\n' + dup + '\n' + long_stale + '\n', 'utf8')
        beg = self.runm('begin')
        self.assertEqual(beg['status'], 'ready')
        self.assertIn(dup, beg['hints']['duplicate_lines'])
        self.assertGreaterEqual(beg['hints']['stale_debug_count'], 2)
        self.assertGreaterEqual(beg['hints']['old_dated_count'], 1)

        # 2. Propose, then platform appends a brand-new line at bottom -> preserve_appended=True keeps it!
        new_text = '\n'.join(self.core_lines + self.body_lines + extra_keep + [dup]) + '\n'
        prop = self.runm('propose', ticket=beg['ticket'], summary='清理重复与排障流水',
                         new_content=new_text, archived_items=[dict(topic='旧插件调试', lines=self.stale_lines + [long_stale])])
        pid = prop['proposal']['id']
        self.mem.write_text(self.mem.read_text('utf8') + '- 2027-01-03 早上新记的一句重要约会\n', 'utf8')
        st = self.runm('status')
        self.assertTrue(st['proposal']['file_changed'])
        self.assertTrue(st['proposal']['can_preserve_appended'])
        # Default strict apply still refuses
        with self.assertRaisesRegex(m.Failure, 'file_changed'):
            self.runm('apply', proposal_id=pid, reviewed=True)
        # Explicit preserve_appended=True safely keeps morning line AND archives stale lines
        res = self.runm('apply', proposal_id=pid, reviewed=True, preserve_appended=True)
        self.assertEqual(res['status'], 'verified')
        self.assertEqual(res['preserved_appended_lines'], 1)
        final_mem = self.mem.read_text('utf8')
        self.assertIn('早上新记的一句重要约会', final_mem)
        self.assertNotIn('2026-12-28 排查旧版脚本', final_mem)

        # 3. Lock-free memory search finds archived items immediately
        srch = self.runm('search', query='连接器参数')
        self.assertEqual(srch['status'], 'ok')
        self.assertEqual(srch['count'], 1)
        self.assertIn('archive-2027-01.md', srch['matches'][0]['file'])

        # 4. 5-day cooldown: applying on Sunday afternoon still allows next Sunday 04:30 (6.5 days later)!
        self.clock += int(6.5 * m.DAY)
        self.assertEqual(self.runm('begin')['status'], 'ready')

    def test_accounting_and_stale_growth_session(self):
        # 1. GPT #1: removing 3 stale lines while archiving only 1 -> rejected with unaccounted_removed & detail!
        self.runm('enable')
        b = self.runm('begin')
        self.assertEqual(b['status'], 'ready')
        orig = self.mem.read_text('utf8')
        new_body = orig
        for ln in self.stale_lines:
            new_body = new_body.replace(ln + '\n', '')
        with self.assertRaises(m.Failure) as cm:
            self.runm('propose', ticket=b['ticket'], summary='漏归档两条',
                      new_content=new_body,
                      archived_items=[dict(topic='漏掉两行', lines=self.stale_lines[:1])])
        self.assertEqual(cm.exception.code, 'unaccounted_removed')
        self.assertEqual(len(cm.exception.detail), 2)
        self.assertEqual(cm.exception.detail, self.stale_lines[1:])

        # 2. Reverse check: fabricated archive line not in MEMORY.md -> archive_source_missing!
        with self.assertRaises(m.Failure) as cm2:
            self.runm('propose', ticket=b['ticket'], summary='编造归档',
                      new_content=new_body,
                      archived_items=[dict(topic='伪造', lines=self.stale_lines + ['- 根本不存在的假记录行'])])
        self.assertEqual(cm2.exception.code, 'archive_source_missing')
        self.assertIn('根本不存在', cm2.exception.detail[0])

        # 3. apply() itself re-verifies accounting (blocks tampered/legacy incomplete proposal before disk write!)
        ok_p = self.runm('propose', ticket=b['ticket'], summary='正常提案',
                         new_content=new_body,
                         archived_items=[dict(topic='正常归档', lines=self.stale_lines)])
        st_file = self.base / 'memory-tidy' / 'state.json'
        st_data = json.loads(st_file.read_text('utf8'))
        st_data['proposal']['archived_items'] = [dict(topic='被截断', lines=self.stale_lines[:1])]
        st_file.write_text(json.dumps(st_data, ensure_ascii=False), 'utf8')
        with self.assertRaises(m.Failure) as cm3:
            self.runm('apply', proposal_id=ok_p['proposal']['id'], reviewed=True)
        self.assertEqual(cm3.exception.code, 'unaccounted_removed')
        self.assertEqual(self.mem.read_text('utf8'), orig)
        self.runm('reject', proposal_id=ok_p['proposal']['id'])

        # 4. Valid accounting via merged_items (from -> into) + already-archived line + exact dup removal
        # Seed an already-archived line into archive-2027-01.md
        mem_dir = self.home / 'memory'
        mem_dir.mkdir(exist_ok=True)
        (mem_dir / 'archive-2027-01.md').write_text('# 归档\n' + self.stale_lines[2] + '\n', 'utf8')
        # Add an exact duplicate line to MEMORY.md so dedup is exercised too
        dup_line = '- 2026-12-30 重复备忘条目测试去重能力'
        self.mem.write_text(orig + dup_line + '\n' + dup_line + '\n', 'utf8')
        b2 = self.runm('begin', manual=True)
        cur = self.mem.read_text('utf8')
        merged_target = '- 合并归总：旧版脚本排障与链接预览问题均已修完。'
        # Remove stale_lines[0] (via archived_items), stale_lines[1] (via merged_items),
        # stale_lines[2] (already in archive-2027-01.md), and one copy of dup_line (exact dup)
        new_c = (cur.replace(self.stale_lines[0] + '\n', '')
                    .replace(self.stale_lines[1] + '\n', merged_target + '\n')
                    .replace(self.stale_lines[2] + '\n', '')
                    .replace(dup_line + '\n' + dup_line + '\n', dup_line + '\n'))
        p_ok = self.runm('propose', ticket=b2['ticket'], summary='归档并合并去重',
                         new_content=new_c,
                         archived_items=[dict(topic='旧排障', lines=[self.stale_lines[0]])],
                         merged_items=[{'from': self.stale_lines[1], 'into': merged_target}],
                         manual=True)
        self.assertEqual(p_ok['status'], 'proposed')
        ap = self.runm('apply', proposal_id=p_ok['proposal']['id'], reviewed=True)
        self.assertEqual(ap['status'], 'verified')
        self.assertIn(merged_target, self.mem.read_text('utf8'))

        # 5. GPT #4: Friday crashed/abandoned growth session must NOT block Sunday memory begin!
        self.clock = int(dt.datetime(2027, 1, 15, 3, 20, tzinfo=m.TZ_CST).timestamp())  # Friday
        g.run(self.home, 'enable', {'require_review': True}, self.clock)
        gb = g.run(self.home, 'begin', {}, self.clock)
        self.assertEqual(gb['status'], 'ready')
        # Simulate crash: do NOT submit growth record! Advance to Sunday 04:30 CST
        self.clock = int(dt.datetime(2027, 1, 17, 4, 30, tzinfo=m.TZ_CST).timestamp())  # Sunday
        # Clear 5-day memory cooldown from test step 4 above
        st_data2 = json.loads(st_file.read_text('utf8'))
        st_data2['last_tidy'] = -10 * m.DAY
        st_file.write_text(json.dumps(st_data2, ensure_ascii=False), 'utf8')
        self.assertEqual(self.runm('begin')['status'], 'ready')

        # Same-day ACTIVE growth session (within 900s) STILL defers!
        gfile = self.base / 'growth' / 'state.json'
        gstate = json.loads(gfile.read_text('utf8'))
        sun_day = int((self.clock + 8 * 3600) // m.DAY)
        gstate['session'] = dict(token='live', started=self.clock - 60, day=sun_day)
        gfile.write_text(json.dumps(gstate), 'utf8')
        self.assertEqual(self.runm('begin')['status'], 'defer_growth_day')
        # Same-day EXPIRED (>900s) session without last_review does NOT defer!
        gstate['session'] = dict(token='old', started=self.clock - 1200, day=sun_day)
        gfile.write_text(json.dumps(gstate), 'utf8')
        self.assertEqual(self.runm('begin')['status'], 'ready')
        # Same-day COMPLETED review (last_review == day) STILL defers!
        gstate['last_review'] = sun_day
        gfile.write_text(json.dumps(gstate), 'utf8')
        self.assertEqual(self.runm('begin')['status'], 'defer_growth_day')
        # Different bot's growth state does NOT defer!
        gstate['bot'] = 99999
        gfile.write_text(json.dumps(gstate), 'utf8')
        self.assertEqual(self.runm('begin')['status'], 'ready')

    def test_merged_guard_keep_escape_and_pure_dedup_pointer(self):
        # 1. merged_items pointing 'into' an UNCHANGED existing line (# 长期记忆) MUST be rejected!
        b = self.runm('begin', manual=True)
        orig = self.mem.read_text('utf8')
        bad_new = orig.replace(self.stale_lines[0] + '\n', '')
        with self.assertRaisesRegex(m.Failure, 'invalid_merged_items'):
            self.runm('propose', ticket=b['ticket'], summary='偷懒合并到旧标题',
                      new_content=bad_new, archived_items=[],
                      merged_items=[{'from': self.stale_lines[0], 'into': '# 长期记忆'}], manual=True)

        # 2. Moving a keep-block line OUTSIDE <!-- keep:start -->...<!-- keep:end --> MUST be rejected!
        escaped = orig.replace(
            '<!-- keep:start -->\n- 关系锚点：共同的昵称与重要约定永远保留\n<!-- keep:end -->',
            '<!-- keep:start -->\n<!-- keep:end -->\n- 关系锚点：共同的昵称与重要约定永远保留',
        ).replace(self.stale_lines[0] + '\n', '')
        with self.assertRaisesRegex(m.Failure, 'protected_line_removed'):
            self.runm('propose', ticket=b['ticket'], summary='偷移受保护行',
                      new_content=escaped,
                      archived_items=[dict(topic='旧日志', lines=[self.stale_lines[0]])], manual=True)

        # 3. Pure exact-duplicate dedup (no archived_items, no merged_items) + preserve_appended MUST NOT write bogus archive pointer!
        dup_ln = '- 2026-12-31 一条重复出现的备忘录记录测试指针'
        self.mem.write_text(orig + dup_ln + '\n' + dup_ln + '\n', 'utf8')
        b2 = self.runm('begin', manual=True)
        cur = self.mem.read_text('utf8')
        deduped = cur.replace(dup_ln + '\n' + dup_ln + '\n', dup_ln + '\n')
        p2 = self.runm('propose', ticket=b2['ticket'], summary='纯去重不写归档',
                       new_content=deduped, archived_items=[], manual=True)
        self.assertNotIn(m.POINTER_TAG, p2['proposal']['diff'])
        # Simulate morning append before apply(preserve_appended=True)
        self.mem.write_text(cur + '- 早上新追加的一行记录\n', 'utf8')
        ap2 = self.runm('apply', proposal_id=p2['proposal']['id'], reviewed=True, preserve_appended=True)
        self.assertEqual(ap2['status'], 'verified')
        self.assertNotIn(m.POINTER_TAG, self.mem.read_text('utf8'))
        self.assertFalse((self.home / 'memory' / 'archive-2027-01.md').exists())

        # 4. Valid merged_items backs up 'from' line into archive-2027-01.md!
        b3 = self.runm('begin', manual=True)
        cur3 = self.mem.read_text('utf8')
        merged_line = '- 2026-12 总结：旧版路径冲突与连接器排障均已解决。'
        new3 = cur3.replace(self.stale_lines[0] + '\n', merged_line + '\n')
        p3 = self.runm('propose', ticket=b3['ticket'], summary='合并并备份原文',
                       new_content=new3, archived_items=[],
                       merged_items=[{'from': self.stale_lines[0], 'into': merged_line}], manual=True)
        ap3 = self.runm('apply', proposal_id=p3['proposal']['id'], reviewed=True)
        self.assertEqual(ap3['status'], 'verified')
        arch_text = (self.home / 'memory' / 'archive-2027-01.md').read_text('utf8')
        self.assertIn('合并前原文备份', arch_text)
        self.assertIn(self.stale_lines[0], arch_text)


if __name__ == '__main__':
    unittest.main()
