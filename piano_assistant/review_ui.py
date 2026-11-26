"""Small native Windows review window; no server, cloud account or web client."""

from copy import deepcopy
from pathlib import Path
import re
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import uuid

from . import project_store as store
from .analysis import note_name
from .playback import WindowsPlayer, decode_recording
from .protection import protected_ids
from .review_session import ReviewSession
from .piano_roll import PianoRoll, piece_position
from .import_workflow import AUDIO_EXTENSIONS, ImportJob, backend_statuses
from .sample_ingest import SUPPORTED_EXTENSIONS, register_local_sample
from .ui_language import Language, LABELS, SETTINGS, EN, MELODY_INTENT, save_language
from .model import validate_piece
from .account_job import AccountJob
from .analysis_view import analysis_summary
from .report import report_markdown
from .ui_theme import COLORS, DropZone, configure_muse_style as _configure_muse_style


def configure_muse_style(root):
    """Keep the original theme entry point while sharing Muse styling."""
    return _configure_muse_style(root)


def create_root():
    # Keep Tk geometry and Windows physical screenshot coordinates consistent.
    import os
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    try:
        from tkinterdnd2 import TkinterDnD
        # Load TkDND into this existing interpreter so a failed extension load
        # cannot leak a half-created second Tk root in restricted test contexts.
        TkinterDnD._require(root)
        root.sample_drop_available = True
        root.sample_drop_error = ''
    except Exception as exc:
        # Keep project review usable, but state honestly that OS file dropping
        # is unavailable; the explicit file chooser remains as a fallback.
        root.sample_drop_available = False
        root.sample_drop_error = str(exc)
    # Keep a predictable logical scale so the larger controls remain legible.
    root.tk.call('tk', 'scaling', 4/3)
    from tkinter import font
    for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont'):
        font.nametofont(name).configure(family='Segoe UI', size=14)
    font.nametofont('TkHeadingFont').configure(family='Segoe UI Semibold', size=16)
    font.nametofont('TkFixedFont').configure(family='Consolas', size=12)
    configure_muse_style(root)
    return root


