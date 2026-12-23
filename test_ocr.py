"""Offline OCR timeline tests; no downloaded OCR model required."""
from pathlib import Path
import shutil
import contextlib
import io
import importlib.util
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from ocr_subtitles import (Cue, Hit, FastScanner, binary_box, component_boxes, crop_geometry, group_hits, line_candidate,
                           read_hit, same_line, sampled_frames, save_checkpoint, load_checkpoint,
                           scan_frames, srt_text, video_info)


class OCRTimeline(unittest.TestCase):
    def test_full_length_cli_preserves_hour_timestamp(self):
        from unittest.mock import patch
        import ocr_subtitles as o
        duration=3665
        def scan(frames, scanner, hits, cp, identity, fps, actual, stop_file):
            self.assertEqual(actual,duration)
            self.assertEqual(fps,2)
            hits.extend([Hit('开始',.99)]*2+[None]*(duration*fps-4)+[Hit('结束',.99)]*2)
        with tempfile.TemporaryDirectory() as td:
            video=Path(td)/'long.mp4'; video.touch(); output=Path(td)/'long.srt'
            with patch('sys.argv',['ocr_subtitles.py',str(video),'--seconds','0','--fps','2','--output',str(output)]), patch.object(o,'video_info',return_value=(1280,720,duration)), patch.object(o,'sampled_frames',return_value=(x for x in ())), patch.object(o,'scan_frames',side_effect=scan), patch('ocr_runtime.build_ocr',return_value=object()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(o.main(),0)
            self.assertIn('01:01:04,000 --> 01:01:05,000',output.read_text(encoding='utf-8'))
            self.assertFalse(o.checkpoint_path(output).exists())

    def test_read_hit(self):
        result = SimpleNamespace(txts=['少爷！', 'watermark', '休克'], scores=[.99, .98, .5])
        self.assertEqual(read_hit(result), Hit('少爷!', .99))
        self.assertIsNone(read_hit(SimpleNamespace(txts=None, scores=None)))
        self.assertEqual(read_hit(SimpleNamespace(txts='少爷', scores=.99)), Hit('少爷', .99))

    def test_merge_and_bridge(self):
        a, b = Hit('少爷！', .95), Hit('少爷!', .99)
        c = Hit('你好', .99)
        self.assertEqual(group_hits([None, a, None, b, c, c, None], 4, 1.75),
                         [Cue(.25, 1, '少爷!'), Cue(1, 1.5, '你好')])

    def test_do_not_bridge_long_gap_or_different_text(self):
        a, b = Hit('你好', .99), Hit('你好吗', .99)
        self.assertEqual(group_hits([a, a, None, None, a, a, b, b], 4, 2),
                         [Cue(0, .5, '你好'), Cue(1, 1.5, '你好'), Cue(1.5, 2, '你好吗')])

    def test_short_and_duration(self):
        a, b = Hit('你好', .99), Hit('再见', .99)
        self.assertEqual(group_hits([a, b, b], 4, .6), [Cue(.25, .6, '再见')])
        self.assertEqual(group_hits([a], 4, .2, 1), [Cue(0, .2, '你好')])

    def test_srt_unicode(self):
        self.assertEqual(srt_text([Cue(0.25, 1, '休克')]),
                         '1\n00:00:00,250 --> 00:00:01,000\n休克\n\n')


@unittest.skipUnless(importlib.util.find_spec('numpy') is not None, 'NumPy required')
class OCRFast(unittest.TestCase):
    @staticmethod
    def frame(text='ABCDE', background=(80, 120, 160)):
        # Pixel-defined glyphs keep geometry tests independent of platform-specific
        # OpenCV Hershey font rendering, antialiasing, and scalar conversions.
        import numpy as np
        glyphs = {
            'A': ('01110','10001','10001','11111','10001','10001','10001'),
            'B': ('11110','10001','10001','11110','10001','10001','11110'),
            'C': ('01111','10000','10000','10000','10000','10000','01111'),
            'D': ('11110','10001','10001','10001','10001','10001','11110'),
            'E': ('11111','10000','10000','11110','10000','10000','11111'),
            'X': ('10001','10001','01010','00100','01010','10001','10001'),
        }
        bits = np.concatenate([np.array([[c == '1' for c in row + '0'] for row in glyphs[ch]], dtype=bool)
                               for ch in text], axis=1)[:, :-1]
        bits = np.repeat(np.repeat(bits, 5, axis=0), 5, axis=1)
        frame = np.full((100, 1024, 3), background, dtype=np.uint8)
        mask = np.zeros((100, 1024), dtype=bool)
        x = (1024-bits.shape[1])//2
        mask[30:65, x:x+bits.shape[1]] = bits
        ys, xs = np.nonzero(mask)
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                frame[ys+dy, xs+dx] = 0
        frame[mask] = 255
        return frame

    @staticmethod
    def fake_ocr(calls, rec_score=.99):
        def run(frame, **kwargs):
            calls.append(kwargs['use_det'])
            return SimpleNamespace(txts=['少爷'], scores=[.99 if kwargs['use_det'] else rec_score])
        return run

    def test_numpy_morphology_and_components(self):
        import numpy as np
        mask = np.zeros((5, 6), dtype=bool)
        mask[0, 0] = mask[1, 1] = mask[3, 4] = True
        self.assertEqual(sorted(component_boxes(mask)), [(0, 0, 2, 2, 2), (4, 3, 1, 1, 1)])
        isolated = np.zeros((5, 6), dtype=bool)
        isolated[0, 0] = True
        expanded = np.zeros_like(isolated)
        expanded[:2, :2] = True
        self.assertTrue(np.array_equal(binary_box(isolated, 1, 1, True), expanded))
        self.assertTrue(np.array_equal(binary_box(expanded, 1, 1, False), isolated))
        self.assertTrue(binary_box(np.ones_like(mask), 2, 2, False).all())
        self.assertEqual(component_boxes(np.zeros_like(mask)), [])

    def test_ambiguous_or_empty_line_fallback(self):
        import numpy as np
        frame = self.frame('ABCDE')
        double = np.full((100, 1024, 3), (80, 120, 160), dtype=np.uint8)
        double[3:44] = frame[27:68]
        double[54:95] = frame[27:68]
        self.assertIsNone(line_candidate(double))
        self.assertIsNone(line_candidate(np.zeros_like(frame)))
        calls = []
        scanner = FastScanner(self.fake_ocr(calls), 4, .75)
        scanner.scan(double, 0)
        self.assertEqual(calls, [True])

    def test_crop_geometry(self):
        self.assertEqual(crop_geometry(1280, 720, 14, 80, 2), (128, 604, 1024, 100))
        self.assertEqual(crop_geometry(160, 96, 25), (0, 72, 160, 24))
        with self.assertRaises(ValueError):
            crop_geometry(1280, 720, 5)

    def test_short_line_and_change_detection(self):
        a = line_candidate(self.frame('AB'))
        self.assertIsNotNone(a)
        b = line_candidate(self.frame('ABCDE'))
        c = line_candidate(self.frame('ABCDE', (100, 140, 180)))
        d = line_candidate(self.frame('ABXDE'))
        self.assertTrue(same_line(b, c))
        self.assertFalse(same_line(b, d))
        self.assertFalse(same_line(a, b))

    def test_fast_reuse_and_refresh(self):
        calls = []
        scanner = FastScanner(self.fake_ocr(calls), 4, .75, 2, True)
        for i in range(8):
            self.assertEqual(scanner.scan(self.frame(), i), Hit('少爷', .99))
        self.assertEqual(calls, [False])
        scanner.scan(self.frame(), 8)
        scanner.scan(self.frame('ABXDE'), 9)
        self.assertEqual(calls, [False, False, False])
        self.assertEqual(scanner.stats['reused'], 7)

    def test_full_fallback_and_full_profile(self):
        calls = []
        scanner = FastScanner(self.fake_ocr(calls, .8), 4, .75)
        self.assertEqual(scanner.scan(self.frame(), 0), Hit('少爷', .99))
        self.assertEqual(calls, [False, True])
        # Full detector output is not propagated by a heuristic mask on a changed background.
        scanner.scan(self.frame(background=(100, 140, 180)), 1)
        self.assertEqual(calls, [False, True, False, True])
        calls.clear()
        scanner = FastScanner(self.fake_ocr(calls), 4, .75, fast=False)
        for i in range(2):
            scanner.scan(self.frame(), i)
        self.assertEqual(calls, [True, True])

    def test_resume_without_repeating_ocr(self):
        with tempfile.TemporaryDirectory() as d:
            cp = Path(d) / 'checkpoint.json'
            identity = {'video': 'synthetic', 'fps': 4}
            prior = [Hit('少爷', .99)] * 2
            stats = {'calls': 1, 'rec_only': 1, 'full_ocr': 0, 'reused': 1}
            save_checkpoint(cp, identity, prior, stats)
            hits, restored = load_checkpoint(cp, identity, 8)
            self.assertEqual(hits, prior)
            self.assertEqual(restored, stats)
            with self.assertRaises(RuntimeError):
                load_checkpoint(cp, {'video': 'different'}, 8)
            calls = []
            scanner = FastScanner(self.fake_ocr(calls), 4, .75)
            scanner.stats.update(restored)
            with contextlib.redirect_stdout(io.StringIO()):
                scan_frames([self.frame()] * 4, scanner, hits, cp, identity, 4, 1)
            self.assertEqual(len(hits), 4)
            self.assertEqual(len(calls), 1)
            self.assertEqual(scanner.stats['calls'], 2)
            self.assertEqual(load_checkpoint(cp, identity, 8)[0], hits)

    def test_checkpoint_on_interrupt(self):
        with tempfile.TemporaryDirectory() as d:
            cp = Path(d) / 'checkpoint.json'
            calls = []
            scanner = FastScanner(self.fake_ocr(calls), 4, .75)
            def interrupted():
                yield self.frame()
                yield self.frame()
                raise KeyboardInterrupt()
            hits = []
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                scan_frames(interrupted(), scanner, hits, cp, {'video': 'test'}, 4, 2)
            restored, _ = load_checkpoint(cp, {'video': 'test'}, 8)
            self.assertEqual(restored, [Hit('少爷', .99)] * 2)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class OCRFFmpeg(unittest.TestCase):
    def test_sample_bottom_crop(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'sample.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                            '-i', 'color=blue:s=160x96:r=12:d=2', '-vf',
                            'drawbox=x=0:y=72:w=iw:h=24:color=white:t=fill',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(path)], check=True)
            w, h, dur = video_info(path)
            frames = list(sampled_frames(path, w, h, dur, 4, 25))
            self.assertEqual(len(frames), 8)
            self.assertEqual(frames[0].shape, (24, 160, 3))
            self.assertGreater(float(np.mean(frames[0])), 230)

    def test_narrow_scaled_crop(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'sample.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            'color=black:s=640x360:r=12:d=1', '-vf',
                            'drawbox=x=64:y=302:w=512:h=50:color=white:t=fill',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(path)], check=True)
            w, h, dur = video_info(path)
            frames = list(sampled_frames(path, w, h, dur, 4, 14, 80, 2, 320))
            self.assertEqual(len(frames), 4)
            self.assertEqual(frames[0].shape, (32, 320, 3))
            self.assertGreater(float(np.mean(frames[0])), 230)


if __name__ == '__main__':
    unittest.main()
