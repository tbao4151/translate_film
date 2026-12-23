import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import URLError

from ollama_recovery import RetryPolicy, is_timeout, resumable_batch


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
        self.assertEqual(calls[0], (4, False, 240))
        self.assertEqual(sum(s==4 for s,_,_ in calls), 1)
        self.assertEqual(p.limit,1)
        self.assertTrue(all(c and t==600 for s,c,t in calls if s==1))

    def test_single_timeout_uses_compact_and_longer_timeout(self):
        p = RetryPolicy(); calls = []
        def call(compact, timeout):
            calls.append((compact, timeout))
            if len(calls)==1:
                raise URLError(TimeoutError('timed out'))
            return ['ok']
        self.assertEqual(p.request(1, call, lambda: self.fail('split'), noop, noop, Cancelled), ['ok'])
        self.assertEqual(calls, [(False,240),(True,600)])
        self.assertTrue(is_timeout(URLError('timed out')))
        self.assertFalse(is_timeout(URLError('connection refused')))

    def test_persistent_timeout_fails_without_fake_translation(self):
        p = RetryPolicy(); calls = []
        def call(compact, timeout):
            calls.append(timeout)
            raise TimeoutError()
        with self.assertRaises(RuntimeError):
            p.request(1, call, lambda: self.fail('split'), noop, noop, Cancelled)
        self.assertEqual(calls,[240,600])

    def test_invalid_json_retry_then_split(self):
        p = RetryPolicy(); calls = []
        def call(*a):
            calls.append(a)
            raise ValueError('invalid JSON')
        self.assertEqual(p.request(2, call, lambda:['a','b'], noop, noop, Cancelled), ['a','b'])
        self.assertEqual(calls,[(False,240),(False,240)])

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