def note_edit_dialog(parent, note, translate=lambda value: value):
    """Return exact note fields from a modal editor, or ``None`` on cancel."""
    window = tk.Toplevel(parent)
    window.title(translate('精确编辑音符'))
    window.transient(parent)
    window.resizable(False, False)
    values = {key: tk.StringVar(window, value=str(note[key]))
              for key in ('pitch', 'start', 'end', 'velocity')}
    result = {}
    body = ttk.Frame(window, padding=12)
    body.pack(fill='both', expand=True)
    ttk.Label(body, text=translate('音符 ID：') + note['id']).grid(
        row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
    for row, (field, label) in enumerate((('pitch', 'MIDI 音高'), ('start', '起音 秒'),
                                          ('end', '结束 秒'), ('velocity', '力度')), 1):
        ttk.Label(body, text=translate(label)).grid(row=row, column=0, sticky='e', padx=(0, 8), pady=3)
        ttk.Entry(body, textvariable=values[field], width=18,
                  style='Muse.Metric.TEntry' if field in ('start', 'end') else 'TEntry'
                  ).grid(row=row, column=1, sticky='ew', pady=3)
    ttk.Label(body, text=translate('力度拖动')).grid(row=5, column=0, sticky='e', padx=(0, 8), pady=3)
    ttk.Scale(body, from_=1, to=127, variable=values['velocity'], orient='horizontal').grid(
        row=5, column=1, sticky='ew', pady=3)
    error = tk.StringVar(window)
    ttk.Label(body, textvariable=error, foreground='#b42318', wraplength=300).grid(
        row=6, column=0, columnspan=2, sticky='w', pady=(5, 0))

    def save():
        try:
            changes = dict(pitch=int(values['pitch'].get()), start=float(values['start'].get()),
                           end=float(values['end'].get()), velocity=int(float(values['velocity'].get())))
            if not 0 <= changes['pitch'] <= 127 or not 1 <= changes['velocity'] <= 127:
                raise ValueError(translate('音高须为 0–127，力度须为 1–127。'))
            if changes['start'] < 0 or changes['end'] <= changes['start']:
                raise ValueError(translate('起音须不小于 0，结束时间须晚于起音。'))
            result['changes'] = changes
            window.destroy()
        except ValueError as exc:
            error.set(str(exc))

    controls = ttk.Frame(body)
    controls.grid(row=7, column=0, columnspan=2, sticky='e', pady=(10, 0))
    ttk.Button(controls, text=translate('取消'), command=window.destroy).pack(side='right', padx=(6, 0))
    ttk.Button(controls, text=translate('加入修改草稿'), command=save).pack(side='right')
    window.protocol('WM_DELETE_WINDOW', window.destroy)
    window.bind('<Return>', lambda _event: save())
    window.bind('<Escape>', lambda _event: window.destroy())
    window.grab_set()
    window.update_idletasks()
    window.geometry('+%d+%d' % (parent.winfo_rootx()+80, parent.winfo_rooty()+80))
    window.wait_window()
    return result.get('changes')


class HomeWindow:
    """Cold-start desktop home for opening a project or importing local audio."""
    def __init__(self, root, project_opener, job_factory=ImportJob,
                 language=None, settings_path=SETTINGS):
        self.root = root
        self.project_opener = project_opener
        self.job_factory = job_factory
        self.settings_path = settings_path
        self.i18n = Language(language or 'en')
        self.i18n.bind('home-title', root.title, 'Muse · 开始')
        self.language_choice = tk.StringVar(
            root, value=next(key for key, value in LABELS.items() if value == self.i18n.language))
        self.sample = None
        self.sample_result = None
        self.job = None
        self.closing = False
        self.closed = False
        self.backends = backend_statuses()
        available = [row['name'] for row in self.backends if row['available']]
        self.backend = tk.StringVar(root, value=available[0] if available else '')
        self.project_path = tk.StringVar(root)
        self.sample_status = self.i18n.variable(
            root, '拖入一个 M4A、MP3 或 WAV；素材只在本机登记，不上传。')
        self.import_status = self.i18n.variable(root, '请选择或拖入一段本地钢琴录音。')
        self.installation_status = self.i18n.variable(
            root, '尚未在界面内检查本机安装；启动器已执行离线启动检查。不会在线检查更新。')
        self._build()
        self.i18n.widgets(root)
        self._refresh_backend_status()
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.poll_id = self.root.after(150, self.poll_import)

    def _build(self):
        width = min(1360, self.root.winfo_screenwidth()-24)
        height = min(920, self.root.winfo_screenheight()-48)
        self.root.geometry('%dx%d+12+24' % (width, height))
        self.root.minsize(min(1040, width), min(700, height))
        shell = ttk.Frame(self.root)
        shell.pack(fill='both', expand=True)
        sidebar = ttk.Frame(shell, style='Muse.Sidebar.TFrame', padding=(24, 28))
        sidebar.pack(side='left', fill='y')
        sidebar.configure(width=260)
        sidebar.pack_propagate(False)
        ttk.Label(sidebar, text='Muse', background=COLORS['sidebar'],
                  font=('Segoe UI Semibold', 28)).pack(anchor='w')
        ttk.Label(sidebar, text='PIANO WORKSPACE', background=COLORS['sidebar'],
                  foreground=COLORS['subtle'], font=('Segoe UI Semibold', 11)).pack(
                      anchor='w', pady=(4, 26))
        ttk.Label(sidebar, text='本地创作空间', background=COLORS['sidebar'],
                  foreground=COLORS['muted'], wraplength=196).pack(anchor='w')
        body = ttk.Frame(shell, padding=(36, 28))
        body.pack(side='left', fill='both', expand=True)
        header = ttk.Frame(body)
        header.pack(fill='x')
        heading = ttk.Frame(header)
        heading.pack(side='left', fill='x', expand=True)
        ttk.Label(heading, text='开始使用 Muse',
                  font=('Segoe UI Semibold', 24)).pack(side='left')
        ttk.Label(heading, text='打开项目，或从本地录音开始创作。',
                  style='Muse.Muted.TLabel').pack(anchor='w', pady=(4, 0))
        ttk.Button(header, text='打开项目…', style='Muse.Accent.TButton',
                   command=self.action(self.open_existing)).pack(side='right', padx=(18, 0))

        content = ttk.Frame(body)
        content.pack(fill='both', expand=True, pady=(24, 18))
        content.columnconfigure(0, weight=1, uniform='start-cards')
        content.columnconfigure(1, weight=1, uniform='start-cards')
        content.rowconfigure(0, weight=1)

        sample = ttk.LabelFrame(content, text='导入新素材 · 拖放或选择文件')
        sample.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        self.sample_drop_zone = DropZone(sample, self.sample_status, height=180)
        self.sample_drop_zone.pack(fill='both', expand=True, pady=(4, 14))
        ttk.Button(sample, text='选择录音…', style='Muse.Accent.TButton',
                   command=self.action(self.choose_sample)).pack(anchor='e', pady=(0, 2))
        self._enable_sample_drop()

        options = ttk.LabelFrame(content, text='转录与项目')
        options.grid(row=0, column=1, sticky='nsew', padx=(12, 0))
        installation = ttk.Frame(options)
        installation.pack(fill='x', pady=(0, 14))
        ttk.Button(installation, text='检查本机安装',
                   command=self.action(self.check_installation)).pack(anchor='w')
        ttk.Label(options, textvariable=self.installation_status,
                  wraplength=500, style='Muse.Muted.TLabel').pack(
                      anchor='w', fill='x', pady=(0, 12))
        backend_line = ttk.Frame(options)
        backend_line.pack(fill='x')
        ttk.Label(backend_line, text='转录方式').pack(side='left')
        self.backend_box = ttk.Combobox(
            backend_line, textvariable=self.backend,
            values=[row['name'] for row in self.backends if row['available']],
            state='readonly', width=18)
        self.backend_box.pack(side='right', fill='x', expand=True, padx=(12, 0))
        self.backend_label = ttk.Label(
            options, wraplength=500, style='Muse.Muted.TLabel')
        self.backend_label.pack(anchor='w', fill='x', pady=(8, 14))
        project_line = ttk.Frame(options)
        project_line.pack(fill='x')
        ttk.Label(project_line, text='项目文件').pack(anchor='w')
        ttk.Entry(options, textvariable=self.project_path).pack(fill='x', pady=(6, 8))
        ttk.Button(options, text='选择保存位置…',
                   command=self.action(self.choose_project_path)).pack(anchor='e')

        controls = ttk.Frame(body)
        controls.pack(fill='x')
        self.start_button = ttk.Button(controls, text='开始转录并创建项目',
                                       style='Muse.Accent.TButton',
                                       command=self.action(self.start_import), state='disabled')
        self.start_button.pack(side='left')
        self.cancel_button = ttk.Button(controls, text='取消', command=self.cancel_import, state='disabled')
        self.cancel_button.pack(side='left', padx=(12, 0))
        self.progress = ttk.Progressbar(body, mode='indeterminate')
        self.progress.pack(fill='x', pady=(10, 10))
        ttk.Label(body, textvariable=self.import_status, wraplength=900,
                  style='Muse.Muted.TLabel').pack(anchor='w', pady=(0, 4))
        ttk.Label(body, text='源文件保持只读；失败或取消不会留下可打开的半成品项目。',
                  wraplength=900, style='Muse.Muted.TLabel').pack(anchor='w')

    def action(self, function):
        def guarded():
            try:
                function()
            except Exception as exc:
                self.import_status.set('操作未完成：' + str(exc))
                messagebox.showerror(self.i18n.text('操作未完成'), str(exc), parent=self.root)
        return guarded

    def set_language(self, language):
        self.i18n.set(language)
        self.language_choice.set(next(key for key, value in LABELS.items() if value == language))
        try:
            save_language(language, self.settings_path)
        except OSError:
            self.import_status.set('语言已切换，但无法保存偏好；下次启动可能恢复默认语言。')
        self._refresh_backend_status()

    def _refresh_backend_status(self):
        rows = []
        for row in self.backends:
            state = '可用' if row['available'] else '不可用'
            rows.append(row['name'] + self.i18n.text('：') + self.i18n.text(state) +
                        ' · ' + self.i18n.text(row['detail']))
        self.backend_label.configure(text=self.i18n.text('；').join(rows))

    def _enable_sample_drop(self):
        if not getattr(self.root, 'sample_drop_available', False):
            self.sample_status.set('系统文件拖放不可用；请使用“选择录音…”。素材仍只在本机登记：' +
                                   getattr(self.root, 'sample_drop_error', ''))
            return
        from tkinterdnd2 import COPY, DND_FILES
        self._drop_copy_action = COPY
        self.sample_drop_zone.drop_target_register(DND_FILES)
        self.sample_drop_zone.dnd_bind('<<Drop>>', self._sample_drop)

    def _sample_drop(self, event):
        try:
            self.register_sample_paths(list(self.root.tk.splitlist(event.data)))
        except Exception as exc:
            self.sample_status.set('本地登记失败：' + str(exc))
        return self._drop_copy_action

    def choose_sample(self):
        path = filedialog.askopenfilename(
            title=self.i18n.text('选择要在本机登记的素材'), parent=self.root,
            filetypes=[(self.i18n.text('钢琴素材（M4A、MP3、WAV、MID、MIDI）'),
                        ' '.join('*' + suffix for suffix in SUPPORTED_EXTENSIONS)),
                       (self.i18n.text('所有文件'), '*.*')])
        if path:
            self.register_sample_paths([path])

    def register_sample_paths(self, paths):
        if self.job is not None:
            raise ValueError('正在导入；请等待结束或先取消')
        if len(paths) != 1:
            raise ValueError('每次只拖入一个文件')
        self.sample_status.set('正在本机计算哈希并登记；不会转录或上传…')
        self.root.update_idletasks()
        result = register_local_sample(paths[0])
        self.sample_result = result
        self.sample = Path(result['local_path'])
        if self.sample.suffix.lower() not in AUDIO_EXTENSIONS:
            self.sample_status.set('已在本机登记；MID/MIDI 桌面建档尚未开放，不会假装进行转录。')
            self.import_status.set('请选择 M4A、MP3 或 WAV 录音来创建项目。')
            self.start_button.configure(state='disabled')
            return result
        template = ('已识别重复文件，复用现有本地样本：%s · 未上传'
                    if result['status'] == 'already_registered'
                    else '已在本机登记 %s · 未上传')
        self.sample_status.set(template % self.sample)
        stem = re.sub(r'[^\w.-]+', '-', Path(result['source_name']).stem, flags=re.UNICODE).strip('.-')
        stem = stem or 'piano-project'
        from .windows_data import data_path
        target_root = data_path('work/user-projects')
        base = target_root / ('%s-%s.piano' % (stem, result['sha256'][:8]))
        target, number = base, 2
        while target.exists():
            target = base.with_name(base.stem + '-%d.piano' % number)
            number += 1
        self.project_path.set(str(target))
        if self.backend.get():
            self.start_button.configure(state='normal')
            self.import_status.set('请选择转录方式和保存位置，然后开始。')
        else:
            self.import_status.set('本机没有可用的转录后端。')
        return result

    def choose_project_path(self):
        current = Path(self.project_path.get()) if self.project_path.get() else Path('new-project.piano')
        path = filedialog.asksaveasfilename(
            title=self.i18n.text('选择新项目保存位置'), parent=self.root,
            defaultextension='.piano', initialfile=current.name,
            initialdir=str(current.parent) if current.parent.exists() else None,
            filetypes=[(self.i18n.text('钢琴项目'), '*.piano')])
        if path:
            self.project_path.set(path)

    def open_existing(self):
        path = filedialog.askopenfilename(
            title=self.i18n.text('打开本地钢琴项目'), parent=self.root,
            filetypes=[(self.i18n.text('钢琴项目'), '*.piano')])
        if path:
            store.inspect_project(path)
            self._transition(path)

    def check_installation(self):
        from .desktop_diagnostics import diagnose
        result = diagnose()
        available = [row['id'] for row in result['backends'] if row['available']]
        if result['state'] == 'ready':
            self.installation_status.set(
                '本机安装完整 · 版本 %s · 可用转录：%s。启动与检查均未联网；程序更新只通过手动替换完整发布包。' %
                (result['app_version'], '、'.join(available) or '无'))
        else:
            failed = [row['label'] for row in result['checks']
                      if row['status'] == 'failed' and row['severity'] == 'error']
            self.installation_status.set(
                '需要修复：%s。请关闭程序并双击“诊断钢琴创作助手.vbs”，再运行安装或修复入口。' %
                '、'.join(failed))
        return result

    def start_import(self):
        if self.job is not None:
            raise ValueError('导入任务已经在运行')
        if self.sample is None:
            raise ValueError('请先选择一段本地录音')
        project = self.project_path.get().strip()
        if not project:
            raise ValueError('请选择项目保存位置')
        self.job = self.job_factory(self.sample, self.backend.get(), project)
        try:
            self.job.start()
        except Exception:
            self.job = None
            raise
        self.start_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        self.progress.start(12)
        self.import_status.set('正在后台准备本地转录；界面仍可响应。')

    def cancel_import(self):
        if self.job is not None:
            self.job.cancel()
            self.cancel_button.configure(state='disabled')
            self.import_status.set('已请求取消；正在安全停止后台任务并清理临时文件。')

    def poll_import(self):
        if self.closed:
            return
        self.root.after_cancel(self.poll_id)
        job = self.job
        if job is not None:
            for kind, value in job.drain():
                if kind == 'progress':
                    self.import_status.set(value)
                    continue
                self.job = None
                job.thread.join()
                self.progress.stop()
                self.start_button.configure(state='normal' if self.sample and self.backend.get() else 'disabled')
                self.cancel_button.configure(state='disabled')
                if kind == 'complete':
                    self.import_status.set('项目已创建，正在打开…')
                    if self.closing:
                        self._destroy_root()
                    else:
                        self._transition(value['project'])
                    return
                self.import_status.set(('已取消：' if kind == 'cancelled' else '导入失败：') + value)
                if self.closing:
                    self._destroy_root()
                    return
                break
        self.poll_id = self.root.after(150, self.poll_import)

    def _transition(self, project):
        self.root.after_cancel(self.poll_id)
        self.i18n.bindings.clear()
        for child in self.root.winfo_children():
            child.destroy()
        self.closed = True
        self.project_opener(project)

    def _destroy_root(self):
        if self.closed:
            return
        self.closed = True
        self.root.after_cancel(self.poll_id)
        self.i18n.bindings.clear()
        self.root.destroy()

    def close(self):
        if self.closed:
            return
        if self.job is not None:
            self.closing = True
            self.cancel_import()
            return
        self._destroy_root()


class ReviewWindow:
    def __init__(self, root, project, player_factory=WindowsPlayer, language=None, settings_path=SETTINGS,
                 account_job_factory=AccountJob):
        self.root = root
        self.settings_path = settings_path
        self.i18n = Language(language or 'en')
        self.language_choice = tk.StringVar(root, value=next(k for k, v in LABELS.items() if v == self.i18n.language))
        self.i18n.bind('title', root.title, 'Muse · 录音核对')
        width = min(1500, root.winfo_screenwidth()-60)
        height = min(980, root.winfo_screenheight()-80)
        self.root.geometry('%dx%d+30+30' % (width, height))
        self.root.minsize(min(1240, width), min(820, height))
        self.session = ReviewSession(project)
        self.folder = tempfile.TemporaryDirectory(prefix='piano-review-')
        self.recording_wav = None
        self.player = None
        self.playback_error = ''
        self.playback_kind = 'none'
        self.playback_start = 0.
        self.selected_note_ids = []
        self.selected_interval = None
        self.syncing_selection = False
        self.generation = None
        self.account_job_factory = account_job_factory
        self.account_job = None
        self.grid_job = None
        self.grid_candidates = {}
        self.loaded_grid_values = None
        self.grid_decoded = None
        self.closing = False
        self.closed = False
        self.compare_pair = None
        self.loop_target = None
        self.loop_enabled = tk.BooleanVar(value=False)
        self.intent = tk.StringVar(value='保留可辨认的旋律动机、演奏感和有效原意，判断伴奏是否支持旋律及乐句发展。可保留和声而调整织体、节奏、音区或留白，也可适度改善和声；难度接近原版，不为变化而变化，原版合适时请明确建议保留。')
        self.proxy = tk.StringVar()
        self.generation_status = self.i18n.variable(root, '从当前工作版本生成；请先保存范围和锁。')
        self.account_status = self.i18n.variable(
            root, '尚未检查 ChatGPT 套餐账号；不会自动联网、刷新令牌或调用模型。')
        self.account_models = self.i18n.variable(root, '模型可用性尚未检查。')
        self.feedback_verdict = self.i18n.variable(root, '需要改进')
        self.feedback_comment = tk.StringVar(root)
        self.feedback_status = self.i18n.variable(
            root, '选择一个候选试听后，可保存具体反馈或采用整个候选。')
        self.feedback_regeneration_pending = False
        self.candidate_groups_final = False
        self.grid_status = self.i18n.variable(
            root, '尚未识别。候选只作听辨参考，不会自动修改音符或确认拍号。')
        self.grid_choice = tk.StringVar(root)
        self.grid_bpm = tk.StringVar(root, value='120')
        self.grid_origin = tk.StringVar(root, value='0')
        self.grid_numerator = tk.StringVar(root, value='3')
        self.grid_denominator = tk.StringVar(root, value='4')
        self.grid_pickup = tk.StringVar(root, value='0')
        try:
            self.player = player_factory()
        except Exception as exc:
            self.playback_error = str(exc)
        self.message = self.i18n.variable(root, '已打开项目；请选择片段，先听原录音，再对照钢琴 MIDI。')
        self.overview = self.i18n.variable(root)
        self.version = tk.StringVar()
        self.start = tk.StringVar(value='0')
        self.end = tk.StringVar(value=str(self.session.piece['duration_seconds']))
        self.range_traces = [(variable, variable.trace_add('write',
            lambda *_: self.stop() if self.loop_target else None)) for variable in (self.start, self.end)]
        self.mode = tk.StringVar(value='Strict')
        self.allowed_start = tk.StringVar(value='0')
        self.allowed_end = tk.StringVar(value=self.end.get())
        self.fields = {k: tk.StringVar() for k in ('pitch', 'start', 'end', 'velocity')}
        self.reason = tk.StringVar(value='听辨核对修正')
        self.reviewer = tk.StringVar(value='本机用户')
        self.problem = tk.StringVar()
        self.draft_base = None
        self.draft_piece = None
        self.draft_reasons = {}
        self.draft_status = self.i18n.variable(root, '没有未保存的音符修改。')
        self.location = self.i18n.variable(root, '点击音符或拖框选片段，再描述问题。')
        self.sample_status = self.i18n.variable(
            root, '拖入一个 M4A、MP3、WAV、MID 或 MIDI；仅在本机登记，不转录、不上传。')
        self.default_entries = [(v, v.get()) for v in (self.intent, self.reason, self.reviewer)]
        self._build()
        self.i18n.widgets(self.root)
        self._translate_defaults()
        self.refresh_view()
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.poll_id = self.root.after(150, self.poll)

    def action(self, function):
        def guarded():
            try:
                self.message.set('处理中…')
                self.root.update_idletasks()
                function()
            except Exception as exc:
                self.message.set('操作未完成：' + str(exc))
                messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
        return guarded

    def t(self, text):
        return self.i18n.text(text)

    def display(self, widget, source):
        self.i18n.bind((str(widget), 'text'), lambda text: widget.configure(text=text), source)

    def _translate_defaults(self):
        for variable, source in self.default_entries:
            if variable.get() in (source, EN.get(source)):
                variable.set(self.t(source))

    def set_language(self, language):
        self.i18n.set(language)
        self.language_choice.set(next(k for k, v in LABELS.items() if v == language))
        self.feedback_verdict_box.configure(
            values=[self.t(value) for value in ('喜欢并保留', '需要改进', '不采用')])
        self.climax_panel.set_language()
        self._translate_defaults()
        self._refresh_candidate()
        self._refresh_marks_and_flags()
        locks = protected_ids(self.session.piece)
        for ident in self.notes.get_children():
            self.notes.set(ident, 'locked', self.t('锁') if ident in locks else '')
        self._refresh_analysis_view()
        # Language is a local UI preference, never a project revision.
        try:
            save_language(language, self.settings_path)
        except OSError:
            self.message.set(self.t('语言已切换，但无法保存偏好；下次启动可能恢复默认语言。'))

    def button(self, parent, text, function):
        ttk.Button(parent, text=text, command=self.action(function)).pack(
            side='left', padx=5, pady=4)

    def _build(self):
        shell = ttk.Frame(self.root)
        shell.pack(fill='both', expand=True)
        self.sidebar = ttk.Frame(shell, style='Muse.Sidebar.TFrame', padding=(18, 26))
        self.sidebar.pack(side='left', fill='y')
        self.sidebar.configure(width=280)
        self.sidebar.pack_propagate(False)
        ttk.Label(self.sidebar, text='Muse', background=COLORS['sidebar'],
                  font=('Segoe UI Semibold', 30)).pack(anchor='w')
        ttk.Label(self.sidebar, text='PIANO WORKSPACE', background=COLORS['sidebar'],
                  foreground=COLORS['subtle'], font=('Segoe UI Semibold', 11)).pack(
                      anchor='w', pady=(3, 26))
        self.sidebar_navigation = ttk.Frame(self.sidebar, style='Muse.Sidebar.TFrame')
        self.sidebar_navigation.pack(fill='both', expand=True)
        workspace = ttk.Frame(shell, padding=(20, 14))
        workspace.pack(side='left', fill='both', expand=True)
        body = workspace
        header = ttk.Frame(body)
        header.pack(fill='x')
        ttk.Label(header, text='Muse', font=('Segoe UI Semibold', 28)).pack(side='left')
        ttk.Label(header, text='录音核对与校正', foreground=COLORS['muted'],
                  font=('Segoe UI', 16)).pack(side='left', padx=(12, 0), pady=(6, 0))
        project_summary = ttk.Frame(body)
        project_summary.pack(fill='x', pady=(2, 8))
        ttk.Label(project_summary, text='当前项目',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        ttk.Label(project_summary, textvariable=self.overview, wraplength=1000,
                  style='Muse.Muted.TLabel').pack(side='left', fill='x', expand=True)
        sample = ttk.Frame(body)
        sample.pack(fill='x', pady=(0, 8))
        ttk.Label(sample, text='本地素材 · 拖放或选择文件',
                  style='Muse.Section.TLabel').pack(anchor='w', pady=(0, 6))
        sample_row = ttk.Frame(sample)
        sample_row.pack(fill='x')
        self.sample_drop_zone = DropZone(sample_row, self.sample_status, height=82)
        self.sample_drop_zone.pack(side='left', fill='x', expand=True)
        self.sample_choose_button = ttk.Button(
            sample_row, text='选择文件…', style='Muse.Accent.TButton',
            command=self.action(self.choose_sample))
        self.sample_choose_button.pack(side='left', padx=(12, 0))
        self._enable_sample_drop()

        versions = ttk.Frame(body)
        versions.pack(fill='x', pady=(4, 2))
        ttk.Label(versions, text='项目版本',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        self.version_box = ttk.Combobox(
            versions, textvariable=self.version, state='readonly', width=24)
        self.version_box.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.version_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_version)())
        self.button(versions, '刷新工作版本', self.reload)
        version_actions = ttk.Frame(body)
        version_actions.pack(fill='x', pady=(0, 6))
        self.button(version_actions, '恢复此历史版本', self.restore)
        self.button(version_actions, '导出此版本', self.export)
        self.button(version_actions, '导出 MusicXML', self.export_musicxml)

        playback = ttk.Frame(body)
        playback.pack(fill='x', pady=(0, 2))
        ttk.Label(playback, text='试听选区（秒）',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        for label, var in [('从', self.start), ('到', self.end)]:
            ttk.Label(playback, text=label).pack(side='left')
            ttk.Entry(playback, textvariable=var, width=10,
                      style='Muse.Metric.TEntry').pack(side='left', padx=(3, 10))
        self.button(playback, '显示选区音符', self.show_range)
        self.button(playback, '全段', self.full_range)
        playback_actions = ttk.Frame(body)
        playback_actions.pack(fill='x', pady=(0, 2))
        self.button(playback_actions, '听原手机录音', self.play_recording)
        self.button(playback_actions, '听钢琴 MIDI', self.play_midi)
        self.button(playback_actions, '停止', self.stop)
        comparison = ttk.Frame(body)
        comparison.pack(fill='x')
        ttk.Checkbutton(comparison, text='循环当前片段', variable=self.loop_enabled).pack(side='left')
        self.button(comparison, 'A：听候选基准', lambda: self.play_comparison(0))
        self.button(comparison, 'B：听所选候选', lambda: self.play_comparison(1))
        ttk.Label(comparison, text='A/B use the same selection start.',
                  style='Muse.Muted.TLabel').pack(side='left', padx=8)
        self.playback_label = ttk.Label(body, text='')
        self.playback_label.pack(anchor='w')
        ttk.Label(body, text='原录音独立音色；MIDI 固定同一钢琴音源。局部左边界持续音会重新起音，边界余响不等于完整演奏。',
                  wraplength=1000, style='Muse.Muted.TLabel').pack(anchor='w', pady=(0, 4))
        content_host = ttk.Frame(body)
        content_host.pack(fill='both', expand=True, pady=(2, 6))
        content_host.rowconfigure(0, weight=1)
        content_host.columnconfigure(0, weight=1)
        visual = ttk.Notebook(content_host, style='Muse.Hidden.TNotebook')
        visual.grid(row=0, column=0, sticky='nsew')
        self.visual = visual
        self.roll = PianoRoll(visual, self.roll_selected, self.roll_edit, self.open_note_editor)
        from .climax_ui import ClimaxPanel
        self.climax_panel = ClimaxPanel(visual, self)
        visual.add(self.climax_panel, text='高潮多乐器编配')
        candidate_panel = ttk.Frame(visual)
        visual.add(candidate_panel, text='候选修改说明')
        self.candidate_text = tk.Text(candidate_panel, height=8, wrap='word')
        self.candidate_text.configure(background=COLORS['surface'], foreground=COLORS['foreground'],
                                      insertbackground=COLORS['foreground'],
                                      selectbackground='#31545d',
                                      relief='flat', padx=12, pady=10)
        candidate_scroll = ttk.Scrollbar(candidate_panel, command=self.candidate_text.yview)
        self.candidate_text.configure(yscrollcommand=candidate_scroll.set)
        candidate_scroll.pack(side='right', fill='y')
        self.candidate_text.pack(fill='both', expand=True)
        feedback = ttk.Frame(candidate_panel)
        feedback.pack(fill='x', pady=(5, 0))
        feedback_inputs = ttk.Frame(feedback)
        feedback_inputs.pack(fill='x')
        ttk.Label(feedback_inputs, text='试听结论').pack(side='left')
        self.feedback_verdict_box = ttk.Combobox(
            feedback_inputs, textvariable=self.feedback_verdict,
            values=[self.t(value) for value in ('喜欢并保留', '需要改进', '不采用')],
            state='readonly', width=14)
        self.feedback_verdict_box.pack(side='left', padx=4)
        ttk.Entry(feedback_inputs, textvariable=self.feedback_comment).pack(
            side='left', fill='x', expand=True, padx=4)
        feedback_actions = ttk.Frame(feedback)
        feedback_actions.pack(fill='x')
        self.button(feedback_actions, '保存具体试听反馈', self.save_candidate_feedback)
        self.button(feedback_actions, '用反馈准备下一批', self.prepare_feedback_regeneration)
        self.button(feedback_actions, '采用整个候选', self.adopt_candidate)
        group_actions = ttk.Frame(feedback)
        group_actions.pack(fill='x', pady=(4, 0))
        ttk.Label(group_actions, text='选择要完整接受的依赖组；未选组将明确拒绝：').pack(anchor='w')
        self.candidate_group_list = tk.Listbox(
            group_actions, selectmode='multiple', exportselection=False, height=4)
        self.candidate_group_list.configure(background=COLORS['field'],
                                            foreground=COLORS['foreground'],
                                            selectbackground='#31545d', relief='flat')
        self.candidate_group_list.pack(side='left', fill='x', expand=True)
        self.button(group_actions, '原子提交分组决定', self.decide_candidate_groups)
        ttk.Label(candidate_panel, textvariable=self.feedback_status, wraplength=1000).pack(
            anchor='w', pady=(3, 0))
        visual.add(self.roll, text='音符图 · 橙色选中 / 灰色锁定')
        visual.select(self.roll)
        table = ttk.Frame(visual)
        visual.add(table, text='音符明细')
        columns = ('name', 'pitch', 'start', 'end', 'velocity', 'role', 'locked')
        self.notes = ttk.Treeview(table, columns=columns, show='tree headings', selectmode='browse', height=10)
        self.notes.heading('#0', text='音符 ID')
        self.notes.column('#0', width=125)
        for column, label in zip(columns, ('音名', 'MIDI', '起音 秒', '结束 秒', '力度', '角色', '锁定')):
            self.notes.heading(column, text=label)
            self.notes.column(column, width=65, stretch=True)
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.notes.yview)
        self.notes.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.notes.pack(fill='both', expand=True)
        self.notes.bind('<<TreeviewSelect>>', self.select_note)
        flags_page = ttk.Frame(visual, padding=12)
        visual.add(flags_page, text='建议回听的位置（不会自动改音）')
        flags_panel = ttk.LabelFrame(flags_page, text='建议回听的位置（不会自动改音）', padding=10)
        flags_panel.pack(fill='both', expand=True)
        self.flags = tk.Listbox(flags_panel, exportselection=False, width=45)
        self.flags.configure(background=COLORS['field'],
                             foreground=COLORS['foreground'],
                             selectbackground='#31545d', relief='flat')
        self.flags.pack(fill='both', expand=True)
        self.flags.bind('<<ListboxSelect>>', lambda _: self.action(self.select_flag)())
        problem = ttk.LabelFrame(flags_page, text='标记问题 · 仅记录疑点，不代表修正或核对完成', padding=10)
        problem.pack(fill='x', pady=(10, 0))
        ttk.Label(problem, textvariable=self.location).pack(anchor='w')
        entry = ttk.Frame(problem)
        entry.pack(fill='x')
        ttk.Entry(entry, textvariable=self.problem).pack(side='left', fill='x', expand=True)
        self.button(entry, '保存问题标记', self.add_mark)
        self.mark_box = ttk.Combobox(problem, state='readonly', width=80)
        self.mark_box.pack(fill='x', pady=3)
        self.mark_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_mark)())
        mark_actions = ttk.Frame(problem)
        mark_actions.pack(fill='x')
        self.button(mark_actions, '标记已解决', lambda: self.set_mark_resolved(True))
        self.button(mark_actions, '重新打开标记', lambda: self.set_mark_resolved(False))
        self.button(mark_actions, '删除问题标记', self.delete_mark)
        advanced = ttk.Notebook(content_host, style='Muse.Hidden.TNotebook')
        advanced.grid(row=0, column=0, sticky='nsew')
        self.advanced = advanced
        editing = ttk.Frame(advanced)
        protecting = ttk.Frame(advanced)
        reviewing = ttk.Frame(advanced)
        roles = ttk.Frame(advanced)
        meter = ttk.Frame(advanced)
        advanced.add(editing, text='精细校正')
        advanced.add(protecting, text='编辑权限与锁')
        advanced.add(roles, text='确认声部角色')
        advanced.add(meter, text='节拍与拍号')
        advanced.add(reviewing, text='全曲核对声明')
        generating = ttk.Frame(advanced)
        advanced.add(generating, text='AI 生成')
        account = ttk.Frame(advanced)
        advanced.add(account, text='ChatGPT 账号')
        analysis_panel = ttk.Frame(advanced)
        advanced.add(analysis_panel, text='分析与报告')
        ttk.Entry(generating, textvariable=self.intent).pack(fill='x', padx=6, pady=4)
        generation_controls = ttk.Frame(generating)
        generation_controls.pack(fill='x')
        ttk.Label(generation_controls, text='代理（直连留空）').pack(side='left')
        ttk.Entry(generation_controls, textvariable=self.proxy, width=28).pack(side='left')
        self.generate_button = ttk.Button(generation_controls, text='生成三个候选', command=self.action(self.start_generation))
        self.generate_button.pack(side='left', padx=5)
        self.cancel_button = ttk.Button(generation_controls, text='取消生成', command=self.cancel_generation, state='disabled')
        self.cancel_button.pack(side='left')
        self.button(generation_controls, '旋律流畅性与伴奏', self.use_melody_intent)
        ttk.Label(generating, text='使用已登录 ChatGPT 套餐 / gpt-6.1-sol；发送音符、分析和要求，原录音不上传。').pack(anchor='w', padx=6)
        ttk.Label(generating, textvariable=self.generation_status, wraplength=1050).pack(anchor='w', padx=6)
        account_controls = ttk.Frame(account)
        account_controls.pack(fill='x', padx=6, pady=4)
        account_row_one = ttk.Frame(account_controls)
        account_row_one.pack(fill='x')
        account_row_two = ttk.Frame(account_controls)
        account_row_two.pack(fill='x')
        self.account_buttons = []
        account_operations = (('刷新账号状态', 'status'), ('登录 ChatGPT', 'login'),
                              ('重新授权', 'reauthorize'), ('检查可用模型', 'models'),
                              ('退出账号', 'logout'))
        for index, (label, operation) in enumerate(account_operations):
            parent = account_row_one if index < 3 else account_row_two
            button = ttk.Button(parent, text=label,
                                command=self.action(lambda op=operation: self.start_account_operation(op)))
            button.pack(side='left', padx=3)
            self.account_buttons.append(button)
        self.account_cancel_button = ttk.Button(account_row_two, text='取消账号操作',
                                                 command=self.cancel_account_operation, state='disabled')
        self.account_cancel_button.pack(side='left', padx=3)
        ttk.Label(account, text='只支持 ChatGPT 套餐登录；凭据由 Windows DPAPI 加密，不提供 API key 路径。',
                  wraplength=1050).pack(anchor='w', padx=6)
        ttk.Label(account, textvariable=self.account_status, wraplength=1050).pack(anchor='w', padx=6, pady=(3, 0))
        ttk.Label(account, textvariable=self.account_models, wraplength=1050).pack(anchor='w', padx=6, pady=(2, 4))
        ttk.Label(account, text='账号操作不读取项目音符，也不会清除未保存草稿；模型检查只读取目录，不发送作品或测试提示。',
                  wraplength=1050).pack(anchor='w', padx=6)
        analysis_tabs = ttk.Notebook(analysis_panel)
        analysis_tabs.pack(fill='both', expand=True, padx=6, pady=4)
        summary_frame = ttk.Frame(analysis_tabs)
        raw_frame = ttk.Frame(analysis_tabs)
        analysis_tabs.add(summary_frame, text='可读摘要')
        analysis_tabs.add(raw_frame, text='原始报告')
        self.analysis_summary_text = tk.Text(summary_frame, height=12, wrap='word')
        self.analysis_summary_text.configure(background=COLORS['surface'],
                                             foreground=COLORS['foreground'],
                                             insertbackground=COLORS['foreground'],
                                             selectbackground='#31545d',
                                             relief='flat', padx=12, pady=10)
        self.analysis_summary_text.pack(fill='both', expand=True)
        self.analysis_report_text = tk.Text(raw_frame, height=12, wrap='word')
        self.analysis_report_text.configure(background=COLORS['surface'],
                                            foreground=COLORS['foreground'],
                                            insertbackground=COLORS['foreground'],
                                            selectbackground='#31545d',
                                            relief='flat', padx=12, pady=10)
        report_scroll = ttk.Scrollbar(raw_frame, command=self.analysis_report_text.yview)
        self.analysis_report_text.configure(yscrollcommand=report_scroll.set)
        report_scroll.pack(side='right', fill='y')
        self.analysis_report_text.pack(fill='both', expand=True)
        edit = ttk.LabelFrame(editing, text='音符校正 · 保存后自动重新分析', padding=8)
        edit.pack(fill='x')
        edit_fields = ttk.Frame(edit)
        edit_fields.pack(fill='x')
        for field, label in [('pitch', 'MIDI 音高'), ('start', '起音'), ('end', '结束'), ('velocity', '力度')]:
            ttk.Label(edit_fields, text=label).pack(side='left')
            ttk.Entry(edit_fields, textvariable=self.fields[field], width=8,
                      style='Muse.Metric.TEntry' if field in ('start', 'end') else 'TEntry'
                      ).pack(side='left', padx=(3, 10))
        edit_actions = ttk.Frame(edit)
        edit_actions.pack(fill='x', pady=(8, 0))
        edit_action_row = ttk.Frame(edit_actions)
        edit_action_row.pack(fill='x')
        self.button(edit_action_row, '加入修改草稿', lambda: self.correct('update'))
        self.button(edit_action_row, '加入新增草稿', lambda: self.correct('add'))
        self.button(edit_action_row, '加入删除草稿', lambda: self.correct('delete'))
        edit_save_row = ttk.Frame(edit_actions)
        edit_save_row.pack(fill='x')
        self.button(edit_save_row, '保存全部修改', self.save_draft)
        self.button(edit_save_row, '放弃修改', self.discard_draft)
        reason = ttk.Frame(editing)
        reason.pack(fill='x', pady=4)
        ttk.Label(reason, text='操作说明').pack(side='left')
        ttk.Entry(reason, textvariable=self.reason).pack(side='left', fill='x', expand=True, padx=5)
        ttk.Label(editing, textvariable=self.draft_status, wraplength=1050).pack(anchor='w', padx=6)
        protection = ttk.LabelFrame(protecting, text='编辑范围与锁定 · 显式保存后生效', padding=8)
        protection.pack(fill='x', pady=4)
        protection_fields = ttk.Frame(protection)
        protection_fields.pack(fill='x')
        ttk.Combobox(protection_fields, textvariable=self.mode, values=['Strict', 'Adjacent', 'Free'],
                     state='readonly', width=9).pack(side='left')
        ttk.Label(protection_fields, text='Adjacent 实际允许范围').pack(side='left', padx=4)
        for var in (self.allowed_start, self.allowed_end):
            ttk.Entry(protection_fields, textvariable=var, width=8,
                      style='Muse.Metric.TEntry').pack(side='left', padx=3)
        protection_actions = ttk.Frame(protection)
        protection_actions.pack(fill='x', pady=(8, 0))
        protection_action_row = ttk.Frame(protection_actions)
        protection_action_row.pack(fill='x')
        self.button(protection_action_row, '保存范围', lambda: self.save_protection('range'))
        self.button(protection_action_row, '锁定音符', lambda: self.save_protection('note'))
        self.button(protection_action_row, '解除此层音符锁', lambda: self.save_protection('unlock'))
        protection_lock_row = ttk.Frame(protection_actions)
        protection_lock_row.pack(fill='x')
        self.button(protection_lock_row, '锁定选区', lambda: self.save_protection('fragment'))
        self.button(protection_lock_row, '清除此层片段锁', lambda: self.save_protection('clear_fragments'))
        self.scope_label = ttk.Label(protecting, wraplength=1100)
        self.scope_label.pack(anchor='w')
        self.button(protecting, '钢琴和声改善 · 乐句与动机保护', self.open_harmony_scope)
        role_box = ttk.LabelFrame(roles, text='所选音符的角色 · 由你听辨确认，不自动猜最高音', padding=6)
        role_box.pack(fill='x', pady=5)
        self.button(role_box, '确认为旋律', lambda: self.confirm_role('melody'))
        self.button(role_box, '确认为低音', lambda: self.confirm_role('bass'))
        self.button(role_box, '确认为内声部', lambda: self.confirm_role('inner'))
        self.button(role_box, '清除角色确认', lambda: self.confirm_role(None))
        hands = ttk.LabelFrame(roles, text='所选钢琴音符的左右手（谱面必需）', padding=6)
        hands.pack(fill='x')
        self.button(hands, '确认为左手', lambda: self.confirm_hand('left'))
        self.button(hands, '确认为右手', lambda: self.confirm_hand('right'))
        self.button(hands, '清除手别确认', lambda: self.confirm_hand(None))
        ttk.Label(roles, text='先在音符图点选单音或拖框选择一组音符。确认只保存角色标签，不改音高、时值、力度、范围或锁；之后若改动这些音符，角色会降为待复核。',
                  wraplength=1050).pack(anchor='w', padx=6)
        meter_top = ttk.Frame(meter)
        meter_top.pack(fill='x', padx=6, pady=4)
        self.button(meter_top, '逐拍候选 / 人工确认（试验）', self.open_beat_review)
        grid_controls = ttk.Frame(meter)
        grid_controls.pack(fill='x', padx=6)
        self.grid_button = ttk.Button(grid_controls, text='识别节拍与拍号',
                                      command=self.action(self.start_grid_estimation))
        self.grid_button.pack(side='left', padx=(0, 8))
        self.grid_box = ttk.Combobox(grid_controls, textvariable=self.grid_choice,
                                     state='readonly', width=32)
        self.grid_box.pack(side='left', fill='x', expand=True)
        self.grid_box.bind('<<ComboboxSelected>>', lambda _: self.load_grid_candidate())
        fields = ttk.Frame(meter)
        fields.pack(fill='x', padx=6)
        for label, variable, width in (
                ('BPM', self.grid_bpm, 9), ('起拍 秒', self.grid_origin, 9),
                ('每小节拍数', self.grid_numerator, 6), ('拍号分母', self.grid_denominator, 6),
                ('弱起 四分音符', self.grid_pickup, 9)):
            ttk.Label(fields, text=label).pack(side='left', padx=(4, 2))
            ttk.Entry(fields, textvariable=variable, width=width,
                      style='Muse.Metric.TEntry').pack(side='left')
        grid_actions = ttk.Frame(meter)
        grid_actions.pack(fill='x', padx=6, pady=(4, 0))
        self.button(grid_actions, '试听强弱拍', self.play_grid_preview)
        self.button(grid_actions, '保存我确认的网格', self.save_time_grid)
        hesitation = ttk.Frame(meter)
        hesitation.pack(fill='x', padx=6)
        self.button(hesitation, '自动修整 hesitation', self.stage_hesitation_correction)
        self.button(hesitation, '听修整前', lambda: self.play_timing_draft(False))
        self.button(hesitation, '听修整后', lambda: self.play_timing_draft(True))
        ttk.Label(hesitation, text='按统一6/8校正完整和弦与起音组，并保持相邻衔接。').pack(side='left', padx=6)
        ttk.Label(meter, textvariable=self.grid_status, wraplength=1050).pack(anchor='w', padx=6, pady=(2, 4))
        review = ttk.LabelFrame(reviewing, text='人工核对声明（覆盖整个当前版本；局部试听不代表全曲核对）', padding=6)
        review.pack(fill='x', pady=5)
        ttk.Label(review, text='核对人').pack(side='left')
        ttk.Entry(review, textvariable=self.reviewer, width=16).pack(side='left', padx=3)
        self.button(review, '已核对全曲', lambda: self.review('user_confirmed'))
        self.button(review, '暂时跳过，保持未核对', lambda: self.review('skipped'))
        self.button(review, '重新标为待核对', lambda: self.review('pending'))
        ttk.Label(body, textvariable=self.message, wraplength=1240,
                  style='Muse.Muted.TLabel').pack(anchor='w', pady=6)

        self.page_targets = {
            '高潮编配': (visual, self.climax_panel),
            '候选修改': (visual, candidate_panel),
            '钢琴卷帘': (visual, self.roll),
            '音符明细': (visual, table),
            '回听建议': (visual, flags_page),
            '精细校正': (advanced, editing),
            '编辑权限与锁': (advanced, protecting),
            '确认声部角色': (advanced, roles),
            '节拍与拍号': (advanced, meter),
            '全曲核对声明': (advanced, reviewing),
            'AI 生成': (advanced, generating),
            'ChatGPT 账号': (advanced, account),
            '分析与报告': (advanced, analysis_panel),
        }
        nav_groups = (
            ('工作区', ('高潮编配', '候选修改', '钢琴卷帘', '音符明细', '回听建议')),
            ('编辑与核对', ('精细校正', '编辑权限与锁', '确认声部角色',
                           '节拍与拍号', '全曲核对声明')),
            ('创作与分析', ('AI 生成', 'ChatGPT 账号', '分析与报告')),
        )
        self.nav_buttons = {}
        for heading, labels in nav_groups:
            ttk.Label(self.sidebar_navigation, text=heading,
                      background=COLORS['sidebar'],
                      foreground=COLORS['subtle'],
                      style='Muse.SidebarHeading.TLabel').pack(anchor='w', pady=(14, 8))
            for label in labels:
                button = ttk.Button(
                    self.sidebar_navigation, text=label, style='Muse.Nav.TButton',
                    command=lambda value=label: self.show_page(value))
                button.pack(fill='x', pady=1)
                self.nav_buttons[label] = button
        self.show_page('钢琴卷帘')

    def show_page(self, label):
        notebook, frame = self.page_targets[label]
        notebook.select(frame)
        notebook.tkraise()
        self.current_page = label
        for name, button in self.nav_buttons.items():
            button.configure(style='Muse.NavActive.TButton' if name == label else 'Muse.Nav.TButton')

    def interval(self):
        import math
        start, end = float(self.start.get()), float(self.end.get())
        if not all(math.isfinite(x) for x in (start, end)) or not 0 <= start < end <= self.session.piece['duration_seconds']:
            raise ValueError('请选择作品时长内的有效秒数范围')
        return start, end

    def open_harmony_scope(self):
        from .harmony_scope_ui import open_scope
        open_scope(self)

    def _refresh_candidate(self):
        s = self.session
        kind = dict(s.versions)[s.piece['version_id']]
        self.candidate_groups_final = False
        self.candidate_group_list.configure(state='normal')
        self.candidate_group_list.delete(0, 'end')
        self.candidate_text.configure(state='normal')
        self.candidate_text.delete('1.0', 'end')
        if kind == 'candidate':
            self.compare_pair = (s.piece['parent_version'], s.piece['version_id'])
            from .revision import compare
            slot = s.piece['candidate']['plan']['slot']
            baseline = store.read_version(s.path, s.piece['parent_version'])
            changes = {c['note_id']: c for c in compare(baseline, s.piece)['changes']}
            lines = [slot['strategy'] + self.t(' · 待试听，尚未采用'), self.t('基准：') + s.piece['parent_version'],
                     slot['reason'], self.t('以下修改组不可拆分；音乐效果仍需试听。')]
            for group in slot['groups']:
                self.candidate_group_list.insert(
                    'end', '%s · %s' % (group['id'], group['reason']))
                lines.append('\n' + group['id'] + '：' + group['reason'])
                for op in group['operations']:
                    change = changes[op['note_id']]
                    lines.append('%s %s：%s → %s；%s%s' % (op['op'], op['note_id'],
                        change['before'], change['after'], op['reason'],
                        self.t('（超出原选区，位于允许范围）') if change.get('outside_selection') else ''))
            feedback = store.list_candidate_feedback(s.path, s.piece['version_id'])
            decisions = store.list_candidate_group_decisions(
                s.path, s.piece['version_id'])
            if decisions:
                latest_decisions = decisions[-1]['plan']['decisions']
                self.candidate_groups_final = True
                for index, row in enumerate(latest_decisions):
                    if row['decision'] == 'accept':
                        self.candidate_group_list.selection_set(index)
                self.candidate_group_list.configure(state='disabled')
                lines += ['\n' + self.t('已提交分组决定：'), ', '.join(
                    '%s=%s' % (row['group_id'], row['decision'])
                    for row in latest_decisions)]
            if feedback:
                latest = feedback[-1]
                lines += ['\n' + self.t('已保存试听反馈：'),
                          '%.3f–%.3f s · %s · %s' % (
                              latest['interval']['start'], latest['interval']['end'],
                              latest['verdict'], latest['comment'])]
                self.feedback_status.set('已保存 %d 条反馈；最近一条绑定当前候选和生成基准。' % len(feedback))
            else:
                self.feedback_status.set('尚未保存此候选的试听反馈。反馈会绑定候选、基准和当前选区。')
            self.candidate_text.insert('end', '\n'.join(lines))
        else:
            self.candidate_text.insert('end', self.t('在上方版本列表选择 candidate- 开头的候选，可查看实际变化与理由，并试听或导出。候选不会自动成为工作版本。'))
            self.feedback_status.set('选择一个候选试听后，可保存具体反馈或采用整个候选。')
        self.candidate_text.configure(state='disabled')

    def refresh_view(self):
        s = self.session
        self._reset_draft()
        kind = dict(s.versions)[s.piece['version_id']]
        self._refresh_candidate()
        self.version_box.configure(values=[v for v, _ in s.versions])
        self.version.set(s.piece['version_id'])
        status = self.t('用户已声明全曲核对' if s.review['status'] == 'user_confirmed' else '未核对')
        version_status = self.t(
            '待试听候选（未采用）' if kind == 'candidate'
            else '当前工作版' if s.head == s.piece['version_id'] else '历史只读版')
        self.overview.set('%s | %s | %s | %d 个音符 | %.3f 秒' %
                          (Path(s.path).name, version_status, status,
                           len(s.piece['notes']), s.piece['duration_seconds']))
        self.roll.set_piece(self.draft_piece)
        self.selected_note_ids, self.selected_interval = [], None
        self.problem.set('')
        self.location.set('点击音符或拖框选片段，再描述问题。')
        self.populate_notes()
        self._refresh_marks_and_flags(reset=True)
        p = s.piece.get('protection')
        if p:
            self.mode.set(p['mode'])
            self.allowed_start.set(str(p['allowed_range']['start']))
            self.allowed_end.set(str(p['allowed_range']['end']))
        grid = s.piece.get('time_grid')
        if grid and grid.get('status') == 'user_confirmed':
            self.grid_origin.set(str(grid['origin_seconds']))
            self.grid_bpm.set(str(grid['tempo_map'][0]['bpm']))
            self.grid_pickup.set(str(grid['pickup_quarters']))
            if grid['meter_map']:
                self.grid_numerator.set(str(grid['meter_map'][0]['numerator']))
                self.grid_denominator.set(str(grid['meter_map'][0]['denominator']))
            self.grid_status.set('当前版本已确认：%s/%s，%.3f BPM，起拍 %.3f 秒。可重新识别并试听后另存新版本。' %
                                 (self.grid_numerator.get(), self.grid_denominator.get(),
                                  float(self.grid_bpm.get()), float(self.grid_origin.get())))
        self.display(self.scope_label, ('已保存：%s；选区 %s；允许 %s；单音锁 %d；片段锁 %d。' %
                                  (p['mode'], p['selection'], p['allowed_range'], len(p['locked_note_ids']), len(p['locked_ranges']))
                                  if p else '尚未保存局部范围：请先选择范围并点击“保存范围”，默认 Strict。已有其他层约束始终生效。'))
        self.message.set('已载入并重新分析；核对流程：' + s.review['workflow'])
        self._refresh_analysis_view()

    def _set_readonly_text(self, widget, value):
        widget.configure(state='normal')
        widget.delete('1.0', 'end')
        widget.insert('end', value)
        widget.configure(state='disabled')

    def _refresh_analysis_view(self):
        prefix = (self.t('【未保存草稿】下方分析和原始报告仍对应保存版本；草稿尚未参与重新分析。\n\n')
                  if self.has_draft() else '')
        self._set_readonly_text(self.analysis_summary_text, prefix + analysis_summary(
            self.session.piece, self.session.analysis, self.session.review, self.i18n.language))
        self._set_readonly_text(self.analysis_report_text, prefix + report_markdown(
            self.session.piece, self.session.analysis))

    def _reset_draft(self):
        self.draft_base = deepcopy(self.session.piece)
        self.draft_piece = deepcopy(self.session.piece)
        self.draft_reasons = {}
        if hasattr(self, 'draft_status'):
            self.draft_status.set('没有未保存的音符修改。')

    def _draft_operations(self):
        """Return one net operation per note relative to the saved baseline."""
        before = {note['id']: note for note in self.draft_base['notes']}
        after = {note['id']: note for note in self.draft_piece['notes']}
        operations = []
        for ident in sorted(before.keys() - after.keys()):
            operations.append(dict(op='delete', note_id=ident,
                                   reason=self.draft_reasons.get(ident, '桌面批量校正')))
        for ident in sorted(after.keys() - before.keys()):
            values = {key: after[ident][key] for key in ('pitch', 'start', 'end', 'velocity')}
            operations.append(dict(op='add', note_id=ident, set=values,
                                   reason=self.draft_reasons.get(ident, '桌面批量校正')))
        for ident in sorted(before.keys() & after.keys()):
            changes = {key: after[ident][key] for key in ('pitch', 'start', 'end', 'velocity')
                       if before[ident][key] != after[ident][key]}
            if changes:
                operations.append(dict(op='update', note_id=ident, set=changes,
                                       reason=self.draft_reasons.get(ident, '桌面批量校正')))
        return operations

    def has_draft(self):
        return bool(self.draft_base and self._draft_operations())

    def _show_draft(self, selected=None):
        validate_piece(self.draft_piece)
        self.roll.set_piece(self.draft_piece)
        self.populate_notes()
        if selected and any(note['id'] == selected for note in self.draft_piece['notes']):
            note = next(note for note in self.draft_piece['notes'] if note['id'] == selected)
            self.roll.select([selected], (note['start'], note['end']))
            self.selected_note_ids = [selected]
            self.selected_interval = (note['start'], note['end'])
            self.notes.selection_set(selected)
        count = len(self._draft_operations())
        self.draft_status.set('有 %d 个音符的净修改尚未保存；试听使用草稿，分析与版本仍是保存前状态。' % count)
        self.message.set('修改已加入内存草稿；完成全部调整后点击“保存全部修改”。')
        self._refresh_analysis_view()

    def save_draft(self, confirm=True):
        self.require_idle()
        operations = self._draft_operations()
        if not operations:
            self.draft_status.set('没有净变化，不会创建空校正版本。')
            return False
        if confirm and not messagebox.askyesno(self.t('保存全部修改'),
                self.t('将 %d 个音符的净修改合并为一个校正版本，确认继续？') % len(operations), parent=self.root):
            return False
        # A failure must leave the in-memory draft intact for correction/retry.
        self.session.correct(operations)
        self.refresh_view()
        self.message.set('全部修改已原子保存为一个校正版本；分析、保护和 MIDI 已重新校验。')
        return True

    def discard_draft(self, confirm=True):
        if not self.has_draft():
            return True
        if confirm and not messagebox.askyesno(self.t('放弃修改'),
                self.t('放弃全部未保存的音符修改并恢复保存版本？'), parent=self.root):
            return False
        self._reset_draft()
        self.roll.set_piece(self.draft_piece)
        self.selected_note_ids, self.selected_interval = [], None
        self.populate_notes()
        self.message.set('已放弃未保存修改并恢复保存版本。')
        self._refresh_analysis_view()
        return True

    def resolve_draft(self, action):
        if not self.has_draft():
            return True
        selected, interval = list(self.selected_note_ids), self.selected_interval
        answer = messagebox.askyesnocancel(self.t('未保存的修改'),
            self.t('执行“%s”前要保存全部修改吗？选择“否”将放弃草稿。') % self.t(action), parent=self.root)
        if answer is None:
            return False
        resolved = self.save_draft(confirm=False) if answer else self.discard_draft(confirm=False)
        if resolved and interval:
            valid = [ident for ident in selected
                     if any(note['id'] == ident for note in self.draft_piece['notes'])]
            self.roll.select(valid, interval)
            self.roll_selected(valid, interval)
        return resolved

    def _refresh_marks_and_flags(self, reset=False):
        s = self.session
        selected = -1 if reset else self.mark_box.current()
        stale = s.marks['status'] == 'needs_relocation'
        self.mark_box.configure(values=['%s %.2f–%.2f s · %s' %
            (self.t('待重新定位' if stale else
                    '已解决' if m.get('status', 'open') == 'resolved' else '待处理'),
             m['start'], m['end'], m['comment']) for m in s.marks['marks']])
        if selected >= 0:
            self.mark_box.current(selected)
        else:
            self.mark_box.set(self.t('旧标记位置已失效；请选择新位置重新记录' if stale else '已保存 %d 个问题标记' % len(s.marks['marks'])))
        selection, position = self.flags.curselection(), self.flags.yview()
        self.flags.delete(0, 'end')
        for flag in s.analysis['review_flags']:
            self.flags.insert('end', '%.2f–%.2f  %s' % (flag['start'], flag['end'], self.t(flag['message'])))
        if not reset:
            for index in selection:
                self.flags.selection_set(index)
            if position:
                self.flags.yview_moveto(position[0])

    def populate_notes(self):
        start, end = self.interval()
        self.notes.delete(*self.notes.get_children())
        locks = protected_ids(self.draft_base)
        roles = {entry['note_id']: entry['role'] for entry in
                 self.draft_base.get('annotations', {}).get('notes', [])}
        for note in self.draft_piece['notes']:
            if note['start'] < end and note['end'] > start:
                role = roles.get(note['id'], dict(value=None, status='unknown'))
                role_text = (self.t({'melody': '旋律', 'bass': '低音', 'inner': '内声部'}[role['value']])
                             if role['value'] else '')
                if role_text and role['status'] != 'user_confirmed':
                    role_text += self.t('（待复核）')
                self.notes.insert('', 'end', iid=note['id'], text=note['id'], values=(
                    note_name(note['pitch']), note['pitch'], '%.3f' % note['start'], '%.3f' % note['end'], note['velocity'],
                    role_text, self.t('锁') if note['id'] in locks else ''))
        self.message.set('已显示 %.3f–%.3f 秒内音符（含跨界音）。' % (start, end))

    def confirm_role(self, role):
        self.require_idle()
        if not self.resolve_draft('确认声部角色'):
            return
        self.session._current()
        ids = list(self.selected_note_ids)
        if not ids:
            raise ValueError('请先在音符图点选或拖框选择要确认角色的音符')
        label = {None: '未确认', 'melody': '旋律', 'bass': '低音', 'inner': '内声部'}[role]
        if not messagebox.askyesno(self.t('确认声部角色'),
                self.t('将所选 %d 个音符的角色保存为“%s”？这不会修改音符本身。') %
                (len(ids), self.t(label)), parent=self.root):
            return
        interval = self.selected_interval
        self.session.annotate_roles(ids, role)
        self.refresh_view()
        if interval:
            valid = [ident for ident in ids if any(n['id'] == ident for n in self.draft_piece['notes'])]
            self.roll.select(valid, interval)
            self.roll_selected(valid, interval)
        self.message.set('已保存 %d 个音符的角色为“%s”；音符、编辑范围和锁均未改变。' %
                         (len(ids), self.t(label)))

    def confirm_hand(self, hand):
        self.require_idle()
        if not self.resolve_draft('确认钢琴手别'): return
        ids=list(self.selected_note_ids)
        if not ids: raise ValueError('先在音符图选择需要确认左右手的音符')
        label={'left':'左手','right':'右手',None:'未确认'}[hand]
        if not messagebox.askyesno(self.t('确认钢琴手别'), self.t('将所选 %d 音保存为%s？只修改手别标签，不移动音符。') % (len(ids),self.t(label)),parent=self.root): return
        self.session.annotate_hands(ids,hand)
        self.refresh_view()
        self.message.set(self.t('已保存所选音符手别：%s；编配需显式刷新来源。') % self.t(label))

    def open_beat_review(self):
        from . import beat_review as br
        from .beat_review_ui import BeatReviewWindow
        from .symbolic_source import editor_probe
        self.require_idle()
        if self.has_draft():
            raise ValueError('请先明确保存或放弃音符草稿，再核对当前保存版拍点')
        self.session._current()
        self.stop()
        start, end = self.interval()
        spec = dict(kind='project', path=str(Path(self.session.path).resolve()))
        probe = editor_probe(self)
        key = br.digest(br.canonical(dict(path=spec['path'], interval=[start, end])))[:20]
        archive = Path(__file__).resolve().parents[1] / 'work' / 'beat-reviews' / (key+'.sqlite')
        document = br.History(archive).read() or br.new_candidate(spec, start, end, probe)
        panel = BeatReviewWindow(self.root, document, archive, editor_state=probe, language=self.i18n)
        panel.window.transient(self.root)
        panel.window.grab_set()
        self.beat_review_window = panel

    def start_grid_estimation(self):
        from .beat_grid_job import BeatGridJob
        self.require_idle()
        if not self.resolve_draft('识别节拍与拍号'):
            return
        self.session._current()
        self.stop()
        self.grid_candidates = {}
        self.grid_decoded = None
        self.grid_box.configure(values=[])
        self.grid_choice.set('')
        workspace = Path(self.folder.name) / ('beat-grid-' + uuid.uuid4().hex)
        self.grid_job = BeatGridJob(self.session.path, workspace)
        self.grid_button.configure(state='disabled')
        self.grid_status.set('正在本机分析起音、速度、强拍位置与拍号候选；不会上传，也不会修改项目…')
        self.grid_job.start()

    def _accept_grid_result(self, payload):
        result = payload['result']
        self.grid_decoded = Path(payload['decoded'])
        entries = []
        source = result.get('candidates') or result.get('exploratory_candidates', [])
        exploratory = not bool(result.get('candidates')) and bool(source)
        preferred_meter = (int(self.grid_numerator.get()), int(self.grid_denominator.get()))
        for pulse in source:
            metric = pulse.get('metric_analysis', {})
            preferred = set(metric.get('preferred_hypothesis_ids', []))
            for row in metric.get('hypotheses', []):
                meter = row['meter']
                draft = row['grid_draft']
                label = '%s脉冲 · %d/%d · %.2f BPM · 第一拍相位%d · 证据差%.2f%s' % (
                    pulse['id'], meter['numerator'], meter['denominator'],
                    row.get('representative_bpm', draft['tempo_map'][0]['bpm']), row['downbeat_phase_pulses'],
                    row['evidence_score'], ' · 并列优先' if row['id'] in preferred else '')
                meter_key = (meter['numerator'], meter['denominator'])
                priority = 0 if meter_key == preferred_meter else 1 if meter_key[0] == preferred_meter[0] else 2
                entries.append((priority, -row['evidence_score'], label, deepcopy(draft)))
        entries.sort(key=lambda item: (item[0], item[1], item[2]))
        labels = [item[2] for item in entries]
        self.grid_candidates = {label: draft for _priority, _score, label, draft in entries}
        self.grid_box.configure(values=labels)
        if labels:
            self.grid_choice.set(labels[0])
            self.load_grid_candidate()
            prefix = '固定速度网格不适合这段演奏；已改用跟随 rubato 的拍点。' if exploratory else ''
            self.grid_status.set(prefix + '已列出 %d 个替代解释。请用“试听强弱拍”判断哪一个符合三拍子的呼吸；3/4 与 3/8 可能仅凭录音无法区分。' % len(labels))
        else:
            reasons = '、'.join(result.get('reasons', [])) or '证据不足'
            self.grid_status.set('这次保守拒判：%s。你仍可手动填写三拍子参数并保存，但建议先确定 BPM 和第一拍。' % reasons)

    def load_grid_candidate(self):
        draft = self.grid_candidates.get(self.grid_choice.get())
        if not draft:
            return
        meter = draft['meter_map'][0]
        self.grid_bpm.set('%.6g' % draft['tempo_map'][0]['bpm'])
        self.grid_origin.set('%.6g' % draft['origin_seconds'])
        self.grid_numerator.set(str(meter['numerator']))
        self.grid_denominator.set(str(meter['denominator']))
        self.grid_pickup.set('%.6g' % draft['pickup_quarters'])
        self.loaded_grid_values = (float(self.grid_bpm.get()), float(self.grid_origin.get()),
            int(self.grid_numerator.get()), int(self.grid_denominator.get()),
            float(self.grid_pickup.get()))

    def _grid_draft(self, status='candidate'):
        values = (float(self.grid_bpm.get()), float(self.grid_origin.get()),
                  int(self.grid_numerator.get()), int(self.grid_denominator.get()),
                  float(self.grid_pickup.get()))
        selected = self.grid_candidates.get(self.grid_choice.get())
        if selected and self.loaded_grid_values == values:
            draft = deepcopy(selected)
            draft['status'] = status
        else:
            draft = dict(version='1', status=status, origin_seconds=values[1],
                     tempo_map=[dict(beat=0, bpm=float(self.grid_bpm.get()))],
                     meter_map=[dict(bar=1, numerator=values[2], denominator=values[3])],
                     pickup_quarters=values[4])
        from .time_grid import validate_grid
        checked = deepcopy(draft)
        checked['status'] = 'user_confirmed'
        validate_grid(checked)
        return draft

    def play_grid_preview(self):
        if self.grid_decoded is None or not self.grid_decoded.is_file():
            raise ValueError('请先点击“识别节拍与拍号”，再试听强弱拍')
        if not self.player:
            raise ValueError(self.playback_error or '播放不可用')
        import soundfile as sf
        from .beat_candidates import render_click_preview
        samples, sample_rate = sf.read(str(self.grid_decoded), dtype='float32')
        mixed = render_click_preview(samples, self._grid_draft(), sample_rate)
        preview = Path(self.folder.name) / 'beat-grid-preview.wav'
        sf.write(str(preview), mixed, sample_rate, subtype='PCM_16')
        start, end = self.interval()
        self.stop()
        self.player.play_recording(preview, start, end)
        self.playback_kind, self.playback_start = 'recording', start
        self.message.set('正在试听原片段叠加的强弱拍；高音是每小节第一拍，低音是其余拍。')

    def save_time_grid(self):
        self.require_idle()
        if not self.resolve_draft('保存节拍与拍号'):
            return
        self.session._current()
        config = self._grid_draft('user_confirmed')
        meter = config['meter_map'][0]
        if not messagebox.askyesno(self.t('保存我确认的网格'),
                self.t('确认保存 %d/%d、%.3f BPM、起拍 %.3f 秒？只保存节拍解释，不会移动、增删或量化任何音符。') %
                (meter['numerator'], meter['denominator'], config['tempo_map'][0]['bpm'],
                 config['origin_seconds']), parent=self.root):
            return
        self.session.confirm_time_grid(config)
        self.refresh_view()
        self.message.set('节拍网格已保存为新版本；音符、踏板和声部标记均未改变。')

    def stage_hesitation_correction(self):
        from .hesitation import hesitation_plan, uniform_ensemble_timing_proposals
        self.require_idle()
        if not self.resolve_draft('自动修整 hesitation'):
            return
        self.session._current()
        if 'protection' not in self.draft_base:
            raise ValueError('请先保存编辑范围，再自动修整 hesitation')
        result = uniform_ensemble_timing_proposals(self.session.piece)
        proposals = result.get('proposals', [])
        if not proposals:
            self.grid_status.set('完整起音组已经落在统一6/8节点，或候选因锁/安全检查被排除；没有修改草稿。')
            return
        plan = hesitation_plan(self.session.piece, proposals)
        if not messagebox.askyesno(self.t('自动修整 hesitation'),
                self.t('检测到 %d 个需要统一的和弦/起音组，涉及 %d 个音符。将全曲时序与衔接修整加入草稿供试听？') %
                (len(proposals), len(plan['operations'])), parent=self.root):
            return
        notes = {note['id']: note for note in self.draft_piece['notes']}
        for operation in plan['operations']:
            notes[operation['note_id']].update(operation['set'])
            self.draft_reasons[operation['note_id']] = operation['reason']
        self.draft_piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
        validate_piece(self.draft_piece)
        starts = [row['start_after'] for row in proposals]
        padding = .8
        interval = (max(0., min(starts)-padding),
                    min(self.session.piece['duration_seconds'], max(starts)+padding))
        self._show_draft()
        self.start.set(str(interval[0]))
        self.end.set(str(interval[1]))
        self.show_range()
        details = '；'.join('%.2fs→%.2fs' % (row['start_before'], row['start_after'])
                           for row in proposals[:12])
        if len(proposals) > 12:
            details += '；另%d处' % (len(proposals)-12)
        self.grid_status.set('已把 %d 个完整和弦/起音组修整加入未保存草稿：%s。请先用“听修整前/后”比较；不满意可放弃修改。' %
                             (len(proposals), details))

    def play_timing_draft(self, after):
        self.require_player()
        if after and not self.has_draft():
            raise ValueError('当前没有 hesitation 修整草稿')
        self.stop()
        start, end = self.interval()
        piece = self.draft_piece if after else self.draft_base
        self.player.play_piece(piece, start, end)
        self.playback_kind, self.playback_start = 'midi', start
        self.loop_target = ('midi', deepcopy(piece), (start, end))
        self.message.set('正在播放 hesitation 修整后草稿' if after else '正在播放修整前保存版本')

    def selected_id(self):
        selected = self.notes.selection()
        if not selected:
            raise ValueError('请先选择一个音符')
        if len(self.selected_note_ids) > 1:
            raise ValueError('当前框选多个音符；请点击一个音符再进行单音操作')
        return selected[0]

    def select_note(self, _=None):
        if self.syncing_selection:
            return
        if self.notes.selection():
            note = next(n for n in self.draft_piece['notes'] if n['id'] == self.notes.selection()[0])
            for field, var in self.fields.items():
                var.set(str(note[field]))
            self.selected_note_ids = [note['id']]
            self.selected_interval = (note['start'], min(note['end'], self.session.piece['duration_seconds']))
            self.roll.select(self.selected_note_ids, self.selected_interval)
            self.update_location()

    def update_location(self):
        if self.selected_interval:
            a, b = self.selected_interval
            self.location.set('%.3f–%.3f 秒 · %d 个音符 · 当前查看版本（选中不改变编辑权限）' %
                              (a, b, len(self.selected_note_ids)))
        else:
            self.location.set('请点击音符或拖框选片段')

    def roll_selected(self, ids, interval):
        self.selected_note_ids, self.selected_interval = list(ids), interval
        self.syncing_selection = True
        try:
            if interval:
                self.start.set(str(interval[0]))
                self.end.set(str(interval[1]))
                self.populate_notes()
            self.notes.selection_remove(*self.notes.selection())
            if len(ids) == 1:
                self.notes.selection_set(ids[0])
                note = next(n for n in self.draft_piece['notes'] if n['id'] == ids[0])
                for field, var in self.fields.items():
                    var.set(str(note[field]))
            else:
                for var in self.fields.values():
                    var.set('')
            # Treeview queues its virtual selection event; flush while guarded.
            self.root.update_idletasks()
        finally:
            self.syncing_selection = False
        self.update_location()

    def add_mark(self):
        self.require_idle()
        if not self.resolve_draft('保存问题标记'):
            return
        self.session._current()
        if not self.selected_interval:
            raise ValueError('请先在音符图上点选或框选问题位置')
        if not self.problem.get().strip():
            raise ValueError('请描述这个位置的问题，例如“这里似乎漏了一个低音”')
        # Stale marks stay in their historical version; never rebind old locations silently.
        marks = deepcopy(self.session.marks['marks']) if self.session.marks['status'] == 'located' else []
        a, b = self.selected_interval
        marks.append(dict(id='mark-'+uuid.uuid4().hex, start=a, end=b,
                          note_ids=list(self.selected_note_ids), comment=self.problem.get().strip()))
        self.stop()
        self.session.save_marks(marks)
        self.refresh_view()
        self.message.set('已保存问题位置和描述；音符、编辑权限与全曲核对状态不变。')

    def _selected_mark_identifier(self):
        index = self.mark_box.current()
        if index < 0 or index >= len(self.session.marks['marks']):
            raise ValueError('请先从下拉框选择一个问题标记')
        return self.session.marks['marks'][index]['id']

    def _managed_mark(self, ident):
        self.session._current()
        if self.session.marks['status'] != 'located':
            raise ValueError('此标记的音符位置已失效；请切换历史版本查看，或在当前版本重新定位')
        index = next((number for number, mark in enumerate(self.session.marks['marks'])
                      if mark['id'] == ident), None)
        if index is None:
            raise ValueError('所选问题标记已不在当前版本；请重新选择')
        return index, deepcopy(self.session.marks['marks'][index])

    def set_mark_resolved(self, resolved):
        self.require_idle()
        ident = self._selected_mark_identifier()
        if not self.resolve_draft('更新问题标记状态'):
            return
        index, mark = self._managed_mark(ident)
        target = 'resolved' if resolved else 'open'
        if mark.get('status', 'open') == target:
            self.message.set('该标记已是所选状态，没有创建空版本。')
            return False
        marks = deepcopy(self.session.marks['marks'])
        marks[index]['status'] = target
        self.stop()
        self.session.save_marks(marks)
        self.refresh_view()
        self.message.set('问题标记已设为“%s”；音符、编辑权限与全曲核对状态不变。' %
                         self.t('已解决' if resolved else '待处理'))
        return True

    def delete_mark(self):
        self.require_idle()
        ident = self._selected_mark_identifier()
        if not self.resolve_draft('删除问题标记'):
            return
        index, mark = self._managed_mark(ident)
        if not messagebox.askyesno(
                self.t('删除问题标记'),
                self.t('删除这条问题标记？新版本不再显示它，旧历史版本仍保留。') + '\n' + mark['comment'],
                parent=self.root):
            return False
        marks = deepcopy(self.session.marks['marks'])
        del marks[index]
        self.stop()
        self.session.save_marks(marks)
        self.refresh_view()
        self.message.set('问题标记已从新工作版本删除；旧历史版本仍保留。')
        return True

    def select_mark(self):
        index = self.mark_box.current()
        if index < 0:
            return
        mark = self.session.marks['marks'][index]
        if self.session.marks['status'] == 'needs_relocation':
            self.message.set('此标记属于音符变化前的版本，请切换历史版本查看；当前需重新定位：'+mark['comment'])
            return
        interval = (mark['start'], mark['end'])
        self.roll.select(mark['note_ids'], interval)
        padding = max(.2, (mark['end']-mark['start'])*.1)
        self.roll.show_interval(max(0, mark['start']-padding), min(self.session.piece['duration_seconds'], mark['end']+padding))
        self.roll_selected(mark['note_ids'], interval)
        self.problem.set(mark['comment'])

    def select_flag(self):
        if self.flags.curselection():
            flag = self.session.analysis['review_flags'][self.flags.curselection()[0]]
            self.start.set(str(max(0, flag['start']-.3)))
            self.end.set(str(min(self.session.piece['duration_seconds'], flag['end']+.3)))
            self.populate_notes()
            self.roll.show_interval(*self.interval())
            self.roll.select([], self.interval())
            self.roll_selected([], self.interval())
            self.message.set(flag['message'])

    def full_range(self):
        self.start.set('0')
        self.end.set(str(self.session.piece['duration_seconds']))
        self.show_range()

    def show_range(self):
        self.populate_notes()
        interval = self.interval()
        self.roll.show_interval(*interval)
        self.roll.select([], interval)
        self.roll_selected([], interval)

    def stop(self):
        self.loop_target = None
        independent_stop = getattr(self, '_independent_output_stop', None)
        self._independent_output_stop = None
        if independent_stop:
            independent_stop()
        if self.player:
            self.player.stop()
        self.playback_kind = 'none'
        self.roll.set_cursor(None)
        self.message.set('已停止播放')

    def require_player(self):
        if self.player is None:
            raise RuntimeError(self.playback_error)

    def play_midi(self):
        self.require_player()
        self.stop()
        self.playback_start = self.interval()[0]
        self.player.play_piece(self.draft_piece, *self.interval())
        self.playback_kind = 'midi'
        self.loop_target = ('midi', deepcopy(self.draft_piece), self.interval())
        self.message.set('正在播放内存修改草稿的统一钢琴 MIDI' if self.has_draft()
                         else '正在播放所查看版本的统一钢琴 MIDI')

    def play_recording(self):
        self.require_player()
        self.stop()
        start, end = self.interval()
        if self.recording_wav is None:
            source = Path(self.folder.name) / 'recording.source'
            if not source.exists():
                store.export_asset(self.session.path, 'recording', source)
            self.message.set('正在解码托管的原手机录音…')
            self.root.update_idletasks()
            wav = Path(self.folder.name) / ('recording-' + uuid.uuid4().hex + '.wav')
            decode_recording(source, wav)
            self.recording_wav = wav
        offset = self.session.binding['start_seconds']
        self.player.play_recording(self.recording_wav, start+offset, end+offset)
        self.playback_kind = 'recording'
        self.loop_target = ('recording', None, (start, end))
        self.message.set('正在播放原手机录音；位置按已登记的片段映射换算')

    def reload(self):
        if not self.resolve_draft('刷新工作版本'):
            return
        self.stop()
        self.session.refresh()
        self.refresh_view()

    def select_version(self):
        requested = self.version.get()
        if not self.resolve_draft('切换版本'):
            self.version.set(self.session.piece['version_id'])
            return
        self.stop()
        self.session.refresh(requested)
        self.refresh_view()

    def correct(self, kind):
        self.require_idle()
        self.stop()
        self.session._current()
        if 'protection' not in self.draft_base:
            raise ValueError('请先选择秒数范围并点击“保存范围”，再校正音符')
        ident = 'user-' + uuid.uuid4().hex[:12] if kind == 'add' else self.selected_id()
        reason = self.reason.get().strip()
        if not reason:
            raise ValueError('操作说明不能为空')
        notes = {note['id']: note for note in self.draft_piece['notes']}
        if kind == 'delete':
            self.draft_piece['notes'] = [note for note in self.draft_piece['notes'] if note['id'] != ident]
        else:
            values = {key: (int(var.get()) if key in ('pitch', 'velocity') else float(var.get()))
                      for key, var in self.fields.items()}
            if kind == 'add':
                self.draft_piece['notes'].append(dict(id=ident, **values, track=0, program=0,
                    origin='transcription_correction', confidence=None, activation_score=None,
                    velocity_source='user_correction'))
            else:
                notes[ident].update(values)
        self.draft_piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
        self.draft_reasons[ident] = reason
        self._show_draft(None if kind == 'delete' else ident)

    def roll_edit(self, ident, changes, reason):
        """Stage one gesture; the user later commits all net changes atomically."""
        try:
            self.require_idle()
            self.stop()
            self.session._current()
            if 'protection' not in self.draft_base:
                raise ValueError('请先选择秒数范围并点击“保存范围”，再直接编辑音符')
            note = next(n for n in self.draft_piece['notes'] if n['id'] == ident)
            actual = {key: value for key, value in changes.items() if note[key] != value}
            if not actual:
                return
            note.update(actual)
            self.draft_piece['notes'].sort(key=lambda item: (item['start'], item['pitch'], item['id']))
            self.draft_reasons[ident] = reason
            self._show_draft(ident)
        except Exception as exc:
            self.message.set('卷帘修改未保存：' + str(exc))
            messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
            self.roll.draw()

    def open_note_editor(self, ident):
        try:
            self.require_idle()
            self.session._current()
            note = next(n for n in self.draft_piece['notes'] if n['id'] == ident)
            changes = note_edit_dialog(self.root, note, self.t)
            if changes is not None:
                self.roll_edit(ident, changes, '钢琴卷帘右键精确编辑')
        except Exception as exc:
            self.message.set('无法打开音符编辑：' + str(exc))
            messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)

    def save_protection(self, action):
        self.require_idle()
        if not self.resolve_draft('修改编辑范围与锁'):
            return
        self.stop()
        self.session._current()
        start, end = self.interval()
        current = self.session.piece.get('protection')
        config = deepcopy(current) if current else dict(mode='Strict', selection=dict(start=start, end=end),
            allowed_range=dict(start=start, end=end), included_notes=[], locked_note_ids=[], locked_ranges=[])
        config.pop('source', None)
        if action == 'range':
            config['mode'] = self.mode.get()
            config['selection'] = dict(start=start, end=end)
            config['allowed_range'] = (dict(start=start, end=end) if self.mode.get() == 'Strict' else
                dict(start=0, end=self.session.piece['duration_seconds']) if self.mode.get() == 'Free' else
                dict(start=float(self.allowed_start.get()), end=float(self.allowed_end.get())))
            # Changing the scope discards old cross-boundary exceptions explicitly.
            config['included_notes'] = []
        elif action == 'note':
            config['locked_note_ids'] = sorted(set(config['locked_note_ids']) | {self.selected_id()})
        elif action == 'unlock':
            config['locked_note_ids'] = [n for n in config['locked_note_ids'] if n != self.selected_id()]
        elif action == 'fragment':
            value = dict(start=start, end=end)
            if value not in config['locked_ranges']:
                config['locked_ranges'].append(value)
        elif action == 'clear_fragments':
            if not messagebox.askyesno(self.t('清除片段锁'), self.t('清除本保护层的全部片段锁？其他层的锁仍然生效。'), parent=self.root):
                return
            config['locked_ranges'] = []
        self.session.protect(config)
        self.refresh_view()

    def review(self, decision):
        self.require_idle()
        if not self.resolve_draft('修改全曲核对声明'):
            return
        self.stop()
        if decision == 'user_confirmed' and not messagebox.askyesno(self.t('全曲核对声明'),
                self.t('是否已对照原录音核对整个当前版本，确认它足以代表实际演奏？这不会清除自动疑点，也不是准确率验收。'), parent=self.root):
            return
        self.session.review_decision(decision, self.reviewer.get(), self.reason.get())
        self.refresh_view()

    def restore(self):
        self.require_idle()
        if not self.resolve_draft('恢复历史版本'):
            return
        self.stop()
        if dict(self.session.versions)[self.session.piece['version_id']] == 'candidate':
            raise ValueError('此版本是待试听候选，不能通过恢复历史来采用。采用流程将在下一阶段提供。')
        if messagebox.askyesno(self.t('恢复历史版本'), self.t('恢复此版本的音符、核对记录和全部保护设置？历史分支仍保留。'), parent=self.root):
            self.session.restore()
            self.refresh_view()

    def _selected_candidate_id(self):
        ident = self.session.piece['version_id']
        if dict(self.session.versions).get(ident) != 'candidate':
            raise ValueError('请先从版本列表查看一个待试听候选')
        return ident

    def adopt_candidate(self):
        self.require_idle()
        if not self.resolve_draft('采用整个候选'):
            return
        self.stop()
        candidate_id = self._selected_candidate_id()
        if not messagebox.askyesno(
                self.t('采用整个候选'),
                self.t('将重新校验候选父版、当前修订、完整依赖组、范围、锁和 MIDI，并原子保存为新的采用版本。继续？'),
                parent=self.root):
            return
        self.session.adopt_candidate(candidate_id)
        self.refresh_view()
        self.message.set('整个候选已原子采用为新的工作版本；候选档案和旧工作版均保留。')

    def decide_candidate_groups(self):
        self.require_idle()
        if not self.resolve_draft('原子提交分组决定'):
            return
        self.stop()
        candidate_id = self._selected_candidate_id()
        if self.candidate_groups_final:
            raise ValueError('此候选的分组决定已经提交，不能补选或改选')
        groups = self.session.piece['candidate']['plan']['slot']['groups']
        selected = set(self.candidate_group_list.curselection())
        accepted = [group['id'] for index, group in enumerate(groups) if index in selected]
        rejected = [group['id'] for index, group in enumerate(groups) if index not in selected]
        summary = self.t('接受完整组：') + (', '.join(accepted) or self.t('无')) + '\n' + \
                  self.t('拒绝完整组：') + (', '.join(rejected) or self.t('无'))
        if not messagebox.askyesno(
                self.t('原子提交分组决定'),
                summary + '\n\n' + self.t(
                    '将重新校验候选父版、当前修订、全部依赖组、范围、锁、路由和 MIDI。决定提交后不可从同一候选再补选；继续？'),
                parent=self.root):
            return
        result = self.session.decide_candidate_groups(candidate_id, accepted)
        self.refresh_view()
        if accepted:
            self.message.set('已原子采用所选完整依赖组；拒绝组、候选、父版、反馈和历史均保留。')
        else:
            self.message.set('已明确拒绝候选的全部依赖组；工作版本未改变，决定和历史已保留。')

    def save_candidate_feedback(self):
        self.require_idle()
        if not self.resolve_draft('保存具体试听反馈'):
            return
        candidate_id = self._selected_candidate_id()
        verdict = {self.t('喜欢并保留'): 'keep', self.t('需要改进'): 'needs_changes',
                   self.t('不采用'): 'reject'}[self.feedback_verdict.get()]
        comment = self.feedback_comment.get().strip()
        if not comment:
            raise ValueError('请写下具体听感，例如位置、问题和希望怎样变化')
        start, end = self.interval()
        self.session.save_candidate_feedback(
            candidate_id, verdict, comment, {'start': start, 'end': end})
        self.refresh_view()
        self.feedback_comment.set('')
        self.message.set('试听反馈已保存并绑定候选、父版和选区；工作版本未改变。')

    def prepare_feedback_regeneration(self):
        self.require_idle()
        if not self.resolve_draft('用反馈准备下一批'):
            return
        candidate_id = self._selected_candidate_id()
        records = store.list_candidate_feedback(self.session.path, candidate_id)
        if not records:
            raise ValueError('请先保存一条具体试听反馈')
        from .candidate_adoption import regeneration_intent
        self.intent.set(regeneration_intent(self.session.piece, records[-1]))
        self.feedback_regeneration_pending = True
        self.session.refresh()
        self.refresh_view()
        self.message.set('已把反馈整理为可编辑的新创作要求；尚未联网或调用模型。请核对后再明确点击生成。')

    def export(self):
        if not self.resolve_draft('导出版本'):
            return
        path = filedialog.asksaveasfilename(title=self.t('输入一个尚不存在的导出文件夹名'), parent=self.root)
        if path:
            store.export_version(self.session.path, path, self.session.piece['version_id'])
            self.message.set('已导出 piece.json 和 version.mid：' + path)

    def export_musicxml(self):
        if not self.resolve_draft('导出 MusicXML'):
            return
        path = filedialog.asksaveasfilename(
            title=self.t('导出 MusicXML（不会补猜未知拍号、手别或声部）'),
            parent=self.root, defaultextension='.musicxml',
            filetypes=[(self.t('MusicXML 乐谱'), '*.musicxml')])
        if path:
            store.export_musicxml_version(
                self.session.path, path, self.session.piece['version_id'])
            self.message.set('已导出并往返核验 MusicXML：' + path)

    def _enable_sample_drop(self):
        if not getattr(self.root, 'sample_drop_available', False):
            detail = getattr(self.root, 'sample_drop_error', '')
            self.sample_status.set('系统文件拖放不可用；可使用“选择文件…”。仍只在本机登记，不转录、不上传：' + detail)
            return
        from tkinterdnd2 import COPY, DND_FILES
        self._drop_copy_action = COPY
        self.sample_drop_zone.drop_target_register(DND_FILES)
        self.sample_drop_zone.dnd_bind('<<DropEnter>>', self._sample_drop_enter)
        self.sample_drop_zone.dnd_bind('<<DropLeave>>', self._sample_drop_leave)
        self.sample_drop_zone.dnd_bind('<<Drop>>', self._sample_drop)

    def _sample_drop_enter(self, _event):
        self.sample_status.set('松开鼠标以在本机登记此文件；不会转录或上传。')
        return self._drop_copy_action

    def _sample_drop_leave(self, _event):
        self.sample_status.set('拖入一个 M4A、MP3、WAV、MID 或 MIDI；仅在本机登记，不转录、不上传。')
        return self._drop_copy_action

    def _sample_drop(self, event):
        paths = list(self.root.tk.splitlist(event.data))
        try:
            self.register_sample_paths(paths)
        except Exception as exc:
            self.sample_status.set('本地登记失败：' + str(exc))
        return self._drop_copy_action

    def choose_sample(self):
        path = filedialog.askopenfilename(
            title=self.t('选择要在本机登记的素材'), parent=self.root,
            filetypes=[(self.t('钢琴素材（M4A、MP3、WAV、MID、MIDI）'),
                        ' '.join('*' + suffix for suffix in SUPPORTED_EXTENSIONS)),
                       (self.t('所有文件'), '*.*')])
        if path:
            self.register_sample_paths([path])

    def register_sample_paths(self, paths):
        if len(paths) != 1:
            raise ValueError('每次只拖入一个文件')
        self.sample_status.set('正在本机计算哈希并登记；不会转录或上传…')
        self.root.update_idletasks()
        result = register_local_sample(paths[0])
        if result['status'] == 'already_registered':
            text = '已识别重复文件，复用现有本地样本：%s · 未转录、未上传' % result['local_path']
        else:
            text = '已在本机登记 %s：%s · 未转录、未上传' % (
                result['source_name'], result['local_path'])
        self.sample_status.set(text)
        self.message.set(text)
        return result

    def start_account_operation(self, operation):
        if self.account_job is not None:
            raise ValueError('账号操作正在进行；请等待或取消')
        if self.generation is not None:
            raise ValueError('正在生成；请等待结束或取消后再管理账号')
        if self.grid_job is not None:
            raise ValueError('正在识别节拍与拍号；请等待本机分析结束')
        if operation == 'logout' and not messagebox.askyesno(
                self.t('退出账号'),
                self.t('退出当前 ChatGPT 套餐账号？本机令牌会清除；若远程撤销失败，界面会如实提示。'),
                parent=self.root):
            return
        self.account_job = self.account_job_factory(
            operation, proxy=self.proxy.get().strip() or None)
        for button in self.account_buttons:
            button.configure(state='disabled')
        self.account_cancel_button.configure(state='normal')
        self.account_status.set({
            'status': '正在后台读取本机加密账号状态…',
            'login': '已打开系统浏览器，正在等待 ChatGPT 授权；可取消。',
            'reauthorize': '已打开系统浏览器，正在重新授权当前账号；可取消。',
            'models': '正在后台读取此 ChatGPT 套餐可用模型目录；不会调用模型。',
            'logout': '正在退出账号并尝试远程撤销授权…',
        }[operation])
        self.account_job.start()

    def cancel_account_operation(self):
        if self.account_job is not None:
            self.account_job.cancel()
            self.account_cancel_button.configure(state='disabled')
            self.account_status.set('已请求取消；正在等待当前安全步骤结束。')

    def poll_account_job(self):
        job = self.account_job
        if job is None:
            return
        for kind, value in job.drain():
            self.account_job = None
            job.thread.join()
            for button in self.account_buttons:
                button.configure(state='normal')
            self.account_cancel_button.configure(state='disabled')
            if kind == 'complete':
                state = value.get('state')
                if state == 'models_available':
                    rows = value.get('models', [])
                    self.account_models.set('当前套餐可用模型：' + (
                        '、'.join('%s（%s）' % (row['name'], row['id']) for row in rows)
                        if rows else '目录为空'))
                    self.account_status.set('模型目录检查完成；未发送作品、提示或推理请求。')
                elif state == 'authenticated':
                    self.account_status.set('已登录 ChatGPT 套餐账号：%s；模型目录尚待检查。' %
                                            (value.get('email') or '邮箱未提供'))
                    self.account_models.set('模型可用性尚未检查。')
                elif state == 'signed_out':
                    notice = value.get('notice')
                    self.account_status.set('已退出本机账号。' + ((' ' + notice) if notice else ' 远程撤销已确认。'))
                    self.account_models.set('模型可用性尚未检查。')
                else:
                    accounts = value.get('accounts', [])
                    active = value.get('active')
                    current = next((row for row in accounts if row.get('id') == active), None)
                    self.account_status.set(
                        '当前已登录 ChatGPT 套餐账号：%s。' % (current.get('email') or '邮箱未提供')
                        if current and current.get('signed_in') else
                        '当前未登录 ChatGPT 套餐账号。')
            else:
                self.account_status.set(('账号操作已取消：' if kind == 'cancelled' else '账号操作失败：') + value)
            if self.closing:
                self.close()
            break

    def poll(self):
        if self.closed:
            return
        self.root.after_cancel(self.poll_id)
        self.poll_generation()
        self.poll_grid_job()
        self.poll_account_job()
        self.climax_panel.poll()
        if self.closed:
            return
        try:
            if self.player:
                status = self.player.status()
                if self.loop_target and self.loop_enabled.get() and status['mode'] == 'stopped':
                    kind, piece, (start, end) = self.loop_target
                    if kind == 'midi':
                        self.player.play_piece(piece, start, end)
                    else:
                        offset = self.session.binding['start_seconds']
                        self.player.play_recording(self.recording_wav, start+offset, end+offset)
                    status = self.player.status()
                if self.playback_kind != 'none' and status['mode'] == 'playing':
                    position = piece_position(self.playback_kind, status['position_ms'], self.playback_start, self.session.binding['start_seconds'])
                    self.roll.set_cursor(position)
                else:
                    self.roll.set_cursor(None)
                source = ('原手机录音 · 原始音色' if self.playback_kind == 'recording' else
                          self.player.device_name + ' · Acoustic Grand Piano')
                self.display(self.playback_label, '%s · %s · 播放位置 %.2f 秒（软件/设备计时，非声音同步测量）' %
                    (source, status['mode'], status['position_ms']/1000))
            else:
                self.display(self.playback_label, '播放不可用：' + self.playback_error)
        except Exception as exc:
            self.loop_target = None
            self.display(self.playback_label, '播放状态错误：' + str(exc))
        self.poll_id = self.root.after(150, self.poll)

    def close(self):
        if self.closed:
            return
        if self.climax_panel.job is not None:
            self.climax_panel.cancel()
            self.climax_panel.status.set('正在取消后台编配；结束后可关闭窗口。')
            return
        if self.generation is None and self.grid_job is None and self.account_job is None and self.has_draft():
            try:
                if not self.resolve_draft('关闭窗口'):
                    return
            except Exception as exc:
                self.message.set('未保存的修改仍保留：' + str(exc))
                messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
                return
        if self.generation is not None:
            self.closing = True
            self.stop()
            self.cancel_generation()
            self.generation_status.set('正在取消并等待安全结束，随后关闭窗口。网络等待可能需60秒。')
            return
        if self.grid_job is not None:
            self.closing = True
            self.stop()
            self.grid_status.set('正在等待本机识别安全结束，随后关闭窗口。')
            return
        if self.account_job is not None:
            self.closing = True
            self.stop()
            self.cancel_account_operation()
            self.account_status.set('正在取消账号操作并等待安全结束，随后关闭窗口。')
            return
        self.closed = True
        self.root.after_cancel(self.poll_id)
        # Tcl owns trace callbacks independently of widget destruction. Remove
        # them on the UI thread so a later worker cannot collect an old window.
        for variable, trace in self.range_traces:
            variable.trace_remove('write', trace)
        self.range_traces.clear()
        self.i18n.bindings.clear()
        try:
            if self.player:
                self.player.close()
        finally:
            self.folder.cleanup()
            self.root.destroy()

    def play_comparison(self, side):
        if not self.resolve_draft('候选 A/B 对比'):
            return
        if self.compare_pair is None:
            raise ValueError('请先从版本列表查看一个候选')
        self.stop()
        self.session.refresh(self.compare_pair[side])
        self.refresh_view()
        self.play_midi()
        self.message.set(('A：候选生成时的基准' if side == 0 else 'B：所选候选（未采用）') + '，从同一选区起点播放')

    def require_idle(self):
        if self.generation is not None:
            raise ValueError('正在生成；请等待结束或取消后再修改项目')
        if self.grid_job is not None:
            raise ValueError('正在识别节拍与拍号；请等待本机分析结束')
        if self.account_job is not None:
            raise ValueError('账号操作正在进行；请等待或取消后再修改项目')

    def poll_grid_job(self):
        job = self.grid_job
        if job is None:
            return
        for kind, value in job.drain():
            self.grid_job = None
            job.thread.join()
            self.grid_button.configure(state='normal')
            if kind == 'complete':
                self._accept_grid_result(value)
                self.message.set('本机识别完成；候选尚未确认，也没有修改任何音符。')
            else:
                self.grid_status.set('识别未完成：' + value)
            if self.closing:
                self.close()
            break

    def use_melody_intent(self):
        self.require_idle()
        if messagebox.askyesno(self.t('应用旋律修整要求'),
                self.t('将替换当前创作要求为旋律与伴奏修整要求，继续？'), parent=self.root):
            self.intent.set(self.t(MELODY_INTENT))

    def start_generation(self, provider=None, output=None):
        from .generation_job import GenerationJob
        from .candidate_provider import ChatGPTProvider
        self.require_idle()
        if not self.resolve_draft('启动 AI 生成'):
            return
        self.session._current()
        if 'protection' not in self.session.piece:
            raise ValueError('请先保存编辑范围和锁，再生成候选')
        intent = self.intent.get().strip()
        if not intent:
            raise ValueError('请填写创作要求')
        if self.feedback_regeneration_pending and not messagebox.askyesno(
                self.t('反馈再生成需要新的外传确认'),
                self.t('这会发起一次新的模型请求，发送当前工作版的派生音符、分析、范围、锁、创作要求和你保存的文字反馈；不会发送原录音。旧调用许可不会复用。确认本次发送？'),
                parent=self.root):
            return
        self.stop()
        output = Path(output) if output else Path(self.session.path).resolve().parent / ('generation-'+uuid.uuid4().hex)
        self.generation = GenerationJob(self.session.path, intent, self.session.revision, output,
            provider=provider or ChatGPTProvider(proxy=self.proxy.get().strip() or None))
        self.generate_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        self.generation_status.set('正在读取基准与准备请求…')
        self.generation.start()
        self.feedback_regeneration_pending = False

    def cancel_generation(self):
        if self.generation is not None:
            self.generation.cancelled.set()
            self.cancel_button.configure(state='disabled')
            self.generation_status.set('已请求取消；等待网络读取或校验结束，未提交结果不会写入项目。')

    def poll_generation(self):
        job = self.generation
        if job is None:
            return
        for kind, value in job.drain():
            if kind == 'progress':
                if not job.cancelled.is_set():
                    self.generation_status.set(value)
                continue
            self.generation = None
            job.thread.join()  # Terminal event is the worker's final operation.
            self.generate_button.configure(state='normal')
            self.cancel_button.configure(state='disabled')
            if kind == 'complete':
                summary = '; '.join('%s: %s%s' % (s['strategy'], s['status'],
                    ' ('+s.get('reason', '')+')' if s.get('reason') else '') for s in value['slots'])
                self.generation_status.set(value['status'] + ' · ' + summary)
                if not self.closing:
                    try:
                        self.reload()
                        self.message.set('生成结果已保存；请从版本列表选择候选试听。工作版未被替换。')
                    except Exception as error:
                        self.message.set('生成已保存，但刷新失败：' + str(error))
            else:
                self.generation_status.set(('已取消' if kind == 'cancelled' else '生成失败') + '：' + value)
            if self.closing:
                self.close()
            break


def launch(project=None):
    root = create_root()
    current = {}

    def open_project(path):
        current['window'] = ReviewWindow(root, path)

    try:
        current['window'] = ReviewWindow(root, project) if project else HomeWindow(root, open_project)
    except Exception:
        root.destroy()
        raise
    root.mainloop()
