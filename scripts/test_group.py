"""All Telegram requests, credentials and timers are simulated."""
import sys
import os
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from group import Group, Failure, exclusive, run, read, MAX_BOTS
from media import Metadata, safe_url
from transport import encode, Telegram


class Clock:
    t=100000
    def time(self): return self.t
    def sleep(self,seconds):
        assert seconds>=0
        self.t+=seconds


def sample_webp(w=512,h=512):
    # Valid RIFF WEBP VP8X header (30 bytes)
    wb=(w-1).to_bytes(3,'little')
    hb=(h-1).to_bytes(3,'little')
    body=b'VP8X'+(10).to_bytes(4,'little')+b'\x00\x00\x00\x00'+wb+hb
    return b'RIFF'+len(b'WEBP'+body).to_bytes(4,'little')+b'WEBP'+body


class MockBot:
    bot_id=96001
    hook=''
    def __init__(self,clock):
        self.c=clock
        self.events=[]
        self.sent=[]
        self.reactions=[]
        self.actions=[]
        self.deleted=[]
        self.edited=[]
        self.pinned=[]
        self.unpinned=[]
        self.uid=0
        self.errors=[]
        self.fail=None
        self.react_fail=None
        self.files=[]
    def receive(self,text,bot=False,chat=-100,**extras):
        self.uid+=1
        msg={'chat':{'type':'supergroup','id':chat},'message_id':self.uid,
             'date':int(self.c.time()),'text':text,'from':{'id':123,'is_bot':bot}}
        msg.update(extras)
        self.events.append({'message':msg,'update_id':self.uid})
    def receive_event(self,key,payload):
        self.uid+=1
        self.events.append({key:payload,'update_id':self.uid})
    def download(self,fid,limit):
        self.files.append(fid)
        return {'pic':b'\xff\xd8\xff123','note':b'OggS456',
                'pdf':b'%PDF-1.4\nhello','txt':'你好世界'.encode('utf-8'),
                'exe':b'MZ\x90\x00bad','vid':b'\x00\x00\x00\x18ftypmp42\x00\x00',
                'vthumb':b'\xff\xd8\xffvthumb','vstk':b'\x1a\x45\xdf\xa3webmdata',
                'CAACAgIAAxkBAAIBstatic1':sample_webp(512,512),
                'stk_thumb':b'\xff\xd8\xffthumb'}[fid]
    def __call__(self,method,fields=None,voice=None):
        if method=='getMe': return dict(id=self.bot_id,is_bot=True,username='A_Bot')
        if method=='getWebhookInfo': return dict(url=self.hook)
        if method=='getChat': return dict(type='supergroup',id=fields['chat_id'])
        if method=='getChatMember': return dict(status='member')
        if method=='getUpdates':
            if self.errors: raise Failure(self.errors.pop(0))
            events=[e for e in self.events if e['update_id']>=fields['offset']][:100]
            if not events: self.c.sleep(fields['timeout'])
            return events
        if method=='setMessageReaction':
            if self.react_fail: raise Failure(self.react_fail)
            self.reactions.append((fields['chat_id'],fields['message_id'],json.loads(fields['reaction'])))
            return True
        if method=='sendChatAction':
            self.actions.append((fields['chat_id'],fields['action'],fields.get('message_thread_id')))
            return True
        if method=='deleteMessage':
            self.deleted.append((fields['chat_id'],fields['message_id']))
            return True
        if method in ('editMessageText','editMessageCaption'):
            self.edited.append((method,fields))
            return {'message_id':fields['message_id']}
        if method=='pinChatMessage':
            self.pinned.append(fields)
            return True
        if method=='unpinChatMessage':
            self.unpinned.append(fields)
            return True
        if method=='sendMediaGroup':
            if self.fail: raise Failure(self.fail,6)
            self.sent.append((method,fields,voice))
            base=880+len(self.sent)*10
            return [{'message_id':base+i} for i in range(len(voice or []))]
        if method=='sendPoll':
            if self.fail: raise Failure(self.fail,6)
            self.sent.append((method,fields,voice))
            mid=880+len(self.sent)
            return {'message_id':mid,'poll':{'id':'poll_'+str(mid),'question':fields['question']}}
        if method=='stopPoll':
            self.sent.append((method,fields,voice))
            return {'question':'今晚玩啥','total_voter_count':2,
                    'options':[{'text':'看电影','voter_count':2},{'text':'打游戏','voter_count':0}]}
        if method=='getStickerSet':
            return dict(name=fields['name'],title='可爱猫猫包',stickers=[
                dict(file_id='CAACAgIAAxkBAAIBpack001',emoji='😂',is_animated=False,is_video=False),
                dict(file_id='CAACAgIAAxkBAAIBpack002',emoji='🥰',is_animated=False,is_video=False),
                dict(file_id='CAACAgIAAxkBAAIBpack003',emoji='😡',is_animated=True,is_video=False),
            ])
        if method in ('sendMessage','sendVoice','sendPhoto','sendVideo','sendAnimation','sendDocument','sendSticker'):
            if self.fail: raise Failure(self.fail,6)
            self.sent.append((method,fields,voice))
            return {'message_id':880+len(self.sent)}
        raise AssertionError(method)


