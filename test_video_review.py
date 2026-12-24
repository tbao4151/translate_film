"""Offline protocol tests for synchronized review. No external network or AI."""
import contextlib
import engine
from manual_subtitles import ManualSession
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from video_review import VideoReview


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.video = Path(self.temp.name) / 'phim mau.mp4'
        self.video.write_bytes(bytes(range(100)))
        self.zh = self.video.parent/'source.zh.srt'
        self.auto = self.video.parent/'auto.vi.srt'
        source = [engine.Cue(.2, 2, '你好'), engine.Cue(2.5, 4, '陆总')]
        current = [engine.Cue(.2, 2, '你好'), engine.Cue(2.5, 4, 'Bản dịch')]
        engine.write_srt(self.zh, source)
        engine.write_srt(self.auto, current)
        self.session = ManualSession(self.zh,self.auto,source,current,
            read_srt=engine.read_srt,write_srt=engine.write_srt,write_backup=engine.atomic_text)
        self.lock_count = 0

        @contextlib.contextmanager
        def lock():
            self.lock_count += 1
            yield

        self.review = VideoReview(self.video, self.session, lock, selected=1, cover=17, duration=8, font_size=30)
        self.addCleanup(self.review.close)

    def request(self, route, data=None, headers=None, method=None):
        h = dict(headers or {})
        if data is not None:
            h.setdefault('Origin', self.review.origin)
            h.setdefault('Content-Type', 'application/json')
            data = json.dumps(data).encode()
        return urlopen(Request(self.review.url + route, data=data, headers=h, method=method), timeout=3)

    def test_page_and_state(self):
        with self.request('') as r:
            self.assertIn('Biên tập cùng video', r.read().decode())
            self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])
        with self.request('state') as r:
            state = json.load(r)
        self.assertEqual(state['selected'], 1)
        self.assertEqual(state['cover'], 17)
        self.assertEqual(state['duration'], 8)
        self.assertEqual(state['font_size'], 30)
        self.assertTrue(state['cues'][0]['issue'])
        self.assertEqual(state['cues'][1]['zh'], '陆总')

    def test_range_and_head(self):
        for value, content, expected in [('bytes=10-19', bytes(range(10,20)), 'bytes 10-19/100'),
                                         ('bytes=97-', bytes(range(97,100)), 'bytes 97-99/100'),
                                         ('bytes=-4', bytes(range(96,100)), 'bytes 96-99/100')]:
            with self.request('video', headers={'Range': value}) as r:
                self.assertEqual(r.status, 206)
                self.assertEqual(r.headers['Content-Range'], expected)
                self.assertEqual(r.read(), content)
        with self.request('video', method='HEAD') as r:
            self.assertEqual(r.headers['Content-Length'], '100')
            self.assertEqual(r.read(), b'')
        with self.assertRaises(HTTPError) as err:
            self.request('video', headers={'Range': 'bytes=100-200'})
        self.assertEqual(err.exception.code, 416)

    def test_save_and_stale_draft(self):
        before = list(self.session.cues)
        with self.request('save', {'index': 0, 'text': '  Xin chào  ', 'expected': '你好', 'revision': 0}) as r:
            result = json.load(r)
        self.assertEqual(result, {'text': 'Xin chào', 'saved': 1, 'issue': False})
        self.assertEqual(self.lock_count, 1)
        self.assertEqual(self.session.cues[1], before[1])
        self.assertEqual((self.session.cues[0].start, self.session.cues[0].end), (.2, 2))
        self.assertEqual(self.video.read_bytes(), bytes(range(100)))
        with self.assertRaises(HTTPError) as err:
            self.request('save', {'index': 0, 'text': 'Ghi đè', 'expected': '你好', 'revision': 0})
        self.assertEqual(err.exception.code, 409)
        self.assertEqual(self.session.cues[0].text, 'Xin chào')

    def test_reject_invalid_session_origin_and_index(self):
        payload = {'index': 0, 'text': 'Mới', 'expected': '你好', 'revision': 0}
        with self.assertRaises(HTTPError) as err:
            self.request('save', payload, {'Origin': 'https://example.invalid'})
        self.assertEqual(err.exception.code, 403)
        with self.assertRaises(HTTPError) as err:
            self.request('state', headers={'Host': 'example.invalid'})
        self.assertEqual(err.exception.code, 403)
        with self.assertRaises(HTTPError) as err:
            urlopen(self.review.origin + '/wrong/state', timeout=3)
        self.assertEqual(err.exception.code, 404)
        for index in (-1, 2, True):
            with self.assertRaises(HTTPError) as err:
                self.request('save', dict(payload, index=index))
            self.assertEqual(err.exception.code, 409)
        self.assertEqual(self.lock_count, 0)

    def test_timeline_split_insert_retime_and_stale_index(self):
        source = self.zh.read_bytes()
        original = self.auto.read_bytes()
        split = {'operation':'split','index':1,'at':3200,'left':'Giám đốc','right':'Lục','revision':0}
        with self.request('timeline', split) as r:
            state=json.load(r)
        self.assertEqual(state['selected'],2)
        self.assertEqual(state['saved'],1)
        self.assertEqual(len(state['cues']),3)
        self.assertEqual(state['cues'][1]['zh'],'')
        with self.assertRaises(HTTPError) as err:
            self.request('save', {'index':1,'text':'Sai dòng','expected':'Giám đốc','revision':0})
        self.assertEqual(err.exception.code,409)
        with self.request('timeline', {'operation':'insert','start':2100,'end':2400,'text':'Câu mới','revision':1}) as r:
            state=json.load(r)
        self.assertEqual(state['selected'],1)
        self.assertEqual(state['cues'][2]['text'],'Giám đốc')
        with self.request('timeline', {'operation':'retime','index':1,'start':2050,'end':2450,'text':'Câu mới sửa','revision':2}) as r:
            state=json.load(r)
        self.assertEqual(state['saved'],3)
        self.assertEqual(engine.read_srt(self.session.dest), [
            engine.Cue(.2,2,'你好'),engine.Cue(2.05,2.45,'Câu mới sửa'),
            engine.Cue(2.5,3.2,'Giám đốc'),engine.Cue(3.2,4,'Lục')])
        self.assertEqual(self.zh.read_bytes(),source)
        self.assertEqual(self.auto.read_bytes(),original)
        self.assertEqual(self.session.backup.read_bytes(),original)
        self.assertEqual(self.lock_count,3)

    def test_reject_timeline_invalid_and_style(self):
        invalid=[
            {'operation':'insert','start':1900,'end':2200,'text':'Trùng'},
            {'operation':'insert','start':5000,'end':8001,'text':'Ngoài phim'},
            {'operation':'insert','start':True,'end':2200,'text':'Sai'},
            {'operation':'retime','index':0,'start':1000,'end':1000,'text':'Rỗng'},
            {'operation':'retime','index':0,'start':1000,'end':3000,'text':'Trùng'},
            {'operation':'split','index':1,'at':2500,'left':'A','right':'B'},
            {'operation':'split','index':1,'at':3000,'left':'A','right':''},
        ]
        before=list(self.session.cues)
        for data in invalid:
            with self.subTest(data=data),self.assertRaises(HTTPError) as err:
                self.request('timeline',dict(data,revision=0))
            self.assertEqual(err.exception.code,409)
        self.assertEqual(self.session.cues,before)
        self.assertFalse(self.session.dest.exists())
        self.assertIsNone(self.session.backup)
        with self.request('style',{'font_size':24}) as r:
            self.assertEqual(json.load(r),{'font_size':24})
        self.assertEqual(self.review.font_size,24)
        for font in (17,65,True,'30'):
            with self.assertRaises(HTTPError) as err:
                self.request('style',{'font_size':font})
            self.assertEqual(err.exception.code,409)

    def test_delete_undo_replace_and_reject_stale_revision(self):
        before=list(self.session.cues)
        original=self.auto.read_bytes()
        source=self.zh.read_bytes()
        with self.request('timeline',{'operation':'delete','index':0,'revision':0}) as r:
            state=json.load(r)
        self.assertEqual(state['saved'],1)
        self.assertEqual(state['selected'],0)
        self.assertEqual(state['deleted'],{'start':.2,'end':2})
        self.assertEqual(engine.read_srt(self.session.dest),before[1:])
        with self.assertRaises(HTTPError) as err:
            self.request('timeline',{'operation':'undo_delete','revision':0})
        self.assertEqual(err.exception.code,409)
        with self.assertRaises(HTTPError) as err:
            self.request('timeline',{'operation':'delete','index':0,'revision':1})
        self.assertEqual(err.exception.code,409)
        with self.request('timeline',{'operation':'undo_delete','revision':1}) as r:
            state=json.load(r)
        self.assertIsNone(state['deleted'])
        self.assertEqual(engine.read_srt(self.session.dest),before)
        with self.request('timeline',{'operation':'delete','index':0,'revision':2}) as r:
            self.assertEqual(json.load(r)['saved'],3)
        with self.request('timeline',{'operation':'insert','start':200,'end':2000,'text':'Lời mới','revision':3}) as r:
            state=json.load(r)
        self.assertIsNone(state['deleted'])
        self.assertEqual(engine.read_srt(self.session.dest),[engine.Cue(.2,2,'Lời mới'),before[1]])
        self.assertEqual(self.auto.read_bytes(),original)
        self.assertEqual(self.zh.read_bytes(),source)
        self.assertEqual(self.session.backup.read_bytes(),original)

    def test_finish_disallows_save(self):
        with self.request('finish', {}) as r:
            self.assertTrue(json.load(r)['ok'])
        self.assertTrue(self.review.finished.is_set())
        with self.assertRaises(HTTPError) as err:
            self.request('save', {'index': 0, 'text': 'Mới', 'expected': '你好', 'revision': 0})
        self.assertEqual(err.exception.code, 409)
        self.review.close()
        self.review.close()
        self.assertFalse(self.review.thread.is_alive())


if __name__ == '__main__':
    unittest.main()
