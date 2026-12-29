"""Desktop integration tests. Linux: xvfb-run -a python -m unittest -v test_ui."""
import os, shutil, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import engine
from test_engine import FakeTranslator, OllamaTags

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe') and (os.name=='nt' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')),'Desktop display and FFmpeg required')
class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='avs_ui_'); cls.base=Path(cls.temp.name)
        os.environ['VIETSUB_DATA']=str(cls.base/'prefs')
        import app
        app.DATA=cls.base/'prefs'; cls.app_module=app
        cls.video=cls.base/'phim mau.mp4'; j=engine.Job(lambda _:None); j.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=0x24304e:s=640x360:r=12:d=8','-c:v','libx264','-pix_fmt','yuv420p',cls.video],quiet=True)
        src=cls.base/'source.srt'; engine.write_srt(src,[engine.Cue(.2,2,'你好'),engine.Cue(2.5,4,'陆总'),engine.Cue(4.5,6,'温棠')]); cls.settings=engine.Settings(str(cls.base/'output'),source_srt=str(src)); cls.root=engine.process_video(cls.video,cls.settings,j,translator_factory=FakeTranslator)
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()
    def setUp(self): self.app=self.app_module.App(); self.app.update()
    def tearDown(self):
        import gc

        self.app.destroy()
        self.app=None
        # Dispose any Tk callback cycles before a later test's worker triggers GC.
        gc.collect()
    def test_project_credit_is_visible(self):
        from tkinter import ttk

        def visible_labels(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Label) and child.winfo_ismapped():
                    yield child.cget('text')
                yield from visible_labels(child)

        self.assertIn('cre: NVTBao & Vmnghia', list(visible_labels(self.app)))

    def test_navigation_minimum_layout(self):
        self.app.geometry('1040x720'); self.app.update()
        for key in self.app.pages:
            self.app.show(key); self.app.update(); self.assertTrue(self.app.pages[key].winfo_ismapped()); self.assertTrue(self.app.cancel.winfo_ismapped()); self.assertLessEqual(self.app.cancel.winfo_rooty()+self.app.cancel.winfo_height(),self.app.winfo_rooty()+self.app.winfo_height())
    def test_edit_filter_save_reopen(self):
        a=self.app; self.assertTrue(a.load_project(self.root/'project.json')); a.update(); self.assertEqual(len(a.cues),3); self.assertEqual(a.selected,0); self.assertIn('你好',a.orig.get('1.0','end'))
        a.edit.delete('1.0','end'); a.edit.insert('1.0','Xin chào Ôn Đường.'); a.tree.selection_set('1'); a.select_cue(); a.update(); self.assertEqual(a.cues[0].text,'Xin chào Ôn Đường.'); self.assertTrue(a.dirty); self.assertTrue(a.save_edits()); self.assertFalse(a.dirty)
        a.search.set('Ôn Đường'); a.update(); self.assertEqual(a.tree.get_children(),('0',)); a.search.set(''); a.update(); self.assertTrue(a.load_project(self.root/'project.json')); self.assertEqual(a.cues[0].text,'Xin chào Ôn Đường.'); a.update(); self.assertEqual(a.selected,0)
        a.show('projects'); a.update(); self.assertEqual(len(a.projects.get_children()),1)
    def test_preview_and_worker_completion(self):
        a=self.app; a.load_project(self.root/'project.json'); a.update(); a.preview_cue(); deadline=time.monotonic()+10
        while a.preview_image is None and time.monotonic()<deadline: a.update(); time.sleep(.03)
        self.assertIsNotNone(a.preview_image)
        a.launch(lambda j:'Thông tin mẫu','inspect'); deadline=time.monotonic()+4
        while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.03)
        self.assertIsNone(a.worker); self.assertEqual(a.info.get(),'Thông tin mẫu'); self.assertFalse(a.start.instate(['disabled']))
    def test_youtube_error_offers_local_video_without_changing_subtitle_settings(self):
        a=self.app; url='https://youtu.be/XeRUKsAiDS4'; a.source.set(url)
        a.v['allow_youtube'].set(True); a.v['translator'].set('ollama'); a.v['font_size'].set('46')
        before=a.settings()
        with patch('engine.Job.run',side_effect=RuntimeError('ERROR: HTTP Error 503: Service Unavailable')) as run, \
             patch('engine.preflight'),patch.object(a,'save_preferences'),patch('app.messagebox.showerror') as error:
            a.start_job(); deadline=time.monotonic()+5
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker); self.assertEqual(a.active_page,'new'); self.assertEqual(run.call_count,2)
            error.assert_not_called()
        def buttons(widget):
            from tkinter import ttk
            if isinstance(widget,ttk.Button) and widget.cget('text')=='Chọn video đã tải': yield widget
            for child in widget.winfo_children(): yield from buttons(child)
        button=next(buttons(a)); self.assertTrue(button.winfo_ismapped())
        with patch('app.filedialog.askopenfilename',return_value=''): button.invoke()
        self.assertEqual(a.source.get(),url); self.assertTrue(button.winfo_ismapped())
        with patch('app.filedialog.askopenfilename',return_value=str(self.video)): button.invoke()
        a.update(); self.assertEqual(Path(a.source.get()),self.video); self.assertFalse(button.winfo_ismapped())
        self.assertEqual(a.settings(),engine.dc.replace(before,allow_youtube=False)); self.assertIsNone(a.worker)
    def test_youtube_restriction_reports_reason_without_offering_fallback(self):
        a=self.app; a.source.set('https://youtu.be/XeRUKsAiDS4'); a.v['allow_youtube'].set(True)
        with patch('engine.Job.run',side_effect=RuntimeError('ERROR: [youtube] Private video')) as run, \
             patch('engine.preflight'),patch.object(a,'save_preferences'),patch('app.messagebox.showerror') as error:
            a.start_job(); deadline=time.monotonic()+5
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker); self.assertEqual(run.call_count,1)
            self.assertIn('riêng tư',error.call_args.args[1]); self.assertEqual(a.active_page,'log')
    def test_context_and_export_controls(self):
        a=self.app; a.load_project(self.root/'project.json'); a.update()
        before=a.settings(); a.retranslate_context(); a.update(); after=a.settings()
        self.assertEqual(after.translator,'ollama'); self.assertEqual(after.mode,'srt'); self.assertEqual(after.whisper_model,before.whisper_model); self.assertEqual(after.chunk_minutes,before.chunk_minutes); self.assertEqual(after.source_srt,before.source_srt)
        a.show('editor'); a.v['cover_bottom'].set('0'); a.export_dialog(); a.update()
        import tkinter as tk
        from tkinter import ttk
        d=next(x for x in a.winfo_children() if isinstance(x,tk.Toplevel)); self.assertEqual(d.title(),'Xuất video')
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        spin=next(w for w in walk(d) if isinstance(w,ttk.Spinbox)); self.assertEqual(spin.get(),'0')
        self.assertTrue(spin.instate(['disabled']))
        self.assertFalse(next(w for w in walk(d) if isinstance(w,ttk.Checkbutton) and
                              w.cget('text')=='Bật dải đen cố định ở đáy').instate(['selected']))
        button=next(w for w in walk(d) if isinstance(w,ttk.Button) and w.cget('text')=='Xem trước vùng che'); button.invoke()
        deadline=time.monotonic()+10
        while not any(getattr(w,'image',None) for w in walk(d)) and time.monotonic()<deadline: a.update(); time.sleep(.03)
        self.assertTrue(any(getattr(w,'image',None) for w in walk(d))); a.tk.call(d.protocol('WM_DELETE_WINDOW')); a.update()
        self.assertFalse(d.winfo_exists())
    def cleanup_export_project(self, cues, cuts=(), *, visual=False):
        from dataclasses import replace
        from video_cleanup_plan import Item, PlanStore, Rect

        temp=tempfile.TemporaryDirectory(dir=self.base); self.addCleanup(temp.cleanup)
        revision=Path(temp.name); source=revision/'auto.vi.srt'; project=revision/'project.json'
        engine.write_srt(source,cues)
        meta=engine.load_json(self.root/'project.json')
        engine.save_json(project,{**meta,'revision':str(revision),'vi':str(source)})
        self.assertTrue(self.app.load_project(project)); self.app.v['cover_bottom'].set('0'); self.app.update()
        store=PlanStore(revision,self.video,round(meta['duration']*1000),engine.project_lock)
        items=[Item(f'cut-{i}','ad',start,end,'Cảnh mẫu',start,None,'approved','cut') for i,(start,end) in enumerate(cuts)]
        if visual: items.append(Item('visual','text',0,500,'Vùng mẫu',0,Rect(.1,.2,.3,.1),'approved','cover'))
        store.update(0,lambda plan:replace(plan,items=tuple(items)))
        return store, revision

    def cleanup_export_controls(self):
        import tkinter as tk
        from tkinter import ttk

        a=self.app; a.export_dialog(); a.update()
        d=next((w for w in a.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=='Xuất video'),None)
        self.assertIsNotNone(d,'Dialog must allow cleanup to remove fully cut untranslated cues')
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        widgets=list(walk(d))
        checks={w.cget('text'):w for w in widgets if isinstance(w,ttk.Checkbutton)}
        self.assertIn('Áp dụng kế hoạch làm sạch đã duyệt',checks)
        submit=next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')=='Chọn nơi lưu và xuất')
        return d, checks, next(w for w in widgets if isinstance(w,ttk.Combobox)), submit

    def wait_export(self,submit):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            self.app.update()
            if self.app.worker is None and (not submit.winfo_exists() or not submit.instate(['disabled'])): return
            time.sleep(.02)
        self.fail('Export dialog or worker did not settle')

    def test_cleanup_export_snapshot_changed(self):
        from dataclasses import replace
        from video_cleanup_plan import Item

        store,revision=self.cleanup_export_project([engine.Cue(.2,1.4,'Câu mẫu')],[(1000,2000)])
        with patch('app.messagebox.askyesno',return_value=True),patch('app.messagebox.showerror') as error:
            d,_,_,submit=self.cleanup_export_controls()
            def change_plan(**kwargs):
                item=Item('new-cut','ad',3000,4000,'Đoạn tổng hợp khác',3000,None,'approved','cut')
                store.update(1,lambda plan:replace(plan,items=(*plan.items,item)))
                return str(revision/'snapshot.mp4')
            with patch('app.filedialog.asksaveasfilename',side_effect=change_plan) as picker,patch('video_cleanup_render.render_cleanup') as render,patch('engine.render') as legacy:
                submit.invoke(); self.wait_export(submit)
                picker.assert_called_once()
                render.assert_not_called(); legacy.assert_not_called()
            error.assert_called_once(); self.assertIn('xác nhận lại',error.call_args.args[1])
            self.assertTrue(d.winfo_exists()); self.app.tk.call(d.protocol('WM_DELETE_WINDOW'))

    def test_cleanup_export_mode_and_cover_choice(self):
        _,revision=self.cleanup_export_project([engine.Cue(.2,1.4,'Câu mẫu')],visual=True)
        target=revision/'sample.mp4'
        with patch('app.messagebox.askyesno',return_value=True),patch('app.messagebox.showinfo'),patch('app.messagebox.showerror') as error,patch('app.filedialog.asksaveasfilename',return_value=str(target)) as picker:
            _,checks,mode,submit=self.cleanup_export_controls()
            self.assertTrue(checks['Áp dụng kế hoạch làm sạch đã duyệt'].instate(['selected']))
            with patch('video_cleanup_render.render_cleanup',return_value=target) as render,patch('engine.render',return_value=target) as legacy:
                mode.current(1); submit.invoke(); self.wait_export(submit)
                error.assert_called_once(); self.assertIn('MP4',error.call_args.args[1]); error.reset_mock()
                picker.assert_not_called(); render.assert_not_called(); legacy.assert_not_called()
                mode.current(0); submit.invoke(); self.wait_export(submit)
                legacy.assert_not_called(); render.assert_called_once(); self.assertEqual(render.call_args.args[3].cover_bottom,0)
                self.assertEqual(self.app.v['cover_bottom'].get(),'0')
                self.assertEqual(render.call_args.kwargs['expected'].revision,1)
                _,checks,_,submit=self.cleanup_export_controls()
                checks['Bật dải đen cố định ở đáy'].invoke(); submit.invoke(); self.wait_export(submit)
                self.assertEqual(render.call_args.args[3].cover_bottom,16)
                self.assertEqual(self.app.v['cover_bottom'].get(),'0')
                _,checks,_,submit=self.cleanup_export_controls()
                checks['Áp dụng kế hoạch làm sạch đã duyệt'].invoke(); submit.invoke(); self.wait_export(submit)
                legacy.assert_called_once(); self.assertEqual(legacy.call_args.args[3].cover_bottom,0)
                self.assertEqual(render.call_count,2)
            error.assert_not_called()

    def test_cleanup_export_reports_partial_cues(self):
        cues=[engine.Cue(.5,1.5,'Câu đầu'),engine.Cue(1.5,2,'[CHƯA DỊCH] 待翻译'),engine.Cue(3,4,'Câu giữa'),engine.Cue(4.5,5.5,'Câu cuối')]
        _,revision=self.cleanup_export_project(cues,[(1000,2500),(5000,6000)])
        target=revision/'partial.mp4'
        with patch('app.messagebox.askyesno',return_value=True) as confirm,patch('app.messagebox.showinfo'),patch('app.messagebox.showwarning') as warn,patch('app.messagebox.showerror') as error,patch('app.filedialog.asksaveasfilename',return_value=str(target)):
            _,checks,_,submit=self.cleanup_export_controls()
            checks['Áp dụng kế hoạch làm sạch đã duyệt'].invoke()
            submit.invoke(); self.wait_export(submit)
            warn.assert_called_once(); self.assertIn('[CHƯA DỊCH]',warn.call_args.args[1])
            checks['Áp dụng kế hoạch làm sạch đã duyệt'].invoke()
            checks['Xuất kèm SRT theo timeline mới'].invoke()
            with patch('video_cleanup_render.render_cleanup',return_value=target) as render:
                submit.invoke(); self.wait_export(submit)
                confirm.assert_called_once()
                message=confirm.call_args.args[1]
                self.assertIn('1, 4',message); self.assertIn('2 đoạn',message); self.assertIn('2,500',message)
                self.assertEqual(render.call_args.kwargs['expected'].partial_cues,(1,4))
                self.assertEqual(render.call_args.kwargs['srt_dest'],target.with_suffix('.srt'))
            error.assert_not_called()
            self.assertEqual(engine.read_srt(revision/'auto.vi.srt'),cues)
            self.assertFalse((revision/'edited.vi.srt').exists())

    def test_cleanup_export_all_cues_removed(self):
        _,revision=self.cleanup_export_project([engine.Cue(1.1,1.9,'[CHƯA DỊCH] 待翻译')],[(1000,2000)])
        target=revision/'empty.mp4'
        with patch('app.messagebox.askyesno',return_value=True) as confirm,patch('app.messagebox.showinfo'),patch('app.messagebox.showwarning'),patch('app.messagebox.showerror') as error,patch('app.filedialog.asksaveasfilename',return_value=str(target)):
            _,checks,_,submit=self.cleanup_export_controls()
            checks['Xuất kèm SRT theo timeline mới'].invoke()
            with patch('video_cleanup_render.render_cleanup',return_value=target) as render:
                submit.invoke(); self.wait_export(submit)
                confirm.assert_called_once(); self.assertIn('không gắn phụ đề',confirm.call_args.args[1])
                render.assert_called_once(); self.assertIsNone(render.call_args.kwargs['srt_dest'])
            error.assert_not_called()

    def test_missing_ollama_model_opens_installed_choices_without_switching_model(self):
        from tkinter import ttk

        import tkinter as tk
        a=self.app; a.source.set(str(self.video)); a.v['ollama_model'].set('qwen2.5:7b')
        a.preset.set('OCR + Whisper · Ollama'); a.apply_preset(); before=a.settings()
        a.show('settings'); a.update()
        canvas=next(w for w in a.pages['settings'].winfo_children() if isinstance(w,tk.Canvas))
        canvas.yview_moveto(1); a.show('new')
        with patch('http.client.HTTPConnection') as connect, patch.object(a,'save_preferences'), \
             patch('engine.importlib.util.find_spec',return_value=object()):
            connect.return_value.getresponse.return_value=OllamaTags('qwen2.5:3b')
            a.start_job(); deadline=time.monotonic()+4
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
        self.assertIsNone(a.worker)
        self.assertEqual(a.active_page,'settings')
        self.assertEqual(canvas.yview()[0],0)
        self.assertEqual(a.settings(),before)
        self.assertIn('ollama pull qwen2.5:7b',a.status.get())

        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        model=next(w for w in walk(a.pages['settings']) if isinstance(w,ttk.Combobox)
                   and str(w.cget('textvariable'))==str(a.v['ollama_model']))
        self.assertEqual(model.cget('values'),('qwen2.5:3b',))
        model.current(0)
        self.assertEqual(a.settings(),engine.dc.replace(before,ollama_model='qwen2.5:3b'))

    def test_ollama_catalog_refresh_keeps_setting_when_no_models_are_installed(self):
        from tkinter import ttk

        a=self.app; a.show('settings'); a.v['ollama_model'].set('qwen2.5:7b')

        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        refresh=next((w for w in walk(a.pages['settings']) if isinstance(w,ttk.Button)
                      and w.cget('text')=='Kiểm tra model đã tải'),None)
        self.assertIsNotNone(refresh)
        with patch('http.client.HTTPConnection') as connect:
            http=connect.return_value
            http.getresponse.side_effect=[OllamaTags('qwen2.5:3b'),OllamaTags()]
            for _ in range(2):
                refresh.invoke(); deadline=time.monotonic()+4
                while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
                self.assertIsNone(a.worker)
        model=next(w for w in walk(a.pages['settings']) if isinstance(w,ttk.Combobox)
                   and str(w.cget('textvariable'))==str(a.v['ollama_model']))
        self.assertFalse(model.cget('values'))
        self.assertEqual(a.v['ollama_model'].get(),'qwen2.5:7b')
        self.assertIn('ollama pull qwen2.5:7b',a.status.get())

    def test_ollama_recovery_can_explicitly_select_local_nllb(self):
        a=self.app
        a.v['translator'].set('ollama'); a.v['review_mode'].set('auto'); a.v['grouping'].set('ai')
        a.v['ollama_model'].set('qwen2.5:7b'); a.cloud_translate.set(True)
        a.use_nllb_without_ollama()
        result=a.settings()
        self.assertFalse(a.cloud_translate.get())
        self.assertEqual((result.translator,result.review_mode,result.grouping),('nllb','off','smart'))
        self.assertEqual(result.ollama_model,'qwen2.5:7b')
        self.assertEqual(a.active_page,'new')

    def test_primary_video_editor_opens_native_concat_project_not_browser(self):
        from tkinter import ttk

        a=self.app; _,root=self.cleanup_export_project([engine.Cue(.2,1.9,'Lời Việt')],[])
        before=a.active_srt.read_bytes(); native=root/'Native'
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        button=next((w for w in walk(a.pages['editor']) if isinstance(w,ttk.Button)
                     and w.cget('text')=='Biên tập video · Concat'),None)
        self.assertIsNotNone(button,'The main video editor must be Concat, not the old browser editor')
        executable=root/'concat.exe'
        with patch('app.filedialog.askopenfilename') as choose, \
             patch('editor_handoff.ensure_concat_runtime',return_value=executable,create=True), \
             patch('editor_handoff.prepare_concat_project',return_value=native) as prepare, \
             patch('editor_handoff.launch_editor') as launch, patch('app.webbrowser.open') as browser:
            button.invoke()
            deadline=time.monotonic()+4
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker)
        choose.assert_not_called()
        self.assertEqual(prepare.call_args.args[:4],(executable,a.project[1],a.active_srt,a.project[0]))
        self.assertEqual(launch.call_args.args,('concat',executable))
        self.assertFalse(any('CapCap' in w.cget('text') for w in walk(a.pages['editor']) if isinstance(w,ttk.Button)))
        self.assertEqual(launch.call_args.kwargs,{'concat_project':native})
        browser.assert_not_called()
        self.assertEqual(a.active_srt.read_bytes(),before)

    def test_add_voice_opens_same_native_timeline_for_selected_subtitle(self):
        import tkinter as tk
        from tkinter import ttk

        a=self.app; _,root=self.cleanup_export_project([
            engine.Cue(.2,1.2,'Câu một'), engine.Cue(1.4,2.0,'Câu hai')],[])
        a.tree.selection_set('0','1'); a.update()
        a.from_time.set('0.2004')
        from video_dubbing import OmniVoiceConfig
        executable=root/'concat.exe'; native=root/'Native'; config=OmniVoiceConfig(root/'python.exe',root/'model')
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        button=next((w for w in walk(a.pages['editor']) if isinstance(w,ttk.Button)
                     and w.cget('text')=='Thêm giọng Việt vào timeline'),None)
        self.assertIsNotNone(button,'The selected saved SRT cue must be available to the native audio workflow')
        before=a.active_srt.read_bytes()
        with patch('app.messagebox.askyesnocancel',return_value=True), \
             patch('app.messagebox.showerror') as error, \
             patch('video_dub_export.installed_config',return_value=config), \
             patch('video_dubbing.validate_config'), \
             patch('editor_handoff.ensure_concat_runtime',return_value=executable), \
             patch('editor_handoff.prepare_concat_project',return_value=native), \
             patch('editor_handoff.add_concat_dubbing',return_value=1) as add, \
             patch('editor_handoff.launch_editor') as launch:
            button.invoke()
            error.assert_not_called()
            dialog=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
            next(w for w in walk(dialog) if isinstance(w,ttk.Radiobutton)
                 and w.cget('text')=='Chỉ các câu đang chọn (2)').invoke()
            submit=next(w for w in walk(dialog) if isinstance(w,ttk.Button)
                        and w.cget('text')=='Tạo và mở Concat')
            submit.invoke()
            deadline=time.monotonic()+4
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker)
        self.assertEqual(add.call_args.args[:5],(executable,native,a.active_srt,(0,1),config))
        self.assertEqual(launch.call_args.kwargs,{'concat_project':native})
        self.assertEqual(a.active_srt.read_bytes(),before)

    def test_concat_rejects_untranslated_cues_before_seeding_and_allows_retry(self):
        from tkinter import Toplevel
        from tkinter.ttk import Button
        from video_dubbing import OmniVoiceConfig

        a=self.app; _,root=self.cleanup_export_project([
            engine.Cue(.2,1.2,'Câu một'),engine.Cue(1.4,2.0,'[CHƯA DỊCH] Câu hai')],[])
        config=OmniVoiceConfig(root/'python.exe',root/'model')
        native=root/'concat-edit'/'Vietsub'

        def seed(*args,**kwargs):
            native.mkdir(parents=True)
            return native

        def submit():
            def widgets(w):
                yield w
                for child in w.winfo_children(): yield from widgets(child)
            a.concat_dub_button.invoke()
            dialog=next(w for w in a.winfo_children() if isinstance(w,Toplevel))
            next(w for w in widgets(dialog) if isinstance(w,Button)
                 and w.cget('text')=='Tạo và mở Concat').invoke()
            deadline=time.monotonic()+4
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker)
            if dialog.winfo_exists(): dialog.destroy()

        with patch('app.messagebox.showerror') as error, \
             patch('video_dub_export.installed_config',return_value=config), \
             patch('video_dubbing.validate_config'), \
             patch('editor_handoff.ensure_concat_runtime',return_value=root/'concat.exe'), \
             patch('editor_handoff.prepare_concat_project',side_effect=seed), \
             patch('editor_handoff.add_concat_dubbing',return_value=2) as add, \
             patch('editor_handoff.launch_editor'):
            submit()
            self.assertFalse(native.parent.exists(),'Rejected first attempt must not leave a native project')
            self.assertIn('CHƯA DỊCH',str(error.call_args))
            a.cues[1]=engine.Cue(1.4,2.0,'Đã dịch câu hai')
            engine.write_srt(a.active_srt,a.cues)
            submit()
            self.assertTrue(native.is_dir())
            self.assertEqual(add.call_args.args[3],(0,1))

    def test_concat_defaults_to_all_cues_and_can_hear_sample_before_submitting(self):
        import tkinter as tk
        from tkinter import ttk
        from video_dubbing import OmniVoiceConfig

        a=self.app; _,root=self.cleanup_export_project([
            engine.Cue(.2,1.2,'Câu một'), engine.Cue(1.4,2.0,'Câu hai')],[])
        a.tree.selection_set('0'); a.update()
        config=OmniVoiceConfig(root/'python.exe',root/'model')
        def buttons(w):
            if isinstance(w,ttk.Button): yield w.cget('text'),w
            for child in w.winfo_children(): yield from buttons(child)
        with patch('video_dub_export.installed_config',return_value=config), \
             patch('video_dubbing.validate_config'), \
             patch('video_dubbing.listen_to_voice_sample') as listen, \
             patch('editor_handoff.ensure_concat_runtime',return_value=root/'concat.exe'), \
             patch('editor_handoff.prepare_concat_project',return_value=root/'Native'), \
             patch('editor_handoff.add_concat_dubbing',return_value=2) as add, \
             patch('editor_handoff.launch_editor'):
            a.concat_dub_button.invoke()
            d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
            actions=dict(buttons(d)); submit=actions['Tạo và mở Concat']
            actions['Nghe mẫu giọng'].invoke()
            self.assertTrue(submit.instate(['disabled']))
            deadline=time.monotonic()+4
            while submit.instate(['disabled']) and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertFalse(submit.instate(['disabled']))
            submit.invoke()
            deadline=time.monotonic()+4
            while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertIsNone(a.worker)
        self.assertEqual(listen.call_args.args[0],config)
        self.assertEqual(add.call_args.args[3],(0,1))

    def test_concat_audition_does_not_show_error_queued_before_stop(self):
        import tkinter as tk
        from tkinter import ttk
        from types import SimpleNamespace
        from video_dubbing import OmniVoiceConfig

        a=self.app; _,root=self.cleanup_export_project([engine.Cue(.2,1.2,'Câu một')],[])
        config=OmniVoiceConfig(root/'python.exe',root/'model')

        def buttons(w):
            if isinstance(w,ttk.Button): yield w.cget('text'),w
            for child in w.winfo_children(): yield from buttons(child)

        # Queue the worker's failure before stopping, without letting Tk poll it yet.
        with patch('video_dub_export.installed_config',return_value=config), \
             patch('video_dubbing.listen_to_voice_sample',side_effect=RuntimeError('Lỗi nghe mẫu')), \
             patch('app.threading.Thread',side_effect=lambda *,target: SimpleNamespace(start=target)), \
             patch('app.messagebox.showerror') as error:
            a.concat_dub_button.invoke()
            d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
            actions=dict(buttons(d)); audition=actions['Nghe mẫu giọng']; submit=actions['Tạo và mở Concat']
            audition.invoke()
            self.assertEqual(audition.cget('text'),'Dừng nghe')
            audition.invoke()
            deadline=time.monotonic()+4
            while submit.instate(['disabled']) and time.monotonic()<deadline: a.update(); time.sleep(.02)
            self.assertFalse(submit.instate(['disabled']))
            self.assertEqual(audition.cget('text'),'Nghe mẫu giọng')
        error.assert_not_called()

    def test_hybrid_preset_and_ocr_preview(self):
        import tkinter as tk
        a=self.app; a.source.set(str(self.video)); a.preset.set('OCR + Whisper · Ollama'); a.apply_preset()
        s=a.settings(); self.assertEqual((s.source_mode,s.grouping,s.review_mode,s.ocr_device),('hybrid','smart','auto','auto'))
        self.assertEqual(s.source_srt,''); a.v['cover_bottom'].set('0'); a.apply_ocr_mask(); self.assertEqual(a.v['cover_bottom'].get(),'16')
        a.show('settings'); a.show_ocr_preview(); a.update()
        d=next(x for x in a.winfo_children() if isinstance(x,tk.Toplevel)); self.assertEqual(d.title(),'Xem vùng OCR')
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        deadline=time.monotonic()+8
        while not any(getattr(w,'image',None) for w in walk(d)) and time.monotonic()<deadline: a.update(); time.sleep(.03)
        self.assertTrue(any(getattr(w,'image',None) for w in walk(d)))
        a.tk.call(d.protocol('WM_DELETE_WINDOW')); a.update(); self.assertFalse(d.winfo_exists())
        a.preset.set('Cân bằng · NLLB'); a.apply_preset(); self.assertEqual(a.settings().source_mode,'whisper')
    def test_selective_repair_dialog(self):
        import json
        import tkinter as tk
        from tkinter import ttk
        a=self.app; a.load_project(self.root/'project.json'); a.update()
        revision=a.project[0]; edited=revision/'edited.vi.srt'; prior=edited.read_bytes() if edited.exists() else None
        auto=Path(a.project[2]['vi']); original=auto.read_bytes(); before=list(a.cues); requests=[]; fallback_calls=[]
        try:
            a.tree.selection_set('0','2'); a.update()
            a.repair_button.invoke(); a.update()
            d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel)); self.assertEqual(d.title(),'Dịch lại chọn lọc')
            def walk(w):
                yield w
                for child in w.winfo_children(): yield from walk(child)
            button=next(w for w in walk(d) if isinstance(w,ttk.Button) and w.cget('text')=='Bắt đầu dịch lại')
            def reply(req,job,label,timeout):
                data=json.loads(json.loads(req.data)['messages'][1]['content']); requests.append(data['translate_only'])
                return {'done':True,'done_reason':'stop','message':{'content':data['translate_only'] if data['translate_only']==a.zh[2].text else 'Đã dịch chọn lọc'}}
            class Fallback:
                def __init__(self,s,g,j):
                    assert s.translator=='nllb' and s.translation_device=='cpu'
                def run(self,cues,start,end,job):
                    fallback_calls.append(cues[start].text); return ['Đã dịch dự phòng']
                def close(self): fallback_calls.append('closed')
            with patch('engine.preflight'),patch('engine.ollama_response',side_effect=reply),patch('engine.NLLBTranslator',Fallback),patch('app.messagebox.showinfo'),patch('app.messagebox.showerror') as error:
                button.invoke()
                deadline=time.monotonic()+8
                while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.03)
                a.update()
                self.assertIsNone(a.worker); self.assertFalse(error.called)
            self.assertEqual(requests,[a.zh[0].text,a.zh[2].text,a.zh[2].text]); self.assertEqual(fallback_calls,[a.zh[2].text,'closed'])
            self.assertEqual(a.cues[0].text,'Đã dịch chọn lọc'); self.assertEqual(a.cues[2].text,'Đã dịch dự phòng')
            self.assertEqual(a.cues[1],before[1]); self.assertEqual([(c.start,c.end) for c in a.cues],[(c.start,c.end) for c in before])
            self.assertEqual(auto.read_bytes(),original); self.assertTrue(edited.exists()); self.assertTrue(list(revision.glob('repair-backup-*.srt')))
        finally:
            if prior is None: edited.unlink(missing_ok=True)
            else: edited.write_bytes(prior)
    def test_context_review_dialog(self):
        import json
        import tkinter as tk
        from tkinter import ttk
        a=self.app; a.load_project(self.root/'project.json'); a.update()
        revision=a.project[0]; edited=revision/'edited.vi.srt'; state=revision/'context-review-state.json'
        prior=edited.read_bytes() if edited.exists() else None
        prior_state=state.read_bytes() if state.exists() else None
        auto=Path(a.project[2]['vi']); original=auto.read_bytes(); before=list(a.cues); requests=[]
        try:
            state.unlink(missing_ok=True)
            a.context_review_button.invoke(); a.update()
            d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel)); self.assertEqual(d.title(),'Hiệu đính theo ngữ cảnh')
            def walk(w):
                yield w
                for child in w.winfo_children(): yield from walk(child)
            entries=[w for w in walk(d) if isinstance(w,ttk.Entry)]
            entries[0].delete(0,'end'); entries[0].insert(0,'1')
            entries[1].delete(0,'end'); entries[1].insert(0,'1')
            button=next(w for w in walk(d) if isinstance(w,ttk.Button) and w.cget('text')=='Bắt đầu / Tiếp tục hiệu đính')
            def reply(req,job,label,timeout):
                body=json.loads(json.loads(req.data)['messages'][1]['content']); requests.append(body)
                output='Ghi chú bối cảnh' if 'dialogue' in body else json.dumps({'translations':[{'id':r['id'],'vi':'Chào anh'} for r in body['targets']]},ensure_ascii=False)
                return {'done':True,'done_reason':'stop','message':{'content':output}}
            with patch('engine.preflight'),patch('engine.ollama_response',side_effect=reply),patch('app.messagebox.showinfo'),patch('app.messagebox.showerror') as error:
                button.invoke()
                deadline=time.monotonic()+8
                while a.worker and time.monotonic()<deadline: a.update(); time.sleep(.03)
                a.update(); self.assertIsNone(a.worker); self.assertFalse(error.called)
            self.assertEqual([r['id'] for d in requests for r in d.get('targets',[])],[1])
            self.assertEqual(a.cues[0].text,'Chào anh'); self.assertEqual(a.cues[1:],before[1:])
            self.assertEqual([(c.start,c.end) for c in a.cues],[(c.start,c.end) for c in before])
            self.assertTrue(engine.load_json(state)['complete']); self.assertEqual(auto.read_bytes(),original)
        finally:
            if prior is None: edited.unlink(missing_ok=True)
            else: edited.write_bytes(prior)
            if prior_state is None: state.unlink(missing_ok=True)
            else: state.write_bytes(prior_state)
    def test_manual_subtitle_dialog(self):
        import dataclasses
        import tkinter as tk
        from tkinter import ttk
        a=self.app; a.load_project(self.root/'project.json'); a.update()
        revision=a.project[0]; edited=revision/'edited.vi.srt'; prior=edited.read_bytes() if edited.exists() else None
        auto=Path(a.project[2]['vi']); original=auto.read_bytes()
        def walk(w):
            yield w
            for child in w.winfo_children(): yield from walk(child)
        def button(d,title): return next(w for w in walk(d) if isinstance(w,ttk.Button) and w.cget('text')==title)
        try:
            before=[dataclasses.replace(c,text=t) for c,t in zip(a.cues,[a.zh[0].text,'Lục tổng',a.zh[2].text])]
            engine.write_srt(edited,before)
            a.load_project(self.root/'project.json',force=True); a.update()
            with patch('app.messagebox.showerror') as error:
                a.manual_button.invoke(); a.update()
                d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
                self.assertEqual(d.title(),'Sửa phụ đề thủ công')
                next(w for w in walk(d) if isinstance(w,ttk.Checkbutton)).invoke()
                source,edit,context=[w for w in walk(d) if isinstance(w,tk.Text)]
                button(d,'Sao chép tiếng Trung').invoke(); self.assertEqual(d.clipboard_get(),a.zh[0].text)
                button(d,'Sao chép cả ngữ cảnh').invoke(); self.assertIn('Câu 1 (CẦN SỬA)',d.clipboard_get())
                edit.delete('1.0','end'); edit.insert('1.0','Chào anh'); button(d,'Lưu và câu tiếp').invoke(); a.update()
                self.assertEqual(source.get('1.0','end').strip(),a.zh[2].text)
                self.assertEqual(engine.read_srt(edited)[0].text,'Chào anh')
                edit.delete('1.0','end'); edit.insert('1.0','Ôn Đường'); button(d,'Lưu câu').invoke()
                button(d,'Đóng').invoke(); a.update(); self.assertFalse(d.winfo_exists())
                self.assertEqual(a.cues[1],before[1]); self.assertEqual(a.cues[2].text,'Ôn Đường')
                a.tree.selection_set('1'); a.select_cue(); a.update(); a.manual_button.invoke(); a.update()
                d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
                source,edit,context=[w for w in walk(d) if isinstance(w,tk.Text)]
                edit.delete('1.0','end'); edit.insert('1.0','Giám đốc Lục'); button(d,'Lưu câu').invoke(); button(d,'Đóng').invoke(); a.update()
                self.assertFalse(error.called)
            a.load_project(self.root/'project.json',force=True); a.update()
            self.assertEqual([c.text for c in a.cues],['Chào anh','Giám đốc Lục','Ôn Đường'])
            self.assertEqual([(c.start,c.end) for c in a.cues],[(c.start,c.end) for c in before])
            self.assertEqual(auto.read_bytes(),original); self.assertTrue(list(revision.glob('manual-backup-*.srt')))
        finally:
            if prior is None: edited.unlink(missing_ok=True)
            else: edited.write_bytes(prior)
    def test_video_review_dialog(self):
        import json
        import tkinter as tk
        from urllib.parse import urlsplit
        from urllib.request import Request, urlopen
        a=self.app; a.load_project(self.root/'project.json'); a.update()
        revision=a.project[0]; edited=revision/'edited.vi.srt'
        prior=edited.read_bytes() if edited.exists() else None
        auto=Path(a.project[2]['vi']); original=auto.read_bytes()
        before=list(a.cues)
        try:
            with patch('app.webbrowser.open',return_value=True) as opener:
                a.video_review_dialog(); a.update()
                d=next(w for w in a.winfo_children() if isinstance(w,tk.Toplevel))
                self.assertEqual(d.title(),'Biên tập cùng video')
                url=opener.call_args.args[0]
                origin=urlsplit(url).scheme+'://'+urlsplit(url).netloc
                with urlopen(url+'state',timeout=3) as response:
                    state=json.load(response)
                self.assertEqual(len(state['cues']),len(before))
                def post(route,payload):
                    req=Request(url+route,data=json.dumps(payload).encode(),headers={'Origin':origin,'Content-Type':'application/json'})
                    with urlopen(req,timeout=3) as response: return json.load(response)
                result=post('save',{'index':0,'text':'Bản sửa cùng video','expected':before[0].text,'revision':state['saved']})
                self.assertEqual(result['text'],'Bản sửa cùng video')
                self.assertEqual(post('style',{'font_size':25})['font_size'],25)
                deleted=post('timeline',{'operation':'delete','index':1,'revision':result['saved']})
                self.assertEqual(len(deleted['cues']),len(before)-1)
                self.assertTrue(post('finish',{})['ok'])
                deadline=time.monotonic()+4
                while d.winfo_exists() and time.monotonic()<deadline:
                    a.update(); time.sleep(.02)
                self.assertFalse(d.winfo_exists())
                self.assertEqual(a.v['font_size'].get(),'25')
                self.assertEqual(a.cues[0].text,'Bản sửa cùng video')
                self.assertEqual(a.cues[1:],before[2:])
                self.assertEqual([(c.start,c.end) for c in a.cues],[(c.start,c.end) for c in [before[0],*before[2:]]])
                self.assertEqual(engine.read_srt(edited),a.cues)
                self.assertEqual(engine.read_srt(edited)[0].text,'Bản sửa cùng video')
                self.assertEqual(auto.read_bytes(),original)
        finally:
            if prior is None: edited.unlink(missing_ok=True)
            else: edited.write_bytes(prior)

    def test_preflight_error_message(self):
        a=self.app; a.source.set('https://www.youtube.com/watch?v=XeRUKsAiDS4'); a.v['allow_youtube'].set(False)
        with patch('app.messagebox.showerror') as msg: a.start_job(); self.assertTrue(msg.called); self.assertIsNone(a.worker)

if __name__=='__main__': unittest.main(verbosity=2)
