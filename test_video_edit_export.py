"""Exercise timeline export with local synthetic picture and audio."""
from array import array
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from engine import Cancelled, Job
from video_edit_project import Clip, EffectBlock, Media


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires FFmpeg and FFprobe')
class TimelineExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix='việt edit ')
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.portrait = cls.root / "dọc 'blue'.mp4"
        cls.landscape = cls.root / 'ngang.mp4'
        cls.ffmpeg('-f', 'lavfi', '-i', 'color=c=blue:s=120x160:r=24:d=2',
                   '-vf', 'setsar=3/4', '-c:v', 'libx264', cls.portrait)
        cls.ffmpeg('-f', 'lavfi', '-i', 'color=c=red:s=160x90:r=25:d=2',
                   '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100:duration=2',
                   '-vf', "drawbox=c=lime:t=fill:enable='gte(t,1)'",
                   '-af', "volume=volume=0:enable='lt(t,1)'", '-c:v', 'libx264',
                   '-c:a', 'aac', '-aac_coder', 'twoloop', cls.landscape)
        cls.short_audio = cls.root / 'short-audio.mp4'
        cls.ffmpeg('-f', 'lavfi', '-i', 'color=c=0x404040:s=160x90:r=24:d=3',
                   '-f', 'lavfi', '-i', 'sine=frequency=440:duration=0.2',
                   '-vf', 'drawbox=x=80:y=0:w=80:h=90:c=white:t=fill',
                   '-c:v', 'libx264', '-c:a', 'aac', '-aac_coder', 'twoloop', cls.short_audio)
        cls.media = {'landscape': Media(cls.landscape, 2000), 'portrait': Media(cls.portrait, 2000)}
        cls.clips = (Clip('1', 'portrait', 200, 800, 'mono'), Clip('2', 'landscape', 1100, 1800))

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name) / "kết quả 'timeline'.mp4"

    @staticmethod
    def ffmpeg(*args):
        return subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', *map(str, args)],
                              capture_output=True, check=True, timeout=30).stdout

    def export(self, media=None, clips=None, job=None, dest=None, **options):
        from video_edit_export import export_timeline
        return export_timeline(self.media if media is None else media,
                               self.clips if clips is None else clips, dest or self.dest,
                               job or Job(log=lambda _: None), **options)

    @staticmethod
    def effect(start_ms, end_ms, effect, strength=100):
        return EffectBlock(f'effect-{start_ms}', start_ms, end_ms, effect, strength)

    def pixel(self, timestamp, x, y):
        return tuple(self.ffmpeg('-ss', timestamp, '-i', self.dest, '-frames:v', '1', '-an',
                                 '-vf', f'crop=2:2:{x}:{y},format=rgb24',
                                 '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1')[:3])

    def frame_pixels(self, frames, x=640, y=360):
        select = '+'.join(f'eq(n,{index})' for index in frames)
        raw = self.ffmpeg('-i', self.dest, '-an', '-vf',
                          f"select='{select}',crop=2:2:{x}:{y},format=rgb24",
                          '-fps_mode', 'passthrough', '-c:v', 'rawvideo', '-threads:v', '1',
                          '-f', 'rawvideo', 'pipe:1')
        self.assertEqual(len(raw), 12 * len(frames))
        return [tuple(raw[offset:offset + 3]) for offset in range(0, len(raw), 12)]

    def video_duration(self):
        value = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                         '-show_entries', 'stream=duration', '-of', 'csv=p=0',
                                         str(self.dest)], timeout=15)
        return float(value)

    def peak_audio(self, timestamp):
        pcm = self.ffmpeg('-ss', timestamp, '-i', self.dest, '-t', '0.1', '-vn', '-ac', '1',
                          '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1')
        return max(map(abs, array('h', pcm)))

    def test_voice_at_unaligned_video_end_keeps_last_samples(self):
        from video_edit_project import Project
        from test_video_edit_voice import render_voices
        path = self.dest.with_suffix('.json')
        p = Project(path)
        clip = p.append(p.add_video(self.media['portrait']))
        p.trim(clip, 0, 1015)
        p.add_caption(615, 1015, 'Xin chào!')
        p.set_voices(render_voices(path, p, p.captions))
        self.export(p.media, p.clips, captions=p.captions, voices=p.voices)
        self.assertGreaterEqual(self.video_duration(), 1.015)
        data = self.ffmpeg('-i', self.dest, '-vn', '-ac', '1', '-ar', '48000', '-f', 's16le', 'pipe:1')
        pcm = array('h', data)
        self.assertGreater(max(map(abs, pcm[1002 * 48:1012 * 48])), 1000)

    def test_voice_aac_and_subtitles_share_timeline_reject_stale_or_damaged_assets(self):
        from video_edit_project import Project
        from test_video_edit_voice import render_voices
        path = self.dest.with_suffix('.json')
        p = Project(path)
        p.append(p.add_video(self.media['landscape']))
        key = p.add_caption(0, 800, 'Xin chào!')
        self.assertTrue(hasattr(p, 'set_voices'))
        p.set_voices(render_voices(path, p, p.captions))
        p.update_voice(key, 250, 100, False)

        def export():
            return self.export(p.media, p.clips, captions=p.captions, voices=p.voices)

        p.update_caption(key, 0, 800, 'Lời khác')
        with self.assertRaisesRegex(ValueError, 'tạo lại'):
            export()
        self.assertFalse(self.dest.exists())
        p.undo()
        original = p.voices[0].path.read_bytes()
        p.voices[0].path.write_bytes(original[:-100])
        with self.assertRaises(ValueError):
            export()
        self.assertFalse(self.dest.exists())
        p.voices[0].path.write_bytes(original)
        export()
        self.assertLess(self.peak_audio('0.05'), 60)
        self.assertGreater(self.peak_audio('0.33'), 1800)
        self.assertLess(self.peak_audio('0.8'), 60)
        self.assertGreater(self.peak_audio('1.5'), 700)
        self.assertAlmostEqual(self.video_duration(), 2, places=2)
        raw = self.ffmpeg('-ss', '0.4', '-i', self.dest, '-an', '-frames:v', '1', '-vf',
                          'crop=800:180:240:540,format=gray', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1')
        self.assertGreater(max(raw), 225)

    def test_caption_pixels_after_fx_at_half_open_frame_boundaries(self):
        from video_edit_project import Project
        p = Project(self.dest.with_suffix('.json'))
        p.append(p.add_video(self.media['landscape']))
        p.add_effect(0, 2000, 'mono')
        self.assertTrue(hasattr(p, 'add_caption'))
        p.add_caption(501, 700, 'Tiếng Việt: Đợi mình nhé!')
        p.add_caption(1000, 1450, r'{\pos(0,0)} Ở đây!')
        self.export(p.media, p.clips, captions=p.captions, effects=p.effects)
        raw = self.ffmpeg('-i', self.dest, '-an', '-vf', 'crop=800:180:240:540,format=gray',
                          '-threads:v', '1', '-f', 'rawvideo', 'pipe:1')
        size = 800 * 180
        self.assertEqual(len(raw), size * 60)
        white = [i for i in range(60) if max(raw[i*size:(i+1)*size]) > 225]
        self.assertEqual(white, [*range(16, 21), *range(30, 44)])
        self.assertGreater(self.peak_audio('1.5'), 700)

    def test_keyframed_motion_and_opacity_are_visible_in_export(self):
        from video_edit_project import Project
        p = Project(self.dest.with_suffix('.json'))
        a = p.add_track(p.add_video(self.media['portrait']), 200)
        self.assertTrue(hasattr(p, 'set_keyframe'))
        p.set_keyframe(a, 0, 25, 50, 100)
        p.set_keyframe(a, 1000, 75, 50, 0)
        self.export(p.media, p.clips)
        self.assertGreater(self.pixel('0.2', 320, 360)[2], 225)
        self.assertLess(self.pixel('0.2', 640, 360)[2], 12)
        self.assertAlmostEqual(self.pixel('0.7', 640, 360)[2], 127, delta=12)
        self.assertLess(self.pixel('1.3', 960, 360)[2], 12)

    def test_ramp_and_constant_speed_change_frames_and_audio_at_same_time(self):
        from video_edit_project import Project
        from video_edit_audio import mix_command
        p = Project(self.dest.with_suffix('.json'))
        clip = p.append(p.add_video(self.media['landscape']))
        self.assertTrue(hasattr(p, 'set_speed'))
        for first, last, duration, before, after in [(50, 150, 2.0, '1.05', '1.45'),
                                                      (200, 200, 1.0, '0.3', '0.65')]:
            p.set_speed(clip, first, last)
            self.dest = self.dest.with_name(f'speed-{first}.mp4')
            self.export(p.media, p.clips)
            self.assertAlmostEqual(self.video_duration(), duration, delta=.02)
            self.assertGreater(self.pixel(before, 640, 360)[0], 210)
            self.assertGreater(self.pixel(after, 640, 360)[1], 210)
            self.assertLess(self.peak_audio(before), 50)
            self.assertGreater(self.peak_audio(after), 900)
            pcm = subprocess.check_output(mix_command(p.media, p.clips, p.mixer, 700), timeout=10)
            self.assertEqual(len(pcm), (duration*1000 - 700) * 192)
            self.assertGreater(max(map(abs, array('h', pcm)[-19200:])), 700)

    def test_slowed_transition_keeps_fade_on_timeline_and_opacity_in_source(self):
        from video_edit_project import Project
        p = Project(self.dest.with_suffix('.json'))
        a = p.append(p.add_video(self.media['landscape']))
        b = p.append(p.add_video(self.media['portrait']))
        p.trim(a, 1100, 2000)
        p.trim(b, 200, 1200)
        p.set_transition(b, 'fade', 600)
        self.assertTrue(hasattr(p, 'set_speed'))
        p.set_speed(b, 50, 50)
        p.set_keyframe(b, 200, 50, 50, 100)
        p.set_keyframe(b, 1200, 50, 50, 0)
        self.export(p.media, p.clips)
        self.assertAlmostEqual(self.video_duration(), 2.3, delta=.01)
        _, green, blue = self.pixel('0.6', 640, 360)
        self.assertAlmostEqual(green, 127, delta=14)
        self.assertAlmostEqual(blue, 108, delta=14)
        self.assertAlmostEqual(self.pixel('1.3', 640, 360)[2], 127, delta=14)

    def test_fade_wipe_and_sound_follow_the_overlap(self):
        from video_edit_project import Project
        from video_edit_audio import mix_command
        p = Project(self.dest.with_suffix('.json'))
        a = p.append(p.add_video(self.media['landscape']))
        b = p.append(p.add_video(self.media['portrait']))
        p.trim(a, 1100, 2000)
        p.trim(b, 0, 900)
        self.assertTrue(hasattr(p, 'set_transition'))
        p.set_transition(b, 'fade', 600)
        self.export(p.media, p.clips)
        self.assertAlmostEqual(self.video_duration(), 1.2, delta=.01)
        _, green, blue = self.pixel('0.6', 640, 360)
        self.assertAlmostEqual(green, 127, delta=14)
        self.assertAlmostEqual(blue, 127, delta=14)
        self.assertLess(self.pixel('0.95', 100, 100)[1], 12)
        peak = self.peak_audio('0.1')
        self.assertAlmostEqual(self.peak_audio('0.6'), peak * .5, delta=350)
        pcm = subprocess.check_output(mix_command(p.media, p.clips, p.mixer, 600), timeout=15)
        self.assertAlmostEqual(max(map(abs, array('h', pcm))), peak * .5, delta=350)
        self.dest = self.dest.with_name('wipe.mp4')
        p.set_transition(b, 'wipeleft', 600)
        self.export(p.media, p.clips)
        self.assertGreater(self.pixel('0.6', 530, 360)[1], 210)
        self.assertGreater(self.pixel('0.6', 750, 360)[2], 210)

    def test_overlay_adds_audio_only_within_its_cut(self):
        clips = (Clip('base', 'landscape', 1100, 2000),
                 Clip('layer', 'landscape', 1300, 1700, track_index=1, start_ms=200))
        self.export(clips=clips)
        before, both, after = (self.peak_audio(t) for t in ('0.05', '0.3', '0.7'))
        self.assertGreater(both, 1.5 * max(before, after))
        self.assertAlmostEqual(before, after, delta=500)

    def test_mp4_respects_persistent_mix_including_single_lane(self):
        from video_edit_project import Project
        p = Project(self.dest.with_suffix('.json'))
        a = p.append(p.add_video(self.media['landscape']))
        p.trim(a, 1100, 2000)
        self.assertTrue(hasattr(p, 'set_audio'))
        p.set_audio(a, 100, False, 100, True)
        self.export(p.media, p.clips, mixer=p.mixer)
        self.assertLess(self.peak_audio('0.3'), 10)
        self.dest = self.dest.with_name('with-overlay.mp4')
        b = p.add_track(p.clips[0].media_id)
        p.trim(b, 1100, 1800)
        p.set_audio(b, 50, False, 50, False)
        self.export(p.media, p.clips, mixer=p.mixer)
        self.assertLess(self.peak_audio('0.3'), 10)
        self.assertTrue(500 < self.peak_audio('1.3') < 1400)
        self.assertAlmostEqual(self.video_duration(), 1.8, delta=.005)

    def test_layers_are_composited_only_inside_their_intervals(self):
        clips = (Clip('base', 'landscape', 0, 1000),
                 Clip('blue', 'portrait', 0, 500, track_index=1, start_ms=200))
        self.export(clips=clips)
        self.assertAlmostEqual(self.video_duration(), 1.0, places=2)
        a, b, c, d = self.frame_pixels([5, 6, 20, 21])
        self.assertGreater(min(a[0], b[2], c[2], d[0]), 210)
        self.assertGreater(self.pixel('0.4', 80, 80)[0], 210)

    def test_still_export_stages_once_and_keeps_independent_motion_and_timing(self):
        from PIL import Image
        from video_edit_project import Project
        path = self.dest.parent / 'label.png'
        Image.new('RGBA', (320, 180), (0, 0, 255, 255)).save(path)
        p = Project(path.with_suffix('.json'))
        media = p.import_video(path)
        left = p.add_track(media, 0)
        right = p.add_track(media, 200)
        for key, x in ((left, 25), (right, 75)):
            p.trim(key, 0, 1000)
            p.set_transform(key, x, 50, 40, 50)
        p.set_keyframe(right, 0, 75, 50, 100)
        p.set_keyframe(right, 800, 75, 50, 0)
        staged = []

        class RecordInputs(Job):
            def run(self, cmd, **kwargs):
                if cmd[0] == 'ffmpeg':
                    staged.extend(Path(cmd[-1]).parent.glob('*.png'))
                return super().run(cmd, **kwargs)

        self.export(p.media, p.clips, job=RecordInputs())
        self.assertEqual(len(staged), 1, 'One sanitized intermediate per unique source')
        self.assertAlmostEqual(self.video_duration(), 1.2, places=2)
        for t in ('0.1', '0.6', '0.9'):
            self.assertAlmostEqual(self.pixel(t, 320, 360)[2], 127, delta=12)
        self.assertLess(self.pixel('0.1', 960, 360)[2], 10)
        self.assertGreater(self.pixel('0.2', 960, 360)[2], 230)
        self.assertAlmostEqual(self.pixel('0.6', 960, 360)[2], 127, delta=12)
        self.assertLess(self.pixel('1.1', 960, 360)[2], 10)

    def test_transparent_png_layer_position_size_opacity_and_gap(self):
        from PIL import Image
        from video_edit_project import Project
        path = self.dest.parent / 'logo.png'
        image = Image.new('RGBA', (160, 90), (0, 0, 255, 255))
        image.paste((0, 0, 0, 0), (0, 0, 80, 90))
        image.save(path)
        p = Project(path.with_suffix('.json'))
        self.assertTrue(hasattr(p, 'set_transform'), 'Missing overlay controls')
        img = p.import_video(path)
        a = p.add_track(img, 200)
        p.trim(a, 0, 600)
        p.set_transform(a, 25, 25, 40, 50)
        p.save()
        r = Project(path.with_suffix('.json'))
        self.assertEqual(r.clips, p.clips)
        self.export(media=r.media, clips=r.clips)
        self.assertAlmostEqual(self.video_duration(), .8, places=2)
        self.assertLess(max(self.pixel('0.1', 450, 180)), 10)
        self.assertLess(max(self.pixel('0.5', 200, 180)), 10)
        self.assertAlmostEqual(self.pixel('0.5', 450, 180)[2], 127, delta=12)
        self.assertLess(max(self.pixel('0.5', 630, 180)), 10)

    def test_trimmed_clips_keep_timeline_order_effect_aspect_and_audio(self):
        sources = {item.path: item.path.read_bytes() for item in self.media.values()}
        self.assertEqual(self.export(), self.dest)
        result = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                                          '-of', 'json', str(self.dest)], timeout=15)
        data = json.loads(result)
        video, audio = data['streams']
        self.assertEqual((video['codec_name'], video['width'], video['height'], video['r_frame_rate']),
                         ('h264', 1280, 720, '30/1'))
        self.assertEqual((audio['codec_name'], audio['sample_rate']), ('aac', '48000'))
        self.assertAlmostEqual(float(data['format']['duration']), 1.3, delta=0.035)
        gray = self.pixel('0.25', 640, 360)
        self.assertLess(max(gray) - min(gray), 5)
        self.assertGreater(min(gray), 11)
        self.assertLess(max(self.pixel('0.25', 400, 360)), 8)  # pillarbox respects source SAR
        self.assertGreater(max(self.pixel('0.25', 450, 360)), 11)
        r, g, b = self.pixel('0.85', 150, 360)
        self.assertGreater(g, 210)  # only the later source frames are green
        self.assertLess(max(r, b), 30)
        self.assertLess(self.peak_audio('0.2'), 10)
        self.assertGreater(self.peak_audio('0.8'), 500)
        self.assertEqual({path: path.read_bytes() for path in sources}, sources)
        self.assertEqual(list(self.dest.parent.iterdir()), [self.dest])

    def test_temperature_presets_change_clip_colors_in_opposite_directions(self):
        clips = (Clip('1', 'source', 0, 300, 'warm'), Clip('2', 'source', 0, 300, 'cool'))
        self.export(media={'source': Media(self.short_audio, 3000)}, clips=clips)
        warm = self.pixel('0.1', 320, 360)
        cool = self.pixel('0.4', 320, 360)
        self.assertGreater(warm[0] - warm[2], 4)
        self.assertGreater(cool[2] - cool[0], 4)

    def test_blur_softens_a_sharp_edge_only_in_its_own_clip(self):
        clips = (Clip('1', 'source', 0, 300), Clip('2', 'source', 0, 300, 'blur'))
        self.export(media={'source': Media(self.short_audio, 3000)}, clips=clips)
        self.assertGreater(self.pixel('0.4', 634, 360)[0] - self.pixel('0.1', 634, 360)[0], 20)
        self.assertGreater(self.pixel('0.1', 646, 360)[0] - self.pixel('0.4', 646, 360)[0], 20)

    def test_export_uses_each_clips_effect_strength(self):
        clips = tuple(Clip(str(level), 'source', 1100, 1400, 'mono', level)
                      for level in (0, 50, 100))
        self.export(clips=clips, media={'source': self.media['landscape']})
        pixels = [self.pixel(time, 640, 360) for time in ('0.1', '0.4', '0.7')]
        green_spread, half_spread, gray_spread = (max(p) - min(p) for p in pixels)
        self.assertGreater(green_spread, 200)
        self.assertGreater(half_spread, 70)
        self.assertLess(half_spread, green_spread - 60)
        self.assertLess(gray_spread, 8)

    def test_timed_effect_uses_half_open_absolute_output_frames_across_a_cut(self):
        # The first 584 ms clip emits 18 frames, so output frame 27 is at
        # 900 ms; adding the nominal cut time to the local PTS would give 884 ms.
        clips = (Clip('1', 'landscape', 1100, 1684), Clip('2', 'landscape', 1100, 1817))
        self.export(clips=clips, effects=(self.effect(300, 900, 'mono'),))
        before, start, join, last, after = self.frame_pixels((8, 9, 18, 26, 27))
        for pixel in (before, after):
            self.assertGreater(pixel[1] - max(pixel[0], pixel[2]), 200)
        for pixel in (start, join, last):
            self.assertLess(max(pixel) - min(pixel), 8)
        self.assertGreater(self.peak_audio('0.8'), 500)

    def test_fractional_cuts_round_cumulatively_to_keep_timed_effect_on_the_right_clip(self):
        # Four 50 ms cuts emit six frames total, not four independent pairs.
        clips = tuple(Clip(str(index), 'landscape', start, start + 50)
                      for index, start in enumerate((100, 1100, 100, 1100)))
        self.export(clips=clips, effects=(self.effect(100, 150, 'mono'),))
        red, green, first_gray, last_gray, green_after = self.frame_pixels((0, 2, 3, 4, 5))
        self.assertGreater(red[0], 210)
        for pixel in (green, green_after):
            self.assertGreater(pixel[1] - max(pixel[0], pixel[2]), 200)
        for pixel in (first_gray, last_gray):
            self.assertLess(max(pixel) - min(pixel), 8)
            self.assertLess(pixel[0], 100)  # Desaturated red, not the adjoining lime clip.
        self.assertAlmostEqual(self.video_duration(), 0.2, delta=0.005)

    def test_overhanging_effect_does_not_apply_after_nominal_project_end(self):
        clips = tuple(Clip(str(index), 'landscape', 100, 101) for index in range(3))
        self.export(clips=clips, effects=(self.effect(0, 100, 'mono'),))
        gray, red, red_after = self.frame_pixels((0, 1, 2))
        self.assertLess(max(gray) - min(gray), 8)
        for pixel in (red, red_after):
            self.assertGreater(pixel[0] - max(pixel[1], pixel[2]), 200)

    def test_timed_effect_strength_applies_after_clip_effect(self):
        clips = (Clip('1', 'portrait', 200, 800, 'mono'),)
        effects = (self.effect(0, 200, 'cool', 50), self.effect(200, 400, 'cool'),
                   self.effect(400, 600, 'cool', 0))
        self.export(clips=clips, effects=effects)
        half, full, zero = self.frame_pixels((0, 6, 12))
        casts = [b - r for r, _, b in (half, full, zero)]
        self.assertGreater(casts[0], 3)
        self.assertGreater(casts[1], casts[0] + 5)
        self.assertLess(abs(casts[2]), 5)

    def test_timed_blur_can_overhang_without_extending_output(self):
        clips = (Clip('1', 'source', 0, 600),)
        effects = (self.effect(300, 800, 'blur'), self.effect(900, 1300, 'mono'))
        self.export(media={'source': Media(self.short_audio, 3000)}, clips=clips, effects=effects)
        sharp, blurred = self.frame_pixels((8, 9), x=634)
        self.assertGreater(blurred[0] - sharp[0], 20)
        frame_count = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                               '-show_entries', 'stream=nb_frames', '-of', 'csv=p=0',
                                               str(self.dest)], timeout=15)
        self.assertEqual(frame_count.strip(), b'18')

    def test_many_cuts_bounded_inputs_keep_absolute_overlay_transition_audio_and_captions(self):
        from video_edit_project import Project
        from test_video_edit_voice import render_voices
        from PIL import Image
        src = self.dest.parent / ('scene-' + 'a'*88 + '.mp4')
        shutil.copyfile(self.landscape, src)
        path = self.dest.with_suffix('.json')
        p = Project(path)
        media = p.add_video(Media(src, 2000, True))
        for i in range(60):
            key = p.append(media)
            p.trim(key, 0, 100)
            p.set_audio(key, 50, False, 100, False)
        png = path.with_suffix('.png')
        Image.new('RGB', (80, 45), 'blue').save(png)
        layer = p.add_track(p.import_video(png), 500)
        p.set_transform(layer, 20, 20, 20, 100)
        p.add_caption(2900, 3700, 'Xin chào!')
        p.set_voices(render_voices(path, p, p.captions))
        p.add_effect(4000, 4500, 'mono')
        middle = p.clips[23].id
        p.trim(middle, 0, 400)
        incoming = p.clips[24].id
        p.trim(incoming, 1200, 1600)
        p.set_transition(incoming, 'fade', 200)
        counts = []

        class LimitedJob(Job):
            def run(self, cmd, **kwargs):
                if cmd[0] == 'ffmpeg':
                    counts.append(cmd.count('-i'))
                    if counts[-1] > 40 or len(subprocess.list2cmdline(cmd).encode('utf-16-le')) >= 65534:
                        raise AssertionError('Unbounded scene command')
                return super().run(cmd, **kwargs)

        self.export(p.media, p.clips, captions=p.captions, voices=p.voices, effects=p.effects, job=LimitedJob())
        self.assertAlmostEqual(self.video_duration(), 6.4, places=2)
        self.assertGreater(self.pixel('3.5', 256, 144)[2], 220)
        self.assertLess(self.pixel('5.7', 256, 144)[2], 25)
        r, g, _ = self.pixel('2.60', 640, 360)
        self.assertAlmostEqual(r, g, delta=25)
        self.assertGreater(r, 90)
        mono = self.pixel('4.2', 640, 360)
        self.assertLess(max(mono)-min(mono), 10)
        self.assertGreater(self.peak_audio('2.73'), 650)
        self.assertGreater(self.peak_audio('3.05'), 1600)
        self.assertLess(self.peak_audio('5.9'), 40)
        band = self.ffmpeg('-ss', '3.3', '-i', self.dest, '-an', '-frames:v', '1', '-vf',
                           'crop=800:180:240:540,format=gray', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1')
        self.assertGreater(max(band), 220)

    def test_many_cuts_boundary_inside_fade_and_voice_does_not_restart_either(self):
        from video_edit_project import Project, render_windows
        from test_video_edit_voice import render_voices
        path = self.dest.with_suffix('.json')
        p = Project(path)
        src = p.add_video(self.media['landscape'])
        for _ in range(22):
            p.trim(p.append(src), 0, 100)
        p.trim(p.append(src), 0, 900)
        other = p.append(p.add_video(self.media['portrait']))
        p.set_transition(other, 'fade', 600)
        # Place the 25th input at the midpoint of the transition (2.5–3.1 s).
        layer = p.add_track(src, 2800)
        p.trim(layer, 0, 300)
        p.set_transform(layer, 10, 10, 10, 100)
        p.add_caption(2600, 3300, 'Xin chào!')
        p.set_voices(render_voices(path, p, p.captions))
        windows = tuple(render_windows(p.media, p.clips))
        self.assertEqual(windows[0][1], 2800)
        self.export(p.media, p.clips, captions=p.captions, voices=p.voices)
        self.assertAlmostEqual(self.video_duration(), 4.5, places=2)
        for t, blue in [('2.7', 85), ('2.8', 127), ('2.9', 170)]:
            rgb = self.pixel(t, 640, 360)
            self.assertAlmostEqual(rgb[2], blue, delta=12)
            self.assertAlmostEqual(rgb[0], 255-blue, delta=12)
            self.assertGreater(self.peak_audio(t), 1500)
        self.assertLess(self.peak_audio('3.12'), 45)

    def test_many_timed_effects_fit_windows_command_line_limit(self):
        source = self.dest.parent / 'long-source.mp4'
        self.ffmpeg('-f', 'lavfi', '-i', 'color=c=0x404040:s=36x64:r=30:d=15',
                    '-c:v', 'libx264', source)
        clips = (Clip('1', 'source', 0, 15000),)
        effects = tuple(self.effect(frame * 100 // 3, (frame + 1) * 100 // 3,
                                    'warm' if frame % 2 else 'cool', 50 + frame % 51)
                        for frame in range(1, 440))

        class WindowsCommandLineJob(Job):
            def run(self, cmd, **kwargs):
                # Enforce the actual CreateProcess limit even when running on Linux.
                command_line = subprocess.list2cmdline([str(arg) for arg in cmd])
                if len(command_line.encode('utf-16-le')) // 2 >= 32767:
                    raise AssertionError('Render command exceeds the Windows command line limit.')
                super().run(cmd, **kwargs)

        self.export(media={'source': Media(source, 15000)}, clips=clips, effects=effects,
                    job=WindowsCommandLineJob(log=lambda _: None))
        original, warm, cool, after = self.frame_pixels((0, 1, 2, 440))
        self.assertGreater(warm[0] - warm[2], 8)
        self.assertGreater(cool[2] - cool[0], 8)
        for pixel in (original, after):
            self.assertLess(max(pixel) - min(pixel), 4)

    def test_cut_low_fps_uses_visible_frame_with_and_without_mixer(self):
        from video_edit_project import Project
        from video_edit_preview import ScenePreview
        from PIL import Image
        from io import BytesIO
        source = self.dest.with_suffix('.mkv')
        self.ffmpeg('-f', 'lavfi', '-i', 'color=red:s=160x90:r=1:d=3', '-vf',
                    "drawbox=c=lime:t=fill:enable='gte(t,1)'", '-c:v', 'ffv1', source)
        p = Project(source.with_suffix('.json'))
        key = p.append(p.add_video(Media(source, 3000, False)))
        p.trim(key, 250, 750)
        viewer = ScenePreview()
        self.addCleanup(viewer.close)
        for t in (250, 749):
            ppm = viewer.read([(p.clips[0], next(iter(p.media.values())), t)], 320, 180, None, True)
            self.assertGreater(Image.open(BytesIO(ppm)).getpixel((160, 90))[0], 220)
        for kind in ('cuts', 'gain', 'ramp'):
            if kind == 'gain':
                p.set_audio(key, 80, False, 100, False)
            elif kind == 'ramp':
                p.set_speed(key, 50, 150)
            self.dest = source.with_name(kind+'.mp4')
            self.export(p.media, p.clips, mixer=p.mixer)
            self.assertGreater(min(rgb[0] for rgb in self.frame_pixels(range(15))), 220, kind)

    def test_cut_30fps_does_not_postpone_frames_at_fractional_microseconds(self):
        source = self.dest.with_name('alternating.mp4')
        self.ffmpeg('-f', 'lavfi', '-i', 'color=red:s=160x90:r=30:d=1', '-vf',
                    "drawbox=c=lime:t=fill:enable='eq(mod(n,2),0)'", '-c:v', 'libx264', source)
        self.export({'src': Media(source, 1000, False)}, (Clip('clip', 'src', 0, 1000),))
        colors = self.frame_pixels(range(30))
        self.assertEqual([i for i, rgb in enumerate(colors) if rgb[1] > 200], list(range(0, 30, 2)))

    def test_cut_audio_never_reads_past_out_point_when_frames_round_up(self):
        source = self.dest.with_suffix('.mkv')
        self.ffmpeg('-f', 'lavfi', '-i', 'color=red:s=160x90:r=30:d=2', '-f', 'lavfi', '-i',
                    'sine=frequency=880:sample_rate=48000:duration=2', '-af',
                    'atrim=end_sample=43200,adelay=50400S', '-c:v', 'libx264', '-c:a', 'pcm_s16le', source)
        self.export({'src': Media(source, 2000, True)}, (Clip('clip', 'src', 0, 1050),))
        self.assertAlmostEqual(self.video_duration(), 32/30, places=4)
        self.assertLess(self.peak_audio('1.000'), 10)

    def test_cut_audio_excludes_preroll_before_in_point(self):
        source = self.dest.with_suffix('.mkv')
        self.ffmpeg('-f', 'lavfi', '-i', 'color=red:s=160x90:r=30:d=2', '-f', 'lavfi', '-i',
                    'sine=frequency=880:sample_rate=48000:duration=2', '-af',
                    'atrim=end_sample=50400,apad=whole_len=96000', '-c:v', 'libx264', '-c:a', 'pcm_s16le', source)
        from video_edit_project import AudioLevel
        for i, level in enumerate((AudioLevel(), AudioLevel(80))):
            self.dest = source.with_name(f'preroll-{i}.mp4')
            self.export({'src': Media(source, 2000, True)}, (Clip('clip', 'src', 1050, 1800, audio=level),))
            self.assertLess(self.peak_audio('0'), 10)

    def test_cut_blocks_deferred_subtitles_before_writing_mp4(self):
        from video_edit_captions import Caption
        with self.assertRaisesRegex(ValueError, 'CHƯA DỊCH'):
            self.export(captions=(Caption('unfinished', 100, 600, '[CHƯA DỊCH] 你好'),))
        self.assertFalse(self.dest.exists())

    def test_short_clip_plays_one_frame_without_disrupting_adjacent_clips(self):
        clips = (Clip('1', 'landscape', 100, 500), Clip('2', 'portrait', 316, 318),
                 Clip('3', 'landscape', 1100, 1500))
        self.export(clips=clips)
        red = self.pixel('0.1', 640, 360)
        blue = self.pixel('0.4', 640, 360)
        green = self.pixel('0.433333', 640, 360)
        self.assertGreater(red[0], 210)
        self.assertGreater(blue[2], 210)
        self.assertGreater(green[1], 210)

    def test_trim_after_audio_ends_fills_the_whole_clip_with_silence(self):
        self.export(media={'source': Media(self.short_audio, 3000)},
                    clips=(Clip('1', 'source', 2000, 2500),))
        self.assertLess(self.peak_audio('0.1'), 10)
        self.assertLess(self.peak_audio('0.35'), 10)

    def test_existing_destination_and_source_are_never_overwritten(self):
        self.dest.write_bytes(b'existing')
        for dest in (self.dest, self.landscape):
            with self.subTest(dest=dest):
                original = dest.read_bytes()
                with self.assertRaises(FileExistsError):
                    self.export(dest=dest)
                self.assertEqual(dest.read_bytes(), original)

    def test_publish_does_not_overwrite_destination_created_during_render(self):
        dest = self.dest

        class CompetingJob(Job):
            def run(self, cmd, **kwargs):
                super().run(cmd, **kwargs)
                if Path(cmd[-1]).suffix == '.mp4':
                    dest.write_bytes(b'competing file')

        with self.assertRaises(FileExistsError):
            self.export(job=CompetingJob(log=lambda _: None))
        self.assertEqual(dest.read_bytes(), b'competing file')
        self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_cancel_while_rendering_cleans_temporary_files(self):
        class StopOnRender(Job):
            def run(self, cmd, **kwargs):
                if Path(cmd[0]).stem == 'ffmpeg':
                    callback = kwargs.get('line_callback')

                    def stop_on_output(line):
                        self.stop.set()
                        if callback:
                            callback(line)

                    kwargs['line_callback'] = stop_on_output
                super().run(cmd, **kwargs)

        with self.assertRaises(Cancelled):
            self.export(job=StopOnRender(log=lambda _: None))
        self.assertEqual(list(self.dest.parent.iterdir()), [])

    def test_disguised_playlist_is_rejected_and_nothing_is_published(self):
        playlist = self.dest.parent / 'playlist.mp4'
        playlist.write_text(f"ffconcat version 1.0\nfile '{self.landscape.as_posix()}'\n", encoding='utf-8')
        with self.assertRaises((ValueError, RuntimeError)):
            self.export(media={'source': Media(playlist, 2000)}, clips=(Clip('1', 'source', 0, 300),))
        self.assertEqual(list(self.dest.parent.iterdir()), [playlist])


if __name__ == '__main__':
    unittest.main()
