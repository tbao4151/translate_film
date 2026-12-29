"""Local timeline speech. Only the external model is replaced in the offline suite."""
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import engine
from test_video_dub_timeline import write_pcm
from video_dub_export import installed_config
from video_edit_project import Media, Project


@contextmanager
def synthetic_speech(frames=9600):
    def worker(config, work, manifest, audio, count, job):
        lines = json.loads(manifest.read_text('utf-8'))
        for i, text in enumerate(lines, 1):
            write_pcm(audio / f'{i:06}.wav', frames, value=4000 if text == 'Xin chào!' else 2000)
    with patch('video_dubbing.validate_config'), patch('video_dubbing._run_worker', worker):
        yield


def render_voices(path, p, rows, frames=9600, job=None):
    from video_edit_voice import generate_voices
    with synthetic_speech(frames):
        return generate_voices(path, rows, p.voices, p.duration_ms, installed_config(), job or engine.Job())


class TimelineVoice(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'bản dựng' / 'timeline.json'
        self.p = p = Project(self.path)
        p.append(p.add_video(Media(self.path.with_suffix('.mp4'), 3000, False)))
        self.key = p.add_caption(100, 950, 'Xin chào!')
        self.second = p.add_caption(1100, 2300, 'Hẹn gặp lại.')
        self.assertTrue(hasattr(p, 'set_voices'), 'Missing independent voice lane')

    def test_voice_regeneration_replaces_only_its_occurrence_and_preserves_mix(self):
        p = self.p
        p.set_voices(render_voices(self.path, p, p.captions))
        self.assertEqual([(v.start_ms, v.end_ms) for v in p.voices], [(100, 500), (1100, 1500)])
        p.update_voice(self.key, 600, 125, True)
        self.assertEqual(p.captions[0].start_ms, 100)
        p.update_caption(self.key, 200, 1000, 'Lời mới')
        before = p.voices
        self.assertEqual(before[0].text, 'Xin chào!')
        p.set_voices(render_voices(self.path, p, p.captions[:1], frames=7200))
        first, second = p.voices
        self.assertEqual((first.id, first.text, first.start_ms, first.end_ms), (self.key, 'Lời mới', 600, 900))
        self.assertEqual((first.audio.gain, first.audio.muted), (125, True))
        self.assertNotEqual(first.path, before[0].path)
        self.assertEqual(second, before[1])
        p.save()
        self.assertEqual(Project(self.path).voices, p.voices)
        p.undo()
        self.assertEqual(p.voices, before)
        self.assertTrue(before[0].path.exists())
        p.remove_caption(self.key)
        self.assertEqual(p.voices, (second,))
        p.undo()
        self.assertEqual(p.voices, before)
        srt = self.path.with_suffix('.srt')
        srt.write_text('1\n0.1 --> 0.9\nXin chào!', 'utf-8')
        p.import_captions(self.path.with_suffix('.mp4'), srt)
        self.assertFalse(p.voices)
        p.undo()
        self.assertEqual(p.voices, before)

    def test_voice_reject_overlap_bad_gain_partial_and_overlong_without_losing_undo(self):
        p = self.p
        p.set_voices(render_voices(self.path, p, p.captions))
        before = p.voices
        for start, gain in ((-1, 100), (701, 100), (200, 201), (2700, 100), (False, 10)):
            with self.assertRaises(ValueError):
                p.update_voice(self.key, start, gain, False)
        with self.assertRaises(ValueError):
            p.set_voices((replace(before[0], text='Bản nháp cũ'),))
        with self.assertRaises(ValueError):
            render_voices(self.path, p, (replace(p.captions[0], partial=True),))
        with self.assertRaises(ValueError):
            render_voices(self.path, p, p.captions[:1], frames=48000)
        self.assertEqual(set(self.path.parent.rglob('*.wav')), {v.path for v in before})
        self.assertEqual(p.voices, before)
        p.undo()
        self.assertFalse(p.voices)

    def test_voice_refuses_untranslated_lines_before_synthesis(self):
        self.p.update_caption(self.second, 1100, 2300, '[CHƯA DỊCH] 你好')
        with self.assertRaisesRegex(ValueError, 'CHƯA DỊCH'):
            render_voices(self.path, self.p, self.p.captions)
        self.assertFalse(list(self.path.parent.rglob('*.wav')))
        self.p.set_voices(render_voices(self.path, self.p, self.p.captions[:1]))
        self.assertEqual([v.id for v in self.p.voices], [self.key])

    def test_voice_manifest_rejects_path_escape_or_duplicate_but_missing_wav_is_repairable(self):
        p = self.p
        p.set_voices(render_voices(self.path, p, p.captions))
        p.save()
        data = json.loads(self.path.read_text('utf-8'))
        self.assertEqual(data['version'], 10)
        row = data['voices'][0]
        self.assertEqual(row['path'], p.voices[0].path.name)
        for rows in ([row, row], [dict(row, path='../other.wav')], [dict(row, id='other')],
                     [dict(row, frames=True)], [dict(row, path='//host/share/audio.wav')]):
            self.path.write_text(json.dumps(dict(data, voices=rows)), 'utf-8')
            with self.assertRaises(ValueError):
                Project(self.path)
        self.path.write_text(json.dumps(data), 'utf-8')
        p.voices[0].path.unlink()
        reopened = Project(self.path)
        self.assertTrue(reopened.voices[0].unavailable)
        reopened.remove_voice(self.key)
        self.assertEqual([v.id for v in reopened.voices], [self.second])
        self.assertEqual(len(reopened.captions), 2)

    def test_voice_batch_over_worker_limit_and_cancellation_publish_atomically(self):
        p = self.p
        p.append(p.add_video(Media(self.path.with_suffix('.mov'), 40000, False)))
        for i in range(63):
            p.add_caption(3000 + 500*i, 3500 + 500*i, str(i))
        job = engine.Job()
        job.progress = lambda percent, label: job.stop.set() if percent > 0 else None
        with self.assertRaises(engine.Cancelled):
            render_voices(self.path, p, p.captions, job=job)
        self.assertFalse(list(self.path.parent.rglob('*.wav')))
        p.set_voices(render_voices(self.path, p, p.captions))
        self.assertEqual(len({v.path for v in p.voices}), 65)
        self.assertEqual(p.voices[-1].end_ms, 34400)
        p.undo()
        self.assertFalse(p.voices)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires FFmpeg')
    def test_voice_fits_without_cutting_pcm_when_slightly_too_long(self):
        voice, = render_voices(self.path, self.p, self.p.captions[:1], frames=24000)
        self.assertLessEqual(voice.end_ms, 950)
        self.assertGreater(voice.end_ms, 700)
        self.assertLess(voice.frames, 20400)
