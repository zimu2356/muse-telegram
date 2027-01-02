"""Offline tests for scripts/inner.py and its read-only integration with group.py."""
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inner
from transport import Failure
from test_group import Clock, MockBot
from group import Group

CST = dt.timezone(dt.timedelta(hours=8))


def ts(y, m, d, hh=12, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=CST).timestamp()


class InnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mood_fade_mind_cap_clear_and_legacy_migration(self):
        t0 = ts(2027, 1, 10, 14, 0)
        # Legacy mood.json migrates seamlessly on read
        (self.root / 'mood.json').write_text(
            json.dumps({'mood': {'text': '旧情绪还在', 'at': int(t0 - 600), 'expires_at': int(t0 + 3600)}, 'on_mind': []}),
            'utf8',
        )
        p0 = inner.peek(self.root, now=t0)
        self.assertIn('旧情绪还在', p0['my_mood'])
        self.assertIn('10分钟前', p0['my_mood'])

        # Set mood + add 4 on_mind items -> capped cleanly at MAX_MIND (3)
        res = inner.run(self.root, 'mood', {'text': '刚刷到好看的裙子心情很好', 'hours': 2, 'add_mind': '小事1'}, now=t0)
        self.assertEqual(res['status'], 'ok')
        self.assertIn('刚刚', res['my_mood'])
        inner.run(self.root, 'mood', {'add_mind': '小事2', 'mind_hours': 24}, now=t0)
        inner.run(self.root, 'mood', {'add_mind': '小事3', 'mind_hours': 24}, now=t0)
        r4 = inner.run(self.root, 'mood', {'add_mind': '小事4', 'mind_hours': 24}, now=t0)
        self.assertEqual(r4['on_mind'], ['小事2', '小事3', '小事4'])

        # Mark one done
        r5 = inner.run(self.root, 'mood', {'done_mind': '小事3'}, now=t0)
        self.assertEqual(r5['on_mind'], ['小事2', '小事4'])

        # 3 hours later: 2h mood fades naturally, 24h mind items remain
        p_later = inner.peek(self.root, now=t0 + 3 * 3600)
        self.assertNotIn('my_mood', p_later)
        self.assertEqual(p_later['on_mind'], ['小事2', '小事4'])

        # Explicit clear wipes both
        self.assertEqual(inner.run(self.root, 'mood', {'clear': True}, now=t0)['status'], 'cleared')
        self.assertEqual(inner.peek(self.root, now=t0), {})

    def test_diary_write_read_filter_and_search(self):
        t1 = ts(2027, 1, 10, 21, 30)
        t2 = ts(2027, 1, 11, 9, 15)
        w1 = inner.run(self.root, 'diary-write', {'text': '今天聊得很开心，记一笔小秘密'}, now=t1)
        w2 = inner.run(self.root, 'diary-write', {'text': '早上阳光真不错，想看猫咪视频'}, now=t2)
        self.assertEqual(w1['date'], '2027-01-10')
        self.assertEqual(w2['date'], '2027-01-11')
        self.assertTrue(Path(w1['file']).is_file())

        all_d = inner.run(self.root, 'diary-read', {'days': 7}, now=t2)
        self.assertEqual([e['date'] for e in all_d['entries']], ['2027-01-11', '2027-01-10'])

        by_day = inner.run(self.root, 'diary-read', {'date': '2027-01-10'}, now=t2)
        self.assertEqual(len(by_day['entries']), 1)
        self.assertIn('[21:30]', by_day['entries'][0]['lines'][0])

        by_q = inner.run(self.root, 'diary-read', {'query': '猫咪'}, now=t2)
        self.assertEqual(len(by_q['entries']), 1)
        self.assertEqual(by_q['entries'][0]['date'], '2027-01-11')

    def test_dates_upcoming_today_tomorrow_and_repeats(self):
        t_today = ts(2027, 5, 19, 10, 0)
        # One-shot tomorrow, yearly today, monthly tomorrow, far-away date (hidden!)
        d1 = inner.run(self.root, 'date-add', {'title': '约好看电影', 'date': '2027-05-20'}, now=t_today)
        inner.run(self.root, 'date-add', {'title': '周年纪念', 'date': '2025-05-19', 'repeat': 'yearly'}, now=t_today)
        inner.run(self.root, 'date-add', {'title': '月度小聚', 'date': '2026-01-20', 'repeat': 'monthly'}, now=t_today)
        inner.run(self.root, 'date-add', {'title': '很久以后的事', 'date': '2027-12-25'}, now=t_today)

        p = inner.peek(self.root, now=t_today)
        self.assertEqual(p['upcoming_dates'], ['明天：约好看电影', '今天：周年纪念', '明天：月度小聚'])

        # Two days earlier: none of them fire
        self.assertNotIn('upcoming_dates', inner.peek(self.root, now=ts(2027, 5, 17, 10, 0)))

        # Delete by id and verify removal
        dl = inner.run(self.root, 'date-del', {'id': d1['item']['id']}, now=t_today)
        self.assertEqual(dl['removed'], 1)
        lst = inner.run(self.root, 'date-list', {}, now=t_today)
        self.assertEqual(len(lst['items']), 3)
        self.assertNotIn('明天：约好看电影', lst['upcoming'])

        # Invalid date rejected
        with self.assertRaisesRegex(Failure, 'invalid_config'):
            inner.run(self.root, 'date-add', {'title': '坏日期', 'date': '2027-02-30'}, now=t_today)

    def test_bonds_fade_and_lore_manage(self):
        t0 = ts(2027, 2, 1, 12, 0)
        b1 = inner.run(self.root, 'bond-set', {'who': '大姐', 'text': '刚才嘴硬但其实在护着我', 'hours': 24}, now=t0)
        self.assertEqual(b1['bonds']['大姐'], '刚才嘴硬但其实在护着我')
        inner.run(self.root, 'bond-set', {'who': '三妹', 'text': '刚又冒了一句可爱傻话', 'hours': 72}, now=t0)

        # After 30h, 24h bond fades, 72h stays
        bl = inner.run(self.root, 'bond-list', {}, now=t0 + 30 * 3600)
        self.assertNotIn('大姐', bl['bonds'])
        self.assertIn('三妹', bl['bonds'])
        # Empty text clears immediately
        bl2 = inner.run(self.root, 'bond-set', {'who': '三妹', 'text': ''}, now=t0 + 30 * 3600)
        self.assertEqual(bl2['bonds'], {})

        # Lore add / search / cap 20 / delete
        for i in range(22):
            inner.run(self.root, 'lore-add', {'text': f'专属暗号第{i}号'}, now=t0 + i)
        all_lore = inner.run(self.root, 'lore-list', {}, now=t0 + 30)
        self.assertEqual(all_lore['count'], inner.MAX_LORE)
        q_lore = inner.run(self.root, 'lore-list', {'query': '第21号'}, now=t0 + 30)
        self.assertEqual(q_lore['count'], 1)
        rm = inner.run(self.root, 'lore-del', {'text': '第21号'}, now=t0 + 30)
        self.assertEqual(rm['removed'], 1)

    def test_wander_interests_rabbit_hole_and_dedup_cap(self):
        t0 = ts(2027, 3, 1, 15, 0)
        ws = inner.run(self.root, 'wander-set', {
            'interests': ['薄纱透光插画', '日常小狗', '夜景摄影'],
            'rabbit_hole': '顺着某位插画师主页看她的草图合集',
        }, now=t0)
        self.assertEqual(len(ws['interests']), 3)

        # Add 130 unique URLs across batches -> capped cleanly at MAX_SEEN_URLS (120)
        for batch in range(7):
            urls = [f'https://x.com/u/status/{batch * 20 + i}' for i in range(20)]
            inner.run(self.root, 'wander-log', {
                'seen_urls': urls,
                'seed': '薄纱透光插画',
                'rabbit_hole': '继续翻她去年冬季的系列图',
            }, now=t0 + batch * 60)

        nxt = inner.run(self.root, 'wander-next', {}, now=t0 + 600)
        self.assertEqual(nxt['seen_count'], inner.MAX_SEEN_URLS)
        self.assertEqual(nxt['rabbit_hole'], '继续翻她去年冬季的系列图')
        # Avoids picking the exact same seed just used when alternatives exist
        self.assertIn(nxt['suggested_seed'], ('日常小狗', '夜景摄影'))
        self.assertEqual(len(nxt['recent_seen']), 15)

        # peek(include_wander=False) hides wander_clue; include_wander=True surfaces it
        self.assertNotIn('wander_clue', inner.peek(self.root, now=t0 + 600, include_wander=False))
        self.assertEqual(inner.peek(self.root, now=t0 + 600, include_wander=True)['wander_clue'], '继续翻她去年冬季的系列图')

        # show returns complete summary
        sh = inner.run(self.root, 'show', {}, now=t0 + 600)
        self.assertEqual(sh['status'], 'ok')
        self.assertEqual(sh['wander_seen_count'], inner.MAX_SEEN_URLS)
        self.assertEqual(sh['wander_interests'], ['薄纱透光插画', '日常小狗', '夜景摄影'])

    def test_group_wait_surfaces_upcoming_dates_and_idle_wander_clue(self):
        c = Clock()
        c.t = ts(2027, 6, 1, 16, 0)
        api = MockBot(c)
        g = Group(self.root, api, clock=c, delay=lambda lo, hi: 0)
        g.setup(dict(chat_id=-100, names=['小蓝'], min_seconds=0, max_seconds=0))

        # Empty inner state adds ZERO extra keys
        idle_empty = g.wait(5)
        self.assertEqual(idle_empty['status'], 'idle')
        self.assertNotIn('my_mood', idle_empty)
        self.assertNotIn('upcoming_dates', idle_empty)
        self.assertNotIn('wander_clue', idle_empty)

        # Add upcoming date + wander rabbit_hole
        inner.run(self.root, 'date-add', {'title': '一起吃火锅', 'date': '2027-06-02'}, now=c.t)
        inner.run(self.root, 'wander-set', {'rabbit_hole': '接着翻刚才那只布偶猫博主'}, now=c.t)

        # Regular message wait shows upcoming_dates but NOT wander_clue (keeps active chat clean!)
        api.receive('下午好呀')
        v = g.wait(30)
        self.assertEqual(v['status'], 'message')
        self.assertEqual(v['upcoming_dates'], ['明天：一起吃火锅'])
        self.assertNotIn('wander_clue', v)
        self.assertEqual(g.decide(dict(ticket=v['ticket'], text='下午好'))['status'], 'sent')

        # Idle wait surfaces BOTH upcoming_dates AND wander_clue + can_speak free ticket
        idle_full = g.wait(5)
        self.assertEqual(idle_full['status'], 'idle')
        self.assertEqual(idle_full['upcoming_dates'], ['明天：一起吃火锅'])
        self.assertEqual(idle_full['wander_clue'], '接着翻刚才那只布偶猫博主')
        self.assertTrue(idle_full['can_speak'])

    def test_thought_chain_focus_next_wait_and_day_night_span(self):
        from group import idle_span
        t_day = ts(2027, 6, 10, 15, 0)
        t_night = ts(2027, 6, 11, 3, 30)

        # Rolling thought chain capped at 5 + done removal + 2h freshness threshold on message vs 3 on idle
        for i in range(6):
            inner.run(self.root, 'think', {'text': f'念头编号{i}', 'hours': 24}, now=t_day + i * 60)
        th = inner.run(self.root, 'think', {}, now=t_day + 600)
        self.assertEqual(len(th['thoughts']), 5)
        self.assertFalse(any('念头编号0' in x for x in th['thoughts']))
        inner.run(self.root, 'think', {'done': '念头编号3'}, now=t_day + 600)

        # Multi-day focus capped at 2
        inner.run(self.root, 'focus', {'add': '攒一套透光薄纱表情包'}, now=t_day)
        inner.run(self.root, 'focus', {'add': '研究复古黑金旗袍配饰'}, now=t_day)
        f3 = inner.run(self.root, 'focus', {'add': '挖宝藏夜景摄影师'}, now=t_day)
        self.assertEqual(f3['focus'], ['研究复古黑金旗袍配饰', '挖宝藏夜景摄影师'])

        # Fresh (<2h) message peek shows single recent_thought; stale (>2h) hides it
        p_fresh = inner.peek(self.root, now=t_day + 1800, include_idle=False)
        self.assertIn('念头编号5', p_fresh['recent_thought'])
        self.assertNotIn('focus', p_fresh)
        p_stale = inner.peek(self.root, now=t_day + 3 * 3600, include_idle=False)
        self.assertNotIn('recent_thought', p_stale)

        # Idle peek still shows up to 3 recent_thoughts + focus
        p_idle = inner.peek(self.root, now=t_day + 3 * 3600, include_idle=True)
        self.assertEqual(len(p_idle['recent_thoughts']), 3)
        self.assertEqual(p_idle['focus'], ['研究复古黑金旗袍配饰', '挖宝藏夜景摄影师'])

        # Self-paced next_wait consumed one-shot; day vs late-night idle_span
        inner.run(self.root, 'think', {'text': '等十分钟看回不回', 'next_wait': 12}, now=t_day)
        self.assertEqual(idle_span(self.root, now=t_day + 60), 720)
        # Second call falls back to daytime 1500..3000s
        day_s = idle_span(self.root, now=t_day + 60)
        self.assertTrue(1500 <= day_s <= 3000)
        # Late night (03:30 CST) stretches to 2880..3000s
        night_s = idle_span(self.root, now=t_night)
        self.assertTrue(2880 <= night_s <= 3000)

    def test_associative_recall_memory_spark_and_owner_rhythm(self):
        from group import append_history, owner_usually_active_now
        t0 = ts(2027, 7, 10, 21, 0)
        inner.run(self.root, 'lore-add', {'text': '黑底金龙旗袍是最压得住场的战袍'}, now=t0)
        inner.run(self.root, 'bond-set', {'who': '大姐', 'text': '嘴硬心软爱吃醋'}, now=t0)
        inner.run(self.root, 'diary-write', {'text': '今天翻到一个画珍珠蝶的超绝画师，想存图做贴纸'}, now=t0)

        # Generic filler triggers ZERO false positives
        self.assertEqual(inner.recall(self.root, ['老公今天怎么这么可爱哈哈哈'], now=t0), [])
        # Specific keyword recalls lore & diary
        hits1 = inner.recall(self.root, ['今晚要不要看看旗袍图'], now=t0)
        self.assertTrue(any('黑底金龙' in h for h in hits1))
        hits2 = inner.recall(self.root, ['那个珍珠蝶画师太绝了'], now=t0)
        self.assertTrue(any('珍珠蝶' in h for h in hits2))

        # Memory spark with prob=1.0 returns a real item, avoids immediate repeat, and does not create inner.json
        fresh_root = Path(self.tmp.name) / 'spark_only'
        fresh_root.mkdir()
        sp0 = inner.memory_spark(fresh_root, now=t0, saved_items=[{'id': 'pic-1', 'note': '仅收藏不写手账'}], prob=1.0)
        self.assertIn('pic-1', sp0)
        self.assertFalse((fresh_root / 'inner.json').exists())
        sp1 = inner.memory_spark(self.root, now=t0, saved_items=[{'id': 'pic-1234', 'note': '发光纱裙神图'}], prob=1.0)
        sp2 = inner.memory_spark(self.root, now=t0, saved_items=[{'id': 'pic-1234', 'note': '发光纱裙神图'}], prob=1.0)
        self.assertIsNotNone(sp1)
        self.assertNotEqual(sp1, sp2)

        # Owner rhythm: 4 prior days active around 21:00 CST -> day 5 quiet 2.5h at 21:00 triggers True
        for d in (6, 7, 8, 9):
            append_history(self.root, [dict(id=d, date=int(ts(2027, 7, d, 21, 15)), sender_id=501, name='主人', bot=False, text='晚安')])
        s = {'owner_id': 501, 'last_owner_msg': int(t0 - 9000)}
        self.assertTrue(owner_usually_active_now(self.root, s, now=t0))
        # At 04:00 CST (late night) -> False
        self.assertFalse(owner_usually_active_now(self.root, s, now=ts(2027, 7, 11, 4, 0)))

        # End-to-end wait() surfaces recalled on matching message and late_night on 03:30 idle
        c = Clock()
        c.t = t0
        api = MockBot(c)
        g = Group(self.root, api, clock=c, delay=lambda lo, hi: 0)
        g.setup(dict(chat_id=-100, names=['小蓝'], min_seconds=0, max_seconds=0, owner_id=501))
        api.receive('最近迷上复古旗袍了', **{'from': dict(id=501, is_bot=False, first_name='主人')})
        v = g.wait(30)
        self.assertTrue(any('黑底金龙' in x for x in v.get('recalled', [])))
        self.assertEqual(g.decide(dict(ticket=v['ticket'], skip=True))['status'], 'skipped')
        c.t = ts(2027, 7, 11, 3, 30)
        idle_n = g.wait(5)
        self.assertTrue(idle_n.get('late_night'))
        self.assertNotIn('memory_spark', idle_n)

        # Archive recall: ~/memory/archive-YYYY-MM.md automatically recalled in group chat!
        ws_home = Path(self.tmp.name) / 'fakehome'
        ws_root = ws_home / 'workspace' / 'muse-telegram-data'
        ws_root.mkdir(parents=True)
        arch_dir = ws_home / 'memory'
        arch_dir.mkdir(parents=True)
        (arch_dir / 'archive-2027-06.md').write_text(
            '# 归档\n## 2027-06-15 · 旧事\n- 曾经在海边看过粉紫色落日还录了海浪声\n', 'utf8',
        )
        arch_hits = inner.recall(ws_root, ['突然好想看海边粉紫色落日'], now=t0)
        self.assertTrue(any('[归档 2027-06]' in h and '粉紫色落日' in h for h in arch_hits))

        # Daily proposal reminder: fires once on Day 1, silent same day, fires again on Day 2!
        from group import growth_proposal_info
        gdir = self.root / 'growth'
        gdir.mkdir(exist_ok=True)
        (gdir / 'state.json').write_text(json.dumps(dict(proposal=dict(id='p1', key='k', line='我喜欢海。', reason='r'))), 'utf8')
        d1 = ts(2027, 7, 12, 10, 0)
        d2 = ts(2027, 7, 13, 10, 0)
        self.assertIsNotNone(growth_proposal_info(self.root, mark_daytime=True, now=d1))
        self.assertIsNone(growth_proposal_info(self.root, mark_daytime=True, now=d1 + 3600))
        self.assertIsNotNone(growth_proposal_info(self.root, mark_daytime=True, now=d2))


if __name__ == '__main__':
    unittest.main()
