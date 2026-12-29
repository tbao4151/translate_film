"""A local editing workspace independent of Concat."""
from dataclasses import dataclass, replace
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import engine
from video_edit_audio import PreviewAudio
from video_edit_captions import Caption
from video_edit_effects import EFFECTS
from video_edit_preview import ScenePreview
from video_edit_project import Clip, EffectBlock, Project, needs_mix
from video_edit_voice import Voice, discard_takes, generate_voices

BG = '#10162a'
PANEL = '#19233d'
STAGE = '#0b1021'
TRACK = '#283655'
TEXT = '#edf2ff'
MUTED = '#b1bedc'
ACCENT = '#80e7e1'
LINE = '#435783'
CLIP_TOP, CLIP_BOTTOM = 39, 89
FX_TOP, FX_BOTTOM = 97, 126
CAPTION_TOP, CAPTION_BOTTOM = 134, 165
VOICE_TOP, VOICE_BOTTOM = 172, 203
TRACK_END = 134
TRIM_GRIP = 7
_MIX_PLAYING = object()


@dataclass
class _TrimDrag:
    clip: Clip
    start: int
    leading: bool
    anchor_x: float
    px_per_ms: float
    source_edge: int


@dataclass
class _BlockDrag:
    block: EffectBlock | Caption | Voice
    edge: str
    anchor_x: float
    px_per_ms: float
    start_ms: int
    end_ms: int


def _clock(ms):
    seconds, sub = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}.{sub:03d}'


def _decode(requests, results):
    decoder = ScenePreview()
    try:
        while (request := requests.get()) is not None:
            if request == ():
                decoder.close()
                continue
            token, layers, _, width, height, composite, caption, timed = request
            try:
                result = decoder.read(layers, width, height, timed, composite, caption)
            except Exception as exc:
                result = str(exc)
            results.put((token, result))
    finally:
        decoder.close()


def _probe(paths, results, stop):
    media, failures = [], []
    for path in paths:
        if stop.is_set():
            return
        try:
            media.append(Project.probe_video(path))
        except (OSError, ValueError, RuntimeError) as exc:
            failures.append(str(exc))
    results.put((media, failures))


