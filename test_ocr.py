"""Offline OCR timeline tests; no downloaded OCR model required."""
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from ocr_subtitles import Cue, Hit, group_hits, read_hit, sampled_frames, srt_text, video_info


class OCRTimeline(unittest.TestCase):
    def test_read_hit(self):
        result = SimpleNamespace(txts=['少爷！', 'watermark', '休克'], scores=[.99, .98, .5])
        self.assertEqual(read_hit(result), Hit('少爷!', .99))
        self.assertIsNone(read_hit(SimpleNamespace(txts=None, scores=None)))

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


if __name__ == '__main__':
    unittest.main()
