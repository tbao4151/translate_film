"""Desktop wiring checks for optional dubbing; speech generation is mocked."""
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import test_ui


@unittest.skipIf(getattr(test_ui.UI, '__unittest_skip__', False), 'Desktop display and FFmpeg required')
class DubUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_ui.UI.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temp.cleanup)

    setUp = test_ui.UI.setUp
    tearDown = test_ui.UI.tearDown
    cleanup_export_project = test_ui.UI.cleanup_export_project
    wait_export = test_ui.UI.wait_export

    def controls(self):
        import tkinter as tk
        from tkinter import ttk

        self.app.export_dialog(); self.app.update()
        dialog = next(w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel))
        def walk(widget):
            yield widget
            for child in widget.winfo_children(): yield from walk(child)
        widgets = list(walk(dialog))
        mode = next(w for w in widgets if isinstance(w, ttk.Combobox) and w.get().startswith('MP4'))
        audio = next((w for w in widgets if isinstance(w, ttk.Combobox) and w.get() == 'Chỉ Vietsub'), None)
        self.assertIsNotNone(audio, 'Export must default to Chỉ Vietsub')
        submit = next(w for w in widgets if isinstance(w, ttk.Button) and w.cget('text') == 'Chọn nơi lưu và xuất')
        return dialog, mode, audio, submit

    def test_default_never_checks_omnivoice(self):
        self.assertTrue(self.app.load_project(self.root/'project.json'))
        target = self.base/'plain.mp4'
        with patch('video_dub_export.installed_config') as config, patch('app.filedialog.asksaveasfilename', return_value=str(target)), patch('engine.render', return_value=target) as render, patch('app.messagebox.showinfo'):
            _, _, _, submit = self.controls()
            submit.invoke(); self.wait_export(submit)
        config.assert_not_called()
        render.assert_called_once()

    def test_opt_in_passes_reviewed_cut_timeline_and_sidecar(self):
        _, revision = self.cleanup_export_project([engine.Cue(2.5, 4.5, 'Câu mẫu')], [(1000, 2000)])
        target = revision/'dub.mp4'
        from video_dubbing import OmniVoiceConfig
        with patch('video_dub_export.installed_config', return_value=OmniVoiceConfig(Path('python'), Path('model'))), patch('video_dubbing.validate_config'), patch('video_dub_export.export_dub', return_value=target) as export, patch('app.messagebox.askyesno', return_value=True) as confirm, patch.object(self.app, 'open_path') as open_path, patch('app.messagebox.showinfo'), patch('app.messagebox.showerror') as error, patch('app.filedialog.asksaveasfilename', return_value=str(target)):
            dialog, _, audio, submit = self.controls()
            audio.current(1)
            from tkinter import ttk
            frame = dialog.winfo_children()[0]
            next(w for w in frame.winfo_children() if isinstance(w, ttk.Checkbutton) and w.cget('text') == 'Xuất kèm SRT theo timeline mới').invoke()
            submit.invoke(); self.wait_export(submit)
        error.assert_not_called()
        self.assertIn('Lồng tiếng Việt', confirm.call_args.args[1])
        open_path.assert_called_once_with(target)
        export.assert_called_once()
        self.assertEqual(export.call_args.args[2], target)
        self.assertEqual(export.call_args.kwargs['kept'], ((0, 1000, 0), (2000, 8000, 1000)))
        self.assertEqual(export.call_args.kwargs['srt_dest'], target.with_suffix('.srt'))

    def test_soft_export_disables_dubbing(self):
        self.assertTrue(self.app.load_project(self.root/'project.json'))
        dialog, mode, audio, _ = self.controls()
        audio.current(1)
        mode.current(1); mode.event_generate('<<ComboboxSelected>>'); self.app.update()
        self.assertEqual(audio.get(), 'Chỉ Vietsub')
        self.assertTrue(audio.instate(['disabled']))
        self.assertTrue(self.find_control(dialog, 'Nghe thử câu đang chọn').instate(['disabled']))

    def find_control(self, widget, text):
        from tkinter import ttk
        for child in widget.winfo_children():
            if isinstance(child, ttk.Button) and child.cget('text') == text:
                return child
            result = self.find_control(child, text)
            if result is not None:
                return result
        return None

    def speech_controls(self, widget):
        from tkinter import ttk
        for child in widget.winfo_children():
            if isinstance(child, ttk.Combobox) and child.get() == 'Tự động':
                yield child
            if isinstance(child, ttk.Spinbox) and child.get() == '1.00':
                yield child
            yield from self.speech_controls(child)

    def wait_until(self, condition):
        deadline = time.monotonic() + 4
        while not condition() and time.monotonic() < deadline:
            self.app.update()
            time.sleep(.01)
        self.assertTrue(condition())

    def test_listen_uses_selected_subtitle_and_same_options_as_export(self):
        from video_dubbing import OmniVoiceConfig
        _, revision = self.cleanup_export_project([engine.Cue(.5, 1.5, 'Câu đầu'), engine.Cue(2.5, 4.5, 'Câu chọn')], [])
        self.app.tree.selection_set('1'); self.app.select_cue()
        source = Path(self.app.active_srt)
        before = source.read_bytes()
        target = revision / 'dub.mp4'
        dialog, _, audio, submit = self.controls()
        voice, speed = self.speech_controls(dialog)
        listen = self.find_control(dialog, 'Nghe thử câu đang chọn')
        self.assertTrue(listen.instate(['disabled']))
        audio.current(1); audio.event_generate('<<ComboboxSelected>>'); self.app.update()
        self.assertIn('Nữ cao tuổi · giọng trầm', voice['values'])
        self.assertEqual(float(speed['from']), 0.70)
        self.assertEqual(float(speed['to']), 5.0)
        voice.set('Nữ cao tuổi · giọng trầm'); speed.set('5,00')
        start = threading.Event()
        release = threading.Event()
        sample = []

        def play(config, text, job, *, on_playing):
            sample.append((config, text))
            on_playing()
            start.set()
            if not release.wait(4):
                raise RuntimeError('preview stalled')

        with patch('video_dub_export.installed_config', return_value=OmniVoiceConfig(Path('python'), Path('model'))), patch('video_dubbing.validate_config'), patch('video_dubbing.listen_to_line', side_effect=play), patch('video_dub_export.export_dub', return_value=target) as export, patch('app.messagebox.askyesno', return_value=False), patch('app.messagebox.showerror') as error, patch('app.filedialog.asksaveasfilename', return_value=str(target)):
            listen.invoke()
            try:
                self.wait_until(start.is_set)
                self.assertTrue(submit.instate(['disabled']))
                self.assertEqual(sample[0][1], 'Câu chọn')
                self.assertEqual((sample[0][0].voice, sample[0][0].speed), ('female-elder', 5.0))
            finally:
                release.set()
            self.wait_until(lambda: submit.instate(['!disabled']))
            submit.invoke(); self.wait_export(submit)
        error.assert_not_called()
        self.assertEqual(export.call_args.kwargs['config'], sample[0][0])
        self.assertEqual(source.read_bytes(), before)

    def test_custom_voice_preview_and_export_share_all_traits(self):
        from tkinter import ttk
        from video_dubbing import OmniVoiceConfig

        _, revision = self.cleanup_export_project([engine.Cue(2.5, 4.5, 'Câu mẫu')], [])
        self.app.tree.selection_set('0'); self.app.select_cue()
        target = revision / 'custom.mp4'
        dialog, mode, audio, submit = self.controls()
        voice, speed = self.speech_controls(dialog)
        self.assertGreaterEqual(len(voice['values']), 30)
        self.assertIn('Tự thiết kế', voice['values'])
        audio.current(1)
        voice.set('Tự thiết kế'); self.app.update()

        def comboboxes(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Combobox): yield child
                yield from comboboxes(child)

        fields = []
        for label in ('Nam', 'Thiếu niên', 'Rất cao', 'Thì thầm'):
            field = next(w for w in comboboxes(dialog) if label in w['values'])
            self.assertTrue(field.winfo_ismapped())
            self.assertTrue(field.instate(['readonly']))
            field.set(label)
            fields.append(field)
        speed.set('1,15')
        voice.set('Nữ cao tuổi · giọng trầm'); self.app.update()
        self.assertFalse(any(field.winfo_ismapped() for field in fields))
        voice.set('Tự thiết kế'); self.app.update()
        with patch('video_dub_export.installed_config', return_value=OmniVoiceConfig(Path('python'), Path('model'))), patch('video_dubbing.validate_config'), patch('video_dubbing.listen_to_line') as play, patch('video_dub_export.export_dub', return_value=target) as export, patch('app.messagebox.askyesno', return_value=False), patch('app.messagebox.showerror') as error, patch('app.filedialog.asksaveasfilename', return_value=str(target)):
            self.find_control(dialog, 'Nghe thử câu đang chọn').invoke()
            self.wait_until(lambda: play.called and submit.instate(['!disabled']))
            preview_config, text, _ = play.call_args.args
            self.assertEqual(text, 'Câu mẫu')
            self.assertEqual((preview_config.voice, preview_config.speed), ('custom', 1.15))
            design = preview_config.design
            self.assertEqual((design.gender, design.age, design.pitch, design.style),
                             ('male', 'teenager', 'very high pitch', 'whisper'))
            mode.current(1); mode.event_generate('<<ComboboxSelected>>'); self.app.update()
            self.assertFalse(any(field.winfo_ismapped() for field in fields))
            mode.current(0); mode.event_generate('<<ComboboxSelected>>'); audio.current(1); self.app.update()
            submit.invoke(); self.wait_export(submit)
        error.assert_not_called()
        self.assertEqual(export.call_args.kwargs['config'], preview_config)

    def test_frame_preview_fits_with_voice_and_cleanup_controls(self):
        _, _ = self.cleanup_export_project([engine.Cue(2.5, 4.5, 'Câu chọn')], [(1000, 2000)])
        dialog, _, audio, _ = self.controls()
        voice, _ = self.speech_controls(dialog)
        audio.current(1); self.app.update()
        self.find_control(dialog, 'Xem trước vùng che').invoke()
        panel = next(w for w in dialog.winfo_children()[0].winfo_children() if w.winfo_class() == 'Frame')
        frame = panel.winfo_children()[0]
        self.wait_until(lambda: getattr(frame, 'image', None) is not None)
        voice.set('Tự thiết kế'); self.app.update()
        self.assertIsNone(frame.image, 'Opening the controls changes the preview size')
        self.find_control(dialog, 'Xem trước vùng che').invoke()
        self.wait_until(lambda: getattr(frame, 'image', None) is not None)
        self.assertLessEqual(frame.image.height(), frame.winfo_height())

    def test_close_dialog_cancels_audio_preview(self):
        from video_dubbing import OmniVoiceConfig
        self.assertTrue(self.app.load_project(self.root/'project.json'))
        dialog, _, audio, _ = self.controls()
        audio.current(1); audio.event_generate('<<ComboboxSelected>>'); self.app.update()
        started = threading.Event()
        stopped = threading.Event()
        survives_app_exit = []

        def play(_config, _text, job, *, on_playing):
            survives_app_exit.append(not threading.current_thread().daemon)
            started.set()
            if job.stop.wait(4):
                stopped.set()
            job.check()

        with patch('video_dub_export.installed_config', return_value=OmniVoiceConfig(Path('python'), Path('model'))), patch('video_dubbing.validate_config'), patch('video_dubbing.listen_to_line', side_effect=play), patch('app.messagebox.showerror') as error:
            listen = self.find_control(dialog, 'Nghe thử câu đang chọn')
            self.assertIsNotNone(listen)
            listen.invoke()
            self.wait_until(started.is_set)
            dialog.tk.call(dialog.protocol('WM_DELETE_WINDOW'))
            self.wait_until(stopped.is_set)
        self.assertEqual(survives_app_exit, [True], 'Application shutdown must let preview cleanup finish')
        error.assert_not_called()
