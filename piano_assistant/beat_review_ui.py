"""Small Tk beat editor shared by ReviewWindow and standalone local audition."""
import argparse
import copy
import json
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import beat_review as br
from .ui_theme import COLORS
from .ui_language import Language


# Group the state and operations for beat review window.
class BeatReviewWindow:
    # Set up the beat review window state and dependencies.
    def __init__(self, parent, document, archive, editor_state=None, player_factory=None, language=None):
        # Choose i18n based on isinstance(language, Language).
        self.i18n = language if isinstance(language, Language) else Language(language or 'en')
        # Use toplevel on tk to compute window.
        self.window = tk.Toplevel(parent)
        # Title on window.
        self.window.title(self.i18n.text('拍点候选与人工确认 · 不修改演奏'))
        # Geometry on window.
        self.window.geometry('1320x820')
        self.editor_state = editor_state
        # Prepare history for this step.
        self.history = br.History(archive)
        # Use read on history to compute head.
        head = self.history.read()
        # Choose expected revision based on head.
        self.expected_revision = head['revision'] if head else 0
        # Prepare edit for this step.
        self.edit = br.EditSession(document)
        # Normalize main mode to a boolean.
        self.main_mode = bool(document.get('pulse_layers'))
        self.selected = None
        self.drag_start = None
        self.player = None
        self.decoded_binding = None
        self.midi_render_binding = None
        self.player_factory = player_factory
        # Use temporary directory on tempfile to compute folder.
        self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
        # Use variable on i18n to compute message.
        self.message = self.i18n.variable(self.window)
        # Use string var on tk to compute seconds.
        self.seconds = tk.StringVar(self.window)
        # Use string var on tk to compute downbeat.
        self.downbeat = tk.StringVar(self.window, value=self.i18n.text('未知'))
        # Use string var on tk to compute meter.
        self.meter = tk.StringVar(self.window)
        # Use string var on tk to compute unit.
        self.unit = tk.StringVar(self.window, value='unknown')
        # Use boolean var on tk to compute disconnected.
        self.disconnected = tk.BooleanVar(self.window, value=True)
        # Use string var on tk to compute revision choice.
        self.revision_choice = tk.StringVar(self.window)
        # Use string var on tk to compute anchor text.
        self.anchor_text = tk.StringVar(self.window)
        # Use boolean var on tk to compute anchor continuous.
        self.anchor_continuous = tk.BooleanVar(self.window, value=False)
        # Pack.
        ttk.Label(self.window, text='候选 ≠ 整体确认。灰=MIDI起音，蓝=原候选，绿=已试听认为合适的原位置，紫=待听补点，橙=人工首拍。', wraplength=1140).pack(anchor='w', padx=12, pady=6)
        # Use label on ttk to compute source label.
        self.source_label = ttk.Label(self.window, wraplength=1140)
        # Pack on source label.
        self.source_label.pack(anchor='w', padx=12)
        # Pack.
        ttk.Label(self.window, text='录音按登记偏移单独对照：尚未声学验证。拍点、首拍、拍号分别设置；未标出的边界保持未知。',
                  foreground='#e5b46d').pack(anchor='w', padx=18, pady=8)
        # Prepare canvas for this step.
        self.canvas = tk.Canvas(self.window, background=COLORS['canvas'],
                                height=270, highlightthickness=0)
        # Pack on canvas.
        self.canvas.pack(fill='both', expand=True, padx=12, pady=8)
        # Bind on canvas.
        self.canvas.bind('<Configure>', lambda _: self.draw())
        # Bind on canvas.
        self.canvas.bind('<ButtonPress-1>', self.press)
        # Bind on canvas.
        self.canvas.bind('<B1-Motion>', self.drag)
        # Bind on canvas.
        self.canvas.bind('<ButtonRelease-1>', self.release)
        # Bind on canvas.
        self.canvas.bind('<Double-Button-1>', lambda e: self.run(lambda: self.add(self.time_at(e.x))))
        # Use frame on ttk to compute fields.
        fields = ttk.Frame(self.window)
        # Pack on fields.
        fields.pack(fill='x', padx=12)
        # Process each label, variable, width.
        for label, variable, width in ([('原曲秒', self.seconds, 11)] if self.main_mode else
                                      [('原曲秒', self.seconds, 11), ('拍号（空=未知）', self.meter, 9)]):
            # Pack.
            ttk.Label(fields, text=label).pack(side='left', padx=4)
            # Pack.
            ttk.Entry(fields, textvariable=variable, width=width,
                      style='Muse.Metric.TEntry').pack(side='left')
        # Handle the case where not self.main_mode.
        if not self.main_mode:
            # Pack.
            ttk.Combobox(fields, textvariable=self.downbeat,
                         values=[self.i18n.text(value) for value in ('未知', '首拍', '非首拍')],
                         width=14, state='readonly').pack(side='left', padx=6)
            # Pack.
            ttk.Combobox(fields, textvariable=self.unit, values=['unknown', 'quarter', 'eighth', 'dotted_quarter'], width=15, state='readonly').pack(side='left')
        else:
            # Pack.
            ttk.Label(fields, text='主拍候选 ≠ 四分音符；本轮不设置拍号/小节首拍').pack(side='left', padx=8)
        # Pack.
        ttk.Checkbutton(fields, text='前方断开/停顿/未知', variable=self.disconnected).pack(side='left', padx=5)
        # Button.
        self.button(fields, '应用所选拍点', self.apply_fields)
        # Use frame on ttk to compute edit.
        edit = ttk.Frame(self.window)
        # Pack on edit.
        edit.pack(fill='x', padx=12, pady=6)
        # Button.
        self.button(edit, '按输入秒添加（或双击空处）', lambda: self.add(float(self.seconds.get())))
        # Button.
        self.button(edit, '删除所选', self.delete)
        # Button.
        self.button(edit, '撤销', lambda: self.undo(False))
        # Button.
        self.button(edit, '重做', lambda: self.undo(True))
        # Handle the case where not self.main_mode.
        if not self.main_mode:
            # Button.
            self.button(edit, '重生成新候选草稿', self.regenerate)
        # Use frame on ttk to compute pulse.
        pulse = ttk.Frame(self.window)
        # Pack on pulse.
        pulse.pack(fill='x', padx=12, pady=3)
        # Pack.
        ttk.Label(pulse, text='脉冲过密可试另一层级（仍为候选，不确定首拍）：').pack(side='left')
        # Button.
        self.button(pulse, 'B 的主拍相位 1' if self.main_mode else '当前拍点隔点保留：奇数位', lambda: self.thin(0))
        # Button.
        self.button(pulse, 'B 的主拍相位 2' if self.main_mode else '当前拍点隔点保留：偶数位', lambda: self.thin(1))
        # Handle the case where self.main_mode.
        if self.main_mode:
            # Geometry on window.
            self.window.geometry('1420x900')
            # Use frame on ttk to compute anchors.
            anchors = ttk.Frame(self.window)
            # Pack on anchors.
            anchors.pack(fill='x', padx=12, pady=4)
            # Pack.
            ttk.Label(anchors, text='少量锚点：试听秒:相对拍序；例如 0.5:0; 2.5:4（例子不代表本曲）').pack(anchor='w')
            # Pack.
            ttk.Entry(anchors, textvariable=self.anchor_text, width=65).pack(side='left')
            # Pack.
            ttk.Checkbutton(anchors, text='我指定锚点之间持续拍（长停顿仍不补）', variable=self.anchor_continuous).pack(side='left')
            # Button.
            self.button(anchors, '预览锚点修正', self.apply_anchors)
        # Use frame on ttk to compute audio.
        audio = ttk.Frame(self.window)
        # Pack on audio.
        audio.pack(fill='x', padx=12, pady=4)
        # Button.
        self.button(audio, '听当前保存版 MIDI', lambda: self.play('midi'))
        # Button.
        self.button(audio, 'MIDI + 当前拍点', lambda: self.play('midi_clicks'))
        # Button.
        self.button(audio, '听原录音', lambda: self.play('audio'))
        # Button.
        self.button(audio, '录音 + 当前拍点（登记偏移）', lambda: self.play('clicks'))
        # Button.
        self.button(audio, '停止', self.stop)
        # Use frame on ttk to compute save.
        save = ttk.Frame(self.window)
        # Pack on save.
        save.pack(fill='x', padx=12, pady=6)
        # Button.
        self.button(save, '另存候选版本', lambda: self.save(False))
        # Button.
        self.button(save, '我已听审：确认当前拍点', lambda: self.save(True))
        # Button.
        self.button(save, '导出可选模型上下文', self.export_context)
        # Button.
        self.button(save, '取消未保存修改 / 关闭', self.close)
        # Use frame on ttk to compute past.
        past = ttk.Frame(self.window)
        # Pack on past.
        past.pack(fill='x', padx=12, pady=4)
        # Use combobox on ttk to compute revision box.
        self.revision_box = ttk.Combobox(past, textvariable=self.revision_choice, state='readonly', width=28)
        # Pack on revision box.
        self.revision_box.pack(side='left')
        # Button.
        self.button(past, '恢复此历史为待确认草稿', self.restore)
        # Button.
        self.button(past, '重载最新版本', self.reload)
        # Pack.
        ttk.Label(self.window, textvariable=self.message, wraplength=1130).pack(fill='x', padx=12, pady=8)
        # Protocol on window.
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        # Refresh.
        self.refresh()
        # Widgets on i18n.
        self.i18n.widgets(self.window)

    def button(self, parent, label, callback):
        # Pack.
        ttk.Button(parent, text=label, command=lambda: self.run(callback)).pack(side='left', padx=3)

    # Run.
    def run(self, callback):
        try:
            # Callback.
            callback()
        except Exception as error:
            # Set on message.
            self.message.set(str(error))
            # Showerror on messagebox.
            messagebox.showerror(self.i18n.text('拍点操作未完成'),
                                 self.i18n.text(str(error)), parent=self.window)

    def fresh(self):
        # Require fresh on br.
        br.require_fresh(self.edit.value, self.editor_state)

    # Refresh.
    def refresh(self):
        # Read d from edit.
        d = self.edit.value
        lo, hi = d['selection_seconds']
        # Handle the case where self.main_mode.
        if self.main_mode:
            layers=d['pulse_layers']
            # Set on anchor text.
            self.anchor_text.set('; '.join('%.6f:%d'%(a['seconds']-lo,a['ordinal']) for a in layers.get('anchors', [])))
            # Set on anchor continuous.
            self.anchor_continuous.set(any(s.get('explicit_continuity') for s in layers.get('anchor_spans', [])))
        # Configure on source label.
        self.source_label.configure(text=self.i18n.text(
            '%s | %.5f–%.5f 秒 | 源 %s | %s | 记录：%s' % (
                Path(d['source_spec']['path']).name, lo, hi, d['source']['midi_sha256'][:12],
                d['status'], self.history.path), preserve_values=True))
        # Configure on revision box.
        self.revision_box.configure(values=['%s · %s' % v for v in self.history.versions()])
        try:
            # Fresh.
            self.fresh()
            # Set on message.
            self.message.set('主拍均待听审；下方细线为保留的B细分假设。红色区间缺点/变速/停顿未决；锚点仅修正两端范围，支持撤销/取消。' if self.main_mode else
                '低可信度启发式候选；无人工参考答案。拖动拍点、设置首拍/局部拍号后明确确认；关闭不会保存未提交修改。')
            if self.main_mode and layers.get('anchor_result_sha256') and layers['anchor_result_sha256']!=br.digest(br.canonical(d['beats'])):
                # Set on message.
                self.message.set('锚点修正后又编辑了拍点：锚点表仅作原依据，当前点以时间线为准；可撤销或重新预览锚点。')
        except Exception as error:
            # Set on message.
            self.message.set('已过期，禁止试听/保存/导出有效网格：' + str(error))
        # Draw.
        self.draw()

    def x_at(self, t):
        lo, hi = self.edit.value['selection_seconds']
        return 24+(t-lo)/(hi-lo)*max(1, self.canvas.winfo_width()-48)

    def time_at(self, x):
        lo, hi = self.edit.value['selection_seconds']
        return max(lo, min(hi-1e-6, lo+(x-24)/max(1, self.canvas.winfo_width()-48)*(hi-lo)))

    # Draw.
    def draw(self):
        # Delete on canvas.
        self.canvas.delete('all')
        lo, hi = self.edit.value['selection_seconds']
        # Configure on source label.
        self.source_label.configure(text=self.i18n.text(
            '%s | %.5f–%.5f 秒 | %s | 源 %s | %s' % (
                Path(self.edit.value['source_spec']['path']).name, lo, hi, self.edit.value['status'],
                self.edit.value['source']['midi_sha256'][:12], self.history.path),
            preserve_values=True))
        # Take the largest value for height.
        height = max(150, self.canvas.winfo_height())
        # Handle the case where self.main_mode.
        if self.main_mode:
            from .beat_gap_suggestions import heard_suitable
            # Read layers from self.edit.value['pulse_layers'].
            layers=self.edit.value['pulse_layers']
            dense=layers['dense_document']
            # Process e from layers['interval_evidence'].
            for e in layers['interval_evidence']:
                # Handle the case where e['status'] == 'unknown'.
                if e['status']=='unknown':
                    a,b=e['source_seconds']
                    # Create rectangle on canvas.
                    self.canvas.create_rectangle(
                        self.x_at(a), 28, self.x_at(b), height-35,
                        fill='#332731', outline='')
            # Process r from dense['beats'].
            for r in dense['beats']:
                # Create line on canvas.
                self.canvas.create_line(self.x_at(r['seconds']),height*.70,self.x_at(r['seconds']),height-35,
                    fill='#58c99f' if heard_suitable(dense,r) else '#b493ef')
        # Process t from self.edit.value['inference']['onset_seconds'].
        for t in self.edit.value['inference']['onset_seconds']:
            # Prepare x for this step.
            x = self.x_at(t)
            # Create line on canvas.
            self.canvas.create_line(x, height*.65, x, height-35, fill='#8290a1')
        # Process i from range(11).
        for i in range(11):
            # Combine the values for t.
            t = lo+(hi-lo)*i/10
            # Prepare x for this step.
            x = self.x_at(t)
            # Create text on canvas.
            self.canvas.create_text(x, height-18, text='%.2f' % t,
                                    fill=COLORS['muted'], font=('Consolas', 12))
        # Process row from self.edit.value['beats'].
        for row in self.edit.value['beats']:
            # Prepare x for this step.
            x = self.x_at(row['seconds'])
            from .beat_gap_suggestions import inferred, heard_suitable
            # Use heard suitable to compute accepted.
            accepted = heard_suitable(self.edit.value, row)
            # Handle the case where self.main_mode.
            if self.main_mode:
                from .main_pulse import segment_supported
                # Use segment supported to compute accepted.
                accepted = segment_supported(self.edit.value,row)
            # Choose color based on row['downbeat'] is True.
            color = (COLORS['note_selected'] if row['downbeat'] is True else
                     '#58c99f' if accepted else '#b493ef' if inferred(row) else '#7798d2')
            # Create line on canvas.
            self.canvas.create_line(x, 30, x, height-38, fill=color,
                width=3 if row['id'] == self.selected else 1, dash=(4, 3) if row['break_before'] else ())
            # Use text on i18n to compute label.
            label = self.i18n.text(
                ('前段合' if accepted else '锚' if row['origin']=='manual_main_anchor' else '主?')
                if self.main_mode else (
                    '首拍' if row['downbeat'] is True else '听合适' if accepted else '补?' if inferred(row) else '?'))
            # Handle the case where row['meter'].
            if row['meter']:
                # Accumulate label for this step.
                label += ' %s/%s' % (row['meter']['numerator'], row['meter']['denominator'])
            # Create text on canvas.
            self.canvas.create_text(x, 18, text=label, fill=color,
                                    font=('Segoe UI Semibold', 12))

    # Select.
    def select(self, ident):
        self.selected = ident
        # Use next to compute row.
        row = next((r for r in self.edit.value['beats'] if r['id'] == ident), None)
        # Handle the case where row.
        if row:
            # Set on seconds.
            self.seconds.set('%.6f' % row['seconds'])
            # Set on downbeat.
            self.downbeat.set(self.i18n.text(
                '未知' if row['downbeat'] is None else '首拍' if row['downbeat'] else '非首拍'))
            # Set on meter.
            self.meter.set('%s/%s' % (row['meter']['numerator'], row['meter']['denominator']) if row['meter'] else '')
            # Set on unit.
            self.unit.set(row['pulse_unit'])
            # Set on disconnected.
            self.disconnected.set(row['break_before'])
            # Handle the case where self.main_mode.
            if self.main_mode:
                from .main_pulse import segment_supported
                # Look up 'main_basis' on row for basis.
                basis=row.get('main_basis', {})
                # Set on message.
                self.message.set('原曲 %.6f / 试听 %.6f 秒；%s；状态 %s。%s %s' % (
                    row['seconds'],row['seconds']-self.edit.value['selection_seconds'][0],
                    row['origin'],basis.get('status','manual_candidate'),
                    '用户认为前段约吻合；不是逐点精确认证。' if segment_supported(self.edit.value,row) else '此主拍位置仍待听审。',
                    '已手动修改；原推断仅作历史依据。' if row['origin']=='manual' else basis.get('reason','')))
            elif row.get('inference_basis'):
                basis = row['inference_basis']
                from .beat_gap_suggestions import heard_suitable
                # Choose prefix based on heard_suitable(self.edit.value, row).
                prefix = ('此原位置已试听认为合适（不代表整体网格确认）。' if heard_suitable(self.edit.value, row)
                          else '原听审位置已编辑，需重新试听。' if row['id'] in self.edit.value.get('point_reviews', {}) else '本点仍待听审。')
                # Set on message.
                self.message.set(prefix + '推测补点%s；原建议 %.6f 秒，依据 %s；两侧周期 %.4f→%.4f 秒，低可信度。可拖动、删除、撤销或取消。' % (
                    '（已人工编辑）' if row['origin'] == 'manual' else '', basis['suggested_seconds'],
                    ' / '.join(basis['anchor_ids']), basis['left_period_seconds'], basis['right_period_seconds']))
            else:
                # Set on message.
                self.message.set('所选为原始检测候选或人工点；来源 %s，未包含休止补点推测。是否确认以当前版本状态为准。' % row['origin'])
        # Draw.
        self.draw()

    def press(self, event):
        # Take the smallest value for nearest.
        nearest = min(self.edit.value['beats'], key=lambda r: abs(self.x_at(r['seconds'])-event.x), default=None)
        # Select.
        self.select(nearest['id'] if nearest and abs(self.x_at(nearest['seconds'])-event.x) <= 9 else None)
        # Choose drag start based on self.selected.
        self.drag_start = event.x if self.selected else None

    def drag(self, event):
        # Use the available drag start.
        if self.drag_start is not None:
            # Set on seconds.
            self.seconds.set('%.6f' % self.time_at(event.x))
            # Delete on canvas.
            self.canvas.delete('drag')
            # Create line on canvas.
            self.canvas.create_line(event.x, 30, event.x, self.canvas.winfo_height()-35, fill='#d83838', tags='drag')

    def release(self, event):
        if self.drag_start is not None and abs(event.x-self.drag_start) > 2:
            # Run.
            self.run(lambda: self.move(self.selected, self.time_at(event.x)))
        self.drag_start = None
        # Draw.
        self.draw()

    # Move.
    def move(self, ident, seconds):
        # Stop.
        self.stop()
        # Merge these entries into edit.
        self.edit.update(ident, seconds=seconds)
        # Select.
        self.select(ident)

    def add(self, seconds):
        # Stop.
        self.stop()
        # Collect seconds in edit.
        self.edit.add(seconds)
        # Select.
        self.select(next(r['id'] for r in self.edit.value['beats'] if r['seconds'] == seconds))

    def delete(self):
        # Stop.
        self.stop()
        # Handle the case where self.selected.
        if self.selected:
            # Delete on edit.
            self.edit.delete(self.selected)
            # Select.
            self.select(None)

    # Apply fields.
    def apply_fields(self):
        # Stop.
        self.stop()
        # Reject this input when not self.selected.
        if not self.selected:
            raise ValueError('先点选拍点')
        meter = None
        # Handle the case where self.meter.get().strip().
        if self.meter.get().strip():
            # Use map to compute n, d.
            n, d = map(int, self.meter.get().split('/'))
            # Snapshot meter as a dict.
            meter = dict(numerator=n, denominator=d)
        # Use next to compute downbeat.
        downbeat = next(value for label, value in
                        (('未知', None), ('首拍', True), ('非首拍', False))
                        if self.downbeat.get() in (label, self.i18n.text(label)))
        # Merge these entries into edit.
        self.edit.update(self.selected, seconds=float(self.seconds.get()), meter=meter,
            downbeat=downbeat,
            pulse_unit=self.unit.get(), break_before=self.disconnected.get())
        # Select.
        self.select(self.selected)

    def undo(self, redo):
        # Stop.
        self.stop()
        self.edit.redo() if redo else self.edit.undo()
        # Select.
        self.select(None)
        # Refresh.
        self.refresh()

    def thin(self, phase):
        # Stop.
        self.stop()
        # Handle the case where self.main_mode.
        if self.main_mode:
            from .main_pulse import phase_candidate
            layers=self.edit.value['pulse_layers']
            # Keep snapshot on br scoped to this block.
            with br.snapshot(self.edit.value['source_spec'],self.editor_state) as (snap,_):
                # Fresh.
                self.fresh()
                # Use phase candidate to compute value.
                value=phase_candidate(layers['dense_document'],phase,snap['notes'],layers['feedback'])
            # Replace on edit.
            self.edit.replace(value)
            # Select.
            self.select(None)
            # Refresh.
            self.refresh()
            return
        def reduce(rows):
            # Never bridge a known discontinuity when skipping a point.
            kept = []
            # Process i from range(phase, len(rows), 2).
            for i in range(phase, len(rows), 2):
                # Use deepcopy on copy to compute row.
                row = copy.deepcopy(rows[i])
                row['break_before'] = i < 2 or any(r['break_before'] for r in rows[max(0, i-1):i+1])
                row['downbeat'], row['meter'], row['pulse_unit'] = None, None, 'unknown'
                row['origin'] = 'manual_pulse_level_alternative'
                # Collect row in kept.
                kept.append(row)
            rows[:] = kept
        # Change on edit.
        self.edit.change(reduce)
        # Select.
        self.select(None)
        # Refresh.
        self.refresh()

    # Apply anchors.
    def apply_anchors(self):
        from .main_pulse import parse_anchors, constrain_with_anchors
        # Fresh.
        self.fresh()
        # Stop.
        self.stop()
        # Use parse anchors to compute anchors.
        anchors=parse_anchors(self.anchor_text.get(),self.edit.value['selection_seconds'])
        # Replace on edit.
        self.edit.replace(constrain_with_anchors(self.edit.value,anchors,self.anchor_continuous.get()))
        # Select.
        self.select(None)
        # Refresh.
        self.refresh()
        # Set on message.
        self.message.set('已在内存生成锚点修正。范围外未推断；红色/长停顿保持未知。听当前拍点后可另存候选、撤销或关闭取消。')

    def regenerate(self):
        # Stop.
        self.stop()
        # Use new candidate on br to compute value.
        value = br.new_candidate(self.edit.value['source_spec'], *self.edit.value['selection_seconds'], editor_state=self.editor_state)
        # Cleanup on folder.
        self.folder.cleanup()
        # Use temporary directory on tempfile to compute folder.
        self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
        # Prepare edit for this step.
        self.edit = br.EditSession(value)
        # Select.
        self.select(None)
        # Refresh.
        self.refresh()

    # Save.
    def save(self, confirmed):
        # Fresh.
        self.fresh()
        if confirmed and not messagebox.askyesno(
                self.i18n.text('明确确认'),
                self.i18n.text('确认你已听审当前拍点？仅保存当前标记，未知首拍/拍号继续未知；不移动音符，不写回原工程。'),
                parent=self.window):
            return
        # Use append on history to compute value.
        value = self.history.append(self.edit.value, self.expected_revision, confirm=confirmed, editor_state=self.editor_state)
        # Read expected revision from value['revision'].
        self.expected_revision = value['revision']
        # Prepare edit for this step.
        self.edit = br.EditSession(value)
        # Refresh.
        self.refresh()
        # Set on message.
        self.message.set('已保存 %s 版本 %d。原 MIDI 与录音未改动。' % (value['status'], value['revision']))

    def reload(self):
        # Stop.
        self.stop()
        # Use read on history to compute value.
        value = self.history.read()
        # Handle the case where value.
        if value:
            self.expected_revision = value['revision']
            # Prepare edit for this step.
            self.edit = br.EditSession(value)
            # Select.
            self.select(None)
            # Refresh.
            self.refresh()

    # Restore.
    def restore(self):
        # Stop.
        self.stop()
        # Normalize version to an integer.
        version = int(self.revision_choice.get().split(' · ')[0])
        # Use deepcopy on copy to compute value.
        value = copy.deepcopy(self.history.read(version))
        # Merge these entries into value.
        value.update(status='candidate', restored_from_revision=version)
        # Pop on value.
        value.pop('revision', None)
        # Prepare edit for this step.
        self.edit = br.EditSession(value)
        # Select.
        self.select(None)
        # Refresh.
        self.refresh()

    # Export context.
    def export_context(self):
        # Fresh.
        self.fresh()
        # Unsaved edits never retain the confirmed status of their parent.
        context = br.model_context(self.edit.value, self.editor_state, include_candidates=True)
        # Use asksaveasfilename on filedialog to compute path.
        path = filedialog.asksaveasfilename(
            parent=self.window, title=self.i18n.text('导出可选模型上下文'),
            defaultextension='.json', initialfile='beat-context.json')
        # Handle the case where path.
        if path:
            # Use resolve on Path(path) to compute target.
            target = Path(path).resolve()
            protected = [self.history.path.resolve(), Path(self.edit.value['source_spec']['path']).resolve()]
            # Handle the case where self.edit.value['source_spec'].get('audio').
            if self.edit.value['source_spec'].get('audio'):
                # Collect this entry in protected.
                protected.append(Path(self.edit.value['source_spec']['audio']).resolve())
            # Reject this input when target in protected.
            if target in protected:
                raise ValueError('不能覆盖源或历史档案')
            # Keep open on target scoped to this block.
            with target.open('x', encoding='utf-8') as stream:
                # Dump on json.
                json.dump(context, stream, ensure_ascii=False, indent=2)
            # Set on message.
            self.message.set('已导出明确标注 %s 的可选上下文，未调用模型。' % context['status'])

    # Stop.
    def stop(self):
        # Handle the case where self.player.
        if self.player:
            # Stop on player.
            self.player.stop()

    # Play.
    def play(self, kind):
        # Fresh.
        self.fresh()
        # Stop.
        self.stop()
        # Handle a missing player.
        if self.player is None:
            from .playback import WindowsPlayer
            self.player = (self.player_factory or WindowsPlayer)()
        d = self.edit.value
        start, end = d['selection_seconds']
        # Handle the case where kind == 'midi'.
        if kind == 'midi':
            # Keep snapshot on br scoped to this block.
            with br.snapshot(d['source_spec'], self.editor_state) as (snap, _):
                # Play piece on player.
                self.player.play_piece(snap['piece'], start, end)
            # Set on message.
            self.message.set('当前保存版 MIDI 钢琴试听；保留演奏秒数，片段左边界持续音会重新触发。')
            return
        import soundfile as sf
        from .audio import decode_audio
        # Use path to compute folder.
        folder = Path(self.folder.name)
        # Handle the case where kind == 'midi_clicks'.
        if kind == 'midi_clicks':
            import numpy as np
            from .climax_render import resolve_tools, run_process
            # Divide to calculate rendered midi.
            rendered_midi = folder/'midi-full.wav'
            if not rendered_midi.exists() or self.midi_render_binding != d['source']:
                # Use resolve tools to compute exe, font.
                exe, font = resolve_tools()
                # Keep snapshot on br scoped to this block.
                with br.snapshot(d['source_spec'], self.editor_state) as (snap, _):
                    # Write bytes.
                    (folder/'preview-source.mid').write_bytes(snap['raw'])
                # Run process.
                run_process([exe, '-ni', '-F', rendered_midi, '-r', '22050', '-g', '.6', font, folder/'preview-source.mid'], None, timeout=60)
                # Fresh.
                self.fresh()
                # Use deepcopy on copy to compute midi render binding.
                self.midi_render_binding = copy.deepcopy(d['source'])
            # Use read on sf to compute samples, sr.
            samples, sr = sf.read(str(rendered_midi), dtype='float32', always_2d=True)
            # Use render clicks on br to compute mixed.
            mixed = br.render_clicks(np.mean(samples, axis=1), sr, d)
            # Divide to calculate preview.
            preview = folder/'midi-clicks.wav'
            # Write on sf.
            sf.write(str(preview), mixed, sr, subtype='PCM_16')
            # Play recording on player.
            self.player.play_recording(preview, 0, len(mixed)/sr)
            # Set on message.
            self.message.set('原 MIDI 全长渲染后截段 + 当前拍点；保留源速度图/演奏时序，不涉及录音对齐。不改源文件。')
            return
        # Divide to calculate wav.
        wav = folder/'recording.wav'
        # Handle the case where self.decoded_binding != d['source'].
        if self.decoded_binding != d['source']:
            # Cleanup on folder.
            self.folder.cleanup()
            # Use temporary directory on tempfile to compute folder.
            self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
            # Use path to compute folder.
            folder = Path(self.folder.name)
            # Divide to calculate wav.
            wav = folder/'recording.wav'
        # Handle the case where not wav.exists().
        if not wav.exists():
            # Handle the case where d['source_spec']['kind'] == 'project'.
            if d['source_spec']['kind'] == 'project':
                from .project_store import export_asset
                # Divide to calculate original.
                original = folder/'recording.source'
                # Handle the case where not original.exists().
                if not original.exists():
                    # Export asset.
                    export_asset(d['source_spec']['path'], 'recording', original)
            else:
                # Look up 'audio' on d['source_spec'] for original.
                original = d['source_spec'].get('audio')
                # Reject this input when no original.
                if not original:
                    raise ValueError('此来源没有录音；不能猜测录音对应关系')
            # Decode audio.
            decode_audio(original, wav)
            # Fresh.
            self.fresh()
            # Use deepcopy on copy to compute decoded binding.
            self.decoded_binding = copy.deepcopy(d['source'])
        offset = d['source']['audio_mapping']['start_seconds']
        # Handle the case where kind == 'audio'.
        if kind == 'audio':
            # Play recording on player.
            self.player.play_recording(wav, start+offset, end+offset)
        else:
            # Use read on sf to compute samples, sr.
            samples, sr = sf.read(str(wav), dtype='float32')
            # Use render clicks on br to compute rendered.
            rendered = br.render_clicks(samples, sr, d, offset)
            # Divide to calculate preview.
            preview = folder/'clicks.wav'
            # Write on sf.
            sf.write(str(preview), rendered, sr, subtype='PCM_16')
            # Play recording on player.
            self.player.play_recording(preview, 0, len(rendered)/sr)
        # Set on message.
        self.message.set('录音按登记偏移 %.6f 秒对照；对齐尚未声学确认。高点击=人工首拍，低点击=普通/未知拍点。' % offset)

    # Close.
    def close(self):
        # Handle the case where self.player.
        if self.player:
            # Close on player.
            self.player.close()
        # Cleanup on folder.
        self.folder.cleanup()
        # Destroy on window.
        self.window.destroy()


def main():
    # Use argument parser on argparse to compute parser.
    parser = argparse.ArgumentParser(description=__doc__)
    # Add argument on parser.
    parser.add_argument('--archive', required=True, help='Existing beat review SQLite archive')
    # Use parse args on parser to compute args.
    args = parser.parse_args()
    # Use read to compute document.
    document = br.History(args.archive).read()
    # Handle a missing document.
    if document is None:
        # Error on parser.
        parser.error('Archive not found; generate a candidate first')
    # Handle the case where document['source_spec']['kind'] != 'midi'.
    if document['source_spec']['kind'] != 'midi':
        # Error on parser.
        parser.error('Project archives must be opened through the main editor live-state probe')
    # Use tk on tk to compute root.
    root = tk.Tk()
    # Withdraw on root.
    root.withdraw()
    # Use beat review window to compute panel.
    panel = BeatReviewWindow(root, document, args.archive)
    # Wait window on root.
    root.wait_window(panel.window)
    # Destroy on root.
    root.destroy()


# Handle the case where __name__ == '__main__'.
if __name__ == '__main__':
    # Main.
    main()
