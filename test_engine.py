"""Unit tests and offline integration: real FFmpeg; injected test doubles for AI."""
import dataclasses, io, json, os, shutil, subprocess, tempfile, threading, unittest, wave
from pathlib import Path
from unittest.mock import patch
import engine

class OllamaTags(io.BytesIO):
    """HTTP response double for Ollama's local tags endpoint."""
    status = code = 200
    reason = 'OK'
    msg = None

    def info(self):
        return {}

    def __init__(self, *names):
        models = [dict(name=name, model=name, modified_at='2026-12-27T08:00:00Z', size=123,
                       digest='a'*64, details={'parent_model':'','format':'gguf','family':'qwen2',
                       'families':['qwen2'],'parameter_size':'3.0B','quantization_level':'Q4_K_M'})
                  for name in names]
        super().__init__(json.dumps({'models':models}).encode())


class Core(unittest.TestCase):
    def test_job_log_handles_legacy_console_without_changing_unicode_callbacks(self):
        text = 'Ổ lưu còn 2 GiB trống. Lồng tiếng: câu 1 ×1.2 你好'
        data = io.BytesIO()
        messages = []
        with io.TextIOWrapper(data, encoding='cp1258', write_through=True) as console, patch('sys.stdout', console):
            engine.Job(log=messages.append).log(text)
            try:
                engine.Job().log(text)
            except UnicodeEncodeError:
                self.fail('The default console must not abort a job for unencodable characters')
            self.assertIn(b'2 GiB', data.getvalue())
            self.assertEqual(console.errors, 'strict')
        self.assertEqual(messages, [text])


    def test_ollama_preflight_reports_installed_local_alternatives_without_substituting(self):
        with tempfile.TemporaryDirectory() as d, patch('http.client.HTTPConnection') as connect:
            connection=connect.return_value
            connection.getresponse.return_value=OllamaTags('qwen2.5:3b','remote:cloud','qwen2.5:3b')
            s=engine.Settings(d,translator='ollama',ollama_model='qwen2.5:7b')
            with self.assertRaises(RuntimeError) as error:
                engine.preflight('test.mp4',s,engine.Job(),translation_only=True)
            self.assertEqual(getattr(error.exception,'available',None),('qwen2.5:3b',))
            self.assertIn('ollama pull qwen2.5:7b',str(error.exception))
            self.assertEqual(s.ollama_model,'qwen2.5:7b')
            connect.assert_called_once_with('127.0.0.1',11434,timeout=6)
            connection.request.assert_called_once_with('GET','/api/tags')

    def test_ollama_preflight_keeps_latest_alias_without_renaming_setting(self):
        with tempfile.TemporaryDirectory() as d, patch('http.client.HTTPConnection') as connect:
            connect.return_value.getresponse.return_value=OllamaTags('qwen2.5:latest')
            s=engine.Settings(d,translator='ollama',ollama_model='qwen2.5')
            engine.preflight('test.mp4',s,engine.Job(),translation_only=True)
            self.assertEqual(s.ollama_model,'qwen2.5')

    def test_timestamp_long(self):
        self.assertEqual(engine.timestamp(3661.234),'01:01:01,234')
        self.assertAlmostEqual(engine.parse_time('01:01:01,234'),3661.234)
        self.assertEqual(engine.timestamp(90000),'25:00:00,000')
    def test_time_invalid(self):
        for t in ('-1','00:60:01','nan','foo'):
            with self.subTest(t=t),self.assertRaises(ValueError): engine.parse_time(t)
    def test_ranges_long(self):
        self.assertEqual(len(engine.make_ranges(7201,5)),25)
        self.assertEqual(engine.make_ranges(3600,5)[-1],(3300,3600))
        self.assertEqual(engine.make_ranges(.1,5),[(0,.1)])
    def test_url_validation(self):
        for url in ('https://www.youtube.com/watch?v=XeRUKsAiDS4','https://youtu.be/XeRUKsAiDS4','https://www.youtube.com/shorts/XeRUKsAiDS4'):
            self.assertEqual(engine.youtube_id(url),'XeRUKsAiDS4')
        for url in ('https://other.example/watch?v=XeRUKsAiDS4','https://youtube.com.evil.test/watch?v=XeRUKsAiDS4','https://youtube.com/playlist?list=123','https://user@youtube.com/watch?v=XeRUKsAiDS4'):
            with self.assertRaises(ValueError): engine.youtube_id(url)
    def test_youtube_requires_permission(self):
        with tempfile.TemporaryDirectory() as d,self.assertRaises(ValueError):
            engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',Path(d),engine.Settings(d),engine.Job())
    def test_youtube_retries_transient_download_and_reuses_result(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); settings=engine.Settings(d,allow_youtube=True,youtube_quality=720)
            dest=root/'downloads'/'XeRUKsAiDS4'/'720'/'source.mkv'
            part=dest.with_suffix('.mkv.part'); calls=[]; logs=[]; job=engine.Job(logs.append)
            def run(cmd):
                calls.append(cmd)
                if len(calls)==1:
                    part.write_bytes(b'in-progress')
                    raise RuntimeError('python lỗi (1):\nERROR: unable to download video data: [Errno 110] Connection timed out')
                self.assertEqual(part.read_bytes(),b'in-progress')
                dest.write_bytes(b'downloaded')
            with patch.object(job,'run',side_effect=run),patch('engine.probe',return_value=(2,True)):
                self.assertEqual(engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',root,settings,job),dest)
                self.assertEqual(engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',root,settings,job),dest)
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[0],calls[1]); self.assertIn('--continue',calls[1])
            self.assertTrue(any('thử lại' in line.lower() for line in logs))
    def test_youtube_gives_up_after_second_transient_error(self):
        with tempfile.TemporaryDirectory() as d:
            job=engine.Job(lambda _:None)
            with patch.object(job,'run',side_effect=RuntimeError('ERROR: HTTP Error 503: Service Unavailable')) as run:
                with self.assertRaisesRegex(RuntimeError,'sau khi thử lại') as error:
                    engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',Path(d),engine.Settings(d,allow_youtube=True),job)
            self.assertEqual(run.call_count,2)
            self.assertTrue(error.exception.offer_local)
    def test_youtube_stops_on_access_restriction_without_retry(self):
        for reason, message in [('Sign in to confirm your age','đăng nhập'),('Private video','riêng tư'),
                                ('HTTP Error 403: Forbidden','truy cập'),('HTTP Error 429: Too Many Requests','giới hạn')]:
            with self.subTest(reason=reason),tempfile.TemporaryDirectory() as d:
                job=engine.Job(lambda _:None)
                failure=RuntimeError('WARNING: Connection timed out\nERROR: [youtube] '+reason)
                with patch.object(job,'run',side_effect=failure) as run:
                    with self.assertRaisesRegex(RuntimeError,message) as error:
                        engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',Path(d),engine.Settings(d,allow_youtube=True),job)
                self.assertEqual(run.call_count,1)
                self.assertFalse(error.exception.offer_local)
    def test_youtube_cancel_does_not_retry_or_offer_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            job=engine.Job(lambda _:None)
            def fail_and_stop(_):
                job.stop.set()
                raise RuntimeError('ERROR: Connection timed out')
            with patch.object(job,'run',side_effect=fail_and_stop) as run:
                with self.assertRaises(engine.Cancelled):
                    engine.fetch_youtube('https://youtu.be/XeRUKsAiDS4',Path(d),engine.Settings(d,allow_youtube=True),job)
            self.assertEqual(run.call_count,1)
    def test_srt_unicode_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.srt'; a=[engine.Cue(0,1.234,'Lục tổng, chào cô!'),engine.Cue(3661,3662,'Ôn Đường.')]; engine.write_srt(p,a); self.assertEqual(engine.read_srt(p),a)
    def test_srt_rejects_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.srt'; p.write_text('1\n00:00:03,000 --> 00:00:02,000\nabc\n',encoding='utf8')
            with self.assertRaises(ValueError): engine.read_srt(p)
    def test_normalize(self):
        a=engine.normalize([engine.Cue(1,3,'你好'),engine.Cue(2,4,'你好'),engine.Cue(3,5,'再见')]); self.assertEqual(a,[engine.Cue(1,3,'你好'),engine.Cue(3,5,'再见')])
    def test_quality_flags(self):
        a=[engine.Cue(1,4,'你好'),engine.Cue(2,2.3,'Một câu nói quá nhanh'),engine.Cue(3,15,'Chào')]; q=engine.quality_report(a,14)
        self.assertIn('Còn chữ Trung',q[0]); self.assertIn('Chồng thời gian',q[1]); self.assertIn('Chồng thời gian',q[2]); self.assertIn('Sai thời gian/nội dung',q[2]); self.assertIn('Quá ngắn',q[1])
    def test_glossary_replacement(self):
        self.assertEqual(engine.replace_aliases('Chào Lu Chen!',{'replace_vi':{'Lu Chen':'Lục Trầm'}}),'Chào Lục Trầm!')
    def test_ass_aspect_and_escape(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.ass'; engine.write_ass(p,[engine.Cue(0,1,'{\\pos(10,10)} Xin chào')],engine.Settings(td), (1080,1920)); text=p.read_text(encoding='utf-8'); self.assertIn('PlayResX: 405',text); self.assertIn('Xin chào',text); self.assertNotIn('{\\pos',text)
    def test_settings(self):
        for kw in ({'chunk_minutes':0},{'margin':30},{'audio_track':-1},{'youtube_quality':123},{'translator':'ollama','ollama_model':'qwen:cloud'},{'translator':'ollama','ollama_model':'x-CLOUD'}):
            with self.subTest(kw=kw),self.assertRaises(ValueError): engine.Settings('out',**kw).validate()
    def test_project_lock(self):
        with tempfile.TemporaryDirectory() as td,engine.project_lock(td):
            with self.assertRaises(RuntimeError):
                with engine.project_lock(td): pass
        with tempfile.TemporaryDirectory() as td:
            with engine.project_lock(td): pass
            with engine.project_lock(td): pass
    def test_cancel(self):
        event=threading.Event(); event.set()
        with self.assertRaises(engine.Cancelled): engine.Job(stop=event).check()
    def test_ollama_structured_and_split_retry(self):
        # Exercise JSON schema, ID ordering, context, and recursion without an Ollama server.
        class Response:
            def __init__(self,data): self.data=json.dumps(data).encode()
            def __enter__(self): return self
            def __exit__(self,*_): pass
            def read(self,*_): return self.data
        requests=[]
        def open_(req,timeout):
            body=json.loads(req.data); payload=json.loads(body['messages'][1]['content']); ids=[x['id'] for x in payload['lines']]; requests.append(payload)
            lines=[] if len(ids)>1 else [{'id':ids[0],'vi':'Xin chào'}]
            return Response({'message':{'content':json.dumps({'translations':lines})}})
        t=engine.OllamaTranslator(engine.Settings('out',translator='ollama',dialogue_style='modern'),{'names':{},'replace_vi':{}},engine.Job(lambda _:None))
        cues=[engine.Cue(i,i+1,'你好') for i in range(4)]
        with patch('engine.urllib.request.urlopen',side_effect=open_): result=t.run(cues,1,3,engine.Job(lambda _:None))
        self.assertEqual(result,['Xin chào','Xin chào']); self.assertEqual(len(requests),4); self.assertEqual(requests[0]['style'],'modern'); self.assertEqual(requests[0]['previous_context'],['你好']); self.assertEqual(requests[0]['next_context'],['你好'])
        self.assertEqual(requests[-1]['previous_translations'],[{'id':1,'zh':'你好','vi':'Xin chào'}])
    def test_ollama_single_timeout_uses_bounded_plain_retry(self):
        import io
        cues=[engine.Cue(i,i+1,'你好') for i in range(4)]
        requests=[]
        def fake(req,timeout):
            payload=json.loads(req.data); requests.append((payload,timeout))
            if len(requests)==1: raise TimeoutError('timed out')
            return io.BytesIO(json.dumps({'done':True,'done_reason':'stop','message':{'content':'Xin chào!'}}).encode())
        t=engine.OllamaTranslator(engine.Settings('out',translator='ollama'),{'names':{},'replace_vi':{}},engine.Job(lambda _:None))
        with patch('engine.urllib.request.urlopen',side_effect=fake):
            self.assertEqual(t.run(cues,1,2,engine.Job(lambda _:None)),['Xin chào!'])
        self.assertEqual(len(requests),2)
        first,second=[p for p,_ in requests]
        self.assertIn('format',first); self.assertNotIn('format',second)
        self.assertEqual(first['model'],second['model'])
        self.assertTrue(0<first['options']['num_predict']<=2048)
        self.assertTrue(0<second['options']['num_predict']<=512)
        self.assertEqual(second['options']['num_ctx'],4096)
        self.assertEqual(json.loads(second['messages'][1]['content'])['line'],'你好')
        self.assertEqual([t for _,t in requests],[120,120])
    def test_ollama_truncated_response_not_checkpointed(self):
        import io
        cues=[engine.Cue(0,1,'你好')]
        def fake(req,timeout):
            payload=json.loads(req.data)
            if 'format' in payload:
                raw={'done':True,'done_reason':'length','message':{'content':json.dumps({'translations':[{'id':0,'vi':'Xin'}]})}}
            else:
                raw={'done':True,'done_reason':'stop','message':{'content':'你好'}}
            return io.BytesIO(json.dumps(raw).encode())
        t=engine.OllamaTranslator(engine.Settings('out',translator='ollama'),{'names':{},'replace_vi':{}},engine.Job(lambda _:None))
        with patch('engine.urllib.request.urlopen',side_effect=fake) as f:
            with self.assertRaisesRegex(RuntimeError,'Dịch câu 1'): t.run(cues,0,1,engine.Job(lambda _:None))
            self.assertEqual(f.call_count,2)
    def test_ollama_history_and_context(self):
        import io
        cues=[engine.Cue(i,i+1,f'句子{i}') for i in range(30)]; requests=[]
        def fake(req,timeout):
            payload=json.loads(json.loads(req.data)['messages'][1]['content']); requests.append(payload)
            return io.BytesIO(json.dumps({'message':{'content':json.dumps({'translations':[{'id':line['id'],'vi':'Câu dịch'} for line in payload['lines']]})}}).encode())
        t=engine.OllamaTranslator(engine.Settings('out',translator='ollama',film_context='Chuyển giao cảm giác'),{'names':{},'replace_vi':{}},engine.Job(lambda _:None)); t.set_history([engine.Cue(i,i+1,'Đã dịch') for i in range(16)])
        with patch('engine.urllib.request.urlopen',side_effect=fake): self.assertEqual(t.run(cues,16,18,engine.Job(lambda _:None)),['Câu dịch']*2)
        self.assertEqual(requests[0]['film_context'],'Chuyển giao cảm giác'); self.assertEqual(len(requests[0]['previous_context']),12); self.assertEqual(len(requests[0]['next_context']),12); self.assertEqual(requests[0]['previous_translations'][0]['id'],4); self.assertEqual(requests[0]['previous_translations'][-1]['vi'],'Đã dịch')

class FakeTranslator:
    calls=0
    def __init__(self,s,g,j): pass
    def run(self,cues,a,b,j): FakeTranslator.calls+=1; return ['Lục tổng, xin chào!' for _ in cues[a:b]]
    def close(self): pass

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class Integration(unittest.TestCase):
    def setUp(self): self.temp=tempfile.TemporaryDirectory(prefix='avs_test_'); self.d=Path(self.temp.name); self.out=self.d/'out'; self.job=engine.Job(lambda _:None); FakeTranslator.calls=0
    def tearDown(self): self.temp.cleanup()
    def make_video(self,name='phim mau.mp4',duration=4,size='320x180',fps=10,audio=True):
        video=self.d/name; cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i',f'color=c=blue:s={size}:r={fps}:d={duration}']
        if audio: cmd+=['-f','lavfi','-i',f'sine=frequency=440:duration={duration}']
        cmd+=['-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p']+(['-c:a','aac','-shortest'] if audio else ['-an'])+[video]; self.job.run(cmd,quiet=True); return video
    def source_srt(self,cues): p=self.d/'nguon.zh.srt'; engine.write_srt(p,cues); return p
    def meta(self,root): return engine.load_json(root/'project.json')
    def test_chunk_checkpoint_cancel_resume(self):
        video=self.make_video(duration=62,size='160x90',fps=5); calls=[]; stop=threading.Event()
        class FakeWhisper:
            def __init__(self,s,j): pass
            def run(self,wav,j):
                with wave.open(str(wav)) as w: self_len=w.getnframes()/w.getframerate()
                calls.append(self_len)
                if len(calls)==2: stop.set(); j.check()
                if self_len>10: return [engine.Cue(1,2,'你好'),engine.Cue(59,60,'陆总')]
                return [engine.Cue(2,3,'陆总'),engine.Cue(4,4.8,'温棠')]
            def close(self): pass
        s=engine.Settings(str(self.out),chunk_minutes=1,mode='srt')
        with self.assertRaises(engine.Cancelled): engine.process_video(video,s,engine.Job(lambda _:None,stop=stop),FakeWhisper,FakeTranslator)
        root=engine.project_path(self.out,video); self.assertTrue((root/'run.json').exists()); self.assertEqual(len(list(root.glob('.cache/asr_*/*.json'))),1)
        stop.clear(); result=engine.process_video(video,s,self.job,FakeWhisper,FakeTranslator); self.assertTrue(root.samefile(result)); self.assertEqual(len(calls),3); self.assertEqual(FakeTranslator.calls,1)
        cues=engine.read_srt(self.meta(root)['vi']); self.assertEqual(len(cues),3); self.assertAlmostEqual(cues[-1].start,61)
        engine.process_video(video,s,self.job,FakeWhisper,FakeTranslator); self.assertEqual(len(calls),3); self.assertEqual(FakeTranslator.calls,1); self.assertFalse((root/'run.json').exists())
    def test_translation_retry_and_revision_isolation(self):
        video=self.make_video(duration=40,size='160x90',fps=2,audio=False); source=self.source_srt([engine.Cue(i,i+.4,'你好') for i in range(34)]); s=engine.Settings(str(self.out),source_srt=str(source),mode='srt'); calls=[]
        class FailSecond(FakeTranslator):
            def run(self,cues,a,b,j):
                calls.append(a)
                if a==32 and calls.count(32)==1: raise RuntimeError('simulated interruption')
                return ['Xin chào' for _ in cues[a:b]]
        with self.assertRaises(RuntimeError): engine.process_video(video,s,self.job,translator_factory=FailSecond)
        root=engine.process_video(video,s,self.job,translator_factory=FailSecond); self.assertEqual(calls,[0,32,32]); m=self.meta(root); edited=Path(m['revision'])/'edited.vi.srt'; engine.write_srt(edited,[engine.Cue(1,2,'Đã sửa thủ công')]); s2=dataclasses.replace(s,dialogue_style='modern'); engine.process_video(video,s2,self.job,translator_factory=FakeTranslator); m2=self.meta(root); self.assertNotEqual(m['revision'],m2['revision']); self.assertTrue(edited.exists()); self.assertFalse((Path(m2['revision'])/'edited.vi.srt').exists()); self.assertEqual(len(list(root.glob('.cache/asr_*/all.json'))),1)
    def test_long_video_61_minutes_soft_remux(self):
        video=self.make_video('long.mp4',duration=3662,size='96x54',fps=1,audio=False); source=self.source_srt([engine.Cue(0.2,1,'你好'),engine.Cue(3599,3600,'再见'),engine.Cue(3660,3661,'陆总')]); s=engine.Settings(str(self.out),source_srt=str(source),mode='soft'); root=engine.process_video(video,s,self.job,translator_factory=FakeTranslator); m=self.meta(root); out=Path(m['rendered']); self.assertGreater(engine.probe(out)[0],3660); cues=engine.read_srt(m['vi']); self.assertEqual(cues[-1].start,3660)
        extracted=self.d/'extracted.srt'; self.job.run(['ffmpeg','-v','error','-y','-copyts','-i',out,'-map','0:s:0',extracted],quiet=True); self.assertEqual(engine.read_srt(extracted)[-1].start,3660)
    def test_subtitle_background_follows_text_and_hides_between_cues(self):
        video=self.make_video(audio=False)
        src=self.source_srt([engine.Cue(.2,1,'Chào'),engine.Cue(1.5,2.5,'Xin chào, đây là một câu dài hơn.')])
        dest=self.d/'vietsub.mp4'
        engine.render(video,src,dest,engine.Settings(str(self.out),mode='hard',encoder='libx264'),self.job)
        def frame(at):
            return subprocess.check_output(['ffmpeg','-v','error','-ss',str(at),'-i',str(dest),
                                            '-frames:v','1','-threads','1','-pix_fmt','rgb24','-f','rawvideo','-'],timeout=15)
        blank=frame(1.2)
        def changed_width(at):
            data=frame(at)
            self.assertEqual(len(data),320*180*3)
            changed={i//3%320 for i in range(2,len(data),3) if blank[i]-data[i]>45}
            self.assertFalse(changed & set(range(20)))
            self.assertFalse(changed & set(range(300,320)))
            return len(changed)
        short,long=changed_width(.5),changed_width(2)
        self.assertGreater(short,10)
        self.assertGreater(long,short*2)
        data=frame(.5)
        center=[data[i] for i in range(2,len(data),3) if 80 < data[i] < 175 and blank[i]>220]
        self.assertGreater(len(center),120,'A translucent rectangle should leave blue visible')

    def test_render_landscape_and_portrait(self):
        for size in ('320x180','180x320'):
            with self.subTest(size=size):
                video=self.make_video(name=f'phim {size}.mp4',size=size); src=self.d/'phu de.srt'; engine.write_srt(src,[engine.Cue(.2,3,'Ôn Đường, Lục Trầm.')]); s=engine.Settings(str(self.out),mode='hard',cover_bottom=15); dest=self.d/f'vietsub {size}.mp4'; engine.render(video,src,dest,s,self.job); info=engine.probe_info(dest); self.assertEqual((info['width'],info['height']),tuple(map(int,size.split('x')))); self.assertGreater(info['audio_tracks'],0); png=engine.preview(video,engine.read_srt(src)[0],s); self.assertTrue(png.startswith(b'\x89PNG')); self.assertFalse(list(self.d.glob('.*.partial-*')))
    def test_context_cache_resume(self):
        import io
        video=self.make_video(duration=40,size='160x90',fps=2,audio=False); source=self.source_srt([engine.Cue(i,i+.4,'你好') for i in range(34)]); s=engine.Settings(str(self.out),source_srt=str(source),translator='ollama',film_context='Hiện đại'); calls=[]; fail=[True]
        def fake(req,timeout):
            payload=json.loads(json.loads(req.data)['messages'][1]['content']); calls.append(payload)
            if fail[0] and payload['lines'][0]['id']==16: raise OSError('test disconnect')
            return io.BytesIO(json.dumps({'message':{'content':json.dumps({'translations':[{'id':line['id'],'vi':'Câu dịch'} for line in payload['lines']]})}}).encode())
        with patch('engine.urllib.request.urlopen',side_effect=fake):
            with self.assertRaises(RuntimeError): engine.process_video(video,s,self.job)
            fail[0]=False; calls.clear(); root=engine.process_video(video,s,self.job); meta=self.meta(root)
            self.assertEqual(calls[0]['lines'][0]['id'],16); self.assertEqual(calls[0]['previous_translations'][-1]['id'],15); self.assertEqual(calls[0]['previous_translations'][-1]['vi'],'Câu dịch')
            engine.process_video(video,dataclasses.replace(s,film_context='Khác'),self.job); self.assertNotEqual(meta['translation_id'],self.meta(root)['translation_id']); self.assertEqual(len(list(root.glob('.cache/asr_*/all.json'))),1)
    def test_context_timeout_resume_partial(self):
        import io
        video=self.make_video(duration=24,size='160x90',fps=2,audio=False)
        source=self.source_srt([engine.Cue(i,i+.4,'你好') for i in range(20)])
        s=engine.Settings(str(self.out),source_srt=str(source),translator='ollama')
        calls=[]; fail=[True]
        def fake(req,timeout):
            payload=json.loads(req.data)
            request=json.loads(payload['messages'][1]['content']); ids=[x['id'] for x in request['lines']]
            calls.append((ids,timeout,payload['options']['num_ctx'],request['previous_translations']))
            if fail[0] and len(ids)>2: raise TimeoutError('timed out')
            if fail[0] and ids[0]>=4: raise OSError('test disconnect')
            return io.BytesIO(json.dumps({'message':{'content':json.dumps({'translations':[{'id':i,'vi':'Câu dịch'} for i in ids]})}}).encode())
        with patch('engine.urllib.request.urlopen',side_effect=fake):
            with self.assertRaises(RuntimeError): engine.process_video(video,s,self.job)
            partials=list(self.out.glob('*/.cache/translation_*/0000000.partial.json'))
            self.assertEqual(len(partials),1); self.assertEqual(engine.load_json(partials[0]),['Câu dịch']*4)
            self.assertEqual(calls[0][0],[0,1,2,3]); self.assertEqual(calls[1][0],[0,1]); self.assertEqual(calls[1][2],4096)
            fail[0]=False; calls.clear(); root=engine.process_video(video,s,self.job)
            self.assertEqual(calls[0][0],[4,5,6,7]); self.assertEqual(calls[0][3][-1]['id'],3)
            self.assertFalse(partials[0].exists())
            self.assertEqual(len(engine.read_srt(self.meta(root)['vi'])),20)
            self.assertEqual(len(list(root.glob('.cache/asr_*/all.json'))),1)
    def test_isolated_invalid_cue_preserves_draft_and_blocks_render(self):
        import io
        video=self.make_video(duration=8,size='160x90',fps=2,audio=False)
        source=self.source_srt([engine.Cue(i,i+.8,t) for i,t in enumerate(['你好','少爷','再见','好的','谢谢'])])
        s=engine.Settings(str(self.out),source_srt=str(source),translator='ollama',review_mode='full',mode='soft')
        requests=[]
        def fake(req,timeout):
            payload=json.loads(req.data); data=json.loads(payload['messages'][1]['content']); requests.append(data)
            if 'format' not in payload:
                raw={'done':True,'message':{'content':'少爷'}}
            elif 1 in [x['id'] for x in data['lines']]:
                raw={'done':True,'done_reason':'length','message':{'content':'{}'}}
            else:
                raw={'done':True,'message':{'content':json.dumps({'translations':[{'id':x['id'],'vi':'Được rồi'} for x in data['lines']]})}}
            return io.BytesIO(json.dumps(raw).encode())
        with patch('engine.urllib.request.urlopen',side_effect=fake):
            root=engine.process_video(video,s,self.job)
        m=self.meta(root); rev=Path(m['revision']); draft=engine.read_srt(m['vi'])
        self.assertEqual(len(draft),5); self.assertEqual(draft[1].text,'[CHƯA DỊCH] 少爷')
        self.assertEqual(draft[4].text,'Được rồi'); self.assertEqual(m['unresolved_count'],1)
        self.assertFalse((rev/'auto.vietsub.mkv').exists())
        self.assertEqual(engine.load_json(rev/'translation_qc.json')['deferred'][0]['id'],2)
        self.assertTrue(all(1 not in [x['id'] for x in d['lines']] for d in requests if 'draft_review' in d))
        self.assertFalse(any('[CHƯA DỊCH]' in str(d.get('previous_translations',[])) for d in requests))
        with self.assertRaisesRegex(ValueError,'CHƯA DỊCH'):
            engine.render(video,Path(m['vi']),rev/'blocked.mkv',s,self.job)
        with patch('engine.urllib.request.urlopen',side_effect=AssertionError('checkpoint should be reused')):
            engine.process_video(video,s,self.job)
        self.assertEqual(engine.read_srt(m['vi']),draft)
    def test_mask_pixels_and_preview(self):
        # Real FFmpeg: bright source with burned-in white rectangle in bottom 10%.
        video=self.d/'burned.mp4'; self.job.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=blue:s=320x180:r=5:d=2','-vf','drawbox=x=60:y=160:w=200:h=10:color=white:t=fill','-c:v','libx264','-pix_fmt','yuv420p',video],quiet=True)
        src=self.source_srt([engine.Cue(0,1,'Xin chào')]); dest=self.d/'masked.mp4'; s=engine.Settings(str(self.out),mode='hard',cover_bottom=16)
        engine.render(video,src,dest,s,self.job)
        def pixel(path,x,y):
            return __import__('subprocess').check_output(['ffmpeg','-v','error','-ss','1.5','-i',str(path),'-vf',f'format=rgb24,crop=1:1:{x}:{y}','-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
        self.assertGreater(min(pixel(video,100,164)),200); self.assertLess(max(pixel(dest,100,164)),24); self.assertGreater(pixel(dest,100,100)[2],100)
        self.assertTrue(engine.preview(video,engine.Cue(0,1,'Xin chào'),s).startswith(b'\x89PNG'))
    def test_render_guards(self):
        video=self.make_video(); src=self.d/'x.srt'; engine.write_srt(src,[engine.Cue(0,2,'Chào')]); s=engine.Settings(str(self.out),mode='hard')
        with self.assertRaises(ValueError): engine.render(video,src,video,s,self.job)
        with self.assertRaises(ValueError): engine.render(video,src,self.d/'x.mkv',s,self.job)
        engine.write_srt(src,[engine.Cue(0,50,'Chào')]);
        with self.assertRaises(ValueError): engine.render(video,src,self.d/'x.mp4',s,self.job)
    def test_project_listing(self):
        self.assertEqual(engine.list_projects(self.out),[]); video=self.make_video(audio=False); src=self.source_srt([engine.Cue(0,2,'你好')]); root=engine.process_video(video,engine.Settings(str(self.out),source_srt=str(src)),self.job,translator_factory=FakeTranslator); rows=engine.list_projects(self.out); self.assertTrue(rows[0][0].samefile(root/'project.json')); self.assertFalse(rows[0][2])

if __name__=='__main__': unittest.main(verbosity=2)
