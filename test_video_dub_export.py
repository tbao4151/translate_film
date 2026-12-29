import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import video_dub_export as dub


class DubExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'nguồn.srt'
        self.video = self.root / 'nguồn.mp4'
        self.dest = self.root / 'lồng tiếng.mp4'
        self.video.write_bytes(b'source video')
        engine.write_srt(self.source, [engine.Cue(.5, 1.5, 'Xin chào')])
        self.job = engine.Job(lambda _: None)

    def test_subtitles_change_during_dubbing_prevents_publish(self):
        def build(wav, *_args, **_options):
            wav.write_bytes(b'fake wav')
            engine.write_srt(self.source, [engine.Cue(.5, 1.5, 'Đã đổi')])

        with patch.object(dub, '_build_track', side_effect=build), self.assertRaisesRegex(RuntimeError, 'xác nhận lại'):
            dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                           render=lambda path: path.write_bytes(b'fake mp4'))
        self.assertFalse(self.dest.exists())
        self.assertEqual(engine.read_srt(self.source)[0].text, 'Đã đổi')

    def test_dubbing_mux_uses_rendered_staging_path(self):
        def render(path):
            self.assertNotEqual(path, self.dest)
            path.write_bytes(b'base video')

        def build(wav, cues, duration, *_args, **_options):
            self.assertEqual([(c.start, c.end, c.text) for c in cues], [(.25, 1.25, 'Xin chào')])
            self.assertEqual(duration, 1750)
            wav.write_bytes(b'dub')

        def mux(mp4, wav, dest, job):
            self.assertEqual(mp4.read_bytes(), b'base video')
            self.assertEqual(wav.read_bytes(), b'dub')
            self.assertIs(job, self.job)
            dest.write_bytes(b'dubbed mp4')
            return dest

        with patch.object(dub, '_build_track', side_effect=build), patch('video_dub_timeline.mux_dub', side_effect=mux):
            result = dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                                    render=render, kept=((250, 2000, 0),))
        self.assertEqual(result, self.dest)
        self.assertEqual(self.dest.read_bytes(), b'dubbed mp4')
        self.assertFalse(any(p.is_dir() for p in self.root.iterdir()))

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Cần FFmpeg')
    def test_overlong_dub_cannot_start_before_a_video_cut(self):
        import wave
        from test_video_dub_timeline import write_pcm

        engine.write_srt(self.source, [engine.Cue(1, 1.2, 'Sau đoạn cắt')])
        before = self.source.read_bytes()
        speech = write_pcm(self.root / 'speech.wav', 5520)

        def mux(_mp4, wav, result, _job):
            with wave.open(str(wav), 'rb') as track:
                self.assertEqual(track.readframes(12000), bytes(24000))
                self.assertTrue(any(track.readframes(4800)))
            result.write_bytes(b'dubbed')

        with patch('video_dubbing.synthesize', return_value=[speech]), patch('video_dub_timeline.mux_dub', side_effect=mux):
            dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                           render=lambda path: path.write_bytes(b'base'), kept=((0, 500, 0), (1000, 2000, 500)))
        self.assertEqual(self.source.read_bytes(), before)

    def test_source_changes_during_dubbing_prevents_publish(self):
        def build(wav, *_args, **_options):
            wav.write_bytes(b'fake wav')
            self.video.write_bytes(b'changed video')

        def mux(_mp4, _wav, result, _job):
            result.write_bytes(b'dubbed mp4')

        with patch.object(dub, '_build_track', side_effect=build), patch('video_dub_timeline.mux_dub', side_effect=mux):
            with self.assertRaisesRegex(RuntimeError, 'Video nguồn đã đổi'):
                dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                               render=lambda path: path.write_bytes(b'fake mp4'))
        self.assertFalse(self.dest.exists())

    def test_voice_batches_keep_input_order_beyond_worker_limit(self):
        from omnivoice_worker import MAX_CUES

        cues = [engine.Cue(i, i + 1, f'Câu {i}') for i in range(MAX_CUES + 1)]
        batches = []
        paths = []
        def synthesize(config, texts, out, job):
            self.assertLessEqual(len(texts), MAX_CUES)
            batches.extend(texts)
            result = [out / f'{i}.wav' for i in range(len(texts))]
            paths.extend(result)
            return result

        with patch('video_dubbing.synthesize', side_effect=synthesize), patch('video_dub_timeline.assemble_track') as assemble:
            dest = self.root / 'dub.wav'
            dub._build_track(dest, cues, len(cues) * 1000, None, self.job)
        self.assertEqual(batches, [cue.text for cue in cues])
        self.assertEqual(len(set(paths)), len(cues))
        assemble.assert_called_once_with(cues, paths, len(cues) * 1000, dest, self.job,
                                         fit_overlong=True, cut_starts_ms=())

    def test_dub_and_retimed_sidecar_publish_together(self):
        sidecar = self.dest.with_suffix('.srt')
        def render(path):
            path.write_bytes(b'base video')
            engine.write_srt(path.with_suffix('.srt'), [engine.Cue(.25, 1.25, 'Xin chào')])

        def mux(_mp4, _wav, result, _job):
            self.assertFalse(sidecar.exists())
            result.write_bytes(b'dubbed mp4')

        with patch.object(dub, '_build_track'), patch('video_dub_timeline.mux_dub', side_effect=mux):
            dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                           render=render, kept=((250, 2000, 0),), srt_dest=sidecar)
        self.assertEqual(engine.read_srt(sidecar), [engine.Cue(.25, 1.25, 'Xin chào')])
        self.assertEqual(self.dest.read_bytes(), b'dubbed mp4')

    def test_sidecar_collision_during_mux_does_not_publish_video(self):
        sidecar = self.dest.with_suffix('.srt')
        def render(path):
            path.write_bytes(b'base video')
            engine.write_srt(path.with_suffix('.srt'), [engine.Cue(.5, 1.5, 'Xin chào')])

        def mux(_mp4, _wav, result, _job):
            result.write_bytes(b'dubbed mp4')
            sidecar.write_bytes(b'external subtitle')

        with patch.object(dub, '_build_track'), patch('video_dub_timeline.mux_dub', side_effect=mux):
            with self.assertRaises(FileExistsError):
                dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                               render=render, srt_dest=sidecar)
        self.assertFalse(self.dest.exists())
        self.assertEqual(sidecar.read_bytes(), b'external subtitle')

    def test_existing_destination_is_preserved_without_rendering(self):
        self.dest.write_bytes(b'already exists')
        with self.assertRaises(FileExistsError):
            dub.export_dub(self.video, self.source, self.dest, 2000, self.job, config=None,
                           render=lambda _: self.fail('must not render'))
        self.assertEqual(self.dest.read_bytes(), b'already exists')
