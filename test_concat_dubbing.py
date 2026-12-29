"""Optional native Concat smoke test (set VIETSUB_TEST_CONCAT to the executable)."""
from contextlib import contextmanager, nullcontext
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
import wave

import editor_handoff
import engine


def write_voice_fixture(directory):
    directory.mkdir()
    audio = directory / '000001.wav'
    with wave.open(str(audio), 'wb') as output:
        output.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        output.writeframes(struct.pack('<12000h', *([6000] * 120 + [-6000] * 120) * 50))
    return [audio]


class ConcatDubbingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / 'concat-edit' / 'Vietsub'
        self.project.mkdir(parents=True)
        (self.project / 'concat.json').write_text('{}')
        self.srt = self.root / 'edited.vi.srt'
        self.srt.write_text('1\n00:00:00,500 --> 00:00:01,200\nCâu thử\n', encoding='utf-8')
        self.job = engine.Job()

    def test_native_project_failure_before_save_does_not_leave_media(self):
        target = self.project

        class Server:
            def call(self, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': 4.0, 'clips': [
                        {'kind': 'text', 'text': 'Câu thử', 'start': .5, 'end': 1.2}]}, 'media': []}
                if action == 'track_add':
                    return {'createdId': 't1'}
                if action == 'media_import':
                    self.asset = Path(kwargs['file'])
                    return {'createdId': 'm1'}
                if action == 'clip_add':
                    raise editor_handoff.EditorHandoffError('Rejected clip')
                if action != 'project_close' or kwargs['save']:
                    raise AssertionError(action)

        @contextmanager
        def server(*args):
            yield Server()

        with patch('editor_handoff._concat_server', server), patch('video_dubbing.synthesize',
                side_effect=lambda config, texts, directory, job: write_voice_fixture(directory)):
            insert = getattr(editor_handoff, 'add_concat_dubbing', lambda *args: None)
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'Rejected clip'):
                insert(self.root / 'concat.exe', target, self.srt, (0,), None, self.job)
        self.assertEqual(list(target.rglob('*.wav')), [])
        self.assertEqual((target / 'concat.json').read_text(), '{}')

    def test_full_dub_saves_clips_past_the_first_worker_batch(self):
        from omnivoice_worker import MAX_CUES

        cues = [engine.Cue(i + .2, i + .8, f'Câu {i+1}') for i in range(MAX_CUES + 1)]
        engine.write_srt(self.srt, cues)
        placed = []
        saved = []

        class Server:
            def call(self, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': len(cues), 'clips': [
                        {'kind': 'text', 'text': c.text, 'start': c.start, 'end': c.end} for c in cues]}}
                if action in ('track_add', 'media_import'):
                    return {'createdId': {'track_add': 't1', 'media_import': 'm1'}[action]}
                if action == 'clip_add':
                    placed.append(kwargs['start'])
                    return {'createdId': 'c1'}
                if action == 'project_save':
                    saved.append(tuple(placed))
                    return {}
                raise AssertionError(action)

        def synthesize(config, texts, directory, job):
            self.assertLessEqual(len(texts), MAX_CUES)
            return write_voice_fixture(directory) * len(texts)

        with patch('editor_handoff._concat_server', lambda *args: nullcontext(Server())), \
             patch('video_dubbing.synthesize', side_effect=synthesize):
            count = editor_handoff.add_concat_dubbing(self.root / 'concat.exe', self.project,
                                                       self.srt, range(len(cues)), None, self.job)
        self.assertEqual(count, MAX_CUES + 1)
        self.assertEqual(saved, [tuple(c.start for c in cues)])
        self.assertEqual(len(list(self.project.rglob('*.wav'))), 2)

    def test_late_batch_failure_does_not_publish_partial_dubbing(self):
        from omnivoice_worker import MAX_CUES

        cues = [engine.Cue(i + .2, i + .8, f'Câu {i+1}') for i in range(MAX_CUES + 1)]
        engine.write_srt(self.srt, cues)

        class Server:
            def call(self, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': len(cues), 'clips': [
                        {'kind': 'text', 'text': c.text, 'start': c.start, 'end': c.end} for c in cues]}}
                raise AssertionError(f'Unexpected timeline mutation: {action}')

        def synthesize(config, texts, directory, job):
            if len(texts) == 1:
                raise RuntimeError('Voice batch failed')
            return write_voice_fixture(directory) * len(texts)

        with patch('editor_handoff._concat_server', lambda *args: nullcontext(Server())), \
             patch('video_dubbing.synthesize', side_effect=synthesize):
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'Voice batch failed'):
                editor_handoff.add_concat_dubbing(self.root / 'concat.exe', self.project,
                                                  self.srt, range(len(cues)), None, self.job)
        self.assertEqual(list(self.project.rglob('*.wav')), [])
        self.assertEqual((self.project / 'concat.json').read_text(), '{}')

    @unittest.skipUnless(os.environ.get('VIETSUB_TEST_CONCAT') and shutil.which('ffmpeg'),
                         'Set VIETSUB_TEST_CONCAT and install FFmpeg to run the native editor smoke test')
    def test_same_text_and_start_use_distinct_caption_ends(self):
        executable = Path(os.environ['VIETSUB_TEST_CONCAT']).resolve(strict=True)
        video = self.root / 'source.mp4'
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=160x90:r=24:d=3',
                      '-c:v', 'libx264', video], quiet=True)
        cues = [engine.Cue(.5, .75, 'Cùng lời'), engine.Cue(.5, 1.5, 'Cùng lời')]
        engine.write_srt(self.srt, cues)
        revision = self.root / 'revision'; revision.mkdir()
        project = editor_handoff.prepare_concat_project(executable, video, self.srt, revision, self.job)
        with patch('video_dubbing.synthesize', side_effect=lambda config, texts, directory, job:
                   write_voice_fixture(directory) * len(texts)) as synthesize:
            self.assertEqual(editor_handoff.add_concat_dubbing(executable, project, self.srt,
                                                               (0, 1), None, self.job), 2)
            engine.write_srt(self.srt, [cues[0], cues[0]])
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'không khớp'):
                editor_handoff.add_concat_dubbing(executable, project, self.srt, (0, 1), None, self.job)
            self.assertEqual(synthesize.call_count, 1)
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            clips = api.call('project_open', path=str(project))['timeline']['clips']
        self.assertEqual([clip['start'] for clip in clips if clip['kind'] == 'audio'], [.5, .5])

    def test_cancel_before_save_dispatch_removes_unpublished_wav(self):
        from video_dub_export import subtitle_digest

        checked = 0

        def check_digest(path):
            nonlocal checked
            checked += 1
            if checked == 3:  # The final digest check directly before the save RPC.
                self.job.stop.set()
            return subtitle_digest(path)

        class Server:
            def call(server, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': 4.0, 'clips': [
                        {'kind': 'text', 'text': 'Câu thử', 'start': .5, 'end': 1.2}]}}
                if action in ('track_add', 'media_import', 'clip_add'):
                    return {'createdId': action}
                if action == 'project_save':
                    self.job.check()  # The transport checks cancellation before dispatch.
                raise AssertionError(action)

        with patch('editor_handoff._concat_server', lambda *args: nullcontext(Server())), \
             patch('video_dub_export.subtitle_digest', side_effect=check_digest), \
             patch('video_dubbing.synthesize', side_effect=lambda config, texts, directory, job:
                   write_voice_fixture(directory)):
            try:
                editor_handoff.add_concat_dubbing(self.root/'concat.exe', self.project,
                                                  self.srt, (0,), None, self.job)
            except (engine.Cancelled, editor_handoff.EditorHandoffError) as exc:
                self.assertEqual(list(self.project.rglob('*.wav')), [])
                self.assertIsInstance(exc, engine.Cancelled)
            else:
                self.fail('The operation should be cancelled')

    def test_cancel_after_save_dispatch_keeps_potentially_published_wav(self):
        class Server:
            def call(server, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': 4.0, 'clips': [
                        {'kind': 'text', 'text': 'Câu thử', 'start': .5, 'end': 1.2}]}}
                if action in ('track_add', 'media_import', 'clip_add'):
                    return {'createdId': action}
                if action == 'project_save':
                    kwargs['on_dispatch']()
                    self.job.stop.set()
                    self.job.check()
                raise AssertionError(action)

        with patch('editor_handoff._concat_server', lambda *args: nullcontext(Server())), \
             patch('video_dubbing.synthesize', side_effect=lambda config, texts, directory, job:
                   write_voice_fixture(directory)):
            with self.assertRaisesRegex(editor_handoff.EditorHandoffError, 'Chưa xác nhận'):
                editor_handoff.add_concat_dubbing(self.root/'concat.exe', self.project,
                                                  self.srt, (0,), None, self.job)
        self.assertEqual(len(list(self.project.rglob('*.wav'))), 1)

    def test_no_close_rpc_can_turn_confirmed_save_into_failed_insertion(self):
        saved = []

        class Server:
            def call(self, action, /, **kwargs):
                if action == 'project_open':
                    return {'timeline': {'duration': 4.0, 'clips': [
                        {'kind': 'text', 'text': 'Câu thử', 'start': .5, 'end': 1.2}]}}
                if action in ('track_add', 'media_import', 'clip_add'):
                    return {'createdId': {'track_add': 't1', 'media_import': 'm1', 'clip_add': 'c1'}[action]}
                if action == 'project_save':
                    saved.append(True)
                    return {}
                raise editor_handoff.EditorHandoffError('Post-save connection lost')

        @contextmanager
        def server(*args):
            yield Server()

        with patch('editor_handoff._concat_server', server), patch('video_dubbing.synthesize',
                side_effect=lambda config, texts, directory, job: write_voice_fixture(directory)):
            count = editor_handoff.add_concat_dubbing(self.root / 'concat.exe', self.project,
                                                       self.srt, (0,), None, self.job)
        self.assertEqual((count, saved), (1, [True]))
        self.assertEqual(len(list(self.project.rglob('*.wav'))), 1)

    @unittest.skipUnless(os.environ.get('VIETSUB_TEST_CONCAT') and shutil.which('ffmpeg'),
                         'Set VIETSUB_TEST_CONCAT and install FFmpeg to run the native editor smoke test')
    def test_long_srt_keeps_one_lane_per_overlap_group_across_requests(self):
        executable = Path(os.environ['VIETSUB_TEST_CONCAT']).resolve(strict=True)
        video = self.root / 'source.mp4'
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=160x90:r=10:d=2',
                      '-c:v', 'libx264', video], quiet=True)
        # Exceed 4 MiB of JSON on the principal lane; UTF-8 matters in the size budget.
        text = 'Tiếng Việt có dấu ' * 2200
        cues = [engine.Cue(i, i + .8, f'{i} {text}\nhàng hai') for i in range(100)]
        cues.append(engine.Cue(.2, .4, 'Câu chồng mốc'))
        self.srt.write_text('\n\n'.join(f'{i}\n{engine.timestamp(c.start)} --> {engine.timestamp(c.end)}\n{c.text}'
                                        for i, c in enumerate(cues, 1)), encoding='utf-8')
        revision = self.root / 'revision'; revision.mkdir()
        project = editor_handoff.prepare_concat_project(executable, video, self.srt, revision, self.job)
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            clips = api.call('project_open', path=str(project))['timeline']['clips']
        titles = [clip for clip in clips if clip['kind'] == 'text']
        overlap, = [clip for clip in titles if clip['text'] == 'Câu chồng mốc']
        main = sorted((clip for clip in titles if clip is not overlap), key=lambda clip: clip['start'])
        self.assertEqual(len(main), 100)
        self.assertEqual(len({clip['track'] for clip in main}), 1)
        self.assertNotEqual(overlap['track'], main[0]['track'])
        self.assertEqual([(clip['start'], clip['end']) for clip in main], [(c.start, c.end) for c in cues[:-1]])
        self.assertEqual((overlap['start'], overlap['end']), (.2, .4))
        self.assertEqual(main[-1]['text'], f'99 {text.rstrip()}\nhàng hai')

    @unittest.skipUnless(os.environ.get('VIETSUB_TEST_CONCAT') and shutil.which('ffmpeg'),
                         'Set VIETSUB_TEST_CONCAT and install FFmpeg to run the native editor smoke test')
    def test_caption_background_hugs_each_line_in_preview_and_export(self):
        executable = Path(os.environ['VIETSUB_TEST_CONCAT']).resolve(strict=True)
        revision = self.root / 'revision'; revision.mkdir()
        video = self.root / 'source.mp4'
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=white:s=640x360:r=24:d=2',
                      '-c:v', 'libx264', video], quiet=True)
        self.srt.write_text('1\n00:00:00,500 --> 00:00:01,500\nCâu dài hơn để kiểm tra nền\nNgắn\n', encoding='utf-8')
        project = editor_handoff.prepare_concat_project(executable, video, self.srt, revision, self.job)
        args = {'path': str(project)}
        preview = project.parent / 'caption.png'
        output = project.parent / 'caption.mp4'
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            api.call('project_open', **args)
            api.call('preview_frame', **args, time=1, width=640, height=360, output=str(preview))
            export = api.call('export_start', **args, output=str(output), codec='h264')
            result = api.call('export_wait', job=export['job'], timeoutSeconds=60)
            self.assertEqual(result['state'], 'done', result)

        def frame(path, timestamp=0):
            data = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', str(timestamp), '-i', str(path),
                                            '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'])
            self.assertEqual(len(data), 640 * 360)
            return [data[y:y+640] for y in range(0, len(data), 640)]

        for path, timestamp in ((preview, 0), (output, 1)):
            with self.subTest(path=path.name):
                rows = frame(path, timestamp)
                spans = [[x for x, v in enumerate(row) if v < 185] for row in rows]
                widths = [xs[-1] - xs[0] + 1 if xs else 0 for xs in spans]
                occupied = [i for i, width in enumerate(widths) if width > 20]
                self.assertTrue(occupied, 'No translucent dark plate on the white video')
                self.assertLess(max(widths), 460, 'Plate must not cover the frame')
                self.assertGreater(max(widths[:occupied[0]+10]), 2 * max(widths[occupied[-1]-7:]),
                                   'Each line needs its own width, not a single block')
                for y in occupied:
                    self.assertGreater(min(rows[y][:120] + rows[y][-120:]), 225)
                self.assertGreater(sum(60 < v < 155 for row in rows for v in row), 500,
                                   'Backing plate must be dark but not opaque')
        self.assertGreater(min(map(min, frame(output, .25))), 225)
        self.assertGreater(min(map(min, frame(output, 1.75))), 225)

    @unittest.skipUnless(os.environ.get('VIETSUB_TEST_CONCAT') and shutil.which('ffmpeg'),
                         'Set VIETSUB_TEST_CONCAT and install FFmpeg to run the native editor smoke test')
    def test_native_export_has_voice_after_the_first_64_cues(self):
        from omnivoice_worker import MAX_CUES

        executable = Path(os.environ['VIETSUB_TEST_CONCAT']).resolve(strict=True)
        revision = self.root / 'revision'; revision.mkdir()
        cues = [engine.Cue(i * .6, i * .6 + .55, f'Câu {i+1}') for i in range(MAX_CUES + 1)]
        engine.write_srt(self.srt, cues)
        video = self.root / 'source.mp4'
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=white:s=160x90:r=10:d=40',
                      '-c:v', 'libx264', video], quiet=True)
        project = editor_handoff.prepare_concat_project(executable, video, self.srt, revision, self.job)
        with patch('video_dubbing.synthesize', side_effect=lambda config, texts, directory, job:
                   write_voice_fixture(directory) * len(texts)):
            self.assertEqual(editor_handoff.add_concat_dubbing(
                executable, project, self.srt, range(len(cues)), None, self.job), len(cues))
        output = project.parent / 'all.mp4'
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            args = {'path': str(project)}
            state = api.call('project_open', **args)
            starts = sorted(c['start'] for c in state['timeline']['clips'] if c['kind'] == 'audio')
            self.assertEqual([round(s, 3) for s in starts], [round(c.start, 3) for c in cues])
            export = api.call('export_start', **args, output=str(output), codec='h264')
            result = api.call('export_wait', job=export['job'], timeoutSeconds=60)
            self.assertEqual(result['state'], 'done', result)
        pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', str(cues[-1].start + .1),
                                       '-i', str(output), '-t', '0.2', '-vn', '-f', 's16le', '-'])
        self.assertGreater(max(abs(sample) for sample, in struct.iter_unpack('<h', pcm)), 1000)

    @unittest.skipUnless(os.environ.get('VIETSUB_TEST_CONCAT') and shutil.which('ffmpeg'),
                         'Set VIETSUB_TEST_CONCAT and install FFmpeg to run the native editor smoke test')
    def test_voice_clip_saves_moves_and_exports_at_new_position(self):
        executable = Path(os.environ['VIETSUB_TEST_CONCAT']).resolve(strict=True)
        revision = self.root / 'revision'
        revision.mkdir()
        video = self.root / 'Nguồn.mp4'
        self.job.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=320x180:r=24:d=4',
                      '-c:v', 'libx264', video], quiet=True)
        self.srt.write_text(self.srt.read_text(encoding='utf-8') +
                            '\n2\n00:00:00,500 --> 00:00:01,200\nCâu chồng mốc\n', encoding='utf-8')
        original = video.read_bytes(), self.srt.read_bytes()
        project = editor_handoff.prepare_concat_project(executable, video, self.srt, revision, self.job)
        args = {'path': str(project)}
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            initial = api.call('project_open', **args)
            main_lane = initial['timeline']['tracks'][-1]['id']
            caption_starts = {c['text']: c['start'] for c in initial['timeline']['clips'] if c['kind'] == 'text'}
            self.assertEqual(caption_starts, {'Câu thử': .5, 'Câu chồng mốc': .5})
        use_model = os.environ.get('VIETSUB_TEST_CONCAT_REAL_VOICE') == '1'
        if use_model:
            from dataclasses import replace
            from video_dub_export import installed_config
            config = replace(installed_config(), num_step=8)
            audio_worker = nullcontext()
        else:
            config = None
            audio_worker = patch('video_dubbing.synthesize', return_value=[])
        # Advance just the Concat clock after speech generation, without making the smoke test wait.
        elapsed = 0
        class Clock:
            @staticmethod
            def monotonic():
                return time.monotonic() + elapsed

        def generate(config, texts, directory, job):
            nonlocal elapsed
            elapsed = 121
            return write_voice_fixture(directory)

        with audio_worker as worker, patch('editor_handoff.time', Clock):
            if not use_model:
                worker.side_effect = generate
            self.assertEqual(editor_handoff.add_concat_dubbing(
                executable, project, self.srt, (0,), config, self.job), 1)
        args = {'path': str(project)}
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            state = api.call('project_open', **args)
            self.assertEqual(main_lane, state['timeline']['tracks'][-1]['id'])
            voice, = [clip for clip in state['timeline']['clips'] if clip['kind'] == 'audio']
            self.assertAlmostEqual(voice['start'], .5)
            self.assertNotEqual(voice['track'], next(c['track'] for c in state['timeline']['clips'] if c['kind'] == 'video'))
            api.call('clips_move', **args, moves=[{'clipId': voice['id'], 'start': 2.0, 'trackId': voice['track']}])
            api.call('project_save', **args)
            api.call('project_close', **args, save=False)
        output = project.parent / 'dubbed.mp4'
        with editor_handoff._concat_server(executable, project.parent, self.job) as api:
            state = api.call('project_open', **args)
            moved, = [clip for clip in state['timeline']['clips'] if clip['kind'] == 'audio']
            self.assertAlmostEqual(moved['start'], 2.0)
            export = api.call('export_start', **args, output=str(output), codec='h264')
            result = api.call('export_wait', job=export['job'], timeoutSeconds=60)
            self.assertEqual(result['state'], 'done', result)
        pcm = self.root / 'mixed.wav'
        self.job.run(['ffmpeg', '-v', 'error', '-i', output, '-vn', '-ar', '24000', '-ac', '1', pcm], quiet=True)
        with wave.open(str(pcm), 'rb') as mix:
            samples = [s[0] for s in struct.iter_unpack('<h', mix.readframes(mix.getnframes()))]
        self.assertLess(max(map(abs, samples[:24000])), 50)
        self.assertGreater(max(map(abs, samples[48000:72000])), 1000)
        self.assertEqual(original, (video.read_bytes(), self.srt.read_bytes()))


if __name__ == '__main__':
    unittest.main()
