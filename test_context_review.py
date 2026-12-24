import copy
from dataclasses import dataclass, replace
import json
import tempfile
from pathlib import Path
import unittest

import context_review as review
import repair_subtitles as repair

@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def raw(text):
    return {'done': True, 'done_reason': 'stop', 'message': {'content':text}}


def data(payload):
    return json.loads(payload['messages'][1]['content'])


def response(rows):
    return raw(json.dumps({'translations':rows},ensure_ascii=False))


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.zh = [Cue(i,i+.8,f'\u4f60\u597d{i+1}') for i in range(205)]
        self.vi = [replace(c,text=f'Loi cu {i+1}') for i,c in enumerate(self.zh)]
        self.state=None; self.saved=[]; self.calls=[]; self.notes=[]; self.logs=[]

    def answer(self,payload,label,timeout):
        body=data(payload); self.calls.append(body)
        self.assertEqual(payload['options']['num_ctx'],4096)
        self.assertLessEqual(len((payload['messages'][0]['content']+payload['messages'][1]['content']).encode()),review.INPUT_BYTES)
        if 'dialogue' in body:
            self.notes.extend(r['id'] for r in body['dialogue'])
            return raw('Ghi chu boi canh: Thieu gia.')
        return response([{'id':r['id'],'vi':f'Loi moi {r["id"]}'} for r in body['targets']])

    def save_state(self,state): self.state=copy.deepcopy(state)
    def save(self,cues): self.vi=list(cues); self.saved.append(list(cues))
    def run_rows(self,indices,**kw):
        options=dict(model='qwen2.5:7b',style='auto',context='',names={},ask=self.answer,
            save=self.save,check=lambda:None,log=self.logs.append,progress=lambda *a:None,
            load_state=lambda:copy.deepcopy(self.state),save_state=self.save_state)
        options.update(kw)
        return review.review_rows(self.zh,self.vi,indices,**options)

    def test_100_cues_and_bridge(self):
        old=list(self.vi); result=self.run_rows(range(10,110))
        self.assertEqual(result['fixed'],100); self.assertEqual(result['reviewed'],100)
        self.assertEqual(self.notes,list(range(1,121)))
        groups=[x for x in self.calls if 'targets' in x]
        self.assertEqual(len(groups),25)
        self.assertTrue(all(len(x['targets'])==4 and x['scene_notes'] for x in groups))
        self.assertEqual(self.vi[:10],old[:10]); self.assertEqual(self.vi[110:],old[110:])
        self.assertEqual([repair.timeline_key(c) for c in old],[repair.timeline_key(c) for c in self.vi])
        self.assertEqual(len(self.saved),25)

    def test_multiple_blocks_carry_notes(self):
        self.run_rows(range(201)); self.assertEqual(self.state['note_block'],2)
        self.assertEqual(self.state['done'],list(range(201)))
        self.assertTrue(any(x.get('previous_notes') for x in self.calls))
        self.assertTrue(all(len(x['targets'])<=4 for x in self.calls if 'targets' in x))

    def test_adjacent_manual_range_carries_notes(self):
        self.run_rows(range(100)); self.calls.clear(); self.notes.clear()
        self.run_rows(range(100,200)); self.assertEqual(self.notes,list(range(91,206)))
        self.assertIn('Thieu gia',self.calls[0]['previous_notes'])

    def test_invalid_id_split_and_single_plain(self):
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d: return raw('Notes')
            if 'Return only one subtitle' in p['messages'][0]['content']: return raw('Thieu gia')
            return response([{'id':999,'vi':'Wrong'}])
        result=self.run_rows(range(4),ask=ask)
        self.assertEqual(result['fixed'],4); self.assertTrue(all(c.text=='Thieu gia' for c in self.vi[:4]))

    def test_bad_candidate_and_new_warning_preserved(self):
        old=list(self.vi)
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            if 'Return only one subtitle' in p['messages'][0]['content']: return raw('BAD')
            return response([{'id':r['id'],'vi':'BAD' if r['id']==2 else 'Loi tot'} for r in d['targets']])
        result=self.run_rows(range(3),ask=ask,issues=lambda z,v,d:['new warning'] if v=='BAD' else [])
        self.assertEqual(result['fixed'],2); self.assertEqual(result['failed_rows'],[2]); self.assertEqual(self.vi[1],old[1])

    def test_nllb_only_untranslated(self):
        self.vi[1]=replace(self.vi[1],text=self.zh[1].text); old=self.vi[2]; fallback=[]
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            if 'Return only one subtitle' in p['messages'][0]['content']: return raw('\u4f60\u597d')
            return response([{'id':r['id'],'vi':r['zh'] if r['id'] in [2,3] else 'Loi tot'} for r in d['targets']])
        def nllb(text): fallback.append(text); return 'Du phong'
        result=self.run_rows(range(4),ask=ask,fallback=nllb)
        self.assertEqual(fallback,[self.zh[1].text]); self.assertEqual(result['nllb_fixed'],1)
        self.assertEqual(self.vi[1].text,'Du phong'); self.assertEqual(self.vi[2],old)

    def test_cancel_resume_and_scope_mismatch(self):
        class Cancel(Exception): pass
        def check():
            if self.saved: raise Cancel()
        with self.assertRaises(Cancel): self.run_rows(range(8),check=check)
        self.assertEqual(self.state['done'],list(range(4)))
        with self.assertRaisesRegex(ValueError,'Checkpoint'): self.run_rows(range(9))
        self.calls.clear();self.notes.clear();self.run_rows(range(8))
        self.assertEqual(self.notes,[]); self.assertEqual([r['id'] for d in self.calls for r in d.get('targets',[])],[5,6,7,8])
        self.calls.clear();self.run_rows(range(8));self.assertFalse(self.calls)
        self.run_rows(range(8),resume=False);self.assertTrue(self.calls)

    def test_journal_before_and_after_crash(self):
        original=list(self.vi)
        def crash_before(cues): raise OSError('disk')
        with self.assertRaises(OSError): self.run_rows(range(4),save=crash_before)
        self.assertIn('pending',self.state);self.assertEqual(self.vi,original)
        self.run_rows(range(4));self.assertEqual(self.state['done'],list(range(4)))
        self.state=None;self.vi=original
        def crash_after(cues): self.save(cues);raise OSError('crash after replace')
        with self.assertRaises(OSError): self.run_rows(range(4),save=crash_after)
        self.assertIn('pending',self.state);self.calls.clear();self.run_rows(range(4));self.assertFalse(self.calls)
        self.assertTrue(self.state['complete'])

    def test_external_edit_detected(self):
        self.run_rows(range(4)); self.vi[10]=replace(self.vi[10],text='external')
        with self.assertRaisesRegex(ValueError,'Checkpoint'):self.run_rows(range(4))

    def test_service_failure_stops_without_splitting(self):
        def ask(p,l,t):
            d=data(p); self.calls.append(d)
            if 'dialogue' in d: return raw('Notes')
            raise review.ServiceError('HTTP 500')
        with self.assertRaisesRegex(RuntimeError,'HTTP 500'):self.run_rows(range(4),ask=ask)
        self.assertEqual(len([d for d in self.calls if 'targets' in d]),1);self.assertFalse(self.saved)

    def test_unaligned_skipped(self):
        self.vi[2]=replace(self.vi[2],end=2.9);old=self.vi[2]
        result=self.run_rows(range(4)); self.assertEqual(result['skipped'],1);self.assertEqual(self.vi[2],old)

    def test_analysis_failure_no_edit(self):
        with self.assertRaisesRegex(RuntimeError,'Không phân tích'): self.run_rows(range(4),ask=lambda *a:raw(''))
        self.assertEqual(self.state['done'],[]);self.assertFalse(self.saved)

    def test_file_backup_and_auto_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);zh=root/'auto.zh.srt';vi=root/'auto.vi.srt';state=root/'state.json'
            def write(p,cues):p.write_text(json.dumps([c.__dict__ for c in cues],ensure_ascii=False),encoding='utf-8')
            def read(p):return [Cue(**c) for c in json.loads(p.read_text(encoding='utf-8'))]
            write(zh,self.zh);write(vi,self.vi);original=vi.read_bytes()
            result=repair.repair_file(zh,vi,self.zh,self.vi,range(4),runner=review.review_rows,
                read_srt=read,write_srt=write,write_backup=lambda p,t:p.write_text(t,encoding='utf-8'),
                model='qwen2.5:7b',style='auto',context='',names={},ask=self.answer,check=lambda:None,
                log=lambda *a:None,progress=lambda *a:None,load_state=lambda:None,
                save_state=lambda s:state.write_text(json.dumps(s),encoding='utf-8'))
            self.assertEqual(result['fixed'],4);self.assertEqual(vi.read_bytes(),original)
            self.assertEqual(Path(result['backup']).read_bytes(),original);self.assertEqual(read(root/'edited.vi.srt')[4:],self.vi[4:])

if __name__=='__main__':unittest.main(verbosity=2)
