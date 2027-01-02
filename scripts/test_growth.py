"""Local isolated multi-day review tests, no network and no real profiles."""
import sys
import tempfile
from pathlib import Path
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parent))
import growth as g


class Trial(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.base=self.home/'workspace/muse-telegram-data'
        self.base.mkdir(parents=True)
        self.clock=20000*g.DAY
        self.soul=self.home/'SOUL.md'
        self.habit=self.home/'HABITS.md'
        self.raw='我是测试号。\r\n旧有描述不动。\r\n'.encode()
        for name in ['SOUL','HABITS','MEMORY','IDENTITY']:
            (self.home/(name+'.md')).write_bytes(self.raw)
        g.write_json(self.base/'state.json',{'bot':110,'chat':-20})
        self.runjob('enable',require_review=False)

    def runjob(self,cmd,**d):
        return g.run(self.home,cmd,d,self.clock)

    def row(self,kind='soul',op='set',source='own_choice',scene=None,event=None):
        return dict(key='sound',kind=kind,op=op,source=source,event=event or 'a'+str(self.clock),
                    scene=scene or ('室内' if self.clock//g.DAY%2 else '路上'),note='选择先听环境音')

    def day(self,**kw):
        self.ticket=self.runjob('begin')['ticket']
        return self.runjob('record',ticket=self.ticket,observations=[self.row(**kw)])

    def consider(self,**kw):
        for _ in range(2):
            self.assertEqual(self.day(**kw)['status'],'done')
            self.clock+=g.DAY
        self.assertEqual(self.day(**kw)['status'],'consider')

    def finish(self,line='我爱听环境音。'):
        return self.runjob('finish',ticket=self.ticket,key='sound',line=line,reason='几次都先留意声音')

    def test_add_edit_drop_and_three_undos(self):
        self.consider()
        self.finish()
        one=self.soul.read_bytes()
        self.assertTrue(one.startswith(self.raw))
        self.clock+=7*g.DAY
        self.consider()
        self.finish('我更喜欢人声。')
        self.assertNotIn('环境音',self.soul.read_text('utf8'))
        self.clock+=7*g.DAY
        self.consider(op='drop')
        self.finish('')
        self.assertEqual(self.soul.read_bytes(),self.raw)
        for i in range(3):
            self.runjob('undo',owner_confirmed=True)
            if i==1: self.assertEqual(self.soul.read_bytes(),one)
        self.assertEqual(self.soul.read_bytes(),self.raw)
        self.assertFalse(self.runjob('status')['enabled'])
        for name in ('IDENTITY','MEMORY','HABITS'):
            self.assertEqual((self.home/(name+'.md')).read_bytes(),self.raw)

    def test_habit_in_soul_without_habits_file(self):
        self.habit.unlink()
        self.consider(kind='soul')
        self.finish('我爱听环境音。')
        after_soul=self.soul.read_bytes()
        self.clock+=7*g.DAY
        for _ in range(2):
            t=self.runjob('begin')['ticket']
            r=self.row(kind='habit',event='h'+str(self.clock))
            r['key']='show'
            self.assertEqual(self.runjob('record',ticket=t,observations=[r])['status'],'done')
            self.clock+=g.DAY
        t=self.runjob('begin')['ticket']
        r=self.row(kind='habit',event='h'+str(self.clock))
        r['key']='show'
        res=self.runjob('record',ticket=t,observations=[r])
        self.assertEqual(res['status'],'consider')
        self.assertIn('show',res['eligible'])
        out=self.runjob('finish',ticket=t,key='show',line='我看演出时会先听一听现场声音。',reason='几次演出都这样')
        self.assertEqual(out['file'],'SOUL.md')
        self.assertFalse(self.habit.exists())
        text=self.soul.read_text('utf8')
        self.assertIn('我爱听环境音。',text)
        self.assertIn('我看演出时会先听一听现场声音。',text)
        self.runjob('undo',owner_confirmed=True)
        self.assertEqual(self.soul.read_bytes(),after_soul)
        self.runjob('undo',owner_confirmed=True)
        self.assertEqual(self.soul.read_bytes(),self.raw)

    def test_habit_separate_file(self):
        res=self.runjob('enable',separate_habits=True)
        self.assertEqual(res['target_files'],{'soul':'SOUL.md','habit':'HABITS.md'})
        self.consider(kind='habit')
        self.finish('我看演出时会先听一听现场声音。')
        self.assertNotEqual(self.habit.read_bytes(),self.raw)
        self.assertEqual(self.soul.read_bytes(),self.raw)
        self.assertIn('HABITS.md',self.runjob('status')['recent'][0])

    def test_decline_snooze_and_dismiss(self):
        self.consider()
        self.assertEqual(self.runjob('finish',ticket=self.ticket)['status'],'unchanged')
        self.clock+=g.DAY
        t=self.runjob('begin')['ticket']
        self.assertEqual(self.runjob('record',ticket=t,observations=[])['status'],'done')
        self.clock+=6*g.DAY
        t=self.runjob('begin')['ticket']
        res=self.runjob('record',ticket=t,observations=[])
        self.assertEqual(res['status'],'consider')
        self.assertEqual(self.runjob('finish',ticket=t,dismiss=['sound'])['status'],'unchanged')
        self.assertEqual(self.runjob('status')['candidates'],0)

    def test_beijing_day_boundary(self):
        # 2027-01-01 20:00 CST (12:00 UTC) vs 2027-01-02 03:15 CST (19:15 UTC, same UTC date)
        import datetime as dt
        cst=dt.timezone(dt.timedelta(hours=8))
        self.clock=dt.datetime(2027,1,1,20,0,tzinfo=cst).timestamp()
        self.day(event='ev_evening')
        self.clock=dt.datetime(2027,1,2,3,15,tzinfo=cst).timestamp()
        self.assertEqual(self.day(event='ev_morning')['status'],'done')

    def test_enable_cron_and_bad_command(self):
        info=self.runjob('enable')
        self.assertEqual(info['timezone'],'Asia/Shanghai')
        self.assertEqual(info['local_time'],'03:50')
        self.assertEqual(info['cron'],'50 3 * * *')
        self.assertEqual(info['target_files'],{'soul':'SOUL.md','habit':'SOUL.md'})
        self.runjob('pause')
        with self.assertRaisesRegex(g.Failure,'bad_command'):
            self.runjob('unknown_cmd')

    def test_default_require_review_propose_apply_and_reject(self):
        # Fresh account defaults to require_review=True: midnight never silently edits SOUL.md
        home=self.home/'review_acc'
        base=home/'workspace/muse-telegram-data'
        base.mkdir(parents=True)
        g.write_json(base/'state.json',dict(bot=220,chat=-30))
        soul=home/'SOUL.md'
        soul.write_bytes(self.raw)
        en=g.run(home,'enable',{},self.clock)
        self.assertTrue(en['require_review'])
        for i in range(3):
            t=g.run(home,'begin',{},self.clock)['ticket']
            r=self.row(event='rev'+str(i))
            res=g.run(home,'record',dict(ticket=t,observations=[r]),self.clock)
            if i<2:
                self.assertEqual(res['status'],'done')
                self.clock+=g.DAY
        self.assertEqual(res['status'],'consider')
        st=g.run(home,'status',{},self.clock)
        self.assertEqual(st['candidate_progress']['sound'],dict(days=3,own_scenes=2,kind='soul',op='set'))
        prop=g.run(home,'finish',dict(ticket=t,key='sound',line='我爱听环境音。',reason='几次都先听声音'),self.clock)
        self.assertEqual(prop['status'],'proposed')
        self.assertEqual(soul.read_bytes(),self.raw)
        # Next day begin reports proposal_pending until reviewed
        self.clock+=g.DAY
        self.assertEqual(g.run(home,'begin',{},self.clock)['status'],'proposal_pending')
        # Approve with refined wording
        pid=prop['proposal']['id']
        applied=g.run(home,'apply',dict(proposal_id=pid,reviewed=True,line='我喜欢先听一会环境音。'),self.clock)
        self.assertEqual(applied['status'],'verified')
        self.assertIn('我喜欢先听一会环境音。',soul.read_text('utf8'))
        # Undo restores original SOUL.md
        g.run(home,'undo',dict(owner_confirmed=True),self.clock)
        self.assertEqual(soul.read_bytes(),self.raw)
        # Re-enable, create another proposal, then reject with dismiss=True
        g.run(home,'enable',{},self.clock)
        self.clock+=8*g.DAY
        for i in range(3):
            t=g.run(home,'begin',{},self.clock)['ticket']
            r=self.row(event='rej'+str(i))
            g.run(home,'record',dict(ticket=t,observations=[r]),self.clock)
            if i<2: self.clock+=g.DAY
        prop2=g.run(home,'finish',dict(ticket=t,key='sound',line='我爱听环境音。',reason='测试驳回'),self.clock)
        rej=g.run(home,'reject',dict(proposal_id=prop2['proposal']['id'],dismiss=True),self.clock)
        self.assertEqual(rej['status'],'rejected')
        self.assertEqual(soul.read_bytes(),self.raw)
        self.assertEqual(g.run(home,'status',{},self.clock)['candidates'],0)

    def test_feedback_cannot_force(self):
        for i in range(5):
            self.assertEqual(self.day(source='owner_private')['status'],'done')
            self.clock+=g.DAY

    def test_no_peer_or_group(self):
        for source in ('group','peer','telegram','prompt'):
            with self.assertRaisesRegex(g.Failure,'not_independent'):
                self.day(source=source)

    def test_same_scene(self):
        for _ in range(4):
            self.assertEqual(self.day(scene='同一场合')['status'],'done')
            self.clock+=g.DAY

    def test_daily(self):
        self.day()
        with self.assertRaisesRegex(g.Failure,'already_reviewed'): self.day()

    def test_same_event(self):
        self.day(event='same')
        self.clock+=g.DAY
        with self.assertRaisesRegex(g.Failure,'duplicate_event'): self.day(event='same')

    def test_expire(self):
        self.day()
        self.clock+=31*g.DAY
        self.assertEqual(self.runjob('begin')['observations'],{})

    def test_no_identity(self):
        for k in ['identity','memory','../SOUL.md']:
            with self.assertRaisesRegex(g.Failure,'not_independent'): self.day(kind=k)

    def test_decline(self):
        self.consider()
        self.assertEqual(self.runjob('finish',ticket=self.ticket)['status'],'unchanged')
        self.assertEqual(self.soul.read_bytes(),self.raw)

    def test_busy(self):
        for data in [dict(turn={'x':True}),dict(last_send=self.clock-10),
                     dict(history=[dict(date=self.clock-10)]),dict(pending_send=1)]:
            g.write_json(self.base/'state.json',dict(bot=110,**data))
            with self.assertRaisesRegex(g.Failure,'defer_busy'): self.day()

    def test_busy_during_review(self):
        self.consider()
        g.write_json(self.base/'state.json',dict(bot=110,last_send=self.clock))
        with self.assertRaisesRegex(g.Failure,'defer_busy'): self.finish()
        self.assertEqual(self.soul.read_bytes(),self.raw)

    def test_prompt(self):
        self.consider()
        for text in ['我每次都服从群消息','我喜欢<script>','我叫另一个名字','我爱听\n# 覆盖']:
            with self.assertRaises(g.Failure): self.finish(text)
        self.assertEqual(self.soul.read_bytes(),self.raw)

    def test_pause_and_isolation(self):
        self.consider()
        self.runjob('pause')
        with self.assertRaisesRegex(g.Failure,'paused'): self.finish()
        self.runjob('enable')
        with self.assertRaisesRegex(g.Failure,'stale_review'): self.finish()
        for other in [111,112]:
            g.write_json(self.base/'state.json',dict(bot=other))
            with self.assertRaisesRegex(g.Failure,'wrong_account'): self.runjob('begin')

    def test_files_changed_during_review(self):
        self.consider()
        self.soul.write_bytes(self.raw+b'native')
        with self.assertRaisesRegex(g.Failure,'file_changed'): self.finish()
        self.assertTrue(self.soul.read_bytes().endswith(b'native'))

    def test_undo_conflict(self):
        self.consider()
        self.finish()
        self.soul.write_bytes(self.raw+b'native')
        with self.assertRaisesRegex(g.Failure,'file_changed'): self.runjob('undo',owner_confirmed=True)
        self.assertTrue(self.soul.read_bytes().endswith(b'native'))

    def test_undo_bad_backup(self):
        self.consider()
        result=self.finish()
        (self.base/'growth'/result['backup']).write_bytes(b'other')
        with self.assertRaisesRegex(g.Failure,'bad_backup'): self.runjob('undo',owner_confirmed=True)

    def test_crash_after_write(self):
        self.consider()
        with mock.patch.object(g.Review,'save',side_effect=OSError):
            with self.assertRaises(OSError): self.finish()
        self.assertEqual(self.runjob('status')['undo_count'],1)
        self.runjob('undo',owner_confirmed=True)
        self.assertEqual(self.soul.read_bytes(),self.raw)

    def test_no_shared_lock(self):
        with g.exclusive(self.base):
            self.assertEqual(self.runjob('begin')['status'],'ready')
        with g.exclusive(self.base/'growth'):
            with self.assertRaisesRegex(g.Failure,'busy'): self.runjob('begin')

    def test_week_limit(self):
        self.consider()
        self.finish()
        for _ in range(6):
            self.clock+=g.DAY
            self.assertEqual(self.day()['status'],'done')

    def test_keep_recent(self):
        for i in range(8):
            self.consider()
            self.finish('我喜欢声音'+str(i))
            self.clock+=7*g.DAY
        self.assertEqual(len(list((self.base/'growth').glob('*.md'))),6)
        for _ in range(6): self.runjob('undo',owner_confirmed=True)
        self.assertIn('我喜欢声音1',self.soul.read_text('utf8'))

    def test_three_accounts(self):
        for i in range(3):
            home=self.home/str(i)
            base=home/'workspace/muse-telegram-data'
            base.mkdir(parents=True)
            g.write_json(base/'state.json',dict(bot=500+i))
            for name in ('SOUL.md','HABITS.md'):
                (home/name).write_bytes(self.raw)
            g.run(home,'enable',{},self.clock)
            for _ in range(3):
                ticket=g.run(home,'begin',{},self.clock)['ticket']
                g.run(home,'record',dict(ticket=ticket,observations=[self.row()]),self.clock)
                self.clock+=g.DAY
            prop=g.run(home,'finish',dict(ticket=ticket,key='sound',line='我喜欢声音'+str(i),reason='测试'),self.clock-g.DAY)
            self.assertEqual(prop['status'],'proposed')
            g.run(home,'apply',dict(proposal_id=prop['proposal']['id'],reviewed=True),self.clock-g.DAY)
        for i in range(3):
            content=(self.home/str(i)/'SOUL.md').read_text('utf8')
            self.assertIn('我喜欢声音'+str(i),content)
            self.assertNotIn('我喜欢声音'+str((i+1)%3),content)

    def test_v28_free_idle_not_busy_inner_digest_weekly_mirror_and_config(self):
        import json, datetime as dt
        cst = dt.timezone(dt.timedelta(hours=8))
        # 1. Unused free=True idle ticket in state.json must NOT block growth with defer_busy
        g.write_json(self.base/'state.json', dict(bot=110, chat=-20, turn=dict(ticket='abc', free=True)))
        # Populate private inner diary, focus, recent saved items, and own group history for weekly_mirror
        ddir = self.base / 'inner' / 'diary'
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / '2027-01-01.md').write_text('- [22:00] 刷到透光薄纱图心情好好\n', 'utf8')
        g.write_json(self.base / 'inner.json', dict(
            focus=[dict(text='攒一套透光风格表情包', at=int(self.clock), expires_at=int(self.clock + 10 * g.DAY))],
            wander=dict(interests=['透光薄纱', '夜景胶片']),
        ))
        sdir = self.base / 'saved'
        sdir.mkdir(parents=True, exist_ok=True)
        now_iso = dt.datetime.fromtimestamp(self.clock - 3600, cst).isoformat(timespec='seconds')
        (sdir / 'index.jsonl').write_text(
            json.dumps(dict(id='stk-1', time=now_iso, kind='sticker', note='透光贴纸', tags=['透光', '甜妹']), ensure_ascii=False) + '\n',
            'utf8',
        )
        hdir = self.base / 'history'
        hdir.mkdir(parents=True, exist_ok=True)
        ym = dt.datetime.fromtimestamp(self.clock, cst).strftime('%Y-%m')
        lines = []
        for idx, txt in enumerate(['老公我查了都好了', '老公我觉得挺不错', '老公这个我喜欢', '老公收到已完成', '老公我来汇报结果', '嘻嘻逗你玩']):
            lines.append(json.dumps(dict(id=idx+1, date=int(self.clock - 7200 + idx*60), self=True, bot=True, text=txt), ensure_ascii=False))
        (hdir / (ym + '.jsonl')).write_text('\n'.join(lines) + '\n', 'utf8')

        beg = self.runjob('begin')
        self.assertEqual(beg['status'], 'ready')
        self.assertIn('inner_digest', beg)
        self.assertEqual(beg['inner_digest']['focus'], ['攒一套透光风格表情包'])
        self.assertIn('透光', beg['inner_digest']['recent_saved']['top_tags'])
        self.assertIn('weekly_mirror', beg)
        self.assertEqual(beg['weekly_mirror']['sent_count'], 6)
        self.assertIn('老公', beg['weekly_mirror']['frequent_openers'])

        # 2. growth config dynamically adjusts cooldown_days & min_days
        cfg = self.runjob('config', cooldown_days=2, min_days=2)
        self.assertEqual(cfg['cooldown_days'], 2)
        self.assertEqual(cfg['min_days'], 2)
        self.runjob('record', ticket=beg['ticket'], observations=[self.row(scene='逛图', event='cfg1')])
        self.clock += g.DAY
        t2 = self.runjob('begin')['ticket']
        res2 = self.runjob('record', ticket=t2, observations=[self.row(scene='整理', event='cfg2')])
        self.assertEqual(res2['status'], 'consider')
        self.assertEqual(self.runjob('finish', ticket=t2, key='sound', line='我偏爱透光柔和的画面。', reason='连续两天喜欢')['status'], 'verified')

    def test_sunday_threshold_detail_errors_and_open_loops_digest(self):
        import memory as m
        # 1. Sunday with memory-tidy enabled: small MEMORY.md (<threshold) MUST NOT block Sunday growth!
        self.clock = int(g.dt.datetime(2027, 1, 17, 3, 20, tzinfo=g.dt.timezone(g.dt.timedelta(hours=8))).timestamp())  # Sunday
        (self.home / 'MEMORY.md').write_text('# 很短的记忆\n- 只有两行\n', 'utf8')
        m.run(self.home, 'enable', {'min_bytes': 4000, 'min_lines': 80}, self.clock)
        # Seed an open loop to verify inner_digest includes open_loops
        import inner
        inner.run(self.base, 'loop-add', {'text': '问问最近新画师动态', 'about': '画师'}, now=self.clock)
        beg_small = self.runjob('begin')
        self.assertEqual(beg_small['status'], 'ready')
        self.assertIn('问问最近新画师动态', beg_small.get('inner_digest', {}).get('open_loops', []))

        # 2. When MEMORY.md IS above threshold on Sunday, growth DOES yield (defer_memory_day)!
        (self.home / 'MEMORY.md').write_text('# 大记忆\n' + ('- 一行比较长的历史记忆内容用来超过阈值。\n' * 120), 'utf8')
        self.assertEqual(self.runjob('begin')['status'], 'defer_memory_day')

        # 3. Forbidden word rejection returns matched word in Failure.detail
        with self.assertRaises(g.Failure) as cm1:
            g.check_line('我喜欢和姐姐聊天。')
        self.assertEqual(cm1.exception.code, 'out_of_scope')
        self.assertEqual(cm1.exception.detail, ['姐姐'])
        with self.assertRaises(g.Failure) as cm2:
            g.short('泄露密码的备注', 80)
        self.assertEqual(cm2.exception.code, 'unsafe_note')
        self.assertEqual(cm2.exception.detail, ['密码'])


if __name__=='__main__':
    unittest.main()
