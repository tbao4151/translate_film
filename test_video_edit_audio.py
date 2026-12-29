"""Check the local PCM stream and playback lifecycle using synthetic audio."""
from array import array
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(shutil.which('ffmpeg'), 'requires FFmpeg')
class PreviewAudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix='vietsub preview audio ')
        cls.addClassCleanup(folder.cleanup)
        cls.source = Path(folder.name) / 'tiếng gốc.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=s=64x48:r=20:d=3', '-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=48000:duration=3',
                        '-af', "volume=0:enable='lt(t,1)'", '-c:v', 'libx264',
                        '-c:a', 'aac', '-aac_coder', 'twoloop', str(cls.source)],
                       check=True, timeout=25)

    def test_pcm_starts_at_the_requested_cut_and_stops_at_the_end(self):
        from video_edit_audio import audio_command

        def pcm(start):
            data = subprocess.check_output(audio_command(self.source, start, 200), timeout=10)
            self.assertEqual(len(data), 38400)  # 200 ms × 48 kHz × 2 channels × 2 bytes
            return array('h', data)

        self.assertLess(max(map(abs, pcm(300))), 10)
        self.assertGreater(max(map(abs, pcm(1300))), 500)

    def test_audio_rejects_nonlocal_paths_and_invalid_ranges(self):
        from video_edit_audio import audio_command

        for path, start, duration in ((Path('clip.mp4'), 0, 100),
                                      (self.source, -1, 100), (self.source, 0, 0)):
            with self.subTest(start=start, duration=duration), self.assertRaises(ValueError):
                audio_command(path, start, duration)

    @unittest.skipUnless(shutil.which('ffplay'), 'requires FFplay')
    def test_local_player_can_be_stopped_and_reused(self):
        from video_edit_audio import PreviewAudio

        with patch.dict(os.environ, {'SDL_AUDIODRIVER': 'dummy'}):
            audio = PreviewAudio()
            self.addCleanup(audio.stop)
            audio.play(self.source, 0, 2700)
            first = audio.player
            self.assertIsNone(first.poll())
            audio.stop()
            self.assertEqual(first.wait(timeout=3), first.returncode)
            self.assertIsNone(audio.player)
            audio.play(self.source, 1300, 400)
            self.assertEqual(audio.player.wait(timeout=5), 0)
