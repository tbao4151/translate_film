"""Real FFmpeg tests for approved edits and timeline-safe publication."""
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import engine
from video_cleanup_plan import Item, PlanStore, Rect


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Cần FFmpeg và ffprobe')
class CleanupRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixtures.cleanup)
        root = Path(cls.fixtures.name)
        cls.silent = root / 'silent.mp4'
        cls.source = root / 'source.mp4'
        cls.rotated = root / 'rotated.mp4'
        cls.logo = root / 'logo.png'
        cls.ffmpeg('-f', 'lavfi', '-i', 'color=gray:s=96x144:r=24:d=4,'
                   'drawgrid=w=4:h=144:t=2:c=white,'
                   r'drawbox=x=48:y=104:w=48:h=16:c=red:t=fill:enable=gte(t\,2.5)',
                   '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p', cls.silent)
        # The first tone spans the whole source. The second starts 250 ms late,
        # ends 250 ms early, and has a visibly different frequency in PCM.
        cls.ffmpeg('-i', cls.silent, '-f', 'lavfi', '-i', 'sine=f=480:r=48000:d=4',
                   '-itsoffset', '0.25', '-f', 'lavfi', '-i', 'sine=f=960:r=48000:d=3.5',
                   '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'copy', '-c:a', 'aac',
                   '-metadata:s:a:0', 'language=zho', '-metadata:s:a:0', 'handler_name=Chinese',
                   '-metadata:s:a:1', 'language=vie', '-metadata:s:a:1', 'handler_name=Vietnamese',
                   cls.source)
        cls.ffmpeg('-display_rotation', '90', '-i', cls.silent, '-c', 'copy', cls.rotated)
        cls.ffmpeg('-f', 'lavfi', '-i', 'color=lime:s=32x16', '-frames:v', '1',
                   '-threads', '1', '-update', '1', cls.logo)

    @staticmethod
    def ffmpeg(*args):
        return subprocess.check_output(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                                        '-filter_threads', '1', *map(str, args)], timeout=30)

    @staticmethod
    def probe(path):
        return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams',
                                                   '-show_format', '-of', 'json', str(path)], timeout=30))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root / "source (Việt's).mp4"
        shutil.copyfile(self.source, self.video)
        self.srt = self.root / 'edited.vi.srt'
        self.dest = self.root / "output (Việt's).mp4"
        self.sidecar = self.root / 'output.vi.srt'
        self.settings = engine.Settings(str(self.root), mode='hard')
        self.job = engine.Job(log=lambda _: None)
        self.store = self.make_store(self.video)
        engine.write_srt(self.srt, [engine.Cue(.5, 3, 'Xin chào'),
                                    engine.Cue(1.2, 1.4, '[CHƯA DỊCH]')])

    def make_store(self, video):
        return PlanStore(self.root / 'revision', video, 4000, engine.project_lock)

    def extensions(self):
        # Check availability in the test body so unittest discovers all tests
        # prior to creation of the renderer (TDD red).
        import video_cleanup_render as renderer
        return renderer

    def decision(self, name, action, start, end, rect=None, status='approved'):
        return Item(name, 'content', start, end, 'Example', start, rect, status, action)

    def set_decisions(self, *items):
        p = self.store.load()
        return self.store.update(p.revision, lambda p: replace(p, items=items))

    def set_logo(self):
        self.store.save_asset('logo', self.logo.read_bytes(), self.store.load().revision)

    def cut(self):
        return self.decision('cut', 'cut', 1000, 2500)

    def export(self, *, sidecar=True, expected=None):
        renderer = self.extensions()
        if expected is None:
            expected = renderer.prepare_export(self.video, self.srt, self.store)
        return renderer.render_cleanup(self.video, self.srt, self.dest, self.settings, self.job,
                                       store=self.store, expected=expected,
                                       srt_dest=self.sidecar if sidecar else None)

    def sample(self, path, time, x, y, width, height):
        data = self.ffmpeg('-ss', time, '-i', path, '-vf', f'crop={width}:{height}:{x}:{y}',
                           '-frames:v', '1', '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', '-')
        self.assertEqual(len(data), width * height * 3)
        return data

    @staticmethod
    def contrast(data):
        return max(data[::3]) - min(data[::3])

    @staticmethod
    def average(data):
        return tuple(sum(data[i::3]) / len(data[i::3]) for i in range(3))

    def test_cleanup_graph_does_not_blur_inactive_regions(self):
        from fractions import Fraction
        renderer = self.extensions()
        blur = self.decision('blur', 'blur', 1000, 2500, Rect(0, 0, .5, .5))
        plan = self.set_decisions(blur)
        media = renderer._Media(96, 144, Fraction(24), 96, 1, renderer._Stream(0, Fraction(1, 24), 0, 96), ())
        graph = renderer._graph(media, ((0, 96, 0),), plan, {}, False, self.settings)
        tile = next(chain for chain in graph.split(';') if 'boxblur=' in chain)
        self.assertIn("boxblur=12:2:enable='gte(t,1.000)*lt(t,2.500)'", tile)

    def test_manual_cut_updates_export_video_audio_and_subtitles(self):
        from video_cleanup_session import CleanupSession

        source = self.video.read_bytes(), self.srt.read_bytes()
        session = CleanupSession(self.store, self.video)
        self.addCleanup(session.close)
        response = session.command({'op': 'add_cut', 'revision': 0, 'start_ms': 1000, 'end_ms': 2500})
        self.assertEqual(response['summary']['cut_ms'], 1500)
        renderer = self.extensions()
        request = renderer.prepare_export(self.video, self.srt, self.store)
        self.export(expected=request)
        info = self.probe(self.dest)
        self.assertEqual([s['codec_type'] for s in info['streams']], ['video', 'audio', 'audio'])
        self.assertAlmostEqual(float(info['format']['duration']), 2.5, delta=.05)
        self.assertEqual(engine.read_srt(self.sidecar), [engine.Cue(.5, 1.5, 'Xin chào')])
        self.assertEqual((self.video.read_bytes(), self.srt.read_bytes()), source)
        with self.assertRaises(RuntimeError):
            session.command({'op': 'add_cut', 'revision': 0, 'start_ms': 3000, 'end_ms': 3500})
        with self.assertRaises(ValueError):
            session.command({'op': 'add_cut', 'revision': response['revision'], 'start_ms': 0, 'end_ms': 4000})
        self.assertEqual(self.store.load().revision, response['revision'])

    def test_direct_cut_rejects_empty_or_whole_frame_ranges_without_saving(self):
        from video_cleanup_session import CleanupSession

        session = CleanupSession(self.store, self.video)
        self.addCleanup(session.close)
        keep_tail = self.set_decisions(self.decision('existing', 'cut', 0, 2000))
        for start, end, error in [(2001, 2002, 'không chứa khung hình'),
                                  (2000, 3999, 'cắt toàn bộ video')]:
            with self.subTest(start=start, end=end):
                with self.assertRaisesRegex(ValueError, error):
                    session.command({'op': 'add_cut', 'revision': keep_tail.revision,
                                     'start_ms': start, 'end_ms': end})
                self.assertEqual(self.store.load(), keep_tail)

    def test_cleanup_retries_legacy_graph_option_only_if_unrecognized(self):
        self.set_decisions(self.cut())
        run = self.job.run
        attempts = []
        failure = 'Error initializing filter graph.'

        def legacy_ffmpeg(cmd, **kwargs):
            if cmd[0] == 'ffmpeg' and '-/filter_complex' in cmd:
                attempts.append('modern')
                raise RuntimeError(f'ffmpeg lỗi (1):\n{failure}')
            if cmd[0] == 'ffmpeg' and '-filter_complex_script' in cmd:
                attempts.append('legacy')
                # Interpret the legacy spelling on versions that have removed it.
                i = cmd.index('-filter_complex_script')
                graph = (kwargs['cwd'] / cmd[i + 1]).read_text(encoding='ascii')
                cmd = cmd[:i] + ['-filter_complex', graph] + cmd[i + 2:]
            return run(cmd, **kwargs)

        with patch.object(self.job, 'run', side_effect=legacy_ffmpeg):
            with self.assertRaisesRegex(RuntimeError, 'Error initializing filter graph'):
                self.export()
            self.assertEqual(attempts, ['modern'])
            self.assertFalse(self.dest.exists())
            attempts.clear()
            failure = "Unrecognized option '/filter_complex'."
            self.export()
        self.assertEqual(attempts, ['modern', 'legacy'])
        self.assertTrue(self.dest.is_file())

    def test_overlap_blur_logo_cut_and_subtitles(self):
        """Fail on double-counted cuts, shifted effects, or modified pending regions."""
        self.set_logo()
        self.set_decisions(self.decision('c1', 'cut', 1000, 2000),
                           self.decision('c2', 'cut', 1500, 2500),
                           self.decision('blur', 'blur', 0, 800, Rect(0, 0, .5, .25)),
                           self.decision('logo', 'logo', 2800, 3400, Rect(.5, .25, .25, .25)),
                           self.decision('pending', None, 0, 4000, Rect(.75, 0, .25, .25), 'pending'))
        original = self.video.read_bytes(), self.srt.read_bytes()
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        self.assertEqual((request.kept, request.cut_ms, request.partial_cues, request.remaining_cues),
                         (((0, 1000, 0), (2500, 4000, 1000)), 1500, (1,), 1))
        self.assertEqual(self.export(expected=request), self.dest)
        self.assertAlmostEqual(float(self.probe(self.dest)['format']['duration']), 2.5, delta=.05)
        self.assertLess(self.contrast(self.sample(self.dest, .4, 8, 8, 32, 16)), 30)
        self.assertGreater(self.contrast(self.sample(self.dest, .4, 78, 8, 16, 16)), 70)
        self.assertGreater(self.contrast(self.sample(self.dest, .9, 8, 8, 32, 16)), 70)
        self.assertGreater(self.average(self.sample(self.dest, 1.7, 52, 51, 16, 6))[1], 230)
        self.assertLess(self.average(self.sample(self.dest, 1.7, 52, 42, 16, 4))[1], 222)
        r, g, _ = self.average(self.sample(self.dest, .4, 52, 51, 16, 6))
        self.assertLess(abs(r - g), 20)
        self.assertGreater(self.average(self.sample(self.dest, 1.1, 56, 106, 32, 8))[0], 225)
        self.assertEqual(engine.read_srt(self.sidecar), [engine.Cue(.5, 1.5, 'Xin chào')])
        self.assertEqual((self.video.read_bytes(), self.srt.read_bytes()), original)

    def test_saved_logo_edit_changes_only_new_interval_and_region(self):
        from video_cleanup_session import CleanupSession

        self.set_logo()
        plan = self.set_decisions(self.decision('logo', 'overlay', 0, 1000, Rect(0, 0, .25, .25)))
        CleanupSession(self.store, self.video).command({'op':'edit_visual', 'id':'logo', 'revision':plan.revision,
            'start_ms':2000, 'end_ms':3000, 'rect':{'x':.5, 'y':0, 'w':.25, 'h':.25}})
        engine.write_srt(self.srt, [engine.Cue(3, 3.5, 'Xin chào')])
        self.export()
        for time, x, expected in ((.5, 4, False), (1.5, 52, False), (2.5, 4, False), (2.5, 52, True), (3.5, 52, False)):
            with self.subTest(time=time, x=x):
                r, g, _ = self.average(self.sample(self.dest, time, x, 16, 12, 4))
                self.assertEqual(g - r > 100, expected)

    def test_independent_images_export_in_layer_order_and_follow_source_time(self):
        from video_cleanup_session import CleanupSession

        red = self.root / 'red.jpg'
        self.ffmpeg('-f', 'lavfi', '-i', 'color=red:s=16x24', '-frames:v', '1',
                    '-threads', '1', '-update', '1', red)
        session = CleanupSession(self.store, self.video)
        green = session.upload('image', self.logo.read_bytes(), 0, label='Ảnh xanh.png')
        both = session.upload('image', red.read_bytes(), green['revision'], label='Ảnh đỏ.jpg')
        self.assertEqual([p['label'] for p in both['images']], ['Ảnh xanh.png', 'Ảnh đỏ.jpg'])
        a, b = [image['id'] for image in both['images']]
        first = session.command({'op': 'add_image', 'revision': both['revision'], 'image_id': a,
                                 'start_ms': 0, 'end_ms': 3200, 'evidence_ms': 0,
                                 'rect': {'x': 0, 'y': 0, 'w': .5, 'h': .25}})
        second = session.command({'op': 'add_image', 'revision': first['revision'], 'image_id': b,
                                  'start_ms': 2800, 'end_ms': 3600, 'evidence_ms': 2800,
                                  'rect': {'x': .125, 'y': 0, 'w': .25, 'h': .25}})
        overlay = second['items'][-1]
        edited = session.command({'op': 'edit_visual', 'revision': second['revision'], 'id': overlay['id'],
                                   'start_ms': 2800, 'end_ms': 3600,
                                   'rect': {'x': .125, 'y': 0, 'w': .25, 'h': .25}})
        self.assertEqual(edited['items'][-1]['image_id'], b)
        self.assertTrue(session.image(a).startswith(b'\x89PNG'))
        self.set_logo()
        plan = self.store.load()
        self.assertEqual([(i.image_id, i.status) for i in plan.items], [(a, 'approved'), (b, 'approved')])
        self.set_decisions(*plan.items, self.cut(),
                           self.decision('logo', 'overlay', 0, 4000, Rect(.5, 0, .5, .25)))
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        self.export(expected=request)
        for time, x, expected in ((.4, 20, 'green'), (1.1, 20, 'green'), (1.5, 20, 'red'),
                                  (1.5, 4, 'green'), (1.8, 20, 'red'), (2.3, 20, None),
                                  (2.3, 60, 'green')):
            with self.subTest(time=time, x=x):
                r, g, _ = self.average(self.sample(self.dest, time, x, 14, 4, 4))
                self.assertEqual('red' if r - g > 100 else 'green' if g - r > 100 else None, expected)
        self.store.asset(b).write_bytes(self.store.asset(a).read_bytes())
        with self.assertRaisesRegex(ValueError, 'đã thay đổi'):
            self.extensions().verify_export(self.video, self.srt, self.store, request)

    def test_ocr_blur_tracks_width_and_position_without_covering_rest_of_frame(self):
        import numpy as np
        from video_cleanup_scan import Frame, TextBox, classify

        image = np.zeros((72, 48, 3), dtype=np.uint8)
        first = Rect(.125, .75, .25, .125)
        second = Rect(.25, .75, .50, .125)
        proposals = list(classify([Frame(0, image), Frame(1000, image)], step_ms=1000, end_ms=2000,
                                  text_boxes=lambda f: [TextBox(second if f.at_ms else first, '文字', .98)],
                                  qr_boxes=None, reference=None))
        self.assertEqual(len(proposals), 1, 'The expanding line should remain a single suggestion')
        self.set_decisions(replace(proposals[0], status='approved', action='blur'))
        engine.write_srt(self.srt, [engine.Cue(3, 3.5, 'Xin chào')])
        self.export()
        stream = self.probe(self.dest)['streams'][0]
        self.assertEqual((stream['width'], stream['height'], int(stream['nb_frames'])), (96, 144, 96))
        for time, x, masked in ((.5, 14, True), (.5, 52, False), (1.5, 14, False), (1.5, 52, True),
                                (1.5, 78, False), (2, 52, False)):
            with self.subTest(time=time, x=x):
                region = self.sample(self.dest, time, x, 112, 8, 8)
                if masked:
                    self.assertLess(self.contrast(region), 30)
                    self.assertGreater(self.average(region)[0], 90, 'Blur must not be black')
                else:
                    self.assertGreater(self.contrast(region), 70)

    def test_overlay_does_not_blur_and_ass_stays_on_top_of_cover(self):
        """Fail if overlay is treated as logo replacement or the final ASS is obscured."""
        self.set_logo()
        self.set_decisions(self.cut(), self.decision('overlay', 'overlay', 0, 800, Rect(0, 0, .5, .25)),
                           self.decision('cover', 'cover', 0, 500, Rect(.5, 0, .25, .25)))
        self.settings.cover_bottom = 20
        self.export()
        self.assertGreater(self.contrast(self.sample(self.dest, .4, 8, 0, 32, 4)), 70)
        self.assertLess(max(self.sample(self.dest, .4, 50, 4, 16, 4)), 20)
        self.assertLess(max(self.sample(self.dest, .4, 2, 120, 92, 24)), 20)
        self.assertGreater(max(self.sample(self.dest, .7, 2, 120, 92, 24)), 135)

    def pcm(self, track):
        audio = self.ffmpeg('-i', self.dest, '-map', f'0:a:{track}', '-ac', '1', '-ar', '48000', '-f', 's16le', '-')
        return [sample for sample, in struct.iter_unpack('<h', audio)]

    def test_audio_track_order_metadata_and_offset(self):
        """Fail if one track is lost, starts early, has a gap at a join, or exceeds the video."""
        self.set_decisions(self.cut())
        self.export(sidecar=False)
        tracks = [s for s in self.probe(self.dest)['streams'] if s['codec_type'] == 'audio']
        self.assertEqual([s['tags']['language'] for s in tracks], ['zho', 'vie'])
        self.assertEqual([s['tags']['handler_name'] for s in tracks], ['Chinese', 'Vietnamese'])
        for track, frequency in enumerate((480, 960)):
            pcm = self.pcm(track)
            self.assertAlmostEqual(len(pcm) / 48000, 2.5, delta=.05)
            for center in (.5, 1, 1.5, 2.15):
                window = pcm[round((center - .025) * 48000):round((center + .025) * 48000)]
                crossings = sum(a <= 0 < b for a, b in zip(window, window[1:]))
                self.assertAlmostEqual(crossings, frequency * .05, delta=3)
            if track == 1:
                active = [i / 48000 for i, s in enumerate(pcm) if abs(s) > 1000]
                self.assertAlmostEqual(active[0], .25, delta=.05)
                self.assertAlmostEqual(active[-1], 2.25, delta=.05)

    def test_fractional_cut_starts_and_ends_on_next_frame(self):
        """Fail if the request uses user milliseconds or visually cuts the wrong frames."""
        self.set_decisions(self.decision('cut', 'cut', 1001, 2501))
        # Keep SRT parsing and the final result aligned to the same measured frame endpoints.
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        self.assertEqual(request.kept, ((0, 1042, 0), (2542, 4000, 1042)))
        self.assertEqual(request.cut_ms, 1500)
        self.export(expected=request)
        # Frame 24 of output is still original at 1.0; the red region starts on the next frame.
        self.assertLess(self.average(self.sample(self.dest, 1, 56, 106, 32, 8))[0], 225)
        self.assertGreater(self.average(self.sample(self.dest, 1.042, 56, 106, 32, 8))[0], 225)

    def test_fractional_fps_preserves_audio_at_multiple_joins(self):
        """Fail on frame or audio-sample rounding drift with 24000/1001 fps."""
        self.ffmpeg('-f', 'lavfi', '-i', 'color=gray:s=96x144:r=24000/1001',
                   '-f', 'lavfi', '-i', 'sine=f=480:r=44100:d=4.004', '-frames:v', '96',
                   '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', self.root / 'ntsc.mp4')
        self.video = self.root / 'ntsc.mp4'
        self.store = PlanStore(self.store.root, self.video, 4004, engine.project_lock)
        self.set_decisions(self.decision('c1', 'cut', 1000, 1500),
                           self.decision('c2', 'cut', 2500, 2950))
        engine.write_srt(self.srt, [engine.Cue(.5, 3, 'Xin chào')])
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        self.assertEqual(request.kept, ((0, 1001, 0), (1502, 2502, 1001), (2961, 4004, 2002)))
        self.assertEqual((request.source_duration_ms, request.output_duration_ms, request.cut_count), (4004, 3045, 2))
        self.export(expected=request)
        video, audio = self.probe(self.dest)['streams']
        self.assertEqual(video['avg_frame_rate'], '24000/1001')
        self.assertEqual(int(video['nb_frames']), 73)
        self.assertAlmostEqual(float(audio['duration']), 73 * 1001 / 24000, delta=.05)

    def test_vfr_source_is_rejected_before_output(self):
        vfr = self.root / 'variable.mp4'
        self.ffmpeg('-i', self.video, '-an', '-vf', r'select=not(between(n\,25\,30))',
                    '-fps_mode', 'passthrough', '-c:v', 'libx264', vfr)
        renderer = self.extensions()
        with self.assertRaisesRegex(ValueError, 'timestamp'):
            renderer.prepare_export(vfr, self.srt, self.make_store(vfr))
        self.assertFalse(self.dest.exists())

    def test_rotated_source_is_rejected_before_output(self):
        renderer = self.extensions()
        with self.assertRaisesRegex(ValueError, 'xoay'):
            renderer.prepare_export(self.rotated, self.srt, self.make_store(self.rotated))
        self.assertFalse(self.dest.exists())

    def test_cut_all_blocked_but_no_remaining_cues_allowed(self):
        renderer = self.extensions()
        self.video = self.silent
        self.store = self.make_store(self.video)
        # A positive interval below the first frame does not retain that frame.
        with self.assertRaisesRegex(ValueError, 'toàn bộ'):
            self.set_decisions(self.decision('all', 'cut', 0, 3999))
            renderer.prepare_export(self.video, self.srt, self.store)
        self.set_decisions(self.decision('cut', 'cut', 0, 3000))
        request = renderer.prepare_export(self.video, self.srt, self.store)
        self.assertEqual(request.remaining_cues, 0)
        self.settings.mode = 'soft'
        with self.assertRaisesRegex(ValueError, 'MP4'):
            self.export(expected=request)
        self.settings.mode = 'hard'
        self.export(expected=request)
        self.assertEqual([s['codec_type'] for s in self.probe(self.dest)['streams']], ['video'])
        self.assertFalse(self.sidecar.exists())

    def test_remaining_deferred_cue_cannot_be_burned(self):
        renderer = self.extensions()
        with self.assertRaisesRegex(ValueError, r'\[CHƯA DỊCH\]'):
            renderer.prepare_export(self.video, self.srt, self.store)
        self.assertFalse(self.dest.exists())

    def test_publish_race_does_not_replace_existing_mp4(self):
        self.set_decisions(self.cut())
        real_link = os.link

        def race(src, dst, **options):
            if Path(dst) == self.dest:
                self.dest.write_bytes(b'external')
            return real_link(src, dst, **options)

        with patch('video_cleanup_render.os.link', side_effect=race):
            with self.assertRaises(FileExistsError):
                self.export()
        self.assertEqual(self.dest.read_bytes(), b'external')
        self.assertFalse(self.sidecar.exists())
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {self.video.name, self.srt.name, self.dest.name, self.store.root.name})

    def test_publish_failure_leaves_replacement_sidecar_untouched(self):
        self.set_decisions(self.cut())
        real_link = os.link

        def race(src, dst, **options):
            if Path(dst) == self.dest:
                external = self.root / 'other.srt'
                external.write_bytes(b'external sidecar')
                external.replace(self.sidecar)
                self.dest.write_bytes(b'external')
            return real_link(src, dst, **options)

        with patch('video_cleanup_render.os.link', side_effect=race):
            with self.assertRaises(FileExistsError):
                self.export()
        self.assertEqual(self.sidecar.read_bytes(), b'external sidecar')
        self.assertEqual(self.dest.read_bytes(), b'external')

    def test_cancel_after_encoding_cleans_up_without_publication(self):
        self.set_decisions(self.cut())
        request = self.extensions().prepare_export(self.video, self.srt, self.store)

        class StopAfterEncode(engine.Job):
            def run(self, cmd, *args, **kwargs):
                super().run(cmd, *args, **kwargs)
                if cmd[0] == 'ffmpeg':
                    self.stop.set()

        self.job = StopAfterEncode(log=lambda _: None)
        with self.assertRaises(engine.Cancelled):
            self.export(expected=request)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.sidecar.exists())
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {self.video.name, self.srt.name, self.store.root.name})

    def test_plan_change_after_encoding_prevents_publication(self):
        self.set_decisions(self.cut())
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        fixture = self

        class ScanCompletes(engine.Job):
            def run(self, cmd, *args, **kwargs):
                super().run(cmd, *args, **kwargs)
                if cmd[0] == 'ffmpeg':
                    fixture.store.merge_pending([
                        fixture.decision('new', None, 3000, 3500, None, 'pending')])

        self.job = ScanCompletes(log=lambda _: None)
        with self.assertRaisesRegex((ValueError, RuntimeError), 'thay đổi'):
            self.export(expected=request)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.sidecar.exists())

    def test_final_publication_blocks_project_writers(self):
        """The final check and both links must share the app's project lock."""
        self.set_decisions(self.cut())
        real_link = os.link

        def race(src, dst, **options):
            with self.assertRaisesRegex(RuntimeError, 'đang được xử lý'):
                self.store.merge_pending([
                    self.decision('new', None, 3000, 3500, None, 'pending')])
            return real_link(src, dst, **options)

        with patch('video_cleanup_render.os.link', side_effect=race):
            self.export()
        self.assertTrue(self.sidecar.is_file())
        self.assertTrue(self.dest.is_file())

    def test_subtitle_change_after_prepare_prevents_publication(self):
        self.set_decisions(self.cut())
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        engine.write_srt(self.srt, [engine.Cue(.5, 3, 'Nội dung mới')])
        with self.assertRaisesRegex((ValueError, RuntimeError), 'thay đổi'):
            self.export(expected=request)
        self.assertFalse(self.dest.exists())

    def test_composite_export_can_verify_snapshot_and_reserve_progress(self):
        renderer = self.extensions()
        self.set_decisions(self.cut())
        request = renderer.prepare_export(self.video, self.srt, self.store)
        stages = []
        job = engine.Job(log=lambda _: None, progress=lambda value, _: stages.append(value))
        renderer.verify_export(self.video, self.srt, self.store, request)
        with renderer.guard_export(self.video, self.srt, self.store, request):
            with self.assertRaisesRegex(RuntimeError, 'đang được xử lý'):
                self.store.load()
        renderer.render_cleanup(self.video, self.srt, self.dest, self.settings, job,
                                store=self.store, expected=request, progress_span=64)
        self.assertEqual(max(stages), 64)
        engine.write_srt(self.srt, [engine.Cue(.5, 3, 'Khác')])
        with self.assertRaisesRegex(ValueError, 'thay đổi'):
            renderer.verify_export(self.video, self.srt, self.store, request)

    def test_logo_change_in_place_after_prepare_prevents_publication(self):
        self.set_logo()
        self.set_decisions(self.cut(), self.decision('logo', 'logo', 0, 800, Rect(0, 0, .5, .25)))
        request = self.extensions().prepare_export(self.video, self.srt, self.store)
        self.store.asset(self.store.load().logo).write_bytes(b'external same-ID asset content')
        with self.assertRaisesRegex((ValueError, RuntimeError), 'thay đổi'):
            self.export(expected=request)
        self.assertFalse(self.dest.exists())
