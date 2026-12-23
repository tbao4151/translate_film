"""Hybrid recognition, bounded grouping, quality review, and CUDA guard tests.
AI services are mocked. FFmpeg is real in integration tests.
"""
import dataclasses
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import types
import unittest
from unittest.mock import patch

import engine
import subtitle_pipeline as p
import ocr_runtime
from test_engine import FakeTranslator


def response(value):
    return io.BytesIO(json.dumps({'message': {'content': json.dumps(value, ensure_ascii=False)}}).encode())


class Pipeline(unittest.TestCase):
    def test_hybrid_prioritizes_ocr_and_fills_gaps(self):
        ocr=[engine.Cue(1,2,'陆总'),engine.Cue(2,3,'你好')]
        asr=[engine.Cue(0,.8,'请进'),engine.Cue(1,3,'陆总你好'),engine.Cue(3.1,4,'再见')]
        cues,audit=p.merge_sources(ocr,asr,5)
        self.assertEqual([c.text for c in cues],['请进','陆总','你好','再见'])
        self.assertEqual(audit['asr_added'],2); self.assertEqual(audit['asr_covered'],1)
        self.assertTrue(all(a.end<=b.start for a,b in zip(cues,cues[1:])))

    def test_hybrid_partial_and_conflict_audit(self):
        ocr=[engine.Cue(1,1.4,'你好'),engine.Cue(4,5,'我们走')]
        asr=[engine.Cue(.2,2,'前面还有一句'),engine.Cue(4,5,'完全不同')]
        cues,audit=p.merge_sources(ocr,asr,6)
        self.assertEqual(cues,ocr); self.assertEqual(len(audit['partial_review']),1); self.assertEqual(len(audit['conflicts']),1)

    def test_hybrid_timestamp_jitter(self):
        cues,audit=p.merge_sources([engine.Cue(1,2,'陆总好')],[engine.Cue(2.1,2.6,'陆总好')],5)
        self.assertEqual(len(cues),1); self.assertEqual(audit['asr_added'],0)

    def test_grouping_limits_and_coverage(self):
        raw=[engine.Cue(0,.7,'因为'),engine.Cue(.7,2,'他没有来。'),engine.Cue(2,3,'我不知道'),engine.Cue(4,5,'你呢？')]
        groups=p.smart_groups(raw); self.assertEqual(groups,[[0,1],[2],[3]])
        result=p.join_cues(raw,p.validate_groups(raw,groups)); self.assertEqual(result[0],engine.Cue(0,2,'因为，他没有来。'))
        for bad in ([[0,2],[1,3]],[[0,1],[3]],[[0,1,2],[3]],[[0,1],[2,3]],[[True],[1],[2],[3]]):
            with self.subTest(bad=bad),self.assertRaises(ValueError): p.validate_groups(raw,bad)

    def test_complete_short_utterance_is_not_joined(self):
        raw=[engine.Cue(0,.8,'请进'),engine.Cue(1,2,'因为'),engine.Cue(2,3,'我喜欢你')]
        self.assertEqual(p.smart_groups(raw),[[0],[1,2]])
        with self.assertRaises(ValueError): p.validate_groups(raw,[[0,1,2]])

    def test_turn_start_and_clause_boundaries(self):
        raw=[engine.Cue(0,.8,'为什么我'),engine.Cue(.8,1.8,'好痛'),engine.Cue(2,3,'少爷'),engine.Cue(3,4,'您怎么了'),engine.Cue(4,5,'是的陆总'),engine.Cue(5,6,'您身体一切正常')]
        self.assertEqual(p.smart_groups(raw),[[0,1],[2,3],[4,5]])
        with self.assertRaises(ValueError): p.validate_groups(raw,[[0,1,2],[3],[4,5]])
    def test_ai_group_structured_and_fallback(self):
        raw=[engine.Cue(0,.5,'因为'),engine.Cue(.5,1.8,'我喜欢你'),engine.Cue(3,4,'再见')]
        s=engine.Settings('out',translator='ollama',grouping='ai'); j=engine.Job(lambda _:None)
        with patch('engine.urllib.request.urlopen',side_effect=lambda *a,**k:response({'groups':[[0,1],[2]]})):
            self.assertEqual(engine.ai_group_block(raw,s,j),[[0,1],[2]])
        with patch('engine.urllib.request.urlopen',side_effect=lambda *a,**k:response({'groups':[[0,1,2]]})) as f:
            self.assertEqual(engine.ai_group_block(raw,s,j),[[0,1],[2]]); self.assertEqual(f.call_count,2)

    def test_ai_group_checkpoint(self):
        raw=[engine.Cue(0,.5,'因为'),engine.Cue(.5,1.8,'我喜欢你')]
        s=engine.Settings('out',translator='ollama',grouping='ai'); j=engine.Job(lambda _:None)
        with tempfile.TemporaryDirectory() as td,patch('engine.ai_group_block',return_value=[[0,1]]) as f:
            root=Path(td); a=engine.prepare_groups(raw,s,j,root,'recognition',{}); b=engine.prepare_groups(raw,s,j,root,'recognition',{})
            self.assertEqual(a,b); self.assertEqual(f.call_count,1); self.assertEqual(engine.group_mapping(raw,a),[[1,2]])

    def test_qc_flags(self):
        g={'names':{'陆总':'Lục tổng'}}
        flags=p.translation_issues('陆总100元','老板 200 đồng',g,2)
        self.assertIn('Còn chữ Trung',flags); self.assertIn('Thiếu thuật ngữ: 陆总 → Lục tổng',flags); self.assertIn('Cần kiểm tra số liệu',flags)
        self.assertFalse(p.translation_issues('陆总','Chào Lục tổng.',g,3)); self.assertTrue(p.hard_issues(flags))

    def test_review_repairs_flagged_batch(self):
        cues=[engine.Cue(0,2,'你好'),engine.Cue(2,4,'再见')]; requests=[]
        def fake(req,timeout):
            payload=json.loads(json.loads(req.data)['messages'][1]['content']); requests.append(payload)
            rows=[{'id':x['id'],'vi':('Xin chào' if 'draft_review' in payload else '你好') if x['id']==0 else 'Tạm biệt'} for x in payload['lines']]
            return response({'translations':rows})
        s=engine.Settings('out',translator='ollama',review_mode='auto'); j=engine.Job(lambda _:None)
        with patch('engine.urllib.request.urlopen',side_effect=fake):
            result=engine.OllamaTranslator(s,{'names':{},'replace_vi':{}},j).run(cues,0,2,j)
        self.assertEqual(result,['Xin chào','Tạm biệt']); self.assertEqual(len(requests),2); self.assertEqual([x['id'] for x in requests[1]['lines']],[0]); self.assertEqual(requests[1]['draft_review'][0]['vi'],'你好')

    def test_review_keeps_valid_original_on_bad_revision(self):
        s=engine.Settings('out',translator='ollama',review_mode='full'); j=engine.Job(lambda _:None)
        t=engine.OllamaTranslator(s,{'names':{},'replace_vi':{}},j)
        with patch.object(t,'_request',side_effect=[['Xin chào'],['你好']]): self.assertEqual(t.run([engine.Cue(0,2,'你好')],0,1,j),['Xin chào'])

    def test_cuda_guard_actual_provider(self):
        class Session:
            def __init__(self,providers): self.providers=providers; self.fallback=True
            def get_providers(self): return self.providers
            def disable_fallback(self): self.fallback=False
            def run(self,*args): return ['ok']
        ort=types.SimpleNamespace(get_available_providers=lambda:['CUDAExecutionProvider','CPUExecutionProvider'],InferenceSession=Session)
        ocr_runtime.configure_cuda(ort,lambda _:None)
        session=ort.InferenceSession(['CUDAExecutionProvider','CPUExecutionProvider']); self.assertFalse(session.fallback); self.assertEqual(session.run(),['ok'])
        with self.assertRaises(RuntimeError): ort.InferenceSession(['CPUExecutionProvider'])
        with self.assertRaises(RuntimeError): ocr_runtime.configure_cuda(types.SimpleNamespace(get_available_providers=lambda:['CPUExecutionProvider']))

    def test_encoder_auto_fallback(self):
        j=engine.Job(lambda _:None)
        with patch('engine.subprocess.run',return_value=types.SimpleNamespace(returncode=1,stderr=b'no gpu')):
            self.assertEqual(engine.choose_encoder('auto',j),'libx264')
            with self.assertRaises(RuntimeError): engine.choose_encoder('h264_nvenc',j)
        with patch('engine.subprocess.run',return_value=types.SimpleNamespace(returncode=0,stderr=b'')):
            self.assertEqual(engine.choose_encoder('auto',j),'h264_nvenc')

    def test_ocr_worker_cached_and_separate_gpu_cpu(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); video=root/'clip.mp4'; video.write_bytes(b'video'); gpu=root/'python'; gpu.touch()
            s=engine.Settings(str(root),source_mode='ocr',ocr_device='auto'); calls=[]; j=engine.Job(lambda _:None)
            def fake_run(args,**kwargs):
                dev=args[args.index('--device')+1]; calls.append(dev)
                self.assertEqual(args[args.index('--seconds')+1],'0')
                if dev=='cuda': raise RuntimeError('not available')
                engine.write_srt(Path(args[args.index('--output')+1]),[engine.Cue(0,1,'你好')])
            with patch('ocr_runtime.gpu_python',return_value=gpu),patch.object(j,'run',side_effect=fake_run):
                cues,device,path=engine.run_ocr(video,s,j,root,45)
                self.assertEqual(device,'cpu'); self.assertEqual(cues[0].text,'你好'); self.assertTrue(Path(path).exists())
            s=dataclasses.replace(s,ocr_device='cpu')
            with patch.object(j,'run',side_effect=AssertionError('cache should be used')): self.assertEqual(engine.run_ocr(video,s,j,root,45)[0],cues)
            self.assertEqual(calls,['cuda','cpu']); self.assertEqual(len(list((root/'.cache').glob('ocr_*'))),2)

    def test_legacy_settings_and_invalid_combinations(self):
        engine.Settings('out').validate(); self.assertEqual(engine.Settings('out').source_mode,'whisper')
        for opts in ({'ocr_bottom':99},{'ocr_device':'bogus'},{'review_mode':'auto'},{'grouping':'ai'}):
            with self.subTest(opts=opts),self.assertRaises(ValueError): engine.Settings('out',**opts).validate()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class HybridIntegration(unittest.TestCase):
    def test_hybrid_project_revision_and_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); video=root/'sample.mp4'; out=root/'out'; job=engine.Job(lambda _:None)
            job.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=blue:s=160x90:r=5:d=5','-f','lavfi','-i','sine=frequency=440:duration=5','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',video],quiet=True)
            visual=[engine.Cue(1,2,'因为'),engine.Cue(2,3,'我喜欢你')]; speech=[engine.Cue(.1,.8,'请进'),engine.Cue(1,3,'因为我喜欢你')]
            s=engine.Settings(str(out),source_mode='hybrid',grouping='smart')
            with patch('engine.run_ocr',return_value=(visual,'cpu','source.zh.srt')) as o,patch('engine.recognize_asr',return_value=speech) as a:
                project=engine.process_video(video,s,job,translator_factory=FakeTranslator)
                meta=engine.load_json(project/'project.json'); rev=Path(meta['revision']); self.assertEqual(len(engine.read_srt(rev/'raw.zh.srt')),3); self.assertEqual(len(engine.read_srt(meta['zh'])),2)
                self.assertEqual(engine.load_json(rev/'recognition_report.json')['asr_added'],1); self.assertTrue((rev/'translation_qc.json').exists())
                engine.process_video(video,dataclasses.replace(s,grouping='off'),job,translator_factory=FakeTranslator)
                self.assertEqual(o.call_count,1); self.assertEqual(a.call_count,1); self.assertTrue(rev.is_dir())
            self.assertTrue(engine.ocr_preview(video,s,1).startswith(b'\x89PNG'))

if __name__=='__main__': unittest.main(verbosity=2)