class Cases(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.c=Clock()
        self.api=MockBot(self.c)
        self.g=Group(self.root,self.api,self.c,lambda a,b:b/10)
        self.g.setup({'chat_id':-100,'names':['小蓝']})

    def hear(self,text='有人吗',**args):
        self.api.receive(text,**args)
        return self.g.wait(50)['ticket']

    def answer(self,ticket,text='在呀',**kw):
        return self.g.decide(dict(ticket=ticket,text=text,**kw))

    def test_normal_and_restart(self):
        t=self.hear()
        self.assertEqual(self.c.t,100004)
        self.c.sleep(2)
        self.g=Group(self.root,self.api,self.c)
        self.assertEqual(self.answer(t)['status'],'sent')
        self.assertEqual(self.c.t,100006)
        self.assertEqual(self.answer(t)['status'],'stale')
        self.assertEqual(self.g.wait(5)['status'],'idle')
        self.assertEqual(len(self.api.sent),1)

    def test_new_during_delay(self):
        t=self.hear()
        self.api.receive('先别接')
        view=self.answer(t)
        self.assertEqual(view['status'],'changed')
        self.assertEqual(view['untrusted_messages'][-1]['text'],'先别接')
        self.assertEqual(self.answer(t,skip=True)['status'],'changed')
        self.assertEqual(self.answer(view['ticket'],skip=True)['status'],'skipped')
        self.assertFalse(self.api.sent)

    def test_latest_before_send(self):
        t=self.hear()
        self.c.sleep(10)
        self.api.receive('改成别的')
        v=self.answer(t)
        self.assertFalse(self.api.sent)
        self.answer(v['ticket'],'改好')
        self.assertEqual(self.c.t,100014)

    def test_mentions(self):
        self.answer(self.hear('小蓝 在吗'))
        self.assertEqual(self.c.t,100000)
        self.c.sleep(10)
        self.answer(self.hear('@a_bot'))
        self.assertEqual(self.c.t,100010)

    def test_single_consumer(self):
        with exclusive(self.root):
            self.assertTrue(run(self.root,'status',{})['busy'])
            with self.assertRaisesRegex(Failure,'busy'):
                run(self.root,'watch',{})
        self.assertFalse(run(self.root,'status',{})['busy'])

    def test_pause(self):
        t=self.hear()
        run(self.root,'pause',{})
        with self.assertRaisesRegex(Failure,'paused'): self.answer(t)
        self.assertFalse(self.api.sent)
        run(self.root,'resume',{})
        self.assertEqual(self.answer(t)['status'],'sent')

    def test_network(self):
        self.api.errors=['network_or_binding',502,429]
        self.hear()
        self.assertEqual(self.c.t,100018)
        self.api.errors=[409]
        with self.assertRaisesRegex(Failure,'409'): self.g.wait(50)

    def test_uncertain(self):
        t=self.hear()
        self.api.fail='network_or_binding'
        with self.assertRaisesRegex(Failure,'delivery_unknown'): self.answer(t)
        self.assertTrue(read(self.root)['pending_send'])
        with self.assertRaisesRegex(Failure,'delivery_unknown'): self.answer(t)
        run(self.root,'resolve',dict(verified=True))
        self.assertNotIn('turn',read(self.root))

    def test_429(self):
        t=self.hear()
        self.api.fail=429
        with self.assertRaisesRegex(Failure,'429'): self.answer(t)
        self.api.fail=None
        self.answer(t)
        self.assertEqual(self.c.t,100010)

    def test_hint_only(self):
        t=self.hear('我还是喜欢这个蓝色蝴蝶结')
        self.assertEqual(self.answer(t,'我还是喜欢这个蓝色蝴蝶结！')['status'],'similar')
        self.assertEqual(self.answer(t,'我还是喜欢这个蓝色蝴蝶结！')['status'],'sent')

    def test_common_opening(self):
        t=self.hear('好你去改，我陪她待着')
        self.assertEqual(self.answer(t,'好你去改，记得留着我的语音')['status'],'sent')

    def test_other_chat(self):
        self.api.receive('别的群',chat=-200,voice=dict(file_id='note'))
        self.api.receive('自己发的',**{'from':dict(id=self.api.bot_id,is_bot=True)})
        self.assertEqual(self.g.wait(5)['status'],'idle')
        self.assertFalse(self.api.files)
        self.assertNotIn('别的群',str(self.g.s))

    def test_loop(self):
        # Default max_bot_turns=0 (unlimited): 12 consecutive bot messages keep flowing and report bot_streak
        for i in range(12):
            self.api.receive('一起接龙'+str(i),bot=True)
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        self.assertEqual(v['status'],'message')
        self.assertEqual(v['bot_streak'],12)
        self.assertEqual(self.g.decide(dict(ticket=v['ticket'],skip=True))['status'],'skipped')
        # Optional explicit cap still works cleanly when configured
        self.g.configure({'max_bot_turns':5})
        self.g.s['bots']=0
        self.g.save()
        for i in range(5):
            self.api.receive('受限接龙',bot=True)
        self.assertEqual(self.g.wait(5)['status'],'idle')
        self.assertTrue(self.hear('别接了'))
        self.assertEqual(self.g.s['bots'],0)

    def test_media(self):
        self.api.receive('',photo=[dict(width=100,height=100,file_id='pic')])
        self.api.receive('',voice=dict(file_id='note'))
        rows=self.g.wait()['untrusted_messages']
        self.assertTrue(Path(rows[0]['local']).read_bytes().endswith(b'123'))
        self.assertTrue(Path(rows[1]['local']).read_bytes().endswith(b'456'))
        self.assertNotIn('_file',str(rows))

    def test_voice(self):
        t=self.hear()
        with self.assertRaisesRegex(Failure,'voice_name'): self.answer(t,voice='../other.ogg')
        (self.root/'out'/'test.ogg').write_bytes(b'OggS123')
        self.answer(t,voice='test.ogg')
        self.assertEqual(self.c.t,100004)
        self.assertEqual(self.api.sent[0][0],'sendVoice')
        self.assertEqual(self.api.sent[0][1]['caption'],'在呀')

    def test_setup(self):
        with tempfile.TemporaryDirectory() as path:
            g=Group(Path(path),self.api,self.c)
            pair=g.setup({})
            self.api.receive(pair['command'],bot=True,chat=-234)
            self.api.receive(pair['command'],chat=-987)
            self.assertEqual(g.wait()['chat_id'],-987)
            self.assertNotIn('pair',g.s)

    def test_invite(self):
        run(self.root,'invite',{})
        os.utime(self.g.invite,(self.c.t,self.c.t))
        v=self.g.wait(45)
        self.assertEqual(v['status'],'invited')
        self.answer(v['ticket'],'自己说一句')
        self.assertEqual(len(self.api.sent),1)

    def test_photo(self):
        t=self.hear()
        (self.root/'out'/'test.jpg').write_bytes(b'\xff\xd8\xff123')
        self.answer(t,photo='test.jpg',reply_to=1)
        method,fields,attachment=self.api.sent[0]
        self.assertEqual(method,'sendPhoto')
        self.assertIn(b'name="photo"',encode(fields,attachment)[0])
        self.assertEqual(json.loads(fields['reply_parameters'])['message_id'],1)

    def test_tts_during_interrupt(self):
        t=self.hear()
        def generate(root,text):
            self.api.receive('等一下')
            return '.ogg',b'OggS'
        with mock.patch('speech.generate',side_effect=generate):
            self.assertEqual(self.answer(t,speak=True)['status'],'changed')
        self.assertFalse(self.api.sent)

    def test_speech(self):
        from speech import generate
        (self.root/'voice.json').write_text(json.dumps({'who':'test','ssh_alias':'test','endpoint':'http://localhost:9001/speak'}))
        with mock.patch('speech.shutil.which',return_value='ffmpeg'),mock.patch('speech.subprocess.run') as proc:
            proc.side_effect=[mock.Mock(stdout=b'RIFF1234WAVE'),mock.Mock(stdout=b'OggS')]
            phrase='这句带有 "$()" 和换行\n符号'
            self.assertEqual(generate(self.root,phrase),('.ogg',b'OggS'))
            call=proc.call_args_list[0]
            self.assertNotIn(phrase,str(call.args))
            self.assertEqual(json.loads(call.kwargs['input'])['text'],phrase)

    def test_voice_not_wav(self):
        from speech import generate
        (self.root/'voice.json').write_text(json.dumps({'who':'test','ssh_alias':'test'}))
        with mock.patch('speech.shutil.which',return_value='ffmpeg'),mock.patch('speech.synthesize',return_value=b'error'):
            with self.assertRaisesRegex(Failure,'not_wav'): generate(self.root,'test')

    def test_configurable_target(self):
        from speech import destination,validate
        p=self.root/'test.conf'
        p.write_text("export VOICE_NODE='alice@audio.example'\n",encoding='utf8')
        config=dict(target_file=str(p),target_key='VOICE_NODE',port=2300,who='voice-A',
                    endpoint='http://127.0.0.1:9900/api/speech')
        self.assertEqual(destination(config),'alice@audio.example')
        with mock.patch('shutil.which',return_value='mock'):
            self.assertEqual(run(self.root,'voice-config',config)['status'],'voice_configured')
        self.assertNotIn('alice@',(self.root/'voice.json').read_text('utf8'))
        p.write_text('VOICE_NODE=$(false)',encoding='utf8')
        with self.assertRaisesRegex(Failure,'voice_target_missing'): validate(config)

    def test_local_voice_options(self):
        from speech import generate
        cfg=dict(mode='local',who='own-voice',who_field='speaker',text_field='prompt',
                 endpoint='http://127.0.0.1:3210/api')
        with mock.patch('shutil.which',return_value='mock'),mock.patch('speech.subprocess.run') as proc:
            run(self.root,'voice-config',cfg)
            proc.side_effect=[mock.Mock(stdout=b'RIFF1234WAVE'),mock.Mock(stdout=b'OggS')]
            generate(self.root,'hi')
            call=proc.call_args_list[0]
            self.assertEqual(call.args[0][0],'curl')
            self.assertIn(cfg['endpoint'],call.args[0])
            self.assertEqual(json.loads(call.kwargs['input']),dict(speaker='own-voice',prompt='hi'))

    def test_reply_address(self):
        self.answer(self.hear('你呢',reply_to_message={'message_id':7,'from':{'id':96001}}))
        self.assertEqual(self.c.t,100000)

    def test_zero_delay(self):
        self.assertEqual(run(self.root,'status',{})['delay'],[0,4])
        self.g.configure({'max_seconds':0,'min_seconds':0})
        self.answer(self.hear())
        self.assertEqual(self.c.t,100000)

    def test_watch_recovery(self):
        with mock.patch('group.Telegram',return_value=self.api), \
             mock.patch('group.time.time',side_effect=self.c.time), \
             mock.patch('group.time.sleep',side_effect=self.c.sleep):
            self.api.receive('test')
            self.assertEqual(run(self.root,'watch',{})['status'],'message')
            self.assertEqual(run(self.root,'watch',{})['status'],'recent')

    def test_hook(self):
        self.api.hook='private'
        with self.assertRaisesRegex(Failure,'webhook_active'): self.g.check()

    def test_stale(self):
        t=self.hear()
        self.c.sleep(181)
        self.assertEqual(self.answer(t)['status'],'stale')

    def test_preview(self):
        p=Metadata()
        p.feed('<meta property="og:description" content="hi"><title>fun</title>')
        self.assertEqual(p.info,{'description':'hi','title':'fun'})
        for url in ['file:///a','https://127.0.0.1','https://[::1]/a','https://localhost/a',
                    'https://test.local/a','https://www.douyin.com@local/a','http://example.com/a']:
            self.assertFalse(safe_url(url))
        self.assertTrue(safe_url('https://v.douyin.com/example'))
        self.assertTrue(safe_url('https://example.com/article'))
        self.assertTrue(safe_url('http://example.com/a',allow_http=True))

    def test_pair_clock_skew_and_whitespace(self):
        with tempfile.TemporaryDirectory() as path:
            g=Group(Path(path),self.api,self.c)
            pair=g.setup({})
            self.api.receive('  '+pair['command']+'  ',chat=-987,date=int(self.c.time())-5)
            self.assertEqual(g.wait()['chat_id'],-987)

    def test_max_bots_keeps_human_turn_context(self):
        self.g.configure({'max_bot_turns':5})
        self.g.save()
        self.api.receive('大家聊什么呢',bot=False)
        for i in range(5):
            self.api.receive('机器人第'+str(i),bot=True)
        view=self.g.wait(50)
        self.assertEqual(view['status'],'message')
        texts=[m['text'] for m in view['untrusted_messages']]
        self.assertIn('机器人第4',texts)

    def test_check_link_and_reply_verify_links(self):
        with exclusive(self.root):
            with mock.patch('group.check_links',return_value=[{'url':'https://example.com/ok','ok':True,'http_status':200,'reason':'ok'}]):
                res=run(self.root,'check-link',{'url':'https://example.com/ok'})
                self.assertEqual(res['status'],'ok')
                self.assertTrue(res['results'][0]['ok'])
        t=self.hear()
        with mock.patch('group.check_links',return_value=[{'url':'https://example.com/404','ok':False,'http_status':404,'reason':'not_found'}]):
            warn=self.answer(t,'看这个 https://example.com/404')
            self.assertEqual(warn['status'],'link_check')
            self.assertFalse(self.api.sent)
            sent=self.answer(t,'看这个 https://example.com/404',confirm_links=True)
            self.assertEqual(sent['status'],'sent')
            self.assertNotIn('link_preview_options',self.api.sent[-1][1])
        self.c.sleep(10)
        t2=self.hear('再来一条')
        self.answer(t2,'不显示预览',disable_preview=True)
        self.assertIn('link_preview_options',self.api.sent[-1][1])

    def test_photo_url_and_stage_photo_and_webp(self):
        webp=b'RIFF\x10\x00\x00\x00WEBPVP8 '
        t=self.hear()
        with mock.patch('group.fetch_photo',return_value=('.webp',webp)):
            res=self.answer(t,'',photo_url='https://example.com/pic.webp')
            self.assertEqual(res['status'],'sent')
            self.assertTrue(res['photo'])
            self.assertEqual(self.api.sent[-1][0],'sendPhoto')
            self.assertNotIn('caption',self.api.sent[-1][1])
        with exclusive(self.root):
            with mock.patch('group.fetch_photo',return_value=('.jpg',b'\xff\xd8\xff123')):
                staged=run(self.root,'stage-photo',{'url':'https://example.com/a.jpg'})
                self.assertEqual(staged['status'],'staged')
                fname=staged['photo']
        self.assertTrue((self.root/'out'/fname).is_file())
        self.c.sleep(10)
        t2=self.hear('再发一张')
        self.assertEqual(self.answer(t2,'看',photo=fname)['status'],'sent')
        self.assertFalse((self.root/'out'/fname).exists())
        with self.assertRaisesRegex(Failure,'photo_path_blocked'):
            run(self.root,'stage-photo',{'path':str(self.root/'state.json')})

    def test_stt_config_and_auto_transcript(self):
        cfg=dict(mode='local',endpoint='http://127.0.0.1:8768/v1/audio/transcriptions',format='multipart',language='zh')
        with mock.patch('shutil.which',return_value='curl'):
            self.assertEqual(run(self.root,'stt-config',cfg)['status'],'stt_configured')
        self.assertTrue(run(self.root,'status',{})['stt_ready'])
        with mock.patch('speech.transcribe',return_value='今晚吃火锅'):
            self.api.receive('',voice=dict(file_id='note'))
            rows=self.g.wait()['untrusted_messages']
            self.assertEqual(rows[-1]['transcript'],'今晚吃火锅')
        self.assertEqual(run(self.root,'stt-config',{'clear':True})['status'],'stt_cleared')
        self.assertFalse(run(self.root,'status',{})['stt_ready'])

    def test_resolve_without_pending_and_bad_identity(self):
        with self.assertRaisesRegex(Failure,'nothing_to_resolve'):
            run(self.root,'resolve',{'verified':True})
        cfg=dict(mode='ssh',ssh_alias='voice-node',endpoint='http://127.0.0.1:8767/tts',
                 who='voice-a',identity_file=str(self.root/'missing_key'))
        with mock.patch('shutil.which',return_value='mock'):
            with self.assertRaisesRegex(Failure,'voice_identity'):
                run(self.root,'voice-config',cfg)

    def test_media_ssrf_and_stt_transcribe(self):
        from media import check_link, fetch_photo
        from speech import transcribe
        with mock.patch('media.is_public_host',return_value=False):
            self.assertEqual(check_link('https://example.com/a')['reason'],'private_host')
            with self.assertRaisesRegex(Failure,'private_host'):
                fetch_photo('https://example.com/a.jpg')
        self.assertEqual(check_link('https://127.0.0.1/x')['reason'],'invalid_or_private_url')
        audio=self.root/'voice.ogg'
        audio.write_bytes(b'OggS12345')
        (self.root/'stt.json').write_text(json.dumps(dict(
            mode='local',endpoint='http://127.0.0.1:8768/v1/audio/transcriptions',
            format='multipart',language='zh')),'utf8')
        with mock.patch('speech.subprocess.run',return_value=mock.Mock(stdout='{"text":"听清了"}'.encode('utf8'))) as proc:
            self.assertEqual(transcribe(self.root,audio),'听清了')
            self.assertIn(b'OggS12345',proc.call_args.kwargs['input'])

    def test_document_auto_download(self):
        self.api.receive('看文档',document=dict(file_id='pdf',file_name='../../方案.pdf',mime_type='application/pdf'))
        self.api.receive('',document=dict(file_id='txt',file_name='notes.txt',mime_type='text/plain'))
        self.api.receive('',document=dict(file_id='exe',file_name='run.exe',mime_type='application/octet-stream'))
        rows=self.g.wait()['untrusted_messages']
        self.assertTrue(rows[0]['local'].endswith('.pdf'))
        self.assertEqual(rows[0]['file_name'],'方案.pdf')
        self.assertTrue(Path(rows[0]['local']).read_bytes().startswith(b'%PDF-'))
        self.assertTrue(rows[1]['local'].endswith('.txt'))
        self.assertEqual(rows[2]['local'],'unsupported')

    def test_save_photo_and_wav_stage_voice(self):
        t=self.hear()
        with mock.patch('group.fetch_photo',return_value=('.jpg',b'\xff\xd8\xff999')):
            res=self.answer(t,'逛X存图',photo_url='https://pbs.twimg.com/media/abc?format=jpg',save=True)
            self.assertEqual(res['status'],'sent')
            self.assertTrue(Path(res['saved']).is_file())
        self.c.sleep(10)
        t2=self.hear('发语音')
        (self.root/'out'/'raw.wav').write_bytes(b'RIFF1234WAVE')
        with mock.patch('speech.to_ogg',return_value=('.ogg',b'OggS999')):
            res2=self.answer(t2,'语音来了',voice='raw.wav')
            self.assertEqual(res2['status'],'sent')
            self.assertTrue(res2['voice'])
            self.assertEqual(self.api.sent[-1][0],'sendVoice')
            self.assertEqual(self.api.sent[-1][2],('.ogg',b'OggS999'))
        # stage-voice works lock-free and auto-cleans after send
        wav_src=Path(tempfile.gettempdir())/('muse_test_'+str(os.getpid())+'.wav')
        wav_src.write_bytes(b'RIFF1234WAVE')
        self.addCleanup(lambda: wav_src.unlink(missing_ok=True))
        with exclusive(self.root):
            with mock.patch('speech.to_ogg',return_value=('.ogg',b'OggS888')):
                st=run(self.root,'stage-voice',{'path':str(wav_src)})
                self.assertEqual(st['status'],'staged')
                vname=st['voice']
        self.c.sleep(10)
        t3=self.hear('再来一条')
        self.assertEqual(self.answer(t3,'自动清',voice=vname)['status'],'sent')
        self.assertFalse((self.root/'out'/vname).exists())

    def test_peek_version_and_disconnect_alerts(self):
        self.hear('姐姐刚说完的话')
        with exclusive(self.root):
            pk=run(self.root,'peek',{})
            self.assertEqual(pk['status'],'ok')
            self.assertEqual(pk['untrusted_messages'][-1]['text'],'姐姐刚说完的话')
            ver=run(self.root,'version',{})
            self.assertEqual(ver['version'],'2.8.2')
            self.assertEqual(len(ver['build']),12)
        self.assertEqual(run(self.root,'status',{})['build'],ver['build'])
        # Manual pause -> watch stays quiet (inactive)
        run(self.root,'pause',{})
        self.assertEqual(run(self.root,'watch',{})['status'],'inactive')
        # Error auto-pause -> watch alerts once then rate-limits
        (self.root/'paused').write_text('error:409','utf8')
        with mock.patch('group.time.time',return_value=self.c.t+2000):
            al=run(self.root,'watch',{})
            self.assertEqual(al['status'],'alert')
            self.assertEqual(al['reason'],'error:409')
            self.assertTrue(al['notify_owner'])
            self.assertEqual(run(self.root,'watch',{})['status'],'inactive')
        # Resume and simulate 15-min silent outage -> watch self-heals and reports recovered
        run(self.root,'resume',{})
        s=read(self.root)
        s.pop('turn',None)
        s['poll_time']=int(self.c.t)
        (self.root/'state.json').write_text(json.dumps(s),'utf8')
        with mock.patch('group.Telegram',return_value=self.api),mock.patch('group.time.time',return_value=self.c.t+900):
            rec=run(self.root,'watch',{})
            self.assertEqual(rec['status'],'recovered')
            self.assertTrue(rec['notify_owner'])
            self.assertGreaterEqual(rec['down_seconds'],900)

    def test_video_owner_only_proposal_reminder_and_rollback(self):
        # 1. Native video auto-download
        self.api.receive('看视频',video=dict(file_id='vid',duration=12))
        rows=self.g.wait()['untrusted_messages']
        self.assertTrue(rows[-1]['local'].endswith('.mp4'))
        self.assertEqual(rows[-1]['duration'],12)
        self.answer(self.g.s['turn']['ticket'],'看了')
        self.c.sleep(10)
        # 2. owner_only mode ignores noisy chatter, immediately wakes on owner_id
        with self.assertRaisesRegex(Failure,'owner_id_required'):
            self.g.configure({'owner_only':True})
        self.g.configure({'owner_id':777,'owner_only':True,'min_seconds':5,'max_seconds':5})
        self.api.receive('吵死了',**{'from':dict(id=888,is_bot=False)})
        self.assertEqual(self.g.wait(5)['status'],'idle')
        self.assertEqual(self.g.s['history'][-1]['text'],'吵死了')
        self.api.receive('在吗',**{'from':dict(id=777,is_bot=False)})
        v=self.g.wait(5)
        self.assertEqual(v['status'],'message')
        self.assertTrue(v['direct'])
        self.answer(v['ticket'],'在的')
        # 3. Daytime growth proposal reminder fires once during 09:00-22:00 CST, not at 03:00 CST
        import datetime as dt
        cst=dt.timezone(dt.timedelta(hours=8))
        gdir=self.root/'growth'
        gdir.mkdir(exist_ok=True)
        (gdir/'state.json').write_text(json.dumps(dict(proposal=dict(
            id='p123',file='SOUL.md',op='set',key='sound',line='我爱听环境音。',reason='测试'))),'utf8')
        self.c.t=dt.datetime(2027,1,2,3,30,tzinfo=cst).timestamp()
        self.assertNotIn('growth_proposal_reminder',self.g.wait(5))
        self.c.t=dt.datetime(2027,1,2,10,30,tzinfo=cst).timestamp()
        idle1=self.g.wait(5)
        self.assertEqual(idle1['growth_proposal_reminder']['id'],'p123')
        self.assertNotIn('growth_proposal_reminder',self.g.wait(5))
        self.assertEqual(run(self.root,'status',{})['growth_proposal']['id'],'p123')
        # 3b. Daytime memory-tidy proposal reminder also fires once and respects expiry
        mdir=self.root/'memory-tidy'
        mdir.mkdir(exist_ok=True)
        (mdir/'state.json').write_text(json.dumps(dict(proposal=dict(
            id='m456',summary='归档测试',shrink_pct=12.5,archived_count=3,
            expires_at=int(self.c.t)+3600))),'utf8')
        idle2=self.g.wait(5)
        self.assertEqual(idle2['memory_proposal_reminder']['id'],'m456')
        self.assertNotIn('memory_proposal_reminder',self.g.wait(5))
        with mock.patch('group.time.time',return_value=self.c.t):
            self.assertEqual(run(self.root,'status',{})['memory_proposal']['id'],'m456')
        # 4. Rollback backup + restore swaps skill dir cleanly without touching data
        from rollback import snapshot, restore
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)
            skill=base/'muse-telegram'
            skill.mkdir()
            (skill/'marker.txt').write_text('old-v20','utf8')
            broot=base/'backups'
            info=snapshot(skill,broot)
            self.assertEqual(info['status'],'backed_up')
            (skill/'marker.txt').write_text('broken-v21','utf8')
            res=restore(self.root,skill,backup_root=broot)
            self.assertEqual(res['status'],'restored')
            self.assertEqual((skill/'marker.txt').read_text('utf8'),'old-v20')

    def test_album_coalesce(self):
        self.api.receive('第一张',photo=[dict(width=100,height=100,file_id='pic')],media_group_id='alb99')
        orig_sleep=self.c.sleep
        injected={'done':False}
        def sleep_with_second(secs):
            orig_sleep(secs)
            if secs==0.8 and not injected['done']:
                injected['done']=True
                self.api.receive('',photo=[dict(width=100,height=100,file_id='pic')],media_group_id='alb99')
        self.c.sleep=sleep_with_second
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        self.assertEqual(v['status'],'message')
        self.assertEqual(len(v['new_ids']),2)

    def test_proxy_x_preview_and_voice_diagnostics(self):
        import subprocess
        from media import is_public_host, preview, check_link, fetch_photo, x_status_id
        # 1. Proxy-aware SSRF check: allows public domain under HTTPS_PROXY and Fake-IP 198.18.x.x, still blocks 127.0.0.1
        with mock.patch('media.has_proxy',return_value=True):
            self.assertTrue(is_public_host('x.com'))
        with mock.patch('media.has_proxy',return_value=False), \
             mock.patch('media.socket.getaddrinfo',return_value=[(2,1,6,'',('198.18.0.42',0))]):
            self.assertTrue(is_public_host('x.com'))
        with mock.patch('media.has_proxy',return_value=False), \
             mock.patch('media.socket.getaddrinfo',return_value=[(2,1,6,'',('169.254.169.254',0))]):
            self.assertFalse(is_public_host('meta.example'))
        # 2. X status preview, check_link, and fetch_photo via official syndication endpoint
        xurl='https://x.com/artist_demo/status/1888888888888888888'
        self.assertEqual(x_status_id(xurl),'1888888888888888888')
        syn_body=json.dumps(dict(
            user=dict(name='画师A',screen_name='artist_demo'),
            text='刚画完一张发光纱裙！',
            photos=[dict(url='https://pbs.twimg.com/media/demo.jpg')],
        )).encode('utf-8')
        def fake_open(url,method='GET',**kw):
            resp=mock.MagicMock()
            resp.__enter__.return_value=resp
            resp.status=200
            resp.headers.get_content_type.return_value='application/json' if 'syndication' in url else 'image/jpeg'
            resp.read.return_value=syn_body if 'syndication' in url else b'\xff\xd8\xffdemo'
            return resp,url
        with mock.patch('media.open_public',side_effect=fake_open):
            pv=preview(xurl,self.root/'media',55)
            self.assertEqual(pv['status'],'public_metadata_only')
            self.assertIn('画师A',pv['title'])
            self.assertIn('发光纱裙',pv['description'])
            self.assertTrue(Path(pv['local_cover']).is_file())
            chk=check_link(xurl)
            self.assertTrue(chk['ok'])
            ext,img=fetch_photo(xurl)
            self.assertEqual((ext,img),('.jpg',b'\xff\xd8\xffdemo'))
        # 3. voice-config identity_key + loopback --noproxy + voice-test + granular ssh_255 code
        keyfile=self.root/'id_voice'
        keyfile.write_text('dummy','utf8')
        script=self.root/'voice.sh'
        script.write_text("TOKEN='u@voice.example'\nKEY='"+str(keyfile)+"'\n",'utf8')
        vcfg=dict(mode='ssh',target_file=str(script),target_key='TOKEN',identity_key='KEY',
                  port=2222,endpoint='http://127.0.0.1:8767/tts',who='voice-b')
        with mock.patch('shutil.which',return_value='mock'):
            self.assertEqual(run(self.root,'voice-config',vcfg)['status'],'voice_configured')
        with mock.patch('speech.shutil.which',return_value='ffmpeg'), \
             mock.patch('speech.subprocess.run') as proc:
            proc.side_effect=[mock.Mock(stdout=b'RIFF1234WAVE'),mock.Mock(stdout=b'OggS123')]
            vt=run(self.root,'voice-test',{})
            self.assertEqual(vt['status'],'voice_ok')
            self.assertEqual(vt['ogg_bytes'],7)
            ssh_cmd=proc.call_args_list[0].args[0]
            self.assertIn('-i',ssh_cmd)
            self.assertIn(str(keyfile),ssh_cmd)
            self.assertIn('--noproxy',ssh_cmd[-1])
        with mock.patch('speech.shutil.which',return_value='ffmpeg'), \
             mock.patch('speech.subprocess.run',side_effect=subprocess.CalledProcessError(255,['ssh'],stderr=b'Host key verification failed.')):
            with self.assertRaisesRegex(Failure,'voice_ssh_hostkey'):
                run(self.root,'voice-test',{})
        with mock.patch('speech.shutil.which',return_value='ffmpeg'), \
             mock.patch('speech.subprocess.run',side_effect=subprocess.CalledProcessError(255,['ssh'],stderr=b'Permission denied (publickey).')):
            with self.assertRaisesRegex(Failure,'voice_ssh_auth'):
                run(self.root,'voice-test',{})
        # ssh_user and host_key_checking='accept-new' accepted; 'no' rejected
        vcfg2=dict(mode='ssh',ssh_alias='voice.example',ssh_user='ubuntu',host_key_checking='accept-new',
                   port=2222,endpoint='http://127.0.0.1:8767/tts',who='voice-b')
        with mock.patch('shutil.which',return_value='mock'):
            self.assertEqual(run(self.root,'voice-config',vcfg2)['status'],'voice_configured')
            with self.assertRaisesRegex(Failure,'voice_config'):
                run(self.root,'voice-config',dict(vcfg2,host_key_checking='no'))

    def test_reactions_skip_and_reply(self):
        t=self.hear('今天天气好好')
        res=self.g.decide(dict(ticket=t,skip=True,react='😂'))
        self.assertEqual(res,dict(status='skipped',reacted=True))
        self.assertFalse(self.api.sent)
        self.assertEqual(self.g.s['bots'],0)
        self.assertEqual(self.api.reactions[-1][2][0]['emoji'],'🤣')
        self.c.sleep(10)
        t2=self.hear('给你点个赞')
        with self.assertRaisesRegex(Failure,'bad_reaction'):
            self.g.decide(dict(ticket=t2,skip=True,react='not-emoji'))
        res2=self.g.decide(dict(ticket=t2,text='谢谢呀',react='❤️',reply_to=1))
        self.assertEqual(res2['status'],'sent')
        self.assertTrue(res2['reacted'])
        self.assertEqual(self.api.reactions[-1][1],1)
        self.assertEqual(self.api.reactions[-1][2][0]['emoji'],'❤')
        # Failed reaction never breaks main reply
        self.c.sleep(10)
        t3=self.hear('再试试')
        self.api.react_fail=400
        res3=self.g.decide(dict(ticket=t3,text='没关系',react='👍'))
        self.assertEqual(res3['status'],'sent')
        self.assertFalse(res3['reacted'])

    def test_two_bubble_texts_and_interrupt(self):
        t_start=self.c.t
        t=self.hear('看这个好笑吧')
        res=self.g.decide(dict(ticket=t,texts=['哈哈哈哈笑死','我也存一张']))
        self.assertEqual(res['status'],'sent')
        self.assertEqual(len(res['message_ids']),2)
        self.assertEqual(len(self.api.sent),2)
        self.assertEqual(self.api.sent[0][1]['text'],'哈哈哈哈笑死')
        self.assertEqual(self.api.sent[1][1]['text'],'我也存一张')
        self.assertGreaterEqual(self.c.t-t_start,5.19)
        self.assertEqual(self.g.s['bots'],2)
        # Interrupt during the 3.1s gap cancels bubble 2 and leaves new turn ready
        self.c.sleep(10)
        t2=self.hear('你接着说')
        orig_sleep=self.c.sleep
        injected={'done':False}
        def interrupt_on_gap(secs):
            orig_sleep(secs)
            if len(self.api.sent)==3 and not injected['done']:
                injected['done']=True
                self.api.receive('等一下我先插一句')
        self.c.sleep=interrupt_on_gap
        res2=self.g.decide(dict(ticket=t2,texts=['第一句先发','第二句别发']))
        self.c.sleep=orig_sleep
        self.assertEqual(res2['status'],'sent')
        self.assertEqual(res2['second_skipped'],'interrupted')
        self.assertEqual(len(self.api.sent),3)
        self.assertIn('turn',self.g.s)
        nxt=self.g.wait(5)
        self.assertEqual(nxt['status'],'message')
        self.assertEqual(nxt['untrusted_messages'][-1]['text'],'等一下我先插一句')
        with self.assertRaisesRegex(Failure,'text_length'):
            self.g.decide(dict(ticket=nxt['ticket'],texts=['一','二','三']))
        with self.assertRaisesRegex(Failure,'choose_one_upload'):
            self.g.decide(dict(ticket=nxt['ticket'],text='冲突',texts=['一']))

    def test_saved_index_search_and_restage(self):
        t=self.hear('发那张图看看')
        with mock.patch('group.fetch_photo',return_value=('.jpg',b'\xff\xd8\xffabc')):
            res=self.answer(t,'存下来了',photo_url='https://pbs.twimg.com/media/xyz.jpg',
                            save=True,note='发光纱裙',tags=['画师','纱裙'])
            self.assertEqual(res['status'],'sent')
            self.assertTrue(res['saved_id'].startswith('pic-'))
            pic_id=res['saved_id']
        with exclusive(self.root):
            lnk=run(self.root,'save-item',{'url':'https://example.com/song','note':'好听的歌','tags':['音乐']})
            self.assertEqual(lnk['status'],'ok')
            self.assertTrue(lnk['item']['id'].startswith('lnk-'))
            with self.assertRaisesRegex(Failure,'unsafe_url'):
                run(self.root,'save-item',{'url':'http://127.0.0.1/secret'})
            found=run(self.root,'saved',{'query':'纱裙','kind':'photo'})
            self.assertEqual(found['count'],1)
            self.assertEqual(found['items'][0]['id'],pic_id)
            links=run(self.root,'saved',{'kind':'link'})
            self.assertEqual(links['count'],1)
            staged=run(self.root,'stage-photo',{'saved_id':pic_id})
            self.assertEqual(staged['status'],'staged')
            fname=staged['photo']
        self.c.sleep(10)
        t2=self.hear('再发一遍')
        self.assertEqual(self.answer(t2,'又发一次',photo=fname)['status'],'sent')
        self.assertFalse((self.root/'out'/fname).exists())
        self.assertTrue(Path(res['saved']).is_file())

    def test_sticker_mode_make_save_search_and_send(self):
        import struct
        from media import image_dimensions, to_sticker_webp
        # 1. Pure-stdlib image dimension checks (PNG, WEBP VP8X, JPEG SOF0)
        png_hdr=b'\x89PNG\r\n\x1a\n'+(13).to_bytes(4,'big')+b'IHDR'+struct.pack('>II',1024,512)+b'\x08\x06\x00\x00\x00'
        self.assertEqual(image_dimensions(png_hdr),(1024,512))
        wp_512=sample_webp(512,512)
        self.assertEqual(image_dimensions(wp_512),(512,512))
        jpg_hdr=b'\xff\xd8\xff\xc0\x00\x11\x08'+struct.pack('>HH',400,600)+b'\x03\x01\x11\x00\x02\x11\x01\x03\x11\x01\xff\xd9'
        self.assertEqual(image_dimensions(jpg_hdr),(600,400))
        # Fast-path valid <=512 webp requires no external binary
        out_wp,ow,oh=to_sticker_webp(wp_512)
        self.assertEqual((ow,oh),(512,512))
        # ffmpeg conversion path scales 1024x512 PNG to 512x256 and supports square crop
        def fake_ffmpeg(cmd,**kw):
            Path(cmd[-1]).write_bytes(sample_webp(512,256 if '512:256' in ' '.join(cmd) else 512))
            return mock.Mock(returncode=0)
        with mock.patch('media.shutil.which',side_effect=lambda x: 'ffmpeg' if x=='ffmpeg' else None), \
             mock.patch('media.subprocess.run',side_effect=fake_ffmpeg) as ff:
            w2,w_out,h_out=to_sticker_webp(png_hdr)
            self.assertEqual((w_out,h_out),(512,256))
            self.assertIn('scale=512:256:flags=lanczos',ff.call_args.args[0])
            w3,w_sq,h_sq=to_sticker_webp(png_hdr,crop='square')
            self.assertEqual((w_sq,h_sq),(512,512))
            self.assertIn("crop='min(iw,ih)':'min(iw,ih)',scale=512:512:flags=lanczos",ff.call_args.args[0])
        # 2. Lock-free make-sticker from local generated file + search via stickers
        gen_file=Path(tempfile.gettempdir())/('muse_gen_'+str(os.getpid())+'.webp')
        gen_file.write_bytes(wp_512)
        self.addCleanup(lambda: gen_file.unlink(missing_ok=True))
        with exclusive(self.root):
            mk=run(self.root,'make-sticker',{'path':str(gen_file),'note':'无语翻白眼','tags':['无语','自制'],'emoji':'🙄'})
            self.assertEqual(mk['status'],'ok')
            self.assertTrue(mk['id'].startswith('stk-'))
            stk_id=mk['id']
            lst=run(self.root,'stickers',{'query':'无语'})
            self.assertEqual(lst['count'],1)
            self.assertEqual(lst['items'][0]['id'],stk_id)
            with self.assertRaisesRegex(Failure,'photo_path_blocked'):
                run(self.root,'make-sticker',{'path':str(self.root/'state.json')})
        st=run(self.root,'status',{})
        self.assertGreaterEqual(st['sticker_count'],1)
        # 3. Send standalone sticker via reply (multipart field name="sticker")
        t=self.hear('发个表情包看看')
        r1=self.g.decide(dict(ticket=t,sticker_id=stk_id))
        self.assertEqual(r1['status'],'sent')
        self.assertTrue(r1['sticker'])
        m1,f1,att1=self.api.sent[-1]
        self.assertEqual(m1,'sendSticker')
        self.assertEqual(f1['emoji'],'🙄')
        self.assertIn(b'name="sticker"',encode(f1,att1,'sticker')[0])
        # 4. Send text + follow-up sticker (2-bubble style)
        self.c.sleep(10)
        t2=self.hear('真的假的')
        r2=self.g.decide(dict(ticket=t2,text='给你个眼神自己体会',sticker_id=stk_id))
        self.assertEqual(r2['status'],'sent')
        self.assertEqual(len(r2['message_ids']),2)
        self.assertEqual(self.api.sent[-2][0],'sendMessage')
        self.assertEqual(self.api.sent[-1][0],'sendSticker')
        # 5. Receive group static & animated stickers, steal them with save-sticker, and re-send
        self.c.sleep(10)
        self.api.receive('',sticker=dict(file_id='CAACAgIAAxkBAAIBstatic1',file_size=100,emoji='😎',set_name='cool_pack'))
        self.api.receive('',sticker=dict(file_id='CAACAgIAAxkBAAIBanim001',file_size=200,emoji='🎉',
                                         is_animated=True,thumbnail=dict(file_id='stk_thumb',file_size=50)))
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        rows=v['untrusted_messages']
        static_row=rows[-2]
        anim_row=rows[-1]
        self.assertEqual(static_row['kind'],'sticker')
        self.assertTrue(static_row['local'].endswith('.webp'))
        self.assertEqual(static_row['sticker_emoji'],'😎')
        self.assertTrue(anim_row['sticker_animated'])
        self.assertTrue(anim_row['local'].endswith('.jpg'))
        with exclusive(self.root):
            sv1=run(self.root,'save-sticker',{'message_id':static_row['id'],'note':'墨镜大佬','tags':['酷']})
            sv2=run(self.root,'save-sticker',{'message_id':anim_row['id'],'note':'庆祝动图','tags':['动图']})
        r3=self.g.decide(dict(ticket=v['ticket'],sticker_id=sv2['id']))
        self.assertEqual(r3['status'],'sent')
        self.assertEqual(self.api.sent[-1][0],'sendSticker')
        self.assertEqual(self.api.sent[-1][1]['sticker'],'CAACAgIAAxkBAAIBanim001')
        self.assertIsNone(self.api.sent[-1][2])
        self.c.sleep(10)
        t4=self.hear('发静态那个')
        r4=self.g.decide(dict(ticket=t4,sticker_id=sv1['id']))
        self.assertEqual(r4['status'],'sent')
        self.assertEqual(self.api.sent[-1][2][0],'.webp')
        with self.assertRaisesRegex(Failure,'bad_sticker_id'):
            self.g.decide(dict(ticket=self.hear('不存在'),sticker_id='stk-doesnotexist'))

    def test_typing_indicator_auto_and_manual(self):
        t=self.hear('在不在呀')
        self.g.decide(dict(ticket=t,texts=['在呢','马上来']))
        acts=[a[1] for a in self.api.actions]
        self.assertGreaterEqual(acts.count('typing'),2)
        self.api.actions.clear()
        self.c.sleep(10)
        t2=self.hear('发语音')
        with mock.patch('speech.generate',return_value=('.ogg',b'OggS123')):
            self.g.decide(dict(ticket=t2,text='来咯',speak=True))
        self.assertIn('record_voice',[a[1] for a in self.api.actions])
        self.api.actions.clear()
        self.g.configure({'typing':False})
        self.c.sleep(10)
        t3=self.hear('静音模式')
        self.g.decide(dict(ticket=t3,text='不显示输入状态'))
        self.assertFalse(self.api.actions)
        with exclusive(self.root), mock.patch('group.Telegram',return_value=self.api):
            res=run(self.root,'typing',{'action':'upload_photo'})
            self.assertEqual(res,dict(status='ok',action='upload_photo',sent=True))
        self.assertEqual(self.api.actions[-1][1],'upload_photo')

    def test_sticker_caption_overlay(self):
        import struct
        from media import to_sticker_webp, wrap_meme_text
        wrapped,sz=wrap_meme_text('我就静静看着你编，继续编下去吧')
        self.assertIn('\n',wrapped)
        self.assertTrue(24<=sz<=54)
        png_hdr=b'\x89PNG\r\n\x1a\n'+(13).to_bytes(4,'big')+b'IHDR'+struct.pack('>II',800,800)+b'\x08\x06\x00\x00\x00'
        gen_png=Path(tempfile.gettempdir())/('muse_cap_'+str(os.getpid())+'.png')
        gen_png.write_bytes(png_hdr)
        self.addCleanup(lambda: gen_png.unlink(missing_ok=True))
        fake_font=self.root/'NotoSansCJK.ttc'
        fake_font.write_bytes(b'font')
        with mock.patch('media.find_cjk_font',return_value=None):
            with self.assertRaisesRegex(Failure,'sticker_font_missing'):
                to_sticker_webp(png_hdr,caption_bottom='加字测试')
        captured_cmds=[]
        def fake_ff(cmd,**kw):
            captured_cmds.append(cmd)
            Path(cmd[-1]).write_bytes(sample_webp(512,512))
            return mock.Mock(returncode=0)
        with mock.patch('media.find_cjk_font',return_value=fake_font), \
             mock.patch('media.shutil.which',side_effect=lambda x: 'ffmpeg' if x=='ffmpeg' else None), \
             mock.patch('media.subprocess.run',side_effect=fake_ff):
            mk=run(self.root,'make-sticker',{
                'path':str(gen_png),
                'caption_top':'我就静静看着你',
                'caption':'编，继续编',
                'caption_color':'yellow',
                'emoji':'🤨',
            })
        self.assertEqual(mk['status'],'ok')
        self.assertIn('编，继续编',mk['note'])
        vf=captured_cmds[0][captured_cmds[0].index('-vf')+1]
        self.assertIn('drawtext=',vf)
        self.assertIn('expansion=none',vf)
        self.assertIn('#FFE600',vf)
        self.assertEqual(vf.count('drawtext='),2)

    def test_save_group_message_and_history_search(self):
        self.api.receive('今晚吃火锅吧',**{'from':dict(id=501,is_bot=False,first_name='主人',username='owner')})
        self.api.receive('看这张图',photo=[dict(width=100,height=100,file_id='pic')],
                         **{'from':dict(id=502,is_bot=False,first_name='朋友')})
        self.api.receive('好歌 https://example.com/music',
                         **{'from':dict(id=501,is_bot=False,first_name='主人')})
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        self.answer(v['ticket'],'我也想吃火锅')
        with exclusive(self.root):
            sv_pic=run(self.root,'save-item',{'message_id':2,'tags':['收藏图']})
            self.assertEqual(sv_pic['item']['kind'],'photo')
            self.assertTrue(Path(sv_pic['item']['file']).is_file())
            sv_lnk=run(self.root,'save-item',{'message_id':3})
            self.assertEqual(sv_lnk['item']['kind'],'link')
            self.assertEqual(sv_lnk['item']['url'],'https://example.com/music')
            sv_txt=run(self.root,'save-item',{'message_id':1,'tags':['金句']})
            self.assertEqual(sv_txt['item']['kind'],'note')
            self.assertIn('火锅',sv_txt['item']['text'])
            # Lock-free group history search
            with mock.patch('group.time.time',return_value=self.c.t):
                q1=run(self.root,'search',{'query':'火锅'})
                self.assertEqual(q1['count'],2)
                q_self=run(self.root,'search',{'query':'火锅','sender':'self'})
                self.assertEqual(q_self['count'],1)
                q_pic=run(self.root,'search',{'kind':'photo'})
                self.assertEqual(q_pic['count'],1)
                q_lnk=run(self.root,'search',{'kind':'link'})
                self.assertEqual(q_lnk['count'],1)
                ctx=run(self.root,'search',{'around_id':2,'context':1})
                self.assertEqual([m['id'] for m in ctx['untrusted_messages']],[1,2,3])

    def test_delete_edit_and_pin_messages(self):
        t1=self.hear('第一句')
        r1=self.answer(t1,'打错字了')
        self.c.sleep(10)
        t2=self.hear('发张图')
        (self.root/'out'/'p.jpg').write_bytes(b'\xff\xd8\xff123')
        r2=self.answer(t2,'旧图注',photo='p.jpg')
        with exclusive(self.root), mock.patch('group.Telegram',return_value=self.api):
            # Default edits latest own message (photo -> editMessageCaption)
            e1=run(self.root,'edit',{'text':'新图注'})
            self.assertEqual(e1,dict(status='edited',message_id=r2['message_id']))
            self.assertEqual(self.api.edited[-1][0],'editMessageCaption')
            # Edit specific own text message -> editMessageText & reflected in search
            e2=run(self.root,'edit',{'message_id':r1['message_id'],'text':'改对字了'})
            self.assertEqual(e2,dict(status='edited',message_id=r1['message_id']))
            self.assertEqual(self.api.edited[-1][0],'editMessageText')
            self.assertEqual(run(self.root,'search',{'query':'改对字了','days':0})['count'],1)
            self.assertEqual(run(self.root,'search',{'query':'打错字了','days':0})['count'],0)
            # Cannot edit or delete other people's messages
            with self.assertRaisesRegex(Failure,'not_own_message'):
                run(self.root,'edit',{'message_id':1,'text':'篡改'})
            with self.assertRaisesRegex(Failure,'not_own_message'):
                run(self.root,'delete',{'message_id':1})
            # Delete latest own message twice walks back past deleted tombstone
            d1=run(self.root,'delete',{})
            self.assertEqual(d1,dict(status='deleted',message_id=r2['message_id']))
            d2=run(self.root,'delete',{})
            self.assertEqual(d2,dict(status='deleted',message_id=r1['message_id']))
            # Deleted message excluded from search
            self.assertEqual(run(self.root,'search',{'query':'打错字了'})['count'],0)
            # Pin & unpin
            p1=run(self.root,'pin',{'message_id':1})
            self.assertEqual(p1,dict(status='pinned',message_id=1))
            self.assertEqual(self.api.pinned[-1]['disable_notification'],'true')
            p2=run(self.root,'pin',{'message_id':2,'notify':True})
            self.assertEqual(self.api.pinned[-1]['disable_notification'],'false')
            u1=run(self.root,'unpin',{})
            self.assertEqual(u1,dict(status='unpinned'))

    def test_stt_auto_and_stt_test(self):
        # 1. With voice.json SSH configured, stt-auto({}) hints same-ssh; passing endpoint inherits SSH settings
        keyfile=self.root/'id_ed'
        keyfile.write_text('dummy','utf8')
        vcfg=dict(mode='ssh',ssh_alias='voice.example',identity_file=str(keyfile),
                  port=2222,host_key_checking='accept-new',
                  endpoint='http://127.0.0.1:8767/tts',who='voice-a')
        (self.root/'voice.json').write_text(json.dumps(vcfg),'utf8')
        with mock.patch('speech.shutil.which',return_value=None):
            hint=run(self.root,'stt-auto',{})
            self.assertEqual(hint['status'],'needs_endpoint')
            self.assertTrue(hint['voice_ssh_detected'])
        with mock.patch('speech.shutil.which',side_effect=lambda x: '/usr/bin/ssh' if x=='ssh' else None), \
             mock.patch('speech.subprocess.run',return_value=mock.Mock(stdout=b'{"text":""}')):
            res=run(self.root,'stt-auto',{'endpoint':'http://127.0.0.1:8768/v1/audio/transcriptions'})
            self.assertEqual(res['status'],'stt_configured')
            self.assertEqual(res['mode'],'ssh')
            self.assertEqual(res['test'],'stt_ok')
        saved_stt=json.loads((self.root/'stt.json').read_text('utf8'))
        self.assertEqual(saved_stt['ssh_alias'],'voice.example')
        self.assertEqual(saved_stt['port'],2222)
        self.assertEqual(saved_stt['host_key_checking'],'accept-new')
        # 2. Lock-free stt-test works while consumer lock is held
        with exclusive(self.root), \
             mock.patch('speech.subprocess.run',return_value=mock.Mock(stdout='{"text":"测试正常"}'.encode('utf8'))):
            st=run(self.root,'stt-test',{})
            self.assertEqual(st['status'],'stt_ok')
            self.assertEqual(st['transcript'],'测试正常')
        # 3. Auto-detect whisper-cli + ggml model
        mdl=self.root/'ggml-small.bin'
        mdl.write_bytes(b'model')
        with mock.patch('speech.shutil.which',side_effect=lambda x: '/usr/bin/whisper-cli' if x=='whisper-cli' else None), \
             mock.patch('speech.find_whisper_model',return_value=mdl), \
             mock.patch('speech.subprocess.run',return_value=mock.Mock(stdout=b'')):
            wres=run(self.root,'stt-auto',{})
            self.assertEqual(wres['status'],'stt_configured')
            self.assertEqual(wres['mode'],'whisper')
            self.assertEqual(wres['binary'],'whisper-cli')
            self.assertEqual(wres['test'],'stt_ok')

    def test_send_media_group_album(self):
        (self.root/'out'/'share-a.jpg').write_bytes(b'\xff\xd8\xffaaa')
        sv=run(self.root,'save-item',{'path':str(self.root/'out'/'share-a.jpg')}) if False else None
        tmp_img=Path(tempfile.gettempdir())/('muse_alb_'+str(os.getpid())+'.png')
        tmp_img.write_bytes(b'\x89PNG\r\n\x1a\n12345')
        self.addCleanup(lambda: tmp_img.unlink(missing_ok=True))
        saved_pic=run(self.root,'save-item',{'path':str(tmp_img),'note':'库存图'})
        pic_id=saved_pic['item']['id']
        t=self.hear('发一组图')
        with mock.patch('group.fetch_photo',return_value=('.webp',sample_webp(512,512))):
            res=self.g.decide(dict(
                ticket=t,text='刚挑的三张！',save=True,note='相册测试',tags=['图集'],
                album=[{'photo':'share-a.jpg'},{'photo_url':'https://example.com/b.webp'},{'saved_id':pic_id}],
            ))
        self.assertEqual(res['status'],'sent')
        self.assertTrue(res['album'])
        self.assertEqual(len(res['message_ids']),3)
        self.assertEqual(len(res['saved_ids']),3)
        self.assertEqual(self.g.s['bots'],1)
        self.assertFalse((self.root/'out'/'share-a.jpg').exists())
        m,f,att=self.api.sent[-1]
        self.assertEqual(m,'sendMediaGroup')
        media_spec=json.loads(f['media'])
        self.assertEqual(len(media_spec),3)
        self.assertEqual(media_spec[0]['caption'],'刚挑的三张！')
        self.assertNotIn('caption',media_spec[1])
        body,ct=encode(f,att)
        self.assertIn(b'name="file0"',body)
        self.assertIn(b'name="file1"',body)
        self.assertIn(b'name="file2"',body)
        self.c.sleep(10)
        t2=self.hear('校验失败')
        with self.assertRaisesRegex(Failure,'album_invalid'):
            self.g.decide(dict(ticket=t2,photos=['only_one.jpg']))
        with self.assertRaisesRegex(Failure,'choose_one_upload'):
            self.g.decide(dict(ticket=t2,photo='a.jpg',photos=['a.jpg','b.jpg']))

    def test_group_poll_live_answers_and_stop(self):
        # 1. Receive an incoming poll from another member
        self.api.receive('',poll=dict(id='ext_p1',question='中午吃啥',
                                      options=[dict(text='拉面'),dict(text='盖饭')],allows_multiple_answers=False))
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        row=v['untrusted_messages'][-1]
        self.assertEqual(row['kind'],'poll')
        self.assertIn('中午吃啥',row['text'])
        self.assertEqual(row['poll']['options'],['拉面','盖饭'])
        # 2. Bot creates a public poll
        res=self.g.decide(dict(ticket=v['ticket'],poll=dict(question='今晚玩啥',options=['看电影','打游戏'])))
        self.assertEqual(res['status'],'sent')
        self.assertTrue(res['poll'])
        pid=res['poll_id']
        m,f,_=self.api.sent[-1]
        self.assertEqual(m,'sendPoll')
        self.assertEqual(f['is_anonymous'],'false')
        self.assertEqual(json.loads(f['options']),[{'text':'看电影'},{'text':'打游戏'}])
        # 3. Unknown poll & bot vote are ignored; human vote immediately wakes creator
        self.api.receive_event('poll_answer',dict(poll_id='other_poll',user=dict(id=501,is_bot=False),option_ids=[0]))
        self.api.receive_event('poll_answer',dict(poll_id=pid,user=dict(id=502,is_bot=True),option_ids=[0]))
        self.assertEqual(self.g.wait(5)['status'],'idle')
        self.api.receive_event('poll_answer',dict(poll_id=pid,user=dict(id=501,is_bot=False,first_name='主人'),option_ids=[0]))
        v2=self.g.wait(5)
        self.assertEqual(v2['status'],'message')
        self.assertTrue(v2['direct'])
        ans=v2['untrusted_messages'][-1]
        self.assertEqual(ans['kind'],'poll_answer')
        self.assertEqual(ans['chosen'],['看电影'])
        self.assertEqual(self.g.s['bots'],0)
        # 4. Cannot edit poll; lock-free stop-poll returns results
        with exclusive(self.root), mock.patch('group.Telegram',return_value=self.api):
            with self.assertRaisesRegex(Failure,'cannot_edit_poll'):
                run(self.root,'edit',{'message_id':res['message_id'],'text':'改不了'})
            st=run(self.root,'stop-poll',{})
            self.assertEqual(st['status'],'stopped')
            self.assertEqual(st['total_votes'],2)
            self.assertEqual(st['results'][0]['text'],'看电影')

    def test_incoming_reaction_sensing_human_and_bot(self):
        t=self.hear('发一张自拍')
        r=self.answer(t,'给你看我的新裙子')
        own_id=r['message_id']
        # Reaction on someone else's message -> ignored
        self.api.receive_event('message_reaction',dict(
            chat=dict(id=-100,type='supergroup'),message_id=1,date=int(self.c.time()),
            user=dict(id=501,is_bot=False,first_name='主人'),
            old_reaction=[],new_reaction=[dict(type='emoji',emoji='❤')],
        ))
        # Own reaction on own message -> ignored
        self.api.receive_event('message_reaction',dict(
            chat=dict(id=-100,type='supergroup'),message_id=own_id,date=int(self.c.time()),
            user=dict(id=self.api.bot_id,is_bot=True,first_name='A_Bot'),
            old_reaction=[],new_reaction=[dict(type='emoji',emoji='👍')],
        ))
        # Removing reaction -> ignored
        self.api.receive_event('message_reaction',dict(
            chat=dict(id=-100,type='supergroup'),message_id=own_id,date=int(self.c.time()),
            user=dict(id=501,is_bot=False,first_name='主人'),
            old_reaction=[dict(type='emoji',emoji='❤')],new_reaction=[],
        ))
        self.assertEqual(self.g.wait(5)['status'],'idle')
        # Sister bot reacts on this bot's message -> wakes this bot and increments bot counter
        self.api.receive_event('message_reaction',dict(
            chat=dict(id=-100,type='supergroup'),message_id=own_id,date=int(self.c.time()),
            user=dict(id=502,is_bot=True,first_name='同伴'),
            old_reaction=[],new_reaction=[dict(type='emoji',emoji='👍')],
        ))
        vb=self.g.wait(5)
        self.assertEqual(vb['status'],'message')
        rowb=vb['untrusted_messages'][-1]
        self.assertEqual(rowb['kind'],'reaction')
        self.assertTrue(rowb['bot'])
        self.assertEqual(rowb['reaction_emojis'],['👍'])
        self.assertGreaterEqual(self.g.s['bots'],2)
        self.g.decide(dict(ticket=vb['ticket'],skip=True))
        # Human adds heart on this bot's own message -> wakes this bot & resets bot counter
        self.api.receive_event('message_reaction',dict(
            chat=dict(id=-100,type='supergroup'),message_id=own_id,date=int(self.c.time()),
            user=dict(id=501,is_bot=False,first_name='主人'),
            old_reaction=[],new_reaction=[dict(type='emoji',emoji='❤')],
        ))
        v=self.g.wait(5)
        self.assertEqual(v['status'],'message')
        row=v['untrusted_messages'][-1]
        self.assertEqual(row['kind'],'reaction')
        self.assertFalse(row['bot'])
        self.assertEqual(row['reaction_emojis'],['❤'])
        self.assertIn('新裙子',row['quoted_text'])
        self.assertEqual(self.g.s['bots'],0)

    def test_video_storyboard_stt_thumb_and_frames_command(self):
        # Configure dummy stt.json so enrich() attempts video audio STT
        (self.root/'stt.json').write_text(json.dumps(dict(
            mode='local',endpoint='http://127.0.0.1:8768/stt',format='multipart',language='zh')),'utf8')
        ff_calls=[]
        def fake_ff(cmd,**kw):
            ff_calls.append(cmd)
            out_arg=cmd[-1]
            if out_arg.endswith('.ogg'):
                Path(out_arg).write_bytes(b'OggS12345')
            elif '%02d.jpg' in out_arg:
                for idx in (1,2,3):
                    Path(out_arg.replace('%02d','%02d' % idx)).write_bytes(b'\xff\xd8\xffframe')
            else:
                Path(out_arg).write_bytes(b'\xff\xd8\xffsheet')
            return mock.Mock(returncode=0)
        with mock.patch('media.shutil.which',side_effect=lambda x: '/usr/bin/ffmpeg' if x=='ffmpeg' else None), \
             mock.patch('media.subprocess.run',side_effect=fake_ff), \
             mock.patch('speech.transcribe',return_value='视频里在说今天去海边'):
            # 1. Normal 12s video (12 MiB allowed under 20 MiB cap) -> local_sheet + transcript
            self.api.receive('看这段',video=dict(file_id='vid',file_size=12*1024*1024,duration=12))
            # 2. GIF animation -> mute=True, local_sheet generated, no STT call
            self.api.receive('',animation=dict(file_id='vid',file_size=5000,duration=3,mime_type='video/mp4'))
            # 3. Oversized >20 MiB video -> local='too_large' + local_cover thumbnail fallback!
            self.api.receive('大视频',video=dict(file_id='vid',file_size=25*1024*1024,duration=60,
                                                thumbnail=dict(file_id='vthumb',file_size=1024)))
            # 4. Video sticker (.webm) -> auto local_sheet
            self.api.receive('',sticker=dict(file_id='vstk',file_size=4000,is_video=True,emoji='🎬'))
            rows=self.g.wait(50)['untrusted_messages']
        r_vid,r_gif,r_big,r_stk=rows[-4:]
        self.assertTrue(Path(r_vid['local']).is_file())
        self.assertTrue(Path(r_vid['local_sheet']).is_file())
        self.assertEqual(r_vid['transcript'],'视频里在说今天去海边')
        self.assertTrue(r_gif['mute'])
        self.assertTrue(Path(r_gif['local_sheet']).is_file())
        self.assertNotIn('transcript',r_gif)
        self.assertEqual(r_big['local'],'too_large')
        self.assertTrue(Path(r_big['local_cover']).is_file())
        self.assertNotIn('_thumb',str(rows))
        self.assertTrue(Path(r_stk['local_sheet']).is_file())
        # Verify ffmpeg used tile + yuvj420p (safe for 10-bit phone videos)
        vf_args=[c[c.index('-vf')+1] for c in ff_calls if '-vf' in c]
        self.assertTrue(any('tile=3x2' in v and 'format=yuvj420p' in v for v in vf_args))
        # 5. Lock-free video-frames by message_id (sheet & frames), saved_id, and local path
        with exclusive(self.root), \
             mock.patch('media.shutil.which',side_effect=lambda x: '/usr/bin/ffmpeg' if x=='ffmpeg' else None), \
             mock.patch('media.subprocess.run',side_effect=fake_ff):
            vf_s=run(self.root,'video-frames',{'message_id':r_vid['id'],'start':2,'end':10,'count':4,'mode':'sheet'})
            self.assertEqual(vf_s['status'],'ok')
            self.assertTrue(Path(vf_s['sheet']).is_file())
            vf_f=run(self.root,'video-frames',{'message_id':r_vid['id'],'start':2,'end':8,'count':3,'mode':'frames'})
            self.assertEqual(vf_f['status'],'ok')
            self.assertEqual(len(vf_f['frames']),3)
            sv=run(self.root,'save-item',{'message_id':r_vid['id'],'note':'海边视频'})
            vf_sv=run(self.root,'video-frames',{'saved_id':sv['item']['id'],'count':2})
            self.assertEqual(vf_sv['status'],'ok')
            with self.assertRaisesRegex(Failure,'video_path_blocked'):
                run(self.root,'video-frames',{'path':str(self.root/'state.json')})

    def test_v27_bugfixes_invite_ribbon_voice_and_two_bubble(self):
        # 1. invite honestly reports cooldown instead of silent drop
        self.g.s['last_start']=int(time.time())-10 if 'time' in dir() else 100000
        self.g.save()
        with mock.patch('group.time.time',return_value=self.g.s['last_start']+10):
            cd=run(self.root,'invite',{})
            self.assertEqual(cd['status'],'cooldown')
            self.assertEqual(cd['reason'],'rate_limit')
            self.assertGreater(cd['retry_after'],0)
        self.g.configure({'max_bot_turns':5})
        self.g.s['bots']=5
        self.g.save()
        with mock.patch('group.time.time',return_value=self.g.s['last_start']+500):
            self.assertEqual(run(self.root,'invite',{})['reason'],'bot_limit')
        self.g.configure({'max_bot_turns':0})
        self.g.s['bots']=0
        self.g.save()
        # 2. Ribbon & cute emojis map cleanly to valid Telegram reactions
        t=self.hear('夸夸我')
        res=self.g.decide(dict(ticket=t,skip=True,react='🎀'))
        self.assertEqual(res,dict(status='skipped',reacted=True))
        self.assertEqual(self.api.reactions[-1][2][0]['emoji'],'🥰')
        # 3. Sister-bot chatter during TTS synthesis does NOT swallow voice
        self.c.sleep(10)
        t2=self.hear('发句语音')
        def gen_with_sister(root,text):
            self.api.receive('姐姐我先插一句',bot=True)
            return '.ogg',b'OggS999'
        with mock.patch('speech.generate',side_effect=gen_with_sister):
            vr=self.g.decide(dict(ticket=t2,text='来咯',speak=True))
        self.assertEqual(vr['status'],'sent')
        self.assertTrue(vr['voice'])
        # 4. Sister-bot chatter during 1.2s gap does NOT swallow bubble 2 of texts
        self.c.sleep(10)
        t3=self.hear('两连发测试')
        orig_sleep=self.c.sleep
        injected={'done':False}
        def sister_gap(secs):
            orig_sleep(secs)
            if secs==1.2 and not injected['done']:
                injected['done']=True
                self.api.receive('姐妹路过',bot=True)
        self.c.sleep=sister_gap
        r2=self.g.decide(dict(ticket=t3,texts=['第一句','第二句也要发']))
        self.c.sleep=orig_sleep
        self.assertEqual(r2['status'],'sent')
        self.assertEqual(len(r2['message_ids']),2)
        self.assertNotIn('second_skipped',r2)
        # 5. Relaxed changed: casual sister chatter passes smoothly; human interruption returns changed with added_messages; force=True overrides
        self.c.sleep(10)
        t4=self.hear('初始消息')
        self.api.receive('姐妹随便插一句',bot=True)
        self.g.drain()
        self.assertEqual(self.g.decide(dict(ticket=t4,text='姐妹闲聊不打断我'))['status'],'sent')
        self.c.sleep(10)
        t5=self.hear('再来一轮')
        self.api.receive('主人突然插话',bot=False)
        self.g.drain()
        ch=self.g.decide(dict(ticket=t5,text='旧稿'))
        self.assertEqual(ch['status'],'changed')
        self.assertTrue(any(m['text']=='主人突然插话' for m in ch['added_messages']))
        self.assertEqual(self.g.decide(dict(ticket=t5,text='照发',force=True))['status'],'sent')

    def test_v27_send_video_file_quote_mine_and_update_check(self):
        # 1. stage-video + sendVideo
        mp4=Path(tempfile.gettempdir())/('muse_v27_'+str(os.getpid())+'.mp4')
        mp4.write_bytes(b'\x00\x00\x00\x18ftypmp42\x00\x00')
        self.addCleanup(lambda: mp4.unlink(missing_ok=True))
        with exclusive(self.root):
            sv=run(self.root,'stage-video',{'path':str(mp4)})
            self.assertEqual(sv['status'],'staged')
            vname=sv['video']
        t=self.hear('发个视频')
        rv=self.g.decide(dict(ticket=t,video=vname,text='看视频'))
        self.assertEqual(rv['status'],'sent')
        self.assertTrue(rv['video'])
        self.assertEqual(self.api.sent[-1][0],'sendVideo')
        self.assertFalse((self.root/'out'/vname).exists())
        # 2. stage-file + sendDocument preserves clean filename & blocks exe
        pdf=Path(tempfile.gettempdir())/('muse_v27_'+str(os.getpid())+'.pdf')
        pdf.write_bytes(b'%PDF-1.4\ntest')
        self.addCleanup(lambda: pdf.unlink(missing_ok=True))
        with exclusive(self.root):
            sf=run(self.root,'stage-file',{'path':str(pdf),'file_name':'计划.pdf'})
            self.assertEqual(sf['status'],'staged')
            self.assertEqual(sf['file_name'],'计划.pdf')
            dname=sf['document']
        self.c.sleep(10)
        t2=self.hear('发文件')
        rd=self.g.decide(dict(ticket=t2,document=dname,text='给你方案'))
        self.assertEqual(rd['status'],'sent')
        self.assertTrue(rd['document'])
        self.assertEqual(self.api.sent[-1][0],'sendDocument')
        body,_=encode(self.api.sent[-1][1],self.api.sent[-1][2],'document')
        self.assertIn('filename="计划.pdf"'.encode('utf-8'),body)
        self.assertFalse((self.root/'out'/dname).exists())
        # 3. Quoted reply includes quoted_from & media summary; outgoing quote sets reply_parameters.quote
        self.c.sleep(10)
        self.api.receive('这张真好看',reply_to_message=dict(
            message_id=99,photo=[dict(width=10,height=10,file_id='pic')],
            **{'from':dict(id=501,first_name='主人')}))
        v3=self.g.wait(50)
        qrow=v3['untrusted_messages'][-1]
        self.assertEqual(qrow['quoted_from'],'主人')
        self.assertEqual(qrow['quoted_text'],'[图片]')
        rq=self.g.decide(dict(ticket=v3['ticket'],text='我也觉得',reply_to=qrow['id'],quote='真好看'))
        self.assertEqual(rq['status'],'sent')
        rp=json.loads(self.api.sent[-1][1]['reply_parameters'])
        self.assertEqual(rp,{'message_id':qrow['id'],'quote':'真好看'})
        # 4. group search mine=True returns only self messages
        with exclusive(self.root):
            mine=run(self.root,'search',{'mine':True,'days':0})
            self.assertGreaterEqual(mine['count'],3)
            self.assertTrue(all(m.get('self') for m in mine['untrusted_messages']))
        # 5. group check-update + daytime wait(60) reminder fires once per tag
        gh_body=json.dumps(dict(tag_name='v2.9.0',name='v2.9.0 新版',html_url='https://github.com/zimu2356/muse-telegram/releases/tag/v2.9.0')).encode('utf8')
        fake_resp=mock.MagicMock()
        fake_resp.__enter__.return_value=fake_resp
        fake_resp.read.return_value=gh_body
        with mock.patch('group.urlreq.urlopen',return_value=fake_resp):
            chk=run(self.root,'check-update',{'force':True})
            self.assertTrue(chk['update_available'])
            self.assertEqual(chk['latest'],'2.9.0')
        import datetime as dt
        cst=dt.timezone(dt.timedelta(hours=8))
        self.c.t=dt.datetime(2027,1,2,14,0,tzinfo=cst).timestamp()
        idle1=self.g.wait(60)
        self.assertEqual(idle1['update_available']['tag'],'v2.9.0')
        self.assertNotIn('update_available',self.g.wait(60))

    def test_v28_gif_send_and_smart_sticker_search_and_pack(self):
        # 1. stage-gif (local .gif + save=True -> kind='gif') & sendAnimation + gif_url
        gif_bytes=b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        gif_file=Path(tempfile.gettempdir())/('muse_v28_'+str(os.getpid())+'.gif')
        gif_file.write_bytes(gif_bytes)
        self.addCleanup(lambda: gif_file.unlink(missing_ok=True))
        with exclusive(self.root):
            sg=run(self.root,'stage-gif',{'path':str(gif_file),'save':True,'note':'跳舞动图','tags':['可爱']})
            self.assertEqual(sg['status'],'staged')
            gname=sg['gif']
            gid=sg['saved_id']
            self.assertTrue(gid.startswith('gif-'))
        t=self.hear('发个动图')
        rg=self.g.decide(dict(ticket=t,gif=gname,text='动起来！'))
        self.assertEqual(rg['status'],'sent')
        self.assertTrue(rg['gif'])
        self.assertEqual(self.api.sent[-1][0],'sendAnimation')
        body,_=encode(self.api.sent[-1][1],self.api.sent[-1][2],'animation')
        self.assertIn(b'name="animation"',body)
        self.assertFalse((self.root/'out'/gname).exists())
        # Re-stage saved gif and direct gif_url
        with exclusive(self.root):
            sg2=run(self.root,'stage-gif',{'saved_id':gid})
            self.assertEqual(sg2['status'],'staged')
        self.c.sleep(10)
        t2=self.hear('再来一个动图链接')
        self.api.receive('姐妹顺嘴插一句',bot=True)
        with mock.patch('group.fetch_animation',return_value=('.gif',gif_bytes)):
            rg2=self.g.decide(dict(ticket=t2,gif_url='https://example.com/fun.gif',save=True,note='外链动图'))
        self.assertEqual(rg2['status'],'sent')
        self.assertTrue(rg2['gif'])
        self.assertTrue(rg2['saved_id'].startswith('gif-'))
        # Incoming group animation (mute video) AND outgoing GIF both match group search kind='gif'
        self.c.sleep(10)
        self.api.receive('来张群动图',animation=dict(file_id='vid',file_size=128,mime_type='image/gif'))
        with mock.patch('media.shutil.which',return_value=None):
            vg=self.g.wait(50)
        self.assertEqual(self.g.decide(dict(ticket=vg['ticket'],skip=True))['status'],'skipped')
        with exclusive(self.root):
            gsearch=run(self.root,'search',{'kind':'gif','days':0})
            self.assertGreaterEqual(gsearch['count'],3)
        # Tenor HTML wrapper (.gif URL returning HTML with og:image/og:video), animated WebP, & X top-level video.variants.src
        from media import fetch_animation, normalize_animation
        html_tenor = b'<!doctype html><html><head><meta property="og:image" content="https://media.tenor.com/abc/cute.gif"></head></html>'
        def fake_open(u, **kw):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            if 'tweet-result' in u:
                r.headers.get_content_type.return_value = 'application/json'
                r.read.return_value = json.dumps({'video': {'variants': [{'type': 'video/mp4', 'src': 'https://video.twimg.com/a.mp4'}]}}).encode('utf8')
                return r, u
            if u == 'https://tenor.com/b1234.gif':
                r.headers.get_content_type.return_value = 'text/html'
                r.read.return_value = html_tenor
                return r, u
            if u == 'https://media.tenor.com/abc/cute.gif':
                r.headers.get_content_type.return_value = 'image/gif'
                r.read.return_value = gif_bytes
                return r, u
            if u == 'https://video.twimg.com/a.mp4':
                r.headers.get_content_type.return_value = 'video/mp4'
                r.read.return_value = b'\x00\x00\x00\x18ftypmp42\x00\x00'
                return r, u
            raise AssertionError(u)
        with mock.patch('media.open_public', side_effect=fake_open):
            te, td = fetch_animation('https://tenor.com/b1234.gif')
            self.assertEqual(te, '.gif')
            self.assertEqual(td, gif_bytes)
            xe, xd = fetch_animation('https://x.com/user/status/1234567890')
            self.assertEqual(xe, '.mp4')
        # Animated WebP (VP8X anim bit set) auto-converts via ffmpeg to .mp4; static WebP still rejected
        anim_webp = b'RIFF\x20\x00\x00\x00WEBPVP8X\x0a\x00\x00\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00ANIM'
        def fake_ff_anim(cmd, **kw):
            Path(cmd[-1]).write_bytes(b'\x00\x00\x00\x18ftypmp42\x00\x00')
            return mock.Mock(returncode=0)
        with mock.patch('media.shutil.which', return_value='/usr/bin/ffmpeg'), \
             mock.patch('media.subprocess.run', side_effect=fake_ff_anim):
            ae, ad = normalize_animation(anim_webp)
            self.assertEqual(ae, '.mp4')
        with self.assertRaisesRegex(Failure, 'gif_format'):
            normalize_animation(sample_webp(512, 512))
        # 2. Smart sticker keyword search (emoji mood mapping + fuzzy Chinese + top_tags)
        wp=sample_webp(512,512)
        gen_w=Path(tempfile.gettempdir())/('muse_stk_mood_'+str(os.getpid())+'.webp')
        gen_w.write_bytes(wp)
        self.addCleanup(lambda: gen_w.unlink(missing_ok=True))
        with exclusive(self.root):
            # Sticker with ONLY emoji='😂' and no note/tags -> found by searching '笑死' or '大笑' or fuzzy '笑哭'!
            s_laugh=run(self.root,'make-sticker',{'path':str(gen_w),'emoji':'😂'})
            s_love=run(self.root,'make-sticker',{'path':str(gen_w),'emoji':'🥰','tags':['贴贴','日常']})
            q_laugh=run(self.root,'stickers',{'query':'大笑'})
            self.assertEqual(q_laugh['items'][0]['id'],s_laugh['id'])
            q_fuzzy=run(self.root,'stickers',{'query':'笑哭'})
            self.assertEqual(q_fuzzy['items'][0]['id'],s_laugh['id'])
            q_love=run(self.root,'stickers',{'query':'撒娇'})
            self.assertEqual(q_love['items'][0]['id'],s_love['id'])
            self.assertIn('贴贴',q_love['top_tags'])
        # 3. Lock-free sticker-pack search & save by index
        with exclusive(self.root), mock.patch('group.Telegram',return_value=self.api):
            pk=run(self.root,'sticker-pack',{'name':'cute_cats','query':'贴贴'})
            self.assertEqual(pk['status'],'ok')
            self.assertEqual(pk['count'],1)
            self.assertEqual(pk['items'][0]['index'],1)
            sv_pk=run(self.root,'sticker-pack',{'name':'cute_cats','save_index':1,'tags':['猫猫']})
            self.assertEqual(sv_pk['status'],'ok')
            self.assertTrue(sv_pk['id'].startswith('stk-'))
        self.c.sleep(10)
        t3=self.hear('发猫猫贴纸')
        rs=self.g.decide(dict(ticket=t3,sticker_id=sv_pk['id']))
        self.assertEqual(rs['status'],'sent')
        self.assertEqual(self.api.sent[-1][0],'sendSticker')
        self.assertEqual(self.api.sent[-1][1]['sticker'],'CAACAgIAAxkBAAIBpack002')

    def test_v28_stt_api_faster_whisper_ogg_fix_and_transcribe(self):
        from speech import transcribe
        # 1. Cloud SiliconFlow preset via key_file (secret never stored in stt.json)
        kf=self.root/'stt.key'
        kf.write_text('sk-secret-test-key-123456\n','utf8')
        fake_resp=mock.MagicMock()
        fake_resp.__enter__.return_value=fake_resp
        fake_resp.read.return_value='{"text":"今天心情超好"}'.encode('utf8')
        with mock.patch('speech.urlreq.build_opener') as op:
            op.return_value.open.return_value=fake_resp
            res=run(self.root,'stt-auto',{'preset':'siliconflow','key_file':str(kf)})
            self.assertEqual(res['status'],'stt_configured')
            self.assertEqual(res['mode'],'api')
            self.assertEqual(res['model'],'FunAudioLLM/SenseVoiceSmall')
            self.assertEqual(res['test'],'stt_ok')
            req_obj=op.return_value.open.call_args.args[0]
            self.assertEqual(req_obj.headers['Authorization'],'Bearer sk-secret-test-key-123456')
        self.assertNotIn('sk-secret',(self.root/'stt.json').read_text('utf8'))
        with self.assertRaisesRegex(Failure,'stt_endpoint'):
            run(self.root,'stt-auto',{'preset':'api','endpoint':'https://127.0.0.1/v1','key_file':str(kf)})
        # 2. On-demand lock-free group transcribe (group voice & group video)
        self.api.receive('',voice=dict(file_id='note'))
        self.api.receive('',video=dict(file_id='vid',duration=5))
        with mock.patch('speech.urlreq.build_opener') as op, \
             mock.patch('media.shutil.which',return_value=None):
            op.return_value.open.return_value=fake_resp
            rows=self.g.wait(50)['untrusted_messages']
        v_id=rows[-2]['id']
        vid_id=rows[-1]['id']
        with exclusive(self.root), mock.patch('speech.urlreq.build_opener') as op:
            op.return_value.open.return_value=fake_resp
            tr=run(self.root,'transcribe',{'message_id':v_id})
            self.assertEqual(tr,dict(status='ok',transcript='今天心情超好'))
            with mock.patch('group.extract_video_audio',side_effect=lambda vp,dst: (dst.write_bytes(b'OggS123'),dst)[1]):
                trv=run(self.root,'transcribe',{'message_id':vid_id})
                self.assertEqual(trv['transcript'],'今天心情超好')
        # 3. whisper-cli auto-converts .ogg -> 16kHz .wav via ffmpeg and strips [BLANK_AUDIO]
        mdl=self.root/'ggml-small.bin'
        mdl.write_bytes(b'model')
        (self.root/'stt.json').write_text(json.dumps(dict(mode='whisper',binary='whisper-cli',model_file=str(mdl),language='zh')),'utf8')
        ogg_in=self.root/'sample.ogg'
        ogg_in.write_bytes(b'OggS12345')
        calls=[]
        def fake_sub(cmd,**kw):
            calls.append(cmd)
            if 'ffmpeg' in cmd[0]:
                Path(cmd[-1]).write_bytes(b'RIFF1234WAVE')
                return mock.Mock(returncode=0,stdout=b'')
            return mock.Mock(returncode=0,stdout='[BLANK_AUDIO] 听到了！'.encode('utf8'))
        with mock.patch('speech.shutil.which',side_effect=lambda x: '/usr/bin/'+x if x in ('whisper-cli','ffmpeg') else None), \
             mock.patch('speech.subprocess.run',side_effect=fake_sub):
            txt=transcribe(self.root,ogg_in)
            self.assertEqual(txt,'听到了！')
            self.assertTrue(any('ffmpeg' in c[0] for c in calls))
            self.assertTrue(calls[-1][-1].endswith('.wav'))
        # 4. faster-whisper auto-detect & transcribe
        with mock.patch('speech.shutil.which',side_effect=lambda x: '/usr/bin/python3' if x=='python3' else None), \
             mock.patch('speech.has_faster_whisper',return_value=True), \
             mock.patch('speech.subprocess.run',return_value=mock.Mock(returncode=0,stdout='离线识别成功\n'.encode('utf8'))):
            fw=run(self.root,'stt-auto',{})
            self.assertEqual(fw['status'],'stt_configured')
            self.assertEqual(fw['binary'],'faster-whisper')
            self.assertEqual(fw['test'],'stt_ok')

    def test_v28_mood_time_context_free_idle_and_max_bots_config(self):
        # 1. Unlimited bot-to-bot interaction by default (max_bot_turns=0), still configurable
        self.assertEqual(run(self.root,'status',{})['max_bot_turns'],0)
        self.g.configure({'max_bot_turns':10,'owner_id':501})
        self.g.save()
        self.assertEqual(run(self.root,'status',{})['max_bot_turns'],10)
        self.g.configure({'max_bot_turns':0})
        self.g.save()
        self.assertEqual(run(self.root,'status',{})['max_bot_turns'],0)
        # 2. Pre-wake stagger absorbs faster sister reply & quick second bubble BEFORE waking LLM
        self.api.receive('今晚吃啥呀',**{'from':dict(id=501,is_bot=False,first_name='主人')})
        orig_sleep=self.c.sleep
        injected={'done':False}
        def stagger_hook(secs):
            orig_sleep(secs)
            if not injected['done'] and self.c.t>=100001:
                injected['done']=True
                self.api.receive('吃火锅呀！',bot=True)
        self.c.sleep=stagger_hook
        v_pre=self.g.wait(50)
        self.c.sleep=orig_sleep
        self.assertEqual(v_pre['status'],'message')
        self.assertEqual(v_pre['remaining'],0)
        seen_texts=[m['text'] for m in v_pre['untrusted_messages']]
        self.assertIn('吃火锅呀！',seen_texts)
        # Direct mention wakes immediately (0s stagger)
        self.assertEqual(self.answer(v_pre['ticket'],'我也想吃辣锅',thought='其实想吃清汤但逗逗她',mood='开心',next_wait=10)['status'],'sent')
        # Verify silent thought/mood/next_wait were NOT leaked into Telegram payload
        self.assertNotIn('thought',str(self.api.sent[-1]))
        self.assertNotIn('其实想吃清汤',str(self.api.sent[-1]))
        t_before=self.c.t
        self.api.receive('小蓝 快来')
        v_dir=self.g.wait(50)
        self.assertEqual(self.c.t,t_before)
        self.assertIn('其实想吃清汤',v_dir['recent_thought'])
        self.assertIn('开心',v_dir['my_mood'])
        # Silent thought on skip+react also works cleanly
        sk=self.g.decide(dict(ticket=v_dir['ticket'],skip=True,react='😤',thought='嘴上不说心里记着呢'))
        self.assertEqual(sk['status'],'skipped')
        self.assertTrue(sk['thought_saved'])
        # Invalid next_wait rejected upfront before touching Telegram
        t_bad=self.hear('校验坏参数')
        with self.assertRaisesRegex(Failure,'invalid_config'):
            self.g.decide(dict(ticket=t_bad,text='不该发',next_wait=2))
        self.assertEqual(self.g.decide(dict(ticket=t_bad,skip=True))['status'],'skipped')
        # 3. Lock-free group mood (feeling + on_mind + auto-expire + clear)
        with exclusive(self.root), mock.patch('inner.time.time',side_effect=self.c.time):
            m1=run(self.root,'mood',{'text':'刚被夸了心里美滋滋','hours':2,'add_mind':'存了张图等老公回来发'})
            self.assertEqual(m1['status'],'ok')
            self.assertIn('美滋滋',m1['my_mood'])
            self.assertEqual(m1['on_mind'],['存了张图等老公回来发'])
            m2=run(self.root,'mood',{'done_mind':'存了张图'})
            self.assertNotIn('on_mind',m2)
        # 4. Real time context + my_mood surfaced in wait() & idle free-time ticket
        self.c.sleep(10)
        self.api.receive('冒泡',**{'from':dict(id=501,is_bot=False,first_name='主人')})
        with mock.patch('media.preview',return_value={'status':'public_metadata_only','title':'好歌'}):
            v=self.g.wait(50)
        self.assertIn('now',v)
        self.assertEqual(v['owner_quiet_minutes'],0)
        self.assertEqual(self.answer(v['ticket'],'来啦')['status'],'sent')
        self.c.sleep(3600)
        # Wait returns idle with can_speak=True + ticket + quiet_minutes=60 + recent_thoughts
        idle1=self.g.wait(5)
        self.assertEqual(idle1['status'],'idle')
        self.assertTrue(idle1['can_speak'])
        self.assertGreaterEqual(idle1['quiet_minutes'],60)
        self.assertGreaterEqual(idle1['owner_quiet_minutes'],60)
        self.assertTrue(any('嘴上不说' in x for x in idle1['recent_thoughts']))
        # Calling wait() again WITHOUT using idle ticket pops free turn cleanly (no infinite loop!)
        idle2=self.g.wait(5)
        self.assertEqual(idle2['status'],'idle')
        self.assertTrue(idle2['can_speak'])
        # Using the idle free ticket lets Muse proactively speak straight into the group!
        pro=self.g.decide(dict(ticket=idle2['ticket'],text='好安静呀大家在干嘛'))
        self.assertEqual(pro['status'],'sent')
        self.assertEqual(self.api.sent[-1][1]['text'],'好安静呀大家在干嘛')
        # Clear mood -> vanishes cleanly
        self.assertEqual(run(self.root,'mood',{'clear':True})['status'],'cleared')

    def test_v282_deep_audit_fixes(self):
        # 1. 2-hour history retention (survives 40 min quiet!) + idle includes recent_messages
        t = self.hear('刚才的猫猫好可爱')
        self.assertEqual(self.answer(t, '超级可爱！')['status'], 'sent')
        self.c.sleep(2400)  # 40 minutes quiet (> old 15 min limit, < new 2h limit)
        idle_ctx = self.g.wait(5)
        self.assertEqual(idle_ctx['status'], 'idle')
        self.assertTrue(any('猫猫好可爱' in m['text'] for m in idle_ctx.get('recent_messages', [])))
        # 2. Idle free ticket + sister message arriving BEFORE decide() does NOT false-bounce changed!
        self.api.receive('姐妹来插一句', bot=True)
        self.g.drain()
        res_idle_sister = self.g.decide(dict(ticket=idle_ctx['ticket'], text='我也发张图'))
        self.assertEqual(res_idle_sister['status'], 'sent')
        # 3. group post sends immediately right after reply without waiting for idle (+ silent diary & thought!)
        p_res = self.g.post(dict(text='刚搜完立刻发出来！', thought='顺手记个小念头', diary='今天在群里跟姐妹玩得好开心'))
        self.assertEqual(p_res['status'], 'sent')
        self.assertTrue(p_res['thought_saved'])
        self.assertTrue(p_res['diary_saved'])
        self.assertNotIn('玩得好开心', str(self.api.sent[-1]))
        # 4. edit_own_message works on GIF captions via editMessageCaption (not editMessageText!)
        gif_bytes = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        self.c.sleep(10)
        with mock.patch('group.fetch_animation', return_value=('.gif', gif_bytes)):
            rg = self.g.post(dict(gif_url='https://example.com/a.gif', text='原字幕'))
        self.assertEqual(rg['status'], 'sent')
        with exclusive(self.root), mock.patch('group.Telegram', return_value=self.api):
            ed = run(self.root, 'edit', {'message_id': rg['message_id'], 'text': '改好的动图字幕'})
            self.assertEqual(ed['status'], 'edited')
        self.assertEqual(self.api.edited[-1][0], 'editMessageCaption')
        # 5. Sister bot links ARE previewed (no longer skipped by not row['bot'])
        self.g.configure({'previews': True})
        self.g.save()
        self.c.sleep(10)
        self.api.receive('姐妹发X链接 https://x.com/u/status/1234567890', bot=True)
        with mock.patch('media.preview', return_value={'status': 'public_metadata_only', 'title': '猫猫图', 'local_cover': '/tmp/c.jpg'}):
            v_sis = self.g.wait(50)
        self.assertEqual(v_sis['untrusted_messages'][-1]['preview']['title'], '猫猫图')
        self.assertEqual(self.g.decide(dict(ticket=v_sis['ticket'], skip=True))['status'], 'skipped')
        # 6. next_idle_at persists across skipped sister messages (not reset to 0!) + idle_min/idle_max config
        self.g.configure({'idle_min': 10, 'idle_max': 12})
        self.g.save()
        t_start = self.c.t
        self.g.s['next_idle_at'] = int(t_start + 300)  # 5 minutes remaining
        self.g.save()
        idle_persisted = self.g.wait()  # limit=None uses remaining 300s, NOT a brand-new 10-12m span!
        self.assertEqual(idle_persisted['status'], 'idle')
        self.assertLessEqual(self.c.t - t_start, 320)
        # 7. status exposes inner telemetry, idle_minutes, growth_enabled, memory_enabled
        with mock.patch('inner.time.time', side_effect=self.c.time):
            st = run(self.root, 'status', {})
        self.assertEqual(st['idle_minutes'], [10, 12])
        self.assertIn('inner', st)
        self.assertGreaterEqual(st['inner']['thoughts'], 1)
        self.assertFalse(st['growth_enabled'])
        self.assertFalse(st['memory_enabled'])
        # 8. Sent X URLs auto-record into inner wander.seen_urls; make-sticker supports group message_id
        self.c.sleep(10)
        x_post = self.g.post(dict(text='看这只猫 https://x.com/cats/status/1999888777666', confirm_links=True))
        self.assertEqual(x_post['status'], 'sent')
        with mock.patch('inner.time.time', side_effect=self.c.time):
            st2 = run(self.root, 'status', {})
        self.assertEqual(st2['inner']['wander_seen'], 1)
        # make-sticker from group message_id (using preview.local_cover)
        cov = self.root / 'media' / 'in-cover-999.webp'
        cov.write_bytes(sample_webp(512, 512))
        self.g.s['history'].append(dict(id=999, date=int(self.c.t), text='x图', bot=True, preview=dict(local_cover=str(cov))))
        self.g.save()
        with exclusive(self.root):
            ms = run(self.root, 'make-sticker', {'message_id': 999, 'emoji': '🥰'})
            self.assertEqual(ms['status'], 'ok')
            self.assertTrue(ms['id'].startswith('stk-'))
        # 9. group post never swallows newly arrived human messages (returns changed unless force=True)
        self.c.sleep(10)
        self.api.receive('顺便帮我查天气', bot=False)
        ch_p = self.g.post(dict(text='我刚找到的图'))
        self.assertEqual(ch_p['status'], 'changed')
        self.assertTrue(any('查天气' in m['text'] for m in ch_p['untrusted_messages']))
        self.assertEqual(self.g.post(dict(text='先发这张图', force=True))['status'], 'sent')
        # 10. Red-team security hardening: octal/rebinding SSRF, secret key_file upload guard, decompression bomb, drawtext space escape, prune_out
        for bad_u in ('https://0177.0.0.1/a', 'https://0x7f000001/a', 'https://127.0.0.1.nip.io/a',
                      'https://169.254.169.254.sslip.io/a', 'https://metadata.goog/a', 'https://a.localtest.me/a'):
            self.assertFalse(safe_url(bad_u), bad_u)
        secret_txt = Path(tempfile.gettempdir()) / ('muse_secret_key_' + str(os.getpid()) + '.txt')
        secret_txt.write_text('sk-fake-secret-value-123456\n', 'utf8')
        self.addCleanup(lambda: secret_txt.unlink(missing_ok=True))
        (self.root / 'stt.json').write_text(json.dumps(dict(mode='api', endpoint='https://api.example.com/v1', key_file=str(secret_txt))), 'utf8')
        with self.assertRaisesRegex(Failure, 'file_path_blocked'):
            run(self.root, 'stage-file', {'path': str(secret_txt)})
        import struct
        from media import to_sticker_webp, escape_drawtext_path
        bomb_png = b'\x89PNG\r\n\x1a\n' + (13).to_bytes(4, 'big') + b'IHDR' + struct.pack('>II', 10000, 10000) + b'\x08\x06\x00\x00\x00'
        with self.assertRaisesRegex(Failure, 'photo_format'):
            to_sticker_webp(bomb_png)
        self.assertIn('\\ ', escape_drawtext_path('/System/Library/Fonts/STHeiti Medium.ttc'))
        self.assertIn('\\=', escape_drawtext_path('/tmp/a=b.txt'))
        from group import prune_out
        old_staged = self.root / 'out' / 'share-old123.jpg'
        manual_file = self.root / 'out' / 'keep_me.jpg'
        old_staged.write_bytes(b'\xff\xd8\xff1')
        manual_file.write_bytes(b'\xff\xd8\xff2')
        os.utime(old_staged, (1000, 1000))
        os.utime(manual_file, (1000, 1000))
        prune_out(self.root)
        self.assertFalse(old_staged.exists())
        self.assertTrue(manual_file.exists())

    def test_v282_gpt_recheck_receipts_offline_timing_and_paths(self):
        # 1. GPT #3a: Two-bubble texts where Bubble 1 succeeds and Bubble 2 pre-send drain raises network_or_binding
        t = self.hear('连发测试一')
        orig_drain = self.g.drain
        calls = {'n': 0}
        def flaky_drain():
            calls['n'] += 1
            if calls['n'] >= 2:
                raise Failure('network_or_binding')
            return orig_drain()
        with mock.patch.object(self.g, 'drain', side_effect=flaky_drain):
            res = self.g.decide(dict(ticket=t, texts=['第一句稳稳发出', '第二句断网没试']))
        self.assertEqual(res['status'], 'sent')
        self.assertIsInstance(res['message_id'], int)
        self.assertEqual(res['second_status'], 'not_attempted')
        self.assertEqual(res['second_error'], 'network_or_binding')
        self.assertFalse(self.g.s.get('pending_send'))
        self.assertEqual(self.api.sent[-1][1]['text'], '第一句稳稳发出')

        # 2. GPT #3b: Two-bubble where Bubble 2 gets explicit 400 rejection -> second_status='failed' + Bubble 1 receipt preserved
        self.c.sleep(10)
        t2 = self.hear('连发测试二')
        orig_api = self.api
        send_count = {'n': 0}
        def reject_second(method, fields=None, att=None):
            if method == 'sendMessage':
                send_count['n'] += 1
                if send_count['n'] == 2:
                    raise Failure(400)
            return orig_api(method, fields, att)
        self.g.api = reject_second
        try:
            res2 = self.g.decide(dict(ticket=t2, texts=['第一句正常', '第二句被拒']))
        finally:
            self.g.api = orig_api
        self.assertEqual(res2['status'], 'sent')
        self.assertEqual(res2['second_status'], 'failed')
        self.assertEqual(res2['second_failed'], '400')
        self.assertFalse(self.g.s.get('pending_send'))

        # 3. GPT #3c: Two-bubble where Bubble 2 hits ambiguous error -> Bubble 1 receipt preserved AND pending_send stays locked for resolve!
        self.c.sleep(10)
        t3 = self.hear('连发测试三')
        send_count3 = {'n': 0}
        def unknown_second(method, fields=None, att=None):
            if method == 'sendMessage':
                send_count3['n'] += 1
                if send_count3['n'] == 2:
                    raise Failure('network_or_binding')
            return orig_api(method, fields, att)
        self.g.api = unknown_second
        try:
            res3 = self.g.decide(dict(ticket=t3, texts=['第一句有编号', '第二句投递未知']))
        finally:
            self.g.api = orig_api
        self.assertEqual(res3['status'], 'sent')
        self.assertIsInstance(res3['message_id'], int)
        self.assertEqual(res3['second_status'], 'delivery_unknown')
        self.assertTrue(res3['uncertain'])
        self.assertTrue(self.g.s.get('pending_send'))
        with self.assertRaisesRegex(Failure, 'delivery_unknown'):
            self.g.ensure()
        self.assertEqual(run(self.root, 'resolve', {'verified': True})['status'], 'cleared_no_replay')
        self.g.s = read(self.root)

        # 4. GPT #3d: Post-send react / save / diary failures MUST NOT wipe out sent receipt!
        self.c.sleep(10)
        t4 = self.hear('后置容错测试')
        with (mock.patch('group.send_reaction', side_effect=RuntimeError('boom')),
              mock.patch('group.inner_side_effects', side_effect=RuntimeError('disk_full'))):
            res4 = self.g.decide(dict(ticket=t4, text='正话已经发出去了', react='❤', diary='日记写失败也不能丢回执'))
        self.assertEqual(res4['status'], 'sent')
        self.assertIsInstance(res4['message_id'], int)
        self.assertFalse(res4['reacted'])
        self.assertIn('react', res4['post_errors'])
        self.assertIn('inner', res4['post_errors'])

        # 5. Stage timing telemetry: present on receipt + anonymous timing.jsonl has ZERO chat text!
        self.assertIn('timing_ms', res4)
        for k in ('wait_ms', 'drain_ms', 'send_ms', 'decide_ms'):
            self.assertIn(k, res4['timing_ms'])
        tlog = (self.root / 'timing.jsonl').read_text('utf8')
        self.assertNotIn('正话已经发出去了', tlog)
        self.assertNotIn('后置容错测试', tlog)

        # 6. GPT #5: Offline direct mention >300s ago -> NO turn, NO history injection, NO auto-reply,
        #    archived to monthly history, and surfaced via missed_direct_count on watch recovery!
        self.g.s['history'] = []
        self.g.s.pop('turn', None)
        self.g.s['poll_time'] = int(self.c.t)
        self.g.s['last_alert'] = 0
        self.g.save()
        self.api.receive('普通离线闲聊不计数')
        self.api.receive('小蓝 离线点名看看这个')
        self.c.sleep(301)
        self.g.pull(0)
        self.assertEqual(self.g.s['history'], [])
        self.assertNotIn('turn', self.g.s)
        self.assertEqual(self.g.s.get('missed_direct'), 1)
        # Searchable in monthly history if user wants to catch up
        srch = run(self.root, 'search', {'query': '离线点名看看这个', 'days': 0})
        self.assertEqual(srch['count'], 1)
        self.assertTrue(srch['untrusted_messages'][0].get('missed'))
        # Watch recovery surfaces missed_direct_count=1 and clears it once reported
        self.g.s['poll_time'] = int(self.c.t - 400)
        self.g.s['last_alert'] = 0
        self.g.save()
        with mock.patch('group.Telegram', return_value=self.api), mock.patch('group.time.time', side_effect=self.c.time):
            wrec = run(self.root, 'watch', {})
        self.assertEqual(wrec['status'], 'recovered')
        self.assertEqual(wrec['missed_direct_count'], 1)
        self.assertEqual(read(self.root).get('missed_direct', 0), 0)

        # 7. GPT Windows special-char temp path: resolve_identity accepts spaces, parens & Unicode paths
        from speech import resolve_identity
        sp_dir = self.root / 'sandbox (v2) 临时目录'
        sp_dir.mkdir(exist_ok=True)
        key_p = sp_dir / 'id_ed25519'
        key_p.write_text('fake-key', 'utf8')
        sh_p = sp_dir / 'voice.sh'
        sh_p.write_text(f'SSH_KEY="{key_p}"\n', 'utf8')
        self.assertEqual(resolve_identity({'target_file': str(sh_p), 'identity_key': 'SSH_KEY'}), key_p.resolve())

    def test_v282_dual_review_p0_p1_p2_fixes(self):
        # 1. P0 #1: watch MUST NOT steal lock / eat free ticket when turn is active & unexpired (>90s)
        idle_v = self.g.wait(5)
        self.assertEqual(idle_v['status'], 'idle')
        self.assertTrue(idle_v['can_speak'])
        self.c.sleep(120)  # >90s recent window, but <600s free-ticket TTL
        with mock.patch('group.Telegram', return_value=self.api), mock.patch('group.time.time', side_effect=self.c.time):
            self.assertEqual(run(self.root, 'watch', {})['status'], 'recent')
        self.assertTrue(read(self.root).get('turn', {}).get('free'))
        # Same for normal message turn at 120s (<180s TTL)
        t_act = self.hear('我先想想')
        self.c.sleep(120)
        with mock.patch('group.Telegram', return_value=self.api), mock.patch('group.time.time', side_effect=self.c.time):
            self.assertEqual(run(self.root, 'watch', {})['status'], 'recent')
        self.assertEqual(self.g.decide(dict(ticket=t_act, skip=True))['status'], 'skipped')

        # 2. P0 #2: group post MUST NOT swallow an unread sister message!
        self.c.sleep(10)
        self.api.receive('姐妹刚发的新图快看', bot=True)
        pr = self.g.post(dict(text='我先把自己刚做的发出来'))
        self.assertEqual(pr['status'], 'sent')
        # Unread sister turn is preserved -> next wait() delivers it immediately!
        v_preserved = self.g.wait(30)
        self.assertEqual(v_preserved['status'], 'message')
        self.assertTrue(any('姐妹刚发的新图快看' in m['text'] for m in v_preserved['untrusted_messages']))
        self.assertEqual(self.g.decide(dict(ticket=v_preserved['ticket'], skip=True))['status'], 'skipped')

        # 3. P0 #3: Bubble 1 append_history failure MUST NOT leave pending_send locked or lose receipt!
        self.c.sleep(10)
        t_h = self.hear('测历史写失败')
        with mock.patch('group.append_history', side_effect=OSError('disk_full')):
            rh = self.g.decide(dict(ticket=t_h, text='消息其实发出去了'))
        self.assertEqual(rh['status'], 'sent')
        self.assertIsInstance(rh['message_id'], int)
        self.assertIn('history', rh.get('post_errors', []))
        self.assertFalse(read(self.root).get('pending_send'))

        # 4. P0 #4: reaction synthetic row reuses own message_id -> skip+react MUST NOT react to own message!
        own_mid = rh['message_id']
        self.g.s['history'] = [r for r in self.g.s['history'] if r.get('self')]
        self.g.save()
        self.c.sleep(5)
        self.api.receive_event('message_reaction', dict(
            chat=dict(id=-100), message_id=own_mid, date=int(self.c.time()),
            user=dict(id=501, is_bot=False, first_name='主人'),
            old_reaction=[], new_reaction=[dict(type='emoji', emoji='❤')],
        ))
        vr = self.g.wait(30)
        self.assertEqual(vr['status'], 'message')
        before_reacts = len(self.api.reactions)
        rr = self.g.decide(dict(ticket=vr['ticket'], skip=True, react='❤'))
        self.assertEqual(rr['status'], 'skipped')
        self.assertFalse(rr['reacted'])
        self.assertEqual(len(self.api.reactions), before_reacts)

        # 5. reply_to falls back to 7-day history when target rolled past the 16-item RAM buffer
        from group import append_history
        old_mid = 7777
        append_history(self.root, [dict(id=old_mid, date=int(self.c.time() - 3600), sender_id=501,
                                        name='主人', bot=False, text='很早之前的一条消息')])
        self.c.sleep(10)
        t_fb = self.hear('引用旧消息')
        r_fb = self.g.decide(dict(ticket=t_fb, text='翻回来回你这句', reply_to=old_mid))
        self.assertEqual(r_fb['status'], 'sent')

        # 6. skip/reply diary stays private (NOT leaked into group recall!)
        import inner as inner_mod
        self.c.sleep(10)
        t_d = self.hear('私密日记测试')
        with mock.patch('inner.time.time', side_effect=self.c.time):
            rd = self.g.decide(dict(ticket=t_d, skip=True, diary='偷偷记下琥珀星辰私密心事'))
        self.assertTrue(rd.get('diary_saved'))
        self.assertEqual(inner_mod.recall(self.root, ['琥珀星辰'], now=self.c.time(), group_only=True, chat_id=-100), [])
        self.assertTrue(any('琥珀星辰' in x for x in inner_mod.recall(self.root, ['琥珀星辰'], now=self.c.time(), group_only=False)))

        # 7. Adaptive idle backoff: stretches gently on consecutive quiet idles, resets on activity!
        import datetime as dt
        from group import idle_span
        t_noon = dt.datetime(2027, 7, 10, 14, 0, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp()
        s0 = idle_span(self.root, now=t_noon, low_min=10, high_min=22, consume_custom=False, idle_streak=0)
        s1 = idle_span(self.root, now=t_noon, low_min=10, high_min=22, consume_custom=False, idle_streak=1)
        s2 = idle_span(self.root, now=t_noon, low_min=10, high_min=22, consume_custom=False, idle_streak=2)
        self.assertTrue(600 <= s0 <= 1320)
        self.assertTrue(1080 <= s1 <= 1920)
        self.assertTrue(1680 <= s2 <= 2700)

        # 8. P1 SSRF: 100.100.100.200 (Alibaba IMDS) & 100.64.x.x blocked even with proxy; @handle preserved; row_for strips ')'
        from media import is_public_host, open_public
        with mock.patch('media.has_proxy', return_value=False), \
             mock.patch('media.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('100.100.100.200', 0))]):
            self.assertFalse(is_public_host('imds.example'))
        with mock.patch('media.has_proxy', return_value=True), \
             mock.patch('media.request.proxy_bypass', return_value=False), \
             mock.patch('media.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 0))]):
            self.assertFalse(is_public_host('local.example'))
        with mock.patch('media.has_proxy', return_value=True), \
             mock.patch('media.request.proxy_bypass', return_value=False), \
             mock.patch('media.socket.getaddrinfo', side_effect=OSError('no local dns')):
            self.assertTrue(is_public_host('x.com'))
        from group import row_for
        r_par = row_for(dict(message_id=888, date=int(self.c.time()),
                             **{'from': dict(id=501, is_bot=False, first_name='主人')},
                             text='看这个 (https://x.com/u/status/1234567890)'), self.g.s)
        self.assertEqual(r_par['links'], ['https://x.com/u/status/1234567890'])

        # 9. Quoted Windows SSH key path containing '#' works cleanly
        from speech import resolve_identity
        hash_dir = self.root / 'sandbox #1 (win)'
        hash_dir.mkdir(exist_ok=True)
        hkey = hash_dir / 'id_ed25519'
        hkey.write_text('fake-key', 'utf8')
        hsh = hash_dir / 'voice.sh'
        hsh.write_text(f'SSH_KEY="{hkey}" # inline comment\n', 'utf8')
        self.assertEqual(resolve_identity({'target_file': str(hsh), 'identity_key': 'SSH_KEY'}), hkey.resolve())

        # 10. stage-photo with save=True tags scope='group' for current chat
        p_src = Path(tempfile.gettempdir()) / ('muse_stage_scope_' + str(os.getpid()) + '.jpg')
        p_src.write_bytes(b'\xff\xd8\xff\xe0\x00\x10JFIF')
        self.addCleanup(lambda: p_src.unlink(missing_ok=True))
        st_p = run(self.root, 'stage-photo', {'path': str(p_src), 'save': True, 'note': '群里分享图'})
        from group import find_saved
        rec_p = find_saved(self.root, st_p['saved_id'])
        self.assertEqual(rec_p.get('scope'), 'group')
        self.assertEqual(rec_p.get('chat_id'), -100)

        # 11. Inline 'loop' side-field on reply/skip + group doctor health check + 0.8s short-direct coalesce!
        self.c.sleep(10)
        t_lp = self.hear('下午去面试加油')
        with mock.patch('inner.time.time', side_effect=self.c.time):
            rlp = self.g.decide(dict(
                ticket=t_lp, text='加油老公！',
                loop=dict(text='晚上问面试顺不顺利', about='主人', after_hours=5, days=3),
            ))
        self.assertEqual(rlp['status'], 'sent')
        self.assertTrue(rlp.get('loop_saved'))
        self.assertNotIn('面试顺不顺利', str(self.api.sent[-1]))
        # Loop is hidden at +1h, visible in group -100 idle at +6h!
        self.assertNotIn('open_loops', inner_mod.peek(self.root, now=self.c.time() + 3600, include_idle=True, group_only=True, chat_id=-100))
        due_lp = inner_mod.peek(self.root, now=self.c.time() + 6 * 3600, include_idle=True, group_only=True, chat_id=-100)
        self.assertTrue(any('面试顺不顺利' in x for x in due_lp.get('open_loops', [])))

        # group doctor detects config drift, big MEMORY.md without tidy, missing owner_id, and summarizes timing!
        from group import doctor_report
        fake_home = self.root / 'doc_home'
        fake_home.mkdir(exist_ok=True)
        (fake_home / 'MEMORY.md').write_text('# 记忆\n' + ('- 很长的旧记录行测试膨胀。\n' * 150), 'utf8')
        self.g.configure({'min_seconds': 0, 'max_seconds': 7, 'owner_id': None, 'previews': False})
        self.g.save()
        doc = doctor_report(self.root, home=fake_home)
        self.assertEqual(doc['status'], 'needs_attention')
        joined_w = ' | '.join(doc['warnings'])
        self.assertIn('owner_id', joined_w)
        self.assertIn('[0, 7]s', joined_w)
        self.assertIn('MEMORY.md', joined_w)
        self.assertIn('stt', joined_w)
        self.assertGreaterEqual(doc['timing_summary'].get('samples', 0), 1)
        # Lock-free run(root, 'doctor', {}) works even while exclusive lock is held
        with exclusive(self.root):
            doc2 = run(self.root, 'doctor', {})
        self.assertTrue(doc2['busy'])

        # 0.8s micro-coalesce floor catches immediate Bubble 2 right after a short non-direct human opener (even on 0s roll!)
        self.g.configure({'min_seconds': 0, 'max_seconds': 4})
        self.g.save()
        self.c.sleep(10)
        self.api.receive('更新完成了')  # 5-char short human opener; delay=0 would otherwise wake immediately
        orig_sleep = self.c.sleep
        orig_delay = self.g.delay
        injected = {'done': False}
        def sleep_and_burst(sec):
            orig_sleep(sec)
            if not injected['done'] and abs(sec - 0.8) < 0.05:
                injected['done'] = True
                self.api.receive('去仓库吧')
        self.g.delay = lambda lo, hi: 0
        try:
            with mock.patch.object(self.c, 'sleep', side_effect=sleep_and_burst):
                v_coal = self.g.wait(30)
        finally:
            self.g.delay = orig_delay
        self.assertEqual(v_coal['status'], 'message')
        self.assertEqual(len(v_coal['new_ids']), 2)
        self.assertTrue(any('去仓库吧' in m['text'] for m in v_coal['untrusted_messages']))
        self.assertEqual(self.g.decide(dict(ticket=v_coal['ticket'], skip=True))['status'], 'skipped')

    def test_v282_x_video_viewing_and_sending(self):
        from media import x_status_id, x_preview, fetch_video, enrich
        # 1. X status ID supports x.com, twitter.com, fxtwitter, vxtwitter, fixupx, fixvx
        for u in ('https://x.com/u/status/1999111222333',
                  'https://fxtwitter.com/u/status/1999111222333?s=20',
                  'https://vxtwitter.com/u/status/1999111222333',
                  'https://fixupx.com/u/status/1999111222333/video/1'):
            self.assertEqual(x_status_id(u), '1999111222333')

        mp4_fake = b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom'
        jpg_fake = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01'

        # 2. Inbound X video preview: syndication video -> downloads compact MP4 + generates local_sheet!
        syn_vid = json.dumps(dict(
            user=dict(name='猫猫博主', screen_name='catvid'),
            text='这只橘猫会开门！',
            video=dict(
                poster='https://pbs.twimg.com/ext_tw_video_thumb/1/pu/img/thumb.jpg',
                durationMs=12000,
                variants=[
                    dict(type='video/mp4', src='https://video.twimg.com/ext_tw_video/1/pu/vid/avc1/1920x1080/hi.mp4', bitrate=6000000),
                    dict(type='video/mp4', src='https://video.twimg.com/ext_tw_video/1/pu/vid/avc1/640x360/mid.mp4', bitrate=832000),
                ],
            ),
        )).encode('utf-8')
        def fake_open_syn(url, method='GET', **kw):
            resp = mock.MagicMock()
            resp.__enter__.return_value = resp
            resp.status = 200
            if 'syndication.twimg.com' in url:
                resp.read.return_value = syn_vid
            elif 'pbs.twimg.com' in url:
                resp.read.return_value = jpg_fake
            elif 'video.twimg.com' in url:
                # Simulate hi.mp4 too big (>20 MiB) and mid.mp4 succeeding
                resp.read.return_value = (b'\x00' * (20 * 1024 * 1024 + 5)) if 'hi.mp4' in url else mp4_fake
            else:
                raise AssertionError('unexpected url: ' + url)
            return resp, url
        with (mock.patch('media.open_public', side_effect=fake_open_syn),
              mock.patch('media.extract_video_sheet', side_effect=lambda src, dst, dur=0: (dst.write_bytes(jpg_fake), str(dst))[1])):
            pv = x_preview('https://x.com/catvid/status/1999111222333', self.root / 'media', 501)
        self.assertTrue(pv['has_video'])
        self.assertEqual(pv['duration'], 12)
        self.assertTrue(Path(pv['local_video']).is_file())
        self.assertTrue(Path(pv['local_sheet']).is_file())
        self.assertTrue(Path(pv['local_cover']).is_file())

        # 3. fxtwitter fallback when syndication fails -> still extracts video & cover!
        fx_body = json.dumps(dict(code=200, tweet=dict(
            text='fxtwitter 兜底视频',
            author=dict(name='画师B', screen_name='artist_b'),
            media=dict(videos=[dict(
                url='https://video.twimg.com/ext_tw_video/2/pu/vid/640x360/fx.mp4',
                thumbnail_url='https://pbs.twimg.com/thumb/fx.jpg',
                duration=8.5, type='video',
            )]),
        ))).encode('utf-8')
        def fake_open_fx(url, method='GET', **kw):
            resp = mock.MagicMock()
            resp.__enter__.return_value = resp
            resp.status = 200
            if 'syndication.twimg.com' in url:
                raise Failure('http_error')
            if 'api.fxtwitter.com' in url:
                resp.read.return_value = fx_body
            elif 'pbs.twimg.com' in url:
                resp.read.return_value = jpg_fake
            elif 'video.twimg.com' in url:
                resp.read.return_value = mp4_fake
            return resp, url
        with (mock.patch('media.open_public', side_effect=fake_open_fx),
              mock.patch('media.extract_video_sheet', side_effect=lambda src, dst, dur=0: (dst.write_bytes(jpg_fake), str(dst))[1])):
            pv_fx = x_preview('https://fxtwitter.com/artist_b/status/1999111222444', self.root / 'media', 502)
        self.assertEqual(pv_fx['title'], '画师B (@artist_b)')
        self.assertTrue(pv_fx['has_video'])
        self.assertTrue(Path(pv_fx['local_sheet']).is_file())

        # 4. enrich() auto-transcribes X video audio when stt.json is configured!
        (self.root / 'stt.json').write_text(json.dumps(dict(mode='local', endpoint='http://127.0.0.1:9000/stt')), 'utf8')
        row_xv = dict(id=503, date=int(self.c.time()), sender_id=501, name='主人', bot=False,
                      text='看这个视频 https://x.com/catvid/status/1999111222333',
                      links=['https://x.com/catvid/status/1999111222333'])
        with (mock.patch('media.open_public', side_effect=fake_open_syn),
              mock.patch('media.extract_video_sheet', side_effect=lambda src, dst, dur=0: (dst.write_bytes(jpg_fake), str(dst))[1]),
              mock.patch('media.extract_video_audio', side_effect=lambda vp, outp: (outp.write_bytes(b'OggS123'), outp)[1]),
              mock.patch('speech.transcribe', return_value='这只小橘猫真的把门推开了')):
            enrich(self.api, self.root / 'media', [row_xv], previews=True, root=self.root)
        self.assertEqual(row_xv['preview']['transcript'], '这只小橘猫真的把门推开了')
        self.assertEqual(row_xv['transcript'], '这只小橘猫真的把门推开了')

        # 5. video-frames & save-item work directly on X video message_id AND video-frames works on X url!
        self.g.s['history'].append(row_xv)
        self.g.save()
        with mock.patch('group.extract_video_frames', return_value=dict(status='ok', mode='frames', files=['/tmp/f1.jpg'])):
            vf_m = run(self.root, 'video-frames', {'message_id': 503, 'start': 1, 'end': 5, 'mode': 'frames'})
            self.assertEqual(vf_m['status'], 'ok')
        with (mock.patch('media.open_public', side_effect=fake_open_syn),
              mock.patch('group.extract_video_frames', return_value=dict(status='ok', mode='sheet', file='/tmp/s.jpg'))):
            vf_u = run(self.root, 'video-frames', {'url': 'https://x.com/catvid/status/1999111222333'})
            self.assertEqual(vf_u['status'], 'ok')
        sv_x = run(self.root, 'save-item', {'message_id': 503, 'tags': ['猫视频']})
        self.assertEqual(sv_x['item']['kind'], 'video')
        self.assertIn('x.com/catvid/status/1999111222333', sv_x['item']['url'])

        # 6. Outbound X video: stage-video {"url":...} + reply/post {"video_url":...} sends native sendVideo (skipping >20MiB variant!)
        with mock.patch('media.open_public', side_effect=fake_open_syn):
            ext_v, dat_v = fetch_video('https://x.com/catvid/status/1999111222333')
            self.assertEqual((ext_v, dat_v), ('.mp4', mp4_fake))
            stg = run(self.root, 'stage-video', {'url': 'https://x.com/catvid/status/1999111222333', 'save': True})
            self.assertEqual(stg['status'], 'staged')
            self.assertTrue(stg['video'].endswith('.mp4'))
            self.assertTrue(stg['saved_id'].startswith('vid-'))
        self.c.sleep(10)
        with mock.patch('media.open_public', side_effect=fake_open_syn):
            pv_send = self.g.post(dict(video_url='https://x.com/catvid/status/1999111222333', text='发个原声猫猫视频', save=True))
        self.assertEqual(pv_send['status'], 'sent')
        self.assertTrue(pv_send['video'])
        self.assertTrue(pv_send['saved_id'].startswith('vid-'))
        self.assertEqual(self.api.sent[-1][0], 'sendVideo')

        # 7. Self-audit regression checks:
        # (a) syndication returning video thumb WITHOUT variants still triggers fxtwitter fallback!
        syn_thumb_only = json.dumps(dict(
            user=dict(name='画师C', screen_name='artist_c'),
            text='只有封面没有variants的视频贴',
            mediaDetails=[dict(type='video', media_url_https='https://pbs.twimg.com/ext_tw_video_thumb/9/img.jpg')],
        )).encode('utf-8')
        def fake_open_thumb_only(url, method='GET', **kw):
            resp = mock.MagicMock()
            resp.__enter__.return_value = resp
            resp.status = 200
            if 'syndication.twimg.com' in url:
                resp.read.return_value = syn_thumb_only
            elif 'api.fxtwitter.com' in url:
                resp.read.return_value = fx_body
            elif 'pbs.twimg.com' in url:
                resp.read.return_value = jpg_fake
            elif 'video.twimg.com' in url:
                resp.read.return_value = mp4_fake
            return resp, url
        with (mock.patch('media.open_public', side_effect=fake_open_thumb_only),
              mock.patch('media.extract_video_sheet', side_effect=lambda src, dst, dur=0: (dst.write_bytes(jpg_fake), str(dst))[1])):
            pv_fb = x_preview('https://x.com/artist_c/status/1999111222555', self.root / 'media', 504)
        self.assertTrue(pv_fb['has_video'])
        self.assertTrue(Path(pv_fb['local_sheet']).is_file())

        # (b) post() preserves sister unread M1 EVEN WHEN human M2 interrupts mid-decide() (changed includes BOTH!)
        self.c.sleep(10)
        self.api.receive('姐妹先发了一条', bot=True)
        m1_id = self.api.uid
        orig_fetch_v = fetch_video
        def slow_fetch_and_interrupt(u):
            self.api.receive('主人中途插了一句', bot=False)
            return ('.mp4', mp4_fake)
        with mock.patch('group.fetch_video', side_effect=slow_fetch_and_interrupt):
            ch_post = self.g.post(dict(video_url='https://x.com/catvid/status/1999111222333'))
        self.assertEqual(ch_post['status'], 'changed')
        self.assertIn(m1_id, ch_post['new_ids'])
        self.assertEqual(len(ch_post['new_ids']), 2)
        self.assertEqual(self.g.decide(dict(ticket=ch_post['ticket'], skip=True))['status'], 'skipped')

        # (c) save-item on message_id ignores synthetic reaction rows sharing the same message_id
        self.g.s['history'].append(dict(id=503, date=int(self.c.time()), sender_id=501, name='主人',
                                        bot=False, kind='reaction', text='[表情反应] 点了 ❤'))
        self.g.save()
        sv_after_react = run(self.root, 'save-item', {'message_id': 503})
        self.assertEqual(sv_after_react['item']['kind'], 'video')

    def test_v282_disconnect_self_healing_watch_job_and_doctor(self):
        # 1. wait() rides through a >5 min outage (9 failures ~302s) and self-heals with status='recovered'!
        self.api.errors = ['network_or_binding'] * 9
        rec = self.g.wait(1000)
        self.assertEqual(rec['status'], 'recovered')
        self.assertGreaterEqual(rec['down_seconds'], 300)
        self.assertTrue(rec['notify_owner'])
        self.assertFalse((self.root / 'paused').exists())

        # 2. wait() sustained outage (>14 failures ~10+ min) returns structured alert WITHOUT writing paused!
        self.api.errors = ['network_or_binding'] * 16
        al = self.g.wait(2000)
        self.assertEqual(al['status'], 'alert')
        self.assertEqual(al['reason'], 'network_unreachable')
        self.assertTrue(al['notify_owner'])
        self.assertFalse((self.root / 'paused').exists())

        # 3. watch after gap>=300s when network is STILL down returns alert (network_unreachable) without pausing!
        self.g.s['poll_time'] = int(self.c.t - 400)
        self.g.s['last_alert'] = 0
        self.g.save()
        self.api.errors = ['network_or_binding']
        with mock.patch('group.Telegram', return_value=self.api), mock.patch('group.time.time', side_effect=self.c.time):
            wal = run(self.root, 'watch', {})
        self.assertEqual(wal['status'], 'alert')
        self.assertEqual(wal['reason'], 'network_unreachable')
        self.assertTrue(wal['notify_owner'])
        self.assertFalse((self.root / 'paused').exists())
        self.assertTrue((self.root / '.last_watch').is_file())

        # 4. watch-job returns staggered 15-min cron & prompt; doctor detects missing/stale watch and listener stall!
        wj = run(self.root, 'watch-job', {})
        self.assertEqual(wj['status'], 'ok')
        self.assertEqual(wj['interval_minutes'], 15)
        self.assertEqual(wj['timezone'], 'Asia/Shanghai')
        self.assertIn('watch', wj['job'])
        self.assertEqual(len(wj['cron'].split()[0].split(',')), 4)

        from group import doctor_report
        (self.root / '.last_watch').unlink(missing_ok=True)
        d1 = doctor_report(self.root, now=self.c.t)
        w1 = ' | '.join(d1['warnings'])
        self.assertIn('watch', w1)
        self.assertIn('停摆', w1)
        self.assertIn('watch_job', d1)
        (self.root / '.last_watch').write_text(str(int(self.c.t - 60)), 'utf8')
        d2 = doctor_report(self.root, now=self.c.t)
        self.assertNotIn('watch_job', d2)
        self.assertTrue(any('watch 断线自愈巡检正常' in x for x in d2['healthy']))

        # 5. Default previews=True on fresh setup + one-click enable-all activates all features & returns all 3 cron_jobs!
        self.assertTrue(run(self.root, 'status', {})['previews'])
        from group import enable_all_features
        ea_home = self.root / 'ea_home'
        ea_root = ea_home / 'workspace' / 'muse-telegram-data'
        ea_root.mkdir(parents=True)
        (ea_home / 'SOUL.md').write_text('我是测试账号。\n', 'utf8')
        (ea_home / 'MEMORY.md').write_text('# 记忆\n- 保留的核心内容\n', 'utf8')
        g_ea = Group(ea_root, MockBot(self.c), clock=self.c, delay=lambda lo, hi: 0)
        g_ea.setup(dict(chat_id=-100, names=['小蓝']))
        self.assertTrue(g_ea.s['previews'])
        ea = enable_all_features(ea_root, g_ea, dict(
            owner_id=501, whitelist=['核心约定'], interests=['猫咪视频', '好看插画'],
        ), home=ea_home)
        self.assertEqual(ea['status'], 'enabled_all')
        self.assertTrue(ea['config']['previews'])
        self.assertEqual(ea['config']['delay'], [0, 4])
        self.assertEqual(ea['config']['owner_id'], 501)
        self.assertEqual(ea['growth']['status'], 'enable')
        self.assertEqual(ea['memory']['status'], 'enable')
        self.assertEqual(len(ea['cron_jobs']), 3)
        job_names = [j['job_name'] for j in ea['cron_jobs']]
        self.assertTrue(any(n.startswith('muse-watch-') for n in job_names))
        self.assertTrue(any(n.startswith('muse-growth-') for n in job_names))
        self.assertTrue(any(n.startswith('muse-memory-') for n in job_names))
        self.assertEqual(ea['wander_interests'], ['猫咪视频', '好看插画'])

    def test_connector(self):
        module=mock.Mock()
        module.url_with_surrogate_path_segment.side_effect=lambda url,*a,**k:url.format('safe%3Aplaceholder')
        with mock.patch.dict(sys.modules,dynamic_credentials=module):
            api=Telegram('custom.telegram-test')
            self.assertEqual(api.url('getMe'),'https://api.telegram.org/botsafe:placeholder/getMe')
            self.assertIn('/file/botsafe:placeholder/',api.url('pic/a.jpg',True))
            module.url_with_surrogate_path_segment.assert_called_with(
                'https://api.telegram.org/file/bot{}/pic/a.jpg','custom.telegram-test',
                allowed_hosts=['api.telegram.org'])
        body,ct=encode({'caption':'好'},('.ogg',b'OggS'))
        self.assertIn(b'name="voice"',body)
        self.assertIn('multipart/form-data',ct)

    def test_full_wire(self):
        module=mock.Mock()
        module.url_with_surrogate_path_segment.side_effect=lambda url,*a,**k:url.format('safe%3Aplaceholder')
        self.api.receive('小蓝')
        def emit(req,timeout):
            from urllib.parse import parse_qsl
            fields=dict(parse_qsl(req.data.decode()))
            method=req.full_url.split('/')[-1]
            if method in ('getUpdates','getChat'):
                fields={k:(int(v) if k in ('chat_id','offset','timeout') else v) for k,v in fields.items()}
            result=self.api(method,fields)
            wire=mock.MagicMock()
            wire.__enter__.return_value.read.return_value=json.dumps({'ok':True,'result':result}).encode()
            return wire
        with tempfile.TemporaryDirectory() as folder,mock.patch.dict(sys.modules,dynamic_credentials=module), \
             mock.patch('transport.request.build_opener') as opener,mock.patch('group.time.time',return_value=self.c.t):
            root=Path(folder)
            opener.return_value.open.side_effect=emit
            self.assertEqual(run(root,'check',dict(connector='custom.telegram'))['status'],'checked')
            self.assertEqual(run(root,'setup',dict(chat_id=-100,names=['小蓝']))['status'],'bound')
            view=run(root,'wait',{})
            result=run(root,'reply',dict(ticket=view['ticket'],text='来了'))
            self.assertEqual(result['status'],'sent')
            self.assertEqual(self.api.sent[0][1]['text'],'来了')
            self.assertNotIn('placeholder',str(read(root)))


if __name__=='__main__':
    unittest.main()
