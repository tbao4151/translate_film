import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import wave

import engine
import video_dub_timeline as dub
from video_cleanup_plan import kept_ranges


def write_pcm(path, frames, *, rate=24000, value=1000):
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(struct.pack('<h', value) * frames)
    return path


class DubTimeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = engine.Job()

    def test_fully_cut_cue_is_skipped_and_endpoints_at_cut_are_kept(self):
        cues = [engine.Cue(.25, 1, 'Trước'), engine.Cue(1, 2, 'Bỏ'), engine.Cue(2, 2.5, 'Sau')]
        self.assertEqual(dub.prepare_dub(cues, kept_ranges(3000, [(1000, 2000)])),
                         [engine.Cue(.25, 1, 'Trước'), engine.Cue(1, 1.5, 'Sau')])

    def test_accepts_rounding_difference_in_frame_snapped_offsets(self):
        kept = ((42, 209, 0), (417, 626, 167), (834, 1043, 375))
        self.assertEqual(dub.prepare_dub([engine.Cue(.900, 1.000, 'Sau')], kept),
                         [engine.Cue(.441, .541, 'Sau')])
        with self.assertRaisesRegex(ValueError, 'Khoảng giữ'):
            dub.prepare_dub([], ((42, 209, 0), (417, 626, 177)))

    def test_cues_touching_cuts_and_overlap(self):
        kept = kept_ranges(3000, [(1000, 2000)])
        with self.assertRaisesRegex(ValueError, 'câu 2'):
            dub.prepare_dub([engine.Cue(.1, .2, 'Giữ'), engine.Cue(.9, 1.1, 'Cắt một phần')], kept)
        with self.assertRaisesRegex(ValueError, 'câu 1 và 3'):
            dub.prepare_dub([engine.Cue(.2, .6, 'Một'), engine.Cue(1.3, 1.4, 'Bỏ'),
                             engine.Cue(.3, .5, 'Ba')], kept)

    def test_assembled_wav_places_audio_after_cut_and_pads_to_duration(self):
        cues = dub.prepare_dub([engine.Cue(.1, .3, 'Một'), engine.Cue(.55, .9, 'Bỏ'),
                                engine.Cue(1.1, 1.35, 'Hai')], kept_ranges(1700, [(500, 1000)]))
        paths = [write_pcm(self.root / 'a.wav', 1200, value=1234),
                 write_pcm(self.root / 'b.wav', 2400, value=-2000)]
        dest = self.root / 'out.wav'
        self.assertEqual(dub.assemble_track(cues, paths, 1200, dest, self.job), dest)
        with wave.open(str(dest), 'rb') as wav:
            self.assertEqual(wav.getparams()[:4], (1, 2, 24000, 28800))
            samples = tuple(value for (value,) in struct.iter_unpack('<h', wav.readframes(28800)))
        self.assertEqual(samples, (0,) * 2400 + (1234,) * 1200 + (0,) * 10800
                         + (-2000,) * 2400 + (0,) * 12000)

    def test_overlong_dub_is_not_truncated(self):
        audio = write_pcm(self.root / 'cue.wav', 2401)
        dest = self.root / 'out.wav'
        with self.assertRaisesRegex(ValueError, 'câu 1'):
            dub.assemble_track([engine.Cue(0, .1, 'Một')], [audio], 1000, dest, self.job)
        self.assertFalse(dest.exists())
        self.assertEqual(list(self.root.iterdir()), [audio])

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Cần FFmpeg')
    def test_fit_overlong_speech_inside_its_slot_with_no_overlap(self):
        audio = self.root / 'cue.wav'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=f=440:r=24000:d=1.830',
                        '-c:a','pcm_s16le',str(audio)], check=True, timeout=15)
        end_cue = write_pcm(self.root / 'next.wav', 2400, value=2000)
        dest = self.root / 'out.wav'
        dub.assemble_track([engine.Cue(.2,1.5,'Một'),engine.Cue(1.5,1.8,'Hai')],
                           [audio,end_cue], 2000, dest, self.job, fit_overlong=True)
        with wave.open(str(dest), 'rb') as wav:
            pcm = [v for (v,) in struct.iter_unpack('<h',wav.readframes(wav.getnframes()))]
        self.assertEqual(len(pcm),48000)
        self.assertFalse(any(pcm[:4800]))
        self.assertGreater(max(pcm[30000:34500]),1000)
        self.assertTrue(425 < sum(a<0<=b for a,b in zip(pcm[6000:29999],pcm[6001:30000])) < 455)
        self.assertEqual(pcm[36000:38400],[2000]*2400)
        with self.assertRaisesRegex(ValueError, 'dài hơn mốc'):
            dub.assemble_track([engine.Cue(0,.25,'Một')],[audio], 1000, self.root/'rejected.wav',
                               self.job, fit_overlong=True)
        self.assertFalse((self.root/'rejected.wav').exists())

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Cần FFmpeg')
    def test_point_940_speech_fits_point_560_cue_with_early_start(self):
        audio = self.root / 'speech.wav'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=f=440:r=24000:d=0.940',
                        '-c:a','pcm_s16le',str(audio)], check=True, timeout=15)
        next_audio = write_pcm(self.root / 'next.wav', 2400, value=2000)
        dest = self.root / 'out.wav'
        dub.assemble_track([engine.Cue(1,1.56,'Một'),engine.Cue(1.56,2,'Hai')],
                           [audio,next_audio], 2400, dest, self.job, fit_overlong=True)
        with wave.open(str(dest), 'rb') as wav:
            pcm = [v for (v,) in struct.iter_unpack('<h',wav.readframes(wav.getnframes()))]
        self.assertEqual(len(pcm), 57600)
        self.assertFalse(any(pcm[:21600]))  # At most 100 ms early.
        self.assertTrue(any(pcm[21600:24000]))
        self.assertEqual(pcm[37440:39840], [2000]*2400)
        self.assertFalse(any(pcm[39840:]))

    def test_early_start_without_tempo_keeps_previous_cue_untouched(self):
        paths = [write_pcm(self.root / 'first.wav', 2400),
                 write_pcm(self.root / 'second.wav', 5520, value=2000)]
        dest = self.root / 'out.wav'
        dub.assemble_track([engine.Cue(.2,.45,'Một'),engine.Cue(.5,.7,'Hai')],
                           paths, 1000, dest, self.job, fit_overlong=True)
        with wave.open(str(dest), 'rb') as wav:
            pcm = [v for (v,) in struct.iter_unpack('<h',wav.readframes(wav.getnframes()))]
        self.assertEqual(pcm, [0]*4800 + [1000]*2400 + [0]*4080 + [2000]*5520 + [0]*7200)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Cần FFmpeg')
    def test_early_start_does_not_use_an_adjacent_subtitle_slot(self):
        paths = [write_pcm(self.root / 'first.wav', 2400),
                 write_pcm(self.root / 'second.wav', 22560)]
        dest = self.root / 'out.wav'
        with self.assertRaisesRegex(ValueError, 'câu 2'):
            dub.assemble_track([engine.Cue(.2,1,'Một'),engine.Cue(1,1.56,'Hai')],
                               paths, 2000, dest, self.job, fit_overlong=True)
        self.assertFalse(dest.exists())

    def test_incomplete_cue_set_leaves_no_wav(self):
        dest = self.root / 'out.wav'
        with self.assertRaises(ValueError):
            dub.assemble_track([engine.Cue(0, 1, 'Một')], [], 1000, dest, self.job)
        self.assertFalse(dest.exists())

    def test_malformed_dub_leaves_no_wav(self):
        for rate, frames, truncated in [(16000, 100, False), (24000, 0, False), (24000, 100, True)]:
            with self.subTest(rate=rate, frames=frames, truncated=truncated):
                audio = write_pcm(self.root / 'cue.wav', frames, rate=rate)
                if truncated:
                    audio.write_bytes(audio.read_bytes()[:-2])
                dest = self.root / 'out.wav'
                with self.assertRaisesRegex(ValueError, 'câu 1'):
                    dub.assemble_track([engine.Cue(0, 1, 'Một')], [audio], 1000, dest, self.job)
                self.assertFalse(dest.exists())
                self.assertEqual(list(self.root.iterdir()), [audio])

    def test_assembly_does_not_overwrite_existing_wav(self):
        audio = write_pcm(self.root / 'cue.wav', 100)
        dest = self.root / 'out.wav'
        dest.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            dub.assemble_track([engine.Cue(0, 1, 'Một')], [audio], 1000, dest, self.job)
        self.assertEqual(dest.read_bytes(), b'existing')

    def test_cancelled_assembly_leaves_no_wav(self):
        audio = write_pcm(self.root / 'cue.wav', 100)
        dest = self.root / 'out.wav'
        self.job.stop.set()
        with self.assertRaises(engine.Cancelled):
            dub.assemble_track([engine.Cue(0, 1, 'Một')], [audio], 1000, dest, self.job)
        self.assertFalse(dest.exists())
        self.assertEqual(list(self.root.iterdir()), [audio])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Cần FFmpeg và FFprobe')
