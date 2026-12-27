"""Desktop integration tests. Linux: xvfb-run -a python -m unittest -v test_ui."""
import os, shutil, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import engine
from test_engine import FakeTranslator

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
    def tearDown(self): self.app.destroy()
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
        spin=next(w for w in walk(d) if isinstance(w,ttk.Spinbox)); self.assertEqual(spin.get(),'16')
        button=next(w for w in walk(d) if isinstance(w,ttk.Button) and w.cget('text')=='Xem trước vùng che'); button.invoke()
        deadline=time.monotonic()+10
        while not any(getattr(w,'image',None) for w in walk(d)) and time.monotonic()<deadline: a.update(); time.sleep(.03)
        self.assertTrue(any(getattr(w,'image',None) for w in walk(d))); a.tk.call(d.protocol('WM_DELETE_WINDOW')); a.update()
        self.assertFalse(d.winfo_exists())
    def test_auto_source_preset_keeps_explicit_srt_and_no_mask(self):
        a=self.app; a.v['source_srt'].set('chosen.zh.srt')
        a.preset.set('Tự động · Ollama'); a.apply_preset()
        s=a.settings()
        self.assertEqual((s.source_mode,s.translator,s.grouping,s.review_mode),('auto','ollama','smart','auto'))
        self.assertEqual(s.source_srt,'chosen.zh.srt')
        a.select_output(1)
        self.assertEqual(a.settings().cover_bottom,0)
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
                a.video_review_button.invoke(); a.update()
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
