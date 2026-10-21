"""Small native Windows review window; no server, cloud account or web client."""

from copy import deepcopy
from pathlib import Path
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
from .ui_language import Language, LABELS, SETTINGS, EN, load_language, save_language


def create_root():
    # Keep Tk geometry and Windows physical screenshot coordinates consistent.
    import os
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    # A fixed logical typography scale prevents Windows' inherited high-DPI
    # font sizes from clipping controls in the compact desktop layout.
    root.tk.call('tk', 'scaling', 4/3)
    from tkinter import font
    for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont'):
        font.nametofont(name).configure(size=10)
    ttk.Style(root).configure('Treeview', rowheight=23)
    return root


class ReviewWindow:
    def __init__(self, root, project, player_factory=WindowsPlayer, language=None, settings_path=SETTINGS):
        self.root = root
        self.settings_path = settings_path
        self.i18n = Language(language or load_language(settings_path))
        self.language_choice = tk.StringVar(root, value=next(k for k, v in LABELS.items() if v == self.i18n.language))
        self.i18n.bind('title', root.title, '钢琴创作助手 · 录音核对')
        width, height = min(1180, root.winfo_screenwidth()-80), min(850, root.winfo_screenheight()-100)
        self.root.geometry('%dx%d+30+30' % (width, height))
        self.root.minsize(min(1080, width), min(760, height))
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
        self.closing = False
        self.closed = False
        self.compare_pair = None
        self.loop_target = None
        self.loop_enabled = tk.BooleanVar(value=False)
        self.intent = tk.StringVar(value='保留可辨认的旋律动机、演奏感和有效原意，判断伴奏是否支持旋律及乐句发展。可保留和声而调整织体、节奏、音区或留白，也可适度改善和声；难度接近原版，不为变化而变化，原版合适时请明确建议保留。')
        self.proxy = tk.StringVar()
        self.generation_status = self.i18n.variable(root, '从当前工作版本生成；请先保存范围和锁。')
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
        self.location = self.i18n.variable(root, '点击音符或拖框选片段，再描述问题。')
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
        self._translate_defaults()
        self._refresh_candidate()
        self._refresh_marks_and_flags()
        locks = protected_ids(self.session.piece)
        for ident in self.notes.get_children():
            self.notes.set(ident, 'locked', self.t('锁') if ident in locks else '')
        # Language is a local UI preference, never a project revision.
        try:
            save_language(language, self.settings_path)
        except OSError:
            self.message.set(self.t('语言已切换，但无法保存偏好；下次启动可能恢复默认语言。'))

    def button(self, parent, text, function):
        ttk.Button(parent, text=text, command=self.action(function)).pack(side='left', padx=3, pady=3)

    def _build(self):
        body = ttk.Frame(self.root, padding=12)
        body.pack(fill='both', expand=True)
        header = ttk.Frame(body)
        header.pack(fill='x')
        ttk.Label(header, text='录音核对与校正', font=('Microsoft YaHei UI', 18, 'bold')).pack(side='left')
        self.language_box = ttk.Combobox(header, textvariable=self.language_choice,
                                        values=list(LABELS), state='readonly', width=10)
        self.language_box.pack(side='right')
        self.language_box.bind('<<ComboboxSelected>>', lambda _: self.set_language(LABELS[self.language_choice.get()]))
        ttk.Label(header, text='语言 / Language').pack(side='right', padx=6)
        ttk.Label(body, textvariable=self.overview, wraplength=1100).pack(anchor='w', pady=5)
        versions = ttk.Frame(body)
        versions.pack(fill='x')
        ttk.Label(versions, text='查看版本').pack(side='left')
        self.version_box = ttk.Combobox(versions, textvariable=self.version, state='readonly', width=40)
        self.version_box.pack(side='left', padx=5)
        self.version_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_version)())
        self.button(versions, '刷新工作版本', self.reload)
        self.button(versions, '恢复此历史版本', self.restore)
        self.button(versions, '导出此版本', self.export)
        playback = ttk.LabelFrame(body, text='试听选区（秒）', padding=6)
        playback.pack(fill='x', pady=6)
        for label, var in [('从', self.start), ('到', self.end)]:
            ttk.Label(playback, text=label).pack(side='left')
            ttk.Entry(playback, textvariable=var, width=10).pack(side='left', padx=3)
        self.button(playback, '显示选区音符', self.show_range)
        self.button(playback, '全段', self.full_range)
        self.button(playback, '听原手机录音', self.play_recording)
        self.button(playback, '听钢琴 MIDI', self.play_midi)
        self.button(playback, '停止', self.stop)
        comparison = ttk.Frame(body)
        comparison.pack(fill='x')
        ttk.Checkbutton(comparison, text='循环当前片段', variable=self.loop_enabled).pack(side='left')
        self.button(comparison, 'A：听候选基准', lambda: self.play_comparison(0))
        self.button(comparison, 'B：听所选候选', lambda: self.play_comparison(1))
        ttk.Label(comparison, text='先查看一个候选；A/B 均从同一选区起点播放。').pack(side='left', padx=6)
        self.playback_label = ttk.Label(body, text='')
        self.playback_label.pack(anchor='w')
        ttk.Label(body, text='原录音独立音色；MIDI 固定同一钢琴音源。局部左边界持续音会重新起音，边界余响不等于完整演奏。',
                  wraplength=1100).pack(anchor='w')
        panes = ttk.Panedwindow(body, orient='horizontal')
        panes.pack(fill='both', expand=True, pady=8)
        visual = ttk.Notebook(panes)
        panes.add(visual, weight=4)
        self.roll = PianoRoll(visual, self.roll_selected)
        candidate_panel = ttk.Frame(visual)
        visual.add(candidate_panel, text='候选修改说明')
        self.candidate_text = tk.Text(candidate_panel, height=8, wrap='word')
        candidate_scroll = ttk.Scrollbar(candidate_panel, command=self.candidate_text.yview)
        self.candidate_text.configure(yscrollcommand=candidate_scroll.set)
        candidate_scroll.pack(side='right', fill='y')
        self.candidate_text.pack(fill='both', expand=True)
        visual.add(self.roll, text='音符图 · 橙色选中 / 灰色锁定')
        visual.select(self.roll)
        table = ttk.Frame(visual)
        visual.add(table, text='音符明细')
        columns = ('name', 'pitch', 'start', 'end', 'velocity', 'locked')
        self.notes = ttk.Treeview(table, columns=columns, show='tree headings', selectmode='browse', height=10)
        self.notes.heading('#0', text='音符 ID')
        self.notes.column('#0', width=125)
        for column, label in zip(columns, ('音名', 'MIDI', '起音 秒', '结束 秒', '力度', '锁定')):
            self.notes.heading(column, text=label)
            self.notes.column(column, width=65, stretch=True)
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.notes.yview)
        self.notes.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.notes.pack(fill='both', expand=True)
        self.notes.bind('<<TreeviewSelect>>', self.select_note)
        flags = ttk.LabelFrame(panes, text='建议回听的位置（不会自动改音）', padding=5)
        panes.add(flags, weight=1)
        self.flags = tk.Listbox(flags, exportselection=False, width=35)
        self.flags.pack(fill='both', expand=True)
        self.flags.bind('<<ListboxSelect>>', lambda _: self.action(self.select_flag)())
        problem = ttk.LabelFrame(body, text='标记问题 · 仅记录疑点，不代表修正或核对完成', padding=5)
        problem.pack(fill='x')
        ttk.Label(problem, textvariable=self.location).pack(anchor='w')
        entry = ttk.Frame(problem)
        entry.pack(fill='x')
        ttk.Entry(entry, textvariable=self.problem).pack(side='left', fill='x', expand=True)
        self.button(entry, '保存问题标记', self.add_mark)
        self.mark_box = ttk.Combobox(problem, state='readonly', width=80)
        self.mark_box.pack(fill='x', pady=3)
        self.mark_box.bind('<<ComboboxSelected>>', lambda _: self.action(self.select_mark)())
        advanced = ttk.Notebook(body)
        advanced.pack(fill='x', pady=5)
        editing = ttk.Frame(advanced)
        protecting = ttk.Frame(advanced)
        reviewing = ttk.Frame(advanced)
        advanced.add(editing, text='精细校正')
        advanced.add(protecting, text='编辑权限与锁')
        advanced.add(reviewing, text='全曲核对声明')
        generating = ttk.Frame(advanced)
        advanced.add(generating, text='AI 生成')
        ttk.Entry(generating, textvariable=self.intent).pack(fill='x', padx=6, pady=4)
        generation_controls = ttk.Frame(generating)
        generation_controls.pack(fill='x')
        ttk.Label(generation_controls, text='代理（直连留空）').pack(side='left')
        ttk.Entry(generation_controls, textvariable=self.proxy, width=28).pack(side='left')
        self.generate_button = ttk.Button(generation_controls, text='生成三个候选', command=self.action(self.start_generation))
        self.generate_button.pack(side='left', padx=5)
        self.cancel_button = ttk.Button(generation_controls, text='取消生成', command=self.cancel_generation, state='disabled')
        self.cancel_button.pack(side='left')
        ttk.Label(generating, text='使用已登录 ChatGPT 套餐 / gpt-6.1-sol；发送音符、分析和要求，原录音不上传。').pack(anchor='w', padx=6)
        ttk.Label(generating, textvariable=self.generation_status, wraplength=1050).pack(anchor='w', padx=6)
        edit = ttk.LabelFrame(editing, text='音符校正 · 保存后自动重新分析', padding=6)
        edit.pack(fill='x')
        for field, label in [('pitch', 'MIDI 音高'), ('start', '起音'), ('end', '结束'), ('velocity', '力度')]:
            ttk.Label(edit, text=label).pack(side='left')
            ttk.Entry(edit, textvariable=self.fields[field], width=8).pack(side='left', padx=3)
        self.button(edit, '保存修改', lambda: self.correct('update'))
        self.button(edit, '新增音符', lambda: self.correct('add'))
        self.button(edit, '删除所选', lambda: self.correct('delete'))
        reason = ttk.Frame(editing)
        reason.pack(fill='x', pady=4)
        ttk.Label(reason, text='操作说明').pack(side='left')
        ttk.Entry(reason, textvariable=self.reason).pack(side='left', fill='x', expand=True, padx=5)
        protection = ttk.LabelFrame(protecting, text='编辑范围与锁定 · 显式保存后生效', padding=6)
        protection.pack(fill='x', pady=4)
        ttk.Combobox(protection, textvariable=self.mode, values=['Strict', 'Adjacent', 'Free'],
                     state='readonly', width=9).pack(side='left')
        ttk.Label(protection, text='Adjacent 实际允许范围').pack(side='left', padx=4)
        for var in (self.allowed_start, self.allowed_end):
            ttk.Entry(protection, textvariable=var, width=8).pack(side='left', padx=3)
        self.button(protection, '保存范围', lambda: self.save_protection('range'))
        self.button(protection, '锁定音符', lambda: self.save_protection('note'))
        self.button(protection, '解除此层音符锁', lambda: self.save_protection('unlock'))
        self.button(protection, '锁定选区', lambda: self.save_protection('fragment'))
        self.button(protection, '清除此层片段锁', lambda: self.save_protection('clear_fragments'))
        self.scope_label = ttk.Label(protecting, wraplength=1100)
        self.scope_label.pack(anchor='w')
        review = ttk.LabelFrame(reviewing, text='人工核对声明（覆盖整个当前版本；局部试听不代表全曲核对）', padding=6)
        review.pack(fill='x', pady=5)
        ttk.Label(review, text='核对人').pack(side='left')
        ttk.Entry(review, textvariable=self.reviewer, width=16).pack(side='left', padx=3)
        self.button(review, '已核对全曲', lambda: self.review('user_confirmed'))
        self.button(review, '暂时跳过，保持未核对', lambda: self.review('skipped'))
        self.button(review, '重新标为待核对', lambda: self.review('pending'))
        ttk.Label(body, textvariable=self.message, wraplength=1100).pack(anchor='w', pady=5)

    def interval(self):
        import math
        start, end = float(self.start.get()), float(self.end.get())
        if not all(math.isfinite(x) for x in (start, end)) or not 0 <= start < end <= self.session.piece['duration_seconds']:
            raise ValueError('请选择作品时长内的有效秒数范围')
        return start, end

    def _refresh_candidate(self):
        s = self.session
        kind = dict(s.versions)[s.piece['version_id']]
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
                lines.append('\n' + group['id'] + '：' + group['reason'])
                for op in group['operations']:
                    change = changes[op['note_id']]
                    lines.append('%s %s：%s → %s；%s%s' % (op['op'], op['note_id'],
                        change['before'], change['after'], op['reason'],
                        self.t('（超出原选区，位于允许范围）') if change.get('outside_selection') else ''))
            self.candidate_text.insert('end', '\n'.join(lines))
        else:
            self.candidate_text.insert('end', self.t('在上方版本列表选择 candidate- 开头的候选，可查看实际变化与理由，并试听或导出。候选不会自动成为工作版本。'))
        self.candidate_text.configure(state='disabled')

    def refresh_view(self):
        s = self.session
        kind = dict(s.versions)[s.piece['version_id']]
        self._refresh_candidate()
        self.version_box.configure(values=[v for v, _ in s.versions])
        self.version.set(s.piece['version_id'])
        status = '用户已声明全曲核对' if s.review['status'] == 'user_confirmed' else '未核对'
        self.overview.set('%s | %s | %s | %d 个音符 | %.3f 秒' %
                          (Path(s.path).name, '待试听候选（未采用）' if kind == 'candidate' else '当前工作版' if s.head == s.piece['version_id'] else '历史只读版',
                           status, len(s.piece['notes']), s.piece['duration_seconds']))
        self.roll.set_piece(s.piece)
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
        self.display(self.scope_label, ('已保存：%s；选区 %s；允许 %s；单音锁 %d；片段锁 %d。' %
                                  (p['mode'], p['selection'], p['allowed_range'], len(p['locked_note_ids']), len(p['locked_ranges']))
                                  if p else '尚未保存局部范围：请先选择范围并点击“保存范围”，默认 Strict。已有其他层约束始终生效。'))
        self.message.set('已载入并重新分析；核对流程：' + s.review['workflow'])

    def _refresh_marks_and_flags(self, reset=False):
        s = self.session
        selected = -1 if reset else self.mark_box.current()
        stale = s.marks['status'] == 'needs_relocation'
        self.mark_box.configure(values=['%s %.2f–%.2f s · %s' %
            (self.t('待重新定位' if stale else '疑点'), m['start'], m['end'], m['comment']) for m in s.marks['marks']])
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
        locks = protected_ids(self.session.piece)
        for note in self.session.piece['notes']:
            if note['start'] < end and note['end'] > start:
                self.notes.insert('', 'end', iid=note['id'], text=note['id'], values=(
                    note_name(note['pitch']), note['pitch'], '%.3f' % note['start'], '%.3f' % note['end'], note['velocity'],
                    self.t('锁') if note['id'] in locks else ''))
        self.message.set('已显示 %.3f–%.3f 秒内音符（含跨界音）。' % (start, end))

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
            note = next(n for n in self.session.piece['notes'] if n['id'] == self.notes.selection()[0])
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
                note = next(n for n in self.session.piece['notes'] if n['id'] == ids[0])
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
        self.player.play_piece(self.session.piece, *self.interval())
        self.playback_kind = 'midi'
        self.loop_target = ('midi', deepcopy(self.session.piece), self.interval())
        self.message.set('正在播放所查看版本的统一钢琴 MIDI')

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
        self.stop()
        self.session.refresh()
        self.refresh_view()

    def select_version(self):
        self.stop()
        self.session.refresh(self.version.get())
        self.refresh_view()

    def correct(self, kind):
        self.require_idle()
        self.stop()
        self.session._current()
        if 'protection' not in self.session.piece:
            raise ValueError('请先选择秒数范围并点击“保存范围”，再校正音符')
        ident = 'user-' + uuid.uuid4().hex[:12] if kind == 'add' else self.selected_id()
        operation = dict(op=kind, note_id=ident, reason=self.reason.get())
        if kind != 'delete':
            operation['set'] = {k: (int(v.get()) if k in ('pitch', 'velocity') else float(v.get()))
                                for k, v in self.fields.items()}
        if not messagebox.askyesno(self.t('保存音符校正'), self.t('将保存一个新校正版本并重新分析，确认继续？'), parent=self.root):
            return
        self.session.correct([operation])
        self.refresh_view()

    def save_protection(self, action):
        self.require_idle()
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
        self.stop()
        if decision == 'user_confirmed' and not messagebox.askyesno(self.t('全曲核对声明'),
                self.t('是否已对照原录音核对整个当前版本，确认它足以代表实际演奏？这不会清除自动疑点，也不是准确率验收。'), parent=self.root):
            return
        self.session.review_decision(decision, self.reviewer.get(), self.reason.get())
        self.refresh_view()

    def restore(self):
        self.require_idle()
        self.stop()
        if dict(self.session.versions)[self.session.piece['version_id']] == 'candidate':
            raise ValueError('此版本是待试听候选，不能通过恢复历史来采用。采用流程将在下一阶段提供。')
        if messagebox.askyesno(self.t('恢复历史版本'), self.t('恢复此版本的音符、核对记录和全部保护设置？历史分支仍保留。'), parent=self.root):
            self.session.restore()
            self.refresh_view()

    def export(self):
        path = filedialog.asksaveasfilename(title=self.t('输入一个尚不存在的导出文件夹名'), parent=self.root)
        if path:
            store.export_version(self.session.path, path, self.session.piece['version_id'])
            self.message.set('已导出 piece.json 和 version.mid：' + path)

    def poll(self):
        if self.closed:
            return
        self.root.after_cancel(self.poll_id)
        self.poll_generation()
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
        if self.generation is not None:
            self.closing = True
            self.stop()
            self.cancel_generation()
            self.generation_status.set('正在取消并等待安全结束，随后关闭窗口。网络等待可能需60秒。')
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

    def start_generation(self, provider=None, output=None):
        from .generation_job import GenerationJob
        from .candidate_provider import ChatGPTProvider
        self.require_idle()
        self.session._current()
        if 'protection' not in self.session.piece:
            raise ValueError('请先保存编辑范围和锁，再生成候选')
        intent = self.intent.get().strip()
        if not intent:
            raise ValueError('请填写创作要求')
        self.stop()
        output = Path(output) if output else Path(self.session.path).resolve().parent / ('generation-'+uuid.uuid4().hex)
        self.generation = GenerationJob(self.session.path, intent, self.session.revision, output,
            provider=provider or ChatGPTProvider(proxy=self.proxy.get().strip() or None))
        self.generate_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        self.generation_status.set('正在读取基准与准备请求…')
        self.generation.start()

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
    language = Language(load_language())
    if project is None:
        root.withdraw()
        project = filedialog.askopenfilename(title=language.text('打开本地钢琴项目'), filetypes=[(language.text('钢琴项目'), '*.piano')])
        if not project:
            root.destroy()
            return
        root.deiconify()
    try:
        ReviewWindow(root, project)
    except Exception:
        root.destroy()
        raise
    root.mainloop()