class DubMux(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = engine.Job()
        self.source = self.root / 'nguồn.mp4'
        self.output = self.root / 'có tiếng Việt.mp4'

    @staticmethod
    def ffmpeg(*args):
        return subprocess.check_output(['ffmpeg', '-v', 'error', '-nostdin', *map(str, args)],
                                       creationflags=engine.NO_WINDOW, timeout=20)

    @staticmethod
    def probe(path):
        return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of',
                                                   'json', str(path)], creationflags=engine.NO_WINDOW, timeout=20))['streams']

    def make_source(self, *, tracks):
        self.ffmpeg('-f', 'lavfi', '-i', 'color=blue:s=96x64:r=25:d=2',
                    *tracks, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', self.source)

    def test_mux_defaults_to_vietnamese_and_keeps_original_tracks(self):
        self.make_source(tracks=['-f', 'lavfi', '-i', 'sine=f=310:d=2',
                                 '-f', 'lavfi', '-i', 'sine=f=730:d=2',
                                 '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:a', 'aac',
                                 '-ac:a:1', '2', '-disposition:a:0', '0', '-disposition:a:1', 'default',
                                 '-metadata:s:a:0', 'language=zho', '-metadata:s:a:0', 'handler_name=Mandarin',
                                 '-metadata:s:a:1', 'language=eng', '-metadata:s:a:1', 'handler_name=English'])
        before = self.source.read_bytes()
        dub_wav = self.root / 'dub.wav'
        self.ffmpeg('-f', 'lavfi', '-i', 'sine=f=1100:r=24000:d=1.5', '-c:a', 'pcm_s16le', dub_wav)
        self.assertEqual(dub.mux_dub(self.source, dub_wav, self.output, self.job), self.output)
        self.assertEqual(self.source.read_bytes(), before)
        v, first, second, vietnamese = self.probe(self.output)
        self.assertEqual((v['codec_name'], v['nb_frames'], float(v['duration'])), ('h264', '50', 2))
        self.assertEqual([(s['tags']['language'], s['tags']['handler_name']) for s in (first, second, vietnamese)],
                         [('zho', 'Mandarin'), ('eng', 'English'), ('vie', 'Lồng tiếng Việt')])
        raw = self.ffmpeg('-i', self.output, '-vn', '-f', 's16le', '-')
        vietnamese_pcm = self.ffmpeg('-i', self.output, '-map', '0:a:2', '-f', 's16le', '-')
        self.assertEqual(len(raw), len(vietnamese_pcm), 'Automatic playback selected the wrong track')
        self.assertTrue(raw == vietnamese_pcm, 'Automatic playback did not decode the Vietnamese track')
        self.assertGreater(max(abs(n) for (n,) in struct.iter_unpack('<h', raw)), 100)
        self.assertEqual([s['disposition']['default'] for s in (first, second, vietnamese)], [0, 0, 1])
        self.assertEqual((vietnamese['codec_name'], vietnamese['channels']), ('aac', 1))
        self.assertAlmostEqual(float(vietnamese['duration']), 1.5, delta=.02)
        for i in ('0:a:0', '0:a:1'):
            args = ('-map', i, '-f', 's16le', '-')
            self.assertEqual(self.ffmpeg('-i', self.source, *args), self.ffmpeg('-i', self.output, *args))

    def test_mux_silent_source(self):
        self.make_source(tracks=['-an'])
        # A slightly longer dubbing track must not be shortened to the last video frame.
        wav = write_pcm(self.root / 'dub.wav', 52800)
        dub.mux_dub(self.source, wav, self.output, self.job)
        video, vietnamese = self.probe(self.output)
        self.assertEqual((video['nb_frames'], float(video['duration'])), ('50', 2))
        self.assertEqual((vietnamese['codec_type'], vietnamese['tags']['language']), ('audio', 'vie'))
        self.assertAlmostEqual(float(vietnamese['duration']), 2.2, delta=.02)
        raw = self.ffmpeg('-i', self.output, '-map', '0:a:0', '-f', 's16le', '-')
        late = raw[49200 * 2:51000 * 2]
        self.assertTrue(late)
        self.assertGreater(max(abs(n) for (n,) in struct.iter_unpack('<h', late)), 100)

    def test_mux_completes_for_speech_after_silence(self):
        self.make_source(tracks=['-an'])
        # Short excerpt of speech generated locally from a self-written sentence.
        # The default FFmpeg 9.1 AAC coder stalls on this PCM at 96 kb/s.
        wav = Path(__file__).with_name('test_fixtures') / 'dub-aac-24khz.wav'
        watchdog = threading.Timer(10, self.job.stop.set)
        watchdog.start()
        try:
            dub.mux_dub(self.source, wav, self.output, self.job)
        except engine.Cancelled:
            self.fail('Muxing a short speech fixture did not finish within 10 seconds')
        finally:
            watchdog.cancel()
            watchdog.join()
        _, vietnamese = self.probe(self.output)
        self.assertEqual((vietnamese['codec_name'], vietnamese['tags']['language']), ('aac', 'vie'))
        self.assertAlmostEqual(float(vietnamese['duration']), .512, delta=.02)
        raw = self.ffmpeg('-i', self.output, '-map', '0:a:0', '-f', 's16le', '-')
        self.assertGreater(max(abs(n) for (n,) in struct.iter_unpack('<h', raw)), 100)

    def test_mux_does_not_overwrite_existing_mp4(self):
        self.make_source(tracks=['-an'])
        wav = write_pcm(self.root / 'dub.wav', 48000)
        self.output.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            dub.mux_dub(self.source, wav, self.output, self.job)
        self.assertEqual(self.output.read_bytes(), b'existing')

    def test_truncated_wav_is_not_published_as_complete_dub(self):
        self.make_source(tracks=['-an'])
        wav = write_pcm(self.root / 'dub.wav', 48000)
        wav.write_bytes(wav.read_bytes()[:-48000])
        with self.assertRaisesRegex(ValueError, 'WAV lồng tiếng'):
            dub.mux_dub(self.source, wav, self.output, self.job)
        self.assertCountEqual(self.root.iterdir(), [self.source, wav])

    def test_invalid_source_leaves_no_partial_mp4(self):
        self.source.write_bytes(b'invalid')
        wav = write_pcm(self.root / 'dub.wav', 48000)
        with self.assertRaises((RuntimeError, ValueError)):
            dub.mux_dub(self.source, wav, self.output, self.job)
        self.assertCountEqual(self.root.iterdir(), [self.source, wav])


if __name__ == '__main__':
    unittest.main()
