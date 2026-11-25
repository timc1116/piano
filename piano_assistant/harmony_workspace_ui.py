"""Manual proposal audition; never presented as model generation."""
import json
import io
import tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox

from .harmony_workspace import HarmonyWorkspace
from .playback import WindowsPlayer
from .midi_output import MidiSequence, schedule
from .climax_midi import read_midi


def audition_supported(raw):
    midi, _ = read_midi(raw)
    for track in midi.tracks:
        for msg in track:
            if (msg.type == 'program_change' and msg.program != 0 or
                msg.type == 'control_change' and msg.control in (0, 32) and msg.value != 0 or
                getattr(msg, 'channel', None) == 9):
                raise ValueError('此 MIDI 不是统一原声钢琴配置；暂不能安全进行同音色比较')


def audition_bytes(raw):
    """Set the same piano on both temporary auditions; never change exports."""
    import mido
    audition_supported(raw)
    midi, _ = read_midi(raw)
    channels=sorted({msg.channel for track in midi.tracks for msg in track if hasattr(msg,'channel')})
    setup=[]
    for channel in channels:
        setup.extend([mido.Message('control_change',channel=channel,control=0,value=0),
                      mido.Message('control_change',channel=channel,control=32,value=0),
                      mido.Message('program_change',channel=channel,program=0)])
    midi.tracks[0][0:0]=setup
    target=io.BytesIO();midi.save(file=target)
    return target.getvalue()


