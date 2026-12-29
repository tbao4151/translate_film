"""Exercise the desktop editor with synthetic video and optional test tones."""
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(all(shutil.which(tool) for tool in ('ffmpeg', 'ffprobe')) and
                     (os.name == 'nt' or os.environ.get('DISPLAY')), 'Display and FFmpeg required')
class VideoEditUI(unittest.TestCase):
    def setUp(self):
        from app import App

        temp = tempfile.TemporaryDirectory(prefix='vietsub_edit_ui_')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = App()
        self.addCleanup(self.app.destroy)
        self.revision = self.root / 'revision'
        self.native = self.revision / 'concat-edit' / 'Vietsub' / 'sentinel.txt'
        self.native.parent.mkdir(parents=True)
        self.native.write_bytes(b'existing native project')
        self.red = self.make_video('01 · Cảnh đỏ.mp4', 'red')
        self.blue = self.make_video('02 · Cảnh xanh.mp4', 'blue')
        self.app.project = (self.revision, self.red, None)
        self.app.show('editor')
        self.app.update()

    def make_video(self, name, color, *, sound=False):
        path = self.root / name
        audio = ['-f', 'lavfi', '-i', 'sine=frequency=440:duration=2',
                 '-c:a', 'aac', '-aac_coder', 'twoloop'] if sound else []
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'color={color}:s=320x180:r=10:d=2', *audio, '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', str(path)], check=True, timeout=15)
        return path

    def use_videos_with_sound(self):
        self.red = self.make_video('Có tiếng · đỏ.mp4', 'red', sound=True)
        self.blue = self.make_video('Có tiếng · xanh.mp4', 'blue', sound=True)
        self.app.project = (self.revision, self.red, None)

    def open_editor(self):
        button = getattr(self.app, 'video_edit_button', None)
        self.assertIsNotNone(button, 'Missing separate timeline editor button')
        button.invoke()
        self.app.update()
        return self.app.video_editor

    def wait_for(self, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.update()
            if predicate():
                return
            time.sleep(.015)
        self.fail('Editor did not reach the expected state')

    def assert_preview(self, editor, position, channel):
        previous = editor.preview_image
        editor.seek(position)

        def has_color():
            image = editor.preview_image
            if not image:
                return False
            pixel = image.get(image.width() // 2, image.height() // 2)
            return pixel[channel] > 200 and sum(pixel) - pixel[channel] < 35

        self.wait_for(lambda: editor.preview_image is not previous and has_color())

    def test_voice_generate_drag_mix_undo_reopen_and_play_on_silent_video(self):
        from test_video_edit_voice import synthetic_speech
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.geometry('840x690')
        e.seek(100)
        e.caption_add.invoke()
        e.caption_text.set('Xin chào!')
        e.caption_apply.invoke()
        self.app.update()
        self.assertTrue(hasattr(e, 'voice_generate'))
        self.assertTrue(e.voice_generate.winfo_ismapped())
        with synthetic_speech():
            e.voice_generate.invoke()
            self.wait_for(lambda: e._voice_stop is None)
        self.assertEqual(len(e.project.voices), 1, e.notice.get())
        e._scroll_tracks('moveto', 1)
        x1, y1, x2, y2 = e.timeline.coords('voice')
        y = round((y1+y2)/2-e.timeline.canvasy(0))
        for action, x in [('ButtonPress-1', (x1+x2)/2), ('B1-Motion', e._x(700)),
                          ('ButtonRelease-1', e._x(700))]:
            e.timeline.event_generate(f'<{action}>', x=round(x), y=y)
        self.assertAlmostEqual(e.project.voices[0].start_ms, 500, delta=6)
        self.assertEqual(e.project.captions[0].start_ms, 100)
        e.voice_gain.set('70')
        e.voice_mute.set(True)
        e.voice_apply.invoke()
        self.assertTrue(e.project.voices[0].audio.muted)
        e.undo()
        self.assertFalse(e.project.voices[0].audio.muted)
        e.voice_gain.set('60')
        e.voice_apply.invoke()
        e.save_button.invoke()
        e.close()
        e = self.open_editor()
        self.assertEqual(e.project.voices[0].audio.gain, 60)
        with patch.dict(os.environ, {'SDL_AUDIODRIVER': 'dummy'}):
            e.seek(500)
            e.play_button.invoke()
            self.wait_for(lambda: e.position_ms > 720)
            self.assertIsNotNone(e.audio.player)
            self.assertIsNone(e.audio.poll_error())
            e.seek(0)
        e._select_caption(e.project.captions[0].id)
        e.caption_text.set('Đổi lời rồi')
        e.caption_apply.invoke()
        self.assertIn('tạo lại', e.voice_status.get().lower())
        with synthetic_speech():
            e.voice_generate.invoke()
            self.wait_for(lambda: e._voice_stop is None)
        self.assertEqual([v.text for v in e.project.voices], ['Đổi lời rồi'])
        e.voice_delete.invoke()
        self.assertFalse(e.project.voices)
        self.assertTrue(e.project.captions)

    def test_voice_batch_minimum_size_and_save_pending_voice_start(self):
        from test_video_edit_voice import synthetic_speech
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.geometry('840x690')
        e.caption_add.invoke()
        e.caption_end.set('0.8')
        e.caption_apply.invoke()
        e.seek(1000)
        e.caption_add.invoke()
        self.app.update()
        self.assertTrue(hasattr(e, 'voice_all'))

        def fits(widget):
            self.assertTrue(widget.winfo_ismapped())
            self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight())
            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())

        fits(e.voice_all)
        with synthetic_speech(), patch('tkinter.messagebox.askyesno', return_value=True):
            e.voice_all.invoke()
            self.wait_for(lambda: e._voice_stop is None)
        self.assertEqual(len(e.project.voices), 2, e.notice.get())
        fits(e.voice_apply)
        fits(e.voice_delete)
        e.voice_start.set('1,2')
        e.save_button.invoke()
        self.assertEqual(e.project.voices[1].start_ms, 1200)
        self.assertTrue(e.save_button.instate(['disabled']))
        e.undo()
        self.assertEqual(e.project.voices[1].start_ms, 1000)
        e.undo()
        self.assertFalse(e.project.voices)

    def test_voice_cancel_and_changed_caption_do_not_install_late_audio(self):
        from threading import Event
        from test_video_dub_timeline import write_pcm
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.caption_add.invoke()
        self.assertTrue(hasattr(e, 'voice_generate'))
        started, resume = Event(), Event()

        def worker(config, work, manifest, audio, count, job):
            started.set()
            resume.wait(4)
            write_pcm(audio / '000001.wav', 4800)

        with patch('video_dubbing.validate_config'), patch('video_dubbing._run_worker', worker):
            for cancel in (True, False):
                started.clear()
                resume.clear()
                e.voice_generate.invoke()
                self.wait_for(started.is_set)
                if cancel:
                    e.voice_cancel.invoke()
                else:
                    e.caption_text.set('Sửa khi đang chạy')
                    e.caption_apply.invoke()
                resume.set()
                self.wait_for(lambda: e._voice_stop is None)
                self.assertFalse(e.project.voices)
                self.assertFalse(list(self.revision.rglob('*.wav')))
        self.assertEqual(e.caption_text.get(), 'Sửa khi đang chạy')

    def test_caption_import_cancel_draft_and_edit_copy_in_real_preview(self):
        from PIL import Image
        srt = self.revision / 'edited.vi.srt'
        srt.write_text('1\n00:00:00,200 --> 00:00:01,200\nChào bạn!', 'utf-8')
        original = srt.read_bytes()
        self.app.active_srt = srt
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        self.assertTrue(hasattr(e, 'caption_import'))
        self.app.dirty = True
        with patch('tkinter.messagebox.askyesnocancel', return_value=None):
            e.caption_import.invoke()
        self.assertFalse(e.project.captions)
        self.app.dirty = False
        e.geometry('840x690')
        e.caption_import.invoke()
        self.app.update()
        self.assertEqual(e.caption_text.get(), 'Chào bạn!')
        self.assertTrue(e.caption_apply.winfo_ismapped())
        self.assertTrue(e.timeline.find_withtag('caption'))
        e.caption_text.set('Hẹn gặp lại!')
        e.caption_start.set('0,500')
        e.caption_end.set('1.500')
        e.caption_apply.invoke()
        copy = e.project.captions
        self.assertEqual((copy[0].start_ms, copy[0].end_ms, copy[0].text), (500, 1500, 'Hẹn gặp lại!'))
        for ms, visible in [(499, False), (500, True), (1499, True), (1500, False)]:
            self.assert_preview(e, ms, 0)
            image = Image.open(BytesIO(e.tk.call(str(e.preview_image), 'data', '-format', 'png')))
            band = image.crop((0, image.height * 2 // 3, image.width, image.height))
            self.assertEqual(band.getchannel('G').getextrema()[1] > 170, visible)
        e.save_button.invoke()
        with patch('tkinter.messagebox.askyesno', return_value=False):
            e.caption_import.invoke()
        self.assertEqual(e.project.captions, copy)
        e.close()
        e = self.open_editor()
        self.assertEqual(e.project.captions, copy)
        self.assertEqual(srt.read_bytes(), original)

    def test_caption_lane_drag_undo_and_save_pending_text(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        self.assertTrue(hasattr(e, 'caption_add'))
        e.seek(500)
        e.caption_add.invoke()
        e.caption_text.set('Đây là bản thử.')
        e.caption_end.set('1.000')
        e.save_button.invoke()
        self.app.update()
        before = e.project.captions
        self.assertEqual(before[0].text, 'Đây là bản thử.')
        e._scroll_tracks('moveto', 1)
        x1, y1, x2, y2 = e.timeline.coords('caption')
        y = round((y1+y2)/2-e.timeline.canvasy(0))
        for action, x in [('ButtonPress-1', (x1+x2)/2), ('B1-Motion', e._x(1050)), ('ButtonRelease-1', e._x(1050))]:
            e.timeline.event_generate(f'<{action}>', x=round(x), y=y)
        self.assertAlmostEqual(e.project.captions[0].start_ms, 800, delta=6)
        self.assertFalse(e.save_button.instate(['disabled']))
        e.undo_button.invoke()
        self.assertEqual(e.project.captions, before)
        self.assertTrue(e.save_button.instate(['disabled']))
        e.caption_delete.invoke()
        self.assertFalse(e.project.captions)

    def test_speed_ramp_maps_tk_preview_marker_and_split(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        self.assertTrue(hasattr(e, 'speed_button'))
        e.speed_start.set('50')
        e.speed_end.set('150')
        e.speed_button.invoke()
        e.seek(1000)
        e.key_button.invoke()
        self.assertEqual(e.project.clips[0].keyframes[0].time, 750)
        self.assertAlmostEqual(e.timeline.coords('keyframe')[0]+5, e._x(1000), delta=1)
        e.split_button.invoke()
        self.assertEqual(e.project.clips[1].in_ms, 750)
        self.assertEqual(e._selected()[0], 1000)
        self.assert_preview(e, 1200, 0)
        e.speed_start.set('200')
        e.speed_end.set('200')
        e.speed_button.invoke()
        self.assertEqual(e.project.duration_ms, 1625)

    def test_speed_tab_and_edge_at_minimum_size(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.geometry('840x690')
        e.inspector_tabs.select(5)
        self.app.update()
        self.assertTrue(e.speed_button.winfo_ismapped())
        self.assertGreaterEqual(e.inspector_tabs.winfo_width(), e.inspector_tabs.winfo_reqwidth())
        e.speed_start.set(200)
        e.speed_end.set(200)
        e.speed_button.invoke()
        edge, target = (round(e._x(ms))-3 for ms in (1000, 600))
        e.timeline.event_generate('<ButtonPress-1>', x=edge, y=64)
        e.timeline.event_generate('<B1-Motion>', x=target, y=64)
        e.timeline.event_generate('<ButtonRelease-1>', x=target, y=64)
        self.assertAlmostEqual(e.project.clips[0].out_ms, 1200, delta=12)
        self.assertAlmostEqual(e.project.duration_ms, 600, delta=6)

    def test_slow_transition_uses_timeline_clock_in_preview(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.import_paths((self.blue,))
        self.wait_for(lambda: len(e.project.media) == 2)
        e.append_button.invoke()
        e.transition_kind.current(1)
        e.transition_ms.set('600')
        e.transition_button.invoke()
        self.assertTrue(hasattr(e, 'speed_button'))
        e.speed_start.set('50')
        e.speed_end.set('50')
        e.speed_button.invoke()
        e.seek(1700)
        self.wait_for(lambda: e.preview_image and not e._preview_busy and not e._request)
        red, _, blue = e.preview_image.get(60, 60)
        self.assertAlmostEqual(red, 127, delta=10)
        self.assertAlmostEqual(blue, 127, delta=10)

    def test_transition_overlap_real_preview_and_undo(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.import_paths((self.blue,))
        self.wait_for(lambda: len(e.project.media) == 2)
        e.append_button.invoke()
        self.assertTrue(hasattr(e, 'transition_button'))
        e.transition_kind.current(1)
        e.transition_ms.set('600')
        e.transition_button.invoke()
        self.assertEqual(e.project.duration_ms, 3400)
        self.assertTrue(e.timeline.find_withtag('transition'))
        self.assert_preview(e, 1300, 0)
        e.seek(1700)
        self.wait_for(lambda: not e._preview_busy and not e._request)
        r, g, b = e.preview_image.get(60, 60)
        self.assertTrue(110 < r < 145 and 110 < b < 145 and g < 20)
        e.transition_kind.current(2)
        e.transition_button.invoke()
        e.seek(1700)
        self.wait_for(lambda: not e._preview_busy and not e._request)
        self.assertGreater(e.preview_image.get(40, 60)[0], 200)
        self.assertGreater(e.preview_image.get(e.preview_image.width()-40, 60)[2], 200)
        e.undo()
        e.undo()
        self.assertEqual(e.project.duration_ms, 4000)

    def test_keyframe_buttons_drive_real_preview(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        self.assertTrue(hasattr(e, 'key_button'))
        e.key_button.invoke()
        e.seek(1000)
        e.transform_vars[3].set(0)
        e.key_button.invoke()
        e.seek(500)
        self.wait_for(lambda: not e._preview_busy and e.preview_image)
        self.assertAlmostEqual(e.preview_image.get(80, 80)[0], 127, delta=10)
        self.assertEqual(len(e.timeline.find_withtag('keyframe')), 2)
        e.seek(1000)
        e.drop_key_button.invoke()
        self.assert_preview(e, 500, 0)

    def test_still_preview_reuses_pixels_but_refreshes_file_effect_size_and_opacity(self):
        from dataclasses import replace
        from PIL import Image
        from video_edit_preview import ScenePreview
        from video_edit_project import Clip, Media
        source = self.root / 'nhãn.png'
        Image.new('RGB', (160, 90), 'red').save(source)
        media = Media(source, 5000, False, True)
        clip = Clip('layer', 'image', 0, 5000, track_index=1)
        decoder = ScenePreview()
        self.addCleanup(decoder.close)
        reads = []
        original = Image.open

        def record_read(path, *args, **kwargs):
            if path == source:
                reads.append(path)
            return original(path, *args, **kwargs)

        def frame(item, size=320):
            layers = [(item, media, 500), (replace(item, id='second', track_index=2, x=0), media, 750)]
            return original(BytesIO(decoder.read(layers, size, 360, None, True)))

        with patch.object(Image, 'open', record_read):
            self.assertEqual(frame(clip).getpixel((240, 90)), (255, 0, 0))
            self.assertEqual(frame(replace(clip, opacity=50)).getpixel((240, 90)), (128, 0, 0))
            self.assertEqual(len(reads), 1, 'Four paints of one unmodified PNG should only open it once')
            self.assertEqual(frame(replace(clip, scale=30)).getpixel((245, 90)), (0, 0, 0))
            self.assertEqual(frame(clip, 640).getpixel((530, 100)), (255, 0, 0))
            mono = frame(replace(clip, effect='mono')).getpixel((240, 90))
            self.assertLess(max(mono)-min(mono), 5)
            Image.new('RGB', (320, 180), 'blue').save(source)
            self.assertEqual(frame(clip).getpixel((240, 90)), (0, 0, 255))
            source.unlink()
            with self.assertRaises(FileNotFoundError):
                frame(clip)

    def test_preview_alpha_movie_keeps_lower_layer_through_mono_and_opacity(self):
        from PIL import Image
        from video_edit_project import Clip, Media
        from video_edit_preview import ScenePreview
        path = self.root / 'alpha.mov'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=blue@0.5:s=160x90:d=1,format=argb', '-c:v', 'qtrle', str(path)], check=True)
        viewer = ScenePreview()
        self.addCleanup(viewer.close)
        for effect, opacity in [('none', 100), ('mono', 50)]:
            layers = [(Clip('a', 'red', 0, 1000), Media(self.red, 2000), 100),
                      (Clip('b', 'blue', 0, 1000, track_index=1, opacity=opacity, effect=effect), Media(path, 1000), 100)]
            rgb = Image.open(BytesIO(viewer.read(layers, 320, 180, None, True))).getpixel((160, 90))
            if effect == 'none':
                self.assertAlmostEqual(rgb[0], 127, delta=6)
                self.assertAlmostEqual(rgb[2], 127, delta=6)
            else:
                self.assertAlmostEqual(rgb[0]-rgb[2], 190, delta=8)

    def test_preview_releases_sources_on_return_to_simple_and_empty(self):
        from video_edit_preview import ScenePreview
        from video_edit_project import Clip, Media
        viewer = ScenePreview()
        self.addCleanup(viewer.close)
        layers = [(Clip('a', 'red', 0, 1000), Media(self.red, 2000), 100),
                  (Clip('b', 'blue', 0, 1000, track_index=1), Media(self.blue, 2000), 100)]
        viewer.read(layers, 320, 180, None, True)
        old = [decoder.file for decoder in viewer.decoders.values()]
        viewer.read(layers[:1], 320, 180, None, False)
        self.assertTrue(all(f.closed for f in old))
        self.assertEqual(len(viewer.decoders), 1)
        viewer.close()
        files = []
        read = ScenePreview.read

        def observe(scene, *args, **kwargs):
            result = read(scene, *args, **kwargs)
            files.extend(d.file for d in scene.decoders.values() if d.file)
            return result

        with patch.object(ScenePreview, 'read', observe):
            e = self.open_editor()
            self.wait_for(lambda: files and e.preview_image and not e._preview_busy)
            e.remove_button.invoke()
            self.wait_for(lambda: all(f.closed for f in files), timeout=2)
        self.assertIsNone(e.preview_image)

    def test_pending_trim_does_not_erase_layer_or_keyframe_input(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.seek(500)
        e.out_time.set('1.700')
        e.inspector_tabs.select(3)
        for var, value in zip(e.transform_vars, (25, 30, 75, 80)):
            var.set(value)
        with patch('tkinter.messagebox.askyesnocancel', return_value=None):
            e.transform_button.invoke()
        self.assertEqual(e.project.clips[0].out_ms, 2000)
        self.assertEqual(e.transform_vars[0].get(), '25')
        with patch('tkinter.messagebox.askyesnocancel', return_value=True):
            e.transform_button.invoke()
        clip = e.project.clips[0]
        self.assertEqual((clip.out_ms, clip.x, clip.y, clip.scale, clip.opacity), (1700, 25, 30, 75, 80))
        e.in_time.set('0.200')
        e.transform_vars[0].set(65)
        e.transform_vars[3].set(45)
        with patch('tkinter.messagebox.askyesnocancel', return_value=True):
            e.key_button.invoke()
        key, = e.project.clips[0].keyframes
        self.assertEqual((key.time, key.x, key.y, key.opacity), (700, 65, 30, 45))

    def test_overlay_at_cursor_preview_drag_delete_and_undo(self):
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        self.assertTrue(hasattr(e, 'layer_button'), 'Missing add layer action')
        e.import_paths((self.blue,))
        self.wait_for(lambda: len(e.project.media) == 2)
        e.seek(400)
        e.layer_button.invoke()
        self.assertEqual(e.project.duration_ms, 2400)
        self.assertTrue(e.timeline.find_withtag('V2'))
        self.assert_preview(e, 399, 0)
        self.assert_preview(e, 400, 2)
        self.assertGreater(e.preview_image.get(5, 5)[0], 200)
        canvas = e.timeline
        x = round(e._x(800))
        canvas.event_generate('<ButtonPress-1>', x=x, y=60)
        canvas.event_generate('<B1-Motion>', x=round(e._x(1000)), y=60)
        canvas.event_generate('<ButtonRelease-1>', x=round(e._x(1000)), y=60)
        self.assertAlmostEqual(e.project.clips[-1].start_ms, 600, delta=5)
        e.remove_button.invoke()
        self.assertEqual(len(e.project.clips), 1)
        e.undo()
        self.assert_preview(e, 900, 2)
        e.save()
        e.destroy()
        self.assert_preview(self.open_editor(), 500, 0)

    def test_two_clips_preview_join_edit_save_and_reopen_without_touching_sources(self):
        original = [path.read_bytes() for path in (self.red, self.blue, self.native)]
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        self.assertTrue(self.app.concat_button.winfo_ismapped())
        self.app.video_edit_button.invoke()
        self.assertIs(self.app.video_editor, editor)
        editor.import_paths((self.blue,))
        self.wait_for(lambda: len(editor.media_list.get_children()) == 2)
        editor.append_button.invoke()
        self.assertEqual(editor.project.duration_ms, 4000)
        self.assert_preview(editor, 1999, 0)
        self.assert_preview(editor, 2000, 2)

        editor.seek(2600)
        editor.split_button.invoke()
        self.assertEqual([c.in_ms for c in editor.project.clips], [0, 0, 600])
        editor.out_time.set('1.800')
        editor.trim_button.invoke()
        editor.left_button.invoke()
        self.assertEqual([c.in_ms for c in editor.project.clips], [0, 600, 0])
        self.assertEqual(editor.project.duration_ms, 3800)
        editor.undo_button.invoke()
        self.assertEqual([c.in_ms for c in editor.project.clips], [0, 0, 600])
        editor.save_button.invoke()
        editor.close()

        reopened = self.open_editor()
        self.assertEqual([(c.in_ms, c.out_ms) for c in reopened.project.clips],
                         [(0, 2000), (0, 600), (600, 1800)])
        self.assert_preview(reopened, 2600, 2)
        self.assertEqual([path.read_bytes() for path in (self.red, self.blue, self.native)], original)

    def test_cancel_closing_does_not_discard_unsaved_timeline(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=None):
            self.assertFalse(editor.close())
        self.assertTrue(editor.winfo_exists())
        self.assertFalse((self.revision / 'video-edit' / 'timeline.json').exists())

    def test_opening_another_revision_does_not_edit_previous_revision(self):
        first = self.open_editor()
        self.wait_for(lambda: len(first.project.clips) == 1)
        revision = self.root / 'another-revision'
        self.app.project = (revision, self.blue, None)
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=None):
            self.assertIs(self.open_editor(), first)
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=True):
            second = self.open_editor()
        self.assertIsNot(second, first)
        self.wait_for(lambda: len(second.project.clips) == 1)
        self.assert_preview(second, 0, 2)
        self.assertTrue((self.revision / 'video-edit' / 'timeline.json').is_file())
        self.assertFalse((revision / 'video-edit' / 'timeline.json').exists())

    def test_saving_applies_trim_text_without_requiring_a_second_button(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.save_button.invoke()
        editor.out_time.set('1.250')
        editor.save_button.invoke()
        self.assertTrue(editor.close())
        reopened = self.open_editor()
        self.assertEqual(reopened.project.clips[0].out_ms, 1250)

    def test_rotated_video_previews_in_portrait(self):
        rotated = self.root / 'Portrait.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-display_rotation', '90', '-i', str(self.red),
                        '-c', 'copy', str(rotated)], check=True, timeout=15)
        self.app.project = (self.revision, rotated, None)
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        self.assert_preview(editor, 100, 0)
        self.assertGreater(editor.preview_image.height(), editor.preview_image.width())

    def test_slow_import_does_not_block_timeline_window(self):
        import threading
        from video_edit_project import engine

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        started, release = threading.Event(), threading.Event()
        probe = engine.probe_info

        def slow_probe(path, **options):
            started.set()
            release.wait(.7)
            return probe(path, **options)

        with patch.object(engine, 'probe_info', side_effect=slow_probe):
            try:
                editor.import_paths((self.blue,))
                self.wait_for(started.is_set)
                self.assertEqual(len(editor.media_list.get_children()), 1)
                editor.seek(1000)
                self.assertEqual(editor.position_ms, 1000)
            finally:
                release.set()
            self.wait_for(lambda: len(editor.media_list.get_children()) == 2)

    def test_close_releases_preview_video_for_renaming(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        self.assert_preview(editor, 100, 0)
        editor.seek(0)
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=False):
            self.assertTrue(editor.close())
        renamed = self.red.with_name('renamed.mp4')
        self.red.rename(renamed)
        self.assertTrue(renamed.is_file())

    def test_drag_changes_order_only_when_released_on_another_clip(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.import_paths((self.blue,))
        self.wait_for(lambda: len(editor.media_list.get_children()) == 2)
        editor.append_button.invoke()
        self.app.update()
        canvas = editor.timeline
        width = canvas.winfo_width()
        left, right = width // 4, 3 * width // 4
        before = editor.project.clips

        def drag(end_y):
            canvas.event_generate('<ButtonPress-1>', x=left, y=60)
            canvas.event_generate('<B1-Motion>', x=right, y=end_y)
            canvas.event_generate('<ButtonRelease-1>', x=right, y=end_y)
            self.app.update()

        drag(15)
        self.assertEqual(editor.project.clips, before)
        drag(60)
        self.assertEqual(editor.project.clips, before[::-1])

    def test_drag_out_edge_trims_without_moving_clips_and_undoes_once(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(1000)
        editor.split_button.invoke()
        editor.seek(500)
        editor._refresh()
        self.app.update()
        canvas = editor.timeline
        edge = round(editor._x(1000))
        target = round(editor._x(600))
        canvas.event_generate('<ButtonPress-1>', x=edge - 3, y=64)
        canvas.event_generate('<B1-Motion>', x=target - 3, y=64)
        self.assertEqual(editor.project.clips[0].out_ms, 1000)
        canvas.event_generate('<ButtonRelease-1>', x=target - 3, y=64)
        self.assertEqual([c.in_ms for c in editor.project.clips], [0, 1000])
        self.assertAlmostEqual(editor.project.clips[0].out_ms, 600, delta=5)
        self.assertAlmostEqual(editor.project.duration_ms, 1600, delta=5)
        editor.undo_button.invoke()
        self.assertEqual([(c.in_ms, c.out_ms) for c in editor.project.clips], [(0, 1000), (1000, 2000)])

    def test_drag_in_edge_previews_and_can_be_cancelled_without_committing(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        self.assert_preview(editor, 800, 0)
        self.app.update()
        original = editor.preview_image
        canvas = editor.timeline
        edge, target = (round(editor._x(ms)) + 3 for ms in (0, 500))
        canvas.event_generate('<ButtonPress-1>', x=edge, y=64)
        canvas.event_generate('<B1-Motion>', x=target, y=64)
        self.wait_for(lambda: editor.preview_image is not original and editor.preview_image is not None)
        canvas.event_generate('<ButtonRelease-1>', x=target, y=15)
        self.assertEqual(editor.project.clips[0].in_ms, 0)
        self.assertEqual(editor.position_ms, 800)
        canvas.event_generate('<ButtonPress-1>', x=edge, y=64)
        canvas.event_generate('<B1-Motion>', x=target, y=64)
        canvas.event_generate('<ButtonRelease-1>', x=target, y=64)
        self.assertAlmostEqual(editor.project.clips[0].in_ms, 500, delta=5)
        self.assertEqual(editor.project.clips[0].out_ms, 2000)

    def test_escape_consumes_held_drag_until_release(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(800)
        canvas = editor.timeline
        edge = round(editor._x(0)) + 3
        canvas.event_generate('<ButtonPress-1>', x=edge, y=64)
        canvas.event_generate('<B1-Motion>', x=edge + 100, y=64)
        canvas.focus_force()
        self.app.update()
        canvas.event_generate('<KeyPress-Escape>')
        canvas.event_generate('<B1-Motion>', x=edge + 150, y=64)
        canvas.event_generate('<ButtonRelease-1>', x=edge + 150, y=64)
        self.assertEqual(editor.position_ms, 800)
        self.assertEqual(editor.project.clips[0].in_ms, 0)

    def test_edge_drag_released_beyond_canvas_does_not_commit(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        canvas = editor.timeline
        edge = round(editor._x(2000)) - 3
        canvas.event_generate('<ButtonPress-1>', x=edge, y=64)
        canvas.event_generate('<B1-Motion>', x=edge - 150, y=64)
        canvas.event_generate('<ButtonRelease-1>', x=-1, y=64)
        self.assertEqual(editor.project.clips[0].out_ms, 2000)

    def test_applying_pending_trim_consumes_edge_gesture_on_old_layout(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(1000)
        editor.split_button.invoke()
        editor.left_button.invoke()
        editor.out_time.set('1.600')
        canvas = editor.timeline
        edge = round(editor._x(1000)) - 3
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=True):
            canvas.event_generate('<ButtonPress-1>', x=edge, y=64)
            canvas.event_generate('<B1-Motion>', x=edge - 120, y=64)
            canvas.event_generate('<ButtonRelease-1>', x=edge - 120, y=64)
        self.assertEqual([(c.in_ms, c.out_ms) for c in editor.project.clips], [(1000, 1600), (0, 1000)])
        self.assertEqual(editor.position_ms, 0)

    def test_timed_effect_moves_and_trims_without_touching_video(self):
        from video_edit_ui import FX_TOP

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(200)
        editor.add_timed_effect('mono')
        editor.fx_start.set('0.200')
        editor.fx_end.set('0.900')
        editor.fx_apply.invoke()
        initial = editor.project.effects[0]
        original_clips = editor.project.clips
        self.assertEqual((initial.start_ms, initial.end_ms), (200, 900))
        self.app.update()
        canvas = editor.timeline
        lane = FX_TOP + 12
        center = round(editor._x(550))
        dx = round(editor._px_per_ms * 400)
        canvas.event_generate('<ButtonPress-1>', x=center, y=lane)
        canvas.event_generate('<B1-Motion>', x=center + dx, y=lane)
        self.assertEqual(editor.project.effects, (initial,))
        canvas.event_generate('<ButtonRelease-1>', x=center + dx, y=lane)
        moved = editor.project.effects[0]
        self.assertAlmostEqual(moved.start_ms, 600, delta=5)
        self.assertEqual(moved.end_ms - moved.start_ms, 700)
        edge = round(editor._x(moved.end_ms)) - 3
        delta = round(editor._px_per_ms * 300)
        canvas.event_generate('<ButtonPress-1>', x=edge, y=lane)
        canvas.event_generate('<B1-Motion>', x=edge - delta, y=lane)
        canvas.event_generate('<ButtonRelease-1>', x=edge - delta, y=lane)
        self.assertAlmostEqual(editor.project.effects[0].end_ms, 1000, delta=5)
        self.assertEqual(editor.project.clips, original_clips)
        editor.undo_button.invoke()
        self.assertEqual(editor.project.effects, (moved,))
        editor.undo_button.invoke()
        self.assertEqual(editor.project.effects, (initial,))

    def test_save_persists_typed_fx_times_and_close_prompts(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(200)
        editor.add_fx_button.invoke()
        self.assertTrue(editor.save())
        editor.fx_end.set('1.100')
        self.assertFalse(editor.save_button.instate(['disabled']))
        editor.save_button.invoke()
        self.assertEqual(editor.project.effects[0].end_ms, 1100)
        editor.fx_end.set('1.400')
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=None):
            self.assertFalse(editor.close())
        self.assertEqual(editor.project.effects[0].end_ms, 1100)
        self.assertEqual(editor.fx_end.get(), '1.400')

    def test_add_fx_keeps_requested_playhead_after_applying_pending_times(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(100)
        editor.add_timed_effect('mono')
        editor.seek(1200)
        editor.fx_end.set('0.600')
        with patch('video_edit_ui.messagebox.askyesnocancel', return_value=True):
            editor.add_timed_effect('warm')
        self.assertEqual([(b.start_ms, b.end_ms) for b in editor.project.effects],
                         [(100, 600), (1200, 2000)])
        self.assertEqual(editor.position_ms, 1200)

    def test_fx_hit_test_prefers_real_interval_over_tiny_neighbor_padding(self):
        from types import SimpleNamespace
        from video_edit_ui import FX_TOP

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.project.add_effect(1, 3, 'mono')
        warm = editor.project.add_effect(3, 6, 'warm')
        with patch.object(editor, '_x', side_effect=lambda ms: 100 + ms / 4):
            block = editor._fx_under_pointer(SimpleNamespace(x=101, y=FX_TOP + 1))
        self.assertIsNotNone(block)
        self.assertEqual(block.id, warm)

    def test_fx_time_entries_require_a_selected_block(self):
        from tkinter import ttk

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        entries = [widget for widget in editor.fx_label.master.winfo_children()
                   if isinstance(widget, ttk.Entry)]
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(entry.instate(['disabled']) for entry in entries))
        editor.add_timed_effect('mono')
        self.assertTrue(all(entry.instate(['!disabled']) for entry in entries))
        editor.fx_delete.invoke()
        self.assertTrue(all(entry.instate(['disabled']) for entry in entries))

    def test_undo_cancels_fx_drag_even_without_saved_undo_history(self):
        from video_edit_ui import FX_TOP

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.add_timed_effect('mono')
        editor.fx_end.set('0.500')
        self.assertTrue(editor.save())
        self.assertTrue(editor.close())
        editor = self.open_editor()
        before = editor.project.effects
        canvas = editor.timeline
        x, y = round(editor._x(250)), FX_TOP + 12
        dest = round(editor._x(900))
        canvas.event_generate('<ButtonPress-1>', x=x, y=y)
        canvas.event_generate('<B1-Motion>', x=dest, y=y)
        self.assertIsNotNone(editor._block_drag)
        editor.undo()
        canvas.event_generate('<ButtonRelease-1>', x=dest, y=y)
        self.assertEqual(editor.project.effects, before)

    def test_moving_fx_previews_inside_draft_without_moving_playhead(self):
        from video_edit_ui import FX_TOP

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.add_timed_effect('mono')
        editor.fx_end.set('0.500')
        editor.fx_apply.invoke()
        canvas = editor.timeline
        x, y = round(editor._x(250)), FX_TOP + 12
        dest = round(editor._x(900))
        canvas.event_generate('<ButtonPress-1>', x=x, y=y)
        position = editor.position_ms
        with patch.object(editor, '_send_preview'):
            canvas.event_generate('<B1-Motion>', x=dest, y=y)
        draft = editor._block_drag
        self.assertGreater(draft.start_ms, position)
        self.assertEqual(editor.position_ms, position)
        self.assertEqual(editor._request[2], draft.start_ms)
        self.assertEqual(editor._request[-1], ('mono', 100))
        editor._cancel_timeline_drag()

    def test_overlapping_effect_drag_stays_on_last_valid_range(self):
        from video_edit_ui import FX_TOP

        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(200)
        editor.add_timed_effect('mono')
        editor.fx_end.set('0.600')
        editor.fx_apply.invoke()
        editor.seek(800)
        editor.add_timed_effect('warm')
        self.app.update()
        before = editor.project.effects
        canvas = editor.timeline
        x, y = round(editor._x(400)), FX_TOP + 12
        dx = round(editor._px_per_ms * 600)
        canvas.event_generate('<ButtonPress-1>', x=x, y=y)
        canvas.event_generate('<B1-Motion>', x=x + dx, y=y)
        canvas.event_generate('<ButtonRelease-1>', x=x + dx, y=y)
        self.assertEqual(editor.project.effects[1], before[1])
        self.assertAlmostEqual(editor.project.effects[0].end_ms, 800, delta=5)
        editor.undo_button.invoke()
        self.assertEqual(editor.project.effects, before)

    def test_timed_effect_changes_preview_only_inside_range_and_exports(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.seek(400)
        self.assertTrue(callable(getattr(editor, 'add_timed_effect', None)))
        editor.add_timed_effect('mono')
        editor.fx_end.set('1.200')
        editor.fx_apply.invoke()
        self.assert_preview(editor, 399, 0)
        previous = editor.preview_image
        editor.seek(400)

        def spread():
            image = editor.preview_image
            if image and image is not previous:
                rgb = image.get(image.width() // 2, image.height() // 2)
                return max(rgb) - min(rgb) if max(rgb) > 30 else None
            return None

        self.wait_for(lambda: (value := spread()) is not None and value < 8)
        editor.effect_strength_text.set('45')
        editor.effect_apply.invoke()
        self.assertEqual(editor.project.effects[0].strength, 45)
        self.assertEqual(editor.project.clips[0].effect, 'none')
        self.wait_for(lambda: (value := spread()) is not None and 65 < value < 180)
        self.assert_preview(editor, 1200, 0)
        target = self.root / 'timed.mp4'
        editor.start_export(target)
        self.wait_for(lambda: target.is_file() and editor.export_button.cget('text') == 'Xuất MP4', timeout=25)
        from video_edit_preview import PreviewDecoder

        decoder = PreviewDecoder()
        self.addCleanup(decoder.close)
        inside = decoder.read(target, 800, 32, 18)[-3:]
        outside = decoder.read(target, 1400, 32, 18)[-3:]
        self.assertTrue(65 < max(inside) - min(inside) < 180)
        self.assertGreater(outside[0] - max(outside[1:]), 200)
        self.assertTrue(editor.save())
        self.assertTrue(editor.close())
        reopened = self.open_editor()
        self.assertEqual([(b.start_ms, b.end_ms, b.strength) for b in reopened.project.effects], [(400, 1200, 45)])

    def test_clip_effect_changes_preview_and_survives_reopen(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        self.assert_preview(editor, 100, 0)
        editor.effect_buttons['mono'].invoke()
        self.assertEqual(editor.project.clips[0].effect, 'mono')
        editor.save_button.invoke()
        self.assertTrue(editor.close())
        reopened = self.open_editor()
        self.assertEqual(reopened.project.clips[0].effect, 'mono')
        self.wait_for(lambda: reopened.preview_image is not None)
        image = reopened.preview_image
        pixel = image.get(image.width() // 2, image.height() // 2)
        self.assertGreater(min(pixel), 30)
        self.assertLess(max(pixel) - min(pixel), 8)
        reopened.effect_buttons['warm'].invoke()
        reopened.undo_button.invoke()
        self.assertEqual(reopened.project.clips[0].effect, 'mono')

    def test_export_button_renders_the_current_clip_effect(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.effect_buttons['mono'].invoke()
        target = self.root / 'timeline.mp4'
        with patch('video_edit_ui.filedialog.asksaveasfilename', return_value=str(target)):
            editor.export_button.invoke()
        self.wait_for(lambda: target.is_file() and editor.export_button.cget('text') == 'Xuất MP4', timeout=20)
        self.assertFalse((self.revision / 'video-edit' / 'timeline.json').exists())
        from video_edit_preview import PreviewDecoder

        decoder = PreviewDecoder()
        self.addCleanup(decoder.close)
        pixel = decoder.read(target, 500, 32, 18)[-3:]
        self.assertGreater(min(pixel), 30)
        self.assertLess(max(pixel) - min(pixel), 8)

    def test_strength_slider_live_preview_and_one_undo_for_a_drag(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.inspector_tabs.select(1)
        editor.effect_buttons['mono'].invoke()

        def spread():
            image = editor.preview_image
            if image is None:
                return None
            pixel = image.get(image.width() // 2, image.height() // 2)
            return max(pixel) - min(pixel) if max(pixel) > 30 else None

        self.wait_for(lambda: (value := spread()) is not None and value < 8)
        scale = editor.effect_scale
        x, y = scale.coords(100)
        scale.event_generate('<ButtonPress-1>', x=x, y=y)
        for level in (75, 50, 25):
            target, _ = scale.coords(level)
            scale.event_generate('<B1-Motion>', x=target, y=y)
            self.app.update()
        self.assertLessEqual(abs(scale.get() - 25), 2)
        self.assertEqual(editor.project.clips[0].effect_strength, 100)

        def has_color():
            image = editor.preview_image
            if image:
                r, g, b = image.get(image.width() // 2, image.height() // 2)
                return r - max(g, b) > 130
            return False

        self.wait_for(has_color)
        scale.event_generate('<ButtonRelease-1>', x=target, y=y)
        self.assertEqual(editor.project.clips[0].effect_strength, scale.get())
        editor.undo_button.invoke()
        self.assertEqual(editor.project.clips[0].effect_strength, 100)

    def test_exact_strength_entry_saves_without_changing_other_clip(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.append_button.invoke()
        editor.inspector_tabs.select(1)
        editor.effect_buttons['blur'].invoke()
        editor.effect_strength_text.set('37')
        editor.effect_apply.invoke()
        self.assertEqual(editor.effect_scale.get(), 37)
        editor.effect_strength_text.set('101')
        editor.effect_apply.invoke()
        self.assertEqual(editor.effect_scale.get(), 37)
        self.assertEqual(editor.effect_strength_text.get(), '37')
        editor.save_button.invoke()
        self.assertTrue(editor.close())
        reopened = self.open_editor()
        self.assertEqual([(c.effect, c.effect_strength) for c in reopened.project.clips],
                         [('none', 100), ('blur', 37)])

    def test_pane_dividers_resize_library_inspector_and_timeline(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        horizontally = editor.workspace_split
        vertically = editor.timeline_split
        library, viewer, inspector = [editor.nametowidget(p) for p in horizontally.panes()]
        _, timeline = [editor.nametowidget(p) for p in vertically.panes()]

        def drag(pane, index, dx, dy):
            x, y = pane.sash_coord(index)
            x += 3
            y += 3
            pane.event_generate('<ButtonPress-1>', x=x, y=y)
            pane.event_generate('<B1-Motion>', x=x + dx, y=y + dy)
            pane.event_generate('<ButtonRelease-1>', x=x + dx, y=y + dy)
            self.app.update()

        initial_library, initial_inspector = library.winfo_width(), inspector.winfo_width()
        initial_height = timeline.winfo_height()
        drag(horizontally, 0, 36, 0)
        drag(horizontally, 1, -36, 0)
        drag(vertically, 0, 0, -46)
        self.assertGreater(library.winfo_width(), initial_library + 20)
        self.assertGreater(inspector.winfo_width(), initial_inspector + 20)
        self.assertGreater(timeline.winfo_height(), initial_height + 25)
        self.assertGreater(viewer.winfo_width(), 250)

    def test_trim_and_strength_controls_remain_visible_at_minimum_workspace_height(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        width, height = editor.minsize()
        editor.geometry(f'{width}x{height}')
        self.app.update()
        self.assertTrue(editor.saved_label.winfo_ismapped())
        from video_edit_ui import FX_BOTTOM
        self.assertGreater(editor.timeline.winfo_height(), FX_BOTTOM)
        pane = editor.timeline_split
        x, y = pane.sash_coord(0)
        pane.sash_place(0, x, y - 500)
        self.app.update()
        for control in (editor.in_entry, editor.out_entry, editor.trim_button):
            self.assertTrue(control.winfo_ismapped())
            self.assertGreaterEqual(control.winfo_height(), 20)
        editor.effect_buttons['mono'].invoke()
        editor.inspector_tabs.select(1)
        self.app.update()
        self.assertTrue(editor.effect_scale.winfo_ismapped())
        self.assertGreaterEqual(editor.effect_scale.winfo_height(), 20)

    def test_transport_keeps_the_full_clock_visible_at_minimum_width(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        width, height = editor.minsize()
        editor.geometry(f'{width}x{height}')
        self.app.update()
        clock = next(widget for widget in editor.play_button.master.winfo_children()
                     if widget.winfo_class() == 'Label' and str(widget.cget('textvariable')) == str(editor.clock))
        self.assertTrue(clock.winfo_ismapped())
        self.assertGreaterEqual(clock.winfo_width(), clock.winfo_reqwidth())
        self.assertTrue(editor.audio_button.winfo_ismapped())
        self.assertTrue(editor.play_button.winfo_ismapped())

    def test_undo_cancels_current_strength_drag_without_applying_to_prior_effect(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.inspector_tabs.select(1)
        editor.effect_buttons['mono'].invoke()
        editor.effect_buttons['blur'].invoke()
        self.app.update()
        scale = editor.effect_scale
        x, y = scale.coords(100)
        target, _ = scale.coords(30)
        scale.event_generate('<ButtonPress-1>', x=x, y=y)
        scale.event_generate('<B1-Motion>', x=target, y=y)
        editor.undo_button.invoke()
        scale.event_generate('<B1-Motion>', x=target - 5, y=y)
        scale.event_generate('<ButtonRelease-1>', x=target - 5, y=y)
        self.assertEqual((editor.project.clips[0].effect, editor.project.clips[0].effect_strength), ('mono', 100))
        self.assertEqual(scale.get(), 100)

    def test_strength_entry_undo_shortcut_does_not_undo_timeline(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.inspector_tabs.select(1)
        editor.effect_buttons['mono'].invoke()
        editor.effect_entry.focus_force()
        editor.effect_strength_text.set('42')
        self.app.update()
        editor.effect_entry.event_generate('<Control-z>')
        self.assertEqual(editor.project.clips[0].effect, 'mono')

    def test_secondary_mouse_buttons_do_not_modify_strength(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.inspector_tabs.select(1)
        editor.effect_buttons['mono'].invoke()
        self.app.update()
        scale = editor.effect_scale
        x, y = scale.coords(100)
        target, _ = scale.coords(35)
        for button in (2, 3):
            scale.event_generate(f'<ButtonPress-{button}>', x=x, y=y)
            scale.event_generate(f'<B{button}-Motion>', x=target, y=y)
            scale.event_generate(f'<ButtonRelease-{button}>', x=target, y=y)
            self.assertEqual(editor.project.clips[0].effect_strength, 100)

    def test_audio_follows_trimmed_clips_and_stops_on_seek(self):
        self.use_videos_with_sound()
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.import_paths((self.blue,))
        self.wait_for(lambda: len(editor.project.media) == 2)
        editor.append_button.invoke()
        a, b = editor.project.clips
        editor.project.trim(a.id, 500, 1200)
        editor.project.trim(b.id, 400, 1500)
        editor.seek(470)
        with patch.object(editor.audio, 'play') as play, patch.object(editor.audio, 'stop') as stop:
            editor.toggle_play()
            play.assert_called_once_with(self.red.resolve(), 970, 230)
            self.wait_for(lambda: play.call_count == 2)
            path, start, duration = play.call_args.args
            self.assertEqual(path, self.blue.resolve())
            self.assertGreaterEqual(start, 400)
            self.assertLess(start, 580)
            self.assertEqual(start + duration, 1500)
            editor.seek(0)
            self.assertFalse(editor.playing)
            self.assertTrue(stop.called)

    def test_mixer_controls_persist_without_monitor_mute(self):
        self.use_videos_with_sound()
        e = self.open_editor()
        self.wait_for(lambda: e.project.clips)
        e.import_paths((self.blue,))
        self.wait_for(lambda: len(e.project.media) == 2)
        e.seek(350)
        e.layer_button.invoke()
        e.save()
        self.assertTrue(hasattr(e, 'apply_mix_button'))
        e.inspector_tabs.select(4)
        e.clip_gain.set('70')
        e.track_gain.set('120')
        e.track_mute.set(True)
        e.apply_mix_button.invoke()
        self.assertTrue(e.project.mixer[1].muted)
        self.assertTrue(e.save_button.instate(['!disabled']))
        e.undo()
        self.assertFalse(e.track_mute.get())
        e.track_gain.set('60')
        e.apply_mix_button.invoke()
        e.save()
        e.audio_button.invoke()
        self.assertTrue(e.save_button.instate(['disabled']))
        e.destroy()
        e = self.open_editor()
        self.assertEqual(e.project.mixer[1].gain, 60)
        self.assertFalse(e._audio_muted)
        with patch.dict(os.environ, {'SDL_AUDIODRIVER': 'dummy'}):
            e.play_button.invoke()
            self.wait_for(lambda: e.position_ms > 500)
            self.assertIsNotNone(e.audio.player)
            self.assertIsNone(e.audio.poll_error())
            e.seek(500)
            self.assertIsNone(e.audio.player)

    def test_muting_while_playing_stops_audio_without_pausing_picture(self):
        self.app.project = (self.revision, self.make_video('Có tiếng.mp4', 'red', sound=True), None)
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        with patch.object(editor.audio, 'play') as play, patch.object(editor.audio, 'stop') as stop:
            editor.toggle_play()
            editor.audio_button.invoke()
            self.assertTrue(editor.playing)
            self.assertTrue(stop.called)
            self.wait_for(lambda: editor.position_ms >= 150)
            self.assertEqual(play.call_count, 1)
            editor.audio_button.invoke()
            self.assertEqual(play.call_count, 2)
            self.assertGreaterEqual(play.call_args.args[1], 150)

    def _start_controlled_audio(self):
        self.app.project = (self.revision, self.make_video('Tín hiệu thử.mp4', 'red', sound=True), None)
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)

        # Freeze only the editor's clock; Tk, the decoder thread and wait_for still run.
        clock = self.enterContext(patch('video_edit_ui.time')).monotonic
        clock.return_value = 0.0
        decoder = Mock(spec=subprocess.Popen, stdout=BytesIO())
        player = Mock(spec=subprocess.Popen, stdout=None)
        decoder.poll.return_value = player.poll.return_value = None
        self.enterContext(patch('video_edit_audio.shutil')).which.return_value = 'ffplay'
        processes = self.enterContext(patch('video_edit_audio.subprocess', wraps=subprocess))
        processes.Popen.side_effect = (decoder, player)

        editor.play_button.invoke()
        clock.return_value = 0.25
        self.wait_for(lambda: editor.position_ms == 250)
        self.assertTrue(editor.playing)
        self.assertIs(editor.audio.decoder, decoder)
        self.assertIs(editor.audio.player, player)
        decoder.kill.assert_not_called()
        player.kill.assert_not_called()
        return editor, clock, decoder, player

    def test_audio_processes_stop_when_editor_pauses(self):
        editor, clock, decoder, player = self._start_controlled_audio()
        editor.play_button.invoke()
        self.assertFalse(editor.playing)
        self.assertEqual(editor.position_ms, 250)
        self.assertIsNone(editor.audio.player)
        self.assertIsNone(editor.audio.decoder)
        for process in (player, decoder):
            process.kill.assert_called_once()
            process.wait.assert_called_once()

    def test_audio_player_error_reports_failure_without_pausing_picture(self):
        editor, clock, decoder, player = self._start_controlled_audio()
        self.assertNotIn('Không phát được tiếng', editor.notice.get())
        # The player fails independently, before the editor has stopped either child.
        player.poll.return_value = 23
        self.wait_for(lambda: 'Không phát được tiếng' in editor.notice.get())
        self.assertTrue(editor.playing)
        self.assertIsNone(editor.audio.player)
        self.assertIsNone(editor.audio.decoder)
        decoder.kill.assert_called_once()
        decoder.wait.assert_called_once()
        player.wait.assert_called_once()

        position_at_notice = editor.position_ms
        clock.return_value = 0.5
        self.wait_for(lambda: position_at_notice < editor.position_ms < editor.project.duration_ms)
        self.assertTrue(editor.playing)
        self.assertIsNone(editor.audio.player)
        editor.play_button.invoke()
        self.assertFalse(editor.playing)

    def test_play_crosses_join_and_stops_at_end(self):
        editor = self.open_editor()
        self.wait_for(lambda: len(editor.project.clips) == 1)
        editor.import_paths((self.blue,))
        self.wait_for(lambda: len(editor.media_list.get_children()) == 2)
        editor.append_button.invoke()
        editor.seek(1920)
        editor.play_button.invoke()
        self.wait_for(lambda: editor.position_ms >= 2100)
        self.assertTrue(editor.playing)
        self.wait_for(lambda: not editor.playing)
        self.assertEqual(editor.position_ms, 4000)
        self.assert_preview(editor, 4000, 2)