class VideoEditor(tk.Toplevel):
    def __init__(self, parent, manifest, source, saved_translation=None):
        manifest = Path(manifest)
        existing = manifest.exists()
        self.project = Project(manifest)
        super().__init__(parent)
        self.manifest = manifest
        self.source = source
        self.saved_translation = saved_translation
        self.selected_caption = None
        self._caption_values = ('', '', '')
        self._voice_values = ('', '', False)
        self._voice_events, self._voice_stop = queue.Queue(), None
        self._voice_selected = False
        self.title('BaoNghia EditVideo · Vietsub Studio')
        self.configure(bg=BG)
        self.geometry(f'{min(1290, self.winfo_screenwidth() - 48)}x'
                      f'{min(790, self.winfo_screenheight() - 100)}')
        self.minsize(840, 690)
        self._has_saved = existing
        self._trim_values = self._fx_values = ('', '')
        self.saved_state = self._snapshot()
        self.selected = self.project.clips[0].id if self.project.clips else None
        self.position_ms = 0
        self.playing = False
        self.audio = PreviewAudio()
        self._audio_muted = False
        self._audio_clip = None
        self.preview_image = None
        self._drag = None
        self._trim_drag = None
        self._ignore_drag = False
        self.selected_fx = None
        self._block_drag = None
        self.fx_preset = tk.StringVar(self, EFFECTS['mono'][0])
        self.fx_start, self.fx_end = tk.StringVar(self), tk.StringVar(self)
        self._effect_drag = None
        self._effect_drag_cancelled = False
        self.effect_strength_text = tk.StringVar(self)
        self._zoom = 1.
        self._token = 0
        self._request = None
        self._preview_busy = False
        self._preview_trim = None
        self._requests, self._results = queue.Queue(), queue.Queue()
        self._imports, self._import_stop = queue.Queue(), threading.Event()
        self._export_events, self._export_stop = queue.Queue(), None
        self._importing = self._seed_import = False
        self._poll_id = self._resize_id = None
        self.in_time, self.out_time = tk.StringVar(self), tk.StringVar(self)
        self.clock = tk.StringVar(self)
        self.notice = tk.StringVar(self, 'Video nguồn không bị thay đổi')
        self._build()
        self._refresh()
        for value in (self.in_time, self.out_time, self.fx_start, self.fx_end,
                      self.caption_start, self.caption_end, self.caption_text, *self.voice_fields):
            value.trace_add('write', lambda *_: self._save_status())
        self._decoder = threading.Thread(target=_decode, args=(self._requests, self._results), daemon=True)
        self._decoder.start()
        self._poll_id = self.after(20, self._poll_preview)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Control-s>', self._save_key)
        self.bind('<Control-z>', self._undo_key)
        if not existing:
            self.import_paths((source,), seed=True)

    def _build(self):
        style = ttk.Style(self)
        style.configure('VideoEdit.TButton', foreground=TEXT, background=TRACK, padding=(9, 6))
        style.map('VideoEdit.TButton', background=[('active', LINE), ('disabled', PANEL)],
                  foreground=[('disabled', '#757a89')])
        style.configure('VideoEdit.Save.TButton', background=ACCENT, foreground='#101719', padding=(14, 7))
        style.map('VideoEdit.Save.TButton', background=[('active', '#89ecdc')],
                  foreground=[('disabled', '#495f5d')])
        style.configure('VideoEdit.Treeview', rowheight=32, background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, borderwidth=0)
        style.map('VideoEdit.Treeview', background=[('selected', '#284b4a')],
                  foreground=[('selected', TEXT)])
        style.configure('VideoEdit.Treeview.Heading', background=TRACK, foreground=MUTED)
        style.configure('VideoEdit.TNotebook', background=PANEL, borderwidth=0)
        style.configure('VideoEdit.TNotebook.Tab', background=TRACK, foreground=MUTED, padding=(3, 7))
        style.map('VideoEdit.TNotebook.Tab', background=[('selected', LINE)],
                  foreground=[('selected', TEXT)])
        style.configure('VideoEdit.TEntry', fieldbackground=STAGE, foreground=TEXT, insertcolor=TEXT)
        style.configure('VideoEdit.Export.TButton', background='#c5b0ff', foreground=STAGE,
                        padding=(14, 7), font=('TkDefaultFont', 10, 'bold'))
        style.map('VideoEdit.Export.TButton', background=[('disabled', TRACK), ('active', '#e0d3ff')],
                  foreground=[('disabled', MUTED)])

        header = tk.Frame(self, bg=BG)
        header.pack(fill='x', padx=14, pady=10)
        self._label(header, 'BN', bg='#794ce0', size=14, bold=True, padx=9, pady=6).pack(side='left')
        brand = tk.Frame(header, bg=BG)
        brand.pack(side='left', padx=10)
        self._label(brand, 'BaoNghia EditVideo', bg=BG, size=16, bold=True).pack(anchor='w')
        self._label(brand, 'VIETSUB STUDIO  /  cre: NVTBao & Vmnghia', bg=BG, fg=MUTED, size=8).pack(anchor='w')
        self.export_button = ttk.Button(header, text='Xuất MP4', command=self.choose_export,
                                        style='VideoEdit.Export.TButton')
        self.export_button.pack(side='right', padx=(8, 0))
        self.save_button = self._button(header, 'Lưu timeline', self.save, accent=True, side='right')

        self.caption_import = self._button(header, 'Nhập phụ đề', self.import_captions, side='left', padx=(10, 4))
        self.caption_add = self._button(header, '+ Câu', self.add_caption, side='left')
        self.voice_cancel = ttk.Button(header, text='Dừng giọng', command=self.cancel_voice,
                                       style='VideoEdit.TButton')

        # Move a guide while dragging; only resize the preview on release.
        self.timeline_split = tk.PanedWindow(self, orient='vertical', bg=LINE, bd=0,
                                             sashwidth=7, sashrelief='raised', opaqueresize=False,
                                             proxybackground=ACCENT)
        main = self.workspace_split = tk.PanedWindow(self.timeline_split, orient='horizontal',
                                                     bg=LINE, bd=0, sashwidth=7, sashrelief='raised',
                                                     opaqueresize=False, proxybackground=ACCENT)
        self.timeline_split.add(main, minsize=315, stretch='always')
        library = self._panel(main, 225, 175, '01   KHO VIDEO')
        self.import_button = self._button(library, '+  Nhập video / ảnh', self._choose_media, fill='x', pady=(2, 8))
        self.append_button = self._button(library, '+  Đưa xuống timeline', self.append,
                                          side='bottom', fill='x', pady=(7, 0))
        self.layer_button = self._button(library, '+  Lớp phủ tại vạch', self.add_layer, side='bottom', fill='x')
        media_body = tk.Frame(library, bg=PANEL)
        media_body.pack(fill='both', expand=True)
        self.media_list = ttk.Treeview(media_body, columns=('time',), selectmode='browse',
                                       style='VideoEdit.Treeview')
        self.media_list.heading('#0', text='Tệp')
        self.media_list.heading('time', text='Giây')
        self.media_list.column('#0', width=110, minwidth=75)
        self.media_list.column('time', width=50, stretch=False, anchor='e')
        scroll = ttk.Scrollbar(media_body, orient='vertical', command=self.media_list.yview)
        scroll.pack(fill='y', side='right')
        self.media_list.configure(yscrollcommand=scroll.set)
        self.media_list.pack(fill='both', expand=True)
        self.media_list.bind('<<TreeviewSelect>>', lambda _: self._controls())
        self.media_list.bind('<Double-1>', self._append_clicked_media)

        monitor = self._panel(main, None, 285, '02   XEM TRƯỚC', stretch='always')
        transport = tk.Frame(monitor, bg=PANEL)
        transport.pack(side='bottom', fill='x', pady=(8, 0))
        self._label(transport, textvariable=self.clock, size=10, fg=ACCENT).pack(side='top', anchor='e')
        self.play_button = self._button(transport, 'Phát', self.toggle_play, side='left')
        self.audio_button = self._button(transport, 'Tắt tiếng', self._toggle_audio, side='left', padx=(5, 0))
        holder = tk.Frame(monitor, bg=STAGE)
        holder.pack(fill='both', expand=True)
        self.preview = self._label(holder, 'Chưa có clip trên timeline', bg=STAGE, fg=MUTED, wraplength=310)
        self.preview.place(relwidth=1, relheight=1)
        holder.bind('<Configure>', self._resized)

        inspector = self._panel(main, 280, 278, '03   THUỘC TÍNH')
        tabs = self.inspector_tabs = ttk.Notebook(inspector, style='VideoEdit.TNotebook')
        tabs.pack(fill='both', expand=True)
        edits = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        looks = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        tabs.add(edits, text='Cắt')
        tabs.add(looks, text='Hiệu ứng')
        timed = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        tabs.add(timed, text='FX')
        layer = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        tabs.add(layer, text='Lớp')
        mix = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        tabs.add(mix, text='Âm')
        speed = tk.Frame(tabs, bg=PANEL, padx=6, pady=6)
        tabs.add(speed, text='Tốc độ')
        self.speed_start, self.speed_end = tk.StringVar(self), tk.StringVar(self)
        self.speed_duration = tk.StringVar(self)
        self._label(speed, textvariable=self.speed_duration, fg=ACCENT).pack(anchor='w', pady=(0, 6))
        for label, var in (('Đầu clip (%)', self.speed_start), ('Cuối clip (%)', self.speed_end)):
            row = tk.Frame(speed, bg=PANEL)
            row.pack(fill='x', pady=3)
            self._label(row, label, fg=MUTED).pack(side='left')
            field = ttk.Spinbox(row, from_=25, to=400, increment=5, width=6, textvariable=var)
            field.pack(side='right')
            field.bind('<Return>', lambda _: self.apply_speed())
        self.speed_button = self._button(speed, 'Áp dụng tốc độ', self.apply_speed, fill='x', pady=5)
        self._label(speed, '25–400% · Hai mức bằng nhau để chạy đều, khác nhau để tăng hoặc giảm dần.',
                    fg=MUTED, wraplength=180, justify='left').pack(anchor='w')
        self.clip_gain, self.track_gain = tk.StringVar(self), tk.StringVar(self)
        self.clip_mute, self.track_mute = tk.BooleanVar(self), tk.BooleanVar(self)
        self.mix_lane = tk.StringVar(self)
        for label, gain, mute in ((tk.StringVar(self, 'Clip đang chọn'), self.clip_gain, self.clip_mute),
                                  (self.mix_lane, self.track_gain, self.track_mute)):
            self._label(mix, textvariable=label, fg=ACCENT).pack(anchor='w')
            row = tk.Frame(mix, bg=PANEL)
            row.pack(fill='x', pady=(3, 8))
            field = ttk.Spinbox(row, from_=0, to=200, width=5, textvariable=gain)
            field.pack(side='left')
            field.bind('<Return>', lambda _: self.apply_mix())
            self._label(row, '%').pack(side='left')
            tk.Checkbutton(row, text='Tắt tiếng', variable=mute, bg=PANEL, fg=TEXT,
                           selectcolor=STAGE, activebackground=PANEL, activeforeground=ACCENT).pack(side='right')
        self.apply_mix_button = self._button(mix, 'Áp dụng âm lượng', self.apply_mix, fill='x')
        self._label(mix, '0–200% · Tác động cả bản nghe thử và MP4', fg=MUTED,
                    wraplength=185, justify='left').pack(anchor='w', pady=6)
        self.transform_vars = [tk.StringVar(self) for _ in range(4)]
        for label, var in zip(('Tâm X (%)', 'Tâm Y (%)', 'Kích thước (%)', 'Độ hiện (%)'), self.transform_vars):
            row = tk.Frame(layer, bg=PANEL)
            row.pack(fill='x', pady=2)
            self._label(row, label, fg=MUTED).pack(side='left')
            field = ttk.Entry(row, width=7, textvariable=var, style='VideoEdit.TEntry')
            field.pack(side='right')
            field.bind('<Return>', lambda _: self.apply_transform())
        self.transform_button = self._button(layer, 'Áp dụng lớp', self.apply_transform, fill='x', pady=3)
        marks = tk.Frame(layer, bg=PANEL)
        marks.pack(fill='x')
        self.key_button = self._button(marks, '◆ Đặt mốc', self.set_key, side='left')
        self.drop_key_button = self._button(marks, 'Bỏ mốc', lambda: self.set_key(True), side='right')
        self.remove_button = self._button(layer, 'Xóa clip', self.remove_clip, fill='x', pady=3)
        self.fx_label = self._label(timed, 'Chọn khối trên làn FX', fg=ACCENT, wraplength=190)
        self.fx_label.pack(anchor='w')
        self.fx_entries = []
        for label, variable in (('Bắt đầu (giây)', self.fx_start), ('Kết thúc (giây)', self.fx_end)):
            self._label(timed, label, fg=MUTED).pack(anchor='w', pady=(3, 0))
            entry = ttk.Entry(timed, style='VideoEdit.TEntry', textvariable=variable)
            self.fx_entries.append(entry)
            entry.pack(fill='x')
            entry.bind('<Return>', lambda _: self._apply_fx_times())
            entry.bind('<Control-z>', lambda _: 'break')
        actions = tk.Frame(timed, bg=PANEL)
        actions.pack(fill='x', pady=(6, 0))
        self.fx_apply = self._button(actions, 'Đặt mốc', self._apply_fx_times, side='left')
        self.fx_delete = self._button(actions, 'Xóa FX', self._delete_fx, side='right')
        self._button(timed, 'Chỉnh cường độ →', lambda: tabs.select(looks), fill='x', pady=(6, 0))
        panel = self.caption_panel = tk.Frame(inspector, bg=PANEL)
        self._build_dialogue(panel)
        inspector = edits
        self.effect_label = self._label(looks, fg=ACCENT, wraplength=190, justify='left')
        self.effect_label.pack(anchor='w', pady=(0, 5))
        presets = tk.Frame(looks, bg=PANEL)
        presets.pack(fill='x')
        presets.columnconfigure((0, 1), weight=1, uniform='presets')
        self.effect_buttons = {}
        for index, (effect, (label, color)) in enumerate(EFFECTS.items()):
            cell = tk.Frame(presets, bg=color, padx=2)
            cell.grid(row=index // 2, column=index % 2, sticky='ew', padx=2, pady=2)
            self.effect_buttons[effect] = self._button(cell, label, lambda key=effect: self.set_effect(key), fill='x')
        amount = tk.Frame(looks, bg=PANEL)
        amount.pack(fill='x', pady=(7, 0))
        self._label(amount, 'Cường độ (%)', fg=MUTED).pack(side='left')
        self.effect_apply = ttk.Button(amount, text='Đặt', width=5, command=self._apply_strength,
                                       style='VideoEdit.TButton')
        self.effect_apply.pack(side='right')
        self.effect_entry = ttk.Entry(amount, width=6, justify='center', style='VideoEdit.TEntry',
                                      textvariable=self.effect_strength_text)
        self.effect_entry.pack(side='right', padx=4)
        self.effect_entry.bind('<Return>', self._apply_strength)
        self._effect_level = tk.IntVar(self, 100)
        self.effect_scale = tk.Scale(looks, from_=0, to=100, orient='horizontal', resolution=1, showvalue=False,
                                     bg=PANEL, fg=TEXT, troughcolor=STAGE, activebackground=ACCENT,
                                     highlightbackground=PANEL, highlightcolor=ACCENT, borderwidth=1,
                                     variable=self._effect_level)
        self.effect_scale.pack(fill='x', pady=(4, 0))
        self._syncing_strength = False
        self._effect_level.trace_add('write', self._slide_strength)
        self.effect_scale.bind('<ButtonPress-1>', self._begin_strength)
        self.effect_scale.bind('<B1-Motion>', self._guard_strength_motion)
        self.effect_scale.bind('<ButtonRelease-1>', self._end_strength)
        for button in (2, 3):
            for sequence in (f'<ButtonPress-{button}>', f'<B{button}-Motion>', f'<ButtonRelease-{button}>'):
                self.effect_scale.bind(sequence, lambda _: 'break')
        self.clip_name = self._label(inspector, 'Chọn một clip', wraplength=200, justify='left', anchor='w',
                                     height=1, bold=True)
        self.clip_name.pack(anchor='w', pady=(2, 4))
        self.clip_bounds = self._label(inspector, fg=MUTED, wraplength=205, justify='left', size=9)
        self.clip_bounds.pack(anchor='w', pady=(0, 5))
        self._label(inspector, 'Đầu nguồn (giây)', fg=MUTED).pack(anchor='w')
        self.in_entry = ttk.Entry(inspector, style='VideoEdit.TEntry', textvariable=self.in_time)
        self.in_entry.pack(fill='x', pady=(1, 4))
        self._label(inspector, 'Cuối nguồn (giây)', fg=MUTED).pack(anchor='w')
        self.out_entry = ttk.Entry(inspector, style='VideoEdit.TEntry', textvariable=self.out_time)
        self.out_entry.pack(fill='x', pady=(1, 5))
        self.trim_button = self._button(inspector, 'Áp dụng cắt đầu / cuối', self.trim, fill='x')
        self._label(inspector, 'Mốc tính từ đầu tệp nguồn.', fg=MUTED, size=9).pack(anchor='w', pady=(5, 0))

        bottom = tk.Frame(self.timeline_split, bg=PANEL, padx=10, pady=8)
        self.timeline_split.add(bottom, height=255, minsize=255, stretch='never')
        strip = tk.Frame(bottom, bg=PANEL)
        strip.pack(fill='x', pady=(0, 6))
        self._label(strip, '04   TIMELINE', fg=ACCENT, bold=True).pack(side='left', padx=(0, 10))
        self.undo_button = self._button(strip, 'Hoàn tác', self.undo, side='left')
        self.split_button = self._button(strip, 'Tách tại vạch', self.split, side='left', padx=4)
        self.left_button = self._button(strip, '← Dời trái', lambda: self.move(-1), side='left')
        self.right_button = self._button(strip, 'Dời phải →', lambda: self.move(1), side='left', padx=4)
        fx_tools = tk.Frame(bottom, bg=PANEL)
        fx_tools.pack(fill='x', pady=(0, 4))
        choices = ttk.Combobox(fx_tools, textvariable=self.fx_preset, state='readonly', width=15,
                               values=tuple(label for key, (label, _) in EFFECTS.items() if key != 'none'))
        choices.pack(side='left', padx=(0, 4))
        self.add_fx_button = self._button(fx_tools, '+ FX tại vạch', self._add_fx_from_menu, side='left')
        self.transition_kind = ttk.Combobox(fx_tools, width=12, state='readonly',
                                             values=('Không nối', 'Hòa tan', 'Quét trái'))
        self.transition_kind.pack(side='left', padx=(12, 4))
        self.transition_ms = tk.StringVar(self, '500')
        ttk.Spinbox(fx_tools, from_=100, to=10000, increment=100, width=6,
                    textvariable=self.transition_ms).pack(side='left')
        self._label(fx_tools, 'ms', fg=MUTED).pack(side='left', padx=3)
        self.transition_button = self._button(fx_tools, 'Chuyển cảnh', self.apply_transition, side='left')
        self._button(strip, '+', lambda: self._change_zoom(1.5), side='right')
        self._button(strip, '−', lambda: self._change_zoom(1 / 1.5), side='right', padx=4)
        self._label(strip, 'Thu phóng', fg=MUTED).pack(side='right', padx=3)
        rail = tk.Frame(bottom, bg=PANEL)
        scrollbar = ttk.Scrollbar(bottom, orient='horizontal')
        scrollbar.pack(side='bottom', fill='x', padx=(81, 0))
        rail.pack(fill='both', expand=True)
        gutter = self.gutter = tk.Canvas(rail, bg=TRACK, width=79, height=TRACK_END, highlightthickness=0)
        gutter.pack(side='left', fill='y', padx=(0, 2))
        self.timeline = tk.Canvas(rail, bg=STAGE, height=TRACK_END, highlightthickness=0)
        vertical = ttk.Scrollbar(rail, orient='vertical', command=self._scroll_tracks)
        vertical.pack(side='right', fill='y')
        self.timeline.configure(yscrollcommand=vertical.set)
        self.timeline.bind('<MouseWheel>', lambda e: self._scroll_tracks('scroll', -1 if e.delta > 0 else 1, 'units'))
        self.timeline.pack(side='left', fill='both', expand=True)
        self.timeline.bind('<Configure>', lambda _: self._draw_timeline())
        self.timeline.bind('<ButtonPress-1>', self._press)
        self.timeline.bind('<B1-Motion>', self._motion)
        self.timeline.bind('<ButtonRelease-1>', self._release)
        self.timeline.bind('<Motion>', self._timeline_pointer)
        self.timeline.bind('<Leave>', lambda _: self.timeline.configure(cursor=''))
        self.bind('<Escape>', self._cancel_timeline_drag)
        scrollbar.configure(command=self.timeline.xview)
        self.timeline.configure(xscrollcommand=scrollbar.set)
        footer = tk.Frame(self, bg=BG)
        footer.pack(side='bottom', fill='x', padx=14, pady=5)
        self.timeline_split.pack(fill='both', expand=True, padx=14)
        self._label(footer, bg=BG, fg=MUTED, textvariable=self.notice, anchor='w').pack(side='left', fill='x', expand=True)
        self.saved_label = self._label(footer, bg=BG, fg=ACCENT)
        self.saved_label.pack(side='right', padx=(8, 0))

    def _build_dialogue(self, panel):
        from omnivoice_worker import VOICE_PRESETS

        self.caption_label = self._label(panel, fg=ACCENT, bold=True)
        self.caption_label.pack(anchor='w')
        self.caption_text, self.caption_start, self.caption_end = (tk.StringVar(self) for _ in range(3))
        self.caption_entries = []
        edit = self.caption_edit = tk.Frame(panel, bg=PANEL)
        row = tk.Frame(edit, bg=PANEL)
        for parent, var in ((edit, self.caption_text), (row, self.caption_start), (row, self.caption_end)):
            entry = ttk.Entry(parent, style='VideoEdit.TEntry', textvariable=var, width=9)
            entry.pack(side='left' if parent is row else 'top', fill='x', expand=parent is row, padx=2, pady=2)
            entry.bind('<Return>', lambda _: self.apply_caption())
            self.caption_entries.append(entry)
        self._label(edit, 'Đầu → cuối trên timeline (giây)', fg=MUTED, size=9).pack(anchor='w')
        row.pack(fill='x')
        actions = tk.Frame(edit, bg=PANEL)
        actions.pack(fill='x', pady=2)
        self.caption_apply = self._button(actions, 'Áp dụng câu', self.apply_caption, accent=True, side='left')
        self.caption_delete = self._button(actions, 'Xóa câu', self.delete_caption, side='right')

        mix = self.voice_edit = tk.Frame(panel, bg=PANEL)
        self.voice_fields = self.voice_start, self.voice_gain, self.voice_mute = (
            tk.StringVar(self), tk.StringVar(self), tk.BooleanVar(self))
        self._label(mix, textvariable=self.caption_text, anchor='w').pack(fill='x')
        self._label(mix, 'Bắt đầu (s)       Âm lượng (%)', fg=MUTED, size=9).pack(anchor='w')
        row = tk.Frame(mix, bg=PANEL)
        row.pack(fill='x')
        self.voice_entries = []
        for var in (self.voice_start, self.voice_gain):
            entry = ttk.Entry(row, style='VideoEdit.TEntry', textvariable=var, width=7)
            entry.pack(side='left', padx=(0, 4))
            entry.bind('<Return>', lambda _: self.apply_voice())
            self.voice_entries.append(entry)
        tk.Checkbutton(row, text='Tắt tiếng', variable=self.voice_mute, bg=PANEL, fg=TEXT,
                       selectcolor=STAGE, activebackground=PANEL, activeforeground=ACCENT).pack(side='right')
        actions = tk.Frame(mix, bg=PANEL)
        actions.pack(fill='x', pady=2)
        self.voice_apply = self._button(actions, 'Áp dụng giọng', self.apply_voice, accent=True, side='left')
        self.voice_delete = self._button(actions, 'Xóa giọng', self.delete_voice, side='right')

        self.voice_status = tk.StringVar(self)
        self.voice_label = self._label(panel, textvariable=self.voice_status, fg='#fed67b', size=9, anchor='w')
        self.voice_label.pack(fill='x', pady=(4, 1))
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill='x')
        self.voice_speed = tk.StringVar(self, '1.00')
        self._label(row, '×', fg=MUTED).pack(side='right')
        ttk.Spinbox(row, from_=0.7, to=5, increment=.05, width=5, textvariable=self.voice_speed).pack(side='right')
        self.voice_preset = ttk.Combobox(row, state='readonly', width=14,
                                         values=tuple(name for name, _ in VOICE_PRESETS.values()))
        self.voice_preset.current(0)
        self.voice_preset.pack(side='left', fill='x', expand=True, padx=(0, 4))
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill='x', pady=4)
        self.voice_generate = self._button(row, 'Tạo giọng', self.generate_voice, side='left')
        self.voice_all = self._button(row, 'Tất cả câu', lambda: self.generate_voice(True), side='right')

    @staticmethod
    def _label(parent, text='', *, bg=PANEL, fg=TEXT, size=10, bold=False, **options):
        return tk.Label(parent, text=text, bg=bg, fg=fg,
                        font=('TkDefaultFont', size, 'bold' if bold else 'normal'), **options)

    @staticmethod
    def _button(parent, text, command, *, accent=False, **pack):
        button = ttk.Button(parent, text=text, command=command,
                            style='VideoEdit.Save.TButton' if accent else 'VideoEdit.TButton')
        button.pack(**pack)
        return button

    def _panel(self, parent, width, minimum, title, *, stretch='never'):
        panel = tk.Frame(parent, bg=PANEL, padx=10, pady=8)
        options = {'width': width} if width is not None else {}
        parent.add(panel, minsize=minimum, stretch=stretch, **options)
        self._label(panel, title, fg=ACCENT, bold=True).pack(anchor='w', pady=(0, 8))
        return panel

    def _snapshot(self):
        return (self.project.media, self.project.clips, self.project.effects, self.project.mixer,
                self.project.captions, self.project.voices)

    def _refresh(self, media_id=None, *, keep_trim=False):
        if not keep_trim:
            self._cancel_timeline_drag()
        media = self.project.media
        items = self.media_list.get_children()
        selected = self.media_list.selection()
        if tuple(media) != items:
            self.media_list.delete(*items)
            for mid, video in media.items():
                self.media_list.insert('', 'end', iid=mid, text=video.path.name,
                                       values=(f'{video.duration_ms / 1000:.2f}',))
        media_id = media_id or (selected[0] if selected else None)
        if media_id in media:
            self.media_list.selection_set(media_id)
            self.media_list.see(media_id)
        if self.selected is not None and not any(clip.id == self.selected for clip in self.project.clips):
            self.selected = None
        if self.selected_fx and not self._selected_fx():
            self.selected_fx = None
        if self.selected_caption and not self._selected_caption():
            self.selected_caption = None
        self._inspector()
        self._draw_timeline()
        self.seek(self.position_ms)

    def _selected_caption(self):
        return next((c for c in self.project.captions if c.id == self.selected_caption), None)

    def _select_caption(self, identifier):
        self._cancel_strength_drag()
        self.selected = self.selected_fx = None
        self._voice_selected = False
        self.selected_caption = identifier
        self.position_ms = self._selected_caption().start_ms
        self._refresh()
        self._scroll_tracks('moveto', 1)
        self._reveal_cursor()

    def import_captions(self):
        if not self.saved_translation or not self._resolve_pending():
            return
        self._pause()
        if self.project.captions and not messagebox.askyesno('Nhập lại phụ đề',
                'Thay toàn bộ câu bằng bản dịch đã lưu và bỏ các đoạn giọng liên kết? Có thể hoàn tác.', parent=self):
            return
        try:
            path = self.saved_translation()
            if not path:
                return
            self.project.import_captions(self.source, path)
        except (OSError, ValueError, OverflowError, RuntimeError) as exc:
            self.notice.set(f'Không nhập được phụ đề: {exc}')
            return
        self._select_caption(self.project.captions[0].id)
        self.notice.set(f'Đã chép {len(self.project.captions)} câu từ V1 · Mốc độc lập, không sửa SRT')

    def add_caption(self):
        if not self._resolve_pending():
            return
        start = self.position_ms
        stop = min(self.project.duration_ms, start + 2000)
        for c in self.project.captions:
            if c.start_ms <= start < c.end_ms:
                self._select_caption(c.id)
                self.notice.set('Đặt vạch ở khoảng trống để thêm câu mới.')
                return
            if c.start_ms > start:
                stop = min(stop, c.start_ms)
                break
        if start < stop:
            self._select_caption(self.project.add_caption(start, stop, 'Phụ đề mới'))
            entry = self.caption_entries[0]
            entry.focus_set()
            entry.selection_range(0, 'end')

    def delete_caption(self):
        if self._resolve_pending() and self.selected_caption:
            self.project.remove_caption(self.selected_caption)
            self._refresh()
            self.notice.set('Đã xóa câu · Có thể hoàn tác')

    def apply_caption(self):
        if not (c := self._selected_caption()):
            return False
        self._cancel_timeline_drag()
        try:
            first, last = (round(engine.parse_time(v.get()) * 1000) for v in (self.caption_start, self.caption_end))
            if last > max(self.project.duration_ms, c.end_ms):
                raise ValueError('Mốc cuối vượt thời lượng video.')
            self.project.update_caption(c.id, first, last, self.caption_text.get())
        except (ValueError, OverflowError) as exc:
            self.notice.set(f'Không sửa được câu: {exc}')
            return False
        self._refresh()
        self._show_block_at(first, last)
        self.notice.set('Đã sửa bản sao trên timeline · Không thay đổi SRT')
        return True

    def _selected_voice(self):
        return next((v for v in self.project.voices if v.id == self.selected_caption), None)

    def _voice_state(self):
        return self.project.captions, self.project.voices, self.project.duration_ms

    def generate_voice(self, all_lines=False):
        from omnivoice_worker import VOICE_PRESETS, checked_voice_options
        from video_dub_export import installed_config

        if self._voice_stop is not None or not self._resolve_pending():
            return
        if not (selected := self._selected_caption()):
            return
        self._pause()
        self._cancel_timeline_drag()
        rows = self.project.captions if all_lines else (selected,)
        if all_lines and not messagebox.askyesno('OmniVoice cục bộ',
                f'Tạo giọng cho {len(rows)} câu và thay giọng cũ? Có thể hoàn tác.', parent=self):
            return
        try:
            speed = float(self.voice_speed.get().strip().replace(',', '.'))
            preset = tuple(VOICE_PRESETS)[self.voice_preset.current()]
            checked_voice_options(preset, speed)
            config = replace(installed_config(), voice=preset, speed=speed)
        except ValueError:
            self.notice.set('Nhập tốc độ giọng từ 0,70 đến 5,00×.')
            return
        snapshot = self._voice_state()
        manifest, events = self.manifest, self._voice_events
        self._voice_stop = threading.Event()
        job = engine.Job(stop=self._voice_stop, log=lambda text: events.put(('progress', text)),
                         progress=lambda _, text: events.put(('progress', text)))

        def synthesize():
            try:
                takes = generate_voices(manifest, rows, snapshot[1], snapshot[2], config, job)
                events.put(('done', (snapshot, takes, selected.id)))
            except engine.Cancelled:
                events.put(('cancelled', None))
            except Exception as exc:
                events.put(('error', str(exc)))

        self.voice_cancel.pack(side='left', padx=4)
        self._controls()
        self.notice.set('Đang tạo giọng Việt trên máy…')
        threading.Thread(target=synthesize, daemon=True).start()

    def cancel_voice(self):
        if self._voice_stop is not None:
            self._voice_stop.set()
            self.notice.set('Đang dừng OmniVoice…')

    def _poll_voice(self):
        while self._voice_stop is not None:
            try:
                kind, value = self._voice_events.get_nowait()
            except queue.Empty:
                return
            cancelled = self._voice_stop.is_set()
            if kind == 'progress':
                if not cancelled:
                    self.notice.set(value)
                continue
            self._voice_stop = None
            self.voice_cancel.pack_forget()
            self._controls()
            if kind == 'done':
                snapshot, takes, selected = value
                try:
                    if cancelled:
                        raise ValueError('Đã dừng tạo giọng.')
                    if snapshot != self._voice_state() or self._pending() or self._block_drag or self._trim_drag:
                        raise ValueError('Bản dựng đã đổi. Hãy hoàn tất chỉnh sửa rồi tạo lại giọng.')
                    self.project.set_voices(takes)
                except ValueError as exc:
                    self.notice.set(str(exc))
                    try:
                        discard_takes(takes)
                    except OSError:
                        self.notice.set(f'{exc} Không dọn được WAV mới.')
                    return
                self._voice_selected = self.selected_caption == selected
                if self._voice_selected:
                    self.position_ms = self._selected_voice().start_ms
                self._refresh()
                if self._voice_selected:
                    self._scroll_tracks('moveto', 1)
                    self._reveal_cursor()
                self.notice.set(f'Đã tạo {len(takes)} đoạn giọng · Kéo để dời, bấm Phát để nghe')
            elif kind == 'cancelled' or cancelled:
                self.notice.set('Đã dừng tạo giọng.')
            else:
                self.notice.set(f'Không tạo được giọng: {value}')

    def apply_voice(self):
        if not (voice := self._selected_voice()):
            return False
        try:
            start = round(engine.parse_time(self.voice_start.get()) * 1000)
            gain = self.voice_gain.get().strip()
            if not gain.isdecimal():
                raise ValueError('Nhập âm lượng giọng từ 0 đến 200%.')
            self.project.update_voice(voice.id, start, int(gain), self.voice_mute.get())
        except (ValueError, OverflowError) as exc:
            self.notice.set(f'Không sửa được giọng: {exc}')
            return False
        self.position_ms = start
        self._refresh()
        self._reveal_cursor()
        self.notice.set('Đã đặt mốc và âm lượng giọng · Không dời phụ đề')
        return True

    def delete_voice(self):
        if self._resolve_pending() and (voice := self._selected_voice()):
            self.project.remove_voice(voice.id)
            self._refresh()
            self.notice.set('Đã bỏ đoạn giọng · Giữ phụ đề và WAV để hoàn tác')

    def _selected_fx(self):
        return next((b for b in self.project.effects if b.id == self.selected_fx), None)

    def _add_fx_from_menu(self):
        for key, (label, _) in EFFECTS.items():
            if key != 'none' and label == self.fx_preset.get():
                self.add_timed_effect(key)
                break

    def add_timed_effect(self, effect):
        start = self.position_ms
        self._cancel_timeline_drag()
        if not self._resolve_pending():
            return
        total = self.project.duration_ms
        if start >= total:
            self.notice.set('Đặt vạch phát bên trong video để thêm hiệu ứng.')
            return
        for block in self.project.effects:
            if block.start_ms <= start < block.end_ms:
                self.notice.set('Vị trí này đã có FX. Chọn một khoảng trống trên làn FX.')
                return
        end = min(total, start + 3000,
                  min((b.start_ms for b in self.project.effects if b.start_ms > start), default=total))
        self._cancel_strength_drag()
        try:
            self.selected_fx = self.project.add_effect(start, end, effect)
        except ValueError as exc:
            self.notice.set(str(exc))
            return
        self.selected = None
        self.inspector_tabs.select(2)
        self._refresh()
        self._show_block_at(start, end)
        self.notice.set('Đã thêm hiệu ứng vào làn FX · Kéo thân để dời, kéo mép để đổi độ dài')

    def _apply_fx_times(self):
        self._commit_fx_times()
        return 'break'

    def _commit_fx_times(self):
        self._cancel_timeline_drag()
        self._cancel_strength_drag()
        if block := self._selected_fx():
            try:
                first, last = (round(float(v.get().strip().replace(',', '.')) * 1000)
                               for v in (self.fx_start, self.fx_end))
                if last > max(self.project.duration_ms, block.end_ms):
                    raise ValueError('Mốc cuối FX vượt phần video có thể chỉnh.')
                self.project.update_effect(block.id, first, last, block.effect, block.strength)
            except (ValueError, OverflowError) as exc:
                self.notice.set(f'Không đặt được mốc FX: {exc}')
                return False
            self._refresh()
            self._show_block_at(first, last)
        return True

    def _delete_fx(self):
        if not self._resolve_pending():
            return
        self._cancel_timeline_drag()
        self._cancel_strength_drag()
        if block := self._selected_fx():
            self.project.remove_effect(block.id)
            self._refresh()
            self.notice.set('Đã xóa khối FX · Có thể hoàn tác')

    def _show_block_at(self, first, last):
        if first < self.project.duration_ms:
            if not first <= self.position_ms < min(last, self.project.duration_ms):
                self.seek(first)
            else:
                self._request_preview()
            self._reveal_cursor()
        else:
            self._request_preview()

    def set_effect(self, effect):
        if block := self._selected_fx():
            if not self._resolve_pending():
                return
            block = self._selected_fx()
            if effect != 'none':
                self._cancel_strength_drag()
                self.project.update_effect(block.id, block.start_ms, block.end_ms, effect, block.strength)
                self._refresh()
                self._show_block_at(block.start_ms, block.end_ms)
            return
        if self.selected is not None and self._resolve_trim():
            self._cancel_strength_drag()
            start, clip = self._selected()
            self.project.set_effect(clip.id, effect, clip.effect_strength if effect == clip.effect else 100)
            self._refresh()
            self._show_effect_at(start, clip)

    def _show_effect_at(self, start, clip):
        if start <= self.position_ms < start + clip.duration_ms:
            self._request_preview()
        else:
            self.seek(start)
            self._reveal_cursor()

    def _strength_target(self):
        if block := self._selected_fx():
            return block.id, block.effect, block.strength
        if selected := self._selected():
            clip = selected[1]
            return clip.id, clip.effect, clip.effect_strength
        return None

    def _begin_strength(self, _event):
        self._effect_drag_cancelled = False
        target = self._strength_target()
        if target and target[1] != 'none':
            self._pause()
            self._effect_drag = target[0]

    def _guard_strength_motion(self, _event):
        if self._effect_drag_cancelled:
            return 'break'

    def _end_strength(self, _event):
        dragging, self._effect_drag = self._effect_drag, None
        self._effect_drag_cancelled = False
        if dragging is not None and (target := self._strength_target()) and dragging == target[0]:
            self._set_strength(self._effect_level.get())

    def _cancel_strength_drag(self):
        if self._effect_drag is not None:
            self._effect_drag = None
            self._effect_drag_cancelled = True
            self._sync_strength(self._strength_target())
            self._request_preview()

    def _slide_strength(self, *_):
        if self._syncing_strength:
            return
        strength = self._effect_level.get()
        self.effect_strength_text.set(str(strength))
        if self._effect_drag is None:
            self._set_strength(strength)
        elif block := self._selected_fx():
            self._show_block_at(block.start_ms, block.end_ms)
        elif selected := self._selected():
            self._show_effect_at(*selected)

    def _apply_strength(self, _event=None):
        if (target := self._strength_target()) and target[1] != 'none':
            try:
                value = self.effect_strength_text.get().strip()
                if not value.isascii() or not value.isdecimal() or not 0 <= int(value) <= 100:
                    raise ValueError
                self._set_strength(int(value))
            except ValueError:
                self.effect_strength_text.set(str(target[2]))
                self.notice.set('Cường độ phải là số nguyên từ 0 đến 100.')
        return 'break'

    def _sync_strength(self, target):
        self._syncing_strength = True
        try:
            self._effect_level.set(target[2] if target else 100)
            self.effect_strength_text.set(str(target[2]) if target and target[1] != 'none' else '')
        finally:
            self._syncing_strength = False

    def _set_strength(self, strength):
        if block := self._selected_fx():
            self.project.update_effect(block.id, block.start_ms, block.end_ms, block.effect, strength)
            self._show_block_at(block.start_ms, block.end_ms)
        elif (selected := self._selected()) and selected[1].effect != 'none':
            start, clip = selected
            self.project.set_effect(clip.id, clip.effect, strength)
            self._show_effect_at(start, clip)
        else:
            return
        self._sync_strength(self._strength_target())
        self._pause()
        self._draw_timeline()
        self._controls()

    def _inspector(self):
        if self.selected or self.selected_fx:
            self.selected_caption = None
        caption = self._selected_caption()
        voice = self._selected_voice()
        if not voice:
            self._voice_selected = False
        if caption:
            self.inspector_tabs.pack_forget()
            self.caption_panel.pack(fill='both', expand=True)
            self.caption_edit.pack_forget()
            self.voice_edit.pack_forget()
            edit = self.voice_edit if self._voice_selected else self.caption_edit
            edit.pack(fill='x', before=self.voice_label)
            warning = ' · Kiểm tra lời đã cắt' if caption.partial else ''
            title = 'Phụ đề Việt' + warning
            status = 'OmniVoice · Mẫu và tốc độ tạo giọng'
            self.voice_generate.configure(text='Tạo lại giọng' if voice else 'Tạo giọng')
            self.caption_delete.configure(text='Xóa câu + giọng' if voice else 'Xóa câu')
            if voice:
                status = voice.problem(caption, self.project.duration_ms) or 'OmniVoice · Đã có giọng riêng'
                if self._voice_selected:
                    title = f'Giọng Việt · {(voice.end_ms-voice.start_ms)/1000:.3f} s'
                    self._voice_values = (f'{voice.start_ms/1000:.3f}', str(voice.audio.gain), voice.audio.muted)
                    for field, value in zip(self.voice_fields, self._voice_values):
                        field.set(value)
            self.voice_status.set(status)
            self.caption_label.configure(text=title)
            self._caption_values = (f'{caption.start_ms / 1000:.3f}', f'{caption.end_ms / 1000:.3f}', caption.text)
            for field, value in zip((self.caption_start, self.caption_end, self.caption_text), self._caption_values):
                field.set(value)
        else:
            self.caption_panel.pack_forget()
            self.inspector_tabs.pack(fill='both', expand=True)
        selected = self._selected()
        block = self._selected_fx()
        target = self._strength_target()
        scope = 'FX theo mốc' if block else 'Cả clip'
        self.effect_label.configure(text=f'{scope}: {EFFECTS[target[1]][0]}' if target else 'Chọn clip hoặc khối FX')
        for key, button in self.effect_buttons.items():
            button.state(['!disabled'] if target and not (block and key == 'none') else ['disabled'])
            button.configure(style='VideoEdit.Save.TButton' if target and key == target[1]
                             else 'VideoEdit.TButton')
        if not target or target[0] != self._effect_drag:
            self._effect_drag = None
            self._sync_strength(target)
        adjustable = bool(target and target[1] != 'none')
        self.effect_scale.configure(state='normal' if adjustable else 'disabled')
        for control in (self.effect_entry, self.effect_apply):
            control.state(['!disabled'] if adjustable else ['disabled'])
        label = EFFECTS[block.effect][0] if block else 'Chọn khối trên làn FX'
        if block and block.end_ms > self.project.duration_ms:
            label += ' · Vượt cuối video'
        self.fx_label.configure(text=label)
        self._fx_values = ((f'{block.start_ms / 1000:.3f}', f'{block.end_ms / 1000:.3f}')
                           if block else ('', ''))
        self.fx_start.set(self._fx_values[0])
        self.fx_end.set(self._fx_values[1])
        for control in (*self.fx_entries, self.fx_apply, self.fx_delete):
            control.state(['!disabled'] if block else ['disabled'])
        if selected is None:
            self.clip_name.configure(text='Chọn một clip')
            self.clip_bounds.configure(text='')
            self._trim_values = ('', '')
        else:
            start, clip = selected
            self.clip_name.configure(text=self.project.media[clip.media_id].path.name)
            end = start + clip.duration_ms
            self.clip_bounds.configure(text=f'Timeline\n{_clock(start)} → {_clock(end)}')
            self._trim_values = (f'{clip.in_ms / 1000:.3f}', f'{clip.out_ms / 1000:.3f}')
        for var, value in zip(self.transform_vars, (clip.x, clip.y, clip.scale, clip.opacity) if selected else ('',)*4):
            var.set(value)
        first, last = clip.rates if selected else ('', '')
        self.speed_start.set(first)
        self.speed_end.set(last)
        self.speed_duration.set(f'Thời lượng: {clip.duration_ms/1000:.3f} s' if selected else 'Chọn clip')
        self.mix_lane.set(f'Cả làn V{clip.track_index + 1}' if selected else 'Chọn clip trên làn')
        self.transition_kind.current(('none', 'fade', 'wipeleft').index(clip.transition) if selected else 0)
        self.transition_ms.set(clip.overlap_ms or 500 if selected else 500)
        self.clip_gain.set(clip.audio.gain if selected else '')
        self.clip_mute.set(selected is not None and clip.audio.muted)
        self.track_gain.set(self.project.mixer[clip.track_index].gain if selected else '')
        self.track_mute.set(selected is not None and self.project.mixer[clip.track_index].muted)
        self.in_time.set(self._trim_values[0])
        self.out_time.set(self._trim_values[1])
        self._controls()

    def _placements(self):
        return self.project.placements()

    def add_layer(self):
        if not (selection := self.media_list.selection()) or not self._resolve_pending():
            return
        try:
            self.selected = self.project.add_track(selection[0], self.position_ms)
        except ValueError as exc:
            self.notice.set(str(exc))
            return
        self.selected_fx = None
        self._refresh()
        self._scroll_tracks('moveto', 0)
        self.inspector_tabs.select(3)
        self.notice.set('Lớp mới · Kéo để dời, chỉnh vị trí và kích thước bên phải')

    def apply_speed(self):
        if not self._selected():
            return
        try:
            rates = int(self.speed_start.get()), int(self.speed_end.get())
        except ValueError:
            self.notice.set('Nhập tốc độ đầu và cuối bằng số nguyên 25–400%.')
            return
        if not self._resolve_pending():
            return
        start, clip = self._selected()
        try:
            self.project.set_speed(clip.id, *rates)
        except ValueError as exc:
            self.notice.set(str(exc))
            return
        if start <= self.position_ms <= start + clip.duration_ms:
            self.position_ms = start + self._selected()[1].elapsed_at(clip.source_at(self.position_ms - start))
        self._refresh()
        self._reveal_cursor()
        self.notice.set(f'Tốc độ {rates[0]}% → {rates[1]}% · Đã áp dụng cho hình và tiếng')

    def apply_transition(self):
        kind = ('none', 'fade', 'wipeleft')[self.transition_kind.current()]
        try:
            duration = 0 if kind == 'none' else int(self.transition_ms.get())
            if not self._resolve_pending():
                return
            self.project.set_transition(self.selected, kind, duration)
        except ValueError as exc:
            self.notice.set(f'Chuyển cảnh: {exc}')
            return
        self.position_ms = self._selected()[0] + duration // 2
        self._refresh()
        self._reveal_cursor()
        self.notice.set('Đã đặt chuyển cảnh đầu clip' if duration else 'Đã bỏ chuyển cảnh')

    def apply_mix(self):
        if not self._selected():
            return
        try:
            values = (int(self.clip_gain.get()), self.clip_mute.get(), int(self.track_gain.get()), self.track_mute.get())
            if not self._resolve_pending():
                return
            self.project.set_audio(self.selected, *values)
        except ValueError:
            self.notice.set('Nhập âm lượng clip và làn từ 0 đến 200% (số nguyên).')
            return
        self._refresh()
        self.notice.set('Đã áp dụng âm lượng cho bản nghe thử và MP4')

    def apply_transform(self):
        values = tuple(v.get() for v in self.transform_vars)
        if self._selected() and self._resolve_pending():
            try:
                self.project.set_transform(self.selected, *map(int, values))
            except ValueError as exc:
                self.notice.set(f'Nhập số nguyên. {exc}')
                return
            self._refresh()

    def set_key(self, remove=False):
        x, y, _, opacity = (v.get() for v in self.transform_vars)
        if not self._resolve_pending() or not (selected := self._selected()):
            return
        start, clip = selected
        source = clip.key_source(self.position_ms - start)
        try:
            if remove:
                self.project.remove_keyframe(clip.id, source)
            else:
                self.project.set_keyframe(clip.id, source, int(x), int(y), int(opacity))
        except ValueError as exc:
            self.notice.set(str(exc))
            return
        self._refresh()
        self.notice.set('Đã bỏ mốc' if remove else 'Đã đặt mốc X, Y và độ hiện')

    def remove_clip(self):
        if self._selected() and self._resolve_pending():
            try:
                self.project.remove_clip(self.selected)
            except ValueError as exc:
                self.notice.set(str(exc))
                return
            self._refresh()
            self.notice.set('Đã xóa clip khỏi timeline · Ctrl+Z để hoàn tác')

    def _selected(self):
        return next(((start, clip) for start, clip in self._placements() if clip.id == self.selected), None)

    def _trim_pending(self):
        return (self.in_time.get(), self.out_time.get()) != self._trim_values

    def _fx_pending(self):
        return (self.fx_start.get(), self.fx_end.get()) != self._fx_values

    def _caption_pending(self):
        return self.selected_caption is not None and self._caption_values != (
            self.caption_start.get(), self.caption_end.get(), self.caption_text.get())

    def _voice_pending(self):
        return self._voice_selected and self._voice_values != tuple(v.get() for v in self.voice_fields)

    def _pending(self):
        return self._trim_pending() or self._fx_pending() or self._caption_pending() or self._voice_pending()

    def _save_status(self):
        pending = self._pending()
        dirty = pending or self._snapshot() != self.saved_state
        text = 'Câu chưa áp dụng' if self._caption_pending() else 'Mốc chưa áp dụng' if pending else 'Chưa lưu' if dirty else 'Đã lưu' if self._has_saved else 'Chưa có thay đổi'
        self.saved_label.configure(text=text)
        self.save_button.state(['!disabled'] if dirty else ['disabled'])

    def _resolve_pending(self):
        if self._voice_pending():
            answer = messagebox.askyesnocancel('Giọng chưa áp dụng', 'Áp dụng thay đổi giọng trước khi tiếp tục?', parent=self)
            if answer is None:
                return False
            if answer:
                return self.apply_voice()
            self._inspector()
        if self._caption_pending():
            answer = messagebox.askyesnocancel('Phụ đề chưa áp dụng', 'Áp dụng thay đổi câu trước khi tiếp tục?', parent=self)
            if answer is None:
                return False
            if answer:
                return self.apply_caption()
            self._inspector()
        if not self._resolve_trim():
            return False
        if not self._fx_pending():
            return True
        answer = messagebox.askyesnocancel('Mốc FX chưa áp dụng',
                                            'Áp dụng mốc FX trước khi tiếp tục?', parent=self)
        if answer is None:
            return False
        if answer:
            return self._commit_fx_times()
        self._inspector()
        return True

    def _resolve_trim(self):
        if not self._trim_pending():
            return True
        answer = messagebox.askyesnocancel('Mốc cắt chưa áp dụng',
                                            'Áp dụng mốc cắt trước khi tiếp tục?', parent=self)
        if answer is None:
            return False
        if answer:
            return self.trim()
        self._inspector()
        return True

    def _controls(self):
        ids = [clip.id for clip in self.project.clips]
        has_clip = self.selected in ids
        selected = self._selected()
        may_split = False
        if selected:
            start, clip = selected
            may_split = start < self.position_ms < start + clip.duration_ms
        self._save_status()
        for control, enabled in (
            (self.voice_generate, self._voice_stop is None and bool(self.selected_caption)),
            (self.voice_all, self._voice_stop is None and bool(self.selected_caption)),
            (self.caption_import, bool(ids) and self.saved_translation is not None),
            (self.caption_add, self.position_ms < self.project.duration_ms),
            (self.append_button, bool(self.media_list.selection())),
            (self.layer_button, bool(self.media_list.selection())),
            (self.key_button, has_clip and start <= self.position_ms <= start + clip.duration_ms),
            (self.drop_key_button, has_clip and any(clip.in_ms <= k.time <= clip.out_ms and
                                                    clip.elapsed_at(k.time) == self.position_ms - start
                                                    for k in clip.keyframes)),
            (self.transition_button, has_clip and not clip.track_index and ids.index(self.selected) > 0),
            (self.apply_mix_button, has_clip), (self.speed_button, has_clip),
            (self.transform_button, has_clip), (self.remove_button, has_clip),
            (self.add_fx_button, self.position_ms < self.project.duration_ms),
            (self.trim_button, has_clip), (self.in_entry, has_clip), (self.out_entry, has_clip),
            (self.left_button, has_clip and not clip.track_index and ids.index(self.selected) > 0),
            (self.right_button, has_clip and ids.index(self.selected) < sum(not c.track_index for c in self.project.clips) - 1),
            (self.split_button, may_split), (self.play_button, bool(ids)),
            (self.export_button, bool(ids) or self._export_stop is not None),
        ):
            control.state(['!disabled'] if enabled else ['disabled'])

    def _choose_media(self):
        self._pause()
        paths = filedialog.askopenfilenames(parent=self, title='Nhập video cục bộ', filetypes=[
            ('Video và ảnh', '*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.ts *.png *.jpg *.jpeg'), ('Tất cả tệp', '*')])
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths, *, seed=False):
        if self._importing or not self._resolve_pending():
            return
        self._pause()
        self._importing = True
        self._seed_import = seed
        self.import_button.state(['disabled'])
        self.notice.set('Đang đọc thông tin video…')
        threading.Thread(target=_probe, args=(tuple(paths), self._imports, self._import_stop),
                         daemon=True).start()

    def _poll_import(self):
        try:
            media, failures = self._imports.get_nowait()
        except queue.Empty:
            return
        self._importing = False
        self.import_button.state(['!disabled'])
        selected = None
        for video in media:
            selected = self.project.add_video(video)
        if selected and self._seed_import:
            self.selected = self.project.append(selected)
        fields = (self.in_time.get(), self.out_time.get()) if self._trim_pending() else None
        fx_fields = (self.fx_start.get(), self.fx_end.get()) if self._fx_pending() else None
        caption_fields = (self.caption_start, self.caption_end, self.caption_text)
        draft = [v.get() for v in caption_fields] if self._caption_pending() else None
        voice_draft = [v.get() for v in self.voice_fields] if self._voice_pending() else None
        self._refresh(selected, keep_trim=not self._seed_import)
        if voice_draft:
            for var, value in zip(self.voice_fields, voice_draft):
                var.set(value)
        if draft:
            for var, value in zip(caption_fields, draft):
                var.set(value)
        if fx_fields:
            self.fx_start.set(fx_fields[0]); self.fx_end.set(fx_fields[1])
        if fields:
            self.in_time.set(fields[0]); self.out_time.set(fields[1])
        self.notice.set('Không nhập được một số tệp' if failures else
                        'Chọn video rồi bấm Đưa xuống timeline, hoặc bấm đúp.')
        if failures:
            messagebox.showerror('Không nhập được video', '\n'.join(failures), parent=self)

    def _append_clicked_media(self, event):
        if item := self.media_list.identify_row(event.y):
            self.media_list.selection_set(item)
            self.append()
        return 'break'

    def append(self):
        if not (selection := self.media_list.selection()) or not self._resolve_pending():
            return
        self.selected_fx = None
        self.selected = self.project.append(selection[0])
        self.position_ms = self._selected()[0]
        self._refresh()
        self._reveal_cursor()

    def split(self):
        if self._resolve_trim() and (selected := self._selected()):
            start, clip = selected
            source_ms = clip.source_at(self.position_ms - start)
            if clip.in_ms < source_ms < clip.out_ms:
                try:
                    self.selected = self.project.split(clip.id, source_ms)
                except ValueError as exc:
                    self.notice.set(str(exc))
                    return
                self._refresh()

    def trim(self):
        if selected := self._selected():
            start, clip = selected
            try:
                first, last = (round(float(v.get().strip().replace(',', '.')) * 1000)
                               for v in (self.in_time, self.out_time))
            except (ValueError, OverflowError):
                messagebox.showerror('Cắt clip', 'Nhập số giây hợp lệ, ví dụ 1,250.', parent=self)
                return False
            try:
                self.project.trim(clip.id, first, last)
            except ValueError as exc:
                messagebox.showerror('Cắt clip', str(exc), parent=self)
                return False
            start, clip = self._selected()
            self.position_ms = max(start, min(start + clip.duration_ms - 1, self.position_ms))
            self._refresh()
            return True
        return False

    def move(self, offset):
        ids = [clip.id for clip in self.project.clips]
        if self.selected in ids and self._resolve_trim():
            self._move_to(self.selected, ids.index(self.selected) + offset)

    def _move_to(self, identifier, index):
        if 0 <= index < len(self.project.clips):
            try:
                self.project.move(identifier, index)
            except ValueError as exc:
                self.notice.set(str(exc))
                return False
            self.selected = identifier
            self.position_ms = self._selected()[0]
            self._refresh()
            self._reveal_cursor()
            return True

    def undo(self):
        self._cancel_timeline_drag()
        self._cancel_strength_drag()
        if self._resolve_pending() and self.project.undo():
            self._refresh()

    def save(self):
        if self._voice_pending() and not self.apply_voice():
            return False
        if self._caption_pending() and not self.apply_caption():
            return False
        if self._trim_pending() and not self.trim():
            return False
        if self._fx_pending() and not self._commit_fx_times():
            return False
        try:
            self.project.save()
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror('Lưu timeline', str(exc), parent=self)
            return False
        self.saved_state = self._snapshot()
        self._has_saved = True
        self._controls()
        self.notice.set('Đã lưu timeline · Giữ các tệp nguồn ở vị trí hiện tại')
        return True

    def choose_export(self):
        if self._export_stop is not None:
            self._export_stop.set()
            self.notice.set('Đang dừng xuất MP4…')
            return
        if not self.project.clips or not self._resolve_pending():
            return
        self._pause()
        path = filedialog.asksaveasfilename(parent=self, title='Xuất timeline thành MP4',
                                           defaultextension='.mp4', initialfile='BaoNghia-EditVideo.mp4',
                                           filetypes=[('Video MP4', '*.mp4')], confirmoverwrite=False)
        if not path:
            return
        self.start_export(Path(path))

    def start_export(self, path):
        from video_edit_export import export_timeline

        if self._export_stop is not None or not self.project.clips:
            return
        media, clips, effects, mixer, captions, voices = self._snapshot()
        events = self._export_events
        self._export_stop = threading.Event()
        job = engine.Job(log=lambda _: None, progress=lambda p, text: events.put(('progress', (p, text))),
                         stop=self._export_stop)

        def render():
            try:
                output = export_timeline(media, clips, path, job, effects=effects, mixer=mixer,
                                         captions=captions, voices=voices)
                events.put(('done', output))
            except engine.Cancelled:
                events.put(('cancelled', None))
            except Exception as exc:
                events.put(('error', str(exc)))

        self.export_button.configure(text='Dừng xuất')
        self.notice.set('Đang xuất phiên bản hiện tại của timeline…')
        threading.Thread(target=render, daemon=True).start()

    def _poll_export(self):
        while True:
            try:
                kind, value = self._export_events.get_nowait()
            except queue.Empty:
                return
            if kind == 'progress':
                percent, text = value
                if not self._export_stop.is_set():
                    self.notice.set(f'{percent:.0f}% · {text}')
                continue
            self._export_stop = None
            self.export_button.configure(text='Xuất MP4')
            self._controls()
            if kind == 'done':
                self.notice.set(f'Đã xuất MP4: {value.name}')
            elif kind == 'cancelled':
                self.notice.set('Đã dừng xuất MP4')
            else:
                self.notice.set('Không xuất được MP4')
                messagebox.showerror('Xuất timeline', value, parent=self)

    def _save_key(self, _event):
        if self._pending() or self._snapshot() != self.saved_state:
            self.save()
        return 'break'

    def _undo_key(self, event):
        if event.widget not in (self.in_entry, self.out_entry, self.effect_entry, *self.caption_entries, *self.voice_entries):
            self.undo()
            return 'break'

    def close(self):
        if self._voice_stop is not None:
            self.notice.set('Hãy đợi tạo giọng xong hoặc bấm Dừng giọng trước khi đóng.')
            return False
        if self._export_stop is not None:
            self.notice.set('Hãy đợi xuất xong hoặc bấm Dừng xuất trước khi đóng.')
            return False
        self._pause()
        if self._pending() or self._snapshot() != self.saved_state:
            answer = messagebox.askyesnocancel('Đóng bàn dựng', 'Lưu thay đổi timeline trước khi đóng?', parent=self)
            if answer is None or (answer and not self.save()):
                return False
        self.destroy()
        return True

    def destroy(self):
        for timer in (self._poll_id, self._resize_id):
            if timer is not None:
                self.after_cancel(timer)
        self._import_stop.set()
        self.cancel_voice()
        if self._export_stop is not None:
            self._export_stop.set()
        self.audio.stop()
        self._requests.put(None)
        # Let normal in-flight reads release their file handles, without hanging
        # the UI indefinitely on a slow or unavailable volume.
        self._decoder.join(timeout=.25)
        super().destroy()

    def _change_zoom(self, ratio):
        self._zoom = min(32., max(1., self._zoom * ratio))
        self._draw_timeline()
        self._reveal_cursor()

    def _scroll_tracks(self, *args):
        self.timeline.yview(*args)
        self.gutter.yview_moveto(self.timeline.yview()[0])

    def _lane_at(self, event):
        offset = self.timeline.canvasy(event.y) - CLIP_TOP
        row, inside = divmod(offset, 60)
        if 0 <= row <= self._top_lane and inside <= CLIP_BOTTOM - CLIP_TOP:
            return self._top_lane - int(row)
        return None

    def _draw_timeline(self):
        canvas = self.timeline
        canvas.delete('all')
        video_end = self.project.duration_ms
        total = max(video_end, max((block.end_ms for block in self.project.effects), default=0),
                    self.project.captions[-1].end_ms if self.project.captions else 0,
                    self.project.voices[-1].end_ms if self.project.voices else 0)
        viewport = max(1, canvas.winfo_width())
        width = viewport * self._zoom
        self._px_per_ms = max(1, width - 24) / max(total, 1000)
        self._top_lane = max((c.track_index for c in self.project.clips), default=0)
        self._rows = 60 * self._top_lane
        extra_lanes = int(bool(self.project.captions)) + int(bool(self.project.voices))
        self._track_end = end_y = TRACK_END + self._rows + 38 * extra_lanes
        canvas.configure(scrollregion=(0, 0, width, end_y))
        gutter = self.gutter
        gutter.delete('all')
        gutter.configure(scrollregion=(0, 0, 79, end_y))
        gutter.yview_moveto(canvas.yview()[0])
        for lane in range(self._top_lane + 1):
            y = self._rows - lane * 60
            canvas.create_rectangle(0, 32 + y, width, 91 + y, fill=TRACK, width=0)
            level = self.project.mixer[lane]
            gutter.create_text(9, 73 + y, text='Tắt tiếng' if level.muted else f'{level.gain}%',
                               fill='#ffd784' if level.muted else MUTED, anchor='w', font=('TkDefaultFont', 8))
            gutter.create_text(9, 53 + y, anchor='w', text=f'V{lane + 1}  ' + ('LỚP' if lane else 'VIDEO'),
                               fill=ACCENT if lane else TEXT, font=('TkDefaultFont', 9, 'bold'))
        gutter.create_text(10, 111 + self._rows, anchor='w', text='FX', fill='#d9c5ff')
        canvas.create_rectangle(0, 94 + self._rows, width, end_y, fill='#282147', width=0)
        if total > video_end:
            canvas.create_rectangle(self._x(video_end), 33, width, end_y, fill='#201d32', width=0)
        if total:
            step = next((v for v in (100, 250, 500, 1000, 2000, 5000, 10000, 30000, 60000, 300000)
                         if v * self._px_per_ms >= 82), max(300000, round(100 / self._px_per_ms / 60000) * 60000))
            for ms in range(0, total + 1, step):
                x = self._x(ms)
                canvas.create_text(x + 3, 12, text=_clock(ms)[:-1], fill=MUTED, anchor='w', font=('TkDefaultFont', 8))
                canvas.create_line(x, 23, x, 30, fill=LINE)
            media = self.project.media
            for index, (start, clip) in enumerate(self._placements(), 1):
                left, right = self._x(start), self._x(start + clip.duration_ms)
                y = self._rows - clip.track_index * 60
                on = clip.id == self.selected
                effect_label, swatch = EFFECTS[clip.effect]
                canvas.create_rectangle(left, CLIP_TOP + y, max(right - 1, left + 1), CLIP_BOTTOM + y,
                                        tags=(f'V{clip.track_index + 1}', clip.id),
                                        fill='#344c7e' if on else '#263657', outline=ACCENT if on else LINE)
                canvas.create_line(left + 1, 41 + y, max(right - 2, left + 1), 41 + y,
                                   fill=swatch if clip.effect != 'none' else ACCENT if on else '#6987c6', width=3)
                if clip.overlap_ms:
                    canvas.create_rectangle(left, 43 + y, self._x(start + clip.overlap_ms), 54 + y,
                                            fill='#9962db', outline='', tags='transition')
                if right - left >= 3 * TRIM_GRIP:
                    for x in (left + 3, right - 4):
                        canvas.create_line(x, 56 + y, x, 72 + y, fill=ACCENT if on else MUTED, width=2)
                for key in clip.keyframes:
                    if clip.in_ms <= key.time <= clip.out_ms:
                        x, cy = self._x(start + clip.elapsed_at(key.time)), y + 48
                        canvas.create_polygon(x-5, cy, x, cy-5, x+5, cy, x, cy+5,
                                              fill='#ffd784', tags='keyframe')
                if right - left > 35:
                    title = f'{index:02d}   {media[clip.media_id].path.stem}'
                    chars = max(1, int((right - left - 16) / 8))
                    canvas.create_text(left + 8, 61 + y, text=title if len(title) <= chars else title[:chars - 1] + '…',
                                       fill=TEXT, anchor='w', font=('TkDefaultFont', 9, 'bold'))
                if right - left > 72:
                    detail = f'{clip.duration_ms / 1000:.2f} s'
                    if clip.speed and right - left > 145:
                        a, b = clip.rates
                        detail += f' · {a}%' if a == b else f' · {a}→{b}%'
                    if clip.effect != 'none' and right - left > 148:
                        detail += f'  ·  {effect_label}'
                    if right - left > 210 and media[clip.media_id].has_audio:
                        detail += '  ·  ' + ('Tắt tiếng' if clip.audio.muted else f'{clip.audio.gain}%')
                    canvas.create_text(left + 8, 78 + y, text=detail,
                                       fill='#d0dafa', anchor='w', font=('TkDefaultFont', 8))
        else:
            canvas.create_text(18, 62, text='Chọn video trong kho để đưa xuống timeline.', fill=MUTED, anchor='w')
        for block in self.project.effects:
            drag = self._block_drag
            draft = drag and drag.block.id == block.id
            first, last = (drag.start_ms, drag.end_ms) if draft else (block.start_ms, block.end_ms)
            left, right = self._x(first), self._x(last)
            on = block.id == self.selected_fx
            name, swatch = EFFECTS[block.effect]
            canvas.create_rectangle(left, (FX_TOP + self._rows), max(left + 1, right - 1), (FX_BOTTOM + self._rows),
                                    fill='#593c82' if on else '#3e305f',
                                    outline=ACCENT if on else swatch, dash=(4, 2) if draft else ())
            if right - left >= 3 * TRIM_GRIP:
                for x in (left + 3, right - 4):
                    canvas.create_line(x, (FX_TOP + self._rows) + 7, x, (FX_BOTTOM + self._rows) - 7, fill=MUTED, width=2)
            chars = int((right - left - 19) / 8)
            if chars >= 2:
                title = f'{name} · {block.strength}%'
                canvas.create_text(left + 9, ((FX_TOP + self._rows) + (FX_BOTTOM + self._rows)) // 2, anchor='w', fill=TEXT,
                                   text=title if len(title) <= chars else title[:chars - 1] + '…',
                                   font=('TkDefaultFont', 9, 'bold'))
        if self.project.captions:
            self._draw_dialogue_lane(self.project.captions, voice=False)
        if self.project.voices:
            self._draw_dialogue_lane(self.project.voices, voice=True)
        self._draw_cursor()
        self._draw_trim_guide()

    def _draw_dialogue_lane(self, rows, *, voice):
        top, bottom = (VOICE_TOP, VOICE_BOTTOM) if voice else (CAPTION_TOP, CAPTION_BOTTOM)
        top, bottom = top + self._rows, bottom + self._rows
        center = (top + bottom) // 2
        color = '#83d9a4' if voice else '#fed67b'
        self.gutter.create_text(9, center, text='Giọng Việt' if voice else 'Phụ đề', anchor='w', fill=color)
        captions = {c.id: c for c in self.project.captions} if voice else {}
        length = self.project.duration_ms
        for c in rows:
            drag = self._block_drag
            draft = drag and drag.block == c
            first, last = (drag.start_ms, drag.end_ms) if draft else (c.start_ms, c.end_ms)
            left, right = self._x(first), self._x(last)
            active = c.id == self.selected_caption and voice == self._voice_selected
            if voice:
                issue = c.problem(captions.get(c.id), length)
                level = 'Tắt' if not c.audio.factor else f'{c.audio.gain}%'
                label = ('! ' if issue else '') + f'{level} · {c.text}'
                fill = '#743847' if issue else '#267160' if active else '#184441'
            else:
                label = ('! ' if c.partial else '') + c.text
                fill = '#795128' if active else '#523f35'
            self.timeline.create_rectangle(left, top, max(left + 1, right - 1), bottom,
                                           tags='voice' if voice else 'caption', fill=fill,
                                           outline=ACCENT if active else color, dash=(4, 2) if draft else ())
            count = int((right - left - 18) / 9)
            if count > 1:
                self.timeline.create_text(left + 8, center, text=label if len(label) <= count else label[:count-1] + '…',
                                          anchor='w', fill=TEXT, font=('TkDefaultFont', 9, 'bold'))

    def _x(self, ms):
        return 12 + self._px_per_ms * ms

    def _draw_cursor(self):
        canvas = self.timeline
        canvas.delete('playhead')
        x = self._x(self.position_ms)
        canvas.create_line(x, 22, x, self._track_end, fill=ACCENT, width=2, tags='playhead')
        canvas.create_polygon(x - 5, 22, x + 5, 22, x, 30, fill=ACCENT, tags='playhead')

    def _reveal_cursor(self):
        width = self.timeline.winfo_width()
        x = self._x(self.position_ms)
        left = self.timeline.canvasx(0)
        if not left + 8 <= x <= left + width - 8:
            self.timeline.xview_moveto(max(0, x - width / 2) / max(1, width * self._zoom))

    def _time_at(self, event):
        return round((self.timeline.canvasx(event.x) - 12) / self._px_per_ms)

    def _clip_at(self, ms):
        for start, clip in self._placements():
            if start <= ms < start + clip.duration_ms:
                return start, clip
        return None

    def _trim_edge(self, event, match):
        start, clip = match
        left, right = self._x(start), self._x(start + clip.duration_ms)
        if right - left < 3 * TRIM_GRIP:
            return None
        x = self.timeline.canvasx(event.x)
        if left <= x < left + TRIM_GRIP:
            return True
        if right - TRIM_GRIP <= x <= right:
            return False
        return None

    def _clip_under_pointer(self, event):
        if (lane := self._lane_at(event)) is not None:
            x = self.timeline.canvasx(event.x)
            return next(((start, clip) for start, clip in reversed(list(self._placements()))
                         if clip.track_index == lane and self._x(start) <= x < self._x(start + clip.duration_ms)), None)
        return None

    def _fx_under_pointer(self, event):
        return self._block_under_pointer(event, self.project.effects, FX_TOP, FX_BOTTOM)

    def _caption_under_pointer(self, event):
        return self._block_under_pointer(event, self.project.captions, CAPTION_TOP, CAPTION_BOTTOM)

    def _block_under_pointer(self, event, blocks, top, bottom):
        if top <= self.timeline.canvasy(event.y) - self._rows <= bottom:
            x = self.timeline.canvasx(event.x)
            padded = None
            for block in blocks:
                left, right = self._x(block.start_ms), self._x(block.end_ms)
                if left > x:
                    break
                if x < right:
                    return block
                if x < left + 1:
                    padded = block
            return padded
        return None

    def _block_edge(self, block, x):
        if isinstance(block, Voice):
            return 'body'  # A take moves as a whole; never trim speech with the mouse.
        left, right = self._x(block.start_ms), self._x(block.end_ms)
        if right - left >= 3 * TRIM_GRIP:
            if x < left + TRIM_GRIP:
                return 'start'
            if x >= right - TRIM_GRIP:
                return 'end'
        return 'body'

    def _timeline_pointer(self, event):
        match = self._clip_under_pointer(event)
        block = self._fx_under_pointer(event) or self._caption_under_pointer(event)
        on_edge = ((match is not None and self._trim_edge(event, match) is not None) or
                   (block is not None and self._block_edge(block, self.timeline.canvasx(event.x)) != 'body'))
        self.timeline.configure(cursor='sb_h_double_arrow' if on_edge else '')

    def _draw_trim_guide(self):
        canvas = self.timeline
        canvas.delete('trim-guide')
        if drag := self._trim_drag:
            x = self._x(drag.start + drag.clip.elapsed_at(drag.source_edge))
            canvas.create_line(x, 25, x, CLIP_BOTTOM + self._rows - drag.clip.track_index * 60 + 5, width=2, dash=(4, 3), fill=ACCENT, tags='trim-guide')

    def _trim_drag_to(self, event):
        drag = self._trim_drag
        clip = drag.clip
        delta = round((self.timeline.canvasx(event.x) - drag.anchor_x) / drag.px_per_ms)
        if drag.leading:
            return max(0, min(clip.out_ms - 1, clip.source_at(delta)))
        return max(clip.in_ms + 1, min(self.project.media[clip.media_id].duration_ms, clip.source_at(clip.duration_ms + delta)))

    def _cancel_trim_drag(self, _event=None):
        if self._trim_drag is not None:
            self._trim_drag = None
            self._ignore_drag = True
            self._draw_trim_guide()
            self._request_preview()
            self.notice.set('Đã hủy kéo mép clip')
            return 'break'

    def _cancel_timeline_drag(self, event=None):
        if self._drag:
            self._drag = None
            self._ignore_drag = True
        if self._block_drag is None:
            return self._cancel_trim_drag(event)
        self._block_drag = None
        self._ignore_drag = True
        self._draw_timeline()
        self._request_preview()
        self.notice.set('Đã hủy kéo khối')
        return 'break'

    def _drag_block_to(self, event):
        drag = self._block_drag
        block = drag.block
        delta = round((self.timeline.canvasx(event.x) - drag.anchor_x) / drag.px_per_ms)
        first, last = block.start_ms, block.end_ms
        lower, upper = 0, max(last, self.project.duration_ms)
        lane = self.project.captions if isinstance(block, Caption) else self.project.effects
        if isinstance(block, Voice):
            lane = self.project.voices
        for other in lane:
            if other.end_ms <= first:
                lower = other.end_ms
            elif other.start_ms >= last:
                upper = min(upper, other.start_ms)
                break
        if drag.edge == 'start':
            first = min(last - 1, max(lower, first + delta))
        elif drag.edge == 'end':
            last = max(first + 1, min(upper, last + delta))
        else:
            delta = max(lower - first, min(upper - last, delta))
            first, last = first + delta, last + delta
        return first, last

    def _press(self, event):
        self._drag = None
        self._cancel_timeline_drag()
        self._ignore_drag = False
        ms = self._time_at(event)
        if block := (self._fx_under_pointer(event) or self._caption_under_pointer(event)
                     or self._block_under_pointer(event, self.project.voices, VOICE_TOP, VOICE_BOTTOM)):
            if self._pending():
                self._ignore_drag = True
                self._resolve_pending()
                return
            self._cancel_strength_drag()
            self.selected = self.selected_fx = self.selected_caption = None
            self._voice_selected = isinstance(block, Voice)
            if isinstance(block, (Caption, Voice)):
                self.selected_caption = block.id
            else:
                self.selected_fx = block.id
                self.inspector_tabs.select(2)
            self._inspector()
            self.seek(ms)
            self.timeline.focus_set()
            x = self.timeline.canvasx(event.x)
            self._block_drag = _BlockDrag(block, self._block_edge(block, x), x, self._px_per_ms,
                                          block.start_ms, block.end_ms)
            self._draw_timeline()
            return
        if match := self._clip_under_pointer(event):
            edge = self._trim_edge(event, match)
            if self._pending() and (edge is not None or match[1].id != self.selected):
                self._ignore_drag = True
                self._resolve_pending()
                return
            start, clip = match
            if clip.id != self.selected:
                self._cancel_strength_drag()
                if self.selected_fx:
                    self.selected_fx = None
                    self.inspector_tabs.select(0)
                self.selected = clip.id
                self._inspector()
                self._draw_timeline()
            if clip.keyframes and self.timeline.canvasy(event.y) - self._rows + clip.track_index * 60 < 55:
                for key in clip.keyframes:
                    at = start + clip.elapsed_at(key.time)
                    if clip.in_ms <= key.time <= clip.out_ms and abs(self._x(at) - self.timeline.canvasx(event.x)) < 7:
                        self.seek(at)
                        self.inspector_tabs.select(3)
                        return
            edge = self._trim_edge(event, match)
            if edge is not None:
                self._pause()
                self.timeline.focus_set()
                self._trim_drag = _TrimDrag(clip, start, edge, self.timeline.canvasx(event.x), self._px_per_ms,
                                            clip.in_ms if edge else clip.out_ms)
                return
            self.timeline.focus_set()
            self._drag = (clip.id, event.x, start, clip.track_index)
        self.seek(ms)

    def _motion(self, event):
        if self._ignore_drag:
            return
        if block_drag := self._block_drag:
            block_drag.start_ms, block_drag.end_ms = self._drag_block_to(event)
            self._draw_timeline()
            self._request_preview()
            self.notice.set(f'Mốc: {_clock(block_drag.start_ms)} → {_clock(block_drag.end_ms)} · Esc để hủy')
            return
        if drag := self._trim_drag:
            drag.source_edge = self._trim_drag_to(event)
            self._draw_trim_guide()
            self.notice.set(f'Mốc cắt nguồn: {_clock(drag.source_edge)} · Thả để áp dụng, Esc để hủy')
            self._request_preview()
        elif self._drag is None:
            self.seek(self._time_at(event))
        elif abs(event.x - self._drag[1]) >= 9:
            self.notice.set('Thả trên clip đích để đổi vị trí; vạch thời gian chỉ vị trí thả.')
            self.seek(self._time_at(event))

    def _release(self, event):
        if self._ignore_drag:
            self._ignore_drag = False
            return
        if block_drag := self._block_drag:
            caption = isinstance(block_drag.block, Caption)
            voice = isinstance(block_drag.block, Voice)
            top, bottom = (CAPTION_TOP, CAPTION_BOTTOM) if caption else (FX_TOP, FX_BOTTOM)
            if voice:
                top, bottom = VOICE_TOP, VOICE_BOTTOM
            if not (top <= self.timeline.canvasy(event.y) - self._rows <= bottom and 0 <= event.x < self.timeline.winfo_width()):
                self._cancel_timeline_drag()
                self._ignore_drag = False
                return
            first, last = self._drag_block_to(event)
            self._block_drag = None
            block = block_drag.block
            try:
                if voice:
                    self.project.update_voice(block.id, first, block.audio.gain, block.audio.muted)
                elif caption:
                    self.project.update_caption(block.id, first, last, block.text)
                else:
                    self.project.update_effect(block.id, first, last, block.effect, block.strength)
            except ValueError as exc:
                self.notice.set(str(exc))
                self._draw_timeline()
                self._request_preview()
            else:
                self._refresh()
                self._show_block_at(first, last)
                if (first, last) != (block.start_ms, block.end_ms):
                    kind = 'giọng' if voice else 'phụ đề' if caption else 'FX'
                    self.notice.set(f'Đã đổi mốc {kind} · Có thể hoàn tác')
            return
        if drag := self._trim_drag:
            if not (self._lane_at(event) == drag.clip.track_index and 0 <= event.x < self.timeline.winfo_width()):
                self._cancel_trim_drag()
                self._ignore_drag = False
                return
            boundary = self._trim_drag_to(event)
            self._trim_drag = None
            clip = drag.clip
            first, last = (boundary, clip.out_ms) if drag.leading else (clip.in_ms, boundary)
            if (first, last) != (clip.in_ms, clip.out_ms):
                try:
                    self.project.trim(clip.id, first, last)
                except ValueError as exc:
                    self.notice.set(str(exc))
                    self._refresh()
                    return
                start, updated = self._selected()
                self.position_ms = start if drag.leading else start + updated.duration_ms - 1
                self._refresh()
                self._reveal_cursor()
                self.notice.set('Đã cắt clip · Có thể hoàn tác')
            else:
                self._draw_trim_guide()
                self.seek(self._time_at(event))
                self.notice.set('Mốc cắt không đổi')
            return
        dragging, self._drag = self._drag, None
        lane = self._lane_at(event)
        if not dragging or lane is None or not 0 <= event.x < self.timeline.winfo_width():
            return
        identifier, x, start, origin = dragging
        if (lane == origin and abs(event.x - x) < 9) or not self._resolve_trim():
            return
        if not lane and not origin:
            if (hit := self._clip_under_pointer(event)) and hit[1].id != identifier:
                if self._move_to(identifier, self.project.clips.index(hit[1])):
                    self.notice.set('Đã đổi thứ tự clip · Có thể hoàn tác')
            return
        try:
            at = max(0, start + round((event.x - x) / self._px_per_ms)) if lane else None
            self.project.move_clip(identifier, lane, at)
        except ValueError as exc:
            self.notice.set(str(exc))
            return
        self.position_ms = self._selected()[0]
        self._refresh()
        self.notice.set(f'Đã dời clip tới V{lane + 1} · Có thể hoàn tác')

    def seek(self, position_ms):
        self._pause()
        self._set_position(position_ms)

    def _set_position(self, position_ms):
        total = self.project.duration_ms
        self.position_ms = max(0, min(total, position_ms))
        if (selected := self._selected()) and selected[1].keyframes:
            start, clip = selected
            x, y, opacity = clip.pose(clip.key_source(self.position_ms - start))
            for var, value in zip(self.transform_vars, (x, y, clip.scale, opacity)):
                var.set(round(value))
        self.clock.set(f'{_clock(self.position_ms)}  /  {_clock(total)}')
        self._draw_cursor()
        self._controls()
        self._request_preview()

    def toggle_play(self):
        if self.playing:
            self._pause()
        elif self.project.clips:
            self._cancel_timeline_drag()
            if self.position_ms == self.project.duration_ms:
                self._set_position(0)
            self._origin = time.monotonic(), self.position_ms
            self.playing = True
            self.play_button.configure(text='Tạm dừng')
            self._sync_audio(self.position_ms)

    def _pause(self):
        if self.playing:
            self.playing = False
            self.audio.stop()
            self._audio_clip = None
            self.play_button.configure(text='Phát')

    def _toggle_audio(self):
        self._audio_muted = not self._audio_muted
        self.audio_button.configure(text='Bật tiếng' if self._audio_muted else 'Tắt tiếng')
        self._audio_clip = None
        if self._audio_muted:
            self.audio.stop()
        elif self.playing:
            wall, origin = self._origin
            self._sync_audio(origin + round((time.monotonic() - wall) * 1000))

    def _sync_audio(self, position):
        if self._audio_muted or self._audio_clip is _MIX_PLAYING:
            return
        if self.project.voices or needs_mix(self.project.clips, self.project.mixer):
            self._audio_clip = _MIX_PLAYING
            try:
                self.audio.play_mix(self.project.media, self.project.clips, self.project.mixer, position,
                                    self.project.voices, self.project.captions)
            except (OSError, ValueError) as exc:
                self.notice.set(f'Không phát được tiếng: {exc}')
            return
        if not (match := self._clip_at(position)):
            return
        start, clip = match
        if self._audio_clip == clip.id:
            return
        self._audio_clip = clip.id
        media = self.project.media[clip.media_id]
        if media.has_audio is False:
            self.audio.stop()
            return
        offset = clip.source_at(position - start)
        try:
            self.audio.play(media.path, offset, clip.out_ms - offset)
        except (OSError, ValueError) as exc:
            self.notice.set(f'Không phát được tiếng: {exc}')

    def _resized(self, _event):
        if self._resize_id is not None:
            self.after_cancel(self._resize_id)
        self._resize_id = self.after(90, self._request_preview_after_resize)

    def _request_preview_after_resize(self):
        self._resize_id = None
        self._request_preview()

    def _request_preview(self):
        self._token += 1
        self._request = None
        if drag := self._trim_drag:
            clip = drag.clip
            ms = drag.start + (0 if drag.leading else clip.elapsed_at(drag.source_edge) - 1)
            source_ms = drag.source_edge if drag.leading else drag.source_edge - 1
        else:
            last_frame = self.project.duration_ms - 1
            ms = min(self.position_ms, last_frame)
            if (block_drag := self._block_drag) and block_drag.start_ms <= last_frame:
                ms = max(block_drag.start_ms, min(ms, block_drag.end_ms - 1))
        if not self.project.clips:
            self._requests.put(())  # Release open media on the decoder thread, after any in-flight read.
            self.preview_image = None
            self.preview.configure(image='', text='Chưa có clip trên timeline')
            return
        layers = []
        media = self.project.media
        for start, clip in self._placements():
            if drag and clip.track_index == drag.clip.track_index:
                if clip != drag.clip:
                    continue
                position = source_ms
            elif start <= ms < start + clip.duration_ms:
                position = clip.source_at(ms - start)
            else:
                continue
            if self._effect_drag == clip.id:
                clip = replace(clip, effect_strength=self._effect_level.get())
            if clip.keyframes:
                x, y, opacity = clip.pose(position)
                clip = replace(clip, x=x, y=y, opacity=opacity)
            layers.append((clip, media[clip.media_id], position))
        width = max(120, min(960, self.preview.winfo_width() - 4))
        height = max(68, min(650, self.preview.winfo_height() - 4))
        blocks = self.project.effects
        if self._block_drag:
            drag = self._block_drag
            blocks = tuple(replace(block, start_ms=drag.start_ms, end_ms=drag.end_ms)
                           if block.id == drag.block.id else block for block in blocks)
        active = next((block for block in blocks if block.start_ms <= ms < block.end_ms), None)
        timed = None if active is None else (active.effect, self._effect_level.get()
                                              if self._effect_drag == active.id else active.strength)
        if self._block_drag and isinstance(self._block_drag.block, Caption):
            caption = self._block_drag.block.text if self._block_drag.start_ms <= ms < self._block_drag.end_ms else ''
        else:
            caption = next((c.text for c in self.project.captions if c.start_ms <= ms < c.end_ms), '')
        composite = bool(self.project.captions) or any(c.advanced or media[c.media_id].image for c in self.project.clips)
        self._request = (self._token, layers, layers[0][2] if layers else ms, width, height, composite, caption, timed)
        self._send_preview()

    def _send_preview(self):
        if not self._preview_busy and self._request is not None:
            self._preview_busy = True
            self._preview_trim = self._trim_drag or self._block_drag
            self._requests.put(self._request)
            self._request = None

    def _poll_preview(self):
        try:
            token, result = self._results.get_nowait()
        except queue.Empty:
            pass
        else:
            self._preview_busy = False
            # Let an intermediate frame through during the same drag; otherwise
            # rapid motion can invalidate every frame before it reaches Tk.
            drag = self._preview_trim
            self._preview_trim = None
            if token == self._token or (drag is not None and (drag is self._trim_drag or drag is self._block_drag) and not isinstance(result, str)):
                if isinstance(result, str):
                    self.preview_image = None
                    self.preview.configure(image='', text='Không xem được khung hình.\n' + result)
                    self._pause()
                else:
                    self.preview_image = tk.PhotoImage(master=self, data=result, format='PPM')
                    self.preview.configure(image=self.preview_image, text='')
        if self.playing:
            if error := self.audio.poll_error():
                self.notice.set(f'Không phát được tiếng: {error}')
            wall, origin = self._origin
            target = origin + round((time.monotonic() - wall) * 1000)
            if target >= self.project.duration_ms:
                self._pause()
                self._set_position(self.project.duration_ms)
                self._reveal_cursor()
            else:
                self._sync_audio(target)
                if not self._preview_busy and self._request is None and target - self.position_ms >= 33:
                    self._set_position(target)
                    self._reveal_cursor()
        self._send_preview()
        self._poll_id = self.after(20, self._poll_preview)
        self._poll_import()
        if self.winfo_exists():
            self._poll_voice()
            self._poll_export()
