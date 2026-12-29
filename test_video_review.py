"""Offline protocol tests for synchronized review. No external network or AI."""
import contextlib
import engine
from manual_subtitles import ManualSession
import json
import tempfile
import threading
import unittest
import wave
from unittest.mock import patch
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

    def enable_cleanup(self, media=False):
        from video_cleanup_session import CleanupSession
        from video_cleanup_plan import PlanStore
        self.review.close()
        if media:
            import shutil
            import subprocess
            if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
                self.skipTest('FFmpeg and FFprobe needed for cleanup evidence')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=s=160x90:r=12:d=8',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(self.video)], check=True)
        self.store = PlanStore(self.video.parent, self.video, 8000, engine.project_lock)
        self.cleanup = CleanupSession(self.store, self.video)
        self.review = VideoReview(self.video, self.session,
                                  lambda: engine.project_lock(self.video.parent), cleanup=self.cleanup)
        self.addCleanup(self.review.close)

    def cleanup_request(self, data):
        with self.request('cleanup/command', data) as response:
            return json.load(response)

    def assert_http_error(self, code, route, data=None, headers=None, method=None):
        with self.assertRaises(HTTPError) as err:
            self.request(route, data, headers, method)
        with err.exception:
            self.assertEqual(err.exception.code, code)

    def request(self, route, data=None, headers=None, method=None):
        h = dict(headers or {})
        if isinstance(data, dict):
            h.setdefault('Origin', self.review.origin)
            h.setdefault('Content-Type', 'application/json')
            data = json.dumps(data).encode()
        return urlopen(Request(self.review.url + route, data=data, headers=h, method=method), timeout=3)

    def test_page_and_state(self):
        with self.request('') as r:
            self.assertIn('<h1>BaoNghia EditVideo</h1>', r.read().decode('utf-8'))
            self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])
        with self.request('state') as r:
            state = json.load(r)
        self.assertEqual(state['selected'], 1)
        self.assertEqual(state['cover'], 17)
        self.assertEqual(state['duration'], 8)
        self.assertEqual(state['font_size'], 30)
        self.assertTrue(state['cues'][0]['issue'])
        self.assertEqual(state['cues'][1]['zh'], '陆总')

    def test_editor_generates_audio_from_saved_subtitle_and_invalidates_on_edit(self):
        with self.request('state') as response:
            state = json.load(response)

        def synthesize(config, texts, dest, job):
            self.assertEqual(texts, ['Bản dịch'])
            dest.mkdir()
            audio = dest / '000001.wav'
            with wave.open(str(audio), 'wb') as wav:
                wav.setparams((1, 2, 24000, 0, 'NONE', ''))
                wav.writeframes(b'\x00\x06' * 2400)
            return [audio]

        with patch('video_dubbing.synthesize', synthesize):
            with self.request('dub/preview', {'index': 1, 'revision': state['saved']}) as response:
                url = json.load(response)['audio']
        with self.request(url) as response:
            self.assertEqual(response.headers.get_content_type(), 'audio/wav')
            from io import BytesIO
            with wave.open(BytesIO(response.read())) as wav:
                self.assertEqual(wav.readframes(2), b'\x00\x06' * 2)
        with self.request('save', {'index': 1, 'text': 'Đã sửa', 'expected': 'Bản dịch', 'revision': state['saved']}):
            pass
        self.assert_http_error(404, url)
        self.assert_http_error(409, 'dub/preview', {'index': 1, 'revision': state['saved']})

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

    def test_cleanup_assets_and_origin(self):
        self.enable_cleanup()
        self.assert_http_error(403, 'cleanup/command', b'{}', {'Content-Type': 'application/json'})
        self.assert_http_error(403, 'cleanup/upload/logo', b'a', {'Content-Type': 'image/png'})
        self.assert_http_error(404, 'cleanup/asset/not-a-managed-id')
        headers = {'Origin': self.review.origin, 'Content-Type': 'image/png', 'X-Cleanup-Revision': '0'}
        self.assert_http_error(413, 'cleanup/upload/logo', headers={**headers, 'Content-Length': '4194305'}, method='POST')
        self.assert_http_error(413, 'cleanup/command', headers={**headers, 'Content-Type': 'application/json', 'Content-Length': '65537'}, method='POST')
        # A real one-pixel PNG is decoded and re-encoded before being served.
        from test_video_cleanup_plan import png
        pixel = png()
        with self.request('cleanup/upload/logo', pixel, headers) as r:
            logo = json.load(r)['logo']
        with self.request('cleanup/asset/' + logo) as r:
            self.assertEqual(r.headers.get_content_type(), 'image/png')
            self.assertTrue(r.read().startswith(b'\x89PNG\r\n\x1a\n'))
        self.assert_http_error(404, 'cleanup/asset/' + '0' * 32)
        self.assert_http_error(404, 'cleanup/asset/../state')
        self.assert_http_error(409, 'cleanup/upload/logo', pixel, headers)
        self.assert_http_error(404, 'cleanup/evidence?ms=0')
        with self.request('cleanup.js') as r:
            self.assertEqual(r.headers.get_content_type(), 'text/javascript')

    def test_cleanup_approval_is_explicit_and_persists(self):
        self.enable_cleanup(media=True)
        original = self.video.read_bytes()
        rect = {'x': .1, 'y': .2, 'w': .5, 'h': .4}
        first = self.cleanup_request({'op': 'add', 'revision': 0, 'kind': 'content',
                                     'start_ms': 1000, 'end_ms': 2200, 'evidence_ms': 1200, 'rect': rect})
        chosen = first['items'][0]['id']
        for ms in (200, 1200, 2200):
            with self.request(f'cleanup/evidence?ms={ms}') as r:
                self.assertEqual(r.headers.get_content_type(), 'image/png')
                self.assertTrue(r.read().startswith(b'\x89PNG\r\n\x1a\n'))
        self.assert_http_error(404, 'cleanup/evidence?ms=1199')
        second = self.cleanup_request({'op': 'add', 'revision': first['revision'], 'kind': 'ad',
                                       'start_ms': 2100, 'end_ms': 4000})
        other = second['items'][1]['id']
        self.assertEqual([i.action for i in self.store.load().items if i.action], [])
        revision = second['revision']
        for payload in ({'ids': [chosen, chosen], 'action': 'blur'}, {'ids': [other], 'action': 'blur'},
                        {'ids': [chosen, 'unknown'], 'action': 'blur'}, {'ids': [chosen], 'action': 'logo'}):
            self.assert_http_error(409, 'cleanup/command', {'op': 'approve', 'revision': revision, **payload})
        self.assert_http_error(409, 'cleanup/command', {'op': 'approve', 'revision': 0, 'ids': [chosen], 'action': 'blur'})
        approved = self.cleanup_request({'op': 'approve', 'revision': revision, 'ids': [chosen], 'action': 'blur'})
        self.assertEqual(approved['summary']['approved'], 1)
        with self.request('cleanup/state?page=0') as r:
            reloaded = json.load(r)
        self.assertEqual([i['id'] for i in reloaded['items'] if i['status'] == 'approved'], [chosen])
        self.assertEqual([i['id'] for i in reloaded['items'] if i['status'] == 'pending'], [other])
        self.assertEqual(self.store.load().items[0].action, 'blur')
        self.assert_http_error(409, 'cleanup/command', {'op': 'edit', 'revision': approved['revision'],
                               'id': chosen, 'start_ms': 1050, 'end_ms': 2000, 'rect': rect})
        reopened = self.cleanup_request({'op': 'reopen', 'revision': approved['revision'], 'ids': [chosen]})
        self.assertEqual(reopened['summary']['approved'], 0)
        skipped = self.cleanup_request({'op': 'skip', 'revision': reopened['revision'], 'ids': [other]})
        self.assertEqual(skipped['summary']['skipped'], 1)
        self.assertEqual(self.video.read_bytes(), original)
        self.assertFalse(self.session.dest.exists())

    def test_edit_visual_keeps_approval_rejects_stale_revision_and_cut(self):
        from test_video_cleanup_plan import png
        from video_cleanup_plan import Item, Rect

        self.enable_cleanup(media=True)
        plan = self.store.save_asset('logo', png(), 0)
        rect = Rect(.1, .2, .3, .4)
        plan = self.store.merge_pending([Item('logo', 'logo', 1000, 2400, 'Logo', 1200, rect),
                                         Item('cut', 'ad', 3000, 3500, 'Ad', 3000, None)])
        approved = self.cleanup_request({'op':'approve', 'revision':plan.revision, 'ids':['logo'], 'action':'overlay'})
        approved = self.cleanup_request({'op':'approve', 'revision':approved['revision'], 'ids':['cut'], 'action':'cut'})
        changes = {'op':'edit_visual', 'revision':approved['revision'], 'id':'logo', 'start_ms':2000, 'end_ms':4200,
                   'rect':{'x':.6, 'y':.2, 'w':.3, 'h':.4}}
        self.assert_http_error(409, 'cleanup/command', {**changes, 'revision':plan.revision})
        self.assert_http_error(409, 'cleanup/command', {**changes, 'id':'cut'})
        self.assert_http_error(409, 'cleanup/command', {**changes, 'rect':None})
        self.cleanup_request(changes)
        logo, cut = self.store.load().items
        self.assertEqual((logo.start_ms, logo.end_ms, logo.evidence_ms, logo.rect, logo.status, logo.action),
                         (2000, 4200, 2000, Rect(.6, .2, .3, .4), 'approved', 'overlay'))
        self.assertEqual((cut.start_ms, cut.end_ms, cut.action), (3000, 3500, 'cut'))

    def test_trimming_tracked_text_preserves_later_rectangles(self):
        from video_cleanup_plan import Item, Rect, TimedRect

        self.enable_cleanup(media=True)
        initial, middle, last = Rect(.1, .7, .2, .1), Rect(.2, .7, .3, .1), Rect(.3, .7, .4, .1)
        original = Item('line', 'text', 1000, 5000, 'Dòng chữ mẫu', 1000, initial,
                        positions=(TimedRect(2000, middle), TimedRect(3000, last)))
        plan = self.store.merge_pending([original])
        edit = {'op': 'edit', 'id': 'line', 'revision': plan.revision, 'start_ms': 2500, 'end_ms': 4500}
        response = self.cleanup_request(edit)
        saved, = self.store.load().items
        self.assertEqual((saved.rect, saved.positions), (middle, (TimedRect(3000, last),)))
        edit.update(revision=response['revision'], rect={'x': .2, 'y': .2, 'w': .4, 'h': .3})
        self.cleanup_request(edit)
        saved, = self.store.load().items
        self.assertEqual((saved.rect, saved.positions), (Rect(.2, .2, .4, .3), ()))

    def test_cleanup_evidence_near_end_still_has_a_frame(self):
        self.enable_cleanup(media=True)
        self.cleanup_request({'op':'add', 'revision':0, 'kind':'content', 'start_ms':7400,
                              'end_ms':8000, 'evidence_ms':7800})
        with self.request('cleanup/evidence?ms=7999') as r:
            self.assertTrue(r.read().startswith(b'\x89PNG\r\n\x1a\n'))

    def test_cleanup_state_paginates_and_does_not_disclose_paths(self):
        self.enable_cleanup()
        from video_cleanup_plan import Item
        items = [Item(str(i), 'ad', i * 100, i * 100 + 100, 'Dấu hiệu', i * 100, None) for i in range(55)]
        if hasattr(self, 'store'):
            self.store.merge_pending(items)
        with self.request('cleanup/state?page=1') as r:
            state = json.load(r)
        self.assertEqual(state['total'], 55)
        self.assertEqual([item['id'] for item in state['items']], ['50', '51', '52', '53', '54'])
        self.assertNotIn(str(self.video.parent), repr(state))
        self.assert_http_error(400, 'cleanup/state?page=-1')
        self.assert_http_error(400, 'cleanup/state?page=0&page=1')

    def test_cleanup_import_only_accepts_registered_revision(self):
        self.enable_cleanup(media=True)
        from dataclasses import replace
        from video_cleanup_plan import Item, PlanStore
        from video_cleanup_session import CleanupSession
        lock_root = self.video.parent
        current_root, prior_root = [lock_root / 'revisions' / name for name in ('current', 'prior')]
        previous = PlanStore(prior_root, self.video, 8000, engine.project_lock)
        approved = Item('approved', 'ad', 100, 800, 'Đã kiểm tra', 100, None, 'approved', 'cut')
        pending = Item('pending', 'content', 1000, 1200, 'Chưa kiểm tra', 1000, None)
        prior_snapshot = previous.update(0, lambda p: replace(p, items=(approved, pending)))
        self.review.close()
        store = PlanStore(current_root, self.video, 8000, engine.project_lock)
        cleanup = CleanupSession(store, self.video, {'Bản trước': previous})
        self.review = VideoReview(self.video, self.session, lambda: engine.project_lock(lock_root), cleanup=cleanup)
        self.addCleanup(self.review.close)
        with self.request('cleanup/state') as r:
            self.assertEqual(json.load(r)['previous'], [{'label':'Bản trước', 'revision':1, 'approved':1, 'cut_ms':700}])
        payload = {'op':'import', 'revision':0, 'previous':'Bản trước', 'previous_revision':prior_snapshot.revision}
        self.assert_http_error(409, 'cleanup/command', {**payload, 'previous':str(prior_root)})
        self.assert_http_error(409, 'cleanup/command', {**payload, 'previous_revision':0})
        imported = self.cleanup_request(payload)
        self.assertEqual([i['id'] for i in imported['items']], ['approved'])
        self.assertEqual(store.load().items, (approved,))
        self.assertEqual(previous.load().items, (approved, pending))

    def test_cleanup_scan_does_not_block_stream_and_finish_joins_worker(self):
        from unittest.mock import patch
        from video_cleanup_plan import Item
        from video_cleanup_scan import ScanCapabilities
        self.enable_cleanup()
        entered, exited = threading.Event(), threading.Event()
        candidate = Item('candidate', 'ad', 100, 800, 'Dấu hiệu', 100, None)

        def scan(video, options, *, map_sample, job, on_batch):
            self.assertEqual((options.start_ms, options.end_ms), (100, 900))
            self.assertIsNone(map_sample)
            job.log('Không quét chữ OCR: failed at C:\\private\\model.onnx')
            on_batch((candidate,))
            job.progress(60, 'Đang quét')
            entered.set()
            try:
                self.assertTrue(job.stop.wait(8))
                job.check()
            finally:
                exited.set()

        with patch('video_cleanup_scan.scan', scan), patch('video_cleanup_scan.capabilities', return_value=ScanCapabilities(True, True, False)):
            running = self.cleanup_request({'op':'scan_start', 'revision':0, 'start_ms':100, 'end_ms':900})
            self.assertTrue(running['scan']['running'])
            self.assertTrue(entered.wait(3))
            with self.request('video', headers={'Range':'bytes=10-19'}) as r:
                self.assertEqual(r.read(), bytes(range(10, 20)))
            with self.request('cleanup/state') as r:
                state = json.load(r)
            self.assertEqual(state['scan']['progress'], 60)
            self.assertEqual(state['items'][0]['status'], 'pending')
            self.assertIn('OCR', ' '.join(state['scan']['warnings']))
            self.assertNotIn('model.onnx', repr(state))
            with self.request('finish', {}) as r:
                self.assertTrue(json.load(r)['ok'])
            self.assertTrue(exited.is_set())
            self.assertFalse(self.cleanup._worker.is_alive())
            self.assertEqual(self.store.load().items, (candidate,))
            self.assert_http_error(409, 'cleanup/command', {'op':'scan_start', 'revision':state['revision']})

    def test_cleanup_scan_retries_project_lock_contention_then_saves_batch(self):
        from unittest.mock import patch
        from video_cleanup_plan import Item
        from video_cleanup_scan import ScanCapabilities
        self.enable_cleanup()
        locked = threading.Event()
        attempted = threading.Event()
        candidate = Item('candidate', 'ad', 100, 800, 'Dấu hiệu', 100, None)
        original_merge = self.store.merge_pending

        def merge(items):
            try:
                return original_merge(items)
            except RuntimeError:
                attempted.set()
                raise

        def scan(video, options, *, map_sample, job, on_batch):
            self.assertTrue(locked.wait(2))
            on_batch((candidate,))

        with patch.object(self.store, 'merge_pending', merge), patch('video_cleanup_scan.scan', scan), \
             patch('video_cleanup_scan.capabilities', return_value=ScanCapabilities(True, True, False)):
            self.cleanup_request({'op':'scan_start', 'revision':0})
            with engine.project_lock(self.video.parent):
                locked.set()
                self.assertTrue(attempted.wait(2))
            self.cleanup._worker.join(timeout=4)
            with self.request('cleanup/state') as r:
                state = json.load(r)
        self.assertEqual(state['scan']['status'], 'done')
        self.assertEqual(self.store.load().items, (candidate,))

    def test_cleanup_scan_reports_unmerged_batch_on_stop(self):
        from unittest.mock import patch
        from video_cleanup_plan import Item
        from video_cleanup_scan import ScanCapabilities
        self.enable_cleanup()
        locked = threading.Event()
        attempted = threading.Event()
        original_merge = self.store.merge_pending

        def merge(items):
            try:
                return original_merge(items)
            except RuntimeError:
                attempted.set()
                raise

        def scan(video, options, *, map_sample, job, on_batch):
            self.assertTrue(locked.wait(2))
            on_batch((Item('candidate', 'ad', 100, 800, 'Dấu hiệu', 100, None),))

        with patch.object(self.store, 'merge_pending', merge), patch('video_cleanup_scan.scan', scan), \
             patch('video_cleanup_scan.capabilities', return_value=ScanCapabilities(True, True, False)):
            self.cleanup_request({'op':'scan_start', 'revision':0})
            with engine.project_lock(self.video.parent):
                locked.set()
                self.assertTrue(attempted.wait(2))
                with self.request('finish', {}) as r:
                    self.assertTrue(json.load(r)['ok'])
                self.assertFalse(self.cleanup._worker.is_alive())
            with self.request('cleanup/state') as r:
                state = json.load(r)
        self.assertEqual(state['scan']['status'], 'error')
        self.assertTrue(any('lô đề xuất chưa lưu' in warning for warning in state['scan']['warnings']))
        self.assertFalse(self.store.load().items)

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