class HarmonyPanel(ttk.Frame):
    def __init__(self, parent, host, request=None):
        super().__init__(parent)
        self.host = host
        self.workspace = HarmonyWorkspace(request) if request is not None else None
        self.player = None
        self.temp = tempfile.TemporaryDirectory(prefix='piano-harmony-')
        self.folder = Path(str(host.session.path)+'.harmony')
        self.pack(fill='both', expand=True)
        ttk.Label(self, text='独立钢琴和声候选 · 本地规则生成 / 人工编辑\nSuno 未接通；规则候选不是模型输出。改音高保留原时序、力度、踏板和织体。').pack(fill='x')
        bar = ttk.Frame(self); bar.pack(fill='x')
        for title, action in [('打开保护请求', self.open_request), ('重开候选', self.open_revision),
                              ('修改所选伴奏音高', self.edit), ('撤销', self.undo), ('重做', self.redo)]:
            ttk.Button(bar, text=title, command=self.guard(action)).pack(side='left')
        self.table = ttk.Treeview(self, columns=('original','current','start','end','permission'), show='tree headings')
        self.table.heading('#0', text='音符 ID')
        for key, title in zip(self.table['columns'], ['原音高','当前音高','起点秒','结束秒','修改权限']):
            self.table.heading(key, text=title); self.table.column(key, width=120)
        self.table.pack(fill='both', expand=True)
        bar = ttk.Frame(self); bar.pack(fill='x')
        for title, action in [('A 原版全曲', lambda:self.play(True)), ('B 当前全曲', lambda:self.play(False)),
                              ('停止', self.stop), ('另存当前候选', self.save), ('导出当前 MIDI', self.export)]:
            ttk.Button(bar,text=title,command=self.guard(action)).pack(side='left')
        self.status = tk.StringVar(self)
        ttk.Button(self, text='生成本地规则候选（人工保护或授权自动分析）', command=self.guard(self.generate)).pack(fill='x')
        ttk.Label(self,textvariable=self.status,wraplength=1000).pack(fill='x')
        self.refresh()
        self.timer=self.after(200,self.poll)
        self.bind('<Destroy>', self.destroyed)

    def guard(self, action):
        def run():
            try: action()
            except Exception as exc: messagebox.showerror('和声工作区', str(exc), parent=self)
        return run

    def require(self):
        if self.workspace is None: raise ValueError('请先打开已确认的保护请求或候选')
        return self.workspace

    def stop(self):
        if self.player: self.player.stop()

    def poll(self):
        try:
            if self.player: self.player.status()
        except Exception as exc:
            self.stop(); self.status.set('试听失败：'+str(exc))
        self.timer=self.after(200,self.poll)

    def preserve_current(self):
        if self.workspace and self.workspace.current:
            self.workspace.save(self.folder/'revisions')

    def refresh(self):
        self.stop()
        self.table.delete(*self.table.get_children())
        if self.workspace is None:
            self.status.set('未选择版本；先在保护窗口选择全曲自动分析，或手工配置保护。'); return
        w=self.workspace; r=w.request
        current=r['context'] if w.current is None else w.current['piece']
        pitches={n['id']:n['pitch'] for n in current['notes']}
        evidence={x['id']:x for x in r.get('analysis',{}).get('notes',[])}
        for n in r['context']['notes']:
            ident=n['id']; policy='可改伴奏' if ident in r['allowed_ids'] else ('动机/旋律保护' if ident in r['protected_ids'] else '保留')
            if evidence:
                policy=('自动候选可改' if ident in r['allowed_ids'] else '自动保留')+'：'+evidence[ident]['reason']
            self.table.insert('', 'end', iid=ident, text=ident, values=(n['pitch'],pitches[ident],n['start'],n['end'],policy))
        self.table.column('permission',width=400)
        name='原版' if w.current is None else w.current['provenance']['method']+' '+w.current['revision_id']
        self.status.set(f"{name}；乐句 {r['phrase']['start']}–{r['phrase']['end']} 秒；A/B 全曲使用同一钢琴设备。未获听感认可；新谱面尚未接通，不能使用旧谱。")
        if evidence:
            self.status.set(self.status.get()+f" 自动全曲：{len(r['allowed_ids'])}音可改，其余保留；角色未经人工确认。")

    def open_request(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('保护请求','*.request.json')])
        if path:
            value=HarmonyWorkspace(json.loads(Path(path).read_text('utf8')))
            self.preserve_current()
            self.workspace=value; self.refresh()

    def open_revision(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('和声候选','*.harmony.json')])
        if path:
            value=HarmonyWorkspace.reopen(path)
            self.preserve_current()
            self.workspace=value; self.refresh()

    def edit(self):
        w=self.require(); selected=self.table.selection()
        if len(selected)!=1: raise ValueError('请选择一个已允许修改的伴奏音')
        ident=selected[0]
        if ident not in w.request['allowed_ids']: raise ValueError('此音符受保护或未获修改许可')
        pitch=simpledialog.askinteger('人工伴奏修改','MIDI 音高（0–127）；不是模型生成',parent=self,minvalue=0,maxvalue=127)
        if pitch is not None:
            w.edit({ident:pitch}); self.refresh(); self.preserve_current()

    def undo(self): self.require().undo(); self.refresh()
    def redo(self): self.require().redo(); self.refresh()

    def generate(self):
        from .harmony_generator import generate
        w=self.require()
        candidates=generate(w.request)
        self.preserve_current()
        paths=[]
        for candidate in candidates:
            archive=HarmonyWorkspace(w.request)
            archive.select(candidate)
            paths.append(archive.save(self.folder/'revisions'))
        w.select(candidates[0]); self.refresh()
        self.status.set('已生成并另存本地规则草稿（非模型、未听审）；当前选择第一版。可用“重开候选”切换：'+ '；'.join(map(str,paths)))

    def play(self, original):
        raw=audition_bytes(self.require().midi(original))
        path=Path(self.temp.name)/'audition.mid'; self.stop(); path.write_bytes(raw)
        schedule(path)  # Reject unsupported playback messages before opening a device.
        self.host.stop()
        previous=getattr(self.host,'_independent_output_stop',None)
        if previous:previous()
        self.host._independent_output_stop=self.stop
        if self.player is None: self.player=WindowsPlayer()
        self.player.midi_sequence=MidiSequence(path,self.player.device_id)
        self.status.set(('A 原版' if original else 'B 当前版本')+'正在全曲播放；同一 Microsoft GS 钢琴，非模型音频。')

    def save(self): self.status.set('已另存（不代表音乐认可）：'+str(self.require().save(self.folder/'revisions')))
    def export(self): self.status.set('原始时序与控制器保留，已导出：'+str(self.require().export(self.folder/'exports')))

    def destroyed(self,event):
        if event.widget is self:
            self.after_cancel(self.timer)
            try:
                if self.player: self.player.close()
            finally: self.temp.cleanup()


def open_workspace(host, request=None):
    window=tk.Toplevel(host.root); window.title('钢琴和声候选 · 独立版本'); window.geometry('1100x700')
    return HarmonyPanel(window,host,request)
