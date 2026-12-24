import dataclasses
import json
from pathlib import Path
import tempfile
import unittest
from repair_subtitles import align, select_rows, needs_repair, clean_reply, repair_rows, repair_file

@dataclasses.dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def response(text):
    return {'done': True, 'done_reason': 'stop', 'message': {'content': text}}


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.zh = [Cue(i, i+.8, s) for i,s in enumerate(['\u4f60\u597d','\u5c11\u7237','\u518d\u89c1','\u8c22\u8c22'])]
        self.vi = [Cue(c.start,c.end,t) for c,t in zip(self.zh,['Xin chao','\u5c11\u7237','Tam biet','[CH\u01afA D\u1ecaCH] \u8c22\u8c22'])]
        self.saved = []; self.requests = []

    def run_rows(self, rows, ask, current=None, **kwargs):
        return repair_rows(self.zh, self.vi if current is None else current, rows,
                           model='qwen2.5:7b', style='modern', context='', names={'\u5c11\u7237':'Thieu gia'},
                           ask=ask, save=lambda c:self.saved.append(c), check=kwargs.get('check',lambda:None),
                           log=lambda s:None, progress=lambda *a:None,
                           strategy=kwargs.get('strategy','ollama'), fallback=kwargs.get('fallback'))

    def test_scope(self):
        self.assertEqual(select_rows(self.vi,'errors'),[1,3])
        self.assertEqual(select_rows(self.vi,'selected',selected=2),[2])
        self.assertEqual(select_rows(self.vi,'selected',selected=[3,1,3]),[1,3])
        self.assertEqual(select_rows(self.vi,'range',first=2,last=3),[1,2])
        self.assertFalse(needs_repair('Vietnamese long sentence '*20))
        with self.assertRaises(ValueError): select_rows(self.vi,'range',first=0,last=2)

    def test_selected_only_and_context(self):
        def ask(payload,*a):
            data=json.loads(payload['messages'][1]['content']); self.requests.append(data)
            self.assertEqual(payload['options']['num_ctx'],4096)
            self.assertLessEqual(payload['options']['num_predict'],512)
            return response('Thieu gia' if data['translate_only']==self.zh[1].text else 'Cam on')
        summary=self.run_rows([3,1],ask)
        self.assertEqual(summary['fixed'],2)
        self.assertEqual(len(self.saved),2)
        self.assertEqual(self.saved[-1][0],self.vi[0]); self.assertEqual(self.saved[-1][2],self.vi[2])
        self.assertEqual([c.start for c in self.saved[-1]],[c.start for c in self.vi])
        self.assertEqual([c.end for c in self.saved[-1]],[c.end for c in self.vi])
        self.assertEqual([r['translate_only'] for r in self.requests],[self.zh[1].text,self.zh[3].text])
        self.assertIn('Thieu gia',[r.get('vi') for r in self.requests[1]['context_only']])
        self.assertNotIn('vi',next(r for r in self.requests[0]['context_only'] if r['relative']==2))
        self.assertEqual(self.vi[1].text,self.zh[1].text)

    def test_retry_and_preserve_original_on_failure(self):
        def ask(payload,*a):
            data=json.loads(payload['messages'][1]['content']); self.requests.append(data)
            if data['translate_only']==self.zh[1].text: return response(self.zh[1].text)
            return response('Cam on')
        summary=self.run_rows([1,3],ask)
        self.assertEqual(summary['fixed'],1); self.assertEqual(summary['failed'],1)
        self.assertEqual(len(self.requests),3); self.assertEqual(self.saved[-1][1],self.vi[1])

    def test_hybrid_only_falls_back_on_failed_rows(self):
        calls=[]; fallback_calls=[]
        def ask(payload,*a):
            text=json.loads(payload['messages'][1]['content'])['translate_only']
            calls.append(text)
            return response(text if text==self.zh[1].text else 'Cảm ơn')
        def fallback(text):
            fallback_calls.append(text)
            self.assertEqual(len(self.saved),1)  # successful primary was already published
            return 'Thiếu gia'
        summary=self.run_rows([1,3],ask,strategy='hybrid',fallback=fallback)
        self.assertEqual(calls,[self.zh[1].text,self.zh[1].text,self.zh[3].text])
        self.assertEqual(fallback_calls,[self.zh[1].text])
        self.assertEqual(summary['fixed'],2); self.assertEqual(summary['nllb_fixed'],1)
        self.assertEqual(summary['nllb_rows'],[2]); self.assertEqual(summary['failed'],0)
        self.assertEqual(self.saved[-1][0],self.vi[0]); self.assertEqual(self.saved[-1][2],self.vi[2])
        self.assertEqual([c.text for c in self.saved[-1]],['Xin chao','Thiếu gia','Tam biet','Cảm ơn'])
        self.assertEqual([(c.start,c.end) for c in self.saved[-1]],[(c.start,c.end) for c in self.vi])

    def test_hybrid_does_not_load_fallback_when_primary_succeeds(self):
        summary=self.run_rows([1,3],lambda *a:response('Được rồi'),strategy='hybrid',fallback=lambda *a:self.fail('unnecessary NLLB'))
        self.assertEqual(summary['fixed'],2); self.assertEqual(summary['nllb_fixed'],0)

    def test_nllb_only_skips_ollama_and_rejects_chinese(self):
        summary=self.run_rows([1,3],lambda *a:self.fail('Ollama not selected'),strategy='nllb',fallback=lambda text:text if text==self.zh[1].text else 'Cảm ơn')
        self.assertEqual(summary['fixed'],1); self.assertEqual(summary['failed'],1)
        self.assertEqual(summary['nllb_rows'],[4]); self.assertEqual(self.saved[-1][1],self.vi[1])

    def test_hybrid_circuit_breaker_switches_to_nllb(self):
        calls=[]
        def unavailable(*a):
            calls.append(1); raise OSError('server unavailable')
        summary=self.run_rows(range(4),unavailable,strategy='hybrid',fallback=lambda t:'Được rồi')
        self.assertEqual(len(calls),6); self.assertEqual(summary['fixed'],4)
        self.assertEqual(summary['nllb_rows'],[1,2,3,4]); self.assertFalse(summary['stopped'])

    def test_nllb_circuit_breaker_keeps_remaining_rows(self):
        summary=self.run_rows(range(4),lambda *a:self.fail('Ollama not selected'),strategy='nllb',fallback=lambda t:t)
        self.assertEqual(summary['fixed'],0); self.assertEqual(summary['failed'],3)
        self.assertTrue(summary['stopped']); self.assertEqual(summary['remaining'],1)
        self.assertFalse(self.saved)

    def test_fallback_disk_failure_does_not_get_swallowed(self):
        with self.assertRaisesRegex(OSError,'disk full'):
            repair_rows(self.zh,self.vi,[1],model='qwen2.5:7b',style='auto',context='',names={},
                        ask=lambda *a:self.fail('Ollama not selected'),strategy='nllb',fallback=lambda t:'Thiếu gia',
                        save=lambda c:(_ for _ in ()).throw(OSError('disk full')),
                        check=lambda:None,log=lambda *a:None,progress=lambda *a:None)

    def test_timeline_edits_and_duplicate_are_skipped(self):
        edited=list(self.vi); edited[1]=dataclasses.replace(edited[1],start=1.2)
        self.assertNotIn(1,align(self.zh,edited))
        summary=self.run_rows([1],lambda *a:self.fail('must not translate'),edited)
        self.assertEqual(summary['skipped'],1); self.assertFalse(self.saved)
        self.assertNotIn(1,align(self.zh,[*self.vi,self.vi[1]]))

    def test_circuit_breaker(self):
        def ask(*a): raise OSError('server unavailable')
        summary=self.run_rows(range(4),ask)
        self.assertEqual(summary,{'fixed':0,'failed':3,'skipped':0,'remaining':1,'stopped':True})
        self.assertFalse(self.saved)

    def test_cancel_keeps_previous_save(self):
        class Cancelled(Exception): pass
        def check():
            if self.saved: raise Cancelled()
        with self.assertRaises(Cancelled): self.run_rows([1,3],lambda *a:response('Thieu gia'),check=check)
        self.assertEqual(len(self.saved),1); self.assertEqual(self.saved[0][3],self.vi[3])

    def test_output_validation(self):
        self.assertEqual(clean_reply(response('Translation: "Xin chao"'),self.zh[0].text),'Xin chao')
        for raw in [response(self.zh[0].text),response(''),response('one\ntwo'),
                    {**response('Xin chao'),'done_reason':'length'}]:
            with self.assertRaises(ValueError): clean_reply(raw,self.zh[0].text)

    def test_save_failure_propagates(self):
        with self.assertRaises(OSError):
            repair_rows(self.zh,self.vi,[1],model='qwen2.5:7b',style='auto',context='',names={},
                        ask=lambda *a:response('Thieu gia'),save=lambda c:(_ for _ in ()).throw(OSError('disk full')),
                        check=lambda:None,log=lambda *a:None,progress=lambda *a:None)

    def test_file_preserves_auto_and_makes_backup(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); zh=root/'auto.zh.srt'; vi=root/'auto.vi.srt'
            def write(path,cues): path.write_text(json.dumps([dataclasses.asdict(c) for c in cues],ensure_ascii=False),encoding='utf-8')
            def read(path): return [Cue(**c) for c in json.loads(path.read_text(encoding='utf-8'))]
            write(zh,self.zh); write(vi,self.vi); original=vi.read_bytes()
            args=dict(model='qwen2.5:7b',style='auto',context='',names={},ask=lambda *a:response('Thieu gia'),
                      check=lambda:None,log=lambda *a:None,progress=lambda *a:None,read_srt=read,write_srt=write,
                      write_backup=lambda p,t:p.write_text(t,encoding='utf-8'))
            result=repair_file(zh,vi,self.zh,self.vi,[1],**args)
            self.assertEqual(result['fixed'],1); self.assertEqual(vi.read_bytes(),original)
            self.assertEqual(Path(result['backup']).read_bytes(),original)
            edited=root/'edited.vi.srt'; current=read(edited)
            self.assertEqual(current[0],self.vi[0]); self.assertEqual(current[1].text,'Thieu gia')
            with self.assertRaises(ValueError): repair_file(zh,vi,self.zh,self.vi,[3],**args)
            result2=repair_file(zh,edited,self.zh,current,[3],**args)
            self.assertEqual(read(edited)[1],current[1]); self.assertEqual(Path(result2['backup']).read_text(encoding='utf-8'),json.dumps([dataclasses.asdict(c) for c in current],ensure_ascii=False))

    def test_file_detects_external_change(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); zh=root/'auto.zh.srt'; vi=root/'edited.vi.srt'
            def write(path,cues): path.write_text(json.dumps([dataclasses.asdict(c) for c in cues]),encoding='utf-8')
            def read(path): return [Cue(**c) for c in json.loads(path.read_text(encoding='utf-8'))]
            write(zh,self.zh); write(vi,self.vi)
            def ask(*a):
                vi.write_text('external change',encoding='utf-8')
                return response('Thieu gia')
            with self.assertRaisesRegex(ValueError,'modified during repair'):
                repair_file(zh,vi,self.zh,self.vi,[1],model='qwen2.5:7b',style='auto',context='',names={},ask=ask,
                            check=lambda:None,log=lambda *a:None,progress=lambda *a:None,read_srt=read,write_srt=write,
                            write_backup=lambda p,t:p.write_text(t,encoding='utf-8'))
            self.assertEqual(vi.read_text(encoding='utf-8'),'external change')

if __name__=='__main__': unittest.main()
