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

    def test_mix_schedules_layers_gain_mute_and_seek_in_pcm(self):
        import video_edit_audio as audio
        from video_edit_project import Media, Project
        self.assertTrue(hasattr(audio, 'mix_command'), 'Missing timeline audio stream')
        other = self.source.with_name('880.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=64x48:d=1',
                        '-f', 'lavfi', '-i', 'sine=frequency=880:duration=1',
                        '-c:v', 'libx264', '-c:a', 'aac', '-aac_coder', 'twoloop', str(other)],
                       check=True, timeout=15)
        p = Project(other.with_suffix('.json'))
        base = p.append(p.add_video(Media(self.source, 3000, True)))
        p.trim(base, 800, 2000)
        layer = p.add_track(p.add_video(Media(other, 1000, True)), 400)
        p.trim(layer, 0, 400)
        p.add_track(p.add_video(Media(other.with_suffix('.png'), 1200, False, True)))
        p.add_track(p.add_video(Media(other.with_suffix('.mkv'), 1200, False)))

        def levels(start):
            import math
            data = subprocess.check_output(audio.mix_command(p.media, p.clips, p.mixer, start), timeout=10)
            self.assertEqual(len(data), (1200 - start) * 192)
            samples = array('h', data)[:9600:2]
            def amplitude(hz):
                step = math.tau * hz / 48000
                return math.hypot(*(sum(x * f(i * step) for i, x in enumerate(samples))
                                    for f in (math.sin, math.cos))) / 2400
            return amplitude(440), amplitude(880)

        self.assertLess(max(levels(0)), 15)
        low, absent = levels(270)
        self.assertGreater(low, 2200)
        self.assertLess(absent, 25)
        both = levels(500)
        self.assertAlmostEqual(low, both[0], delta=120)
        self.assertGreater(both[1], 2200)
        self.assertLess(levels(900)[1], 25)
        p.set_audio(layer, 50, False, 50, False)
        self.assertAlmostEqual(levels(500)[1], both[1] / 4, delta=65)
        p.set_audio(layer, 50, False, 50, True)
        self.assertLess(levels(500)[1], 25)
        p.set_audio(base, 100, True, 100, False)
        self.assertLess(max(levels(500)), 10)
        # Decode a continuous stream too: measuring only fresh seeks misses broken delays.
        p.undo()
        p.undo()
        p.undo()
        data = subprocess.check_output(audio.mix_command(p.media, p.clips, p.mixer, 0), timeout=10)
        pcm = array('h', data)[::2]
        peaks = [max(map(abs, pcm[i*48:(i+100)*48])) for i in (0, 270, 500, 900)]
        self.assertLess(peaks[0], 15)
        self.assertGreater(peaks[2], max(peaks[1], peaks[3]) * 1.4)

    @unittest.skipUnless(shutil.which('ffplay'), 'requires FFplay')
    def test_many_ramps_play_without_exceeding_windows_command_limit(self):
        from video_edit_project import Media, Project
        from video_edit_audio import PreviewAudio
        p = Project(self.source.with_suffix('.json'))
        media = p.add_video(Media(self.source, 3000, True))
        for _ in range(18):
            p.set_speed(p.append(media), 50, 150)
        with patch.dict(os.environ, {'SDL_AUDIODRIVER': 'dummy'}):
            player = PreviewAudio()
            self.addCleanup(player.stop)
            try:
                player.play_mix(p.media, p.clips, p.mixer, 0)
            except OSError as exc:
                self.fail(f'Cannot start the mixed preview: {exc}')
            self.assertLess(len(subprocess.list2cmdline(player.decoder.args)), 32767)
            self.assertIsNone(player.poll_error())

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
