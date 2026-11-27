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


# Configure muse style.
def configure_muse_style(root):
    """Keep the original theme entry point while sharing Muse styling."""
    return _configure_muse_style(root)


# Create root.
def create_root():
    # Keep Tk geometry and Windows physical screenshot coordinates consistent.
    import os
    # Handle the case where os.name == 'nt'.
    if os.name == 'nt':
        import ctypes
        # Set process dpiaware on user32.
        ctypes.windll.user32.SetProcessDPIAware()
    # Use tk on tk to compute root.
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
        # Normalize sample drop error to text.
        root.sample_drop_error = str(exc)
    # Keep a predictable logical scale so the larger controls remain legible.
    root.tk.call('tk', 'scaling', 4/3)
    from tkinter import font
    # Process name from ('TkDefaultFont', 'TkTextFont', 'TkMenuFont').
    for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont'):
        # Configure.
        font.nametofont(name).configure(family='Segoe UI', size=14)
    # Configure.
    font.nametofont('TkHeadingFont').configure(family='Segoe UI Semibold', size=16)
    # Configure.
    font.nametofont('TkFixedFont').configure(family='Consolas', size=12)
    # Configure muse style.
    configure_muse_style(root)
    return root


def note_edit_dialog(parent, note, translate=lambda value: value):
    """Return exact note fields from a modal editor, or ``None`` on cancel."""
    # Use toplevel on tk to compute window.
    window = tk.Toplevel(parent)
    # Title on window.
    window.title(translate('精确编辑音符'))
    # Transient on window.
    window.transient(parent)
    # Resizable on window.
    window.resizable(False, False)
    # Index the selected entries as values.
    values = {key: tk.StringVar(window, value=str(note[key]))
              for key in ('pitch', 'start', 'end', 'velocity')}
    result = {}
    # Use frame on ttk to compute body.
    body = ttk.Frame(window, padding=12)
    # Pack on body.
    body.pack(fill='both', expand=True)
    # Grid.
    ttk.Label(body, text=translate('音符 ID：') + note['id']).grid(
        row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
    # Process each row, field, label.
    for row, (field, label) in enumerate((('pitch', 'MIDI 音高'), ('start', '起音 秒'),
                                          ('end', '结束 秒'), ('velocity', '力度')), 1):
        # Grid.
        ttk.Label(body, text=translate(label)).grid(row=row, column=0, sticky='e', padx=(0, 8), pady=3)
        # Grid.
        ttk.Entry(body, textvariable=values[field], width=18,
                  style='Muse.Metric.TEntry' if field in ('start', 'end') else 'TEntry'
                  ).grid(row=row, column=1, sticky='ew', pady=3)
    # Grid.
    ttk.Label(body, text=translate('力度拖动')).grid(row=5, column=0, sticky='e', padx=(0, 8), pady=3)
    # Grid.
    ttk.Scale(body, from_=1, to=127, variable=values['velocity'], orient='horizontal').grid(
        row=5, column=1, sticky='ew', pady=3)
    # Use string var on tk to compute error.
    error = tk.StringVar(window)
    # Grid.
    ttk.Label(body, textvariable=error, foreground='#b42318', wraplength=300).grid(
        row=6, column=0, columnspan=2, sticky='w', pady=(5, 0))

    # Save.
    def save():
        try:
            # Snapshot changes as a dict.
            changes = dict(pitch=int(values['pitch'].get()), start=float(values['start'].get()),
                           end=float(values['end'].get()), velocity=int(float(values['velocity'].get())))
            if not 0 <= changes['pitch'] <= 127 or not 1 <= changes['velocity'] <= 127:
                raise ValueError(translate('音高须为 0–127，力度须为 1–127。'))
            # Reject this input when changes['start'] < 0 or changes['end'] <= changes['start'].
            if changes['start'] < 0 or changes['end'] <= changes['start']:
                raise ValueError(translate('起音须不小于 0，结束时间须晚于起音。'))
            result['changes'] = changes
            # Destroy on window.
            window.destroy()
        except ValueError as exc:
            # Set on error.
            error.set(str(exc))

    # Use frame on ttk to compute controls.
    controls = ttk.Frame(body)
    # Grid on controls.
    controls.grid(row=7, column=0, columnspan=2, sticky='e', pady=(10, 0))
    # Pack.
    ttk.Button(controls, text=translate('取消'), command=window.destroy).pack(side='right', padx=(6, 0))
    # Pack.
    ttk.Button(controls, text=translate('加入修改草稿'), command=save).pack(side='right')
    # Protocol on window.
    window.protocol('WM_DELETE_WINDOW', window.destroy)
    # Bind on window.
    window.bind('<Return>', lambda _event: save())
    # Bind on window.
    window.bind('<Escape>', lambda _event: window.destroy())
    # Grab set on window.
    window.grab_set()
    # Update idletasks on window.
    window.update_idletasks()
    # Geometry on window.
    window.geometry('+%d+%d' % (parent.winfo_rootx()+80, parent.winfo_rooty()+80))
    # Wait window on window.
    window.wait_window()
    return result.get('changes')


# Group the state and operations for home window.
class HomeWindow:
    """Cold-start desktop home for opening a project or importing local audio."""
    # Set up the home window state and dependencies.
    def __init__(self, root, project_opener, job_factory=ImportJob,
                 language=None, settings_path=SETTINGS):
        self.root = root
        self.project_opener = project_opener
        self.job_factory = job_factory
        self.settings_path = settings_path
        # Use language to compute i18n.
        self.i18n = Language(language or 'en')
        # Bind on i18n.
        self.i18n.bind('home-title', root.title, 'Muse · 开始')
        # Use string var on tk to compute language choice.
        self.language_choice = tk.StringVar(
            root, value=next(key for key, value in LABELS.items() if value == self.i18n.language))
        self.sample = None
        self.sample_result = None
        self.job = None
        self.closing = False
        self.closed = False
        # Use backend statuses to compute backends.
        self.backends = backend_statuses()
        # Collect the selected entries as available.
        available = [row['name'] for row in self.backends if row['available']]
        # Use string var on tk to compute backend.
        self.backend = tk.StringVar(root, value=available[0] if available else '')
        # Use string var on tk to compute project path.
        self.project_path = tk.StringVar(root)
        # Use variable on i18n to compute sample status.
        self.sample_status = self.i18n.variable(
            root, '拖入一个 M4A、MP3 或 WAV；素材只在本机登记，不上传。')
        # Use variable on i18n to compute import status.
        self.import_status = self.i18n.variable(root, '请选择或拖入一段本地钢琴录音。')
        # Use variable on i18n to compute installation status.
        self.installation_status = self.i18n.variable(
            root, '尚未在界面内检查本机安装；启动器已执行离线启动检查。不会在线检查更新。')
        # Build.
        self._build()
        # Widgets on i18n.
        self.i18n.widgets(root)
        # Refresh backend status.
        self._refresh_backend_status()
        # Protocol on root.
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        # Use after on root to compute poll id.
        self.poll_id = self.root.after(150, self.poll_import)

    # Build.
    def _build(self):
        # Take the smallest value for width.
        width = min(1360, self.root.winfo_screenwidth()-24)
        # Take the smallest value for height.
        height = min(920, self.root.winfo_screenheight()-48)
        # Geometry on root.
        self.root.geometry('%dx%d+12+24' % (width, height))
        # Minsize on root.
        self.root.minsize(min(1040, width), min(700, height))
        # Use frame on ttk to compute shell.
        shell = ttk.Frame(self.root)
        # Pack on shell.
        shell.pack(fill='both', expand=True)
        # Use frame on ttk to compute sidebar.
        sidebar = ttk.Frame(shell, style='Muse.Sidebar.TFrame', padding=(24, 28))
        # Pack on sidebar.
        sidebar.pack(side='left', fill='y')
        # Configure on sidebar.
        sidebar.configure(width=260)
        # Pack propagate on sidebar.
        sidebar.pack_propagate(False)
        # Pack.
        ttk.Label(sidebar, text='Muse', background=COLORS['sidebar'],
                  font=('Segoe UI Semibold', 28)).pack(anchor='w')
        # Pack.
        ttk.Label(sidebar, text='PIANO WORKSPACE', background=COLORS['sidebar'],
                  foreground=COLORS['subtle'], font=('Segoe UI Semibold', 11)).pack(
                      anchor='w', pady=(4, 26))
        # Pack.
        ttk.Label(sidebar, text='本地创作空间', background=COLORS['sidebar'],
                  foreground=COLORS['muted'], wraplength=196).pack(anchor='w')
        # Use frame on ttk to compute body.
        body = ttk.Frame(shell, padding=(36, 28))
        # Pack on body.
        body.pack(side='left', fill='both', expand=True)
        # Use frame on ttk to compute header.
        header = ttk.Frame(body)
        # Pack on header.
        header.pack(fill='x')
        # Use frame on ttk to compute heading.
        heading = ttk.Frame(header)
        # Pack on heading.
        heading.pack(side='left', fill='x', expand=True)
        # Pack.
        ttk.Label(heading, text='开始使用 Muse',
                  font=('Segoe UI Semibold', 24)).pack(side='left')
        # Pack.
        ttk.Label(heading, text='打开项目，或从本地录音开始创作。',
                  style='Muse.Muted.TLabel').pack(anchor='w', pady=(4, 0))
        # Pack.
        ttk.Button(header, text='打开项目…', style='Muse.Accent.TButton',
                   command=self.action(self.open_existing)).pack(side='right', padx=(18, 0))

        # Use frame on ttk to compute content.
        content = ttk.Frame(body)
        # Pack on content.
        content.pack(fill='both', expand=True, pady=(24, 18))
        # Columnconfigure on content.
        content.columnconfigure(0, weight=1, uniform='start-cards')
        # Columnconfigure on content.
        content.columnconfigure(1, weight=1, uniform='start-cards')
        # Rowconfigure on content.
        content.rowconfigure(0, weight=1)

        # Use label frame on ttk to compute sample.
        sample = ttk.LabelFrame(content, text='导入新素材 · 拖放或选择文件')
        # Grid on sample.
        sample.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        # Use drop zone to compute sample drop zone.
        self.sample_drop_zone = DropZone(sample, self.sample_status, height=180)
        # Pack on sample drop zone.
        self.sample_drop_zone.pack(fill='both', expand=True, pady=(4, 14))
        # Pack.
        ttk.Button(sample, text='选择录音…', style='Muse.Accent.TButton',
                   command=self.action(self.choose_sample)).pack(anchor='e', pady=(0, 2))
        # Enable sample drop.
        self._enable_sample_drop()

        # Use label frame on ttk to compute options.
        options = ttk.LabelFrame(content, text='转录与项目')
        # Grid on options.
        options.grid(row=0, column=1, sticky='nsew', padx=(12, 0))
        # Use frame on ttk to compute installation.
        installation = ttk.Frame(options)
        # Pack on installation.
        installation.pack(fill='x', pady=(0, 14))
        # Pack.
        ttk.Button(installation, text='检查本机安装',
                   command=self.action(self.check_installation)).pack(anchor='w')
        # Pack.
        ttk.Label(options, textvariable=self.installation_status,
                  wraplength=500, style='Muse.Muted.TLabel').pack(
                      anchor='w', fill='x', pady=(0, 12))
        # Use frame on ttk to compute backend line.
        backend_line = ttk.Frame(options)
        # Pack on backend line.
        backend_line.pack(fill='x')
        # Pack.
        ttk.Label(backend_line, text='转录方式').pack(side='left')
        # Use combobox on ttk to compute backend box.
        self.backend_box = ttk.Combobox(
            backend_line, textvariable=self.backend,
            values=[row['name'] for row in self.backends if row['available']],
            state='readonly', width=18)
        # Pack on backend box.
        self.backend_box.pack(side='right', fill='x', expand=True, padx=(12, 0))
        # Use label on ttk to compute backend label.
        self.backend_label = ttk.Label(
            options, wraplength=500, style='Muse.Muted.TLabel')
        # Pack on backend label.
        self.backend_label.pack(anchor='w', fill='x', pady=(8, 14))
        # Use frame on ttk to compute project line.
        project_line = ttk.Frame(options)
        # Pack on project line.
        project_line.pack(fill='x')
        # Pack.
        ttk.Label(project_line, text='项目文件').pack(anchor='w')
        # Pack.
        ttk.Entry(options, textvariable=self.project_path).pack(fill='x', pady=(6, 8))
        # Pack.
        ttk.Button(options, text='选择保存位置…',
                   command=self.action(self.choose_project_path)).pack(anchor='e')

        # Use frame on ttk to compute controls.
        controls = ttk.Frame(body)
        # Pack on controls.
        controls.pack(fill='x')
        # Use button on ttk to compute start button.
        self.start_button = ttk.Button(controls, text='开始转录并创建项目',
                                       style='Muse.Accent.TButton',
                                       command=self.action(self.start_import), state='disabled')
        # Pack on start button.
        self.start_button.pack(side='left')
        # Use button on ttk to compute cancel button.
        self.cancel_button = ttk.Button(controls, text='取消', command=self.cancel_import, state='disabled')
        # Pack on cancel button.
        self.cancel_button.pack(side='left', padx=(12, 0))
        # Use progressbar on ttk to compute progress.
        self.progress = ttk.Progressbar(body, mode='indeterminate')
        # Pack on progress.
        self.progress.pack(fill='x', pady=(10, 10))
        # Pack.
        ttk.Label(body, textvariable=self.import_status, wraplength=900,
                  style='Muse.Muted.TLabel').pack(anchor='w', pady=(0, 4))
        # Pack.
        ttk.Label(body, text='源文件保持只读；失败或取消不会留下可打开的半成品项目。',
                  wraplength=900, style='Muse.Muted.TLabel').pack(anchor='w')

    def action(self, function):
        def guarded():
            try:
                # Function.
                function()
            except Exception as exc:
                # Set on import status.
                self.import_status.set('操作未完成：' + str(exc))
                # Showerror on messagebox.
                messagebox.showerror(self.i18n.text('操作未完成'), str(exc), parent=self.root)
        return guarded

    # Set language.
    def set_language(self, language):
        # Set on i18n.
        self.i18n.set(language)
        # Set on language choice.
        self.language_choice.set(next(key for key, value in LABELS.items() if value == language))
        try:
            # Save language.
            save_language(language, self.settings_path)
        except OSError:
            # Set on import status.
            self.import_status.set('语言已切换，但无法保存偏好；下次启动可能恢复默认语言。')
        # Refresh backend status.
        self._refresh_backend_status()

    # Refresh backend status.
    def _refresh_backend_status(self):
        rows = []
        # Process row from self.backends.
        for row in self.backends:
            # Choose state based on row['available'].
            state = '可用' if row['available'] else '不可用'
            # Collect this entry in rows.
            rows.append(row['name'] + self.i18n.text('：') + self.i18n.text(state) +
                        ' · ' + self.i18n.text(row['detail']))
        # Configure on backend label.
        self.backend_label.configure(text=self.i18n.text('；').join(rows))

    def _enable_sample_drop(self):
        # Handle the case where not getattr(self.root, 'sample_drop_available', False).
        if not getattr(self.root, 'sample_drop_available', False):
            # Set on sample status.
            self.sample_status.set('系统文件拖放不可用；请使用“选择录音…”。素材仍只在本机登记：' +
                                   getattr(self.root, 'sample_drop_error', ''))
            return
        from tkinterdnd2 import COPY, DND_FILES
        self._drop_copy_action = COPY
        # Drop target register on sample drop zone.
        self.sample_drop_zone.drop_target_register(DND_FILES)
        # Dnd bind on sample drop zone.
        self.sample_drop_zone.dnd_bind('<<Drop>>', self._sample_drop)

    def _sample_drop(self, event):
        try:
            # Register sample paths.
            self.register_sample_paths(list(self.root.tk.splitlist(event.data)))
        except Exception as exc:
            # Set on sample status.
            self.sample_status.set('本地登记失败：' + str(exc))
        return self._drop_copy_action

    # Choose sample.
    def choose_sample(self):
        # Use askopenfilename on filedialog to compute path.
        path = filedialog.askopenfilename(
            title=self.i18n.text('选择要在本机登记的素材'), parent=self.root,
            filetypes=[(self.i18n.text('钢琴素材（M4A、MP3、WAV、MID、MIDI）'),
                        ' '.join('*' + suffix for suffix in SUPPORTED_EXTENSIONS)),
                       (self.i18n.text('所有文件'), '*.*')])
        # Handle the case where path.
        if path:
            # Register sample paths.
            self.register_sample_paths([path])

    def register_sample_paths(self, paths):
        # Use the available job.
        if self.job is not None:
            raise ValueError('正在导入；请等待结束或先取消')
        # Reject this input when len(paths) != 1.
        if len(paths) != 1:
            raise ValueError('每次只拖入一个文件')
        # Set on sample status.
        self.sample_status.set('正在本机计算哈希并登记；不会转录或上传…')
        # Update idletasks on root.
        self.root.update_idletasks()
        # Use register local sample to compute result.
        result = register_local_sample(paths[0])
        self.sample_result = result
        # Use path to compute sample.
        self.sample = Path(result['local_path'])
        # Handle the case where self.sample.suffix.lower() not in AUDIO_EXTENSIONS.
        if self.sample.suffix.lower() not in AUDIO_EXTENSIONS:
            # Set on sample status.
            self.sample_status.set('已在本机登记；MID/MIDI 桌面建档尚未开放，不会假装进行转录。')
            # Set on import status.
            self.import_status.set('请选择 M4A、MP3 或 WAV 录音来创建项目。')
            # Configure on start button.
            self.start_button.configure(state='disabled')
            return result
        # Choose template based on result['status'] == 'already_registered'.
        template = ('已识别重复文件，复用现有本地样本：%s · 未上传'
                    if result['status'] == 'already_registered'
                    else '已在本机登记 %s · 未上传')
        # Set on sample status.
        self.sample_status.set(template % self.sample)
        # Use strip to compute stem.
        stem = re.sub(r'[^\w.-]+', '-', Path(result['source_name']).stem, flags=re.UNICODE).strip('.-')
        stem = stem or 'piano-project'
        from .windows_data import data_path
        # Use data path to compute target root.
        target_root = data_path('work/user-projects')
        # Divide to calculate base.
        base = target_root / ('%s-%s.piano' % (stem, result['sha256'][:8]))
        target, number = base, 2
        # Keep processing while target.exists().
        while target.exists():
            # Use with name on base to compute target.
            target = base.with_name(base.stem + '-%d.piano' % number)
            number += 1
        # Set on project path.
        self.project_path.set(str(target))
        # Handle the case where self.backend.get().
        if self.backend.get():
            # Configure on start button.
            self.start_button.configure(state='normal')
            # Set on import status.
            self.import_status.set('请选择转录方式和保存位置，然后开始。')
        else:
            # Set on import status.
            self.import_status.set('本机没有可用的转录后端。')
        return result

    # Choose project path.
    def choose_project_path(self):
        # Choose current based on self.project_path.get().
        current = Path(self.project_path.get()) if self.project_path.get() else Path('new-project.piano')
        # Use asksaveasfilename on filedialog to compute path.
        path = filedialog.asksaveasfilename(
            title=self.i18n.text('选择新项目保存位置'), parent=self.root,
            defaultextension='.piano', initialfile=current.name,
            initialdir=str(current.parent) if current.parent.exists() else None,
            filetypes=[(self.i18n.text('钢琴项目'), '*.piano')])
        # Handle the case where path.
        if path:
            # Set on project path.
            self.project_path.set(path)

    # Open existing.
    def open_existing(self):
        # Use askopenfilename on filedialog to compute path.
        path = filedialog.askopenfilename(
            title=self.i18n.text('打开本地钢琴项目'), parent=self.root,
            filetypes=[(self.i18n.text('钢琴项目'), '*.piano')])
        # Handle the case where path.
        if path:
            # Inspect project on store.
            store.inspect_project(path)
            # Transition.
            self._transition(path)

    # Check installation.
    def check_installation(self):
        from .desktop_diagnostics import diagnose
        # Use diagnose to compute result.
        result = diagnose()
        # Collect the selected entries as available.
        available = [row['id'] for row in result['backends'] if row['available']]
        # Handle the case where result['state'] == 'ready'.
        if result['state'] == 'ready':
            # Set on installation status.
            self.installation_status.set(
                '本机安装完整 · 版本 %s · 可用转录：%s。启动与检查均未联网；程序更新只通过手动替换完整发布包。' %
                (result['app_version'], '、'.join(available) or '无'))
        else:
            # Collect the selected entries as failed.
            failed = [row['label'] for row in result['checks']
                      if row['status'] == 'failed' and row['severity'] == 'error']
            # Set on installation status.
            self.installation_status.set(
                '需要修复：%s。请关闭程序并双击“诊断钢琴创作助手.vbs”，再运行安装或修复入口。' %
                '、'.join(failed))
        return result

    # Start import.
    def start_import(self):
        # Use the available job.
        if self.job is not None:
            raise ValueError('导入任务已经在运行')
        # Handle a missing sample.
        if self.sample is None:
            raise ValueError('请先选择一段本地录音')
        # Use strip to compute project.
        project = self.project_path.get().strip()
        # Reject this input when no project.
        if not project:
            raise ValueError('请选择项目保存位置')
        # Prepare job for this step.
        self.job = self.job_factory(self.sample, self.backend.get(), project)
        try:
            # Start on job.
            self.job.start()
        except Exception:
            self.job = None
            raise
        # Configure on start button.
        self.start_button.configure(state='disabled')
        # Configure on cancel button.
        self.cancel_button.configure(state='normal')
        # Start on progress.
        self.progress.start(12)
        # Set on import status.
        self.import_status.set('正在后台准备本地转录；界面仍可响应。')

    def cancel_import(self):
        # Use the available job.
        if self.job is not None:
            # Cancel on job.
            self.job.cancel()
            # Configure on cancel button.
            self.cancel_button.configure(state='disabled')
            # Set on import status.
            self.import_status.set('已请求取消；正在安全停止后台任务并清理临时文件。')

    def poll_import(self):
        # Exit early when self.closed.
        if self.closed:
            return
        # After cancel on root.
        self.root.after_cancel(self.poll_id)
        job = self.job
        # Use the available job.
        if job is not None:
            # Process kind, value from job.drain().
            for kind, value in job.drain():
                # Handle the case where kind == 'progress'.
                if kind == 'progress':
                    # Set on import status.
                    self.import_status.set(value)
                    continue
                self.job = None
                # Join on thread.
                job.thread.join()
                # Stop on progress.
                self.progress.stop()
                # Configure on start button.
                self.start_button.configure(state='normal' if self.sample and self.backend.get() else 'disabled')
                # Configure on cancel button.
                self.cancel_button.configure(state='disabled')
                # Handle the case where kind == 'complete'.
                if kind == 'complete':
                    # Set on import status.
                    self.import_status.set('项目已创建，正在打开…')
                    # Handle the case where self.closing.
                    if self.closing:
                        # Destroy root.
                        self._destroy_root()
                    else:
                        # Transition.
                        self._transition(value['project'])
                    return
                # Set on import status.
                self.import_status.set(('已取消：' if kind == 'cancelled' else '导入失败：') + value)
                # Handle the case where self.closing.
                if self.closing:
                    # Destroy root.
                    self._destroy_root()
                    return
                break
        # Use after on root to compute poll id.
        self.poll_id = self.root.after(150, self.poll_import)

    def _transition(self, project):
        # After cancel on root.
        self.root.after_cancel(self.poll_id)
        # Clear on bindings.
        self.i18n.bindings.clear()
        # Process child from self.root.winfo_children().
        for child in self.root.winfo_children():
            # Destroy on child.
            child.destroy()
        self.closed = True
        # Project opener.
        self.project_opener(project)

    def _destroy_root(self):
        # Exit early when self.closed.
        if self.closed:
            return
        self.closed = True
        # After cancel on root.
        self.root.after_cancel(self.poll_id)
        # Clear on bindings.
        self.i18n.bindings.clear()
        # Destroy on root.
        self.root.destroy()

    # Close.
    def close(self):
        # Exit early when self.closed.
        if self.closed:
            return
        # Use the available job.
        if self.job is not None:
            self.closing = True
            # Cancel import.
            self.cancel_import()
            return
        # Destroy root.
        self._destroy_root()


# Group the state and operations for review window.
class ReviewWindow:
    # Set up the review window state and dependencies.
    def __init__(self, root, project, player_factory=WindowsPlayer, language=None, settings_path=SETTINGS,
                 account_job_factory=AccountJob):
        self.root = root
        self.settings_path = settings_path
        # Use language to compute i18n.
        self.i18n = Language(language or 'en')
        # Use string var on tk to compute language choice.
        self.language_choice = tk.StringVar(root, value=next(k for k, v in LABELS.items() if v == self.i18n.language))
        # Bind on i18n.
        self.i18n.bind('title', root.title, 'Muse · 录音核对')
        # Take the smallest value for width.
        width = min(1500, root.winfo_screenwidth()-60)
        # Take the smallest value for height.
        height = min(980, root.winfo_screenheight()-80)
        # Geometry on root.
        self.root.geometry('%dx%d+30+30' % (width, height))
        # Minsize on root.
        self.root.minsize(min(1240, width), min(820, height))
        # Use review session to compute session.
        self.session = ReviewSession(project)
        # Use temporary directory on tempfile to compute folder.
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
        # Use boolean var on tk to compute loop enabled.
        self.loop_enabled = tk.BooleanVar(value=False)
        # Use string var on tk to compute intent.
        self.intent = tk.StringVar(value='保留可辨认的旋律动机、演奏感和有效原意，判断伴奏是否支持旋律及乐句发展。可保留和声而调整织体、节奏、音区或留白，也可适度改善和声；难度接近原版，不为变化而变化，原版合适时请明确建议保留。')
        # Use string var on tk to compute proxy.
        self.proxy = tk.StringVar()
        # Use variable on i18n to compute generation status.
        self.generation_status = self.i18n.variable(root, '从当前工作版本生成；请先保存范围和锁。')
        # Use variable on i18n to compute account status.
        self.account_status = self.i18n.variable(
            root, '尚未检查 ChatGPT 套餐账号；不会自动联网、刷新令牌或调用模型。')
        # Use variable on i18n to compute account models.
        self.account_models = self.i18n.variable(root, '模型可用性尚未检查。')
        # Use variable on i18n to compute feedback verdict.
        self.feedback_verdict = self.i18n.variable(root, '需要改进')
        # Use string var on tk to compute feedback comment.
        self.feedback_comment = tk.StringVar(root)
        # Use variable on i18n to compute feedback status.
        self.feedback_status = self.i18n.variable(
            root, '选择一个候选试听后，可保存具体反馈或采用整个候选。')
        self.feedback_regeneration_pending = False
        self.candidate_groups_final = False
        # Use variable on i18n to compute grid status.
        self.grid_status = self.i18n.variable(
            root, '尚未识别。候选只作听辨参考，不会自动修改音符或确认拍号。')
        # Use string var on tk to compute grid choice.
        self.grid_choice = tk.StringVar(root)
        # Use string var on tk to compute grid bpm.
        self.grid_bpm = tk.StringVar(root, value='120')
        # Use string var on tk to compute grid origin.
        self.grid_origin = tk.StringVar(root, value='0')
        # Use string var on tk to compute grid numerator.
        self.grid_numerator = tk.StringVar(root, value='3')
        # Use string var on tk to compute grid denominator.
        self.grid_denominator = tk.StringVar(root, value='4')
        # Use string var on tk to compute grid pickup.
        self.grid_pickup = tk.StringVar(root, value='0')
        try:
            # Prepare player for this step.
            self.player = player_factory()
        except Exception as exc:
            # Normalize playback error to text.
            self.playback_error = str(exc)
        # Use variable on i18n to compute message.
        self.message = self.i18n.variable(root, '已打开项目；请选择片段，先听原录音，再对照钢琴 MIDI。')
        # Use variable on i18n to compute overview.
        self.overview = self.i18n.variable(root)
        # Use string var on tk to compute version.
        self.version = tk.StringVar()
        # Use string var on tk to compute start.
        self.start = tk.StringVar(value='0')
        # Use string var on tk to compute end.
        self.end = tk.StringVar(value=str(self.session.piece['duration_seconds']))
        # Collect the selected entries as range traces.
        self.range_traces = [(variable, variable.trace_add('write',
            lambda *_: self.stop() if self.loop_target else None)) for variable in (self.start, self.end)]
        # Use string var on tk to compute mode.
        self.mode = tk.StringVar(value='Strict')
        # Use string var on tk to compute allowed start.
        self.allowed_start = tk.StringVar(value='0')
        # Use string var on tk to compute allowed end.
        self.allowed_end = tk.StringVar(value=self.end.get())
        # Index the selected entries as fields.
        self.fields = {k: tk.StringVar() for k in ('pitch', 'start', 'end', 'velocity')}
        # Use string var on tk to compute reason.
        self.reason = tk.StringVar(value='听辨核对修正')
        # Use string var on tk to compute reviewer.
        self.reviewer = tk.StringVar(value='本机用户')
        # Use string var on tk to compute problem.
        self.problem = tk.StringVar()
        self.draft_base = None
        self.draft_piece = None
        self.draft_reasons = {}
        # Use variable on i18n to compute draft status.
        self.draft_status = self.i18n.variable(root, '没有未保存的音符修改。')
        # Use variable on i18n to compute location.
        self.location = self.i18n.variable(root, '点击音符或拖框选片段，再描述问题。')
        # Use variable on i18n to compute sample status.
        self.sample_status = self.i18n.variable(
            root, '拖入一个 M4A、MP3、WAV、MID 或 MIDI；仅在本机登记，不转录、不上传。')
        # Collect the selected entries as default entries.
        self.default_entries = [(v, v.get()) for v in (self.intent, self.reason, self.reviewer)]
        # Build.
        self._build()
        # Widgets on i18n.
        self.i18n.widgets(self.root)
        # Translate defaults.
        self._translate_defaults()
        # Refresh view.
        self.refresh_view()
        # Protocol on root.
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        # Use after on root to compute poll id.
        self.poll_id = self.root.after(150, self.poll)

    def action(self, function):
        def guarded():
            try:
                # Set on message.
                self.message.set('处理中…')
                # Update idletasks on root.
                self.root.update_idletasks()
                # Function.
                function()
            except Exception as exc:
                # Set on message.
                self.message.set('操作未完成：' + str(exc))
                # Showerror on messagebox.
                messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
        return guarded

    def t(self, text):
        return self.i18n.text(text)

    def display(self, widget, source):
        # Bind on i18n.
        self.i18n.bind((str(widget), 'text'), lambda text: widget.configure(text=text), source)

    def _translate_defaults(self):
        # Process variable, source from self.default_entries.
        for variable, source in self.default_entries:
            # Handle the case where variable.get() in (source, EN.get(source)).
            if variable.get() in (source, EN.get(source)):
                # Set on variable.
                variable.set(self.t(source))

    # Set language.
    def set_language(self, language):
        # Set on i18n.
        self.i18n.set(language)
        # Set on language choice.
        self.language_choice.set(next(k for k, v in LABELS.items() if v == language))
        # Configure on feedback verdict box.
        self.feedback_verdict_box.configure(
            values=[self.t(value) for value in ('喜欢并保留', '需要改进', '不采用')])
        # Set language on climax panel.
        self.climax_panel.set_language()
        # Translate defaults.
        self._translate_defaults()
        # Refresh candidate.
        self._refresh_candidate()
        # Refresh marks and flags.
        self._refresh_marks_and_flags()
        # Use protected ids to compute locks.
        locks = protected_ids(self.session.piece)
        # Process ident from self.notes.get_children().
        for ident in self.notes.get_children():
            # Set on notes.
            self.notes.set(ident, 'locked', self.t('锁') if ident in locks else '')
        # Refresh analysis view.
        self._refresh_analysis_view()
        # Language is a local UI preference, never a project revision.
        try:
            # Save language.
            save_language(language, self.settings_path)
        except OSError:
            # Set on message.
            self.message.set(self.t('语言已切换，但无法保存偏好；下次启动可能恢复默认语言。'))

    def button(self, parent, text, function):
        # Pack.
        ttk.Button(parent, text=text, command=self.action(function)).pack(
            side='left', padx=5, pady=4)

    # Build.
    def _build(self):
        # Use frame on ttk to compute shell.
        shell = ttk.Frame(self.root)
        # Pack on shell.
        shell.pack(fill='both', expand=True)
        # Use frame on ttk to compute sidebar.
        self.sidebar = ttk.Frame(shell, style='Muse.Sidebar.TFrame', padding=(18, 26))
        # Pack on sidebar.
        self.sidebar.pack(side='left', fill='y')
        # Configure on sidebar.
        self.sidebar.configure(width=280)
        # Pack propagate on sidebar.
        self.sidebar.pack_propagate(False)
        # Pack.
        ttk.Label(self.sidebar, text='Muse', background=COLORS['sidebar'],
                  font=('Segoe UI Semibold', 30)).pack(anchor='w')
        # Pack.
        ttk.Label(self.sidebar, text='PIANO WORKSPACE', background=COLORS['sidebar'],
                  foreground=COLORS['subtle'], font=('Segoe UI Semibold', 11)).pack(
                      anchor='w', pady=(3, 26))
        # Use frame on ttk to compute sidebar navigation.
        self.sidebar_navigation = ttk.Frame(self.sidebar, style='Muse.Sidebar.TFrame')
        # Pack on sidebar navigation.
        self.sidebar_navigation.pack(fill='both', expand=True)
        # Use frame on ttk to compute workspace.
        workspace = ttk.Frame(shell, padding=(20, 14))
        # Pack on workspace.
        workspace.pack(side='left', fill='both', expand=True)
        body = workspace
        # Use frame on ttk to compute header.
        header = ttk.Frame(body)
        # Pack on header.
        header.pack(fill='x')
        # Pack.
        ttk.Label(header, text='Muse', font=('Segoe UI Semibold', 28)).pack(side='left')
        # Pack.
        ttk.Label(header, text='录音核对与校正', foreground=COLORS['muted'],
                  font=('Segoe UI', 16)).pack(side='left', padx=(12, 0), pady=(6, 0))
        # Use frame on ttk to compute project summary.
        project_summary = ttk.Frame(body)
        # Pack on project summary.
        project_summary.pack(fill='x', pady=(2, 8))
        # Pack.
        ttk.Label(project_summary, text='当前项目',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        # Pack.
        ttk.Label(project_summary, textvariable=self.overview, wraplength=1000,
                  style='Muse.Muted.TLabel').pack(side='left', fill='x', expand=True)
        # Use frame on ttk to compute sample.
        sample = ttk.Frame(body)
        # Pack on sample.
        sample.pack(fill='x', pady=(0, 8))
        # Pack.
        ttk.Label(sample, text='本地素材 · 拖放或选择文件',
                  style='Muse.Section.TLabel').pack(anchor='w', pady=(0, 6))
        # Use frame on ttk to compute sample row.
        sample_row = ttk.Frame(sample)
        # Pack on sample row.
        sample_row.pack(fill='x')
        # Use drop zone to compute sample drop zone.
        self.sample_drop_zone = DropZone(sample_row, self.sample_status, height=82)
        # Pack on sample drop zone.
        self.sample_drop_zone.pack(side='left', fill='x', expand=True)
        # Use button on ttk to compute sample choose button.
        self.sample_choose_button = ttk.Button(
            sample_row, text='选择文件…', style='Muse.Accent.TButton',
            command=self.action(self.choose_sample))
        # Pack on sample choose button.
        self.sample_choose_button.pack(side='left', padx=(12, 0))
        # Enable sample drop.
        self._enable_sample_drop()

        # Use frame on ttk to compute versions.
        versions = ttk.Frame(body)
        # Pack on versions.
        versions.pack(fill='x', pady=(4, 2))
        # Pack.
        ttk.Label(versions, text='项目版本',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        # Use combobox on ttk to compute version box.
        self.version_box = ttk.Combobox(
            versions, textvariable=self.version, state='readonly', width=24)
        # Pack on version box.
        self.version_box.pack(side='left', fill='x', expand=True, padx=(0, 8))
        # Bind on version box.
        self.version_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_version)())
        # Button.
        self.button(versions, '刷新工作版本', self.reload)
        # Use frame on ttk to compute version actions.
        version_actions = ttk.Frame(body)
        # Pack on version actions.
        version_actions.pack(fill='x', pady=(0, 6))
        # Button.
        self.button(version_actions, '恢复此历史版本', self.restore)
        # Button.
        self.button(version_actions, '导出此版本', self.export)
        # Button.
        self.button(version_actions, '导出 MusicXML', self.export_musicxml)

        # Use frame on ttk to compute playback.
        playback = ttk.Frame(body)
        # Pack on playback.
        playback.pack(fill='x', pady=(0, 2))
        # Pack.
        ttk.Label(playback, text='试听选区（秒）',
                  style='Muse.Section.TLabel').pack(side='left', padx=(0, 12))
        for label, var in [('从', self.start), ('到', self.end)]:
            # Pack.
            ttk.Label(playback, text=label).pack(side='left')
            # Pack.
            ttk.Entry(playback, textvariable=var, width=10,
                      style='Muse.Metric.TEntry').pack(side='left', padx=(3, 10))
        # Button.
        self.button(playback, '显示选区音符', self.show_range)
        # Button.
        self.button(playback, '全段', self.full_range)
        # Use frame on ttk to compute playback actions.
        playback_actions = ttk.Frame(body)
        # Pack on playback actions.
        playback_actions.pack(fill='x', pady=(0, 2))
        # Button.
        self.button(playback_actions, '听原手机录音', self.play_recording)
        # Button.
        self.button(playback_actions, '听钢琴 MIDI', self.play_midi)
        # Button.
        self.button(playback_actions, '停止', self.stop)
        # Use frame on ttk to compute comparison.
        comparison = ttk.Frame(body)
        # Pack on comparison.
        comparison.pack(fill='x')
        # Pack.
        ttk.Checkbutton(comparison, text='循环当前片段', variable=self.loop_enabled).pack(side='left')
        # Button.
        self.button(comparison, 'A：听候选基准', lambda: self.play_comparison(0))
        # Button.
        self.button(comparison, 'B：听所选候选', lambda: self.play_comparison(1))
        # Pack.
        ttk.Label(comparison, text='A/B use the same selection start.',
                  style='Muse.Muted.TLabel').pack(side='left', padx=8)
        # Use label on ttk to compute playback label.
        self.playback_label = ttk.Label(body, text='')
        # Pack on playback label.
        self.playback_label.pack(anchor='w')
        # Pack.
        ttk.Label(body, text='原录音独立音色；MIDI 固定同一钢琴音源。局部左边界持续音会重新起音，边界余响不等于完整演奏。',
                  wraplength=1000, style='Muse.Muted.TLabel').pack(anchor='w', pady=(0, 4))
        # Use frame on ttk to compute content host.
        content_host = ttk.Frame(body)
        # Pack on content host.
        content_host.pack(fill='both', expand=True, pady=(2, 6))
        # Rowconfigure on content host.
        content_host.rowconfigure(0, weight=1)
        # Columnconfigure on content host.
        content_host.columnconfigure(0, weight=1)
        # Use notebook on ttk to compute visual.
        visual = ttk.Notebook(content_host, style='Muse.Hidden.TNotebook')
        # Grid on visual.
        visual.grid(row=0, column=0, sticky='nsew')
        self.visual = visual
        # Use piano roll to compute roll.
        self.roll = PianoRoll(visual, self.roll_selected, self.roll_edit, self.open_note_editor)
        from .climax_ui import ClimaxPanel
        # Use climax panel to compute climax panel.
        self.climax_panel = ClimaxPanel(visual, self)
        # Collect climax panel in visual.
        visual.add(self.climax_panel, text='高潮多乐器编配')
        # Use frame on ttk to compute candidate panel.
        candidate_panel = ttk.Frame(visual)
        # Collect candidate panel in visual.
        visual.add(candidate_panel, text='候选修改说明')
        # Use text on tk to compute candidate text.
        self.candidate_text = tk.Text(candidate_panel, height=8, wrap='word')
        # Configure on candidate text.
        self.candidate_text.configure(background=COLORS['surface'], foreground=COLORS['foreground'],
                                      insertbackground=COLORS['foreground'],
                                      selectbackground='#31545d',
                                      relief='flat', padx=12, pady=10)
        # Use scrollbar on ttk to compute candidate scroll.
        candidate_scroll = ttk.Scrollbar(candidate_panel, command=self.candidate_text.yview)
        # Configure on candidate text.
        self.candidate_text.configure(yscrollcommand=candidate_scroll.set)
        # Pack on candidate scroll.
        candidate_scroll.pack(side='right', fill='y')
        # Pack on candidate text.
        self.candidate_text.pack(fill='both', expand=True)
        # Use frame on ttk to compute feedback.
        feedback = ttk.Frame(candidate_panel)
        # Pack on feedback.
        feedback.pack(fill='x', pady=(5, 0))
        # Use frame on ttk to compute feedback inputs.
        feedback_inputs = ttk.Frame(feedback)
        # Pack on feedback inputs.
        feedback_inputs.pack(fill='x')
        # Pack.
        ttk.Label(feedback_inputs, text='试听结论').pack(side='left')
        # Use combobox on ttk to compute feedback verdict box.
        self.feedback_verdict_box = ttk.Combobox(
            feedback_inputs, textvariable=self.feedback_verdict,
            values=[self.t(value) for value in ('喜欢并保留', '需要改进', '不采用')],
            state='readonly', width=14)
        # Pack on feedback verdict box.
        self.feedback_verdict_box.pack(side='left', padx=4)
        # Pack.
        ttk.Entry(feedback_inputs, textvariable=self.feedback_comment).pack(
            side='left', fill='x', expand=True, padx=4)
        # Use frame on ttk to compute feedback actions.
        feedback_actions = ttk.Frame(feedback)
        # Pack on feedback actions.
        feedback_actions.pack(fill='x')
        # Button.
        self.button(feedback_actions, '保存具体试听反馈', self.save_candidate_feedback)
        # Button.
        self.button(feedback_actions, '用反馈准备下一批', self.prepare_feedback_regeneration)
        # Button.
        self.button(feedback_actions, '采用整个候选', self.adopt_candidate)
        # Use frame on ttk to compute group actions.
        group_actions = ttk.Frame(feedback)
        # Pack on group actions.
        group_actions.pack(fill='x', pady=(4, 0))
        # Pack.
        ttk.Label(group_actions, text='选择要完整接受的依赖组；未选组将明确拒绝：').pack(anchor='w')
        # Use listbox on tk to compute candidate group list.
        self.candidate_group_list = tk.Listbox(
            group_actions, selectmode='multiple', exportselection=False, height=4)
        # Configure on candidate group list.
        self.candidate_group_list.configure(background=COLORS['field'],
                                            foreground=COLORS['foreground'],
                                            selectbackground='#31545d', relief='flat')
        # Pack on candidate group list.
        self.candidate_group_list.pack(side='left', fill='x', expand=True)
        # Button.
        self.button(group_actions, '原子提交分组决定', self.decide_candidate_groups)
        # Pack.
        ttk.Label(candidate_panel, textvariable=self.feedback_status, wraplength=1000).pack(
            anchor='w', pady=(3, 0))
        # Collect roll in visual.
        visual.add(self.roll, text='音符图 · 橙色选中 / 灰色锁定')
        # Select on visual.
        visual.select(self.roll)
        # Use frame on ttk to compute table.
        table = ttk.Frame(visual)
        # Collect table in visual.
        visual.add(table, text='音符明细')
        columns = ('name', 'pitch', 'start', 'end', 'velocity', 'role', 'locked')
        # Use treeview on ttk to compute notes.
        self.notes = ttk.Treeview(table, columns=columns, show='tree headings', selectmode='browse', height=10)
        # Heading on notes.
        self.notes.heading('#0', text='音符 ID')
        # Column on notes.
        self.notes.column('#0', width=125)
        # Process each column, label.
        for column, label in zip(columns, ('音名', 'MIDI', '起音 秒', '结束 秒', '力度', '角色', '锁定')):
            # Heading on notes.
            self.notes.heading(column, text=label)
            # Column on notes.
            self.notes.column(column, width=65, stretch=True)
        # Use scrollbar on ttk to compute scroll.
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.notes.yview)
        # Configure on notes.
        self.notes.configure(yscrollcommand=scroll.set)
        # Pack on scroll.
        scroll.pack(side='right', fill='y')
        # Pack on notes.
        self.notes.pack(fill='both', expand=True)
        # Bind on notes.
        self.notes.bind('<<TreeviewSelect>>', self.select_note)
        # Use frame on ttk to compute flags page.
        flags_page = ttk.Frame(visual, padding=12)
        # Collect flags page in visual.
        visual.add(flags_page, text='建议回听的位置（不会自动改音）')
        # Use label frame on ttk to compute flags panel.
        flags_panel = ttk.LabelFrame(flags_page, text='建议回听的位置（不会自动改音）', padding=10)
        # Pack on flags panel.
        flags_panel.pack(fill='both', expand=True)
        # Use listbox on tk to compute flags.
        self.flags = tk.Listbox(flags_panel, exportselection=False, width=45)
        # Configure on flags.
        self.flags.configure(background=COLORS['field'],
                             foreground=COLORS['foreground'],
                             selectbackground='#31545d', relief='flat')
        # Pack on flags.
        self.flags.pack(fill='both', expand=True)
        # Bind on flags.
        self.flags.bind('<<ListboxSelect>>', lambda _: self.action(self.select_flag)())
        # Use label frame on ttk to compute problem.
        problem = ttk.LabelFrame(flags_page, text='标记问题 · 仅记录疑点，不代表修正或核对完成', padding=10)
        # Pack on problem.
        problem.pack(fill='x', pady=(10, 0))
        # Pack.
        ttk.Label(problem, textvariable=self.location).pack(anchor='w')
        # Use frame on ttk to compute entry.
        entry = ttk.Frame(problem)
        # Pack on entry.
        entry.pack(fill='x')
        # Pack.
        ttk.Entry(entry, textvariable=self.problem).pack(side='left', fill='x', expand=True)
        # Button.
        self.button(entry, '保存问题标记', self.add_mark)
        # Use combobox on ttk to compute mark box.
        self.mark_box = ttk.Combobox(problem, state='readonly', width=80)
        # Pack on mark box.
        self.mark_box.pack(fill='x', pady=3)
        # Bind on mark box.
        self.mark_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_mark)())
        # Use frame on ttk to compute mark actions.
        mark_actions = ttk.Frame(problem)
        # Pack on mark actions.
        mark_actions.pack(fill='x')
        # Button.
        self.button(mark_actions, '标记已解决', lambda: self.set_mark_resolved(True))
        # Button.
        self.button(mark_actions, '重新打开标记', lambda: self.set_mark_resolved(False))
        # Button.
        self.button(mark_actions, '删除问题标记', self.delete_mark)
        # Use notebook on ttk to compute advanced.
        advanced = ttk.Notebook(content_host, style='Muse.Hidden.TNotebook')
        # Grid on advanced.
        advanced.grid(row=0, column=0, sticky='nsew')
        self.advanced = advanced
        # Use frame on ttk to compute editing.
        editing = ttk.Frame(advanced)
        # Use frame on ttk to compute protecting.
        protecting = ttk.Frame(advanced)
        # Use frame on ttk to compute reviewing.
        reviewing = ttk.Frame(advanced)
        # Use frame on ttk to compute roles.
        roles = ttk.Frame(advanced)
        # Use frame on ttk to compute meter.
        meter = ttk.Frame(advanced)
        # Collect editing in advanced.
        advanced.add(editing, text='精细校正')
        # Collect protecting in advanced.
        advanced.add(protecting, text='编辑权限与锁')
        # Collect roles in advanced.
        advanced.add(roles, text='确认声部角色')
        # Collect meter in advanced.
        advanced.add(meter, text='节拍与拍号')
        # Collect reviewing in advanced.
        advanced.add(reviewing, text='全曲核对声明')
        # Use frame on ttk to compute generating.
        generating = ttk.Frame(advanced)
        # Collect generating in advanced.
        advanced.add(generating, text='AI 生成')
        # Use frame on ttk to compute account.
        account = ttk.Frame(advanced)
        # Collect account in advanced.
        advanced.add(account, text='ChatGPT 账号')
        # Use frame on ttk to compute analysis panel.
        analysis_panel = ttk.Frame(advanced)
        # Collect analysis panel in advanced.
        advanced.add(analysis_panel, text='分析与报告')
        # Pack.
        ttk.Entry(generating, textvariable=self.intent).pack(fill='x', padx=6, pady=4)
        # Use frame on ttk to compute generation controls.
        generation_controls = ttk.Frame(generating)
        # Pack on generation controls.
        generation_controls.pack(fill='x')
        # Pack.
        ttk.Label(generation_controls, text='代理（直连留空）').pack(side='left')
        # Pack.
        ttk.Entry(generation_controls, textvariable=self.proxy, width=28).pack(side='left')
        # Use button on ttk to compute generate button.
        self.generate_button = ttk.Button(generation_controls, text='生成三个候选', command=self.action(self.start_generation))
        # Pack on generate button.
        self.generate_button.pack(side='left', padx=5)
        # Use button on ttk to compute cancel button.
        self.cancel_button = ttk.Button(generation_controls, text='取消生成', command=self.cancel_generation, state='disabled')
        # Pack on cancel button.
        self.cancel_button.pack(side='left')
        # Button.
        self.button(generation_controls, '旋律流畅性与伴奏', self.use_melody_intent)
        # Pack.
        ttk.Label(generating, text='使用已登录 ChatGPT 套餐 / gpt-6.1-sol；发送音符、分析和要求，原录音不上传。').pack(anchor='w', padx=6)
        # Pack.
        ttk.Label(generating, textvariable=self.generation_status, wraplength=1050).pack(anchor='w', padx=6)
        # Use frame on ttk to compute account controls.
        account_controls = ttk.Frame(account)
        # Pack on account controls.
        account_controls.pack(fill='x', padx=6, pady=4)
        # Use frame on ttk to compute account row one.
        account_row_one = ttk.Frame(account_controls)
        # Pack on account row one.
        account_row_one.pack(fill='x')
        # Use frame on ttk to compute account row two.
        account_row_two = ttk.Frame(account_controls)
        # Pack on account row two.
        account_row_two.pack(fill='x')
        self.account_buttons = []
        account_operations = (('刷新账号状态', 'status'), ('登录 ChatGPT', 'login'),
                              ('重新授权', 'reauthorize'), ('检查可用模型', 'models'),
                              ('退出账号', 'logout'))
        # Process index, label, operation from enumerate(account_operations).
        for index, (label, operation) in enumerate(account_operations):
            # Choose parent based on index < 3.
            parent = account_row_one if index < 3 else account_row_two
            # Prepare button for this step.
            button = ttk.Button(parent, text=label,
                                command=self.action(lambda op=operation: self.start_account_operation(op)))
            # Pack on button.
            button.pack(side='left', padx=3)
            # Collect button in account buttons.
            self.account_buttons.append(button)
        # Use button on ttk to compute account cancel button.
        self.account_cancel_button = ttk.Button(account_row_two, text='取消账号操作',
                                                 command=self.cancel_account_operation, state='disabled')
        # Pack on account cancel button.
        self.account_cancel_button.pack(side='left', padx=3)
        # Pack.
        ttk.Label(account, text='只支持 ChatGPT 套餐登录；凭据由 Windows DPAPI 加密，不提供 API key 路径。',
                  wraplength=1050).pack(anchor='w', padx=6)
        # Pack.
        ttk.Label(account, textvariable=self.account_status, wraplength=1050).pack(anchor='w', padx=6, pady=(3, 0))
        # Pack.
        ttk.Label(account, textvariable=self.account_models, wraplength=1050).pack(anchor='w', padx=6, pady=(2, 4))
        # Pack.
        ttk.Label(account, text='账号操作不读取项目音符，也不会清除未保存草稿；模型检查只读取目录，不发送作品或测试提示。',
                  wraplength=1050).pack(anchor='w', padx=6)
        # Use notebook on ttk to compute analysis tabs.
        analysis_tabs = ttk.Notebook(analysis_panel)
        # Pack on analysis tabs.
        analysis_tabs.pack(fill='both', expand=True, padx=6, pady=4)
        # Use frame on ttk to compute summary frame.
        summary_frame = ttk.Frame(analysis_tabs)
        # Use frame on ttk to compute raw frame.
        raw_frame = ttk.Frame(analysis_tabs)
        # Collect summary frame in analysis tabs.
        analysis_tabs.add(summary_frame, text='可读摘要')
        # Collect raw frame in analysis tabs.
        analysis_tabs.add(raw_frame, text='原始报告')
        # Use text on tk to compute analysis summary text.
        self.analysis_summary_text = tk.Text(summary_frame, height=12, wrap='word')
        # Configure on analysis summary text.
        self.analysis_summary_text.configure(background=COLORS['surface'],
                                             foreground=COLORS['foreground'],
                                             insertbackground=COLORS['foreground'],
                                             selectbackground='#31545d',
                                             relief='flat', padx=12, pady=10)
        # Pack on analysis summary text.
        self.analysis_summary_text.pack(fill='both', expand=True)
        # Use text on tk to compute analysis report text.
        self.analysis_report_text = tk.Text(raw_frame, height=12, wrap='word')
        # Configure on analysis report text.
        self.analysis_report_text.configure(background=COLORS['surface'],
                                            foreground=COLORS['foreground'],
                                            insertbackground=COLORS['foreground'],
                                            selectbackground='#31545d',
                                            relief='flat', padx=12, pady=10)
        # Use scrollbar on ttk to compute report scroll.
        report_scroll = ttk.Scrollbar(raw_frame, command=self.analysis_report_text.yview)
        # Configure on analysis report text.
        self.analysis_report_text.configure(yscrollcommand=report_scroll.set)
        # Pack on report scroll.
        report_scroll.pack(side='right', fill='y')
        # Pack on analysis report text.
        self.analysis_report_text.pack(fill='both', expand=True)
        # Use label frame on ttk to compute edit.
        edit = ttk.LabelFrame(editing, text='音符校正 · 保存后自动重新分析', padding=8)
        # Pack on edit.
        edit.pack(fill='x')
        # Use frame on ttk to compute edit fields.
        edit_fields = ttk.Frame(edit)
        # Pack on edit fields.
        edit_fields.pack(fill='x')
        # Process each field, label.
        for field, label in [('pitch', 'MIDI 音高'), ('start', '起音'), ('end', '结束'), ('velocity', '力度')]:
            # Pack.
            ttk.Label(edit_fields, text=label).pack(side='left')
            # Pack.
            ttk.Entry(edit_fields, textvariable=self.fields[field], width=8,
                      style='Muse.Metric.TEntry' if field in ('start', 'end') else 'TEntry'
                      ).pack(side='left', padx=(3, 10))
        # Use frame on ttk to compute edit actions.
        edit_actions = ttk.Frame(edit)
        # Pack on edit actions.
        edit_actions.pack(fill='x', pady=(8, 0))
        # Use frame on ttk to compute edit action row.
        edit_action_row = ttk.Frame(edit_actions)
        # Pack on edit action row.
        edit_action_row.pack(fill='x')
        # Button.
        self.button(edit_action_row, '加入修改草稿', lambda: self.correct('update'))
        # Button.
        self.button(edit_action_row, '加入新增草稿', lambda: self.correct('add'))
        # Button.
        self.button(edit_action_row, '加入删除草稿', lambda: self.correct('delete'))
        # Use frame on ttk to compute edit save row.
        edit_save_row = ttk.Frame(edit_actions)
        # Pack on edit save row.
        edit_save_row.pack(fill='x')
        # Button.
        self.button(edit_save_row, '保存全部修改', self.save_draft)
        # Button.
        self.button(edit_save_row, '放弃修改', self.discard_draft)
        # Use frame on ttk to compute reason.
        reason = ttk.Frame(editing)
        # Pack on reason.
        reason.pack(fill='x', pady=4)
        # Pack.
        ttk.Label(reason, text='操作说明').pack(side='left')
        # Pack.
        ttk.Entry(reason, textvariable=self.reason).pack(side='left', fill='x', expand=True, padx=5)
        # Pack.
        ttk.Label(editing, textvariable=self.draft_status, wraplength=1050).pack(anchor='w', padx=6)
        # Use label frame on ttk to compute protection.
        protection = ttk.LabelFrame(protecting, text='编辑范围与锁定 · 显式保存后生效', padding=8)
        # Pack on protection.
        protection.pack(fill='x', pady=4)
        # Use frame on ttk to compute protection fields.
        protection_fields = ttk.Frame(protection)
        # Pack on protection fields.
        protection_fields.pack(fill='x')
        # Pack.
        ttk.Combobox(protection_fields, textvariable=self.mode, values=['Strict', 'Adjacent', 'Free'],
                     state='readonly', width=9).pack(side='left')
        # Pack.
        ttk.Label(protection_fields, text='Adjacent 实际允许范围').pack(side='left', padx=4)
        # Process var from (self.allowed_start, self.allowed_end).
        for var in (self.allowed_start, self.allowed_end):
            # Pack.
            ttk.Entry(protection_fields, textvariable=var, width=8,
                      style='Muse.Metric.TEntry').pack(side='left', padx=3)
        # Use frame on ttk to compute protection actions.
        protection_actions = ttk.Frame(protection)
        # Pack on protection actions.
        protection_actions.pack(fill='x', pady=(8, 0))
        # Use frame on ttk to compute protection action row.
        protection_action_row = ttk.Frame(protection_actions)
        # Pack on protection action row.
        protection_action_row.pack(fill='x')
        # Button.
        self.button(protection_action_row, '保存范围', lambda: self.save_protection('range'))
        # Button.
        self.button(protection_action_row, '锁定音符', lambda: self.save_protection('note'))
        # Button.
        self.button(protection_action_row, '解除此层音符锁', lambda: self.save_protection('unlock'))
        # Use frame on ttk to compute protection lock row.
        protection_lock_row = ttk.Frame(protection_actions)
        # Pack on protection lock row.
        protection_lock_row.pack(fill='x')
        # Button.
        self.button(protection_lock_row, '锁定选区', lambda: self.save_protection('fragment'))
        # Button.
        self.button(protection_lock_row, '清除此层片段锁', lambda: self.save_protection('clear_fragments'))
        # Use label on ttk to compute scope label.
        self.scope_label = ttk.Label(protecting, wraplength=1100)
        # Pack on scope label.
        self.scope_label.pack(anchor='w')
        # Button.
        self.button(protecting, '钢琴和声改善 · 乐句与动机保护', self.open_harmony_scope)
        # Use label frame on ttk to compute role box.
        role_box = ttk.LabelFrame(roles, text='所选音符的角色 · 由你听辨确认，不自动猜最高音', padding=6)
        # Pack on role box.
        role_box.pack(fill='x', pady=5)
        # Button.
        self.button(role_box, '确认为旋律', lambda: self.confirm_role('melody'))
        # Button.
        self.button(role_box, '确认为低音', lambda: self.confirm_role('bass'))
        # Button.
        self.button(role_box, '确认为内声部', lambda: self.confirm_role('inner'))
        # Button.
        self.button(role_box, '清除角色确认', lambda: self.confirm_role(None))
        # Use label frame on ttk to compute hands.
        hands = ttk.LabelFrame(roles, text='所选钢琴音符的左右手（谱面必需）', padding=6)
        # Pack on hands.
        hands.pack(fill='x')
        # Button.
        self.button(hands, '确认为左手', lambda: self.confirm_hand('left'))
        # Button.
        self.button(hands, '确认为右手', lambda: self.confirm_hand('right'))
        # Button.
        self.button(hands, '清除手别确认', lambda: self.confirm_hand(None))
        # Pack.
        ttk.Label(roles, text='先在音符图点选单音或拖框选择一组音符。确认只保存角色标签，不改音高、时值、力度、范围或锁；之后若改动这些音符，角色会降为待复核。',
                  wraplength=1050).pack(anchor='w', padx=6)
        # Use frame on ttk to compute meter top.
        meter_top = ttk.Frame(meter)
        # Pack on meter top.
        meter_top.pack(fill='x', padx=6, pady=4)
        # Button.
        self.button(meter_top, '逐拍候选 / 人工确认（试验）', self.open_beat_review)
        # Use frame on ttk to compute grid controls.
        grid_controls = ttk.Frame(meter)
        # Pack on grid controls.
        grid_controls.pack(fill='x', padx=6)
        # Use button on ttk to compute grid button.
        self.grid_button = ttk.Button(grid_controls, text='识别节拍与拍号',
                                      command=self.action(self.start_grid_estimation))
        # Pack on grid button.
        self.grid_button.pack(side='left', padx=(0, 8))
        # Use combobox on ttk to compute grid box.
        self.grid_box = ttk.Combobox(grid_controls, textvariable=self.grid_choice,
                                     state='readonly', width=32)
        # Pack on grid box.
        self.grid_box.pack(side='left', fill='x', expand=True)
        # Bind on grid box.
        self.grid_box.bind('<<ComboboxSelected>>', lambda _: self.load_grid_candidate())
        # Use frame on ttk to compute fields.
        fields = ttk.Frame(meter)
        # Pack on fields.
        fields.pack(fill='x', padx=6)
        # Process each label, variable, width.
        for label, variable, width in (
                ('BPM', self.grid_bpm, 9), ('起拍 秒', self.grid_origin, 9),
                ('每小节拍数', self.grid_numerator, 6), ('拍号分母', self.grid_denominator, 6),
                ('弱起 四分音符', self.grid_pickup, 9)):
            # Pack.
            ttk.Label(fields, text=label).pack(side='left', padx=(4, 2))
            # Pack.
            ttk.Entry(fields, textvariable=variable, width=width,
                      style='Muse.Metric.TEntry').pack(side='left')
        # Use frame on ttk to compute grid actions.
        grid_actions = ttk.Frame(meter)
        # Pack on grid actions.
        grid_actions.pack(fill='x', padx=6, pady=(4, 0))
        # Button.
        self.button(grid_actions, '试听强弱拍', self.play_grid_preview)
        # Button.
        self.button(grid_actions, '保存我确认的网格', self.save_time_grid)
        # Use frame on ttk to compute hesitation.
        hesitation = ttk.Frame(meter)
        # Pack on hesitation.
        hesitation.pack(fill='x', padx=6)
        # Button.
        self.button(hesitation, '自动修整 hesitation', self.stage_hesitation_correction)
        # Button.
        self.button(hesitation, '听修整前', lambda: self.play_timing_draft(False))
        # Button.
        self.button(hesitation, '听修整后', lambda: self.play_timing_draft(True))
        # Pack.
        ttk.Label(hesitation, text='按统一6/8校正完整和弦与起音组，并保持相邻衔接。').pack(side='left', padx=6)
        # Pack.
        ttk.Label(meter, textvariable=self.grid_status, wraplength=1050).pack(anchor='w', padx=6, pady=(2, 4))
        # Use label frame on ttk to compute review.
        review = ttk.LabelFrame(reviewing, text='人工核对声明（覆盖整个当前版本；局部试听不代表全曲核对）', padding=6)
        # Pack on review.
        review.pack(fill='x', pady=5)
        # Pack.
        ttk.Label(review, text='核对人').pack(side='left')
        # Pack.
        ttk.Entry(review, textvariable=self.reviewer, width=16).pack(side='left', padx=3)
        # Button.
        self.button(review, '已核对全曲', lambda: self.review('user_confirmed'))
        # Button.
        self.button(review, '暂时跳过，保持未核对', lambda: self.review('skipped'))
        # Button.
        self.button(review, '重新标为待核对', lambda: self.review('pending'))
        # Pack.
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
        # Process heading, labels from nav_groups.
        for heading, labels in nav_groups:
            # Pack.
            ttk.Label(self.sidebar_navigation, text=heading,
                      background=COLORS['sidebar'],
                      foreground=COLORS['subtle'],
                      style='Muse.SidebarHeading.TLabel').pack(anchor='w', pady=(14, 8))
            # Process label from labels.
            for label in labels:
                # Prepare button for this step.
                button = ttk.Button(
                    self.sidebar_navigation, text=label, style='Muse.Nav.TButton',
                    command=lambda value=label: self.show_page(value))
                # Pack on button.
                button.pack(fill='x', pady=1)
                self.nav_buttons[label] = button
        # Show page.
        self.show_page('钢琴卷帘')

    # Show page.
    def show_page(self, label):
        notebook, frame = self.page_targets[label]
        # Select on notebook.
        notebook.select(frame)
        # Tkraise on notebook.
        notebook.tkraise()
        self.current_page = label
        # Process name, button from self.nav_buttons.items().
        for name, button in self.nav_buttons.items():
            # Configure on button.
            button.configure(style='Muse.NavActive.TButton' if name == label else 'Muse.Nav.TButton')

    def interval(self):
        import math
        start, end = float(self.start.get()), float(self.end.get())
        if not all(math.isfinite(x) for x in (start, end)) or not 0 <= start < end <= self.session.piece['duration_seconds']:
            raise ValueError('请选择作品时长内的有效秒数范围')
        return start, end

    # Open harmony scope.
    def open_harmony_scope(self):
        from .harmony_scope_ui import open_scope
        # Open scope.
        open_scope(self)

    # Refresh candidate.
    def _refresh_candidate(self):
        s = self.session
        # Read kind from dict(s.versions)[s.piece['version_id']].
        kind = dict(s.versions)[s.piece['version_id']]
        self.candidate_groups_final = False
        # Configure on candidate group list.
        self.candidate_group_list.configure(state='normal')
        # Delete on candidate group list.
        self.candidate_group_list.delete(0, 'end')
        # Configure on candidate text.
        self.candidate_text.configure(state='normal')
        # Delete on candidate text.
        self.candidate_text.delete('1.0', 'end')
        # Handle the case where kind == 'candidate'.
        if kind == 'candidate':
            self.compare_pair = (s.piece['parent_version'], s.piece['version_id'])
            from .revision import compare
            slot = s.piece['candidate']['plan']['slot']
            # Use read version on store to compute baseline.
            baseline = store.read_version(s.path, s.piece['parent_version'])
            # Index the selected entries as changes.
            changes = {c['note_id']: c for c in compare(baseline, s.piece)['changes']}
            lines = [slot['strategy'] + self.t(' · 待试听，尚未采用'), self.t('基准：') + s.piece['parent_version'],
                     slot['reason'], self.t('以下修改组不可拆分；音乐效果仍需试听。')]
            # Process group from slot['groups'].
            for group in slot['groups']:
                # Insert on candidate group list.
                self.candidate_group_list.insert(
                    'end', '%s · %s' % (group['id'], group['reason']))
                # Collect this entry in lines.
                lines.append('\n' + group['id'] + '：' + group['reason'])
                # Process op from group['operations'].
                for op in group['operations']:
                    change = changes[op['note_id']]
                    # Collect this entry in lines.
                    lines.append('%s %s：%s → %s；%s%s' % (op['op'], op['note_id'],
                        change['before'], change['after'], op['reason'],
                        self.t('（超出原选区，位于允许范围）') if change.get('outside_selection') else ''))
            # Use list candidate feedback on store to compute feedback.
            feedback = store.list_candidate_feedback(s.path, s.piece['version_id'])
            # Use list candidate group decisions on store to compute decisions.
            decisions = store.list_candidate_group_decisions(
                s.path, s.piece['version_id'])
            # Handle the case where decisions.
            if decisions:
                latest_decisions = decisions[-1]['plan']['decisions']
                self.candidate_groups_final = True
                # Process index, row from enumerate(latest_decisions).
                for index, row in enumerate(latest_decisions):
                    # Handle the case where row['decision'] == 'accept'.
                    if row['decision'] == 'accept':
                        # Selection set on candidate group list.
                        self.candidate_group_list.selection_set(index)
                # Configure on candidate group list.
                self.candidate_group_list.configure(state='disabled')
                lines += ['\n' + self.t('已提交分组决定：'), ', '.join(
                    '%s=%s' % (row['group_id'], row['decision'])
                    for row in latest_decisions)]
            # Handle the case where feedback.
            if feedback:
                latest = feedback[-1]
                lines += ['\n' + self.t('已保存试听反馈：'),
                          '%.3f–%.3f s · %s · %s' % (
                              latest['interval']['start'], latest['interval']['end'],
                              latest['verdict'], latest['comment'])]
                # Set on feedback status.
                self.feedback_status.set('已保存 %d 条反馈；最近一条绑定当前候选和生成基准。' % len(feedback))
            else:
                # Set on feedback status.
                self.feedback_status.set('尚未保存此候选的试听反馈。反馈会绑定候选、基准和当前选区。')
            # Insert on candidate text.
            self.candidate_text.insert('end', '\n'.join(lines))
        else:
            # Insert on candidate text.
            self.candidate_text.insert('end', self.t('在上方版本列表选择 candidate- 开头的候选，可查看实际变化与理由，并试听或导出。候选不会自动成为工作版本。'))
            # Set on feedback status.
            self.feedback_status.set('选择一个候选试听后，可保存具体反馈或采用整个候选。')
        # Configure on candidate text.
        self.candidate_text.configure(state='disabled')

    # Refresh view.
    def refresh_view(self):
        s = self.session
        # Reset draft.
        self._reset_draft()
        kind = dict(s.versions)[s.piece['version_id']]
        # Refresh candidate.
        self._refresh_candidate()
        # Configure on version box.
        self.version_box.configure(values=[v for v, _ in s.versions])
        # Set on version.
        self.version.set(s.piece['version_id'])
        # Use t to compute status.
        status = self.t('用户已声明全曲核对' if s.review['status'] == 'user_confirmed' else '未核对')
        # Use t to compute version status.
        version_status = self.t(
            '待试听候选（未采用）' if kind == 'candidate'
            else '当前工作版' if s.head == s.piece['version_id'] else '历史只读版')
        # Set on overview.
        self.overview.set('%s | %s | %s | %d 个音符 | %.3f 秒' %
                          (Path(s.path).name, version_status, status,
                           len(s.piece['notes']), s.piece['duration_seconds']))
        # Set piece on roll.
        self.roll.set_piece(self.draft_piece)
        self.selected_note_ids, self.selected_interval = [], None
        # Set on problem.
        self.problem.set('')
        # Set on location.
        self.location.set('点击音符或拖框选片段，再描述问题。')
        # Populate notes.
        self.populate_notes()
        # Refresh marks and flags.
        self._refresh_marks_and_flags(reset=True)
        # Look up 'protection' on piece for p.
        p = s.piece.get('protection')
        # Handle the case where p.
        if p:
            # Set on mode.
            self.mode.set(p['mode'])
            # Set on allowed start.
            self.allowed_start.set(str(p['allowed_range']['start']))
            # Set on allowed end.
            self.allowed_end.set(str(p['allowed_range']['end']))
        # Look up 'time_grid' on piece for grid.
        grid = s.piece.get('time_grid')
        # Handle the case where grid and grid.get('status') == 'user_confirmed'.
        if grid and grid.get('status') == 'user_confirmed':
            # Set on grid origin.
            self.grid_origin.set(str(grid['origin_seconds']))
            # Set on grid bpm.
            self.grid_bpm.set(str(grid['tempo_map'][0]['bpm']))
            # Set on grid pickup.
            self.grid_pickup.set(str(grid['pickup_quarters']))
            # Handle the case where grid['meter_map'].
            if grid['meter_map']:
                # Set on grid numerator.
                self.grid_numerator.set(str(grid['meter_map'][0]['numerator']))
                # Set on grid denominator.
                self.grid_denominator.set(str(grid['meter_map'][0]['denominator']))
            # Set on grid status.
            self.grid_status.set('当前版本已确认：%s/%s，%.3f BPM，起拍 %.3f 秒。可重新识别并试听后另存新版本。' %
                                 (self.grid_numerator.get(), self.grid_denominator.get(),
                                  float(self.grid_bpm.get()), float(self.grid_origin.get())))
        # Display.
        self.display(self.scope_label, ('已保存：%s；选区 %s；允许 %s；单音锁 %d；片段锁 %d。' %
                                  (p['mode'], p['selection'], p['allowed_range'], len(p['locked_note_ids']), len(p['locked_ranges']))
                                  if p else '尚未保存局部范围：请先选择范围并点击“保存范围”，默认 Strict。已有其他层约束始终生效。'))
        # Set on message.
        self.message.set('已载入并重新分析；核对流程：' + s.review['workflow'])
        # Refresh analysis view.
        self._refresh_analysis_view()

    # Set readonly text.
    def _set_readonly_text(self, widget, value):
        # Configure on widget.
        widget.configure(state='normal')
        # Delete on widget.
        widget.delete('1.0', 'end')
        # Insert on widget.
        widget.insert('end', value)
        # Configure on widget.
        widget.configure(state='disabled')

    # Refresh analysis view.
    def _refresh_analysis_view(self):
        # Choose prefix based on self.has_draft().
        prefix = (self.t('【未保存草稿】下方分析和原始报告仍对应保存版本；草稿尚未参与重新分析。\n\n')
                  if self.has_draft() else '')
        # Set readonly text.
        self._set_readonly_text(self.analysis_summary_text, prefix + analysis_summary(
            self.session.piece, self.session.analysis, self.session.review, self.i18n.language))
        # Set readonly text.
        self._set_readonly_text(self.analysis_report_text, prefix + report_markdown(
            self.session.piece, self.session.analysis))

    # Reset draft.
    def _reset_draft(self):
        # Use deepcopy to compute draft base.
        self.draft_base = deepcopy(self.session.piece)
        # Use deepcopy to compute draft piece.
        self.draft_piece = deepcopy(self.session.piece)
        # Start an empty mapping for draft reasons.
        self.draft_reasons = {}
        # Handle the case where hasattr(self, 'draft_status').
        if hasattr(self, 'draft_status'):
            # Set on draft status.
            self.draft_status.set('没有未保存的音符修改。')

    def _draft_operations(self):
        """Return one net operation per note relative to the saved baseline."""
        # Index the selected entries as before.
        before = {note['id']: note for note in self.draft_base['notes']}
        # Index the selected entries as after.
        after = {note['id']: note for note in self.draft_piece['notes']}
        operations = []
        # Process ident from sorted(before.keys() - after.keys()).
        for ident in sorted(before.keys() - after.keys()):
            # Collect this entry in operations.
            operations.append(dict(op='delete', note_id=ident,
                                   reason=self.draft_reasons.get(ident, '桌面批量校正')))
        # Process ident from sorted(after.keys() - before.keys()).
        for ident in sorted(after.keys() - before.keys()):
            # Index the selected entries as values.
            values = {key: after[ident][key] for key in ('pitch', 'start', 'end', 'velocity')}
            # Collect this entry in operations.
            operations.append(dict(op='add', note_id=ident, set=values,
                                   reason=self.draft_reasons.get(ident, '桌面批量校正')))
        # Process ident from sorted(before.keys() & after.keys()).
        for ident in sorted(before.keys() & after.keys()):
            # Index the selected entries as changes.
            changes = {key: after[ident][key] for key in ('pitch', 'start', 'end', 'velocity')
                       if before[ident][key] != after[ident][key]}
            # Handle the case where changes.
            if changes:
                # Collect this entry in operations.
                operations.append(dict(op='update', note_id=ident, set=changes,
                                       reason=self.draft_reasons.get(ident, '桌面批量校正')))
        return operations

    def has_draft(self):
        return bool(self.draft_base and self._draft_operations())

    # Show draft.
    def _show_draft(self, selected=None):
        # Validate piece.
        validate_piece(self.draft_piece)
        # Set piece on roll.
        self.roll.set_piece(self.draft_piece)
        # Populate notes.
        self.populate_notes()
        if selected and any(note['id'] == selected for note in self.draft_piece['notes']):
            # Use next to compute note.
            note = next(note for note in self.draft_piece['notes'] if note['id'] == selected)
            # Select on roll.
            self.roll.select([selected], (note['start'], note['end']))
            self.selected_note_ids = [selected]
            self.selected_interval = (note['start'], note['end'])
            # Selection set on notes.
            self.notes.selection_set(selected)
        # Count items for count.
        count = len(self._draft_operations())
        # Set on draft status.
        self.draft_status.set('有 %d 个音符的净修改尚未保存；试听使用草稿，分析与版本仍是保存前状态。' % count)
        # Set on message.
        self.message.set('修改已加入内存草稿；完成全部调整后点击“保存全部修改”。')
        # Refresh analysis view.
        self._refresh_analysis_view()

    # Save draft.
    def save_draft(self, confirm=True):
        # Require idle.
        self.require_idle()
        # Use draft operations to compute operations.
        operations = self._draft_operations()
        # Handle the case where no operations.
        if not operations:
            # Set on draft status.
            self.draft_status.set('没有净变化，不会创建空校正版本。')
            return False
        if confirm and not messagebox.askyesno(self.t('保存全部修改'),
                self.t('将 %d 个音符的净修改合并为一个校正版本，确认继续？') % len(operations), parent=self.root):
            return False
        # A failure must leave the in-memory draft intact for correction/retry.
        self.session.correct(operations)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('全部修改已原子保存为一个校正版本；分析、保护和 MIDI 已重新校验。')
        return True

    def discard_draft(self, confirm=True):
        # Exit early when not self.has_draft().
        if not self.has_draft():
            return True
        if confirm and not messagebox.askyesno(self.t('放弃修改'),
                self.t('放弃全部未保存的音符修改并恢复保存版本？'), parent=self.root):
            return False
        # Reset draft.
        self._reset_draft()
        # Set piece on roll.
        self.roll.set_piece(self.draft_piece)
        self.selected_note_ids, self.selected_interval = [], None
        # Populate notes.
        self.populate_notes()
        # Set on message.
        self.message.set('已放弃未保存修改并恢复保存版本。')
        # Refresh analysis view.
        self._refresh_analysis_view()
        return True

    # Resolve draft.
    def resolve_draft(self, action):
        # Exit early when not self.has_draft().
        if not self.has_draft():
            return True
        selected, interval = list(self.selected_note_ids), self.selected_interval
        # Use askyesnocancel on messagebox to compute answer.
        answer = messagebox.askyesnocancel(self.t('未保存的修改'),
            self.t('执行“%s”前要保存全部修改吗？选择“否”将放弃草稿。') % self.t(action), parent=self.root)
        # Handle a missing answer.
        if answer is None:
            return False
        # Choose resolved based on answer.
        resolved = self.save_draft(confirm=False) if answer else self.discard_draft(confirm=False)
        # Handle the case where resolved and interval.
        if resolved and interval:
            # Collect the selected entries as valid.
            valid = [ident for ident in selected
                     if any(note['id'] == ident for note in self.draft_piece['notes'])]
            # Select on roll.
            self.roll.select(valid, interval)
            # Roll selected.
            self.roll_selected(valid, interval)
        return resolved

    # Refresh marks and flags.
    def _refresh_marks_and_flags(self, reset=False):
        s = self.session
        # Choose selected based on reset.
        selected = -1 if reset else self.mark_box.current()
        stale = s.marks['status'] == 'needs_relocation'
        # Configure on mark box.
        self.mark_box.configure(values=['%s %.2f–%.2f s · %s' %
            (self.t('待重新定位' if stale else
                    '已解决' if m.get('status', 'open') == 'resolved' else '待处理'),
             m['start'], m['end'], m['comment']) for m in s.marks['marks']])
        # Handle the case where selected >= 0.
        if selected >= 0:
            # Current on mark box.
            self.mark_box.current(selected)
        else:
            # Set on mark box.
            self.mark_box.set(self.t('旧标记位置已失效；请选择新位置重新记录' if stale else '已保存 %d 个问题标记' % len(s.marks['marks'])))
        selection, position = self.flags.curselection(), self.flags.yview()
        # Delete on flags.
        self.flags.delete(0, 'end')
        # Process flag from s.analysis['review_flags'].
        for flag in s.analysis['review_flags']:
            # Insert on flags.
            self.flags.insert('end', '%.2f–%.2f  %s' % (flag['start'], flag['end'], self.t(flag['message'])))
        # Handle the case where no reset.
        if not reset:
            # Process index from selection.
            for index in selection:
                # Selection set on flags.
                self.flags.selection_set(index)
            # Handle the case where position.
            if position:
                # Yview moveto on flags.
                self.flags.yview_moveto(position[0])

    # Populate notes.
    def populate_notes(self):
        # Use interval to compute start, end.
        start, end = self.interval()
        # Delete on notes.
        self.notes.delete(*self.notes.get_children())
        # Use protected ids to compute locks.
        locks = protected_ids(self.draft_base)
        # Index the selected entries as roles.
        roles = {entry['note_id']: entry['role'] for entry in
                 self.draft_base.get('annotations', {}).get('notes', [])}
        # Process note from self.draft_piece['notes'].
        for note in self.draft_piece['notes']:
            # Handle the case where note['start'] < end and note['end'] > start.
            if note['start'] < end and note['end'] > start:
                # Look up note['id'] on roles for role.
                role = roles.get(note['id'], dict(value=None, status='unknown'))
                # Choose role text based on role['value'].
                role_text = (self.t({'melody': '旋律', 'bass': '低音', 'inner': '内声部'}[role['value']])
                             if role['value'] else '')
                # Handle the case where role_text and role['status'] != 'user_confirmed'.
                if role_text and role['status'] != 'user_confirmed':
                    # Accumulate role text for this step.
                    role_text += self.t('（待复核）')
                # Insert on notes.
                self.notes.insert('', 'end', iid=note['id'], text=note['id'], values=(
                    note_name(note['pitch']), note['pitch'], '%.3f' % note['start'], '%.3f' % note['end'], note['velocity'],
                    role_text, self.t('锁') if note['id'] in locks else ''))
        # Set on message.
        self.message.set('已显示 %.3f–%.3f 秒内音符（含跨界音）。' % (start, end))

    def confirm_role(self, role):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('确认声部角色'):
            return
        # Current on session.
        self.session._current()
        # Snapshot ids as a list.
        ids = list(self.selected_note_ids)
        # Reject this input when no ids.
        if not ids:
            raise ValueError('请先在音符图点选或拖框选择要确认角色的音符')
        label = {None: '未确认', 'melody': '旋律', 'bass': '低音', 'inner': '内声部'}[role]
        if not messagebox.askyesno(self.t('确认声部角色'),
                self.t('将所选 %d 个音符的角色保存为“%s”？这不会修改音符本身。') %
                (len(ids), self.t(label)), parent=self.root):
            return
        interval = self.selected_interval
        # Annotate roles on session.
        self.session.annotate_roles(ids, role)
        # Refresh view.
        self.refresh_view()
        # Handle the case where interval.
        if interval:
            # Collect the selected entries as valid.
            valid = [ident for ident in ids if any(n['id'] == ident for n in self.draft_piece['notes'])]
            # Select on roll.
            self.roll.select(valid, interval)
            # Roll selected.
            self.roll_selected(valid, interval)
        # Set on message.
        self.message.set('已保存 %d 个音符的角色为“%s”；音符、编辑范围和锁均未改变。' %
                         (len(ids), self.t(label)))

    def confirm_hand(self, hand):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('确认钢琴手别'): return
        # Snapshot ids as a list.
        ids=list(self.selected_note_ids)
        # Reject this input when no ids.
        if not ids: raise ValueError('先在音符图选择需要确认左右手的音符')
        label={'left':'左手','right':'右手',None:'未确认'}[hand]
        if not messagebox.askyesno(self.t('确认钢琴手别'), self.t('将所选 %d 音保存为%s？只修改手别标签，不移动音符。') % (len(ids),self.t(label)),parent=self.root): return
        # Annotate hands on session.
        self.session.annotate_hands(ids,hand)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set(self.t('已保存所选音符手别：%s；编配需显式刷新来源。') % self.t(label))

    # Open beat review.
    def open_beat_review(self):
        from . import beat_review as br
        from .beat_review_ui import BeatReviewWindow
        from .symbolic_source import editor_probe
        # Require idle.
        self.require_idle()
        # Reject this input when self.has_draft().
        if self.has_draft():
            raise ValueError('请先明确保存或放弃音符草稿，再核对当前保存版拍点')
        # Current on session.
        self.session._current()
        # Stop.
        self.stop()
        # Use interval to compute start, end.
        start, end = self.interval()
        # Snapshot spec as a dict.
        spec = dict(kind='project', path=str(Path(self.session.path).resolve()))
        # Use editor probe to compute probe.
        probe = editor_probe(self)
        key = br.digest(br.canonical(dict(path=spec['path'], interval=[start, end])))[:20]
        # Divide to calculate archive.
        archive = Path(__file__).resolve().parents[1] / 'work' / 'beat-reviews' / (key+'.sqlite')
        document = br.History(archive).read() or br.new_candidate(spec, start, end, probe)
        # Use beat review window to compute panel.
        panel = BeatReviewWindow(self.root, document, archive, editor_state=probe, language=self.i18n)
        # Transient on window.
        panel.window.transient(self.root)
        # Grab set on window.
        panel.window.grab_set()
        self.beat_review_window = panel

    # Start grid estimation.
    def start_grid_estimation(self):
        from .beat_grid_job import BeatGridJob
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('识别节拍与拍号'):
            return
        # Current on session.
        self.session._current()
        # Stop.
        self.stop()
        self.grid_candidates = {}
        self.grid_decoded = None
        # Configure on grid box.
        self.grid_box.configure(values=[])
        # Set on grid choice.
        self.grid_choice.set('')
        # Divide to calculate workspace.
        workspace = Path(self.folder.name) / ('beat-grid-' + uuid.uuid4().hex)
        # Use beat grid job to compute grid job.
        self.grid_job = BeatGridJob(self.session.path, workspace)
        # Configure on grid button.
        self.grid_button.configure(state='disabled')
        # Set on grid status.
        self.grid_status.set('正在本机分析起音、速度、强拍位置与拍号候选；不会上传，也不会修改项目…')
        # Start on grid job.
        self.grid_job.start()

    def _accept_grid_result(self, payload):
        result = payload['result']
        # Use path to compute grid decoded.
        self.grid_decoded = Path(payload['decoded'])
        entries = []
        source = result.get('candidates') or result.get('exploratory_candidates', [])
        exploratory = not bool(result.get('candidates')) and bool(source)
        preferred_meter = (int(self.grid_numerator.get()), int(self.grid_denominator.get()))
        # Process pulse from source.
        for pulse in source:
            # Look up 'metric_analysis' on pulse for metric.
            metric = pulse.get('metric_analysis', {})
            # Snapshot preferred as a set.
            preferred = set(metric.get('preferred_hypothesis_ids', []))
            # Process row from metric.get('hypotheses', []).
            for row in metric.get('hypotheses', []):
                meter = row['meter']
                draft = row['grid_draft']
                # Use the remainder for label.
                label = '%s脉冲 · %d/%d · %.2f BPM · 第一拍相位%d · 证据差%.2f%s' % (
                    pulse['id'], meter['numerator'], meter['denominator'],
                    row.get('representative_bpm', draft['tempo_map'][0]['bpm']), row['downbeat_phase_pulses'],
                    row['evidence_score'], ' · 并列优先' if row['id'] in preferred else '')
                meter_key = (meter['numerator'], meter['denominator'])
                # Choose priority based on meter_key == preferred_meter.
                priority = 0 if meter_key == preferred_meter else 1 if meter_key[0] == preferred_meter[0] else 2
                # Collect this entry in entries.
                entries.append((priority, -row['evidence_score'], label, deepcopy(draft)))
        # Sort on entries.
        entries.sort(key=lambda item: (item[0], item[1], item[2]))
        # Collect the selected entries as labels.
        labels = [item[2] for item in entries]
        # Index the selected entries as grid candidates.
        self.grid_candidates = {label: draft for _priority, _score, label, draft in entries}
        # Configure on grid box.
        self.grid_box.configure(values=labels)
        # Handle the case where labels.
        if labels:
            # Set on grid choice.
            self.grid_choice.set(labels[0])
            # Load grid candidate.
            self.load_grid_candidate()
            # Choose prefix based on exploratory.
            prefix = '固定速度网格不适合这段演奏；已改用跟随 rubato 的拍点。' if exploratory else ''
            # Set on grid status.
            self.grid_status.set(prefix + '已列出 %d 个替代解释。请用“试听强弱拍”判断哪一个符合三拍子的呼吸；3/4 与 3/8 可能仅凭录音无法区分。' % len(labels))
        else:
            reasons = '、'.join(result.get('reasons', [])) or '证据不足'
            # Set on grid status.
            self.grid_status.set('这次保守拒判：%s。你仍可手动填写三拍子参数并保存，但建议先确定 BPM 和第一拍。' % reasons)

    # Load grid candidate.
    def load_grid_candidate(self):
        # Look up self.grid_choice.get() on grid candidates for draft.
        draft = self.grid_candidates.get(self.grid_choice.get())
        # Exit early when no draft.
        if not draft:
            return
        meter = draft['meter_map'][0]
        # Set on grid bpm.
        self.grid_bpm.set('%.6g' % draft['tempo_map'][0]['bpm'])
        # Set on grid origin.
        self.grid_origin.set('%.6g' % draft['origin_seconds'])
        # Set on grid numerator.
        self.grid_numerator.set(str(meter['numerator']))
        # Set on grid denominator.
        self.grid_denominator.set(str(meter['denominator']))
        # Set on grid pickup.
        self.grid_pickup.set('%.6g' % draft['pickup_quarters'])
        self.loaded_grid_values = (float(self.grid_bpm.get()), float(self.grid_origin.get()),
            int(self.grid_numerator.get()), int(self.grid_denominator.get()),
            float(self.grid_pickup.get()))

    def _grid_draft(self, status='candidate'):
        # Assemble the tuple for values.
        values = (float(self.grid_bpm.get()), float(self.grid_origin.get()),
                  int(self.grid_numerator.get()), int(self.grid_denominator.get()),
                  float(self.grid_pickup.get()))
        # Look up self.grid_choice.get() on grid candidates for selected.
        selected = self.grid_candidates.get(self.grid_choice.get())
        # Handle the case where selected and self.loaded_grid_values == values.
        if selected and self.loaded_grid_values == values:
            # Use deepcopy to compute draft.
            draft = deepcopy(selected)
            draft['status'] = status
        else:
            # Snapshot draft as a dict.
            draft = dict(version='1', status=status, origin_seconds=values[1],
                     tempo_map=[dict(beat=0, bpm=float(self.grid_bpm.get()))],
                     meter_map=[dict(bar=1, numerator=values[2], denominator=values[3])],
                     pickup_quarters=values[4])
        from .time_grid import validate_grid
        # Use deepcopy to compute checked.
        checked = deepcopy(draft)
        checked['status'] = 'user_confirmed'
        # Validate grid.
        validate_grid(checked)
        return draft

    # Play grid preview.
    def play_grid_preview(self):
        # Reject this input when self.grid_decoded is None or not self.grid_decoded.is_file().
        if self.grid_decoded is None or not self.grid_decoded.is_file():
            raise ValueError('请先点击“识别节拍与拍号”，再试听强弱拍')
        # Reject this input when not self.player.
        if not self.player:
            raise ValueError(self.playback_error or '播放不可用')
        import soundfile as sf
        from .beat_candidates import render_click_preview
        # Use read on sf to compute samples, sample rate.
        samples, sample_rate = sf.read(str(self.grid_decoded), dtype='float32')
        # Use render click preview to compute mixed.
        mixed = render_click_preview(samples, self._grid_draft(), sample_rate)
        # Divide to calculate preview.
        preview = Path(self.folder.name) / 'beat-grid-preview.wav'
        # Write on sf.
        sf.write(str(preview), mixed, sample_rate, subtype='PCM_16')
        # Use interval to compute start, end.
        start, end = self.interval()
        # Stop.
        self.stop()
        # Play recording on player.
        self.player.play_recording(preview, start, end)
        self.playback_kind, self.playback_start = 'recording', start
        # Set on message.
        self.message.set('正在试听原片段叠加的强弱拍；高音是每小节第一拍，低音是其余拍。')

    # Save time grid.
    def save_time_grid(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('保存节拍与拍号'):
            return
        # Current on session.
        self.session._current()
        # Use grid draft to compute config.
        config = self._grid_draft('user_confirmed')
        meter = config['meter_map'][0]
        if not messagebox.askyesno(self.t('保存我确认的网格'),
                self.t('确认保存 %d/%d、%.3f BPM、起拍 %.3f 秒？只保存节拍解释，不会移动、增删或量化任何音符。') %
                (meter['numerator'], meter['denominator'], config['tempo_map'][0]['bpm'],
                 config['origin_seconds']), parent=self.root):
            return
        # Confirm time grid on session.
        self.session.confirm_time_grid(config)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('节拍网格已保存为新版本；音符、踏板和声部标记均未改变。')

    def stage_hesitation_correction(self):
        from .hesitation import hesitation_plan, uniform_ensemble_timing_proposals
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('自动修整 hesitation'):
            return
        # Current on session.
        self.session._current()
        # Reject this input when 'protection' not in self.draft_base.
        if 'protection' not in self.draft_base:
            raise ValueError('请先保存编辑范围，再自动修整 hesitation')
        # Use uniform ensemble timing proposals to compute result.
        result = uniform_ensemble_timing_proposals(self.session.piece)
        # Look up 'proposals' on result for proposals.
        proposals = result.get('proposals', [])
        # Handle the case where no proposals.
        if not proposals:
            # Set on grid status.
            self.grid_status.set('完整起音组已经落在统一6/8节点，或候选因锁/安全检查被排除；没有修改草稿。')
            return
        # Use hesitation plan to compute plan.
        plan = hesitation_plan(self.session.piece, proposals)
        if not messagebox.askyesno(self.t('自动修整 hesitation'),
                self.t('检测到 %d 个需要统一的和弦/起音组，涉及 %d 个音符。将全曲时序与衔接修整加入草稿供试听？') %
                (len(proposals), len(plan['operations'])), parent=self.root):
            return
        # Index the selected entries as notes.
        notes = {note['id']: note for note in self.draft_piece['notes']}
        # Process operation from plan['operations'].
        for operation in plan['operations']:
            # Merge these entries into notes[operation['note_id']].
            notes[operation['note_id']].update(operation['set'])
            self.draft_reasons[operation['note_id']] = operation['reason']
        # Sort.
        self.draft_piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
        # Validate piece.
        validate_piece(self.draft_piece)
        # Collect the selected entries as starts.
        starts = [row['start_after'] for row in proposals]
        padding = .8
        interval = (max(0., min(starts)-padding),
                    min(self.session.piece['duration_seconds'], max(starts)+padding))
        # Show draft.
        self._show_draft()
        # Set on start.
        self.start.set(str(interval[0]))
        # Set on end.
        self.end.set(str(interval[1]))
        # Show range.
        self.show_range()
        details = '；'.join('%.2fs→%.2fs' % (row['start_before'], row['start_after'])
                           for row in proposals[:12])
        # Handle the case where len(proposals) > 12.
        if len(proposals) > 12:
            # Accumulate details for this step.
            details += '；另%d处' % (len(proposals)-12)
        # Set on grid status.
        self.grid_status.set('已把 %d 个完整和弦/起音组修整加入未保存草稿：%s。请先用“听修整前/后”比较；不满意可放弃修改。' %
                             (len(proposals), details))

    # Play timing draft.
    def play_timing_draft(self, after):
        # Require player.
        self.require_player()
        # Reject this input when after and (not self.has_draft()).
        if after and not self.has_draft():
            raise ValueError('当前没有 hesitation 修整草稿')
        # Stop.
        self.stop()
        # Use interval to compute start, end.
        start, end = self.interval()
        # Choose piece based on after.
        piece = self.draft_piece if after else self.draft_base
        # Play piece on player.
        self.player.play_piece(piece, start, end)
        # Assemble the tuple for playback kind, playback start.
        self.playback_kind, self.playback_start = 'midi', start
        # Assemble the tuple for loop target.
        self.loop_target = ('midi', deepcopy(piece), (start, end))
        # Set on message.
        self.message.set('正在播放 hesitation 修整后草稿' if after else '正在播放修整前保存版本')

    def selected_id(self):
        # Use selection on notes to compute selected.
        selected = self.notes.selection()
        # Reject this input when no selected.
        if not selected:
            raise ValueError('请先选择一个音符')
        # Reject this input when len(self.selected_note_ids) > 1.
        if len(self.selected_note_ids) > 1:
            raise ValueError('当前框选多个音符；请点击一个音符再进行单音操作')
        return selected[0]

    # Select note.
    def select_note(self, _=None):
        # Exit early when self.syncing_selection.
        if self.syncing_selection:
            return
        # Handle the case where self.notes.selection().
        if self.notes.selection():
            # Use next to compute note.
            note = next(n for n in self.draft_piece['notes'] if n['id'] == self.notes.selection()[0])
            # Process field, var from self.fields.items().
            for field, var in self.fields.items():
                # Set on var.
                var.set(str(note[field]))
            self.selected_note_ids = [note['id']]
            self.selected_interval = (note['start'], min(note['end'], self.session.piece['duration_seconds']))
            # Select on roll.
            self.roll.select(self.selected_note_ids, self.selected_interval)
            # Update location.
            self.update_location()

    # Update location.
    def update_location(self):
        # Handle the case where self.selected_interval.
        if self.selected_interval:
            a, b = self.selected_interval
            # Set on location.
            self.location.set('%.3f–%.3f 秒 · %d 个音符 · 当前查看版本（选中不改变编辑权限）' %
                              (a, b, len(self.selected_note_ids)))
        else:
            # Set on location.
            self.location.set('请点击音符或拖框选片段')

    def roll_selected(self, ids, interval):
        # Assemble the tuple for selected note ids, selected interval.
        self.selected_note_ids, self.selected_interval = list(ids), interval
        self.syncing_selection = True
        try:
            # Handle the case where interval.
            if interval:
                # Set on start.
                self.start.set(str(interval[0]))
                # Set on end.
                self.end.set(str(interval[1]))
                # Populate notes.
                self.populate_notes()
            # Selection remove on notes.
            self.notes.selection_remove(*self.notes.selection())
            # Handle the case where len(ids) == 1.
            if len(ids) == 1:
                # Selection set on notes.
                self.notes.selection_set(ids[0])
                # Use next to compute note.
                note = next(n for n in self.draft_piece['notes'] if n['id'] == ids[0])
                # Process field, var from self.fields.items().
                for field, var in self.fields.items():
                    # Set on var.
                    var.set(str(note[field]))
            else:
                # Process var from self.fields.values().
                for var in self.fields.values():
                    # Set on var.
                    var.set('')
            # Treeview queues its virtual selection event; flush while guarded.
            self.root.update_idletasks()
        finally:
            self.syncing_selection = False
        # Update location.
        self.update_location()

    def add_mark(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('保存问题标记'):
            return
        # Current on session.
        self.session._current()
        # Reject this input when not self.selected_interval.
        if not self.selected_interval:
            raise ValueError('请先在音符图上点选或框选问题位置')
        # Reject this input when not self.problem.get().strip().
        if not self.problem.get().strip():
            raise ValueError('请描述这个位置的问题，例如“这里似乎漏了一个低音”')
        # Stale marks stay in their historical version; never rebind old locations silently.
        marks = deepcopy(self.session.marks['marks']) if self.session.marks['status'] == 'located' else []
        a, b = self.selected_interval
        # Collect this entry in marks.
        marks.append(dict(id='mark-'+uuid.uuid4().hex, start=a, end=b,
                          note_ids=list(self.selected_note_ids), comment=self.problem.get().strip()))
        # Stop.
        self.stop()
        # Save marks on session.
        self.session.save_marks(marks)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('已保存问题位置和描述；音符、编辑权限与全曲核对状态不变。')

    def _selected_mark_identifier(self):
        # Use current on mark box to compute index.
        index = self.mark_box.current()
        # Reject this input when index < 0 or index >= len(self.session.marks['marks']).
        if index < 0 or index >= len(self.session.marks['marks']):
            raise ValueError('请先从下拉框选择一个问题标记')
        return self.session.marks['marks'][index]['id']

    def _managed_mark(self, ident):
        # Current on session.
        self.session._current()
        # Reject this input when self.session.marks['status'] != 'located'.
        if self.session.marks['status'] != 'located':
            raise ValueError('此标记的音符位置已失效；请切换历史版本查看，或在当前版本重新定位')
        # Use next to compute index.
        index = next((number for number, mark in enumerate(self.session.marks['marks'])
                      if mark['id'] == ident), None)
        # Handle a missing index.
        if index is None:
            raise ValueError('所选问题标记已不在当前版本；请重新选择')
        return index, deepcopy(self.session.marks['marks'][index])

    # Set mark resolved.
    def set_mark_resolved(self, resolved):
        # Require idle.
        self.require_idle()
        # Use selected mark identifier to compute ident.
        ident = self._selected_mark_identifier()
        if not self.resolve_draft('更新问题标记状态'):
            return
        # Use managed mark to compute index, mark.
        index, mark = self._managed_mark(ident)
        # Choose target based on resolved.
        target = 'resolved' if resolved else 'open'
        # Handle the case where mark.get('status', 'open') == target.
        if mark.get('status', 'open') == target:
            # Set on message.
            self.message.set('该标记已是所选状态，没有创建空版本。')
            return False
        # Use deepcopy to compute marks.
        marks = deepcopy(self.session.marks['marks'])
        marks[index]['status'] = target
        # Stop.
        self.stop()
        # Save marks on session.
        self.session.save_marks(marks)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('问题标记已设为“%s”；音符、编辑权限与全曲核对状态不变。' %
                         self.t('已解决' if resolved else '待处理'))
        return True

    def delete_mark(self):
        # Require idle.
        self.require_idle()
        # Use selected mark identifier to compute ident.
        ident = self._selected_mark_identifier()
        if not self.resolve_draft('删除问题标记'):
            return
        # Use managed mark to compute index, mark.
        index, mark = self._managed_mark(ident)
        if not messagebox.askyesno(
                self.t('删除问题标记'),
                self.t('删除这条问题标记？新版本不再显示它，旧历史版本仍保留。') + '\n' + mark['comment'],
                parent=self.root):
            return False
        # Use deepcopy to compute marks.
        marks = deepcopy(self.session.marks['marks'])
        del marks[index]
        # Stop.
        self.stop()
        # Save marks on session.
        self.session.save_marks(marks)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('问题标记已从新工作版本删除；旧历史版本仍保留。')
        return True

    # Select mark.
    def select_mark(self):
        # Use current on mark box to compute index.
        index = self.mark_box.current()
        # Exit early when index < 0.
        if index < 0:
            return
        mark = self.session.marks['marks'][index]
        # Handle the case where self.session.marks['status'] == 'needs_relocation'.
        if self.session.marks['status'] == 'needs_relocation':
            # Set on message.
            self.message.set('此标记属于音符变化前的版本，请切换历史版本查看；当前需重新定位：'+mark['comment'])
            return
        interval = (mark['start'], mark['end'])
        # Select on roll.
        self.roll.select(mark['note_ids'], interval)
        # Take the largest value for padding.
        padding = max(.2, (mark['end']-mark['start'])*.1)
        # Show interval on roll.
        self.roll.show_interval(max(0, mark['start']-padding), min(self.session.piece['duration_seconds'], mark['end']+padding))
        # Roll selected.
        self.roll_selected(mark['note_ids'], interval)
        # Set on problem.
        self.problem.set(mark['comment'])

    # Select flag.
    def select_flag(self):
        # Handle the case where self.flags.curselection().
        if self.flags.curselection():
            flag = self.session.analysis['review_flags'][self.flags.curselection()[0]]
            # Set on start.
            self.start.set(str(max(0, flag['start']-.3)))
            # Set on end.
            self.end.set(str(min(self.session.piece['duration_seconds'], flag['end']+.3)))
            # Populate notes.
            self.populate_notes()
            # Show interval on roll.
            self.roll.show_interval(*self.interval())
            # Select on roll.
            self.roll.select([], self.interval())
            # Roll selected.
            self.roll_selected([], self.interval())
            # Set on message.
            self.message.set(flag['message'])

    def full_range(self):
        # Set on start.
        self.start.set('0')
        # Set on end.
        self.end.set(str(self.session.piece['duration_seconds']))
        # Show range.
        self.show_range()

    # Show range.
    def show_range(self):
        # Populate notes.
        self.populate_notes()
        # Use interval to compute interval.
        interval = self.interval()
        # Show interval on roll.
        self.roll.show_interval(*interval)
        # Select on roll.
        self.roll.select([], interval)
        # Roll selected.
        self.roll_selected([], interval)

    # Stop.
    def stop(self):
        self.loop_target = None
        # Use getattr to compute independent stop.
        independent_stop = getattr(self, '_independent_output_stop', None)
        self._independent_output_stop = None
        # Handle the case where independent_stop.
        if independent_stop:
            # Independent stop.
            independent_stop()
        # Handle the case where self.player.
        if self.player:
            # Stop on player.
            self.player.stop()
        self.playback_kind = 'none'
        # Set cursor on roll.
        self.roll.set_cursor(None)
        # Set on message.
        self.message.set('已停止播放')

    def require_player(self):
        # Handle a missing player.
        if self.player is None:
            raise RuntimeError(self.playback_error)

    # Play midi.
    def play_midi(self):
        # Require player.
        self.require_player()
        # Stop.
        self.stop()
        # Read playback start from self.interval()[0].
        self.playback_start = self.interval()[0]
        # Play piece on player.
        self.player.play_piece(self.draft_piece, *self.interval())
        self.playback_kind = 'midi'
        # Assemble the tuple for loop target.
        self.loop_target = ('midi', deepcopy(self.draft_piece), self.interval())
        # Set on message.
        self.message.set('正在播放内存修改草稿的统一钢琴 MIDI' if self.has_draft()
                         else '正在播放所查看版本的统一钢琴 MIDI')

    # Play recording.
    def play_recording(self):
        # Require player.
        self.require_player()
        # Stop.
        self.stop()
        # Use interval to compute start, end.
        start, end = self.interval()
        # Handle a missing recording wav.
        if self.recording_wav is None:
            # Divide to calculate source.
            source = Path(self.folder.name) / 'recording.source'
            # Handle the case where not source.exists().
            if not source.exists():
                # Export asset on store.
                store.export_asset(self.session.path, 'recording', source)
            # Set on message.
            self.message.set('正在解码托管的原手机录音…')
            # Update idletasks on root.
            self.root.update_idletasks()
            # Divide to calculate wav.
            wav = Path(self.folder.name) / ('recording-' + uuid.uuid4().hex + '.wav')
            # Decode recording.
            decode_recording(source, wav)
            self.recording_wav = wav
        offset = self.session.binding['start_seconds']
        # Play recording on player.
        self.player.play_recording(self.recording_wav, start+offset, end+offset)
        self.playback_kind = 'recording'
        self.loop_target = ('recording', None, (start, end))
        # Set on message.
        self.message.set('正在播放原手机录音；位置按已登记的片段映射换算')

    def reload(self):
        if not self.resolve_draft('刷新工作版本'):
            return
        # Stop.
        self.stop()
        # Refresh on session.
        self.session.refresh()
        # Refresh view.
        self.refresh_view()

    # Select version.
    def select_version(self):
        # Use get on version to compute requested.
        requested = self.version.get()
        if not self.resolve_draft('切换版本'):
            # Set on version.
            self.version.set(self.session.piece['version_id'])
            return
        # Stop.
        self.stop()
        # Refresh on session.
        self.session.refresh(requested)
        # Refresh view.
        self.refresh_view()

    def correct(self, kind):
        # Require idle.
        self.require_idle()
        # Stop.
        self.stop()
        # Current on session.
        self.session._current()
        # Reject this input when 'protection' not in self.draft_base.
        if 'protection' not in self.draft_base:
            raise ValueError('请先选择秒数范围并点击“保存范围”，再校正音符')
        # Choose ident based on kind == 'add'.
        ident = 'user-' + uuid.uuid4().hex[:12] if kind == 'add' else self.selected_id()
        # Use strip to compute reason.
        reason = self.reason.get().strip()
        # Reject this input when no reason.
        if not reason:
            raise ValueError('操作说明不能为空')
        # Index the selected entries as notes.
        notes = {note['id']: note for note in self.draft_piece['notes']}
        # Handle the case where kind == 'delete'.
        if kind == 'delete':
            # Collect the selected entries as self.draft_piece['notes'].
            self.draft_piece['notes'] = [note for note in self.draft_piece['notes'] if note['id'] != ident]
        else:
            # Index the selected entries as values.
            values = {key: (int(var.get()) if key in ('pitch', 'velocity') else float(var.get()))
                      for key, var in self.fields.items()}
            # Handle the case where kind == 'add'.
            if kind == 'add':
                # Collect this entry in self.draft_piece['notes'].
                self.draft_piece['notes'].append(dict(id=ident, **values, track=0, program=0,
                    origin='transcription_correction', confidence=None, activation_score=None,
                    velocity_source='user_correction'))
            else:
                # Merge these entries into notes[ident].
                notes[ident].update(values)
        # Sort.
        self.draft_piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
        self.draft_reasons[ident] = reason
        # Show draft.
        self._show_draft(None if kind == 'delete' else ident)

    def roll_edit(self, ident, changes, reason):
        """Stage one gesture; the user later commits all net changes atomically."""
        try:
            # Require idle.
            self.require_idle()
            # Stop.
            self.stop()
            # Current on session.
            self.session._current()
            # Reject this input when 'protection' not in self.draft_base.
            if 'protection' not in self.draft_base:
                raise ValueError('请先选择秒数范围并点击“保存范围”，再直接编辑音符')
            # Use next to compute note.
            note = next(n for n in self.draft_piece['notes'] if n['id'] == ident)
            # Index the selected entries as actual.
            actual = {key: value for key, value in changes.items() if note[key] != value}
            # Exit early when no actual.
            if not actual:
                return
            # Merge these entries into note.
            note.update(actual)
            # Sort.
            self.draft_piece['notes'].sort(key=lambda item: (item['start'], item['pitch'], item['id']))
            self.draft_reasons[ident] = reason
            # Show draft.
            self._show_draft(ident)
        except Exception as exc:
            # Set on message.
            self.message.set('卷帘修改未保存：' + str(exc))
            # Showerror on messagebox.
            messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
            # Draw on roll.
            self.roll.draw()

    # Open note editor.
    def open_note_editor(self, ident):
        try:
            # Require idle.
            self.require_idle()
            # Current on session.
            self.session._current()
            # Use next to compute note.
            note = next(n for n in self.draft_piece['notes'] if n['id'] == ident)
            # Use note edit dialog to compute changes.
            changes = note_edit_dialog(self.root, note, self.t)
            # Use the available changes.
            if changes is not None:
                # Roll edit.
                self.roll_edit(ident, changes, '钢琴卷帘右键精确编辑')
        except Exception as exc:
            # Set on message.
            self.message.set('无法打开音符编辑：' + str(exc))
            # Showerror on messagebox.
            messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)

    # Save protection.
    def save_protection(self, action):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('修改编辑范围与锁'):
            return
        # Stop.
        self.stop()
        # Current on session.
        self.session._current()
        # Use interval to compute start, end.
        start, end = self.interval()
        # Look up 'protection' on piece for current.
        current = self.session.piece.get('protection')
        # Choose config based on current.
        config = deepcopy(current) if current else dict(mode='Strict', selection=dict(start=start, end=end),
            allowed_range=dict(start=start, end=end), included_notes=[], locked_note_ids=[], locked_ranges=[])
        # Pop on config.
        config.pop('source', None)
        # Handle the case where action == 'range'.
        if action == 'range':
            # Use get on mode to compute config['mode'].
            config['mode'] = self.mode.get()
            # Snapshot config['selection'] as a dict.
            config['selection'] = dict(start=start, end=end)
            # Choose config['allowed_range'] based on self.mode.get() == 'Strict'.
            config['allowed_range'] = (dict(start=start, end=end) if self.mode.get() == 'Strict' else
                dict(start=0, end=self.session.piece['duration_seconds']) if self.mode.get() == 'Free' else
                dict(start=float(self.allowed_start.get()), end=float(self.allowed_end.get())))
            # Changing the scope discards old cross-boundary exceptions explicitly.
            config['included_notes'] = []
        elif action == 'note':
            # Order the entries for config['locked_note_ids'].
            config['locked_note_ids'] = sorted(set(config['locked_note_ids']) | {self.selected_id()})
        elif action == 'unlock':
            # Collect the selected entries as config['locked_note_ids'].
            config['locked_note_ids'] = [n for n in config['locked_note_ids'] if n != self.selected_id()]
        elif action == 'fragment':
            # Snapshot value as a dict.
            value = dict(start=start, end=end)
            # Handle the case where value not in config['locked_ranges'].
            if value not in config['locked_ranges']:
                # Collect value in config['locked_ranges'].
                config['locked_ranges'].append(value)
        elif action == 'clear_fragments':
            if not messagebox.askyesno(self.t('清除片段锁'), self.t('清除本保护层的全部片段锁？其他层的锁仍然生效。'), parent=self.root):
                return
            config['locked_ranges'] = []
        # Protect on session.
        self.session.protect(config)
        # Refresh view.
        self.refresh_view()

    def review(self, decision):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('修改全曲核对声明'):
            return
        # Stop.
        self.stop()
        if decision == 'user_confirmed' and not messagebox.askyesno(self.t('全曲核对声明'),
                self.t('是否已对照原录音核对整个当前版本，确认它足以代表实际演奏？这不会清除自动疑点，也不是准确率验收。'), parent=self.root):
            return
        # Review decision on session.
        self.session.review_decision(decision, self.reviewer.get(), self.reason.get())
        # Refresh view.
        self.refresh_view()

    # Restore.
    def restore(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('恢复历史版本'):
            return
        # Stop.
        self.stop()
        if dict(self.session.versions)[self.session.piece['version_id']] == 'candidate':
            raise ValueError('此版本是待试听候选，不能通过恢复历史来采用。采用流程将在下一阶段提供。')
        if messagebox.askyesno(self.t('恢复历史版本'), self.t('恢复此版本的音符、核对记录和全部保护设置？历史分支仍保留。'), parent=self.root):
            # Restore on session.
            self.session.restore()
            # Refresh view.
            self.refresh_view()

    def _selected_candidate_id(self):
        ident = self.session.piece['version_id']
        # Reject this input when dict(self.session.versions).get(ident) != 'candidate'.
        if dict(self.session.versions).get(ident) != 'candidate':
            raise ValueError('请先从版本列表查看一个待试听候选')
        return ident

    def adopt_candidate(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('采用整个候选'):
            return
        # Stop.
        self.stop()
        # Use selected candidate id to compute candidate id.
        candidate_id = self._selected_candidate_id()
        if not messagebox.askyesno(
                self.t('采用整个候选'),
                self.t('将重新校验候选父版、当前修订、完整依赖组、范围、锁和 MIDI，并原子保存为新的采用版本。继续？'),
                parent=self.root):
            return
        # Adopt candidate on session.
        self.session.adopt_candidate(candidate_id)
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('整个候选已原子采用为新的工作版本；候选档案和旧工作版均保留。')

    def decide_candidate_groups(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('原子提交分组决定'):
            return
        # Stop.
        self.stop()
        # Use selected candidate id to compute candidate id.
        candidate_id = self._selected_candidate_id()
        # Reject this input when self.candidate_groups_final.
        if self.candidate_groups_final:
            raise ValueError('此候选的分组决定已经提交，不能补选或改选')
        groups = self.session.piece['candidate']['plan']['slot']['groups']
        # Snapshot selected as a set.
        selected = set(self.candidate_group_list.curselection())
        # Collect the selected entries as accepted.
        accepted = [group['id'] for index, group in enumerate(groups) if index in selected]
        # Collect the selected entries as rejected.
        rejected = [group['id'] for index, group in enumerate(groups) if index not in selected]
        # Combine the values for summary.
        summary = self.t('接受完整组：') + (', '.join(accepted) or self.t('无')) + '\n' + \
                  self.t('拒绝完整组：') + (', '.join(rejected) or self.t('无'))
        if not messagebox.askyesno(
                self.t('原子提交分组决定'),
                summary + '\n\n' + self.t(
                    '将重新校验候选父版、当前修订、全部依赖组、范围、锁、路由和 MIDI。决定提交后不可从同一候选再补选；继续？'),
                parent=self.root):
            return
        # Use decide candidate groups on session to compute result.
        result = self.session.decide_candidate_groups(candidate_id, accepted)
        # Refresh view.
        self.refresh_view()
        # Handle the case where accepted.
        if accepted:
            # Set on message.
            self.message.set('已原子采用所选完整依赖组；拒绝组、候选、父版、反馈和历史均保留。')
        else:
            # Set on message.
            self.message.set('已明确拒绝候选的全部依赖组；工作版本未改变，决定和历史已保留。')

    # Save candidate feedback.
    def save_candidate_feedback(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('保存具体试听反馈'):
            return
        # Use selected candidate id to compute candidate id.
        candidate_id = self._selected_candidate_id()
        verdict = {self.t('喜欢并保留'): 'keep', self.t('需要改进'): 'needs_changes',
                   self.t('不采用'): 'reject'}[self.feedback_verdict.get()]
        # Use strip to compute comment.
        comment = self.feedback_comment.get().strip()
        # Reject this input when no comment.
        if not comment:
            raise ValueError('请写下具体听感，例如位置、问题和希望怎样变化')
        # Use interval to compute start, end.
        start, end = self.interval()
        # Save candidate feedback on session.
        self.session.save_candidate_feedback(
            candidate_id, verdict, comment, {'start': start, 'end': end})
        # Refresh view.
        self.refresh_view()
        # Set on feedback comment.
        self.feedback_comment.set('')
        # Set on message.
        self.message.set('试听反馈已保存并绑定候选、父版和选区；工作版本未改变。')

    # Prepare feedback regeneration.
    def prepare_feedback_regeneration(self):
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('用反馈准备下一批'):
            return
        # Use selected candidate id to compute candidate id.
        candidate_id = self._selected_candidate_id()
        # Use list candidate feedback on store to compute records.
        records = store.list_candidate_feedback(self.session.path, candidate_id)
        # Reject this input when no records.
        if not records:
            raise ValueError('请先保存一条具体试听反馈')
        from .candidate_adoption import regeneration_intent
        # Set on intent.
        self.intent.set(regeneration_intent(self.session.piece, records[-1]))
        self.feedback_regeneration_pending = True
        # Refresh on session.
        self.session.refresh()
        # Refresh view.
        self.refresh_view()
        # Set on message.
        self.message.set('已把反馈整理为可编辑的新创作要求；尚未联网或调用模型。请核对后再明确点击生成。')

    # Export.
    def export(self):
        if not self.resolve_draft('导出版本'):
            return
        # Use asksaveasfilename on filedialog to compute path.
        path = filedialog.asksaveasfilename(title=self.t('输入一个尚不存在的导出文件夹名'), parent=self.root)
        # Handle the case where path.
        if path:
            # Export version on store.
            store.export_version(self.session.path, path, self.session.piece['version_id'])
            # Set on message.
            self.message.set('已导出 piece.json 和 version.mid：' + path)

    # Export musicxml.
    def export_musicxml(self):
        if not self.resolve_draft('导出 MusicXML'):
            return
        # Use asksaveasfilename on filedialog to compute path.
        path = filedialog.asksaveasfilename(
            title=self.t('导出 MusicXML（不会补猜未知拍号、手别或声部）'),
            parent=self.root, defaultextension='.musicxml',
            filetypes=[(self.t('MusicXML 乐谱'), '*.musicxml')])
        # Handle the case where path.
        if path:
            # Export musicxml version on store.
            store.export_musicxml_version(
                self.session.path, path, self.session.piece['version_id'])
            # Set on message.
            self.message.set('已导出并往返核验 MusicXML：' + path)

    def _enable_sample_drop(self):
        # Handle the case where not getattr(self.root, 'sample_drop_available', False).
        if not getattr(self.root, 'sample_drop_available', False):
            # Use getattr to compute detail.
            detail = getattr(self.root, 'sample_drop_error', '')
            # Set on sample status.
            self.sample_status.set('系统文件拖放不可用；可使用“选择文件…”。仍只在本机登记，不转录、不上传：' + detail)
            return
        from tkinterdnd2 import COPY, DND_FILES
        self._drop_copy_action = COPY
        # Drop target register on sample drop zone.
        self.sample_drop_zone.drop_target_register(DND_FILES)
        # Dnd bind on sample drop zone.
        self.sample_drop_zone.dnd_bind('<<DropEnter>>', self._sample_drop_enter)
        # Dnd bind on sample drop zone.
        self.sample_drop_zone.dnd_bind('<<DropLeave>>', self._sample_drop_leave)
        # Dnd bind on sample drop zone.
        self.sample_drop_zone.dnd_bind('<<Drop>>', self._sample_drop)

    def _sample_drop_enter(self, _event):
        # Set on sample status.
        self.sample_status.set('松开鼠标以在本机登记此文件；不会转录或上传。')
        return self._drop_copy_action

    def _sample_drop_leave(self, _event):
        # Set on sample status.
        self.sample_status.set('拖入一个 M4A、MP3、WAV、MID 或 MIDI；仅在本机登记，不转录、不上传。')
        return self._drop_copy_action

    def _sample_drop(self, event):
        # Snapshot paths as a list.
        paths = list(self.root.tk.splitlist(event.data))
        try:
            # Register sample paths.
            self.register_sample_paths(paths)
        except Exception as exc:
            # Set on sample status.
            self.sample_status.set('本地登记失败：' + str(exc))
        return self._drop_copy_action

    # Choose sample.
    def choose_sample(self):
        # Use askopenfilename on filedialog to compute path.
        path = filedialog.askopenfilename(
            title=self.t('选择要在本机登记的素材'), parent=self.root,
            filetypes=[(self.t('钢琴素材（M4A、MP3、WAV、MID、MIDI）'),
                        ' '.join('*' + suffix for suffix in SUPPORTED_EXTENSIONS)),
                       (self.t('所有文件'), '*.*')])
        # Handle the case where path.
        if path:
            # Register sample paths.
            self.register_sample_paths([path])

    def register_sample_paths(self, paths):
        # Reject this input when len(paths) != 1.
        if len(paths) != 1:
            raise ValueError('每次只拖入一个文件')
        # Set on sample status.
        self.sample_status.set('正在本机计算哈希并登记；不会转录或上传…')
        # Update idletasks on root.
        self.root.update_idletasks()
        # Use register local sample to compute result.
        result = register_local_sample(paths[0])
        # Handle the case where result['status'] == 'already_registered'.
        if result['status'] == 'already_registered':
            # Use the remainder for text.
            text = '已识别重复文件，复用现有本地样本：%s · 未转录、未上传' % result['local_path']
        else:
            # Use the remainder for text.
            text = '已在本机登记 %s：%s · 未转录、未上传' % (
                result['source_name'], result['local_path'])
        # Set on sample status.
        self.sample_status.set(text)
        # Set on message.
        self.message.set(text)
        return result

    # Start account operation.
    def start_account_operation(self, operation):
        # Use the available account job.
        if self.account_job is not None:
            raise ValueError('账号操作正在进行；请等待或取消')
        # Use the available generation.
        if self.generation is not None:
            raise ValueError('正在生成；请等待结束或取消后再管理账号')
        # Use the available grid job.
        if self.grid_job is not None:
            raise ValueError('正在识别节拍与拍号；请等待本机分析结束')
        if operation == 'logout' and not messagebox.askyesno(
                self.t('退出账号'),
                self.t('退出当前 ChatGPT 套餐账号？本机令牌会清除；若远程撤销失败，界面会如实提示。'),
                parent=self.root):
            return
        # Prepare account job for this step.
        self.account_job = self.account_job_factory(
            operation, proxy=self.proxy.get().strip() or None)
        # Process button from self.account_buttons.
        for button in self.account_buttons:
            # Configure on button.
            button.configure(state='disabled')
        # Configure on account cancel button.
        self.account_cancel_button.configure(state='normal')
        # Set on account status.
        self.account_status.set({
            'status': '正在后台读取本机加密账号状态…',
            'login': '已打开系统浏览器，正在等待 ChatGPT 授权；可取消。',
            'reauthorize': '已打开系统浏览器，正在重新授权当前账号；可取消。',
            'models': '正在后台读取此 ChatGPT 套餐可用模型目录；不会调用模型。',
            'logout': '正在退出账号并尝试远程撤销授权…',
        }[operation])
        # Start on account job.
        self.account_job.start()

    def cancel_account_operation(self):
        # Use the available account job.
        if self.account_job is not None:
            # Cancel on account job.
            self.account_job.cancel()
            # Configure on account cancel button.
            self.account_cancel_button.configure(state='disabled')
            # Set on account status.
            self.account_status.set('已请求取消；正在等待当前安全步骤结束。')

    def poll_account_job(self):
        # Read job from self.
        job = self.account_job
        # Handle a missing job.
        if job is None:
            return
        # Process kind, value from job.drain().
        for kind, value in job.drain():
            self.account_job = None
            # Join on thread.
            job.thread.join()
            # Process button from self.account_buttons.
            for button in self.account_buttons:
                # Configure on button.
                button.configure(state='normal')
            # Configure on account cancel button.
            self.account_cancel_button.configure(state='disabled')
            # Handle the case where kind == 'complete'.
            if kind == 'complete':
                # Look up 'state' on value for state.
                state = value.get('state')
                # Handle the case where state == 'models_available'.
                if state == 'models_available':
                    # Look up 'models' on value for rows.
                    rows = value.get('models', [])
                    # Set on account models.
                    self.account_models.set('当前套餐可用模型：' + (
                        '、'.join('%s（%s）' % (row['name'], row['id']) for row in rows)
                        if rows else '目录为空'))
                    # Set on account status.
                    self.account_status.set('模型目录检查完成；未发送作品、提示或推理请求。')
                elif state == 'authenticated':
                    # Set on account status.
                    self.account_status.set('已登录 ChatGPT 套餐账号：%s；模型目录尚待检查。' %
                                            (value.get('email') or '邮箱未提供'))
                    # Set on account models.
                    self.account_models.set('模型可用性尚未检查。')
                elif state == 'signed_out':
                    # Look up 'notice' on value for notice.
                    notice = value.get('notice')
                    # Set on account status.
                    self.account_status.set('已退出本机账号。' + ((' ' + notice) if notice else ' 远程撤销已确认。'))
                    # Set on account models.
                    self.account_models.set('模型可用性尚未检查。')
                else:
                    # Look up 'accounts' on value for accounts.
                    accounts = value.get('accounts', [])
                    # Look up 'active' on value for active.
                    active = value.get('active')
                    # Use next to compute current.
                    current = next((row for row in accounts if row.get('id') == active), None)
                    # Set on account status.
                    self.account_status.set(
                        '当前已登录 ChatGPT 套餐账号：%s。' % (current.get('email') or '邮箱未提供')
                        if current and current.get('signed_in') else
                        '当前未登录 ChatGPT 套餐账号。')
            else:
                # Set on account status.
                self.account_status.set(('账号操作已取消：' if kind == 'cancelled' else '账号操作失败：') + value)
            # Handle the case where self.closing.
            if self.closing:
                # Close.
                self.close()
            break

    def poll(self):
        # Exit early when self.closed.
        if self.closed:
            return
        # After cancel on root.
        self.root.after_cancel(self.poll_id)
        # Poll generation.
        self.poll_generation()
        # Poll grid job.
        self.poll_grid_job()
        # Poll account job.
        self.poll_account_job()
        # Poll on climax panel.
        self.climax_panel.poll()
        # Exit early when self.closed.
        if self.closed:
            return
        try:
            # Handle the case where self.player.
            if self.player:
                # Prepare status for this step.
                status = self.player.status()
                if self.loop_target and self.loop_enabled.get() and status['mode'] == 'stopped':
                    kind, piece, (start, end) = self.loop_target
                    # Handle the case where kind == 'midi'.
                    if kind == 'midi':
                        # Play piece on player.
                        self.player.play_piece(piece, start, end)
                    else:
                        offset = self.session.binding['start_seconds']
                        # Play recording on player.
                        self.player.play_recording(self.recording_wav, start+offset, end+offset)
                    # Prepare status for this step.
                    status = self.player.status()
                # Handle the case where self.playback_kind != 'none' and status['mode'] == 'playing'.
                if self.playback_kind != 'none' and status['mode'] == 'playing':
                    # Use piece position to compute position.
                    position = piece_position(self.playback_kind, status['position_ms'], self.playback_start, self.session.binding['start_seconds'])
                    # Set cursor on roll.
                    self.roll.set_cursor(position)
                else:
                    # Set cursor on roll.
                    self.roll.set_cursor(None)
                # Choose source based on self.playback_kind == 'recording'.
                source = ('原手机录音 · 原始音色' if self.playback_kind == 'recording' else
                          self.player.device_name + ' · Acoustic Grand Piano')
                # Display.
                self.display(self.playback_label, '%s · %s · 播放位置 %.2f 秒（软件/设备计时，非声音同步测量）' %
                    (source, status['mode'], status['position_ms']/1000))
            else:
                # Display.
                self.display(self.playback_label, '播放不可用：' + self.playback_error)
        except Exception as exc:
            self.loop_target = None
            # Display.
            self.display(self.playback_label, '播放状态错误：' + str(exc))
        # Use after on root to compute poll id.
        self.poll_id = self.root.after(150, self.poll)

    # Close.
    def close(self):
        # Exit early when self.closed.
        if self.closed:
            return
        # Use the available job.
        if self.climax_panel.job is not None:
            # Cancel on climax panel.
            self.climax_panel.cancel()
            # Set on status.
            self.climax_panel.status.set('正在取消后台编配；结束后可关闭窗口。')
            return
        if self.generation is None and self.grid_job is None and self.account_job is None and self.has_draft():
            try:
                if not self.resolve_draft('关闭窗口'):
                    return
            except Exception as exc:
                # Set on message.
                self.message.set('未保存的修改仍保留：' + str(exc))
                # Showerror on messagebox.
                messagebox.showerror(self.t('操作未完成'), self.t(str(exc)), parent=self.root)
                return
        # Use the available generation.
        if self.generation is not None:
            self.closing = True
            # Stop.
            self.stop()
            # Cancel generation.
            self.cancel_generation()
            # Set on generation status.
            self.generation_status.set('正在取消并等待安全结束，随后关闭窗口。网络等待可能需60秒。')
            return
        # Use the available grid job.
        if self.grid_job is not None:
            self.closing = True
            # Stop.
            self.stop()
            # Set on grid status.
            self.grid_status.set('正在等待本机识别安全结束，随后关闭窗口。')
            return
        # Use the available account job.
        if self.account_job is not None:
            self.closing = True
            # Stop.
            self.stop()
            # Cancel account operation.
            self.cancel_account_operation()
            # Set on account status.
            self.account_status.set('正在取消账号操作并等待安全结束，随后关闭窗口。')
            return
        self.closed = True
        # After cancel on root.
        self.root.after_cancel(self.poll_id)
        # Tcl owns trace callbacks independently of widget destruction. Remove
        # them on the UI thread so a later worker cannot collect an old window.
        for variable, trace in self.range_traces:
            # Trace remove on variable.
            variable.trace_remove('write', trace)
        # Clear on range traces.
        self.range_traces.clear()
        # Clear on bindings.
        self.i18n.bindings.clear()
        try:
            # Handle the case where self.player.
            if self.player:
                # Close on player.
                self.player.close()
        finally:
            # Cleanup on folder.
            self.folder.cleanup()
            # Destroy on root.
            self.root.destroy()

    # Play comparison.
    def play_comparison(self, side):
        if not self.resolve_draft('候选 A/B 对比'):
            return
        # Handle a missing compare pair.
        if self.compare_pair is None:
            raise ValueError('请先从版本列表查看一个候选')
        # Stop.
        self.stop()
        # Refresh on session.
        self.session.refresh(self.compare_pair[side])
        # Refresh view.
        self.refresh_view()
        # Play midi.
        self.play_midi()
        # Set on message.
        self.message.set(('A：候选生成时的基准' if side == 0 else 'B：所选候选（未采用）') + '，从同一选区起点播放')

    def require_idle(self):
        # Use the available generation.
        if self.generation is not None:
            raise ValueError('正在生成；请等待结束或取消后再修改项目')
        # Use the available grid job.
        if self.grid_job is not None:
            raise ValueError('正在识别节拍与拍号；请等待本机分析结束')
        # Use the available account job.
        if self.account_job is not None:
            raise ValueError('账号操作正在进行；请等待或取消后再修改项目')

    def poll_grid_job(self):
        job = self.grid_job
        # Handle a missing job.
        if job is None:
            return
        # Process kind, value from job.drain().
        for kind, value in job.drain():
            self.grid_job = None
            # Join on thread.
            job.thread.join()
            # Configure on grid button.
            self.grid_button.configure(state='normal')
            # Handle the case where kind == 'complete'.
            if kind == 'complete':
                # Accept grid result.
                self._accept_grid_result(value)
                # Set on message.
                self.message.set('本机识别完成；候选尚未确认，也没有修改任何音符。')
            else:
                # Set on grid status.
                self.grid_status.set('识别未完成：' + value)
            # Handle the case where self.closing.
            if self.closing:
                # Close.
                self.close()
            break

    def use_melody_intent(self):
        # Require idle.
        self.require_idle()
        if messagebox.askyesno(self.t('应用旋律修整要求'),
                self.t('将替换当前创作要求为旋律与伴奏修整要求，继续？'), parent=self.root):
            # Set on intent.
            self.intent.set(self.t(MELODY_INTENT))

    # Start generation.
    def start_generation(self, provider=None, output=None):
        from .generation_job import GenerationJob
        from .candidate_provider import ChatGPTProvider
        # Require idle.
        self.require_idle()
        if not self.resolve_draft('启动 AI 生成'):
            return
        # Current on session.
        self.session._current()
        # Reject this input when 'protection' not in self.session.piece.
        if 'protection' not in self.session.piece:
            raise ValueError('请先保存编辑范围和锁，再生成候选')
        # Use strip to compute intent.
        intent = self.intent.get().strip()
        # Reject this input when no intent.
        if not intent:
            raise ValueError('请填写创作要求')
        if self.feedback_regeneration_pending and not messagebox.askyesno(
                self.t('反馈再生成需要新的外传确认'),
                self.t('这会发起一次新的模型请求，发送当前工作版的派生音符、分析、范围、锁、创作要求和你保存的文字反馈；不会发送原录音。旧调用许可不会复用。确认本次发送？'),
                parent=self.root):
            return
        # Stop.
        self.stop()
        # Choose output based on output.
        output = Path(output) if output else Path(self.session.path).resolve().parent / ('generation-'+uuid.uuid4().hex)
        # Prepare generation for this step.
        self.generation = GenerationJob(self.session.path, intent, self.session.revision, output,
            provider=provider or ChatGPTProvider(proxy=self.proxy.get().strip() or None))
        # Configure on generate button.
        self.generate_button.configure(state='disabled')
        # Configure on cancel button.
        self.cancel_button.configure(state='normal')
        # Set on generation status.
        self.generation_status.set('正在读取基准与准备请求…')
        # Start on generation.
        self.generation.start()
        self.feedback_regeneration_pending = False

    def cancel_generation(self):
        # Use the available generation.
        if self.generation is not None:
            # Set on cancelled.
            self.generation.cancelled.set()
            # Configure on cancel button.
            self.cancel_button.configure(state='disabled')
            # Set on generation status.
            self.generation_status.set('已请求取消；等待网络读取或校验结束，未提交结果不会写入项目。')

    def poll_generation(self):
        job = self.generation
        # Handle a missing job.
        if job is None:
            return
        # Process kind, value from job.drain().
        for kind, value in job.drain():
            # Handle the case where kind == 'progress'.
            if kind == 'progress':
                # Handle the case where not job.cancelled.is_set().
                if not job.cancelled.is_set():
                    # Set on generation status.
                    self.generation_status.set(value)
                continue
            self.generation = None
            job.thread.join()  # Terminal event is the worker's final operation.
            self.generate_button.configure(state='normal')
            # Configure on cancel button.
            self.cancel_button.configure(state='disabled')
            # Handle the case where kind == 'complete'.
            if kind == 'complete':
                # Use join on '; ' to compute summary.
                summary = '; '.join('%s: %s%s' % (s['strategy'], s['status'],
                    ' ('+s.get('reason', '')+')' if s.get('reason') else '') for s in value['slots'])
                # Set on generation status.
                self.generation_status.set(value['status'] + ' · ' + summary)
                # Handle the case where not self.closing.
                if not self.closing:
                    try:
                        # Reload.
                        self.reload()
                        # Set on message.
                        self.message.set('生成结果已保存；请从版本列表选择候选试听。工作版未被替换。')
                    except Exception as error:
                        # Set on message.
                        self.message.set('生成已保存，但刷新失败：' + str(error))
            else:
                # Set on generation status.
                self.generation_status.set(('已取消' if kind == 'cancelled' else '生成失败') + '：' + value)
            # Handle the case where self.closing.
            if self.closing:
                # Close.
                self.close()
            break


def launch(project=None):
    # Use create root to compute root.
    root = create_root()
    current = {}

    # Open project.
    def open_project(path):
        # Use review window to compute current['window'].
        current['window'] = ReviewWindow(root, path)

    try:
        # Choose current['window'] based on project.
        current['window'] = ReviewWindow(root, project) if project else HomeWindow(root, open_project)
    except Exception:
        # Destroy on root.
        root.destroy()
        raise
    # Mainloop on root.
    root.mainloop()
