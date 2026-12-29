import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import engine
from video_cleanup_plan import Rect


class Classification(unittest.TestCase):
    def classify(self, frames, **kwargs):
        from video_cleanup_scan import classify
        return list(classify(frames, step_ms=1000, end_ms=12000, **{
            'text_boxes': None, 'qr_boxes': None, 'reference': None, **kwargs,
        }))

    def test_sparse_proposals_need_evidence_and_stay_pending(self):
        from video_cleanup_scan import Frame, TextBox
        # Two fixed overlays on changing imagery, plus an isolated full-frame map match.
        checker = (np.indices((24, 32)).sum(axis=0) // 3 % 2 * 235).astype(np.uint8)
        reference = np.random.default_rng(12).integers(0, 256, (144, 256, 3), dtype=np.uint8)
        frames = []
        for i in range(12):
            rgb = np.full_like(reference, 40 if i % 2 else 175)
            rgb[4:28, 10:42] = checker[..., None]
            rgb[58:82, 110:142] = checker[..., None]
            frames.append(Frame(i * 1000, reference.copy() if i == 10 else rgb))
        caption = Rect(.26, .83, .45, .07)
        offer = Rect(.48, .28, .3, .06)
        qr = Rect(.82, .58, .12, .2)

        def text(frame):
            i = frame.at_ms // 1000
            if i in (0, 1):
                return [TextBox(offer, 'BrandName', .97)]
            if i in (2, 3):
                return [TextBox(caption, 'Vietnamese caption' if i == 2 else '字幕', .9)]
            if i in (4, 5):
                return [TextBox(offer, 'Mua ngay' if i == 4 else '扫码购买', .85)]
            return []

        found = self.classify(frames, text_boxes=text, qr_boxes=lambda f: [qr] if
                              f.at_ms in (7000, 8000) else [], reference=reference)
        self.assertEqual({i.kind for i in found}, {'logo', 'text', 'ad', 'map'})
        self.assertTrue(all(i.status == 'pending' and i.action is None and
                            i.start_ms <= i.evidence_ms < i.end_ms for i in found))
        ads = [i for i in found if i.kind == 'ad']
        self.assertEqual({i.rect for i in ads}, {offer, qr})
        self.assertTrue(all(i.start_ms >= 4000 for i in ads))
        self.assertTrue(any(i.kind == 'text' and i.rect == caption for i in found))
        self.assertTrue(any(i.kind == 'logo' and i.rect.x < .18 for i in found))
        self.assertTrue(any(i.kind == 'logo' and .36 < i.rect.x < .56 for i in found))
        self.assertEqual([(i.start_ms, i.evidence_ms, i.rect) for i in found if i.kind == 'map'],
                         [(10000, 10000, Rect(0, 0, 1, 1))])

    def test_missing_optional_detectors_and_no_map_reference(self):
        from video_cleanup_scan import capabilities, Frame, ScanCapabilities
        with patch.dict('sys.modules', {'cv2': None, 'rapidocr': None}):
            self.assertEqual(capabilities(None), ScanCapabilities(False, False, False))
        frame = np.random.default_rng(22).integers(0, 256, (72, 128, 3), dtype=np.uint8)
        self.assertEqual(self.classify(Frame(i * 1000, frame) for i in range(5)), [])

    def test_ads_need_adjacent_matching_signal_and_reliable_ocr(self):
        from video_cleanup_scan import Frame, TextBox
        image = np.zeros((72, 128, 3), dtype=np.uint8)
        rect = Rect(.2, .2, .4, .2)
        isolated = {0: [TextBox(rect, 'Mua ngay', .8)],
                    2000: [TextBox(rect, 'Mua ngay', .8)],
                    3000: [TextBox(rect, 'Mua ngay', .74)],
                    4000: [TextBox(rect, 'Đặt hàng', .99)],
                    5000: [TextBox(rect, 'Đặt hàng', .99)],
                    6000: [TextBox(rect, 'Đặt hàng 0987654321', .99)],
                    7000: [TextBox(rect, '订购电话 12345678', .9)]}
        found = self.classify([Frame(i * 1000, image) for i in range(8)],
                              text_boxes=lambda f: isolated[f.at_ms] if f.at_ms in isolated else [])
        self.assertEqual([(i.start_ms, i.end_ms) for i in found if i.kind == 'ad'], [(6000, 8000)])

    def test_optional_detector_errors_warn_without_disclosing_paths(self):
        from video_cleanup_scan import Frame, _safe_optional
        warnings = []
        job = engine.Job(log=warnings.append)
        image = np.zeros((72, 128, 3), dtype=np.uint8)

        def fail(*args):
            raise RuntimeError('E:/private/model.onnx')

        self.assertIsNone(_safe_optional(fail, 'chữ OCR', job))
        detector = _safe_optional(lambda: fail, 'mã QR', job)
        self.assertEqual(detector(Frame(0, image)), [])
        self.assertEqual(detector(Frame(1000, image)), [])
        self.assertEqual(len(warnings), 2)
        self.assertIn('OCR', warnings[0])
        self.assertIn('QR', warnings[1])
        self.assertFalse(any('E:/private' in message for message in warnings))

    def test_missing_sampling_slot_cannot_count_as_adjacent_ad_evidence(self):
        from video_cleanup_scan import Frame, TextBox
        image = np.zeros((72, 128, 3), dtype=np.uint8)
        ad = TextBox(Rect(.2, .2, .4, .2), 'Mua ngay', .95)
        missing = self.classify([Frame(900, image), Frame(2100, image)], text_boxes=lambda _: [ad])
        self.assertEqual(missing, [])
        adjacent = self.classify([Frame(100, image), Frame(1800, image)], text_boxes=lambda _: [ad])
        self.assertEqual([(item.start_ms, item.end_ms) for item in adjacent], [(100, 2800)])

    def test_cancel_inside_detector_preserves_previously_confirmed_tracks(self):
        from video_cleanup_scan import Frame, TextBox, classify
        image = np.zeros((72, 128, 3), dtype=np.uint8)
        ad = TextBox(Rect(.2, .2, .4, .2), 'Mua ngay', .95)

        def text(frame):
            if frame.at_ms == 2000:
                raise engine.Cancelled()
            return [ad]

        proposals = []
        with self.assertRaises(engine.Cancelled):
            proposals.extend(classify([Frame(i * 1000, image) for i in range(3)], step_ms=1000, end_ms=3000,
                                      text_boxes=text, qr_boxes=None, reference=None))
        self.assertEqual([(item.start_ms, item.end_ms, item.rect) for item in proposals], [(0, 2000, ad.rect)])

    @unittest.skipUnless(importlib.util.find_spec('cv2'), 'Optional OpenCV is not installed')
    def test_opencv_square_qr_is_located_without_using_payload(self):
        import cv2
        from video_cleanup_scan import Frame, _qr_boxes, _qr_detector, capabilities
        if not hasattr(cv2, 'QRCodeEncoder_create'):
            self.skipTest('This OpenCV build cannot create a QR test fixture')
        symbol = cv2.QRCodeEncoder_create().encode('synthetic fixture')
        symbol = np.repeat(np.repeat(symbol, 4, axis=0), 4, axis=1)
        rgb = np.full((160, 250, 3), 255, dtype=np.uint8)
        rgb[20:20 + symbol.shape[0], 110:110 + symbol.shape[1]] = symbol[..., None]
        detector = _qr_detector()
        self.assertTrue(capabilities(None).qr)
        ads = self.classify([Frame(0, rgb), Frame(1000, rgb)], qr_boxes=lambda f: _qr_boxes(detector, f))
        self.assertEqual(len(ads), 1)
        self.assertEqual(ads[0].kind, 'ad')
        self.assertTrue(.4 < ads[0].rect.x < .55)
        self.assertNotIn('synthetic fixture', ads[0].reason)

    def test_map_matches_resized_scene_but_rejects_wrong_aspect(self):
        from video_cleanup_scan import Frame
        image = np.zeros((80, 128, 3), dtype=np.uint8)
        image[16:64, 16:32] = (80, 170, 200)
        image[48:56, 48:112] = (250, 30, 190)
        resized = np.repeat(np.repeat(image, 2, axis=0), 2, axis=1)
        self.assertEqual([i.kind for i in self.classify([Frame(0, resized)], reference=image)], ['map'])
        wrong_ratio = np.repeat(image, 2, axis=1)
        self.assertEqual(self.classify([Frame(0, wrong_ratio)], reference=image), [])
        self.assertEqual(self.classify([Frame(0, np.roll(image, 24, axis=1))], reference=image), [])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg/ffprobe required')
class VideoScan(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def ffmpeg(self, *args):
        subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', *map(str, args)],
                       capture_output=True, check=True, timeout=20, creationflags=engine.NO_WINDOW)

    def test_real_frames_and_cancel_preserve_committed_batch(self):
        from video_cleanup_scan import ScanOptions, scan
        clip = self.root / 'overlay.mp4'
        # Fixed high-contrast center mark with motion outside it, no OCR model required.
        self.ffmpeg('-f', 'lavfi', '-i', 'color=size=192x112:rate=4:duration=63',
                    '-vf', "geq=lum='40+110*mod(floor(T),2)':cb=128:cr=128,"
                           "drawbox=x=84:y=44:w=24:h=24:c=black:t=fill,"
                           "drawbox=x=87:y=47:w=18:h=18:c=white:t=2,"
                           "drawbox=x=91:y=51:w=10:h=10:c=white:t=2",
                    '-c:v', 'libx264', '-threads', '1', clip)
        job = engine.Job(log=lambda line: None)
        batches = []

        def commit(items):
            batches.append(items)
            job.stop.set()

        with patch.dict('sys.modules', {'cv2': None, 'rapidocr': None}):
            with self.assertRaises(engine.Cancelled):
                scan(clip, ScanOptions(0, 63000), map_sample=None, job=job, on_batch=commit)
            with self.assertRaises(engine.Cancelled):
                scan(clip, ScanOptions(0, 63000), map_sample=None, job=job, on_batch=commit)
        self.assertEqual(len(batches), 1)
        self.assertTrue(batches[0])
        self.assertTrue(all(i.evidence_ms < 60000 and i.end_ms <= 60000 for i in batches[0]))
        self.assertTrue(any(i.kind == 'logo' and .35 < i.rect.x < .6 for i in batches[0]))

    def test_ad_evidence_can_cross_a_commit_boundary(self):
        from video_cleanup_scan import ScanOptions, TextBox, scan
        clip = self.root / 'boundary.mp4'
        self.ffmpeg('-f', 'lavfi', '-i', 'color=black:size=64x48:rate=1:duration=63',
                    '-c:v', 'libx264', '-threads', '1', clip)
        box = TextBox(Rect(.2, .2, .4, .2), 'Mua ngay', .95)
        seen = []
        with patch('video_cleanup_scan._text_detector', return_value=lambda f: [box] if
                   f.at_ms in (59000, 60000) else []), patch.dict('sys.modules', {'cv2': None}):
            scan(clip, ScanOptions(0, 63000), map_sample=None, job=engine.Job(log=lambda _: None),
                 on_batch=seen.extend)
        self.assertEqual([(i.start_ms, i.end_ms, i.evidence_ms) for i in seen if i.kind == 'ad'],
                         [(59000, 61000, 59000)])

    def test_cancel_flushes_only_confirmed_proposals_in_partial_batch(self):
        from video_cleanup_scan import ScanOptions, TextBox, scan
        clip = self.root / 'partial.mp4'
        self.ffmpeg('-f', 'lavfi', '-i', 'color=black:size=64x48:rate=1:duration=6',
                    '-c:v', 'libx264', '-threads', '1', clip)
        ad = TextBox(Rect(.2, .2, .4, .2), 'Mua ngay', .95)
        isolated = TextBox(Rect(.6, .4, .2, .1), 'Mua ngay', .95)
        seen = []
        job = engine.Job(log=lambda _: None)

        def text(frame):
            if frame.at_ms == 1000:
                job.stop.set()
                return [ad, isolated]
            return [ad]

        with patch('video_cleanup_scan._text_detector', return_value=text), patch.dict('sys.modules', {'cv2': None}):
            with self.assertRaises(engine.Cancelled):
                scan(clip, ScanOptions(0, 6000), map_sample=None, job=job, on_batch=seen.extend)
        self.assertEqual([(i.start_ms, i.end_ms, i.rect) for i in seen], [(0, 2000, ad.rect)])

    def test_real_map_reference_is_local_png(self):
        from video_cleanup_scan import ScanOptions, capabilities, scan
        clip, screenshot = self.root / 'map.mp4', self.root / 'map.png'
        self.ffmpeg('-f', 'lavfi', '-i', 'testsrc2=size=112x64:rate=2:duration=4',
                    '-vf', 'tpad=stop_mode=clone:stop_duration=1', '-c:v', 'libx264', '-threads', '1', clip)
        self.ffmpeg('-ss', '2', '-i', clip, '-frames:v', '1', '-threads', '1', screenshot)
        seen = []
        self.assertTrue(capabilities(screenshot).map_sample)
        with patch.dict('sys.modules', {'rapidocr': None, 'cv2': None}):
            scan(clip, ScanOptions(2000, 2500), map_sample=screenshot, job=engine.Job(log=lambda _: None),
                 on_batch=seen.extend)
        self.assertEqual([(i.kind, i.rect, i.evidence_ms) for i in seen], [('map', Rect(0, 0, 1, 1), 2000)])

    def test_real_presentation_timestamps_survive_seek_and_scaling(self):
        from video_cleanup_scan import ScanOptions, _geometry, _frames
        clip = self.root / 'vfr.mp4'
        self.ffmpeg('-f', 'lavfi', '-i', 'testsrc2=size=100x800:rate=25:duration=3',
                    '-vf', "select='eq(n,0)+eq(n,8)+eq(n,28)+eq(n,39)+eq(n,60)'",
                    '-fps_mode', 'vfr', '-c:v', 'libx264', '-threads', '1', clip)
        frames = list(_frames(clip, ScanOptions(500, 2500), _geometry(clip), engine.Job()))
        self.assertEqual([frame.at_ms for frame in frames], [1120, 1560])
        self.assertEqual([frame.rgb.shape for frame in frames], [(640, 80, 3), (640, 80, 3)])

    def test_geometry_rejects_metadata_rotation_and_nonsquare_pixels(self):
        from video_cleanup_scan import check_cleanup_geometry
        base, wide, rotated = [self.root / f'{part}.mp4' for part in ('base', 'wide', 'rotated')]
        self.ffmpeg('-f', 'lavfi', '-i', 'color=black:size=48x80:d=1', '-c:v', 'libx264', base)
        check_cleanup_geometry(base)
        self.ffmpeg('-i', base, '-vf', 'setsar=2/1', '-c:v', 'libx264', wide)
        self.ffmpeg('-display_rotation:v:0', '90', '-i', base, '-c', 'copy', rotated)
        with self.assertRaisesRegex(ValueError, 'SAR'):
            check_cleanup_geometry(wide)
        with self.assertRaisesRegex(ValueError, 'xoay'):
            check_cleanup_geometry(rotated)


if __name__ == '__main__':
    unittest.main()
