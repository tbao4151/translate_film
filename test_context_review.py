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

    def test_truncated_analysis_splits_without_losing_rows(self):
        accepted=[]; requests=[]
        def ask(p,l,t):
            body=data(p)
            if 'dialogue' not in body: return self.answer(p,l,t)
            ids=[r['id'] for r in body['dialogue']]; requests.append(ids)
            if len(ids)>4:
                raise ValueError('Ollama reached num_predict; incomplete response rejected')
            accepted.extend(ids)
            return raw('Names and relationships')
        result=self.run_rows(range(100),ask=ask)
        self.assertEqual(accepted,list(range(1,111)))
        self.assertTrue(any(len(r)>4 for r in requests)); self.assertEqual(result['reviewed'],100)
        self.assertTrue(any('Chia cửa sổ' in t for t in self.logs))

    def test_analysis_raw_length_and_timeout_split(self):
        for exc in (TimeoutError('timed out'), None):
            with self.subTest(exc=exc):
                seen=[]
                def ask(p,l,t):
                    rows=data(p)['dialogue']
                    if len(rows)>2:
                        if exc: raise exc
                        return dict(raw('partial'),done_reason='length')
                    seen.extend(r['id'] for r in rows); return raw('Scene notes')
                notes,count=review.analyze_block(self.zh,self.vi,repair.align(self.zh,self.vi),range(8),'',
                    model='qwen',style='auto',context='',names={},ask=ask,check=lambda:None,log=lambda _:None)
                self.assertEqual(seen,list(range(1,19))); self.assertEqual(count,18); self.assertEqual(notes,'Scene notes')

    def test_analysis_server_error_stops_immediately(self):
        calls=[]
        def ask(p,l,t):
            calls.append(l); raise review.ServiceError('HTTP 500')
        with self.assertRaisesRegex(RuntimeError,'Ollama lỗi trong phân tích'):self.run_rows(range(100),ask=ask)
        self.assertEqual(len(calls),1); self.assertEqual(self.state['done'],[])

    def test_line_protocol_and_multiple_json_envelopes(self):
        self.assertEqual(review.parse_batch(raw('9 | Chào anh\n10 | Chào em'),[8,9]),{8:'Chào anh',9:'Chào em'})
        self.assertEqual(review.parse_batch(raw('{"translations":[{"id":9,"vi":"Chào anh"}]} {"id":10,"vi":"Chào em"}'),[8,9]),{8:'Chào anh',9:'Chào em'})
        for text in ('9 | Chào anh\n9 | Chào em','9 | Chào anh\n11 | Chào em','9 | Chào anh\n10 | Chào em\nNote',
                     '{"id":9,"vi":"Chào anh"} trailing', '{"id":9,"vi":"Chào anh"}{"id":9,"vi":"Chào em"}'):
            with self.subTest(text=text), self.assertRaises(ValueError):review.parse_batch(raw(text),[8,9])
        with self.assertRaises(ValueError):review.parse_batch(dict(raw('9 | Chào anh'),done_reason='length'),[8])

    def test_single_goes_direct_to_plain(self):
        calls=[]
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d: return raw('Notes')
            calls.append(l); return raw('Chào anh')
        result=self.run_rows(range(1),ask=ask)
        self.assertEqual(result['fixed'],1); self.assertEqual(len(calls),1); self.assertIn('(văn bản)',calls[0])

    def test_resume_legacy_checkpoint_300_then_pause_250(self):
        # Construct a version-1 checkpoint with exactly the original signature and
        # 300 completed rows. No new session option is part of the signature.
        self.zh=[Cue(i,i+.8,f'你好{i+1}') for i in range(600)]
        self.vi=[replace(c,text=f'Loi cu {i+1}') for i,c in enumerate(self.zh)]
        indices=list(range(600)); base=review.digest([1,review.cue_digest(self.zh),'qwen2.5:7b','auto','',{},False,''])
        self.state={'signature':review.digest([base,indices]),'base_signature':base,'first_row':0,'last_row':599,
            'digest':review.cue_digest(self.vi),'done':list(range(300)),'failed':[],'fixed':[],'nllb_fixed':[],
            'skipped':list(range(300)),'fallback_done':[],'notes':'Ghi chu cu','note_block':2,'complete':False}
        before=list(self.vi); result=self.run_rows(indices,max_new_rows=250)
        self.assertTrue(result['paused']); self.assertEqual(result['session_reviewed'],250)
        self.assertEqual(result['reviewed'],550); self.assertFalse(self.state['complete'])
        self.assertEqual(self.vi[:300],before[:300]); self.assertEqual(self.vi[550:],before[550:])
        self.assertEqual([r['id'] for d in self.calls for r in d.get('targets',[])],list(range(301,551)))
        self.assertIn('Ghi chu cu',self.calls[0]['previous_notes'])
        self.calls.clear(); self.run_rows(indices,max_new_rows=250)
        self.assertEqual([r['id'] for d in self.calls for r in d.get('targets',[])],list(range(551,601)))
        self.assertTrue(self.state['complete'])
        self.assertFalse(any('dialogue' in d for d in self.calls))

    def test_nllb_paused_session_only_reviews_processed_rows(self):
        self.vi[0]=replace(self.vi[0],text=self.zh[0].text); self.vi[5]=replace(self.vi[5],text=self.zh[5].text)
        fallback=[]
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            return response([{'id':r['id'],'vi':r['zh'] if r['id'] in (1,6) else r['vi']} for r in d['targets']])
        def nllb(t):fallback.append(t);return 'Đã dịch'
        result=self.run_rows(range(8),ask=ask,fallback=nllb,max_new_rows=4)
        self.assertTrue(result['paused']);self.assertEqual(fallback,[self.zh[0].text]); self.assertEqual(self.vi[5].text,self.zh[5].text)
        self.run_rows(range(8),ask=ask,fallback=nllb,max_new_rows=4)
        self.assertEqual(fallback,[self.zh[0].text,self.zh[5].text]);self.assertTrue(self.state['complete'])

    def test_rejected_existing_translations_do_not_stop_session(self):
        before=list(self.vi)
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            if len(d['targets'])==1:return raw('BAD')
            return response([{'id':r['id'],'vi':'BAD'} for r in d['targets']])
        result=self.run_rows(range(12),ask=ask,issues=lambda z,v,d:['new warning'] if v=='BAD' else [])
        self.assertEqual(result['reviewed'],12); self.assertFalse(result['stopped'])
        self.assertEqual(result['failed_rows'],list(range(1,13)))
        self.assertEqual(self.vi,before); self.assertTrue(self.state['complete'])

    def test_bad_batch_format_adapts_for_remainder_of_session(self):
        batches=[]; singles=[]; notes=[]
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Scene notes')
            if len(d['targets'])>1:
                batches.append(l); return raw('Khong dung dinh dang')
            singles.append(d['targets'][0]['id']); notes.append(d['scene_notes']); return raw('Chao anh')
        result=self.run_rows(range(16),ask=ask)
        self.assertEqual(len(batches),2); self.assertEqual(singles,list(range(1,17)))
        self.assertEqual(result['fixed'],16); self.assertTrue(all(n=='Scene notes' for n in notes))
        self.assertTrue(any('chuyển hiệu đính từng câu' in l for l in self.logs))

    def test_actual_untranslated_failures_still_stop_without_fallback(self):
        for i in range(4):self.vi[i]=replace(self.vi[i],text=self.zh[i].text)
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            if len(d['targets'])==1:return raw(d['targets'][0]['zh'])
            return response([{'id':r['id'],'vi':r['zh']} for r in d['targets']])
        result=self.run_rows(range(8),ask=ask)
        self.assertTrue(result['stopped']); self.assertEqual(result['reviewed'],4)
        self.assertEqual(result['failed_rows'],[1,2,3,4]); self.assertFalse(self.state['complete'])

    def test_resume_332_with_rejected_edits_then_pause_250(self):
        self.zh=[Cue(i,i+.8,f'你好{i+1}') for i in range(600)]
        self.vi=[replace(c,text=f'Loi cu {i+1}') for i,c in enumerate(self.zh)]
        indices=list(range(600)); base=review.digest([1,review.cue_digest(self.zh),'qwen2.5:7b','auto','',{},False,''])
        self.state={'signature':review.digest([base,indices]),'base_signature':base,'first_row':0,'last_row':599,
            'digest':review.cue_digest(self.vi),'done':list(range(332)),'failed':[329,330,331],'fixed':[],
            'nllb_fixed':[],'skipped':list(range(329)),'fallback_done':[],'notes':'Ghi chu cu','note_block':3,'complete':False}
        before=list(self.vi); batch=[]; single=[]
        def ask(p,l,t):
            d=data(p)
            if 'dialogue' in d:return raw('Notes')
            if len(d['targets'])>1:batch.append(l);return raw('Bad format')
            single.append(d['targets'][0]['id']);return raw('BAD')
        result=self.run_rows(indices,max_new_rows=250,ask=ask,issues=lambda z,v,d:['new warning'] if v=='BAD' else [])
        self.assertTrue(result['paused']); self.assertEqual(result['reviewed'],582)
        self.assertEqual(single,list(range(333,583))); self.assertEqual(len(batch),2)
        self.assertEqual(self.vi,before); self.assertEqual(result['failed'],253)
        self.assertEqual(self.state['done'],list(range(582)))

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
