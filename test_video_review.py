"""Offline protocol tests for synchronized review. No external network or AI."""
import contextlib
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from video_review import VideoReview


@dataclasses.dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


class Session:
    def __init__(self):
        self.cues = [Cue(.2, 2, '你好'), Cue(2.5, 4, 'Bản dịch')]
        self.saved = 0
        self.source = ['你好', '陆总']

    def rows(self, errors_only=False):
        return [i for i, c in enumerate(self.cues) if not errors_only or c.text == '你好']

    def chinese(self, i):
        return self.source[i]

    def save(self, i, text):
        text = ' '.join(text.split())
        if not text:
            raise ValueError('Không được để trống.')
        if self.cues[i].text != text:
            self.cues[i] = dataclasses.replace(self.cues[i], text=text)
            self.saved += 1


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.video = Path(self.temp.name) / 'phim mau.mp4'
        self.video.write_bytes(bytes(range(100)))
        self.session = Session()
        self.lock_count = 0

        @contextlib.contextmanager
        def lock():
            self.lock_count += 1
            yield

        self.review = VideoReview(self.video, self.session, lock, selected=1, cover=17)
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
        with self.request('save', {'index': 0, 'text': '  Xin chào  ', 'expected': '你好'}) as r:
            result = json.load(r)
        self.assertEqual(result, {'text': 'Xin chào', 'saved': 1, 'issue': False})
        self.assertEqual(self.lock_count, 1)
        self.assertEqual(self.session.cues[1], before[1])
        self.assertEqual((self.session.cues[0].start, self.session.cues[0].end), (.2, 2))
        self.assertEqual(self.video.read_bytes(), bytes(range(100)))
        with self.assertRaises(HTTPError) as err:
            self.request('save', {'index': 0, 'text': 'Ghi đè', 'expected': '你好'})
        self.assertEqual(err.exception.code, 409)
        self.assertEqual(self.session.cues[0].text, 'Xin chào')

    def test_reject_invalid_session_origin_and_index(self):
        payload = {'index': 0, 'text': 'Mới', 'expected': '你好'}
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

    def test_finish_disallows_save(self):
        with self.request('finish', {}) as r:
            self.assertTrue(json.load(r)['ok'])
        self.assertTrue(self.review.finished.is_set())
        with self.assertRaises(HTTPError) as err:
            self.request('save', {'index': 0, 'text': 'Mới', 'expected': '你好'})
        self.assertEqual(err.exception.code, 409)
        self.review.close()
        self.review.close()
        self.assertFalse(self.review.thread.is_alive())


if __name__ == '__main__':
    unittest.main()
