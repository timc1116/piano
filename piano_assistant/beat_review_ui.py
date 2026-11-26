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


class BeatReviewWindow:
    def __init__(self, parent, document, archive, editor_state=None, player_factory=None, language=None):
        self.i18n = language if isinstance(language, Language) else Language(language or 'en')
        self.window = tk.Toplevel(parent)
        self.window.title(self.i18n.text('拍点候选与人工确认 · 不修改演奏'))
        self.window.geometry('1320x820')
        self.editor_state = editor_state
        self.history = br.History(archive)
        head = self.history.read()
        self.expected_revision = head['revision'] if head else 0
        self.edit = br.EditSession(document)
        self.main_mode = bool(document.get('pulse_layers'))
        self.selected = None
        self.drag_start = None
        self.player = None
        self.decoded_binding = None
        self.midi_render_binding = None
        self.player_factory = player_factory
        self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
        self.message = self.i18n.variable(self.window)
        self.seconds = tk.StringVar(self.window)
        self.downbeat = tk.StringVar(self.window, value=self.i18n.text('未知'))
        self.meter = tk.StringVar(self.window)
        self.unit = tk.StringVar(self.window, value='unknown')
        self.disconnected = tk.BooleanVar(self.window, value=True)
        self.revision_choice = tk.StringVar(self.window)
        self.anchor_text = tk.StringVar(self.window)
        self.anchor_continuous = tk.BooleanVar(self.window, value=False)
        ttk.Label(self.window, text='候选 ≠ 整体确认。灰=MIDI起音，蓝=原候选，绿=已试听认为合适的原位置，紫=待听补点，橙=人工首拍。', wraplength=1140).pack(anchor='w', padx=12, pady=6)
        self.source_label = ttk.Label(self.window, wraplength=1140)
        self.source_label.pack(anchor='w', padx=12)
        ttk.Label(self.window, text='录音按登记偏移单独对照：尚未声学验证。拍点、首拍、拍号分别设置；未标出的边界保持未知。',
                  foreground='#e5b46d').pack(anchor='w', padx=18, pady=8)
        self.canvas = tk.Canvas(self.window, background=COLORS['canvas'],
                                height=270, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True, padx=12, pady=8)
        self.canvas.bind('<Configure>', lambda _: self.draw())
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Double-Button-1>', lambda e: self.run(lambda: self.add(self.time_at(e.x))))
        fields = ttk.Frame(self.window)
        fields.pack(fill='x', padx=12)
        for label, variable, width in ([('原曲秒', self.seconds, 11)] if self.main_mode else
                                      [('原曲秒', self.seconds, 11), ('拍号（空=未知）', self.meter, 9)]):
            ttk.Label(fields, text=label).pack(side='left', padx=4)
            ttk.Entry(fields, textvariable=variable, width=width,
                      style='Muse.Metric.TEntry').pack(side='left')
        if not self.main_mode:
            ttk.Combobox(fields, textvariable=self.downbeat,
                         values=[self.i18n.text(value) for value in ('未知', '首拍', '非首拍')],
                         width=14, state='readonly').pack(side='left', padx=6)
            ttk.Combobox(fields, textvariable=self.unit, values=['unknown', 'quarter', 'eighth', 'dotted_quarter'], width=15, state='readonly').pack(side='left')
        else:
            ttk.Label(fields, text='主拍候选 ≠ 四分音符；本轮不设置拍号/小节首拍').pack(side='left', padx=8)
        ttk.Checkbutton(fields, text='前方断开/停顿/未知', variable=self.disconnected).pack(side='left', padx=5)
        self.button(fields, '应用所选拍点', self.apply_fields)
        edit = ttk.Frame(self.window)
        edit.pack(fill='x', padx=12, pady=6)
        self.button(edit, '按输入秒添加（或双击空处）', lambda: self.add(float(self.seconds.get())))
        self.button(edit, '删除所选', self.delete)
        self.button(edit, '撤销', lambda: self.undo(False))
        self.button(edit, '重做', lambda: self.undo(True))
        if not self.main_mode:
            self.button(edit, '重生成新候选草稿', self.regenerate)
        pulse = ttk.Frame(self.window)
        pulse.pack(fill='x', padx=12, pady=3)
        ttk.Label(pulse, text='脉冲过密可试另一层级（仍为候选，不确定首拍）：').pack(side='left')
        self.button(pulse, 'B 的主拍相位 1' if self.main_mode else '当前拍点隔点保留：奇数位', lambda: self.thin(0))
        self.button(pulse, 'B 的主拍相位 2' if self.main_mode else '当前拍点隔点保留：偶数位', lambda: self.thin(1))
        if self.main_mode:
            self.window.geometry('1420x900')
            anchors = ttk.Frame(self.window)
            anchors.pack(fill='x', padx=12, pady=4)
            ttk.Label(anchors, text='少量锚点：试听秒:相对拍序；例如 0.5:0; 2.5:4（例子不代表本曲）').pack(anchor='w')
            ttk.Entry(anchors, textvariable=self.anchor_text, width=65).pack(side='left')
            ttk.Checkbutton(anchors, text='我指定锚点之间持续拍（长停顿仍不补）', variable=self.anchor_continuous).pack(side='left')
            self.button(anchors, '预览锚点修正', self.apply_anchors)
        audio = ttk.Frame(self.window)
        audio.pack(fill='x', padx=12, pady=4)
        self.button(audio, '听当前保存版 MIDI', lambda: self.play('midi'))
        self.button(audio, 'MIDI + 当前拍点', lambda: self.play('midi_clicks'))
        self.button(audio, '听原录音', lambda: self.play('audio'))
        self.button(audio, '录音 + 当前拍点（登记偏移）', lambda: self.play('clicks'))
        self.button(audio, '停止', self.stop)
        save = ttk.Frame(self.window)
        save.pack(fill='x', padx=12, pady=6)
        self.button(save, '另存候选版本', lambda: self.save(False))
        self.button(save, '我已听审：确认当前拍点', lambda: self.save(True))
        self.button(save, '导出可选模型上下文', self.export_context)
        self.button(save, '取消未保存修改 / 关闭', self.close)
        past = ttk.Frame(self.window)
        past.pack(fill='x', padx=12, pady=4)
        self.revision_box = ttk.Combobox(past, textvariable=self.revision_choice, state='readonly', width=28)
        self.revision_box.pack(side='left')
        self.button(past, '恢复此历史为待确认草稿', self.restore)
        self.button(past, '重载最新版本', self.reload)
        ttk.Label(self.window, textvariable=self.message, wraplength=1130).pack(fill='x', padx=12, pady=8)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh()
        self.i18n.widgets(self.window)

    def button(self, parent, label, callback):
        ttk.Button(parent, text=label, command=lambda: self.run(callback)).pack(side='left', padx=3)

    def run(self, callback):
        try:
            callback()
        except Exception as error:
            self.message.set(str(error))
            messagebox.showerror(self.i18n.text('拍点操作未完成'),
                                 self.i18n.text(str(error)), parent=self.window)

    def fresh(self):
        br.require_fresh(self.edit.value, self.editor_state)

    def refresh(self):
        d = self.edit.value
        lo, hi = d['selection_seconds']
        if self.main_mode:
            layers=d['pulse_layers']
            self.anchor_text.set('; '.join('%.6f:%d'%(a['seconds']-lo,a['ordinal']) for a in layers.get('anchors', [])))
            self.anchor_continuous.set(any(s.get('explicit_continuity') for s in layers.get('anchor_spans', [])))
        self.source_label.configure(text=self.i18n.text(
            '%s | %.5f–%.5f 秒 | 源 %s | %s | 记录：%s' % (
                Path(d['source_spec']['path']).name, lo, hi, d['source']['midi_sha256'][:12],
                d['status'], self.history.path), preserve_values=True))
        self.revision_box.configure(values=['%s · %s' % v for v in self.history.versions()])
        try:
            self.fresh()
            self.message.set('主拍均待听审；下方细线为保留的B细分假设。红色区间缺点/变速/停顿未决；锚点仅修正两端范围，支持撤销/取消。' if self.main_mode else
                '低可信度启发式候选；无人工参考答案。拖动拍点、设置首拍/局部拍号后明确确认；关闭不会保存未提交修改。')
            if self.main_mode and layers.get('anchor_result_sha256') and layers['anchor_result_sha256']!=br.digest(br.canonical(d['beats'])):
                self.message.set('锚点修正后又编辑了拍点：锚点表仅作原依据，当前点以时间线为准；可撤销或重新预览锚点。')
        except Exception as error:
            self.message.set('已过期，禁止试听/保存/导出有效网格：' + str(error))
        self.draw()

    def x_at(self, t):
        lo, hi = self.edit.value['selection_seconds']
        return 24+(t-lo)/(hi-lo)*max(1, self.canvas.winfo_width()-48)

    def time_at(self, x):
        lo, hi = self.edit.value['selection_seconds']
        return max(lo, min(hi-1e-6, lo+(x-24)/max(1, self.canvas.winfo_width()-48)*(hi-lo)))

    def draw(self):
        self.canvas.delete('all')
        lo, hi = self.edit.value['selection_seconds']
        self.source_label.configure(text=self.i18n.text(
            '%s | %.5f–%.5f 秒 | %s | 源 %s | %s' % (
                Path(self.edit.value['source_spec']['path']).name, lo, hi, self.edit.value['status'],
                self.edit.value['source']['midi_sha256'][:12], self.history.path),
            preserve_values=True))
        height = max(150, self.canvas.winfo_height())
        if self.main_mode:
            from .beat_gap_suggestions import heard_suitable
            layers=self.edit.value['pulse_layers']
            dense=layers['dense_document']
            for e in layers['interval_evidence']:
                if e['status']=='unknown':
                    a,b=e['source_seconds']
                    self.canvas.create_rectangle(
                        self.x_at(a), 28, self.x_at(b), height-35,
                        fill='#332731', outline='')
            for r in dense['beats']:
                self.canvas.create_line(self.x_at(r['seconds']),height*.70,self.x_at(r['seconds']),height-35,
                    fill='#58c99f' if heard_suitable(dense,r) else '#b493ef')
        for t in self.edit.value['inference']['onset_seconds']:
            x = self.x_at(t)
            self.canvas.create_line(x, height*.65, x, height-35, fill='#8290a1')
        for i in range(11):
            t = lo+(hi-lo)*i/10
            x = self.x_at(t)
            self.canvas.create_text(x, height-18, text='%.2f' % t,
                                    fill=COLORS['muted'], font=('Consolas', 12))
        for row in self.edit.value['beats']:
            x = self.x_at(row['seconds'])
            from .beat_gap_suggestions import inferred, heard_suitable
            accepted = heard_suitable(self.edit.value, row)
            if self.main_mode:
                from .main_pulse import segment_supported
                accepted = segment_supported(self.edit.value,row)
            color = (COLORS['note_selected'] if row['downbeat'] is True else
                     '#58c99f' if accepted else '#b493ef' if inferred(row) else '#7798d2')
            self.canvas.create_line(x, 30, x, height-38, fill=color,
                width=3 if row['id'] == self.selected else 1, dash=(4, 3) if row['break_before'] else ())
            label = self.i18n.text(
                ('前段合' if accepted else '锚' if row['origin']=='manual_main_anchor' else '主?')
                if self.main_mode else (
                    '首拍' if row['downbeat'] is True else '听合适' if accepted else '补?' if inferred(row) else '?'))
            if row['meter']:
                label += ' %s/%s' % (row['meter']['numerator'], row['meter']['denominator'])
            self.canvas.create_text(x, 18, text=label, fill=color,
                                    font=('Segoe UI Semibold', 12))

    def select(self, ident):
        self.selected = ident
        row = next((r for r in self.edit.value['beats'] if r['id'] == ident), None)
        if row:
            self.seconds.set('%.6f' % row['seconds'])
            self.downbeat.set(self.i18n.text(
                '未知' if row['downbeat'] is None else '首拍' if row['downbeat'] else '非首拍'))
            self.meter.set('%s/%s' % (row['meter']['numerator'], row['meter']['denominator']) if row['meter'] else '')
            self.unit.set(row['pulse_unit'])
            self.disconnected.set(row['break_before'])
            if self.main_mode:
                from .main_pulse import segment_supported
                basis=row.get('main_basis', {})
                self.message.set('原曲 %.6f / 试听 %.6f 秒；%s；状态 %s。%s %s' % (
                    row['seconds'],row['seconds']-self.edit.value['selection_seconds'][0],
                    row['origin'],basis.get('status','manual_candidate'),
                    '用户认为前段约吻合；不是逐点精确认证。' if segment_supported(self.edit.value,row) else '此主拍位置仍待听审。',
                    '已手动修改；原推断仅作历史依据。' if row['origin']=='manual' else basis.get('reason','')))
            elif row.get('inference_basis'):
                basis = row['inference_basis']
                from .beat_gap_suggestions import heard_suitable
                prefix = ('此原位置已试听认为合适（不代表整体网格确认）。' if heard_suitable(self.edit.value, row)
                          else '原听审位置已编辑，需重新试听。' if row['id'] in self.edit.value.get('point_reviews', {}) else '本点仍待听审。')
                self.message.set(prefix + '推测补点%s；原建议 %.6f 秒，依据 %s；两侧周期 %.4f→%.4f 秒，低可信度。可拖动、删除、撤销或取消。' % (
                    '（已人工编辑）' if row['origin'] == 'manual' else '', basis['suggested_seconds'],
                    ' / '.join(basis['anchor_ids']), basis['left_period_seconds'], basis['right_period_seconds']))
            else:
                self.message.set('所选为原始检测候选或人工点；来源 %s，未包含休止补点推测。是否确认以当前版本状态为准。' % row['origin'])
        self.draw()

    def press(self, event):
        nearest = min(self.edit.value['beats'], key=lambda r: abs(self.x_at(r['seconds'])-event.x), default=None)
        self.select(nearest['id'] if nearest and abs(self.x_at(nearest['seconds'])-event.x) <= 9 else None)
        self.drag_start = event.x if self.selected else None

    def drag(self, event):
        if self.drag_start is not None:
            self.seconds.set('%.6f' % self.time_at(event.x))
            self.canvas.delete('drag')
            self.canvas.create_line(event.x, 30, event.x, self.canvas.winfo_height()-35, fill='#d83838', tags='drag')

    def release(self, event):
        if self.drag_start is not None and abs(event.x-self.drag_start) > 2:
            self.run(lambda: self.move(self.selected, self.time_at(event.x)))
        self.drag_start = None
        self.draw()

    def move(self, ident, seconds):
        self.stop()
        self.edit.update(ident, seconds=seconds)
        self.select(ident)

    def add(self, seconds):
        self.stop()
        self.edit.add(seconds)
        self.select(next(r['id'] for r in self.edit.value['beats'] if r['seconds'] == seconds))

    def delete(self):
        self.stop()
        if self.selected:
            self.edit.delete(self.selected)
            self.select(None)

    def apply_fields(self):
        self.stop()
        if not self.selected:
            raise ValueError('先点选拍点')
        meter = None
        if self.meter.get().strip():
            n, d = map(int, self.meter.get().split('/'))
            meter = dict(numerator=n, denominator=d)
        downbeat = next(value for label, value in
                        (('未知', None), ('首拍', True), ('非首拍', False))
                        if self.downbeat.get() in (label, self.i18n.text(label)))
        self.edit.update(self.selected, seconds=float(self.seconds.get()), meter=meter,
            downbeat=downbeat,
            pulse_unit=self.unit.get(), break_before=self.disconnected.get())
        self.select(self.selected)

    def undo(self, redo):
        self.stop()
        self.edit.redo() if redo else self.edit.undo()
        self.select(None)
        self.refresh()

    def thin(self, phase):
        self.stop()
        if self.main_mode:
            from .main_pulse import phase_candidate
            layers=self.edit.value['pulse_layers']
            with br.snapshot(self.edit.value['source_spec'],self.editor_state) as (snap,_):
                self.fresh()
                value=phase_candidate(layers['dense_document'],phase,snap['notes'],layers['feedback'])
            self.edit.replace(value)
            self.select(None)
            self.refresh()
            return
        def reduce(rows):
            # Never bridge a known discontinuity when skipping a point.
            kept = []
            for i in range(phase, len(rows), 2):
                row = copy.deepcopy(rows[i])
                row['break_before'] = i < 2 or any(r['break_before'] for r in rows[max(0, i-1):i+1])
                row['downbeat'], row['meter'], row['pulse_unit'] = None, None, 'unknown'
                row['origin'] = 'manual_pulse_level_alternative'
                kept.append(row)
            rows[:] = kept
        self.edit.change(reduce)
        self.select(None)
        self.refresh()

    def apply_anchors(self):
        from .main_pulse import parse_anchors, constrain_with_anchors
        self.fresh()
        self.stop()
        anchors=parse_anchors(self.anchor_text.get(),self.edit.value['selection_seconds'])
        self.edit.replace(constrain_with_anchors(self.edit.value,anchors,self.anchor_continuous.get()))
        self.select(None)
        self.refresh()
        self.message.set('已在内存生成锚点修正。范围外未推断；红色/长停顿保持未知。听当前拍点后可另存候选、撤销或关闭取消。')

    def regenerate(self):
        self.stop()
        value = br.new_candidate(self.edit.value['source_spec'], *self.edit.value['selection_seconds'], editor_state=self.editor_state)
        self.folder.cleanup()
        self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
        self.edit = br.EditSession(value)
        self.select(None)
        self.refresh()

    def save(self, confirmed):
        self.fresh()
        if confirmed and not messagebox.askyesno(
                self.i18n.text('明确确认'),
                self.i18n.text('确认你已听审当前拍点？仅保存当前标记，未知首拍/拍号继续未知；不移动音符，不写回原工程。'),
                parent=self.window):
            return
        value = self.history.append(self.edit.value, self.expected_revision, confirm=confirmed, editor_state=self.editor_state)
        self.expected_revision = value['revision']
        self.edit = br.EditSession(value)
        self.refresh()
        self.message.set('已保存 %s 版本 %d。原 MIDI 与录音未改动。' % (value['status'], value['revision']))

    def reload(self):
        self.stop()
        value = self.history.read()
        if value:
            self.expected_revision = value['revision']
            self.edit = br.EditSession(value)
            self.select(None)
            self.refresh()

    def restore(self):
        self.stop()
        version = int(self.revision_choice.get().split(' · ')[0])
        value = copy.deepcopy(self.history.read(version))
        value.update(status='candidate', restored_from_revision=version)
        value.pop('revision', None)
        self.edit = br.EditSession(value)
        self.select(None)
        self.refresh()

    def export_context(self):
        self.fresh()
        # Unsaved edits never retain the confirmed status of their parent.
        context = br.model_context(self.edit.value, self.editor_state, include_candidates=True)
        path = filedialog.asksaveasfilename(
            parent=self.window, title=self.i18n.text('导出可选模型上下文'),
            defaultextension='.json', initialfile='beat-context.json')
        if path:
            target = Path(path).resolve()
            protected = [self.history.path.resolve(), Path(self.edit.value['source_spec']['path']).resolve()]
            if self.edit.value['source_spec'].get('audio'):
                protected.append(Path(self.edit.value['source_spec']['audio']).resolve())
            if target in protected:
                raise ValueError('不能覆盖源或历史档案')
            with target.open('x', encoding='utf-8') as stream:
                json.dump(context, stream, ensure_ascii=False, indent=2)
            self.message.set('已导出明确标注 %s 的可选上下文，未调用模型。' % context['status'])

    def stop(self):
        if self.player:
            self.player.stop()

    def play(self, kind):
        self.fresh()
        self.stop()
        if self.player is None:
            from .playback import WindowsPlayer
            self.player = (self.player_factory or WindowsPlayer)()
        d = self.edit.value
        start, end = d['selection_seconds']
        if kind == 'midi':
            with br.snapshot(d['source_spec'], self.editor_state) as (snap, _):
                self.player.play_piece(snap['piece'], start, end)
            self.message.set('当前保存版 MIDI 钢琴试听；保留演奏秒数，片段左边界持续音会重新触发。')
            return
        import soundfile as sf
        from .audio import decode_audio
        folder = Path(self.folder.name)
        if kind == 'midi_clicks':
            import numpy as np
            from .climax_render import resolve_tools, run_process
            rendered_midi = folder/'midi-full.wav'
            if not rendered_midi.exists() or self.midi_render_binding != d['source']:
                exe, font = resolve_tools()
                with br.snapshot(d['source_spec'], self.editor_state) as (snap, _):
                    (folder/'preview-source.mid').write_bytes(snap['raw'])
                run_process([exe, '-ni', '-F', rendered_midi, '-r', '22050', '-g', '.6', font, folder/'preview-source.mid'], None, timeout=60)
                self.fresh()
                self.midi_render_binding = copy.deepcopy(d['source'])
            samples, sr = sf.read(str(rendered_midi), dtype='float32', always_2d=True)
            mixed = br.render_clicks(np.mean(samples, axis=1), sr, d)
            preview = folder/'midi-clicks.wav'
            sf.write(str(preview), mixed, sr, subtype='PCM_16')
            self.player.play_recording(preview, 0, len(mixed)/sr)
            self.message.set('原 MIDI 全长渲染后截段 + 当前拍点；保留源速度图/演奏时序，不涉及录音对齐。不改源文件。')
            return
        wav = folder/'recording.wav'
        if self.decoded_binding != d['source']:
            self.folder.cleanup()
            self.folder = tempfile.TemporaryDirectory(prefix='piano-beat-review-')
            folder = Path(self.folder.name)
            wav = folder/'recording.wav'
        if not wav.exists():
            if d['source_spec']['kind'] == 'project':
                from .project_store import export_asset
                original = folder/'recording.source'
                if not original.exists():
                    export_asset(d['source_spec']['path'], 'recording', original)
            else:
                original = d['source_spec'].get('audio')
                if not original:
                    raise ValueError('此来源没有录音；不能猜测录音对应关系')
            decode_audio(original, wav)
            self.fresh()
            self.decoded_binding = copy.deepcopy(d['source'])
        offset = d['source']['audio_mapping']['start_seconds']
        if kind == 'audio':
            self.player.play_recording(wav, start+offset, end+offset)
        else:
            samples, sr = sf.read(str(wav), dtype='float32')
            rendered = br.render_clicks(samples, sr, d, offset)
            preview = folder/'clicks.wav'
            sf.write(str(preview), rendered, sr, subtype='PCM_16')
            self.player.play_recording(preview, 0, len(rendered)/sr)
        self.message.set('录音按登记偏移 %.6f 秒对照；对齐尚未声学确认。高点击=人工首拍，低点击=普通/未知拍点。' % offset)

    def close(self):
        if self.player:
            self.player.close()
        self.folder.cleanup()
        self.window.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, help='Existing beat review SQLite archive')
    args = parser.parse_args()
    document = br.History(args.archive).read()
    if document is None:
        parser.error('Archive not found; generate a candidate first')
    if document['source_spec']['kind'] != 'midi':
        parser.error('Project archives must be opened through the main editor live-state probe')
    root = tk.Tk()
    root.withdraw()
    panel = BeatReviewWindow(root, document, args.archive)
    root.wait_window(panel.window)
    root.destroy()


if __name__ == '__main__':
    main()
