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
import manual_subtitles
import video_review, webbrowser

HERE=Path(__file__).resolve().parent
DATA=Path(os.environ.get('VIETSUB_DATA',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'VietsubStudio')))
DEFAULT_URL=''
BG='#10141d'; PANEL='#171e2b'; INPUT='#202a3a'; BORDER='#303c4f'; FG='#e5eaf2'; MUTED='#a2afc2'; ACCENT='#3d70df'; BLUE='#9fb9ff'; GREEN='#7bd5b0'; WARN='#f2c078'
FONT='Segoe UI' if sys.platform=='win32' else 'DejaVu Sans'

class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Vietsub Studio '+engine.APP_VERSION); self.geometry('1260x840'); self.minsize(1040,720); self.configure(bg=BG)
        self.events=queue.Queue(); self.worker=None; self.stop=threading.Event(); self.project=None; self.project_file=None; self.repair_reload=None; self.cues=[]; self.zh=[]; self.zh_times=[]; self.active_srt=None; self.selected=None; self.dirty=False; self.preview_generation=0; self.preview_image=None; self.loading=False
        self.v={}; self.source=tk.StringVar(value=DEFAULT_URL); self.status=tk.StringVar(value='Sẵn sàng'); self.percent=tk.DoubleVar(); self.progress_label=tk.StringVar(value='0%'); self.info=tk.StringVar(value='Chọn nguồn phim để bắt đầu.'); self.project_label=tk.StringVar(value='Chưa mở dự án'); self.qc_label=tk.StringVar(value='Chưa có phụ đề'); self.search=tk.StringVar(); self.only_issues=tk.BooleanVar(); self.from_time=tk.StringVar(); self.to_time=tk.StringVar(); self.preset=tk.StringVar(value='Cân bằng · NLLB'); self.display_mode=tk.StringVar(value='SRT / ASS — kiểm tra trước'); self.pages={}; self.nav={}; self.active_page=''; self.busy_buttons=[]; self.list_items={}; self.started_at=0.; self.progress=0.
        defaults=dataclasses.asdict(engine.Settings(output=str(Path.home()/'VietsubStudio'/'output'),glossary=''))
        for k,val in defaults.items(): self.v[k]=tk.BooleanVar(value=val) if isinstance(val,bool) else tk.StringVar(value=str(val))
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
                if k in self.v and k!='allow_youtube': self.v[k].set(val)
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
        for key,name in [('new','01  Tạo phụ đề'),('projects','02  Thư viện dự án'),('editor','03  Biên tập phụ đề'),('settings','04  Cài đặt nâng cao'),('log','05  Nhật ký / kiểm tra')]:
            btn=ttk.Button(side,text=name,style='Nav.TButton',command=lambda k=key:self.show(k)); btn.pack(fill='x',pady=3); self.nav[key]=btn
        self.label(side,'NGÔN NGỮ',style='CardMuted.TLabel').pack(anchor='w',pady=(35,6)); self.label(side,'Tiếng Trung  →  Tiếng Việt',style='Card.TLabel',wraplength=180).pack(anchor='w')
        self.label(side,'Xử lý trên thiết bị\nKhông cần API trả phí',style='CardMuted.TLabel',wraplength=180,justify='left').pack(side='bottom',anchor='w')
        main=ttk.Frame(body,padding=(24,20,24,14)); main.pack(side='left',fill='both',expand=True)
        for key in self.nav: self.pages[key]=ttk.Frame(main)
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
        if self.active_page: self.pages[self.active_page].pack_forget(); self.nav[self.active_page].configure(style='Nav.TButton')
        self.active_page=key; self.nav[key].configure(style='ActiveNav.TButton'); self.pages[key].pack(fill='both',expand=True)
        if key=='projects': self.refresh_projects()
    def build_new(self,p):
        self.header(p,'Tạo phụ đề tiếng Việt','Nhập phim tiếng Trung. Tạo phụ đề tự động, rà soát và xuất video.')
        c=self.card(p); c.pack(fill='x',pady=(0,12)); self.label(c,'01   Nguồn phim','Subheading.TLabel').pack(anchor='w'); self.label(c,'Link YouTube được phép tải, hoặc video / thư mục trên máy.','CardMuted.TLabel').pack(anchor='w',pady=(4,9))
        ttk.Entry(c,textvariable=self.source).pack(fill='x'); r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(8,4)); self.button(r,'Chọn video',self.pick_video).pack(side='left'); self.button(r,'Chọn thư mục',lambda:self.pick_dir(self.source)).pack(side='left',padx=6); self.button(r,'Dán link',self.paste).pack(side='left'); self.button(r,'Thông tin nguồn',self.inspect_source).pack(side='right')
        ttk.Checkbutton(c,text='Tôi có quyền tải và xử lý video YouTube này.',variable=self.v['allow_youtube']).pack(anchor='w',pady=(3,4)); ttk.Label(c,textvariable=self.info,style='CardMuted.TLabel',wraplength=820).pack(anchor='w')
        r=ttk.Frame(p); r.pack(fill='x',pady=(0,12)); c=self.card(r); c.pack(side='left',fill='both',expand=True,padx=(0,6)); d=self.card(r); d.pack(side='left',fill='both',expand=True,padx=(6,0)); self.label(c,'02   Chế độ dịch','Subheading.TLabel').pack(anchor='w'); self.label(c,'Chọn cấu hình phù hợp với máy.','CardMuted.TLabel').pack(anchor='w',pady=(5,10)); combo=ttk.Combobox(c,textvariable=self.preset,values=('Cân bằng · NLLB','Tự động · Ollama','Ngữ cảnh · Ollama','OCR + Whisper · Ollama','OCR · Ollama','Tùy chỉnh'),state='readonly'); combo.pack(fill='x'); combo.bind('<<ComboboxSelected>>',self.apply_preset); self.label(c,'Tự động: dùng track Trung phù hợp hoặc nghe âm thanh.\nOCR + Whisper: đối chiếu chữ gắn trên hình.','CardMuted.TLabel',wraplength=380).pack(anchor='w',pady=(9,0))
        rr=ttk.Frame(c,style='Card.TFrame'); rr.pack(fill='x',pady=(9,0)); self.label(rr,'Nguồn nhận diện','CardMuted.TLabel').pack(side='left'); ttk.Combobox(rr,textvariable=self.v['source_mode'],values=('auto','whisper','ocr','hybrid'),state='readonly',width=11).pack(side='right')
        rr=ttk.Frame(c,style='Card.TFrame'); rr.pack(fill='x',pady=(5,0)); self.label(rr,'Thiết bị OCR','CardMuted.TLabel').pack(side='left'); ttk.Combobox(rr,textvariable=self.v['ocr_device'],values=('cpu','auto','cuda'),state='readonly',width=11).pack(side='right')
        self.label(d,'03   Kết quả','Subheading.TLabel').pack(anchor='w'); self.label(d,'Nên kiểm tra SRT trước khi gắn chữ.','CardMuted.TLabel').pack(anchor='w',pady=(5,10)); combo=ttk.Combobox(d,textvariable=self.display_mode,values=('SRT / ASS — kiểm tra trước','MP4 — phụ đề cố định','MKV — bật / tắt phụ đề'),state='readonly'); combo.pack(fill='x'); combo.bind('<<ComboboxSelected>>',lambda _:self.select_output(combo.current())); combo.current(('srt','hard','soft').index(self.v['mode'].get()) if self.v['mode'].get() in ('srt','hard','soft') else 0); self.label(d,'MP4 có thể che chữ gốc; MKV không che.','CardMuted.TLabel',wraplength=380).pack(anchor='w',pady=(9,4)); mask=ttk.Frame(d,style='Card.TFrame'); mask.pack(fill='x'); self.label(mask,'Che đáy MP4 (%)','CardMuted.TLabel').pack(side='left'); ttk.Entry(mask,textvariable=self.v['cover_bottom'],width=5).pack(side='right')
        c=self.card(p); c.pack(fill='x',pady=(0,12)); self.label(c,'Thư mục lưu dự án','Subheading.TLabel').pack(anchor='w'); r=ttk.Frame(c,style='Card.TFrame'); r.pack(fill='x',pady=(8,0)); ttk.Entry(r,textvariable=self.v['output']).pack(side='left',fill='x',expand=True); self.button(r,'Chọn',lambda:self.pick_dir(self.v['output'])).pack(side='left',padx=6); self.button(r,'Mở',self.open_output).pack(side='left')
        r=ttk.Frame(p); r.pack(fill='x'); self.start=self.button(r,'Bắt đầu / Tiếp tục xử lý',self.start_job,True); self.start.pack(side='left'); self.busy_buttons.append(self.start); self.button(r,'Thiết lập chi tiết',lambda:self.show('settings')).pack(side='left',padx=8); self.label(p,'Mỗi đoạn nhận diện được lưu riêng. Dự án phim dài có thể tiếp tục sau khi dừng.','Muted.TLabel',wraplength=820).pack(anchor='w',pady=(12,0))
    def select_output(self,index):
        self.v['mode'].set(('srt','hard','soft')[index])
        if index==1 and self.v['source_mode'].get()!='auto' and self.v['cover_bottom'].get()=='0': self.v['cover_bottom'].set('16')
    def apply_preset(self,event=None):
        k=self.preset.get()
        if k.startswith('Cân bằng'):
            for key,val in {'whisper_model':'small','whisper_device':'cpu','translator':'nllb','translation_device':'cpu','chunk_minutes':'5','source_mode':'whisper','grouping':'off','review_mode':'off'}.items(): self.v[key].set(val)
        elif k.startswith('Tự động'):
            for key,val in {'source_mode':'auto','translator':'ollama','grouping':'smart','review_mode':'auto','cover_bottom':0}.items(): self.v[key].set(val)
            self.info.set('Tự động: ưu tiên SRT đã chọn, sau đó track Trung phù hợp, cuối cùng Whisper. Chọn hybrid nếu có chữ Trung gắn trên hình.')
        elif k.startswith('Ngữ cảnh'):
            self.v['translator'].set('ollama')
        elif k.startswith('OCR'):
            values={'source_mode':'hybrid' if k.startswith('OCR +') else 'ocr','source_srt':'','translator':'ollama','grouping':'smart','review_mode':'auto','ocr_device':'auto','ocr_profile':'fast','ocr_fps':3,'ocr_threads':4,'ocr_bottom':14,'ocr_center':80,'ocr_offset':2,'encoder':'auto','cover_bottom':16}
            for key,val in values.items(): self.v[key].set(val)
            self.info.set('OCR ưu tiên phụ đề trên hình; đã bỏ chọn SRT nhập tay. Xem vùng OCR trong Cài đặt nâng cao.')
    def pick_video(self): self.pick_file(self.source,[('Video','*.mp4 *.mkv *.webm *.mov *.avi *.ts *.m4v'),('Tất cả','*.*')]); self.info.set('Chọn Thông tin nguồn để kiểm tra thời lượng.')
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
        self.label(right,'Khung hình xem trước','Subheading.TLabel').pack(anchor='w'); pv=tk.Frame(right,bg='#080c12',height=168); pv.pack(fill='x',pady=(6,8)); pv.pack_propagate(False); self.preview_box=tk.Label(pv,bg='#080c12',fg=MUTED,text='Chọn một câu phụ đề',font=(FONT,10),height=8,anchor='center'); self.preview_box.pack(fill='both',expand=True); self.button(right,'Xem khung hình',self.preview_cue).pack(fill='x',pady=(0,4)); self.video_review_button=self.button(right,'Biên tập cùng video',self.video_review_dialog,True); self.video_review_button.pack(fill='x',pady=(0,4)); self.busy_buttons.append(self.video_review_button); self.button(right,'Dịch thử 12 câu (Ollama)',self.sample_context).pack(fill='x',pady=(0,8))
        t=ttk.Frame(right,style='Card.TFrame'); t.pack(fill='x'); t.columnconfigure(1,weight=1); t.columnconfigure(3,weight=1); self.label(t,'Từ','Card.TLabel').grid(row=0,column=0,padx=(0,5)); ttk.Entry(t,textvariable=self.from_time,width=12).grid(row=0,column=1,sticky='ew'); self.label(t,'Đến','Card.TLabel').grid(row=0,column=2,padx=5); ttk.Entry(t,textvariable=self.to_time,width=12).grid(row=0,column=3,sticky='ew'); self.label(right,'Lời thoại tiếng Trung','CardMuted.TLabel').pack(anchor='w',pady=(8,3)); self.orig=self.text_box(right,2); self.orig.pack(fill='x'); self.orig.configure(state='disabled'); self.label(right,'Bản dịch tiếng Việt','CardMuted.TLabel').pack(anchor='w',pady=(8,3)); self.edit=self.text_box(right,3); self.edit.pack(fill='x'); self.edit.bind('<Control-Return>',lambda _:self.apply_cue()); r=ttk.Frame(right,style='Card.TFrame'); r.pack(fill='x',pady=(8,0)); self.button(r,'Áp dụng',self.apply_cue,True,width=9).pack(side='left'); self.button(r,'Câu tiếp',lambda:self.move(1),width=8).pack(side='left',padx=5); self.button(r,'Xóa',self.delete_cue,width=5).pack(side='right')
        r=ttk.Frame(p); r.pack(fill='x',side='bottom',before=pan,pady=(8,0)); ttk.Label(r,textvariable=self.qc_label,style='Muted.TLabel').pack(side='left',fill='x',expand=True); self.button(r,'Lưu SRT',self.save_edits,width=9).pack(side='right'); self.render_button=self.button(r,'Xuất video',self.export_dialog,True,width=11); self.render_button.pack(side='right',padx=6); self.busy_buttons.append(self.render_button); self.button(r,'Thêm câu',self.add_cue,width=9).pack(side='right'); self.manual_button=self.button(r,'Sửa thủ công',self.manual_dialog); self.manual_button.pack(side='right',padx=6); self.busy_buttons.append(self.manual_button); self.bind('<Control-s>',lambda _:self.save_edits() if self.active_page=='editor' else None)
    def build_settings(self,p):
        self.header(p,'Cài đặt nâng cao','Thiết lập nhận diện, bản dịch và cách hiển thị phụ đề.')
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Nhận diện & dịch','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1)
        def field(p,row,col,label,key,values=None):
            self.label(p,label,'CardMuted.TLabel').grid(row=row,column=col,sticky='w',padx=(0,8),pady=5); w=ttk.Combobox(p,textvariable=self.v[key],values=values,state='readonly',width=15) if values else ttk.Entry(p,textvariable=self.v[key],width=18); w.grid(row=row,column=col+1,sticky='ew',padx=(0,12),pady=4); return w
        field(c,1,0,'Whisper','whisper_model',('tiny','base','small','medium','large-v3','turbo')); field(c,1,2,'Thiết bị Whisper','whisper_device',('cpu','cuda')); field(c,2,0,'Đoạn (phút)','chunk_minutes',('1','3','5','10','15','20','30')); field(c,2,2,'Luồng âm thanh (0+)','audio_track'); field(c,3,0,'Bộ dịch','translator',('nllb','ollama')); field(c,3,2,'Thiết bị NLLB','translation_device',('cpu','cuda')); field(c,4,0,'Model Ollama','ollama_model'); field(c,4,2,'Bối cảnh (Ollama)','dialogue_style',('auto','modern','historical')); self.label(c,'Ollama cần chạy trên máy và tải model trước. CUDA cần CUDA 12 / cuDNN 9 phù hợp.','CardMuted.TLabel',wraplength=810).grid(row=5,column=0,columnspan=4,sticky='w',pady=(6,0))
        self.label(c,'Ghi chú bối cảnh phim','CardMuted.TLabel').grid(row=6,column=0,sticky='w',pady=5); ttk.Entry(c,textvariable=self.v['film_context']).grid(row=6,column=1,columnspan=3,sticky='ew',pady=4); self.label(c,'Ollama: tóm tắt tình huống, nhân vật, quan hệ và thuật ngữ (tối đa 1500 ký tự).','CardMuted.TLabel',wraplength=810).grid(row=7,column=0,columnspan=4,sticky='w')
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'OCR, hợp nhất nguồn & kiểm định','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1)
        field(c,1,0,'Nguồn nhận diện','source_mode',('auto','whisper','ocr','hybrid')); field(c,1,2,'Thiết bị OCR','ocr_device',('cpu','auto','cuda'))
        field(c,2,0,'Chế độ OCR','ocr_profile',('fast','full')); field(c,2,2,'Mẫu / giây','ocr_fps',('2','3','4','5','6'))
        field(c,3,0,'Chiều cao vùng (%)','ocr_bottom'); field(c,3,2,'Chiều rộng vùng (%)','ocr_center')
        field(c,4,0,'Khoảng cách đáy (%)','ocr_offset'); field(c,4,2,'Luồng CPU OCR','ocr_threads')
        field(c,5,0,'Gộp câu','grouping',('off','smart','ai')); field(c,5,2,'Kiểm định Ollama','review_mode',('off','auto','full'))
        self.label(c,'hybrid: OCR trước, Whisper bổ sung đoạn thiếu. smart: gộp nhanh; ai: thêm lượt model. auto: sửa câu bị cảnh báo; full: kiểm định mọi câu. SRT nhập tay được ưu tiên hơn cả OCR và Whisper.','CardMuted.TLabel',wraplength=810).grid(row=6,column=0,columnspan=4,sticky='w',pady=(5,6))
        rr=ttk.Frame(c,style='Card.TFrame'); rr.grid(row=7,column=0,columnspan=4,sticky='ew'); self.button(rr,'Xem vùng OCR',self.show_ocr_preview).pack(side='left'); self.button(rr,'Dùng vùng OCR để che MP4',self.apply_ocr_mask).pack(side='left',padx=6)
        self.label(c,'CUDA cần setup_ocr_gpu.bat và kiểm tra thật; auto dùng CPU nếu GPU lỗi. Phim nhiều dòng: chọn full và mở rộng vùng.','CardMuted.TLabel',wraplength=810).grid(row=8,column=0,columnspan=4,sticky='w',pady=(6,0))
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Nguồn & từ điển','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1); self.label(c,'SRT tiếng Trung','CardMuted.TLabel').grid(row=1,column=0,sticky='w'); ttk.Entry(c,textvariable=self.v['source_srt']).grid(row=1,column=1,sticky='ew'); self.button(c,'Chọn',lambda:self.pick_file(self.v['source_srt'],[('SRT','*.srt')])).grid(row=1,column=2,padx=5); self.button(c,'Bỏ chọn',lambda:self.v['source_srt'].set('')).grid(row=1,column=3,sticky='w'); self.label(c,'Từ điển JSON','CardMuted.TLabel').grid(row=2,column=0,sticky='w',pady=5); ttk.Entry(c,textvariable=self.v['glossary']).grid(row=2,column=1,sticky='ew'); self.button(c,'Chọn',lambda:self.pick_file(self.v['glossary'],[('JSON','*.json')])).grid(row=2,column=2,padx=5); self.button(c,'Chỉnh từ điển',self.glossary_dialog).grid(row=2,column=3,sticky='w'); field(c,3,0,'YouTube (p)','youtube_quality',('480','720','1080')); self.button(c,'Bỏ từ điển',lambda:self.v['glossary'].set('')).grid(row=3,column=2,columnspan=2,sticky='w',padx=5)
        c=self.card(p); c.pack(fill='x',pady=(0,10)); self.label(c,'Kiểu phụ đề và xuất MP4','Subheading.TLabel').grid(row=0,column=0,columnspan=4,sticky='w',pady=(0,8)); c.columnconfigure(1,weight=1); c.columnconfigure(3,weight=1); field(c,1,0,'Cỡ chữ (18–64)','font_size'); field(c,1,2,'Cách đáy (%)','margin'); field(c,2,0,'Che chữ gốc (%)','cover_bottom'); field(c,2,2,'Encoder','encoder',('auto','libx264','h264_nvenc')); field(c,3,0,'CRF / CQ (16–30)','crf'); self.label(c,'Che chữ gốc là dải đen, không xóa thông minh. Bản MKV không che được chữ đã gắn trên video.','CardMuted.TLabel',wraplength=810).grid(row=4,column=0,columnspan=4,sticky='w',pady=(7,0))
        r=ttk.Frame(p); r.pack(fill='x'); self.button(r,'Lưu thiết lập',self.store_settings,True).pack(side='left'); self.button(r,'Kiểm tra môi trường',self.check_environment).pack(side='left',padx=6)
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
                import json; obj=json.loads(t.get('1.0','end'))
                if not isinstance(obj,dict): raise ValueError('Từ điển phải là một đối tượng JSON.')
                for key in ('names','replace_vi'):
                    v=obj.get(key,{})
                    if not isinstance(v,dict) or not all(isinstance(a,str) and a and isinstance(b,str) and b for a,b in v.items()): raise ValueError('Từ điển phải gồm các cặp chuỗi không rỗng.')
                # Keep older project settings pointing to immutable dictionary snapshots.
                target=DATA/'glossaries'/(engine.digest(obj)+'.json'); engine.save_json(target,obj); self.v['glossary'].set(str(target)); self.save_preferences(); d.destroy(); self.status.set('Đã lưu từ điển riêng. Dịch lại để áp dụng.')
            except Exception as e: messagebox.showerror('Từ điển',str(e),parent=d)
        self.button(f,'Lưu từ điển riêng',save,True).pack(anchor='e',pady=8)
    def launch(self,func,kind):
        if self.worker: return
        self.stop=threading.Event(); self.percent.set(0); self.progress_label.set('0%'); self.status.set('Đang xử lý...'); self.started_at=time.monotonic()
        for b in self.busy_buttons: b.configure(state='disabled')
        self.cancel.configure(state='normal'); self.edit.configure(state='disabled'); job=engine.Job(lambda t:self.events.put(('log',t)),lambda p,t:self.events.put(('progress',(p,t))),self.stop)
        def run():
            try: self.events.put(('done',(kind,func(job))))
            except engine.Cancelled as e: self.events.put(('cancelled',str(e)))
            except Exception as e: self.events.put(('error',(str(e),traceback.format_exc())))
        self.worker=threading.Thread(target=run,daemon=True); self.worker.start()
    def start_job(self):
        if self.worker: return
        try:
            source=self.source.get().strip(); s=self.settings()
            if not source: raise ValueError('Chưa chọn nguồn phim.')
            if source.startswith(('http://','https://')):
                engine.youtube_id(source)
                if not s.allow_youtube: raise ValueError('Xác nhận quyền tải video YouTube trước.')
            if not self.ensure_saved(): return
            engine.check_tools(); self.save_preferences(); self.launch(lambda j:engine.process(source,s,j),'process'); self.show('log')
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
                        elif typ=='render': self.log_line('Video: '+str(result)); self.status.set('Đã xuất video · '+str(result)); self.show('editor'); messagebox.showinfo('Hoàn tất','Đã xuất: '+str(result),parent=self)
                        elif typ in ('repair','context_review'):
                            msg=f'Đã sửa {result["fixed"]} câu; {result["failed"]} chưa sửa được; {result["skipped"]} giữ nguyên.'
                            if result.get('nllb_fixed',0): msg+=f' NLLB đã sửa {result["nllb_fixed"]} câu; nên rà soát bản dịch dự phòng.'
                            if result.get('paused'): msg+=f' Đã kiểm tra thêm {result["session_reviewed"]} câu trong lượt này. Còn {result["remaining"]} câu. Mở Hiệu đính 100 câu và bấm tiếp tục.'
                            elif result['stopped']: msg+=f' Dừng an toàn, còn {result["remaining"]} câu chưa xử lý.'
                            if result.get('backup'): self.log_line('Bản sao lưu: '+result['backup'])
                            self.log_line(msg); self.status.set(msg); self.show('editor')
                            messagebox.showinfo('Hiệu đính theo ngữ cảnh' if typ=='context_review' else 'Dịch lại chọn lọc',msg+' Các thay đổi thành công đã lưu vào edited.vi.srt.',parent=self)
                        elif typ=='inspect': self.info.set(result); self.status.set('Đã kiểm tra nguồn')
                        elif typ=='environment':
                            for name,ok,detail in result: self.log_line(f'{name}: {"OK" if ok else "CHƯA CÓ"} — {detail}')
                    except Exception as e: self.log_line(str(e)); messagebox.showerror('Kết quả',str(e),parent=self)
                elif kind=='cancelled': self.finished(); self.status.set(data); self.log_line(data)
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
        for k,val in m.get('settings',{}).items():
            if k in self.v and k!='allow_youtube': self.v[k].set(val)
        self.v['allow_youtube'].set(False); self.source.set(str(v)); self.preset.set('Tùy chỉnh'); self.display_mode.set({'srt':'SRT / ASS — kiểm tra trước','hard':'MP4 — phụ đề cố định','soft':'MKV — bật / tắt phụ đề'}.get(self.v['mode'].get(),'SRT / ASS — kiểm tra trước'))
        if resume or not m.get('complete_subtitles',auto.exists()) or not auto.exists(): self.show('new'); self.status.set('Đã nạp thiết lập. Bấm Bắt đầu / Tiếp tục xử lý.'); return False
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
            review=video_review.VideoReview(video,session,lambda:engine.project_lock(lock_root),
                selected=self.selected if self.selected is not None and 0<=self.selected<len(session.cues) else 0,
                cover=(int(self.v['cover_bottom'].get()) if self.v['source_mode'].get()=='auto' else int(self.v['cover_bottom'].get()) or 16), duration=meta['duration'],
                font_size=int(self.v['font_size'].get()))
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
        root,video,meta=self.project; state_path=root/'context-review-state.json'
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
        rr=ttk.Frame(f); rr.pack(fill='x',pady=8); self.label(rr,'Model Ollama').pack(side='left')
        model=tk.StringVar(value=self.v['ollama_model'].get()); ttk.Entry(rr,textvariable=model).pack(side='left',fill='x',expand=True,padx=(12,0))
        use_nllb=tk.BooleanVar(value=True); restart=tk.BooleanVar(value=False); pause_250=tk.BooleanVar(value=True)
        ttk.Checkbutton(f,text='NLLB CPU dự phòng cho câu vẫn chưa dịch',variable=use_nllb).pack(anchor='w',pady=4)
        ttk.Checkbutton(f,text='Tạm dừng sau 250 câu mới (giữ checkpoint)',variable=pause_250).pack(anchor='w',pady=4)
        ttk.Checkbutton(f,text='Bắt đầu lượt mới (không xóa SRT đã sửa)',variable=restart).pack(anchor='w',pady=4)
        self.label(f,hint,'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(5,3))
        self.label(f,'Giữ timeline, bản auto.vi.srt và các câu ngoài phạm vi. Lưu từng nhóm vào edited.vi.srt, sao lưu trước khi sửa. Câu bị từ chối giữ nguyên. AI có thể sửa sai nghĩa; nên xem lại đoạn thử đầu tiên.', 'Muted.TLabel',wraplength=575).pack(anchor='w',pady=(4,8))
        def start():
            try:
                rows=list(range(total)) if scope.get()=='all' else repair.select_rows(self.cues,'range',first=int(start_var.get()),last=int(end_var.get()))
                s=dataclasses.replace(self.settings(),translator='ollama',ollama_model=model.get().strip(),review_mode='off',grouping='off',mode='srt'); s.validate()
                active=Path(self.active_srt); source=Path(meta['zh']); expected_zh=list(self.zh); expected_vi=list(self.cues)
                reload_path=self.project_file; lock_root=root.parent.parent if root.parent.name=='revisions' else root
                resume=not restart.get(); fallback_enabled=use_nllb.get(); batch_limit=250 if pause_250.get() else None
                def run(j):
                    engine.preflight(str(video),s,j,translation_only=True)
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
                        req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),headers={'Content-Type':'application/json'})
                        try: return engine.ollama_response(req,j,label,timeout=timeout)
                        except urllib.error.HTTPError as exc:
                            detail=exc.read(2048).decode('utf-8','replace'); exc.close()
                            raise context_review.ServiceError(f'HTTP {exc.code}: {detail[:400]}') from exc
                    try:
                        with engine.project_lock(lock_root):
                            return repair.repair_file(source,active,expected_zh,expected_vi,rows,runner=context_review.review_rows,
                                read_srt=engine.read_srt,write_srt=lambda p,c:engine.write_srt(p,c,wrap=True),write_backup=engine.atomic_text,
                                model=s.ollama_model,style=s.dialogue_style,context=s.film_context,names=glossary['names'],
                                ask=ask,check=j.check,log=j.log,progress=j.progress,aliases=lambda t:engine.replace_aliases(t,glossary),
                                issues=lambda z,v,d:engine.pipeline.translation_issues(z,v,glossary,d),
                                fallback=fallback if fallback_enabled else None,settings_key=engine.digest(glossary),resume=resume,max_new_rows=batch_limit,
                                load_state=lambda:engine.load_json(state_path) if state_path.exists() else None,
                                save_state=lambda state:engine.save_json(state_path,state))
                    finally:
                        if nllb is not None: nllb.close()
                self.repair_reload=(reload_path,self.only_issues.get()); d.destroy(); self.launch(run,'context_review'); self.show('log')
            except Exception as exc: messagebox.showerror('Hiệu đính theo ngữ cảnh',str(exc),parent=d)
        self.button(f,'Bắt đầu / Tiếp tục hiệu đính',start,True).pack(anchor='e',pady=(4,0))

    def retranslate_context(self):
        if self.worker or not self.project or not self.ensure_saved(): return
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
        if self.worker or not self.project or not self.save_edits(): return
        if any(engine.is_deferred(c.text) for c in self.cues):
            messagebox.showwarning('Còn câu chưa dịch','Bật Chỉ câu cần kiểm tra hoặc tìm [CHƯA DỊCH], sửa rồi lưu SRT trước khi xuất video.',parent=self); return
        d=tk.Toplevel(self); d.title('Xuất video'); d.geometry('650x630'); d.configure(bg=BG); d.transient(self); d.grab_set()
        f=ttk.Frame(d,padding=16); f.pack(fill='both',expand=True); self.label(f,'Xuất phim có Vietsub','Heading.TLabel').pack(anchor='w')
        mode=tk.StringVar(value='MP4 — phụ đề cố định'); ttk.Combobox(f,textvariable=mode,state='readonly',values=('MP4 — phụ đề cố định','MKV — bật / tắt phụ đề')).pack(fill='x',pady=8)
        cover=tk.StringVar(value=self.v['cover_bottom'].get() if self.v['cover_bottom'].get()!='0' or self.v['source_mode'].get()=='auto' else '16')
        r=ttk.Frame(f); r.pack(fill='x',pady=5); self.label(r,'Che chữ gốc từ đáy (%) · 0 = tắt').pack(side='left'); ttk.Spinbox(r,from_=0,to=40,textvariable=cover,width=6).pack(side='right')
        font_size=tk.StringVar(value=self.v['font_size'].get())
        r=ttk.Frame(f); r.pack(fill='x',pady=5); self.label(r,'Cỡ chữ phụ đề (18–64)').pack(side='left'); ttk.Spinbox(r,from_=18,to=64,textvariable=font_size,width=6).pack(side='right')
        self.label(f,'MP4: dải đen che chữ gốc, sau đó gắn chữ Việt. MKV: không thể che chữ đã gắn. Xem trước tại câu đang chọn, chỉnh vùng che nếu còn chữ Trung.','Muted.TLabel',wraplength=600).pack(anchor='w')
        pv=tk.Frame(f,bg='#080c12',height=280); pv.pack(fill='x',pady=8); pv.pack_propagate(False); preview=tk.Label(pv,bg='#080c12',fg=MUTED,text='Bấm xem trước để kiểm tra vùng che.'); preview.pack(fill='both',expand=True)
        root,v,m=self.project; cue=self.cues[self.selected if self.selected is not None else 0]; result_queue=queue.Queue(); generation=[0]
        def selected_settings():
            hard=mode.get().startswith('MP4'); s=dataclasses.replace(self.settings(),mode='hard' if hard else 'soft',cover_bottom=int(cover.get()) if hard else 0,font_size=int(font_size.get())); s.validate(); return s
        def show_preview():
            try:
                s=selected_settings(); generation[0]+=1; gen=generation[0]
                if s.mode=='soft':
                    preview.configure(image='',text='MKV giữ chữ gốc; trình phát quyết định cách hiện phụ đề.')
                    return
                preview.configure(image='',text='Đang tạo khung hình...')
                def run():
                    try: result_queue.put((gen,engine.preview(v,cue,s,590,270),None))
                    except Exception as e: result_queue.put((gen,None,str(e)))
                threading.Thread(target=run,daemon=True).start()
            except Exception as e: messagebox.showerror('Xem trước',str(e),parent=d)
        # Cancel callback on close, including when export starts.
        pending=[None]
        def tick():
            try:
                while True:
                    gen,png,error=result_queue.get_nowait()
                    if gen!=generation[0]: continue
                    if error: preview.configure(image='',text=error[:250]); continue
                    preview.image=tk.PhotoImage(data=base64.b64encode(png).decode('ascii')); preview.configure(image=preview.image,text='')
            except queue.Empty: pass
            pending[0]=d.after(100,tick)
        def close():
            if pending[0] is not None: d.after_cancel(pending[0])
            preview.configure(image=''); preview.image=None
            d.destroy()
        d.protocol('WM_DELETE_WINDOW',close); pending[0]=d.after(100,tick)
        self.button(f,'Xem trước vùng che',show_preview).pack(anchor='w',pady=4)
        def do():
            try:
                s=selected_settings(); dest=filedialog.asksaveasfilename(parent=d,initialdir=root,initialfile=v.stem+'.vietsub'+('.mp4' if s.mode=='hard' else '.mkv'),defaultextension='.mp4' if s.mode=='hard' else '.mkv',filetypes=[('Video','*.mp4' if s.mode=='hard' else '*.mkv')])
                if not dest: return
                if Path(dest).suffix.lower()!=('.mp4' if s.mode=='hard' else '.mkv'): raise ValueError('Định dạng file không đúng.')
                if s.mode=='hard': self.v['cover_bottom'].set(str(s.cover_bottom)); self.v['font_size'].set(str(s.font_size)); self.save_preferences()
                src=self.active_srt; close(); self.launch(lambda j:engine.render(v,src,dest,s,j),'render'); self.show('log')
            except Exception as e: messagebox.showerror('Xuất',str(e),parent=d)
        self.button(f,'Chọn nơi lưu và xuất',do,True).pack(anchor='e',pady=8)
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
        if self.ensure_saved(): self.destroy()

if __name__=='__main__': App().mainloop()
