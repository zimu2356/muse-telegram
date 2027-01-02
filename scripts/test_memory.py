"""Local isolated MEMORY.md tidy & archive tests, no network and no real profiles."""
import datetime as dt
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
        # Add a duplicate line + debug line to verify begin hints pre-scan
        dup = '- 2026-12-10 重复记录测试行内容一模一样'
        self.mem.write_text(self.mem.read_text('utf8') + dup + '\n' + dup + '\n', 'utf8')
        beg = self.runm('begin')
        self.assertEqual(beg['status'], 'ready')
        self.assertIn(dup, beg['hints']['duplicate_lines'])
        self.assertGreaterEqual(beg['hints']['stale_debug_count'], 2)
        self.assertGreaterEqual(beg['hints']['old_dated_count'], 1)

        # 2. Propose, then platform appends a brand-new line at bottom -> preserve_appended=True keeps it!
        new_text = '\n'.join(self.core_lines + self.body_lines + [dup]) + '\n'
        prop = self.runm('propose', ticket=beg['ticket'], summary='清理重复与排障流水',
                         new_content=new_text, archived_items=[dict(topic='旧插件调试', lines=self.stale_lines)])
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


if __name__ == '__main__':
    unittest.main()
