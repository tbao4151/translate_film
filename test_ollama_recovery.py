import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import URLError

from ollama_recovery import (RetryPolicy, is_timeout, resumable_batch, generation_budget,
                             check_generation, plain_translation, CueContentError, DeferredState,
                             is_deferred, ServiceResponseError)


class Cancelled(Exception):
    pass


def noop(*args):
    pass


class RetryTests(unittest.TestCase):
    def test_timeout_splits_without_second_large_request(self):
        p = RetryPolicy(); calls = []
        def req(size):
            def call(compact, timeout):
                calls.append((size, compact, timeout))
                if size > 1:
                    raise TimeoutError('timed out')
                return ['ok']
            return p.request(size, call, lambda: req(size//2)+req(size//2), noop, noop, Cancelled)
        self.assertEqual(req(4), ['ok']*4)
        self.assertEqual(calls[0], (4, False, 180))
        self.assertEqual(sum(s==4 for s,_,_ in calls), 1)
        self.assertEqual(p.limit,1)
        self.assertTrue(all(c and t==120 for s,c,t in calls if s==1))

    def test_single_timeout_uses_compact_and_bounded_timeout(self):
        p = RetryPolicy(); calls = []
        def call(compact, timeout):
            calls.append((compact, timeout))
            if len(calls)==1:
                raise URLError(TimeoutError('timed out'))
            return ['ok']
        self.assertEqual(p.request(1, call, lambda: self.fail('split'), noop, noop, Cancelled), ['ok'])
        self.assertEqual(calls, [(False,120),(True,120)])
        self.assertTrue(is_timeout(URLError('timed out')))
        self.assertFalse(is_timeout(URLError('connection refused')))

    def test_persistent_timeout_fails_without_fake_translation(self):
        p = RetryPolicy(); calls = []
        def call(compact, timeout):
            calls.append(timeout)
            raise TimeoutError()
        with self.assertRaises(RuntimeError):
            p.request(1, call, lambda: self.fail('split'), noop, noop, Cancelled)
        self.assertEqual(calls,[120,120])

    def test_invalid_json_retry_then_split(self):
        p = RetryPolicy(); calls = []
        def call(*a):
            calls.append(a)
            raise ValueError('invalid JSON')
        self.assertEqual(p.request(2, call, lambda:['a','b'], noop, noop, Cancelled), ['a','b'])
        self.assertEqual(calls,[(False,180),(False,180)])

    def test_connection_failure_not_misclassified(self):
        p=RetryPolicy(); calls=[]
        def call(*a):
            calls.append(a)
            raise OSError('connection refused')
        with self.assertRaises(RuntimeError):
            p.request(4,call,lambda:self.fail('split'),noop,noop,Cancelled)
        self.assertEqual(len(calls),2)
        self.assertFalse(p.compact)

    def test_cancellation_not_retried(self):
        p=RetryPolicy(); calls=[]
        def call(*a):
            calls.append(a)
            raise Cancelled()
        with self.assertRaises(Cancelled):
            p.request(4,call,lambda:self.fail('split'),noop,noop,Cancelled)
        self.assertEqual(len(calls),1)

    def test_single_timeout_or_bad_json_uses_plain_retry(self):
        for err in (TimeoutError(), ValueError('bad JSON')):
            with self.subTest(err=err):
                p=RetryPolicy(); calls=[]
                def call(compact, timeout):
                    calls.append(('structured', timeout)); raise err
                def fallback(timeout):
                    calls.append(('plain',timeout)); return ['Xin chao']
                self.assertEqual(p.request(1,call,lambda:self.fail('split'),noop,noop,Cancelled,fallback),['Xin chao'])
                self.assertEqual(calls,[('structured',120),('plain',120)])

    def test_plain_failure_does_not_save_or_retry_forever(self):
        p=RetryPolicy(); calls=[]
        def call(*a):
            calls.append('structured'); raise TimeoutError()
        def fallback(*a):
            calls.append('plain'); raise ValueError('bad text')
        with self.assertRaises(RuntimeError):
            p.request(1,call,lambda:self.fail('split'),noop,noop,Cancelled,fallback)
        self.assertEqual(calls,['structured','plain'])

    def test_connection_failure_does_not_trigger_plain_retry(self):
        p=RetryPolicy()
        def call(*a): raise OSError('connection refused')
        with self.assertRaises(RuntimeError):
            p.request(1,call,lambda:self.fail('split'),noop,noop,Cancelled,lambda _:self.fail('plain'))


class GenerationTests(unittest.TestCase):
    def test_generation_budget_is_positive_and_bounded(self):
        self.assertEqual(generation_budget(['abc']),160)
        self.assertGreater(generation_budget(['a'*100]),generation_budget(['abc']))
        self.assertEqual(generation_budget(['a'*10000]*100),2048)

    def test_length_or_incomplete_response_rejected(self):
        for raw in ({'done_reason':'length'},{'done':False},{'error':'runner failed'},[]):
            with self.subTest(raw=raw),self.assertRaises(ValueError): check_generation(raw)
        check_generation({'done':True,'done_reason':'stop'})

    def test_plain_text_fallback_validation(self):
        def result(text): return {'done':True,'done_reason':'stop','message':{'content':text}}
        self.assertEqual(plain_translation(result('  Xin chao!  '),'abc'),'Xin chao!')
        for text in ('', '123!', '\u5c11\u7237', 'a\nb', '{"vi":"a"}', '```text', 'Translation: Hi', 'x'*700):
            with self.subTest(text=text),self.assertRaises(ValueError): plain_translation(result(text),'abc')
        with self.assertRaises(ValueError): plain_translation({'done_reason':'length','message':{'content':'Hi'}},'abc')


class CheckpointTests(unittest.TestCase):
    def test_dynamic_batch_size(self):
        with tempfile.TemporaryDirectory() as d:
            partial=Path(d)/'p'; calls=[]; limit=[4]
            def translate(a,b,accepted):
                calls.append((a,b)); limit[0]=2
                return ['ok']*(b-a)
            result=resumable_batch(partial,0,8,lambda p:None,lambda *a:None,translate,noop,noop,lambda:limit[0])
            self.assertEqual(result,['ok']*8)
            self.assertEqual(calls,[(0,4),(4,6),(6,8)])

    def test_resume_keeps_completed_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            partial=Path(d)/'0000016.partial.json'; calls=[]
            def load(p): return json.loads(p.read_text(encoding='utf-8'))
            def save(p, v): p.write_text(json.dumps(v),encoding='utf-8')
            def translate(a,b,accepted):
                calls.append((a,b,list(accepted)))
                if a==20: raise RuntimeError('timed out')
                return [str(i) for i in range(a,b)]
            with self.assertRaises(RuntimeError):
                resumable_batch(partial,16,32,load,save,translate,noop,noop)
            self.assertEqual(load(partial),['16','17','18','19'])
            self.assertEqual([c[0] for c in calls],[16,20])
            calls.clear()
            def restart(a,b,accepted):
                calls.append((a,b,list(accepted)))
                return [str(i) for i in range(a,b)]
            self.assertEqual(resumable_batch(partial,16,32,load,save,restart,noop,noop),[str(i) for i in range(16,32)])
            self.assertEqual([c[0] for c in calls],[20,24,28])
            self.assertEqual(calls[0][2],['16','17','18','19'])
            self.assertFalse((Path(d)/'0000016.json').exists())

    def test_invalid_output_never_overwrites_saved_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            partial=Path(d)/'0000000.partial.json'; partial.write_text('["ok"]',encoding='utf-8')
            load=lambda p:json.loads(p.read_text(encoding='utf-8'))
            with self.assertRaises(ValueError):
                resumable_batch(partial,0,5,load,lambda *a:self.fail('saved invalid'),lambda *a:[''],noop,noop)
            self.assertEqual(load(partial),['ok'])

    def test_complete_prefix_needs_no_model_call(self):
        with tempfile.TemporaryDirectory() as d:
            partial=Path(d)/'p'; partial.write_text('["a", "b"]',encoding='utf-8')
            result=resumable_batch(partial,0,2,lambda p:json.loads(p.read_text(encoding='utf-8')),lambda *a:self.fail('saved'),lambda *a:self.fail('translated'),noop,noop)
            self.assertEqual(result,['a','b'])


class DeferredTests(unittest.TestCase):
    def test_invalid_single_cue_is_typed_content_error(self):
        p=RetryPolicy()
        def bad(*a): raise ValueError('bad content')
        with self.assertRaises(CueContentError):
            p.request(1,bad,lambda:self.fail('split'),noop,noop,Cancelled,bad)

    def test_transport_and_server_errors_are_not_deferrable(self):
        for exc in (TimeoutError(), OSError('connection refused'), ServiceResponseError('runner failed')):
            with self.subTest(exc=exc):
                p=RetryPolicy()
                def bad(*a): raise exc
                with self.assertRaises(RuntimeError) as raised:
                    p.request(1,bad,lambda:self.fail('split'),noop,noop,Cancelled,bad)
                self.assertNotIsInstance(raised.exception,CueContentError)
        with self.assertRaises(ServiceResponseError): check_generation({'error':'runner failed'})

    def test_deferred_marker_and_circuit_breaker(self):
        state=DeferredState()
        self.assertEqual(state.mark('少爷'),'[CHƯA DỊCH] 少爷')
        self.assertTrue(is_deferred(state.mark('你好')))
        with self.assertRaisesRegex(RuntimeError,'Ba câu'): state.mark('再见')
        state.success()
        self.assertTrue(is_deferred(state.mark('再见')))
        self.assertFalse(is_deferred('Thiếu gia'))

    def test_checkpoint_preserves_deferred_source_and_other_cues(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'p.json'; state=DeferredState(); calls=[]
            def translate(a,b,accepted):
                calls.append(a)
                if a==1: return [state.mark('少爷')]
                if a==2: raise OSError('test disconnect')
                return ['Xin chào']
            load=lambda p:json.loads(p.read_text(encoding='utf-8'))
            save=lambda p,v:p.write_text(json.dumps(v,ensure_ascii=False),encoding='utf-8')
            with self.assertRaises(OSError):
                resumable_batch(path,0,3,load,save,translate,noop,noop,1)
            self.assertEqual(load(path),['Xin chào','[CHƯA DỊCH] 少爷'])
            self.assertEqual(resumable_batch(path,0,3,load,save,lambda a,b,c:['Tạm biệt'],noop,noop,1),['Xin chào','[CHƯA DỊCH] 少爷','Tạm biệt'])
