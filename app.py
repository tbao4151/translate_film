"""Vietsub Studio 2 — native desktop workspace. No GUI dependency besides Tk."""
from __future__ import annotations
import base64, bisect, dataclasses, os, queue, subprocess, sys, threading, time, traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import engine
import json
import urllib.request
import urllib.error
import repair_subtitles as repair
import context_review
import cloud_ai
import manual_subtitles
import video_review, webbrowser

HERE=Path(__file__).resolve().parent
DATA=Path(os.environ.get('VIETSUB_DATA',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'VietsubStudio')))
DEFAULT_URL='https://www.youtube.com/watch?v=XeRUKsAiDS4'
BG='#10141d'; PANEL='#171e2b'; INPUT='#202a3a'; BORDER='#303c4f'; FG='#e5eaf2'; MUTED='#a2afc2'; ACCENT='#3d70df'; BLUE='#9fb9ff'; GREEN='#7bd5b0'; WARN='#f2c078'
FONT='Segoe UI' if sys.platform=='win32' else 'DejaVu Sans'

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Vietsub Studio '+engine.APP_VERSION); self.geometry('1260x840'); self.minsize(1040,720); self.configure(bg=BG)
        self.events=queue.Queue(); self.worker=None; self.stop=threading.Event(); self.project=None; self.project_file=None; self.repair_reload=None; self.cues=[]; self.zh=[]; self.zh_times=[]; self.active_srt=None; self.selected=None; self.dirty=False; self.preview_generation=0; self.preview_image=None; self.loading=False
        self.v={}; self.source=tk.StringVar(value=DEFAULT_URL); self.status=tk.StringVar(value='Sẵn sàng'); self.percent=tk.DoubleVar(); self.progress_label=tk.StringVar(value='0%'); self.info=tk.StringVar(value='Chọn nguồn phim để bắt đầu.'); self.project_label=tk.StringVar(value='Chưa mở dự án'); self.qc_label=tk.StringVar(value='Chưa có phụ đề'); self.search=tk.StringVar(); self.only_issues=tk.BooleanVar(); self.from_time=tk.StringVar(); self.to_time=tk.StringVar(); self.preset=tk.StringVar(value='Cân bằng · NLLB'); self.display_mode=tk.StringVar(value='SRT / ASS — kiểm tra trước'); self.pages={}; self.nav={}; self.active_page=''; self.busy_buttons=[]; self.list_items={}; self.started_at=0.; self.progress=0.
        defaults=dataclasses.asdict(engine.Settings(output=str(Path.home()/'VietsubStudio'/'output'),glossary=str(HERE/'glossary.json')))
        for k,val in defaults.items():
            if k not in ('cloud_provider','cloud_model'):
                self.v[k]=tk.BooleanVar(value=val) if isinstance(val,bool) else tk.StringVar(value=str(val))
        self.cloud_store=cloud_ai.WindowsCredentialStore()
        self.cloud_provider='local'; self.cloud_models={}
        self.cloud_translate=tk.BooleanVar(value=False); self.cloud_translation_resume=None
        self.restore_cloud_preferences()
        self.restore(); self.preset.set('Tùy chỉnh' if self.v['translator'].get()!='nllb' or self.v['whisper_device'].get()!='cpu' or self.v['whisper_model'].get()!='small' else 'Cân bằng · NLLB'); self.style_ui(); self.build(); self.show('new'); self.poll_id=self.after(100,self.poll); self.protocol('WM_DELETE_WINDOW',self.on_close)
    def style_ui(self):
        s=ttk.Style(self); s.theme_use('clam'); self.option_add('*TCombobox*Listbox.background',INPUT); self.option_add('*TCombobox*Listbox.foreground',FG); self.option_add('*TCombobox*Listbox.selectBackground',ACCENT); self.option_add('*TCombobox*Listbox.font',(FONT,10))
        s.configure('.',font=(FONT,10),background=BG,foreground=FG,bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER,fieldbackground=INPUT,troughcolor=INPUT,focuscolor=BLUE)
        s.configure('TFrame',background=BG); s.configure('Card.TFrame',background=PANEL); s.configure('Side.TFrame',background=PANEL)
        s.configure('TLabel',background=BG,foreground=FG); s.configure('Card.TLabel',background=PANEL,foreground=FG); s.configure('Muted.TLabel',background=BG,foreground=MUTED); s.configure('CardMuted.TLabel',background=PANEL,foreground=MUTED); s.configure('Heading.TLabel',font=(FONT,21,'bold'),foreground=FG); s.configure('Subheading.TLabel',font=(FONT,12,'bold'),background=PANEL); s.configure('Brand.TLabel',font=(FONT,17,'bold'),background=PANEL,foreground=FG)
        s.configure('TButton',padding=(13,9),background=INPUT,foreground=FG,borderwidth=1,relief='flat'); s.map('TButton',background=[('active','#2c3950'),('disabled',PANEL)],foreground=[('disabled','#68778e')]); s.configure('Primary.TButton',background=ACCENT,foreground='white',borderwidth=0,font=(FONT,10,'bold')); s.map('Primary.TButton',background=[('active','#507fe7'),('disabled','#293955')]); s.configure('Nav.TButton',background=PANEL,anchor='w',padding=(12,12),borderwidth=0); s.configure('ActiveNav.TButton',background='#293c5d',anchor='w',padding=(12,12),borderwidth=0,foreground='#dce7ff',font=(FONT,10,'bold'))
        s.configure('TEntry',padding=8,insertcolor=FG,fieldbackground=INPUT); s.configure('TCombobox',padding=6,fieldbackground=INPUT,background=INPUT,arrowcolor=FG); s.map('TCombobox',fieldbackground=[('readonly',INPUT)],foreground=[('readonly',FG)],selectbackground=[('readonly',INPUT)],selectforeground=[('readonly',FG)])
        s.configure('TCheckbutton',background=PANEL,foreground=FG,indicatorbackground=INPUT); s.map('TCheckbutton',background=[('active',PANEL)],indicatorbackground=[('selected',ACCENT)])
        s.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=FG,rowheight=34,borderwidth=0); s.configure('Treeview.Heading',font=(FONT,10,'bold'),background=INPUT,foreground=MUTED,padding=(8,8)); s.map('Treeview',background=[('selected','#304b77')],foreground=[('selected','white')]); s.configure('Vertical.TScrollbar',background=BORDER,troughcolor=BG,arrowcolor=MUTED,bordercolor=BG,lightcolor=BORDER,darkcolor=BORDER); s.map('Vertical.TScrollbar',background=[('active','#46536a')]); s.configure('Horizontal.TProgressbar',background=ACCENT,troughcolor=INPUT,borderwidth=0,thickness=6)
    def restore(self):
        try:
            d=engine.load_json(DATA/'preferences.json'); self.source.set(d.get('source',''))
            for k,val in d.get('settings',{}).items():
                if k in self.v and k!='allow_youtube' and not (k=='translator' and val=='cloud'): self.v[k].set(val)
        except (OSError,ValueError,TypeError): pass
        self.v['allow_youtube'].set(False)
    def save_preferences(self):
        d=dataclasses.asdict(self.settings()); d['allow_youtube']=False; engine.save_json(DATA/'preferences.json',{'source':self.source.get(),'settings':d})
    def settings(self):
        vals={k:v.get() for k,v in self.v.items()}
        for k in ('chunk_minutes','font_size','cover_bottom','crf','audio_track','youtube_quality','margin','ocr_fps','ocr_threads','ocr_bottom','ocr_center','ocr_offset'): vals[k]=int(vals[k])
        s=engine.Settings(**vals); s.validate(); return s
    def label(self,p,text='',style='TLabel',**kw): return ttk.Label(p,text=text,style=style,**kw)
    def button(self,p,text,cmd,primary=False,**kw): return ttk.Button(p,text=text,command=cmd,style='Primary.TButton' if primary else 'TButton',**kw)
    def card(self,p): return ttk.Frame(p,style='Card.TFrame',padding=16)
    def text_box(self,p,height=3): return tk.Text(p,height=height,wrap='word',bg=INPUT,fg=FG,insertbackground=FG,selectbackground=ACCENT,relief='flat',padx=10,pady=8,font=(FONT,10),undo=True)
    def build(self):
        body=ttk.Frame(self); body.pack(fill='both',expand=True,side='top'); side=ttk.Frame(body,style='Side.TFrame',width=218,padding=(16,22)); side.pack(side='left',fill='y'); side.pack_propagate(False)
        self.label(side,'VIETSUB',style='Brand.TLabel').pack(anchor='w'); self.label(side,'STUDIO  /  2.1 RC',style='CardMuted.TLabel').pack(anchor='w',pady=(0,28))
        for key,name in [('cloud','00  Cài đặt'),('new','01  Tạo phụ đề'),('projects','02  Thư viện dự án'),('editor','03  Biên tập phụ đề'),('settings','04  Cài đặt nâng cao'),('log','05  Nhật ký / kiểm tra')]:
            btn=ttk.Button(side,text=name,style='Nav.TButton',command=lambda k=key:self.show(k)); btn.pack(fill='x',pady=3); self.nav[key]=btn
        self.label(side,'NGÔN NGỮ',style='CardMuted.TLabel').pack(anchor='w',pady=(35,6)); self.label(side,'Tiếng Trung  →  Tiếng Việt',style='Card.TLabel',wraplength=180).pack(anchor='w')
        self.label(side,'cre: NVTBao & Vmnghia',style='CardMuted.TLabel',wraplength=180).pack(side='bottom',anchor='w')
        self.label(side,'Xử lý trên thiết bị\nKhông cần API trả phí',style='CardMuted.TLabel',wraplength=180,justify='left').pack(side='bottom',anchor='w',pady=(0,8))
        main=ttk.Frame(body,padding=(24,20,24,14)); main.pack(side='left',fill='both',expand=True)
        for key in self.nav: self.pages[key]=ttk.Frame(main)
        self.build_cloud_settings(self.scroll_content(self.pages['cloud']))
        self.build_new(self.scroll_content(self.pages['new'])); self.build_projects(self.pages['projects']); self.build_editor(self.pages['editor']); self.build_settings(self.scroll_content(self.pages['settings'])); self.build_log(self.pages['log'])
        foot=ttk.Frame(self,padding=(22,9,22,13)); foot.pack(fill='x',side='bottom',before=body); top=ttk.Frame(foot); top.pack(fill='x'); ttk.Label(top,textvariable=self.status,style='Muted.TLabel',wraplength=810).pack(side='left',fill='x',expand=True); self.cancel=self.button(top,'Dừng và lưu tiến trình',self.cancel_job,state='disabled'); self.cancel.pack(side='right'); ttk.Label(top,textvariable=self.progress_label,style='Muted.TLabel').pack(side='right',padx=12); ttk.Progressbar(foot,variable=self.percent,maximum=100).pack(fill='x',pady=(7,0))
    def scroll_content(self,parent,card=False):
        canvas=tk.Canvas(parent,bg=PANEL if card else BG,highlightthickness=0,borderwidth=0); scroll=ttk.Scrollbar(parent,orient='vertical',command=canvas.yview); canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); canvas.pack(side='left',fill='both',expand=True); content=ttk.Frame(canvas,style='Card.TFrame' if card else 'TFrame'); w=canvas.create_window((0,0),window=content,anchor='nw'); content.bind('<Configure>',lambda _:canvas.configure(scrollregion=canvas.bbox('all'))); canvas.bind('<Configure>',lambda e:canvas.itemconfigure(w,width=e.width));
        def wheel(event):
            if str(event.widget).startswith(str(parent)):
                canvas.yview_scroll(-1 if getattr(event,'num',0)==4 or getattr(event,'delta',0)>0 else 1,'units')
        self.bind_all('<MouseWheel>',wheel,add='+'); self.bind_all('<Button-4>',wheel,add='+'); self.bind_all('<Button-5>',wheel,add='+'); return content
    def header(self,p,title,desc): self.label(p,title,'Heading.TLabel').pack(anchor='w'); self.label(p,desc,'Muted.TLabel',wraplength=860).pack(anchor='w',pady=(5,16))
    def show(self,key):
        if self.active_page=='cloud' and key!='cloud': self.clear_cloud_key()
        if self.active_page: self.pages[self.active_page].pack_forget(); self.nav[self.active_page].configure(style='Nav.TButton')
        self.active_page=key; self.nav[key].configure(style='ActiveNav.TButton'); self.pages[key].pack(fill='both',expand=True)
        if key=='projects': self.refresh_projects()
        if key=='cloud': self.refresh_cloud_settings()
    def build_new(self,p):
        self.header(p,'Tạo phụ đề tiếng Việt','Nhập phim tiếng Trung. Tạo phụ đề tự động, rà soát và xuất video.')
        c=self.card(p); c.pack(fill='x',pady=(0,12)); self.label(c,'01   Nguồn phim','Subheading.TLabel').pack(anchor='w'); self.label(c,'Link YouTube được phép tải, hoặc video / thư mục trên máy.','CardMuted.TLabel').pack(anchor='w',pady=(4,9))
        ttk.Entry(c,textvariable=self.source).pack(fill='x'); r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(8,4)); self.button(r,'Chọn video',self.pick_video).pack(side='left'); self.button(r,'Chọn thư mục',lambda:self.pick_dir(self.source)).pack(side='left',padx=6); self.button(r,'Dán link',self.paste).pack(side='left'); self.button(r,'Thông tin nguồn',self.inspect_source).pack(side='right')
        ttk.Checkbutton(c,text='Tôi có quyền tải và xử lý video YouTube này.',variable=self.v['allow_youtube']).pack(anchor='w',pady=(3,4)); ttk.Label(c,textvariable=self.info,style='CardMuted.TLabel',wraplength=820).pack(anchor='w')
        self.youtube_local=self.button(c,'Chọn video đã tải',self.pick_youtube_local)
        self.source.trace_add('write',lambda *_:self.youtube_local.pack_forget())
        r=ttk.Frame(p); r.pack(fill='x',pady=(0,12)); c=self.card(r); c.pack(side='left',fill='both',expand=True,padx=(0,6)); d=self.card(r); d.pack(side='left',fill='both',expand=True,padx=(6,0)); self.label(c,'02   Chế độ dịch','Subheading.TLabel').pack(anchor='w'); self.label(c,'Chọn cấu hình phù hợp với máy.','CardMuted.TLabel').pack(anchor='w',pady=(5,10)); combo=ttk.Combobox(c,textvariable=self.preset,values=('Cân bằng · NLLB','Ngữ cảnh · Ollama','OCR + Whisper · Ollama','OCR · Ollama','Tùy chỉnh'),state='readonly'); combo.pack(fill='x'); combo.bind('<<ComboboxSelected>>',self.apply_preset); self.label(c,'Cân bằng: NLLB nhanh.\nOCR + Whisper: ưu tiên chữ gốc, bổ sung lời thoại thiếu, gộp câu và kiểm định.','CardMuted.TLabel',wraplength=380).pack(anchor='w',pady=(9,0))
        rr=ttk.Frame(c,style='Card.TFrame'); rr.pack(fill='x',pady=(9,0)); self.label(rr,'Nguồn nhận diện','CardMuted.TLabel').pack(side='left'); ttk.Combobox(rr,textvariable=self.v['source_mode'],values=('whisper','ocr','hybrid'),state='readonly',width=11).pack(side='right')
        rr=ttk.Frame(c,style='Card.TFrame'); rr.pack(fill='x',pady=(5,0)); self.label(rr,'Thiết bị OCR','CardMuted.TLabel').pack(side='left'); ttk.Combobox(rr,textvariable=self.v['ocr_device'],values=('cpu','auto','cuda'),state='readonly',width=11).pack(side='right')
        ttk.Checkbutton(c,text='Dịch lời thoại bằng AI cloud',variable=self.cloud_translate,
                        command=self.reset_cloud_translation_resume).pack(anchor='w',pady=(8,0))
        self.label(c,'Tùy chọn · dùng nhà cung cấp và model đã lưu ở 00 Cài đặt; luôn hỏi trước khi gửi văn bản.',
                   'CardMuted.TLabel',wraplength=380).pack(anchor='w',pady=(2,0))
        self.source.trace_add('write',lambda *_:self.reset_cloud_translation_resume())
        self.label(d,'03   Kết quả','Subheading.TLabel').pack(anchor='w'); self.label(d,'Nên kiểm tra SRT trước khi gắn chữ.','CardMuted.TLabel').pack(anchor='w',pady=(5,10)); combo=ttk.Combobox(d,textvariable=self.display_mode,values=('SRT / ASS — kiểm tra trước','MP4 — phụ đề cố định','MKV — bật / tắt phụ đề'),state='readonly'); combo.pack(fill='x'); combo.bind('<<ComboboxSelected>>',lambda _:self.select_output(combo.current())); combo.current(('srt','hard','soft').index(self.v['mode'].get()) if self.v['mode'].get() in ('srt','hard','soft') else 0); self.label(d,'MP4 có thể che chữ gốc; MKV không che.','CardMuted.TLabel',wraplength=380).pack(anchor='w',pady=(9,4)); mask=ttk.Frame(d,style='Card.TFrame'); mask.pack(fill='x'); self.label(mask,'Che đáy MP4 (%)','CardMuted.TLabel').pack(side='left'); ttk.Entry(mask,textvariable=self.v['cover_bottom'],width=5).pack(side='right')
        c=self.card(p); c.pack(fill='x',pady=(0,12)); self.label(c,'Thư mục lưu dự án','Subheading.TLabel').pack(anchor='w'); r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(8,0)); ttk.Entry(r,textvariable=self.v['output']).pack(side='left',fill='x',expand=True); self.button(r,'Chọn',lambda:self.pick_dir(self.v['output'])).pack(side='left',padx=6); self.button(r,'Mở',self.open_output).pack(side='left')
        r=ttk.Frame(p); r.pack(fill='x'); self.start=self.button(r,'Bắt đầu / Tiếp tục xử lý',self.start_job,True); self.start.pack(side='left'); self.busy_buttons.append(self.start); self.button(r,'Thiết lập chi tiết',lambda:self.show('settings')).pack(side='left',padx=8); self.label(p,'Mỗi đoạn nhận diện được lưu riêng. Dự án phim dài có thể tiếp tục sau khi dừng.','Muted.TLabel',wraplength=820).pack(anchor='w',pady=(12,0))
    def select_output(self,index):
        self.v['mode'].set(('srt','hard','soft')[index])
    def apply_preset(self,event=None):
        k=self.preset.get()
        if k.startswith('Cân bằng'):
            for key,val in {'whisper_model':'small','whisper_device':'cpu','translator':'nllb','translation_device':'cpu','chunk_minutes':'5','source_mode':'whisper','grouping':'off','review_mode':'off'}.items(): self.v[key].set(val)
        elif k.startswith('Ngữ cảnh'):
            self.v['translator'].set('ollama')
        elif k.startswith('OCR'):
            values={'source_mode':'hybrid' if k.startswith('OCR +') else 'ocr','source_srt':'','translator':'ollama','grouping':'smart','review_mode':'auto','ocr_device':'auto','ocr_profile':'fast','ocr_fps':3,'ocr_threads':4,'ocr_bottom':14,'ocr_center':80,'ocr_offset':2,'encoder':'auto'}
            for key,val in values.items(): self.v[key].set(val)
            self.info.set('OCR ưu tiên phụ đề trên hình; đã bỏ chọn SRT nhập tay. Xem vùng OCR trong Cài đặt nâng cao.')
    def pick_video(self): self.pick_file(self.source,[('Video','*.mp4 *.mkv *.webm *.mov *.avi *.ts *.m4v'),('Tất cả','*.*')]); self.info.set('Chọn Thông tin nguồn để kiểm tra thời lượng.')
    def pick_youtube_local(self):
        if self.worker: return
        p=filedialog.askopenfilename(title='Chọn video đã tải',parent=self,
                                     filetypes=[('Video',' '.join('*'+ext for ext in sorted(engine.VIDEO_EXTS)))])
        if not p: return
        path=Path(p)
        if not path.is_file() or path.suffix.lower() not in engine.VIDEO_EXTS:
            messagebox.showerror('Nguồn phim','Hãy chọn một tệp video được hỗ trợ trên máy.',parent=self); return
        self.source.set(str(path)); self.v['allow_youtube'].set(False)
        self.info.set('Đã chọn video cục bộ. Giữ nguyên cấu hình; bấm Bắt đầu / Tiếp tục xử lý khi sẵn sàng.')
        self.status.set('Đã chọn nguồn cục bộ.')
    def paste(self):
        try: self.source.set(self.clipboard_get().strip()); self.info.set('Đã nhập nguồn.')
        except tk.TclError: pass
    def pick_file(self,var,types):
        p=filedialog.askopenfilename(filetypes=types)
        if p: var.set(p)
    def pick_dir(self,var):
        p=filedialog.askdirectory()
        if p: var.set(p)
    def inspect_source(self):
        if self.worker: return
        value=self.source.get().strip()
        if value.startswith(('http://','https://')):
            try: self.info.set('YouTube · '+engine.youtube_id(value)+' · thời lượng được kiểm tra sau khi tải.')
            except Exception as e: self.info.set(str(e))
            return
        def fn(job):
            p=Path(value).expanduser()
            if p.is_dir():
                files=engine.get_inputs(value,self.settings_snapshot,job); return f'{len(files)} video trong thư mục.'
            d=engine.probe_info(p); return f'{engine.timestamp(d["duration"])}  |  {d["width"]} × {d["height"]}  |  {d["audio_tracks"]} luồng âm thanh  |  {d["size"]/1024**2:.1f} MB'
        try: self.settings_snapshot=self.settings(); self.launch(fn,'inspect')
        except Exception as e: messagebox.showerror('Nguồn phim',str(e),parent=self)
    def build_projects(self,p):
        self.header(p,'Thư viện dự án','Mở phụ đề đã dịch hoặc khôi phục một lần xử lý chưa hoàn tất.'); r=ttk.Frame(p); r.pack(fill='x',pady=(0,10)); self.button(r,'Làm mới',self.refresh_projects).pack(side='left'); self.button(r,'Mở project.json',self.open_project).pack(side='left',padx=6); self.button(r,'Mở thư mục kết quả',self.open_output).pack(side='right')
        self.projects=ttk.Treeview(p,columns=('video','duration','state'),show='headings',selectmode='browse'); self.projects.heading('video',text='Phim / dự án'); self.projects.heading('duration',text='Thời lượng'); self.projects.heading('state',text='Trạng thái'); self.projects.column('video',width=470,stretch=True); self.projects.column('duration',width=120,stretch=False); self.projects.column('state',width=150,stretch=False); self.projects.pack(fill='both',expand=True); self.projects.bind('<Double-1>',lambda _:self.open_selected_project(False)); r=ttk.Frame(p); r.pack(fill='x',pady=10); self.button(r,'Mở phụ đề',lambda:self.open_selected_project(False),True).pack(side='left'); self.button(r,'Tiếp tục xử lý',lambda:self.open_selected_project(True)).pack(side='left',padx=6); self.button(r,'Bản dịch cũ',self.open_revision).pack(side='left'); self.button(r,'Mở thư mục dự án',self.open_selected_folder).pack(side='right')
    def refresh_projects(self):
        self.projects.delete(*self.projects.get_children()); self.list_items={}
        for i,(path,meta,pending) in enumerate(engine.list_projects(self.v['output'].get())):
            k=str(i); self.list_items[k]=path; self.projects.insert('','end',iid=k,values=(Path(meta['video']).name,engine.timestamp(meta['duration']), 'Đang dở / có checkpoint' if pending else 'Đã có phụ đề' if meta.get('complete_subtitles') else 'Chưa hoàn tất'))
    def selected_project(self):
        sel=self.projects.selection(); return self.list_items.get(sel[0]) if sel else None
    def open_selected_folder(self):
        path=self.selected_project()
        if path: self.open_path(path.parent)
    def open_selected_project(self,resume):
        p=self.selected_project()
        if not p or self.worker: return
        try: self.load_project(p.parent/'run.json' if resume and (p.parent/'run.json').exists() else p,resume=resume)
        except Exception as e: messagebox.showerror('Dự án',str(e),parent=self)
    def open_revision(self):
        p=self.selected_project()
        if not p or self.worker: return
        files=sorted(p.parent.glob('revisions/*/project.json'),key=lambda f:f.stat().st_mtime,reverse=True)
        if not files: messagebox.showinfo('Bản dịch','Không có bản dịch đã hoàn tất.',parent=self); return
        d=tk.Toplevel(self); d.title('Lịch sử bản dịch'); d.geometry('630x420'); d.configure(bg=BG); d.transient(self); d.grab_set(); f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); self.label(f,'Chọn bản dịch đã lưu','Heading.TLabel').pack(anchor='w',pady=(0,10)); tree=ttk.Treeview(f,columns=('date','engine','id'),show='headings',selectmode='browse')
        for k,t,w in [('date','Thời gian',170),('engine','Bộ dịch',150),('id','Phiên bản',150)]: tree.heading(k,text=t); tree.column(k,width=w,stretch=True)
        for i,fp in enumerate(files):
            m=engine.load_json(fp); tree.insert('','end',iid=str(i),values=(time.strftime('%d/%m/%Y %H:%M',time.localtime(fp.stat().st_mtime)),m.get('settings',{}).get('translator',''),fp.parent.name))
        tree.pack(fill='both',expand=True)
        def open_():
            sel=tree.selection()
            if not sel: return
            fp=files[int(sel[0])]; d.destroy()
            try: self.load_project(fp)
            except Exception as exc: messagebox.showerror('Bản dịch',str(exc),parent=self)
        self.button(f,'Mở bản dịch',open_,True).pack(anchor='e',pady=10)
    def build_editor(self,p):
        self.header(p,'Biên tập phụ đề','Đối chiếu lời thoại, chỉnh thời gian và kiểm tra các câu cần rà soát.'); r=ttk.Frame(p); r.pack(fill='x',pady=(0,8)); ttk.Label(r,textvariable=self.project_label,style='Muted.TLabel',wraplength=650).pack(side='left',fill='x',expand=True); self.button(r,'Mở dự án',self.open_project).pack(side='right'); self.button(r,'Mở video',self.open_video).pack(side='right',padx=6); self.button(r,'Dịch lại cả phim',self.retranslate_context).pack(side='right',padx=6); self.context_review_button=self.button(r,'Hiệu đính 100 câu',self.context_review_dialog); self.context_review_button.pack(side='right',padx=6); self.busy_buttons.append(self.context_review_button)
        r=ttk.Frame(p,style='Card.TFrame',padding=8); r.pack(fill='x',pady=(0,8)); self.label(r,'Tìm câu',style='Card.TLabel').pack(side='left',padx=(0,6)); ttk.Entry(r,textvariable=self.search,width=20).pack(side='left',fill='x',expand=True); ttk.Checkbutton(r,text='Chỉ câu cần kiểm tra',variable=self.only_issues,command=self.refresh_rows).pack(side='left',padx=9); self.button(r,'Thay thế',self.replace_dialog).pack(side='right'); self.repair_button=self.button(r,'Dịch lại chọn lọc',self.repair_dialog); self.repair_button.pack(side='right',padx=6); self.busy_buttons.append(self.repair_button); self.search.trace_add('write',lambda *_: self.refresh_rows() if self.project else None)
        pan=ttk.Panedwindow(p,orient='horizontal'); self.editor_pan=pan; pan.pack(fill='both',expand=True); left=ttk.Frame(pan,style='Card.TFrame'); shell=ttk.Frame(pan,style='Card.TFrame',padding=8); pan.add(left,weight=1); pan.add(shell,weight=1); right=self.scroll_content(shell,card=True); pan.bind('<Configure>',lambda e:pan.sashpos(0,round(e.width*.53)) if e.width>400 else None)
        self.tree=ttk.Treeview(left,columns=('no','time','vi','qc'),show='headings',selectmode='extended');
        for k,label,w in [('no','#',42),('time','Bắt đầu',126),('vi','Tiếng Việt',225),('qc','Kiểm tra',100)]: self.tree.heading(k,text=label); self.tree.column(k,width=w,minwidth=35,stretch=k=='vi')
        hs=ttk.Scrollbar(left,orient='horizontal',command=self.tree.xview); hs.pack(side='bottom',fill='x'); sb=ttk.Scrollbar(left,orient='vertical',command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set,xscrollcommand=hs.set); sb.pack(side='right',fill='y'); self.tree.pack(side='left',fill='both',expand=True); self.tree.tag_configure('warn',foreground=WARN); self.tree.bind('<<TreeviewSelect>>',self.select_cue); self.tree.bind('<Double-1>',self.manual_dialog)
        self.label(right,'Khung hình xem trước','Subheading.TLabel').pack(anchor='w'); pv=tk.Frame(right,bg='#080c12',height=168); pv.pack(fill='x',pady=(6,8)); pv.pack_propagate(False); self.preview_box=tk.Label(pv,bg='#080c12',fg=MUTED,text='Chọn một câu phụ đề',font=(FONT,10),height=8,anchor='center'); self.preview_box.pack(fill='both',expand=True); self.button(right,'Xem khung hình',self.preview_cue).pack(fill='x',pady=(0,4)); self.concat_button=self.button(right,'Biên tập video · Concat',self.open_concat_editor,True); self.concat_button.pack(fill='x',pady=(0,4)); self.busy_buttons.append(self.concat_button)
        self.video_editor=None
        self.video_edit_button=self.button(right,'Bàn dựng video · Thử nghiệm',self.open_video_editor)
        self.video_edit_button.pack(fill='x',pady=(0,4)); self.busy_buttons.append(self.video_edit_button)
        self.concat_dub_button=self.button(right,'Thêm giọng Việt vào timeline',self.concat_dub_dialog)
        self.concat_dub_button.pack(fill='x',pady=(0,4)); self.busy_buttons.append(self.concat_dub_button)
        self.button(right,'Dịch thử 12 câu (Ollama)',self.sample_context).pack(fill='x',pady=(0,8))
        t=ttk.Frame(right,style='Card.TFrame'); t.pack(fill='x'); t.columnconfigure(1,weight=1); t.columnconfigure(3,weight=1); self.label(t,'Từ','Card.TLabel').grid(row=0,column=0,padx=(0,5)); ttk.Entry(t,textvariable=self.from_time,width=12).grid(row=0,column=1,sticky='ew'); self.label(t,'Đến','Card.TLabel').grid(row=0,column=2,padx=5); ttk.Entry(t,textvariable=self.to_time,width=12).grid(row=0,column=3,sticky='ew'); self.label(right,'Lời thoại tiếng Trung','CardMuted.TLabel').pack(anchor='w',pady=(8,3)); self.orig=self.text_box(right,2); self.orig.pack(fill='x'); self.orig.configure(state='disabled'); self.label(right,'Bản dịch tiếng Việt','CardMuted.TLabel').pack(anchor='w',pady=(8,3)); self.edit=self.text_box(right,3); self.edit.pack(fill='x'); self.edit.bind('<Control-Return>',lambda _:self.apply_cue()); r=ttk.Frame(right,style='Card.TFrame'); r.pack(fill='x',pady=(8,0)); self.button(r,'Áp dụng',self.apply_cue,True,width=9).pack(side='left'); self.button(r,'Câu tiếp',lambda:self.move(1),width=8).pack(side='left',padx=5); self.button(r,'Xóa',self.delete_cue,width=5).pack(side='right')
        r=ttk.Frame(p); r.pack(fill='x',side='bottom',before=pan,pady=(8,0)); ttk.Label(r,textvariable=self.qc_label,style='Muted.TLabel').pack(side='left',fill='x',expand=True); self.button(r,'Lưu SRT',self.save_edits,width=9).pack(side='right'); self.render_button=self.button(r,'Xuất video',self.export_dialog,True,width=11); self.render_button.pack(side='right',padx=6); self.busy_buttons.append(self.render_button); self.button(r,'Thêm câu',self.add_cue,width=9).pack(side='right'); self.manual_button=self.button(r,'Sửa thủ công',self.manual_dialog); self.manual_button.pack(side='right',padx=6); self.busy_buttons.append(self.manual_button); self.bind('<Control-s>',lambda _:self.save_edits() if self.active_page=='editor' else None)
    def build_settings(self,p):
        self.settings_canvas=p.master
        self.header(p,'Cài đặt nâng cao','Thiết lập nhận diện, bản dịch và cách hiển thị phụ đề.')
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Nhận diện & dịch','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1)
        def field(p,row,col,label,key,values=None):
            self.label(p,label,'CardMuted.TLabel').grid(row=row,column=col,sticky='w',padx=(0,8),pady=5); w=ttk.Combobox(p,textvariable=self.v[key],values=values,state='readonly',width=15) if values else ttk.Entry(p,textvariable=self.v[key],width=18); w.grid(row=row,column=col+1,sticky='ew',padx=(0,12),pady=4); return w
        field(c,1,0,'Whisper','whisper_model',('tiny','base','small','medium','large-v3','turbo')); field(c,1,2,'Thiết bị Whisper','whisper_device',('cpu','cuda')); field(c,2,0,'Đoạn (phút)','chunk_minutes',('1','3','5','10','15','20','30')); field(c,2,2,'Luồng âm thanh (0+)','audio_track'); field(c,3,0,'Bộ dịch','translator',('nllb','ollama')); field(c,3,2,'Thiết bị NLLB','translation_device',('cpu','cuda'))
        self.label(c,'Model Ollama','CardMuted.TLabel').grid(row=4,column=0,sticky='w',padx=(0,8),pady=5)
        self.ollama_models=ttk.Combobox(c,textvariable=self.v['ollama_model'],width=18)
        self.ollama_models.grid(row=4,column=1,sticky='ew',padx=(0,12),pady=4)
        field(c,4,2,'Bối cảnh (Ollama)','dialogue_style',('auto','modern','historical'))
        check_models=self.button(c,'Kiểm tra model đã tải',self.check_ollama_models)
        check_models.grid(row=5,column=0,columnspan=2,sticky='w',pady=(6,0)); self.busy_buttons.append(check_models)
        local_nllb=self.button(c,'Dùng NLLB không cần Ollama',self.use_nllb_without_ollama)
        local_nllb.grid(row=5,column=2,columnspan=2,sticky='w',pady=(6,0)); self.busy_buttons.append(local_nllb)
        self.label(c,'Ollama cần chạy trên máy. Chọn model đã tải hoặc nhập tên; ứng dụng không tự tải hoặc đổi model. CUDA cần CUDA 12 / cuDNN 9 phù hợp.',
                   'CardMuted.TLabel',wraplength=810).grid(row=6,column=0,columnspan=4,sticky='w',pady=(6,0))
        self.label(c,'Ghi chú bối cảnh phim','CardMuted.TLabel').grid(row=7,column=0,sticky='w',pady=5); ttk.Entry(c,textvariable=self.v['film_context']).grid(row=7,column=1,columnspan=3,sticky='ew',pady=4); self.label(c,'Ollama: tóm tắt tình huống, nhân vật, quan hệ và thuật ngữ (tối đa 1500 ký tự).','CardMuted.TLabel',wraplength=810).grid(row=8,column=0,columnspan=4,sticky='w')
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'OCR, hợp nhất nguồn & kiểm định','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1)
        field(c,1,0,'Nguồn nhận diện','source_mode',('whisper','ocr','hybrid')); field(c,1,2,'Thiết bị OCR','ocr_device',('cpu','auto','cuda'))
        field(c,2,0,'Chế độ OCR','ocr_profile',('fast','full')); field(c,2,2,'Mẫu / giây','ocr_fps',('2','3','4','5','6'))
        field(c,3,0,'Chiều cao vùng (%)','ocr_bottom'); field(c,3,2,'Chiều rộng vùng (%)','ocr_center')
        field(c,4,0,'Khoảng cách đáy (%)','ocr_offset'); field(c,4,2,'Luồng CPU OCR','ocr_threads')
        field(c,5,0,'Gộp câu','grouping',('off','smart','ai')); field(c,5,2,'Kiểm định Ollama','review_mode',('off','auto','full'))
        self.label(c,'hybrid: OCR trước, Whisper bổ sung đoạn thiếu. smart: gộp nhanh; ai: thêm lượt model. auto: sửa câu bị cảnh báo; full: kiểm định mọi câu. SRT nhập tay được ưu tiên hơn cả OCR và Whisper.','CardMuted.TLabel',wraplength=810).grid(row=6,column=0,columnspan=4,sticky='w',pady=(5,6))
        rr=ttk.Frame(c,style='Card.TFrame'); rr.grid(row=7,column=0,columnspan=4,sticky='ew'); self.button(rr,'Xem vùng OCR',self.show_ocr_preview).pack(side='left'); self.button(rr,'Dùng vùng OCR để che MP4',self.apply_ocr_mask).pack(side='left',padx=6)
        self.label(c,'CUDA cần setup_ocr_gpu.bat và kiểm tra thật; auto dùng CPU nếu GPU lỗi. Phim nhiều dòng: chọn full và mở rộng vùng.','CardMuted.TLabel',wraplength=810).grid(row=8,column=0,columnspan=4,sticky='w',pady=(6,0))
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Nguồn & từ điển','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1); self.label(c,'SRT tiếng Trung','CardMuted.TLabel').grid(row=1,column=0,sticky='w'); ttk.Entry(c,textvariable=self.v['source_srt']).grid(row=1,column=1,sticky='ew'); self.button(c,'Chọn',lambda:self.pick_file(self.v['source_srt'],[('SRT','*.srt')])).grid(row=1,column=2,padx=5); self.button(c,'Bỏ chọn',lambda:self.v['source_srt'].set('')).grid(row=1,column=3,sticky='w'); self.label(c,'Từ điển JSON','CardMuted.TLabel').grid(row=2,column=0,sticky='w',pady=5); ttk.Entry(c,textvariable=self.v['glossary']).grid(row=2,column=1,sticky='ew'); self.button(c,'Chọn',lambda:self.pick_file(self.v['glossary'],[('JSON','*.json')])).grid(row=2,column=2,padx=5); self.button(c,'Chỉnh từ điển',self.glossary_dialog).grid(row=2,column=3,sticky='w'); field(c,3,0,'YouTube (p)','youtube_quality',('480','720','1080'))
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Kiểu phụ đề và xuất MP4','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1); field(c,1,0,'Cỡ chữ (18–64)','font_size'); field(c,1,2,'Cách đáy (%)','margin'); field(c,2,0,'Che chữ gốc (%)','cover_bottom'); field(c,2,2,'Encoder','encoder',('auto','libx264','h264_nvenc','h264_qsv')); field(c,3,0,'Chất lượng (16–30)','crf'); self.label(c,'Che chữ gốc là dải đen, không xóa thông minh. Bản MKV không che được chữ đã gắn trên video.','CardMuted.TLabel',wraplength=810).grid(row=4,column=0,columnspan=4,sticky='w',pady=(7,0))
        r=ttk.Frame(p); r.pack(fill='x'); self.button(r,'Lưu thiết lập',self.store_settings,True).pack(side='left'); self.button(r,'Kiểm tra môi trường',self.check_environment).pack(side='left',padx=6)
    def restore_cloud_preferences(self):
        # Available provider choices are separate from an authorized run's provider/model.
        try:
            prefs=engine.load_json(DATA/'cloud-ai-preferences.json')
            models=prefs.get('models',{})
            for key in cloud_ai.PROVIDERS:
                try: self.cloud_models[key]=cloud_ai.validate_model(key,models.get(key))
                except (ValueError,AttributeError): pass
            provider=prefs.get('provider')
            if isinstance(provider,str) and provider in cloud_ai.PROVIDER_LABELS:
                self.cloud_provider=provider
        except (OSError,ValueError,AttributeError): pass
    def build_cloud_settings(self,p):
        self.header(p,'Cài đặt','Nhà cung cấp AI cho Tạo phụ đề (nếu bật AI cloud) và Hiệu đính 100 câu.')
        c=self.card(p); c.pack(fill='x',pady=(0,12))
        self.label(c,'Nhà cung cấp và model','Subheading.TLabel').pack(anchor='w')
        self.label(c,'Mặc định dùng Ollama trên máy. Chọn cloud không tự gửi lời thoại; ứng dụng luôn hỏi trước khi bắt đầu hoặc tiếp tục mỗi lượt.',
                   'CardMuted.TLabel',wraplength=710).pack(anchor='w',pady=(6,12))
        names={label:key for key,label in cloud_ai.PROVIDER_LABELS.items()}
        provider=tk.StringVar(value=cloud_ai.PROVIDER_LABELS[self.cloud_provider]); model=tk.StringVar()
        selection=tk.StringVar(); endpoint=tk.StringVar(); status=tk.StringVar()
        ttk.Label(c,textvariable=selection,style='CardMuted.TLabel').pack(anchor='w',pady=(0,6))
        combo=ttk.Combobox(c,textvariable=provider,values=list(names),state='readonly'); combo.pack(fill='x')
        r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(8,6))
        self.label(r,'ID model','CardMuted.TLabel').pack(side='left',padx=(0,12))
        model_entry=ttk.Combobox(r,textvariable=model,exportselection=False); model_entry.pack(side='left',fill='x',expand=True)
        r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(0,6))
        fetch=self.button(r,'Tải danh sách model',lambda:request_catalog(True)); fetch.pack(side='left')
        official=self.button(r,'Danh mục chính thức của Qwen',lambda:open_catalog()); official.pack(side='left',padx=(6,0))
        catalog_hint=tk.StringVar(); catalog_status=tk.StringVar()
        ttk.Label(c,textvariable=catalog_hint,style='CardMuted.TLabel',wraplength=710).pack(anchor='w',pady=(0,6))
        ttk.Label(c,textvariable=catalog_status,style='Card.TLabel',wraplength=710).pack(anchor='w')
        ttk.Label(c,textvariable=endpoint,style='CardMuted.TLabel',wraplength=710).pack(anchor='w')
        self.button(c,'Lưu nhà cung cấp và model',lambda:save_selection(),True).pack(anchor='w',pady=(10,0))
        c=self.card(p); c.pack(fill='x')
        self.label(c,'Khóa API','Subheading.TLabel').pack(anchor='w')
        self.label(c,'Windows Credential Manager giữ khóa theo tài khoản Windows trên máy này. Khóa cũ không hiển thị; nhập khóa mới để thay.',
                   'CardMuted.TLabel',wraplength=710).pack(anchor='w',pady=(6,8))
        key_entry=ttk.Entry(c,show='●',exportselection=False); key_entry.pack(fill='x')
        key_entry.bind('<<Copy>>', lambda _: 'break'); key_entry.bind('<<Cut>>', lambda _: 'break')
        def clear_key():
            if str(key_entry.cget('state'))!='disabled': key_entry.delete(0,'end')
        self.clear_cloud_key=clear_key
        r=ttk.Frame(c,style='Card.TFrame'); r.pack(anchor='w',pady=(8,6))
        save=self.button(r,'Lưu / thay khóa',lambda:store_key()); save.pack(side='left')
        delete=self.button(r,'Xóa khóa',lambda:delete_key()); delete.pack(side='left',padx=6)
        check=self.button(r,'Kiểm tra khóa đã lưu',lambda:request_catalog(False)); check.pack(side='left')
        self.label(c,'Kiểm tra chỉ gửi khóa trong yêu cầu GET danh sách model; không gửi lời thoại, không tạo nội dung, không xác nhận hạn mức hay quyền sinh.',
                   'CardMuted.TLabel',wraplength=710).pack(anchor='w',pady=(3,6))
        ttk.Label(c,textvariable=status,style='Card.TLabel',wraplength=710).pack(anchor='w',pady=(2,0))

        catalogs={}; catalog_results={}
        def current(): return names[provider.get()]
        def show_catalog():
            key=current()
            model_entry.configure(values=catalogs.get(key,()))
            if key=='local': hint=''
            elif cloud_ai.PROVIDERS[key].catalog_url: hint='Mở danh mục quốc tế của Alibaba, chọn model hỗ trợ chat văn bản rồi dán ID.'
            elif key in ('openai','anthropic'): hint='Danh sách API của hãng xếp mục mới trước. Hãy chọn model hỗ trợ văn bản.'
            else: hint='Hiển thị theo thứ tự API của hãng; không suy đoán model mới nhất.'
            catalog_hint.set(hint)
            catalog_status.set(catalog_results.get(key,''))
        def open_catalog():
            config=cloud_ai.PROVIDERS.get(current())
            if config and config.catalog_url: webbrowser.open(config.catalog_url)
        def refresh_key_status():
            key=current()
            enabled=key!='local' and self.cloud_store.supported
            config=cloud_ai.PROVIDERS.get(key)
            for widget in (save,delete,check,key_entry): widget.configure(state='normal' if enabled else 'disabled')
            fetch.configure(state='normal' if enabled and config.models_path else 'disabled')
            if config and config.catalog_url: official.pack(side='left',padx=(6,0))
            else: official.pack_forget()
            if not self.cloud_store.supported:
                status.set('Hệ điều hành này không hỗ trợ lưu và dùng khóa cloud. Hãy chọn Ollama trên máy; không lưu khóa ra tệp.')
            elif key=='local': status.set('Ollama trên máy không cần khóa API.')
            else:
                try:
                    saved=self.cloud_store.read(key) is not None
                    if saved and cloud_ai.PROVIDERS[key].models_path is None:
                        status.set('Đã lưu; chưa xác minh qua danh sách model.')
                    else: status.set('Có khóa đã lưu.' if saved else 'Chưa có khóa đã lưu.')
                except cloud_ai.CloudError as exc: status.set(str(exc))
        def refresh(event=None):
            clear_key()
            key=current()
            selection.set('Đã chọn: '+cloud_ai.PROVIDER_LABELS[self.cloud_provider])
            config=cloud_ai.PROVIDERS.get(key)
            model.set(self.cloud_models.get(key,''))
            model_entry.configure(state='normal' if config else 'disabled')
            show_catalog()
            endpoint.set('Máy chủ cố định: https://'+config.host if config else 'Dùng model Ollama trong Cài đặt nâng cao.')
            refresh_key_status()
        def save_selection():
            key=current(); models=dict(self.cloud_models)
            try:
                if key!='local':
                    models[key]=cloud_ai.validate_model(key,model.get())
                    if self.cloud_store.supported:
                        saved=self.cloud_store.read(key)
                        entered=key_entry.get()
                        if (saved and saved in models[key]) or (entered and entered in models[key]):
                            raise ValueError('ID model không hợp lệ; không nhập khóa API vào ô này.')
                engine.save_json(DATA/'cloud-ai-preferences.json',{'provider':key,'models':models})
            except (cloud_ai.CloudError,ValueError) as exc:
                messagebox.showerror('Cài đặt AI',str(exc),parent=self); return
            except OSError:
                messagebox.showerror('Cài đặt AI','Không lưu được lựa chọn nhà cung cấp và model.',parent=self); return
            self.cloud_provider,self.cloud_models=key,models
            refresh(); self.status.set('Đã lưu nhà cung cấp và model AI.')
        def store_key():
            if self.worker: return
            key=current()
            try: self.cloud_store.write(key,key_entry.get().strip())
            except cloud_ai.CloudError as exc: status.set(str(exc)); return
            finally: clear_key()
            catalogs.pop(key,None); catalog_results.pop(key,None); show_catalog(); refresh_key_status()
        def delete_key():
            if self.worker: return
            key=current(); clear_key()
            if not messagebox.askyesno('Xóa khóa API','Xóa khóa đã lưu cho '+cloud_ai.PROVIDER_LABELS[key]+'?',parent=self,default='no'): return
            try: self.cloud_store.delete(key)
            except cloud_ai.CloudError as exc: status.set(str(exc)); return
            catalogs.pop(key,None); catalog_results.pop(key,None); show_catalog(); refresh_key_status()
        def request_catalog(load_models):
            if self.worker: return
            key=current(); clear_key()
            if key=='local': return
            if cloud_ai.PROVIDERS[key].models_path is None:
                refresh_key_status()
                return
            if load_models:
                catalogs.pop(key,None)
                catalog_results[key]='Đang tải danh sách model…'; show_catalog()
            else: status.set('Đang kiểm tra khóa đã lưu…')
            def query(j):
                j.check()
                token=self.cloud_store.read(key)
                if not token: return key,'Chưa có khóa đã lưu.',None
                j.check(); client=cloud_ai.CloudClient(key,token)
                if load_models:
                    models=client.list_models(j.check)
                    result=(f'Đã tải {len(models)} model từ API hãng. Chọn ID ở ô danh sách rồi lưu.' if models else
                            'API không trả về model phù hợp để liệt kê. Có thể nhập ID từ tài liệu của hãng.')
                    return key,result,models
                client.check_key()
                return key,'API danh sách model đã chấp nhận yêu cầu. Chưa xác minh quyền sinh hoặc hạn mức.',None
            def run(j):
                try:
                    try: result=query(j)
                    except cloud_ai.CloudError as exc: result=key,str(exc),None
                    j.check()
                    return result
                except engine.Cancelled:
                    return key,('Đã dừng tải danh sách model.' if load_models else 'Đã dừng kiểm tra khóa.'),None
            self.launch(run,'cloud_model_list' if load_models else 'cloud_key_check')
        def on_checked(kind,key,result,models):
            if kind=='cloud_model_list':
                if models is not None: catalogs[key]=models
                catalog_results[key]=result
                if current()==key: show_catalog()
            elif current()==key: status.set(result)
            self.status.set(cloud_ai.PROVIDER_LABELS[key]+' · '+result)
        self.on_cloud_key_checked=on_checked
        self.refresh_cloud_settings=refresh_key_status
        combo.bind('<<ComboboxSelected>>',refresh); refresh()
    def check_ollama_models(self):
        if self.worker: return
        self.ollama_models.configure(values=())
        def query(job):
            try: models=engine.ollama_local_models()
            except RuntimeError as exc:
                job.check(); return (),str(exc)
            job.check(); return models,None
        self.launch(query,'ollama_models')
        self.status.set('Đang kiểm tra model Ollama trên máy…')

    def show_ollama_models(self, models, error):
        self.ollama_models.configure(values=models)
        model=self.v['ollama_model'].get().strip()
        if error: self.status.set(error)
        elif model and model not in models and model+':latest' not in models:
            self.status.set(str(engine.OllamaModelMissing(model,models)))
        elif models: self.status.set(f'Có {len(models)} model Ollama cục bộ. Có thể chọn ở ô Model Ollama.')
        else: self.status.set('Ollama chưa có model cục bộ. Tải model cần dùng bằng ollama pull trong Terminal.')

    def use_nllb_without_ollama(self):
        if self.worker: return
        self.cloud_translate.set(False)
        self.reset_cloud_translation_resume()
        self.v['translator'].set('nllb')
        self.v['review_mode'].set('off')
        if self.v['grouping'].get()=='ai': self.v['grouping'].set('smart')
        self.preset.set('Tùy chỉnh')
        self.show('new')
        self.status.set('Đã chọn NLLB cục bộ, không dùng Ollama. Bấm Bắt đầu để chạy; nguồn nhận diện không đổi.')

    def apply_ocr_mask(self):
        try:
            s=self.settings(); self.v['cover_bottom'].set(str(min(40,s.ocr_bottom+s.ocr_offset)))
            self.status.set('Đã đề xuất dải che theo vùng OCR; kiểm tra lại trước khi xuất MP4.')
        except Exception as e: messagebox.showerror('Vùng OCR',str(e),parent=self)
    def show_ocr_preview(self):
        if self.worker: return
        try:
            path=Path(self.source.get()).expanduser(); s=self.settings()
            if not path.is_file(): raise ValueError('Chọn file video cục bộ để xem vùng OCR.')
            d=tk.Toplevel(self); d.title('Xem vùng OCR'); d.geometry('850x560'); d.configure(bg=BG); d.transient(self)
            f=ttk.Frame(d,padding=12); f.pack(fill='both',expand=True)
            self.label(f,'Vùng OCR · khung xanh là vùng được quét','Heading.TLabel').pack(anchor='w')
            row=ttk.Frame(f); row.pack(fill='x',pady=8); self.label(row,'Mốc giây').pack(side='left'); at=tk.StringVar(value='30'); ttk.Entry(row,textvariable=at,width=12).pack(side='left',padx=8)
            pv=tk.Label(f,bg='#080c12',fg=MUTED,text='Chọn mốc giây và xem trước'); pv.pack(fill='both',expand=True)
            results=queue.Queue(); generation=[0]; pending=[None]
            def preview():
                try:
                    seconds=float(at.get()); generation[0]+=1; gen=generation[0]; pv.configure(image='',text='Đang tạo ảnh...')
                    def run():
                        try: results.put((gen,engine.ocr_preview(path,s,seconds),None))
                        except Exception as e: results.put((gen,None,str(e)))
                    threading.Thread(target=run,daemon=True).start()
                except Exception as e: pv.configure(image='',text=str(e))
            def tick():
                try:
                    while True:
                        gen,png,error=results.get_nowait()
                        if gen!=generation[0]: continue
                        if error: pv.configure(image='',text=error[:250]); continue
                        pv.image=tk.PhotoImage(data=base64.b64encode(png).decode('ascii')); pv.configure(image=pv.image,text='')
                except queue.Empty: pass
                pending[0]=d.after(100,tick)
            def close():
                if pending[0] is not None: d.after_cancel(pending[0])
                d.destroy()
            d.protocol('WM_DELETE_WINDOW',close); self.button(row,'Xem trước',preview,True).pack(side='left'); pending[0]=d.after(100,tick); preview()
        except Exception as e: messagebox.showerror('Vùng OCR',str(e),parent=self)
    def build_log(self,p):
        self.header(p,'Nhật ký & môi trường','Theo dõi tiến trình, lỗi xử lý và các thành phần đã cài đặt.'); r=ttk.Frame(p); r.pack(fill='x',pady=(0,8)); self.button(r,'Kiểm tra môi trường',self.check_environment).pack(side='left'); self.button(r,'Sao chép nhật ký',self.copy_log).pack(side='left',padx=6); self.button(r,'Mở thư mục log',lambda:self.open_path(DATA)).pack(side='right'); self.log=self.text_box(p,18); self.log.configure(state='disabled',font=('Consolas' if sys.platform=='win32' else 'monospace',10)); self.log.pack(fill='both',expand=True)
    def log_line(self,text):
        line=f'[{time.strftime("%H:%M:%S")}] {text}\n'; self.log.configure(state='normal'); self.log.insert('end',line); self.log.see('end'); self.log.configure(state='disabled')
        try:
            DATA.mkdir(parents=True,exist_ok=True)
            with (DATA/'studio.log').open('a',encoding='utf-8') as f: f.write(line)
        except OSError: pass
    def copy_log(self): self.clipboard_clear(); self.clipboard_append(self.log.get('1.0','end'))
    def check_environment(self):
        if self.worker: return
        self.show('log'); self.launch(lambda j:engine.check_environment(),'environment')
    def store_settings(self):
        try: self.save_preferences(); self.preset.set('Tùy chỉnh'); self.status.set('Đã lưu thiết lập.')
        except Exception as e: messagebox.showerror('Thiết lập',str(e),parent=self)
    def glossary_dialog(self):
        d=tk.Toplevel(self); d.title('Từ điển nhân vật'); d.geometry('660x520'); d.configure(bg=BG); d.transient(self); d.grab_set(); f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); self.label(f,'Tên gốc → tên Việt / thay thế bản dịch',style='Heading.TLabel').pack(anchor='w'); self.label(f,'names dành cho Ollama; replace_vi dùng cả NLLB và Ollama.','Muted.TLabel',wraplength=600).pack(anchor='w',pady=8); t=self.text_box(f,18); t.pack(fill='both',expand=True)
        try: import json; t.insert('1.0',json.dumps(engine.load_glossary(self.v['glossary'].get()),ensure_ascii=False,indent=2))
        except Exception as e: t.insert('1.0','{"names": {}, "replace_vi": {}}'); self.status.set(str(e))
        def save():
            try:
                import json; obj=json.loads(t.get('1.0','end')); target=DATA/'glossary.json'; target.parent.mkdir(parents=True,exist_ok=True)
                for key in ('names','replace_vi'):
                    v=obj.get(key,{})
                    if not isinstance(v,dict) or not all(isinstance(a,str) and a and isinstance(b,str) and b for a,b in v.items()): raise ValueError('Từ điển phải gồm các cặp chuỗi không rỗng.')
                engine.save_json(target,obj); self.v['glossary'].set(str(target)); self.save_preferences(); d.destroy(); self.status.set('Đã lưu từ điển riêng. Dịch lại để áp dụng.')
            except Exception as e: messagebox.showerror('Từ điển',str(e),parent=d)
        self.button(f,'Lưu từ điển riêng',save,True).pack(anchor='e',pady=8)
    def launch(self,func,kind,*,youtube_source=None):
        if self.worker: return
        self.stop=threading.Event(); self.percent.set(0); self.progress_label.set('0%'); self.status.set('Đang xử lý...'); self.started_at=time.monotonic()
        for b in self.busy_buttons: b.configure(state='disabled')
        self.cancel.configure(state='normal'); self.edit.configure(state='disabled'); job=engine.Job(lambda t:self.events.put(('log',t)),lambda p,t:self.events.put(('progress',(p,t))),self.stop)
        def run():
            try: self.events.put(('done',(kind,func(job))))
            except engine.Cancelled as e: self.events.put(('cancelled',str(e)))
            except engine.YouTubeDownloadError as e:
                self.events.put(('youtube_error',(str(e),e.offer_local,youtube_source,traceback.format_exc())))
            except engine.OllamaModelMissing as e:
                self.events.put(('ollama_model_missing',(e.available,str(e))))
            except Exception as e: self.events.put(('error',(str(e),traceback.format_exc())))
        self.worker=threading.Thread(target=run,daemon=True); self.worker.start()
    def reset_cloud_translation_resume(self):
        self.cloud_translation_resume=None
    def authorize_cloud_translation(self,s):
        provider,model=(self.cloud_translation_resume or
                        (self.cloud_provider,self.cloud_models.get(self.cloud_provider,'')))
        if provider=='local' or not model:
            raise ValueError('Chọn nhà cung cấp cloud, lưu ID model và khóa API trong 00 Cài đặt.')
        if not self.cloud_store.supported:
            raise cloud_ai.CloudError('unsupported','Hệ điều hành này không hỗ trợ dùng khóa cloud. Bỏ chọn AI cloud để dịch trên máy.')
        model=cloud_ai.validate_model(provider,model)
        token=self.cloud_store.read(provider)
        if not token:
            raise cloud_ai.CloudError('auth','Chưa có khóa API đã lưu cho nhà cung cấp này. Thêm khóa trong 00 Cài đặt.')
        grouping='smart' if s.grouping=='ai' else s.grouping
        settings=dataclasses.replace(s,translator='cloud',cloud_provider=provider,cloud_model=model,grouping=grouping,review_mode='off')
        settings.validate()
        client=cloud_ai.CloudClient(provider,token)
        client.reject_token(dataclasses.asdict(settings))
        consent=messagebox.askyesno('Xác nhận gửi văn bản để dịch AI cloud',
            f'Nhà cung cấp: {client.config.label}\nModel: {model}\n\n'
            'Lượt này có thể gửi toàn bộ lời thoại tiếng Trung từ nguồn đã chọn, các câu lân cận, '
            'các bản dịch liền trước, mục từ điển liên quan và ghi chú phim. Không tự đính kèm tệp SRT, đường dẫn, '
            'video, ảnh hoặc âm thanh. Chỉ gửi văn bản bạn được phép chia sẻ. Nhận diện vẫn chạy trên máy. Gộp câu bằng Ollama chuyển sang smart, '
            'kiểm định Ollama tự động tắt cho lượt này. Nhà cung cấp có thể tính phí và áp dụng chính sách lưu dữ liệu.\n\n'
            'Bạn đồng ý gửi văn bản cho lượt này?',parent=self,default='no')
        return (settings,client) if consent else None
    def start_job(self):
        if self.worker: return
        try:
            source=self.source.get().strip(); s=self.settings()
            if not source: raise ValueError('Chưa chọn nguồn phim.')
            if source.startswith(('http://','https://')):
                engine.youtube_id(source)
                if not s.allow_youtube: raise ValueError('Xác nhận quyền tải video YouTube trước.')
            if not self.ensure_saved(): return
            engine.check_tools()
            youtube_source=source if source.startswith(('http://','https://')) else None
            run=lambda j:engine.process(source,s,j)
            if self.cloud_translate.get():
                authorized=self.authorize_cloud_translation(s)
                if authorized is None: return
                cloud_settings,client=authorized
                run=lambda j:engine.process(source,cloud_settings,j,cloud_client=client)
            self.save_preferences(); self.youtube_local.pack_forget()
            self.launch(run,'process',youtube_source=youtube_source); self.show('log')
        except Exception as e: messagebox.showerror('Không thể bắt đầu',str(e),parent=self)
    def cancel_job(self): self.stop.set(); self.status.set('Đang dừng tại điểm an toàn...'); self.cancel.configure(state='disabled')
    def finished(self):
        self.worker=None; self.cancel.configure(state='disabled'); self.edit.configure(state='normal')
        for b in self.busy_buttons: b.configure(state='normal')
        if self.repair_reload is not None:
            path,filtered=self.repair_reload; self.repair_reload=None
            try:
                if self.load_project(path,force=True):
                    self.only_issues.set(filtered); self.refresh_rows()
            except Exception as exc:
                self.log_line('Không nạp lại được bản biên tập: '+str(exc))
                messagebox.showerror('Nạp lại phụ đề',str(exc),parent=self)
    def poll(self):
        try:
            for _ in range(200):
                kind,data=self.events.get_nowait()
                if kind=='log': self.log_line(data)
                elif kind=='progress':
                    p,t=data; self.percent.set(p); self.progress_label.set(f'{p:.0f}%'); self.status.set(t)
                elif kind=='done':
                    typ,result=data; self.finished()
                    if typ not in ('repair','context_review') or not result.get('stopped'):
                        self.percent.set(100); self.progress_label.set('100%')
                    self.status.set('Hoàn tất')
                    try:
                        if typ=='process' and result: self.load_project(Path(result[-1])/'project.json',force=True)
                        elif typ in ('render','dub_render'):
                            self.log_line('Video: '+str(result)); self.status.set('Đã xuất video · '+str(result)); self.show('editor')
                            if typ=='dub_render':
                                if messagebox.askyesno('Đã xuất video lồng tiếng',
                                    f'Đã xuất: {result}\n\n«Lồng tiếng Việt» (vie) là track mặc định. '
                                    'Các track gốc vẫn có thể chọn trong trình phát. Nếu vẫn nghe tiếng gốc, '
                                    'chọn lại «Lồng tiếng Việt» trong menu âm thanh.\n\nMở video vừa xuất?',parent=self):
                                    self.open_path(result)
                            else: messagebox.showinfo('Hoàn tất','Đã xuất: '+str(result),parent=self)
                        elif typ in ('repair','context_review'):
                            msg=f'Đã sửa {result["fixed"]} câu; {result["failed"]} chưa sửa được; {result["skipped"]} giữ nguyên.'
                            if result.get('nllb_fixed',0): msg+=f' NLLB đã sửa {result["nllb_fixed"]} câu; nên rà soát bản dịch dự phòng.'
                            if result.get('paused'): msg+=f' Đã kiểm tra thêm {result["session_reviewed"]} câu trong lượt này. Còn {result["remaining"]} câu. Mở Hiệu đính 100 câu và bấm tiếp tục.'
                            elif result['stopped']: msg+=f' Dừng an toàn, còn {result["remaining"]} câu chưa xử lý.'
                            if result.get('backup'): self.log_line('Bản sao lưu: '+result['backup'])
                            self.log_line(msg); self.status.set(msg); self.show('editor')
                            messagebox.showinfo('Hiệu đính theo ngữ cảnh' if typ=='context_review' else 'Dịch lại chọn lọc',msg+' Các thay đổi thành công đã lưu vào edited.vi.srt.',parent=self)
                        elif typ=='concat_editor': self.status.set('Đã gửi yêu cầu mở dự án Concat · '+str(result))
                        elif typ in ('cloud_key_check','cloud_model_list'): self.on_cloud_key_checked(typ,*result)
                        elif typ=='ollama_models': self.show_ollama_models(*result)
                        elif typ=='inspect': self.info.set(result); self.status.set('Đã kiểm tra nguồn')
                        elif typ=='environment':
                            for name,ok,detail in result: self.log_line(f'{name}: {"OK" if ok else "CHƯA CÓ"} — {detail}')
                    except Exception as e: self.log_line(str(e)); messagebox.showerror('Kết quả',str(e),parent=self)
                elif kind=='cancelled': self.finished(); self.status.set(data); self.log_line(data)
                elif kind=='ollama_model_missing':
                    models,message=data
                    self.finished(); self.log_line(message)
                    self.show_ollama_models(models,message); self.show('settings')
                    self.settings_canvas.yview_moveto(0)
                    self.ollama_models.focus_set()
                elif kind=='youtube_error':
                    message,offer_local,source,detail=data
                    self.finished(); self.status.set(message); self.log_line(detail)
                    if offer_local and source is not None and self.source.get().strip()==source:
                        self.info.set(message); self.youtube_local.pack(anchor='w',pady=(6,0)); self.show('new')
                    else:
                        self.show('log'); messagebox.showerror('Tải YouTube',message,parent=self)
                elif kind=='error': self.finished(); self.status.set('Có lỗi · checkpoint hoàn tất vẫn được giữ.'); self.log_line(data[1]); self.show('log'); messagebox.showerror('Lỗi xử lý',data[0][-1600:],parent=self)
                elif kind=='preview':
                    gen,png=data
                    if gen==self.preview_generation:
                        self.preview_image=tk.PhotoImage(data=base64.b64encode(png).decode('ascii')); self.preview_box.configure(image=self.preview_image,text='',height=0)
                elif kind=='preview_error':
                    gen,msg=data
                    if gen==self.preview_generation: self.preview_box.configure(image='',text=msg[:250],height=8)
        except queue.Empty: pass
        finally: self.poll_id=self.after(100,self.poll)
    def open_project(self):
        if self.worker: return
        p=filedialog.askopenfilename(title='Mở dự án',filetypes=[('Project JSON','*.json')],initialdir=self.v['output'].get())
        if p:
            try: self.load_project(Path(p))
            except Exception as e: messagebox.showerror('Dự án',str(e),parent=self)
    def load_project(self,path,force=False,resume=False):
        if not force and not self.ensure_saved(): return False
        m=engine.load_json(path); v=Path(m['video']); root=Path(m.get('revision',path.parent)); auto=Path(m['vi']); edited=root/'edited.vi.srt'
        if not v.is_file(): raise ValueError('Không tìm thấy video nguồn. Hãy đưa video về đúng vị trí ban đầu.')
        if m.get('source_identity') and m['source_identity']!=engine.file_id(v): raise ValueError('Video nguồn đã thay đổi; hãy tạo dự án mới.')
        defaults=dataclasses.asdict(engine.Settings(output=self.v['output'].get()))
        for k in ('source_mode','ocr_profile','ocr_device','ocr_fps','ocr_threads','ocr_bottom','ocr_center','ocr_offset','grouping','review_mode'):
            self.v[k].set(defaults[k])
        saved=m.get('settings',{}); was_cloud=saved.get('translator')=='cloud'
        for k,val in saved.items():
            if k in self.v and k not in ('allow_youtube','cloud_provider','cloud_model'):
                self.v[k].set('nllb' if was_cloud and k=='translator' else val)
        self.v['allow_youtube'].set(False); self.source.set(str(v)); self.preset.set('Tùy chỉnh'); self.display_mode.set({'srt':'SRT / ASS — kiểm tra trước','hard':'MP4 — phụ đề cố định','soft':'MKV — bật / tắt phụ đề'}.get(self.v['mode'].get(),'SRT / ASS — kiểm tra trước'))
        pending=resume or not m.get('complete_subtitles',auto.exists()) or not auto.exists()
        self.cloud_translate.set(was_cloud and pending)
        if pending:
            if was_cloud:
                self.cloud_translation_resume=(saved.get('cloud_provider',''),saved.get('cloud_model',''))
            self.show('new'); self.status.set('Đã nạp thiết lập. Bấm Bắt đầu / Tiếp tục xử lý.'); return False
        active=edited if edited.exists() else auto; cues=engine.read_srt(active); zh=engine.read_srt(m['zh']) if Path(m['zh']).exists() else []
        self.loading=True; self.project=(root,v,m); self.project_file=Path(path); self.cues=cues; self.zh=zh; self.zh_times=[c.start for c in zh]; self.active_srt=active; self.dirty=False; self.selected=None; self.search.set(''); self.only_issues.set(False); self.project_label.set(f'{v.name}  |  {engine.timestamp(m["duration"])}  |  {active.name}'); self.loading=False; self.refresh_rows(select=0); self.show('editor'); self.status.set('Đã mở dự án.'); return True
    def source_text(self,c):
        if not self.zh: return ''
        j=bisect.bisect_left(self.zh_times,c.start); ids=range(max(0,j-2),min(len(self.zh),j+3)); nearest=min(ids,key=lambda i:abs(self.zh[i].start-c.start)); return self.zh[nearest].text
    def draft_changed(self):
        if self.selected is None or not 0<=self.selected<len(self.cues): return False
        try: return self.current_cue()!=self.cues[self.selected]
        except (ValueError,TypeError): return True
    def ensure_saved(self):
        if not self.project or not (self.dirty or self.draft_changed()): return True
        answer=messagebox.askyesnocancel('Thay đổi chưa lưu','Lưu bản phụ đề đang chỉnh sửa?',parent=self)
        if answer is None: return False
        if answer: return self.save_edits()
        # Discard explicitly by restoring the saved version, not by silently dropping changes.
        self.cues=engine.read_srt(self.active_srt); self.dirty=False; self.selected=None; self.refresh_rows(select=0); return True
    def refresh_rows(self,select=None):
        if self.loading or not self.project: return
        old=self.selected if select is None else select; q=self.search.get().casefold().strip(); flags=engine.quality_report(self.cues,self.project[2]['duration'])
        try: glossary=engine.load_glossary(self.project[2].get('settings',{}).get('glossary',''))
        except (OSError,ValueError,TypeError): glossary={}
        for i,c in enumerate(self.cues):
            extra=engine.pipeline.translation_issues(self.source_text(c),c.text,glossary,c.end-c.start)
            if extra: flags[i]=list(dict.fromkeys(flags.get(i,[])+extra))
        self.flags=flags
        self.tree.delete(*self.tree.get_children()); visible=[]
        for i,c in enumerate(self.cues):
            if self.only_issues.get() and i not in flags: continue
            if q and q not in (c.text+' '+self.source_text(c)+' '+engine.timestamp(c.start)).casefold(): continue
            k=str(i); visible.append(k); self.tree.insert('','end',iid=k,values=(i+1,engine.timestamp(c.start),c.text,', '.join(flags.get(i,[]))),tags=('warn',) if i in flags else ())
        self.qc_label.set(f'{len(visible)}/{len(self.cues)} câu  ·  {len(flags)} cần rà soát'+('  ·  Chưa lưu' if self.dirty else ''))
        if old is not None and str(old) in visible: self.tree.selection_set(str(old)); self.tree.focus(str(old)); self.tree.see(str(old)); self.select_cue()
        elif visible and self.selected is None: self.tree.selection_set(visible[0]); self.select_cue()
    def select_cue(self,event=None):
        if self.loading or self.worker: return
        sel=self.tree.selection()
        if not sel: return
        i=int(sel[0]); prev=self.selected
        if prev==i: return
        if prev is not None and self.draft_changed():
            if not self.apply_cue(refresh=False):
                if self.tree.exists(str(prev)): self.tree.selection_set(str(prev))
                return
        self.selected=i; c=self.cues[i]; self.from_time.set(engine.timestamp(c.start)); self.to_time.set(engine.timestamp(c.end)); self.edit.delete('1.0','end'); self.edit.insert('1.0',c.text); self.orig.configure(state='normal'); self.orig.delete('1.0','end'); self.orig.insert('1.0',self.source_text(c)); self.orig.configure(state='disabled'); self.preview_generation+=1; self.preview_box.configure(image='',text='Bấm Xem khung hình',height=8)
    def current_cue(self):
        if self.selected is None: raise ValueError('Chưa chọn câu.')
        c=engine.Cue(engine.parse_time(self.from_time.get()),engine.parse_time(self.to_time.get()),engine.clean_text(self.edit.get('1.0','end')))
        if not engine.valid_cue(c) or c.end>self.project[2]['duration']+.05: raise ValueError('Thời gian hoặc nội dung không hợp lệ.')
        return c
    def apply_cue(self,refresh=True):
        if self.worker: return False
        try:
            c=self.current_cue(); i=self.selected
            if (i>0 and c.start<self.cues[i-1].start) or (i+1<len(self.cues) and c.start>self.cues[i+1].start): raise ValueError('Mốc bắt đầu không được đảo thứ tự câu.')
            if c!=self.cues[i]: self.cues[i]=c; self.dirty=True
            if refresh: self.refresh_rows(select=i)
            elif self.tree.exists(str(i)): self.tree.item(str(i),values=(i+1,engine.timestamp(c.start),c.text,'Đã sửa'))
            self.status.set('Đã áp dụng câu; Ctrl+S để lưu.'); return True
        except Exception as e: messagebox.showerror('Phụ đề',str(e),parent=self); return False
    def move(self,step):
        if self.selected is None or not self.apply_cue(): return
        ids=self.tree.get_children(); current=str(self.selected)
        if current in ids:
            k=ids.index(current)+step
            if 0<=k<len(ids): self.tree.selection_set(ids[k]); self.tree.see(ids[k]); self.select_cue()
    def delete_cue(self):
        if self.worker or self.selected is None or not self.project or len(self.cues)<=1: return
        if not messagebox.askyesno('Xóa câu','Xóa câu phụ đề đang chọn?',parent=self): return
        i=self.selected; self.cues.pop(i); self.selected=None; self.dirty=True; self.refresh_rows(select=min(i,len(self.cues)-1))
    def add_cue(self):
        if self.worker or not self.project: return
        if self.selected is not None and not self.apply_cue(): return
        d=tk.Toplevel(self); d.title('Thêm câu'); d.configure(bg=BG); d.transient(self); d.grab_set(); f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); a=tk.StringVar(value='0'); b=tk.StringVar(value='1'); self.label(f,'Bắt đầu / kết thúc (giây hoặc HH:MM:SS,mmm)').pack(anchor='w'); ttk.Entry(f,textvariable=a).pack(fill='x',pady=4); ttk.Entry(f,textvariable=b).pack(fill='x',pady=4); t=self.text_box(f,4); t.pack(fill='x',pady=4)
        def save():
            try:
                c=engine.Cue(engine.parse_time(a.get()),engine.parse_time(b.get()),engine.clean_text(t.get('1.0','end')))
                if not engine.valid_cue(c) or c.end>self.project[2]['duration']+.05: raise ValueError('Câu không hợp lệ.')
                self.cues.append(c); self.cues.sort(key=lambda x:x.start); i=self.cues.index(c); self.selected=None; self.dirty=True; self.refresh_rows(select=i); d.destroy()
            except Exception as e: messagebox.showerror('Thêm câu',str(e),parent=d)
        self.button(f,'Thêm',save,True).pack(anchor='e',pady=6)
    def replace_dialog(self):
        if self.worker or not self.project: return
        if self.selected is not None and not self.apply_cue(): return
        d=tk.Toplevel(self); d.title('Tìm và thay thế'); d.configure(bg=BG); d.transient(self); d.grab_set(); f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); a=tk.StringVar(); b=tk.StringVar(); self.label(f,'Tìm trong toàn bộ bản dịch (phân biệt hoa thường)').pack(anchor='w'); ttk.Entry(f,textvariable=a).pack(fill='x',pady=4); self.label(f,'Thay bằng').pack(anchor='w'); ttk.Entry(f,textvariable=b).pack(fill='x',pady=4)
        def save():
            if not a.get(): return
            new=[engine.Cue(c.start,c.end,engine.clean_text(c.text.replace(a.get(),b.get()))) for c in self.cues]; n=sum(x!=y for x,y in zip(new,self.cues))
            if not all(engine.valid_cue(c) for c in new): messagebox.showerror('Thay thế','Có câu bị rỗng sau khi thay thế.',parent=d); return
            self.cues=new; self.selected=None; self.dirty=self.dirty or bool(n); self.refresh_rows(select=0); self.status.set(f'Đã thay thế {n} câu.'); d.destroy()
        self.button(f,'Thay thế tất cả',save,True).pack(anchor='e',pady=6)
    def save_edits(self):
        if not self.project or self.worker: return False
        try:
            if self.selected is not None and not self.apply_cue(): return False
            path=self.project[0]/'edited.vi.srt'; engine.write_srt(path,self.cues,wrap=True); self.active_srt=path; self.dirty=False; self.refresh_rows(); self.status.set('Đã lưu '+path.name); return True
        except Exception as e: messagebox.showerror('Lưu phụ đề',str(e),parent=self); return False
    def preview_cue(self):
        if self.selected is None: return
        try:
            c=self.current_cue(); s=self.settings(); v=self.project[1]; w=max(180,self.preview_box.winfo_width()-6); h=max(120,self.preview_box.winfo_height()-4); self.preview_generation+=1; gen=self.preview_generation; self.preview_box.configure(image='',text='Đang tạo khung hình...',height=8)
            def run():
                try: self.events.put(('preview',(gen,engine.preview(v,c,s,w,h))))
                except Exception as e: self.events.put(('preview_error',(gen,str(e))))
            threading.Thread(target=run,daemon=True).start()
        except Exception as e: messagebox.showerror('Xem trước',str(e),parent=self)
    def open_video_editor(self):
        if self.worker: return
        if not self.project:
            messagebox.showinfo('Bàn dựng video','Mở một bản dịch trước khi vào bàn dựng.',parent=self); return
        from video_edit_ui import VideoEditor
        root,video,_=self.project
        manifest=(root/'video-edit'/'timeline.json').absolute()
        if self.video_editor is not None and self.video_editor.winfo_exists():
            if self.video_editor.manifest==manifest:
                self.video_editor.deiconify(); self.video_editor.lift(); return
            if not self.video_editor.close(): return
        def saved_translation():
            if not self.project or self.project[:2] != (root,video) or self.worker or not self.active_srt:
                raise ValueError('Mở lại đúng bản dịch và lưu phụ đề trước khi nhập.')
            return self.active_srt if self.ensure_saved() else None
        try:
            self.video_editor=VideoEditor(self,manifest,video,saved_translation)
        except (OSError,ValueError,RuntimeError) as exc:
            messagebox.showerror('Không mở được bàn dựng',str(exc),parent=self)

    def open_concat_editor(self):
        if self.worker or not self.project or not self.active_srt or not self.ensure_saved(): return
        from editor_handoff import ensure_concat_runtime, launch_editor, prepare_concat_project
        root,video,_=self.project; subtitles=self.active_srt
        def open_concat(job):
            executable=ensure_concat_runtime(DATA,job)
            job.progress(90,'Đang mở dự án Concat cục bộ…')
            native=prepare_concat_project(executable,video,subtitles,root,job)
            job.check()
            launch_editor('concat',executable,concat_project=native)
            return native
        self.launch(open_concat,'concat_editor')
        self.status.set('Đang chuẩn bị trình biên tập Concat…')

    def concat_dub_dialog(self):
        if self.worker or not self.project or not self.active_srt: return
        indices=tuple(sorted(map(int,self.tree.selection())))
        before=list(self.cues)
        if self.selected is not None and self.draft_changed():
            try: before[self.selected]=self.current_cue()
            except ValueError: pass
        if not self.ensure_saved(): return
        from editor_handoff import add_concat_dubbing, ensure_concat_runtime, launch_editor, prepare_concat_project
        from omnivoice_worker import MAX_SPEED, MIN_SPEED, VOICE_PRESETS
        from video_dub_export import installed_config, subtitle_digest
        from video_dubbing import validate_config

        root,video,_=self.project; subtitles=Path(self.active_srt)
        try:
            signature=subtitle_digest(subtitles)
            saved=engine.read_srt(subtitles)
            def srt_key(cue):
                return engine.timestamp(cue.start),engine.timestamp(cue.end),engine.clean_text(cue.text)
            if [srt_key(c) for c in saved]!=[srt_key(c) for c in self.cues] or subtitle_digest(subtitles)!=signature:
                raise ValueError('Phụ đề trên đĩa khác bảng đang mở. Hãy mở lại dự án trước khi tạo giọng.')
            selection_valid=len(saved)==len(before) and all(
                srt_key(saved[i])==srt_key(before[i]) for i in indices)
        except (OSError,ValueError) as exc:
            messagebox.showerror('Lồng tiếng Concat',str(exc),parent=self); return

        d=tk.Toplevel(self); d.title('Giọng Việt trên timeline Concat'); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True)
        self.label(f,'Phạm vi lồng tiếng · OmniVoice cục bộ','Heading.TLabel').pack(anchor='w')
        scope=tk.StringVar(value='all')
        ttk.Radiobutton(f,text=f'Toàn bộ phụ đề ({len(saved)} câu)',variable=scope,value='all').pack(anchor='w',pady=(6,0))
        selected_scope=ttk.Radiobutton(f,text=f'Chỉ các câu đang chọn ({len(indices)})',variable=scope,value='selected')
        selected_scope.pack(anchor='w')
        if not indices or not selection_valid: selected_scope.state(['disabled'])
        self.label(f,'Lưu và đóng dự án trong Concat nếu đang mở. Mỗi câu được thêm thành một clip âm thanh mới. '
                   'Khi tạo lại, xóa hoặc tắt tiếng clip cũ trong Concat để tránh chồng giọng.',
                   'Muted.TLabel',wraplength=470).pack(anchor='w',pady=(6,12))
        voices={label:key for key,(label,_) in VOICE_PRESETS.items()}
        row=ttk.Frame(f); row.pack(fill='x')
        self.label(row,'Giọng Việt').pack(side='left',padx=(0,6))
        voice=ttk.Combobox(row,state='readonly',values=tuple(voices),width=25)
        voice.current(0); voice.pack(side='left',fill='x',expand=True)
        self.label(row,'Tốc độ (×)').pack(side='left',padx=(10,6))
        speed=tk.StringVar(value='1.00')
        ttk.Spinbox(row,textvariable=speed,from_=MIN_SPEED,to=MAX_SPEED,increment=.05,width=6).pack(side='right')

        def speech_config():
            rate=float(speed.get().strip().replace(',','.'))
            return dataclasses.replace(installed_config(),voice=voices[voice.get()],speed=rate)

        def submit():
            chosen=indices if scope.get()=='selected' else tuple(range(len(saved)))
            try:
                if subtitle_digest(subtitles)!=signature:
                    raise ValueError('Phụ đề đã đổi; hãy chọn lại câu trước khi tạo giọng.')
                if any(engine.is_deferred(saved[i].text) for i in chosen):
                    raise ValueError('Hãy sửa các câu [CHƯA DỊCH] trước khi lồng tiếng.')
                config=speech_config()
                validate_config(config)
            except (OSError,ValueError) as exc:
                messagebox.showerror('Lồng tiếng Concat',str(exc),parent=d); return
            d.destroy()

            def run(job):
                executable=ensure_concat_runtime(DATA,job)
                native=prepare_concat_project(executable,video,subtitles,root,job,expected_srt=signature)
                add_concat_dubbing(executable,native,subtitles,chosen,config,job,expected_srt=signature)
                job.progress(95,'Đã lưu các clip giọng Việt, đang mở Concat…')
                launch_editor('concat',executable,concat_project=native)
                return native

            self.launch(run,'concat_editor')
            self.status.set('Đang chuẩn bị giọng Việt cho timeline Concat…')

        listen_stop=None
        listening=queue.Queue()
        pending=None

        def poll_sample():
            nonlocal pending,listen_stop
            pending=None
            try: state,detail=listening.get_nowait()
            except queue.Empty: state=None; detail=None
            if state=='playing' and not listen_stop.is_set():
                audition_status.configure(text='Đang phát mẫu…')
            if state in ('done','error'):
                stopped=listen_stop.is_set()
                listen_stop=None
                audition.configure(text='Nghe mẫu giọng')
                create.state(['!disabled'])
                audition_status.configure(text='')
                if state=='error' and not stopped: messagebox.showerror('Nghe mẫu giọng',detail,parent=d)
            else:
                pending=d.after(100,poll_sample)

        def listen_sample():
            nonlocal listen_stop,pending
            if listen_stop is not None:
                listen_stop.set()
                audition_status.configure(text='Đang dừng…')
                return
            try:
                from video_dubbing import listen_to_voice_sample
                config=speech_config()
            except (OSError,ValueError) as exc:
                messagebox.showerror('Nghe mẫu giọng',str(exc),parent=d); return
            listen_stop=threading.Event()
            job=engine.Job(log=lambda _:None,stop=listen_stop)
            audition.configure(text='Dừng nghe')
            audition_status.configure(text='Đang chuẩn bị mẫu cục bộ…')
            create.state(['disabled'])

            def run():
                try: listen_to_voice_sample(config,job,on_playing=lambda:listening.put(('playing',None)))
                except engine.Cancelled: listening.put(('done',None))
                except Exception as exc: listening.put(('error',str(exc)))
                else: listening.put(('done',None))

            threading.Thread(target=run).start()
            pending=d.after(100,poll_sample)

        def close_sample(event):
            if event.widget is not d: return
            if listen_stop is not None: listen_stop.set()
            if pending is not None: d.after_cancel(pending)

        actions=ttk.Frame(f); actions.pack(fill='x',pady=(12,0))
        audition=self.button(actions,'Nghe mẫu giọng',listen_sample); audition.pack(side='left')
        create=self.button(actions,'Tạo và mở Concat',submit,True); create.pack(side='right')
        audition_status=self.label(f,'','Muted.TLabel'); audition_status.pack(anchor='w',pady=(4,0))
        d.bind('<Destroy>',close_sample,add='+')

    def video_review_dialog(self):
        if self.worker or not self.project or not self.cues or not self.active_srt:
            return
        if not self.ensure_saved(): return
        root,video,meta=self.project
        lock_root=root.parent.parent if root.parent.name=='revisions' else root
        source=Path(meta['zh']) if meta.get('zh') else None
        if source is not None and not source.is_file(): source=None
        try:
            with engine.project_lock(lock_root):
                session=manual_subtitles.ManualSession(source,self.active_srt,self.zh,self.cues,
                    read_srt=engine.read_srt,write_srt=lambda p,c:engine.write_srt(p,c,wrap=True),write_backup=engine.atomic_text)
            from video_cleanup_plan import PlanStore
            from video_cleanup_session import CleanupSession
            duration_ms=round(meta['duration']*1000)
            store=PlanStore(root,video,duration_ms,engine.project_lock)
            previous={}
            if root.resolve().parent == (lock_root/'revisions').resolve():
                for revision in sorted(root.resolve().parent.iterdir()):
                    if (revision != root.resolve() and revision.is_dir() and revision.resolve() == revision
                            and (revision/'video-cleanup.json').is_file()):
                        previous[revision.name]=PlanStore(revision,video,duration_ms,engine.project_lock)
            cleanup_session=CleanupSession(store,video,previous)
            review=video_review.VideoReview(video,session,lambda:engine.project_lock(lock_root),
                selected=self.selected if self.selected is not None and 0<=self.selected<len(session.cues) else 0,
                cover=int(self.v['cover_bottom'].get()), duration=meta['duration'],
                font_size=int(self.v['font_size'].get()), cleanup=cleanup_session)
        except Exception as exc:
            messagebox.showerror('Biên tập cùng video',str(exc),parent=self); return
        d=tk.Toplevel(self); d.title('Biên tập cùng video'); d.geometry('590x270'); d.minsize(480,240); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True)
        self.label(f,'Đang mở bàn biên tập video','Heading.TLabel').pack(anchor='w')
        self.label(f,'Bàn biên tập chạy trên trình duyệt của máy này. Giữ cửa sổ Vietsub Studio mở; bấm Kết thúc biên tập trong trình duyệt để quay về.', 'Muted.TLabel',wraplength=540).pack(anchor='w',pady=(10,8))
        self.label(f,'Phim và phụ đề không được tải lên mạng. Không cần dịch lại hoặc render lại phim.', 'Muted.TLabel',wraplength=540).pack(anchor='w',pady=(0,10))
        status=tk.StringVar(value='Đã mở phiên cục bộ.'); ttk.Label(f,textvariable=status,style='Muted.TLabel',wraplength=540).pack(anchor='w')
        row=ttk.Frame(f); row.pack(side='bottom',fill='x',pady=8)
        pending=[None]
        def open_tab():
            try:
                if not webbrowser.open(review.url,new=2):
                    status.set('Không tự mở được trình duyệt. Sao chép địa chỉ và mở thủ công.')
            except (OSError,webbrowser.Error):
                status.set('Không tự mở được trình duyệt. Sao chép địa chỉ và mở thủ công.')
        def copy_url():
            d.clipboard_clear(); d.clipboard_append(review.url); status.set('Đã sao chép địa chỉ phiên cục bộ.')
        def cleanup(event=None):
            if event is not None and event.widget is not d: return
            if pending[0] is not None:
                try: d.after_cancel(pending[0])
                except tk.TclError: pass
                pending[0]=None
            review.close()
        def close(force=False):
            if not force and not messagebox.askyesno('Đóng phiên biên tập','Các câu chưa bấm Lưu trong trình duyệt sẽ không được lưu. Đóng phiên?',parent=d): return
            cleanup(); d.destroy()
            self.v['font_size'].set(str(review.font_size))
            if session.saved:
                self.active_srt=session.dest; self.cues=list(session.cues); self.dirty=False; self.selected=None
                self.project_label.set(f'{video.name}  |  {engine.timestamp(meta["duration"])}  |  {session.dest.name}')
                self.refresh_rows(select=review.selected)
                self.status.set(f'Đã lưu {session.saved} lượt sửa cùng video vào edited.vi.srt.')
                self.log_line(f'Biên tập cùng video: {session.saved} lượt sửa; sao lưu {session.backup}')
        def poll():
            pending[0]=None
            if review.finished.is_set(): close(True)
            else: pending[0]=d.after(150,poll)
        self.button(row,'Mở lại trình duyệt',open_tab,True).pack(side='left')
        self.button(row,'Sao chép địa chỉ',copy_url).pack(side='left',padx=6)
        self.button(row,'Đóng phiên',close).pack(side='right')
        d.bind('<Destroy>',cleanup,add='+'); d.protocol('WM_DELETE_WINDOW',close)
        pending[0]=d.after(150,poll); open_tab()

    def manual_dialog(self,event=None):
        if self.worker or not self.project or not self.cues or not self.active_srt:
            return
        if event is not None:
            row=self.tree.identify_row(event.y)
            if not row: return
            self.tree.selection_set(row); self.select_cue()
            if self.selected!=int(row): return
        if not self.ensure_saved(): return
        root,video,meta=self.project
        lock_root=root.parent.parent if root.parent.name=='revisions' else root
        source=Path(meta['zh']) if meta.get('zh') else None
        if source is not None and not source.is_file(): source=None
        try:
            with engine.project_lock(lock_root):
                session=manual_subtitles.ManualSession(source,self.active_srt,self.zh,self.cues,
                    read_srt=engine.read_srt,write_srt=lambda p,c:engine.write_srt(p,c,wrap=True),write_backup=engine.atomic_text)
        except Exception as exc:
            messagebox.showerror('Sửa thủ công',str(exc),parent=self); return
        cursor=[self.selected if self.selected is not None and 0<=self.selected<len(session.cues) else 0]
        d=tk.Toplevel(self); d.title('Sửa phụ đề thủ công'); d.geometry('760x620'); d.minsize(640,570); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True)
        self.label(f,'Sửa phụ đề thủ công','Heading.TLabel').pack(anchor='w')
        heading=tk.StringVar(); ttk.Label(f,textvariable=heading,style='Muted.TLabel').pack(anchor='w',pady=(4,6))
        row=ttk.Frame(f); row.pack(fill='x',pady=(0,6)); errors_only=tk.BooleanVar(value=False); count=tk.StringVar(); status=tk.StringVar(value='Thay nội dung tiếng Việt, giữ nguyên thời gian.')
        ttk.Label(row,textvariable=count,style='Muted.TLabel').pack(side='right')
        self.label(f,'Lời thoại tiếng Trung (gốc)','Muted.TLabel').pack(anchor='w')
        original=self.text_box(f,2); original.pack(fill='x',pady=(4,6))
        tools_row=ttk.Frame(f); tools_row.pack(fill='x',pady=(0,6))
        def copy(text):
            if not text: return
            try:
                d.clipboard_clear(); d.clipboard_append(text); status.set('Đã sao chép vào clipboard.')
            except tk.TclError as exc: messagebox.showerror('Sao chép',str(exc),parent=d)
        copy_zh=self.button(tools_row,'Sao chép tiếng Trung',lambda:copy(session.chinese(cursor[0]))); copy_zh.pack(side='left')
        self.button(tools_row,'Sao chép cả ngữ cảnh',lambda:copy(session.context(cursor[0],engine.timestamp))).pack(side='left',padx=6)
        self.label(f,'Bản dịch tiếng Việt (gõ hoặc dán bản thay thế)','Muted.TLabel').pack(anchor='w')
        edit=self.text_box(f,3); edit.pack(fill='x',pady=(4,8))
        self.label(f,'Ngữ cảnh lân cận (3 câu trước và sau)','Muted.TLabel').pack(anchor='w')
        # Keep footer visible on smaller screens; context uses the remaining height.
        footer=ttk.Frame(f); footer.pack(fill='x',side='bottom',pady=(8,0))
        ttk.Label(footer,textvariable=status,style='Muted.TLabel',wraplength=690).pack(fill='x',pady=(0,6))
        controls=ttk.Frame(footer); controls.pack(fill='x')
        around=self.text_box(f,5); around.pack(fill='both',expand=True,pady=(4,0))
        def render():
            i=cursor[0]; c=session.cues[i]; zh=session.chinese(i)
            heading.set(f'Câu {i+1}/{len(session.cues)}  |  {engine.timestamp(c.start)} – {engine.timestamp(c.end)}')
            count.set(f'Còn {len(session.rows(True))} câu lỗi nội dung · Đã lưu {session.saved} lượt sửa')
            original.configure(state='normal'); original.delete('1.0','end'); original.insert('1.0',zh or 'Không có câu Trung khớp chính xác thời gian. Có thể sửa nội dung Việt thủ công.'); original.configure(state='disabled')
            copy_zh.configure(state='normal' if zh else 'disabled')
            edit.delete('1.0','end'); edit.insert('1.0',c.text); edit.edit_reset()
            around.configure(state='normal'); around.delete('1.0','end'); around.insert('1.0',session.context(i,engine.timestamp)); around.configure(state='disabled')
        def changed():
            try: return manual_subtitles.normalize(edit.get('1.0','end'))!=session.cues[cursor[0]].text
            except ValueError: return True
        def save():
            try:
                with engine.project_lock(lock_root): saved=session.save(cursor[0],edit.get('1.0','end'))
                # Preserve saved state even if the modal later closes without further edits.
                if session.saved:
                    self.active_srt=session.dest; self.cues=list(session.cues); self.dirty=False
                status.set(f'Đã lưu câu {cursor[0]+1} vào edited.vi.srt.' if saved else 'Nội dung không thay đổi.')
                if saved: render()
                return True
            except Exception as exc:
                messagebox.showerror('Lưu câu',str(exc),parent=d); return False
        def confirm():
            if not changed(): return True
            ans=messagebox.askyesnocancel('Chưa lưu câu','Lưu nội dung đang sửa trước khi chuyển câu?',parent=d)
            return ans is False or (ans is True and save())
        def move(step,save_first=False):
            if not (save() if save_first else confirm()): return
            rows=session.rows(errors_only.get()); i=cursor[0]
            options=[k for k in rows if k>i] if step>0 else [k for k in rows if k<i]
            if options:
                cursor[0]=options[0] if step>0 else options[-1]; render(); edit.focus_set(); return
            if errors_only.get() and rows and i not in rows:
                cursor[0]=rows[0] if step>0 else rows[-1]; render(); edit.focus_set(); return
            status.set('Đã hết câu theo hướng này.' if rows else 'Không còn câu lỗi nội dung theo bộ lọc.'); render()
        def filter_changed():
            if not confirm(): errors_only.set(not errors_only.get()); return
            rows=session.rows(errors_only.get())
            if not rows:
                errors_only.set(False); status.set('Không còn câu lỗi nội dung.'); render(); return
            if cursor[0] not in rows: cursor[0]=next((i for i in rows if i>=cursor[0]),rows[0])
            render()
        ttk.Checkbutton(row,text='Chỉ câu chưa dịch / còn chữ Trung',variable=errors_only,command=filter_changed).pack(side='left')
        def close():
            if not confirm(): return
            selected=cursor[0]; saved=session.saved
            d.destroy()
            if saved:
                self.project_label.set(f'{video.name}  |  {engine.timestamp(meta["duration"])}  |  {session.dest.name}')
                self.selected=None; self.refresh_rows(select=selected)
                self.status.set(f'Đã lưu {saved} lượt sửa thủ công vào edited.vi.srt.')
                self.log_line(f'Sửa thủ công: {saved} lượt sửa; sao lưu {session.backup}')
        self.button(controls,'Câu trước',lambda:move(-1)).pack(side='left')
        self.button(controls,'Câu tiếp',lambda:move(1)).pack(side='left',padx=5)
        self.button(controls,'Đóng',close).pack(side='right')
        self.button(controls,'Lưu và câu tiếp',lambda:move(1,True),True).pack(side='right',padx=6)
        self.button(controls,'Lưu câu',save).pack(side='right')
        def shortcut(event):
            move(1,True); return 'break'
        def save_shortcut(event):
            save(); return 'break'
        edit.bind('<Control-Return>',shortcut); edit.bind('<Control-s>',save_shortcut); d.protocol('WM_DELETE_WINDOW',close)
        render(); edit.focus_set()

    def repair_dialog(self):
        if self.worker or not self.project or not self.zh or not self.project_file:
            return
        if not self.ensure_saved(): return
        selected=sorted(int(i) for i in self.tree.selection())
        errors=repair.select_rows(self.cues,'errors')
        d=tk.Toplevel(self); d.title('Dịch lại chọn lọc'); d.geometry('600x535'); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=18); f.pack(fill='both',expand=True)
        self.label(f,'Dịch lại theo ngữ cảnh','Heading.TLabel').pack(anchor='w')
        self.label(f,'Chỉ thay câu được chọn. Dùng lời thoại gốc và các câu trước/sau; giữ nguyên thời gian và bản dịch tự động.', 'Muted.TLabel',wraplength=550).pack(anchor='w',pady=(6,12))
        scope=tk.StringVar(value='selected' if selected else 'errors')
        for value,title in [('selected',f'Các câu đang chọn ({len(selected)})'),('range','Khoảng câu theo số thứ tự'),('errors',f'Còn chữ Trung / chưa dịch / không có chữ ({len(errors)})')]:
            ttk.Radiobutton(f,text=title,variable=scope,value=value).pack(anchor='w',pady=4)
        rr=ttk.Frame(f); rr.pack(fill='x',pady=(4,8))
        first=tk.StringVar(value=str(selected[0]+1 if selected else 1)); last=tk.StringVar(value=str(selected[-1]+1 if selected else 1))
        self.label(rr,'Từ câu').pack(side='left'); ttk.Entry(rr,textvariable=first,width=9).pack(side='left',padx=8)
        self.label(rr,'Đến câu').pack(side='left'); ttk.Entry(rr,textvariable=last,width=9).pack(side='left',padx=8)
        rr=ttk.Frame(f); rr.pack(fill='x',pady=6); self.label(rr,'Bộ dịch').pack(side='left')
        modes={'Kết hợp Ollama + NLLB':'hybrid','Chỉ Ollama':'ollama','Chỉ NLLB (CPU)':'nllb'}
        method=tk.StringVar(value='Kết hợp Ollama + NLLB')
        ttk.Combobox(rr,textvariable=method,values=tuple(modes),state='readonly').pack(side='left',fill='x',expand=True,padx=(12,0))
        rr=ttk.Frame(f); rr.pack(fill='x',pady=6); self.label(rr,'Model Ollama').pack(side='left')
        model=tk.StringVar(value=self.v['ollama_model'].get()); ttk.Entry(rr,textvariable=model).pack(side='left',fill='x',expand=True,padx=(12,0))
        self.label(f,'Kết hợp: ưu tiên Ollama, dùng NLLB CPU cho câu còn lỗi; rà soát bản dịch dự phòng. Kết quả lưu ngay vào edited.vi.srt, có bản sao lưu; không nhận diện lại phim. Ctrl/Shift chọn nhiều dòng.', 'Muted.TLabel',wraplength=550).pack(anchor='w',pady=10)
        def start():
            try:
                chosen=scope.get()
                rows=repair.select_rows(self.cues,chosen,selected=selected,first=int(first.get()) if chosen=='range' else None,last=int(last.get()) if chosen=='range' else None)
                if not rows:
                    messagebox.showinfo('Dịch lại chọn lọc','Không có câu phù hợp trong phạm vi này.',parent=d); return
                strategy=modes[method.get()]
                s=dataclasses.replace(self.settings(),translator='nllb' if strategy=='nllb' else 'ollama',
                    ollama_model=model.get().strip(),review_mode='off',grouping='off',mode='srt')
                s.validate()
                root,video,meta=self.project; source=Path(meta['zh']); active=Path(self.active_srt)
                expected_zh=list(self.zh); expected_vi=list(self.cues)
                reload_path=self.project_file
                lock_root=root.parent.parent if root.parent.name=='revisions' else root
                def run(j):
                    if strategy!='nllb': engine.preflight(str(video),s,j,translation_only=True)
                    glossary=engine.load_glossary(s.glossary)
                    nllb=None; load_error=None
                    def fallback(text):
                        nonlocal nllb,load_error
                        j.check()
                        if load_error is not None: raise RuntimeError(load_error)
                        if nllb is None:
                            ns=dataclasses.replace(s,translator='nllb',translation_device='cpu',review_mode='off',grouping='off')
                            try:
                                ns.validate(); engine.preflight(str(video),ns,j,translation_only=True)
                                nllb=engine.NLLBTranslator(ns,glossary,j)
                            except engine.Cancelled: raise
                            except Exception as exc:
                                load_error='Không nạp được NLLB CPU: '+str(exc)[:300]
                                raise RuntimeError(load_error) from exc
                        values=nllb.run([engine.Cue(0,1,text)],0,1,j)
                        if len(values)!=1: raise ValueError('NLLB trả sai số câu.')
                        return values[0]
                    def ask(payload,label,timeout):
                        req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),headers={'Content-Type':'application/json'})
                        try:
                            return engine.ollama_response(req,j,label,timeout=timeout)
                        except urllib.error.HTTPError as exc:
                            detail=exc.read(2048).decode('utf-8','replace'); exc.close()
                            raise RuntimeError(f'HTTP {exc.code}: {detail[:400]}') from exc
                    try:
                        with engine.project_lock(lock_root):
                            return repair.repair_file(source,active,expected_zh,expected_vi,rows,
                                read_srt=engine.read_srt,write_srt=lambda p,c:engine.write_srt(p,c,wrap=True),write_backup=engine.atomic_text,
                                model=s.ollama_model,style=s.dialogue_style,context=s.film_context,names=glossary['names'],
                                ask=ask,check=j.check,log=j.log,progress=j.progress,aliases=lambda t:engine.replace_aliases(t,glossary),
                                strategy=strategy,fallback=fallback if strategy!='ollama' else None)
                    finally:
                        if nllb is not None: nllb.close()
                self.repair_reload=(reload_path,self.only_issues.get())
                d.destroy(); self.launch(run,'repair'); self.show('log')
            except Exception as exc: messagebox.showerror('Dịch lại chọn lọc',str(exc),parent=d)
        self.button(f,'Bắt đầu dịch lại',start,True).pack(anchor='e',pady=(4,0))
    def context_review_dialog(self):
        if self.worker or not self.project or not self.zh or not self.project_file:
            return
        if not self.ensure_saved(): return
        total=len(self.cues)
        if not total: return
        root,video,meta=self.project
        provider=self.cloud_provider; is_cloud=provider!='local'; provider_label=cloud_ai.PROVIDER_LABELS[provider]
        cloud_model=self.cloud_models.get(provider)
        if is_cloud and not cloud_model:
            messagebox.showerror('Hiệu đính theo ngữ cảnh','Chọn và lưu ID model trong 00 Cài đặt trước khi hiệu đính.',parent=self)
            return
        state_path=cloud_ai.review_state_path(root,provider,cloud_model)
        first=(max(0,self.selected or 0)//100)*100+1; last=min(total,first+99)
        hint='Chưa có checkpoint hiệu đính.'
        try:
            if state_path.exists():
                prior=engine.load_json(state_path)
                prior=prior.get('pending',{}).get('after',prior)
                if not prior.get('complete'):
                    first=max(1,min(total,int(prior['first_row'])+1)); last=max(first,min(total,int(prior['last_row'])+1))
                    hint=f'Lượt đang dở: câu {first}–{last}; đã kiểm tra {len(prior["done"])} câu.'
                elif int(prior['last_row'])+1<total:
                    first=max(1,int(prior['last_row'])+2); last=min(total,first+99)
                    hint='Lượt trước đã hoàn tất. Đã chọn sẵn đoạn kế tiếp.'
                else: hint='Lượt trước đã hoàn tất; có thể chọn phạm vi khác hoặc bắt đầu lượt mới.'
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            hint='Không đọc được checkpoint; chọn bắt đầu lượt mới nếu cần.'
        d=tk.Toplevel(self); d.title('Hiệu đính theo ngữ cảnh'); d.geometry('630x570'); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=18); f.pack(fill='both',expand=True)
        self.label(f,'Hiệu đính theo đoạn 100 câu','Heading.TLabel').pack(anchor='w')
        self.label(f,'Phân tích ngữ cảnh 100 câu, thêm 10 câu chuyển tiếp mỗi phía; hiệu đính tối đa 4 câu mỗi yêu cầu. Không nhận diện lại phim.', 'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(6,10))
        scope=tk.StringVar(value='range')
        ttk.Radiobutton(f,text='Khoảng câu (tự chia đoạn 100 câu)',variable=scope,value='range').pack(anchor='w',pady=4)
        rr=ttk.Frame(f); rr.pack(fill='x',pady=4)
        start_var=tk.StringVar(value=str(first)); end_var=tk.StringVar(value=str(last))
        self.label(rr,'Từ câu').pack(side='left'); ttk.Entry(rr,textvariable=start_var,width=10).pack(side='left',padx=8)
        self.label(rr,'Đến câu').pack(side='left'); ttk.Entry(rr,textvariable=end_var,width=10).pack(side='left',padx=8)
        ttk.Radiobutton(f,text=f'Cả phim ({total} câu, {(total+99)//100} đoạn)',variable=scope,value='all').pack(anchor='w',pady=4)
        rr=ttk.Frame(f); rr.pack(fill='x',pady=8)
        model=tk.StringVar(value=self.v['ollama_model'].get())
        if is_cloud:
            self.label(rr,provider_label+' · '+cloud_model,'Muted.TLabel',wraplength=575).pack(anchor='w')
            self.label(f,'Cloud chỉ nhận văn bản khi bạn đồng ý cho từng lượt. Có thể phát sinh phí. Đổi về Ollama trong 00 Cài đặt.',
                       'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(0,4))
        else:
            self.label(rr,'Model Ollama').pack(side='left')
            ttk.Entry(rr,textvariable=model).pack(side='left',fill='x',expand=True,padx=(12,0))
        use_nllb=tk.BooleanVar(value=not is_cloud); restart=tk.BooleanVar(value=False); pause_250=tk.BooleanVar(value=True)
        ttk.Checkbutton(f,text='NLLB CPU dự phòng cho câu vẫn chưa dịch',variable=use_nllb).pack(anchor='w',pady=4)
        ttk.Checkbutton(f,text='Tạm dừng sau 250 câu mới (giữ checkpoint)',variable=pause_250).pack(anchor='w',pady=4)
        ttk.Checkbutton(f,text='Bắt đầu lượt mới (không xóa SRT đã sửa)',variable=restart).pack(anchor='w',pady=4)
        self.label(f,hint,'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(5,3))
        self.label(f,'Giữ timeline, bản auto.vi.srt và các câu ngoài phạm vi. Lưu từng nhóm vào edited.vi.srt, sao lưu trước khi sửa. Câu bị từ chối giữ nguyên. AI có thể sửa sai nghĩa; nên xem lại đoạn thử đầu tiên.', 'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(4,8))
        def start():
            try:
                rows=list(range(total)) if scope.get()=='all' else repair.select_rows(self.cues,'range',first=int(start_var.get()),last=int(end_var.get()))
                if self.worker: return
                s=self.settings()
                if is_cloud:
                    if not self.cloud_store.supported:
                        raise cloud_ai.CloudError('unsupported','Hệ điều hành này không hỗ trợ khóa cloud. Chọn Ollama trên máy trong 00 Cài đặt.')
                    consent=messagebox.askyesno('Xác nhận gửi văn bản cho AI cloud',
                        f'Nhà cung cấp: {provider_label}\nModel: {cloud_model}\n'
                        f'Phạm vi lượt này: câu {rows[0]+1}–{rows[-1]+1}, có thể kèm câu lân cận.\n\n'
                        'Ứng dụng sẽ gửi văn bản lời thoại tiếng Trung, bản nháp tiếng Việt, các mục từ điển liên quan, '
                        'ghi chú phim và ngữ cảnh lân cận/ghi chú AI. Không tải lên tệp phụ đề, video, ảnh hoặc âm thanh. '
                        'Yêu cầu có thể phát sinh phí và chịu chính sách dữ liệu của nhà cung cấp.\n\n'
                        'Bạn đồng ý gửi dữ liệu cho lượt này?',parent=d,default='no')
                    if not consent: return
                    review_model=cloud_model
                else:
                    s=dataclasses.replace(s,translator='ollama',ollama_model=model.get().strip(),review_mode='off',grouping='off',mode='srt'); s.validate()
                    review_model=s.ollama_model
                active=Path(self.active_srt); source=Path(meta['zh']); expected_zh=list(self.zh); expected_vi=list(self.cues)
                reload_path=self.project_file; lock_root=root.parent.parent if root.parent.name=='revisions' else root
                resume=not restart.get(); fallback_enabled=use_nllb.get(); batch_limit=250 if pause_250.get() else None
                def run(j):
                    client=None; cloud_failure=None
                    if is_cloud:
                        j.check(); token=self.cloud_store.read(provider)
                        if not token: raise cloud_ai.CloudError('auth','Chưa có khóa API đã lưu. Thêm khóa trong 00 Cài đặt hoặc chọn Ollama trên máy.')
                        client=cloud_ai.CloudClient(provider,token)
                        j.log('Hiệu đính cloud đã được xác nhận · '+provider_label)
                    else: engine.preflight(str(video),s,j,translation_only=True)
                    glossary=engine.load_glossary(s.glossary); nllb=None; load_error=None
                    def fallback(text):
                        nonlocal nllb,load_error
                        j.check()
                        if load_error: raise RuntimeError(load_error)
                        if nllb is None:
                            ns=dataclasses.replace(s,translator='nllb',translation_device='cpu',review_mode='off',grouping='off')
                            try:
                                ns.validate(); engine.preflight(str(video),ns,j,translation_only=True)
                                nllb=engine.NLLBTranslator(ns,glossary,j)
                            except engine.Cancelled: raise
                            except Exception as exc:
                                load_error='Không nạp được NLLB CPU: '+str(exc)[:300]; raise RuntimeError(load_error) from exc
                        values=nllb.run([engine.Cue(0,1,text)],0,1,j)
                        if len(values)!=1: raise ValueError('NLLB trả sai số câu.')
                        return values[0]
                    def ask(payload,label,timeout):
                        nonlocal cloud_failure
                        if client is not None:
                            j.check()
                            try: return client.ask(review_model,payload,timeout)
                            except cloud_ai.CloudError as exc:
                                # Existing review code stops on service failures; keep the safe provider-specific
                                # reason for the UI (the generic review stage labels are Ollama-specific).
                                cloud_failure=exc
                                raise context_review.ServiceError(str(exc)) from None
                        req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),headers={'Content-Type':'application/json'})
                        try: return engine.ollama_response(req,j,label,timeout=timeout)
                        except urllib.error.HTTPError as exc:
                            detail=exc.read(2048).decode('utf-8','replace'); exc.close()
                            raise context_review.ServiceError(f'HTTP {exc.code}: {detail[:400]}') from exc
                    try:
                        with engine.project_lock(lock_root):
                            return repair.repair_file(source,active,expected_zh,expected_vi,rows,runner=context_review.review_rows,
                                read_srt=engine.read_srt,write_srt=lambda p,c:engine.write_srt(p,c,wrap=True),write_backup=engine.atomic_text,
                                model=review_model,style=s.dialogue_style,context=s.film_context,names=glossary['names'],
                                ask=ask,check=j.check,log=(lambda text:j.log(text.replace('Ollama',provider_label))) if is_cloud else j.log,
                                progress=j.progress,aliases=lambda t:engine.replace_aliases(t,glossary),
                                issues=lambda z,v,d:engine.pipeline.translation_issues(z,v,glossary,d),
                                fallback=fallback if fallback_enabled else None,settings_key=engine.digest(glossary),resume=resume,max_new_rows=batch_limit,
                                load_state=lambda:engine.load_json(state_path) if state_path.exists() else None,
                                save_state=lambda state:engine.save_json(state_path,state))
                    except RuntimeError:
                        if cloud_failure is not None:
                            raise cloud_ai.CloudError(cloud_failure.category,provider_label+': '+str(cloud_failure)+' Giữ checkpoint.') from None
                        raise
                    finally:
                        if nllb is not None: nllb.close()
                self.repair_reload=(reload_path,self.only_issues.get()); d.destroy(); self.launch(run,'context_review'); self.show('log')
            except Exception as exc: messagebox.showerror('Hiệu đính theo ngữ cảnh',str(exc),parent=d)
        self.button(f,'Bắt đầu / Tiếp tục hiệu đính',start,True).pack(anchor='e',pady=(4,0))

    def retranslate_context(self):
        if self.worker or not self.project or not self.ensure_saved(): return
        self.cloud_translate.set(False)
        self.source.set(str(self.project[1])); self.v['translator'].set('ollama'); self.preset.set('Ngữ cảnh · Ollama'); self.v['mode'].set('srt'); self.display_mode.set('SRT / ASS — kiểm tra trước')
        self.status.set('Đổi bộ dịch; giữ thiết lập nhận diện và bản dịch cũ.'); self.show('new')
        self.info.set('Dịch lại từ OCR/Whisper đã lưu nếu giữ nguyên nguồn, thư mục và cấu hình nhận diện. Kiểm tra Ollama trước.')
    def sample_context(self):
        if self.worker or not self.project or not self.zh or self.selected is None: return
        try:
            c=self.current_cue(); s=dataclasses.replace(self.settings(),translator='ollama'); s.validate()
            start=max(0,bisect.bisect_right(self.zh_times,c.start)-1); end=min(len(self.zh),start+12); cues=list(self.zh); video=self.project[1]
            def run(j):
                engine.preflight(str(video),s,j,translation_only=True); t=engine.OllamaTranslator(s,engine.load_glossary(s.glossary),j)
                try:
                    result=t.run(cues,start,end,j)
                    j.log('DỊCH THỬ — không ghi đè phụ đề hiện có:')
                    for cue,vi in zip(cues[start:end],result): j.log(f'{engine.timestamp(cue.start)} | {cue.text}  →  {vi}')
                    return result
                finally: t.close()
            self.launch(run,'sample'); self.show('log')
        except Exception as e: messagebox.showerror('Dịch thử',str(e),parent=self)
    def export_dialog(self):
        if self.worker or not self.project or not self.cues or not self.active_srt: return
        if (self.dirty or self.draft_changed()) and not self.save_edits(): return
        from omnivoice_worker import CUSTOM_VOICE_ID, MAX_SPEED, MIN_SPEED, VOICE_PRESETS, VOICE_TRAITS, VoiceDesign
        from video_cleanup_plan import PlanStore

        root,video,meta=self.project; src=Path(self.active_srt)
        selected=self.selected; cue=self.cues[selected if selected is not None else 0]
        approved=(); plan_error=None
        try:
            store=PlanStore(root,video,round(meta['duration']*1000),engine.project_lock); plan=store.load()
            approved=tuple(item for item in plan.items if item.status=='approved')
        except (OSError,ValueError,RuntimeError) as exc:
            plan_error=str(exc)
        offer_cleanup=bool(approved or plan_error)

        d=tk.Toplevel(self); d.title('Xuất video'); d.geometry('650x700'); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); self.label(f,'Xuất phim có Vietsub','Heading.TLabel').pack(anchor='w')
        mode=tk.StringVar(value='MP4 — phụ đề cố định')
        formats=ttk.Combobox(f,textvariable=mode,state='readonly',values=('MP4 — phụ đề cố định','MKV — bật / tắt phụ đề'))
        formats.pack(fill='x',pady=8)
        audio_mode=tk.StringVar(value='Chỉ Vietsub')
        audio_choices=ttk.Combobox(f,textvariable=audio_mode,state='readonly',values=('Chỉ Vietsub','Vietsub + lồng tiếng Việt'))
        audio_choices.pack(fill='x',pady=(0,8))
        voice_ids={VOICE_PRESETS['auto'][0]:'auto','Tự thiết kế':CUSTOM_VOICE_ID}
        voice_ids.update((label,key) for key,(label,_) in VOICE_PRESETS.items() if key!='auto')
        apply_plan=tk.BooleanVar(value=offer_cleanup); extra_cover=tk.BooleanVar(value=False); write_sidecar=tk.BooleanVar(value=False)
        if offer_cleanup:
            apply_box=ttk.Checkbutton(f,text='Áp dụng kế hoạch làm sạch đã duyệt',variable=apply_plan)
            apply_box.pack(anchor='w')
            detail=f'Không đọc được kế hoạch: {plan_error[:160]}' if plan_error else f'{len(approved)} mục đã duyệt · Chỉ áp dụng khi xuất MP4.'
            self.label(f,detail+' Bỏ chọn để xuất theo cách cũ.','Muted.TLabel',wraplength=600).pack(anchor='w',pady=(0,4))
            sidecar_box=ttk.Checkbutton(f,text='Xuất kèm SRT theo timeline mới',variable=write_sidecar)
            sidecar_box.pack(anchor='w')
        extra_box=ttk.Checkbutton(f,text='Bật dải đen cố định ở đáy',variable=extra_cover)
        extra_box.pack(anchor='w')
        cover=tk.StringVar(value=self.v['cover_bottom'].get())
        r=ttk.Frame(f); r.pack(fill='x',pady=5); self.label(r,'Chiều cao dải đen (%) · 0 = tắt').pack(side='left')
        cover_spin=ttk.Spinbox(r,from_=0,to=40,textvariable=cover,width=6); cover_spin.pack(side='right')
        font_size=tk.StringVar(value=self.v['font_size'].get())
        r=ttk.Frame(f); r.pack(fill='x',pady=5); self.label(r,'Cỡ chữ phụ đề (18–64)').pack(side='left')
        font_spin=ttk.Spinbox(r,from_=18,to=64,textvariable=font_size,width=6); font_spin.pack(side='right')
        speech=ttk.Frame(f); speech.pack(fill='x',pady=(2,8))
        voice_row=ttk.Frame(speech); voice_row.pack(fill='x')
        self.label(voice_row,'Giọng Việt').pack(side='left',padx=(0,8))
        voice=tk.StringVar(value=VOICE_PRESETS['auto'][0])
        voice_box=ttk.Combobox(voice_row,textvariable=voice,values=tuple(voice_ids),width=26)
        voice_box.pack(side='left',fill='x',expand=True)
        self.label(voice_row,'Tốc độ giọng (×)').pack(side='left',padx=(12,6))
        rate=tk.StringVar(value='1.00')
        rate_box=ttk.Spinbox(voice_row,textvariable=rate,from_=MIN_SPEED,to=MAX_SPEED,increment=.05,format='%.2f',width=6)
        rate_box.pack(side='right')
        design_row=ttk.Frame(speech)
        design_fields={}
        for col,(name,(label,choices)) in enumerate(VOICE_TRAITS.items()):
            ids={'Không chỉ định':'',**{text:token for token,text in choices.items()}}
            design_row.columnconfigure(col,weight=1,uniform='voice-trait')
            self.label(design_row,label).grid(row=0,column=col,sticky='w',padx=(0,5))
            box=ttk.Combobox(design_row,values=tuple(ids),width=13)
            box.current(0); box.grid(row=1,column=col,sticky='ew',padx=(0,5))
            design_fields[name]=(box,ids)
        self.label(design_row,'Đặc điểm gợi ý cho giọng tổng hợp, không phải giọng người thật.','Muted.TLabel',
                   wraplength=600).grid(row=2,column=0,columnspan=len(design_fields),sticky='w',pady=(4,0))
        listen_row=ttk.Frame(speech); listen_row.pack(fill='x',pady=(5,0))
        listen_status=self.label(listen_row,'','Muted.TLabel'); listen_status.pack(side='left',padx=(8,0))
        hint=self.label(f,'','Muted.TLabel',wraplength=600); hint.pack(anchor='w')
        actions=ttk.Frame(f); actions.pack(side='bottom',fill='x',pady=(4,0))
        pv=tk.Frame(f,bg='#080c12',height=220 if offer_cleanup else 280); pv.pack(fill='both',expand=True,pady=8); pv.pack_propagate(False)
        preview=tk.Label(pv,bg='#080c12',fg=MUTED,text='Bấm xem trước để kiểm tra vùng che.'); preview.pack(fill='both',expand=True)
        previews=queue.Queue(); prepared=queue.Queue(); listening=queue.Queue()
        generation=0; pending=None; busy=False; listen_stop=None

        def toggle_cover():
            if extra_cover.get() and cover.get() == '0': cover.set('16')
            update_controls()

        def selected_settings():
            hard=mode.get().startswith('MP4')
            use_cover=hard and extra_cover.get()
            s=dataclasses.replace(self.settings(),mode='hard' if hard else 'soft',cover_bottom=int(cover.get()) if use_cover else 0,font_size=int(font_size.get()))
            s.validate(); return s

        def speech_config():
            from video_dub_export import installed_config
            from video_dubbing import validate_config

            try: speed=float(rate.get().strip().replace(',','.'))
            except ValueError as exc: raise ValueError(f'Tốc độ giọng phải là một số từ {MIN_SPEED:.2f}× đến {MAX_SPEED:.2f}×.') from exc
            voice_id=voice_ids[voice.get()]
            design=VoiceDesign(**{name:ids[box.get()] for name,(box,ids) in design_fields.items()}) if voice_id==CUSTOM_VOICE_ID else None
            config=dataclasses.replace(installed_config(),voice=voice_id,speed=speed,design=design)
            validate_config(config)
            return config

        def reset_preview():
            nonlocal generation
            generation+=1
            preview.configure(image='',text='Bấm xem trước để kiểm tra vùng che.'); preview.image=None

        def update_speech_controls():
            listen_active=listen_stop is not None
            hard=mode.get().startswith('MP4')
            dubbing=hard and audio_mode.get()=='Vietsub + lồng tiếng Việt'
            formats.configure(state='disabled' if busy or listen_active else 'readonly')
            audio_choices.configure(state='readonly' if hard and not busy and not listen_active else 'disabled')
            enabled=dubbing and not busy and not listen_active
            voice_box.configure(state='readonly' if enabled else 'disabled')
            rate_box.configure(state='normal' if enabled else 'disabled')
            custom=dubbing and voice_ids.get(voice.get())==CUSTOM_VOICE_ID
            if custom != (design_row.winfo_manager()=='pack'):
                if custom: design_row.pack(fill='x',pady=(5,0),before=listen_row)
                else: design_row.pack_forget()
                reset_preview()
            for box,_ in design_fields.values():
                box.configure(state='readonly' if enabled and custom else 'disabled')
            listen_button.configure(text='Dừng nghe thử' if listen_active else 'Nghe thử câu đang chọn',
                                    state='normal' if listen_active or (enabled and selected is not None) else 'disabled')
            submit.configure(state='disabled' if busy or listen_active else 'normal',
                             text='Đang kiểm tra kế hoạch…' if busy else 'Chọn nơi lưu và xuất')

        def update_controls():
            hard=mode.get().startswith('MP4'); cleanup=apply_plan.get()
            font_spin.configure(state='disabled' if busy else 'normal')
            if not hard: audio_mode.set('Chỉ Vietsub')
            update_speech_controls()
            allow_cover=hard and extra_cover.get()
            extra_box.configure(state='normal' if hard and not busy else 'disabled')
            cover_spin.configure(state='normal' if allow_cover and not busy else 'disabled')
            if offer_cleanup:
                apply_box.configure(state='disabled' if busy else 'normal')
                sidecar_box.configure(state='normal' if cleanup and hard and not busy and not plan_error else 'disabled')
            preview_button.configure(state='disabled' if busy else 'normal')
            if cleanup and hard:
                text=('MP4 làm sạch: xem khung gốc với chữ Việt'+(' và dải đen tùy chỉnh' if allow_cover else '')+
                      '. Bản xuất này áp dụng kế hoạch Vietsub đã lưu, không dùng thay đổi trong Concat.')
            elif cleanup:
                text='MKV không áp dụng được kế hoạch. Chuyển sang MP4 hoặc bỏ chọn áp dụng kế hoạch.'
            else:
                text='MP4: xem trước chữ Việt và dải đen tại câu đang chọn. MKV: không che chữ gốc; trình phát hiển thị phụ đề.'
            hint.configure(text=text); reset_preview()

        def show_preview():
            nonlocal generation
            try:
                s=selected_settings(); generation+=1; gen=generation
                if s.mode=='soft':
                    preview.configure(image='',text='MKV giữ chữ gốc; trình phát quyết định cách hiện phụ đề.')
                    return
                preview.configure(image='',text='Đang tạo khung hình...')
                width=max(2,pv.winfo_width()-8); height=max(2,pv.winfo_height()-8)
                def run():
                    try: previews.put((gen,engine.preview(video,cue,s,width,height),None))
                    except Exception as exc: previews.put((gen,None,str(exc)))
                threading.Thread(target=run,daemon=True).start()
            except Exception as exc: messagebox.showerror('Xem trước',str(exc),parent=d)

        def listen():
            nonlocal listen_stop
            if listen_stop is not None:
                listen_stop.set()
                listen_status.configure(text='Đang dừng…')
                return
            if busy or self.worker or selected is None or not mode.get().startswith('MP4') or audio_mode.get()!='Vietsub + lồng tiếng Việt': return
            try:
                from video_dubbing import listen_to_line
                text=engine.read_srt(src)[selected].text
                if text!=engine.clean_text(cue.text): raise ValueError('Phụ đề đã đổi. Hãy mở lại bản dịch để nghe thử.')
                if engine.is_deferred(text): raise ValueError('Hãy sửa câu [CHƯA DỊCH] trước khi nghe thử.')
                config=speech_config()
                listen_stop=threading.Event()
                job=engine.Job(log=lambda _:None,stop=listen_stop)
                listen_status.configure(text=f'Đang tạo giọng cho câu {selected+1}…')
                update_speech_controls()
                def run():
                    try: listen_to_line(config,text,job,on_playing=lambda:listening.put(('playing',None)))
                    except engine.Cancelled: listening.put(('stopped',None))
                    except Exception as exc: listening.put(('error',str(exc)))
                    else: listening.put(('done',None))
                # Let cancellation reap the child process even if Tk exits first.
                threading.Thread(target=run).start()
            except Exception as exc:
                listen_stop=None; listen_status.configure(text=''); update_speech_controls()
                messagebox.showerror('Nghe thử',str(exc),parent=d)

        def cancel_tick(event):
            nonlocal pending
            if event.widget is not d: return
            if listen_stop is not None: listen_stop.set()
            if pending is not None:
                d.after_cancel(pending); pending=None

        def close():
            preview.configure(image=''); preview.image=None; d.destroy()

        def select_destination(s,cleanup,dubbing=False):
            ext='.mp4' if s.mode=='hard' else '.mkv'
            suffix=('.lam-sach' if cleanup else '.vietsub')+('.long-tieng' if dubbing else '')
            dest=filedialog.asksaveasfilename(parent=d,initialdir=root,initialfile=video.stem+suffix+ext,
                defaultextension=ext,filetypes=[('Video','*'+ext)],confirmoverwrite=not (cleanup or dubbing))
            if not dest: return None
            if Path(dest).suffix.lower()!=ext: raise ValueError('Định dạng file không đúng.')
            return Path(dest)

        changed='Video, phụ đề hoặc kế hoạch đã thay đổi. Hãy mở lại hộp thoại xuất để xác nhận lại.'

        def finish_cleanup(s,request,render_cleanup,sidecar,dub_config):
            from hashlib import file_digest

            if request.revision!=plan.revision or request.source_id!=plan.source_id: raise ValueError(changed)
            text=f'Cắt {request.cut_count} đoạn ({engine.timestamp(request.cut_ms/1000)}); áp dụng {sum(item.action!="cut" for item in approved)} vùng đã duyệt.'
            if request.partial_cues:
                ids=', '.join(str(n) for n in request.partial_cues[:20]); count=len(request.partial_cues)
                text+=f'\nCâu bị cắt một phần ({count}): {ids}'+('…' if count>20 else '')+'. Kiểm tra lại lời thoại sau khi xuất.'
            if not request.remaining_cues:
                text+='\nKhông còn câu nào sau khi cắt: xuất video không gắn phụ đề và không tạo SRT.'
            elif sidecar:
                text+='\nTạo SRT mới cùng tên video theo timeline sau khi cắt.'
            if dub_config is not None:
                from video_dub_timeline import prepare_dub
                if not prepare_dub(engine.read_srt(src),request.kept):
                    raise ValueError('Không còn lời thoại để lồng tiếng. Chọn Chỉ Vietsub để xuất video này.')
                text+='\nDùng giọng Việt của OmniVoice cục bộ làm track mặc định; giữ các track gốc.'
            text+='\nVideo và phụ đề dự án được giữ nguyên. Tiếp tục chọn nơi lưu?'
            if not messagebox.askyesno('Xác nhận xuất video làm sạch',text,parent=d): return
            dest=select_destination(s,True,dub_config is not None)
            if dest is None: return
            try:
                current=store.load()
                with src.open('rb') as stream: digest=file_digest(stream,'sha256').hexdigest()
            except (OSError,ValueError,RuntimeError) as exc:
                raise ValueError(changed) from exc
            if (current.revision,current.source_id,digest)!=(request.revision,request.source_id,request.subtitle_digest):
                raise ValueError(changed)
            srt_dest=dest.with_suffix('.srt') if sidecar and request.remaining_cues else None
            def run(j):
                if dub_config is None:
                    return render_cleanup(video,src,dest,s,j,store=store,expected=request,srt_dest=srt_dest)
                from video_cleanup_render import guard_export, verify_export
                from video_dub_export import export_dub
                return export_dub(video,src,dest,request.source_duration_ms,j,config=dub_config,kept=request.kept,
                    expected_srt=request.subtitle_digest,srt_dest=srt_dest,output_duration_ms=request.output_duration_ms,
                    verify=lambda:verify_export(video,src,store,request),
                    publish_guard=lambda:guard_export(video,src,store,request),
                    render=lambda path:render_cleanup(video,src,path,s,j,store=store,expected=request,
                        srt_dest=path.with_suffix('.srt') if srt_dest else None,progress_span=64))
            close(); self.launch(run,'dub_render' if dub_config is not None else 'render'); self.show('log')

        def tick():
            nonlocal pending,busy,listen_stop
            pending=None
            try:
                while True:
                    stage,error=listening.get_nowait()
                    if stage=='playing':
                        if listen_stop is not None and not listen_stop.is_set(): listen_status.configure(text='Đang phát giọng thử…')
                    else:
                        listen_stop=None
                        listen_status.configure(text={'stopped':'Đã dừng.', 'error':'Không nghe thử được.', 'done':'Đã phát xong.'}[stage])
                        update_speech_controls()
                        if error: messagebox.showerror('Nghe thử',str(error),parent=d)
            except queue.Empty: pass
            if not d.winfo_exists(): return
            try:
                while True:
                    gen,png,error=previews.get_nowait()
                    if gen!=generation: continue
                    if error: preview.configure(image='',text=error[:250]); continue
                    preview.image=tk.PhotoImage(data=base64.b64encode(png).decode('ascii')); preview.configure(image=preview.image,text='')
            except queue.Empty: pass
            try: args,error=prepared.get_nowait()
            except queue.Empty: pass
            else:
                try:
                    if error: raise error
                    finish_cleanup(*args)
                except Exception as exc:
                    if d.winfo_exists(): messagebox.showerror('Xuất',str(exc),parent=d)
                finally:
                    busy=False
                    if d.winfo_exists(): update_controls()
            if d.winfo_exists(): pending=d.after(100,tick)

        def do():
            nonlocal busy
            if busy or self.worker or listen_stop is not None: return
            try:
                s=selected_settings()
                dub_config=None
                if audio_mode.get()=='Vietsub + lồng tiếng Việt':
                    if s.mode!='hard': raise ValueError('Lồng tiếng chỉ hỗ trợ MP4.')
                    dub_config=speech_config()
                if apply_plan.get():
                    if plan_error: raise ValueError('Không thể áp dụng kế hoạch: '+plan_error)
                    if s.mode!='hard': raise ValueError('Kế hoạch làm sạch cần MP4. Chuyển sang MP4 hoặc bỏ chọn áp dụng kế hoạch.')
                    sidecar=write_sidecar.get()
                    def prepare():
                        try:
                            from video_cleanup_render import prepare_export, render_cleanup
                            request=prepare_export(video,src,store)
                            prepared.put(((s,request,render_cleanup,sidecar,dub_config),None))
                        except Exception as exc: prepared.put((None,exc))
                    busy=True; update_controls(); threading.Thread(target=prepare,daemon=True).start()
                    return
                if any(engine.is_deferred(c.text) for c in engine.read_srt(src)):
                    messagebox.showwarning('Còn câu chưa dịch','Bật Chỉ câu cần kiểm tra hoặc tìm [CHƯA DỊCH], sửa rồi lưu SRT trước khi xuất video.',parent=d); return
                if dub_config is not None:
                    from video_dub_export import export_dub, subtitle_digest
                    from video_dub_timeline import prepare_dub
                    duration=round(meta['duration']*1000)
                    signature=subtitle_digest(src)
                    if not prepare_dub(engine.read_srt(src),((0,duration,0),)):
                        raise ValueError('Không có lời thoại để lồng tiếng.')
                dest=select_destination(s,False,dub_config is not None)
                if dest is None: return
                if s.mode=='hard': self.v['cover_bottom'].set(str(s.cover_bottom)); self.v['font_size'].set(str(s.font_size)); self.save_preferences()
                def run(j):
                    if dub_config is None: return engine.render(video,src,dest,s,j)
                    return export_dub(video,src,dest,duration,j,config=dub_config,expected_srt=signature,
                        render=lambda path:engine.render(video,src,path,s,j,progress_span=64))
                close(); self.launch(run,'dub_render' if dub_config is not None else 'render'); self.show('log')
            except Exception as exc:
                busy=False; update_controls(); messagebox.showerror('Xuất',str(exc),parent=d)

        listen_button=self.button(listen_row,'Nghe thử câu đang chọn',listen); listen_button.pack(side='left',before=listen_status)
        preview_button=self.button(actions,'Xem trước vùng che',show_preview); preview_button.pack(side='left')
        if offer_cleanup:
            apply_box.configure(command=update_controls)
        extra_box.configure(command=toggle_cover)
        submit=self.button(actions,'Chọn nơi lưu và xuất',do,True); submit.pack(side='right')
        formats.bind('<<ComboboxSelected>>',lambda _:update_controls())
        audio_mode.trace_add('write',lambda *_:update_speech_controls())
        voice.trace_add('write',lambda *_:update_speech_controls())
        update_controls()
        d.protocol('WM_DELETE_WINDOW',close); d.bind('<Destroy>',cancel_tick); pending=d.after(100,tick)
    def open_path(self,p):
        p=Path(p)
        if not p.exists(): messagebox.showwarning('Không tìm thấy',str(p),parent=self); return
        try:
            if sys.platform=='win32': os.startfile(str(p))
            elif sys.platform=='darwin': subprocess.Popen(['open',str(p)])
            else: subprocess.Popen(['xdg-open',str(p)])
        except OSError as e: messagebox.showerror('Không mở được',str(e),parent=self)
    def open_output(self):
        try: p=Path(self.v['output'].get()).expanduser(); p.mkdir(parents=True,exist_ok=True); self.open_path(p)
        except OSError as e: messagebox.showerror('Thư mục',str(e),parent=self)
    def open_video(self):
        if self.project: self.open_path(self.project[1])
    def destroy(self):
        if getattr(self,'poll_id',None):
            try: self.after_cancel(self.poll_id)
            except tk.TclError: pass
        super().destroy()
    def on_close(self):
        if self.worker:
            if messagebox.askyesno('Đang xử lý','Dừng ở checkpoint an toàn? Sau khi dừng hãy đóng lại.',parent=self): self.cancel_job()
            return
        if self.ensure_saved():
            if self.video_editor is not None and self.video_editor.winfo_exists() and not self.video_editor.close(): return
            self.destroy()

if __name__=='__main__': App().mainloop()
