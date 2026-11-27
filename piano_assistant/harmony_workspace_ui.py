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
    # Use read midi to compute midi, .
    midi, _ = read_midi(raw)
    # Process track from midi.tracks.
    for track in midi.tracks:
        # Process msg from track.
        for msg in track:
            if (msg.type == 'program_change' and msg.program != 0 or
                msg.type == 'control_change' and msg.control in (0, 32) and msg.value != 0 or
                getattr(msg, 'channel', None) == 9):
                raise ValueError('此 MIDI 不是统一原声钢琴配置；暂不能安全进行同音色比较')


def audition_bytes(raw):
    """Set the same piano on both temporary auditions; never change exports."""
    import mido
    # Audition supported.
    audition_supported(raw)
    # Use read midi to compute midi, .
    midi, _ = read_midi(raw)
    # Order the entries for channels.
    channels=sorted({msg.channel for track in midi.tracks for msg in track if hasattr(msg,'channel')})
    setup=[]
    # Process channel from channels.
    for channel in channels:
        # Merge these entries into setup.
        setup.extend([mido.Message('control_change',channel=channel,control=0,value=0),
                      mido.Message('control_change',channel=channel,control=32,value=0),
                      mido.Message('program_change',channel=channel,program=0)])
    midi.tracks[0][0:0]=setup
    # Use bytes io on io to compute target.
    target=io.BytesIO();midi.save(file=target)
    return target.getvalue()


# Group the state and operations for harmony panel.
class HarmonyPanel(ttk.Frame):
    # Set up the harmony panel state and dependencies.
    def __init__(self, parent, host, request=None):
        # Init on super().
        super().__init__(parent)
        self.host = host
        # Choose workspace based on request is not None.
        self.workspace = HarmonyWorkspace(request) if request is not None else None
        self.player = None
        # Use temporary directory on tempfile to compute temp.
        self.temp = tempfile.TemporaryDirectory(prefix='piano-harmony-')
        # Use path to compute folder.
        self.folder = Path(str(host.session.path)+'.harmony')
        # Pack.
        self.pack(fill='both', expand=True)
        # Pack.
        ttk.Label(self, text='独立钢琴和声候选 · 本地规则生成 / 人工编辑\nSuno 未接通；规则候选不是模型输出。改音高保留原时序、力度、踏板和织体。').pack(fill='x')
        # Use frame on ttk to compute bar.
        bar = ttk.Frame(self); bar.pack(fill='x')
        # Process each title, action.
        for title, action in [('打开保护请求', self.open_request), ('重开候选', self.open_revision),
                              ('修改所选伴奏音高', self.edit), ('撤销', self.undo), ('重做', self.redo)]:
            # Pack.
            ttk.Button(bar, text=title, command=self.guard(action)).pack(side='left')
        # Use treeview on ttk to compute table.
        self.table = ttk.Treeview(self, columns=('original','current','start','end','permission'), show='tree headings')
        # Heading on table.
        self.table.heading('#0', text='音符 ID')
        # Process each key, title.
        for key, title in zip(self.table['columns'], ['原音高','当前音高','起点秒','结束秒','修改权限']):
            # Heading on table.
            self.table.heading(key, text=title); self.table.column(key, width=120)
        # Pack on table.
        self.table.pack(fill='both', expand=True)
        # Use frame on ttk to compute bar.
        bar = ttk.Frame(self); bar.pack(fill='x')
        # Process each title, action.
        for title, action in [('A 原版全曲', lambda:self.play(True)), ('B 当前全曲', lambda:self.play(False)),
                              ('停止', self.stop), ('另存当前候选', self.save), ('导出当前 MIDI', self.export)]:
            # Pack.
            ttk.Button(bar,text=title,command=self.guard(action)).pack(side='left')
        # Use string var on tk to compute status.
        self.status = tk.StringVar(self)
        # Pack.
        ttk.Button(self, text='生成本地规则候选（人工保护或授权自动分析）', command=self.guard(self.generate)).pack(fill='x')
        # Pack.
        ttk.Label(self,textvariable=self.status,wraplength=1000).pack(fill='x')
        # Refresh.
        self.refresh()
        # Use after to compute timer.
        self.timer=self.after(200,self.poll)
        # Bind.
        self.bind('<Destroy>', self.destroyed)

    def guard(self, action):
        # Run.
        def run():
            try: action()
            except Exception as exc: messagebox.showerror('和声工作区', str(exc), parent=self)
        return run

    def require(self):
        # Handle a missing workspace.
        if self.workspace is None: raise ValueError('请先打开已确认的保护请求或候选')
        return self.workspace

    # Stop.
    def stop(self):
        # Handle the case where self.player.
        if self.player: self.player.stop()

    def poll(self):
        try:
            # Handle the case where self.player.
            if self.player: self.player.status()
        except Exception as exc:
            # Stop.
            self.stop(); self.status.set('试听失败：'+str(exc))
        # Use after to compute timer.
        self.timer=self.after(200,self.poll)

    def preserve_current(self):
        # Handle the case where self.workspace and self.workspace.current.
        if self.workspace and self.workspace.current:
            # Save on workspace.
            self.workspace.save(self.folder/'revisions')

    # Refresh.
    def refresh(self):
        # Stop.
        self.stop()
        # Delete on table.
        self.table.delete(*self.table.get_children())
        # Handle a missing workspace.
        if self.workspace is None:
            # Set on status.
            self.status.set('未选择版本；先在保护窗口选择全曲自动分析，或手工配置保护。'); return
        w=self.workspace; r=w.request
        # Choose current based on w.current is None.
        current=r['context'] if w.current is None else w.current['piece']
        # Index the selected entries as pitches.
        pitches={n['id']:n['pitch'] for n in current['notes']}
        # Index the selected entries as evidence.
        evidence={x['id']:x for x in r.get('analysis',{}).get('notes',[])}
        # Process n from r['context']['notes'].
        for n in r['context']['notes']:
            ident=n['id']; policy='可改伴奏' if ident in r['allowed_ids'] else ('动机/旋律保护' if ident in r['protected_ids'] else '保留')
            # Handle the case where evidence.
            if evidence:
                # Combine the values for policy.
                policy=('自动候选可改' if ident in r['allowed_ids'] else '自动保留')+'：'+evidence[ident]['reason']
            # Insert on table.
            self.table.insert('', 'end', iid=ident, text=ident, values=(n['pitch'],pitches[ident],n['start'],n['end'],policy))
        # Column on table.
        self.table.column('permission',width=400)
        # Choose name based on w.current is None.
        name='原版' if w.current is None else w.current['provenance']['method']+' '+w.current['revision_id']
        # Set on status.
        self.status.set(f"{name}；乐句 {r['phrase']['start']}–{r['phrase']['end']} 秒；A/B 全曲使用同一钢琴设备。未获听感认可；新谱面尚未接通，不能使用旧谱。")
        # Handle the case where evidence.
        if evidence:
            # Set on status.
            self.status.set(self.status.get()+f" 自动全曲：{len(r['allowed_ids'])}音可改，其余保留；角色未经人工确认。")

    # Open request.
    def open_request(self):
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(parent=self,filetypes=[('保护请求','*.request.json')])
        # Handle the case where path.
        if path:
            # Use harmony workspace to compute value.
            value=HarmonyWorkspace(json.loads(Path(path).read_text('utf8')))
            # Preserve current.
            self.preserve_current()
            self.workspace=value; self.refresh()

    # Open revision.
    def open_revision(self):
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(parent=self,filetypes=[('和声候选','*.harmony.json')])
        # Handle the case where path.
        if path:
            # Use reopen on harmony workspace to compute value.
            value=HarmonyWorkspace.reopen(path)
            # Preserve current.
            self.preserve_current()
            self.workspace=value; self.refresh()

    def edit(self):
        # Use require to compute w.
        w=self.require(); selected=self.table.selection()
        # Reject this input when len(selected) != 1.
        if len(selected)!=1: raise ValueError('请选择一个已允许修改的伴奏音')
        # Read ident from selected[0].
        ident=selected[0]
        # Reject this input when ident not in w.request['allowed_ids'].
        if ident not in w.request['allowed_ids']: raise ValueError('此音符受保护或未获修改许可')
        # Use askinteger on simpledialog to compute pitch.
        pitch=simpledialog.askinteger('人工伴奏修改','MIDI 音高（0–127）；不是模型生成',parent=self,minvalue=0,maxvalue=127)
        # Use the available pitch.
        if pitch is not None:
            # Edit on w.
            w.edit({ident:pitch}); self.refresh(); self.preserve_current()

    def undo(self): self.require().undo(); self.refresh()
    def redo(self): self.require().redo(); self.refresh()

    # Generate.
    def generate(self):
        from .harmony_generator import generate
        # Use require to compute w.
        w=self.require()
        # Use generate to compute candidates.
        candidates=generate(w.request)
        # Preserve current.
        self.preserve_current()
        # Start an empty list for paths.
        paths=[]
        # Process candidate from candidates.
        for candidate in candidates:
            # Use harmony workspace to compute archive.
            archive=HarmonyWorkspace(w.request)
            # Select on archive.
            archive.select(candidate)
            # Collect this entry in paths.
            paths.append(archive.save(self.folder/'revisions'))
        # Select on w.
        w.select(candidates[0]); self.refresh()
        # Set on status.
        self.status.set('已生成并另存本地规则草稿（非模型、未听审）；当前选择第一版。可用“重开候选”切换：'+ '；'.join(map(str,paths)))

    # Play.
    def play(self, original):
        # Use audition bytes to compute raw.
        raw=audition_bytes(self.require().midi(original))
        # Divide to calculate path.
        path=Path(self.temp.name)/'audition.mid'; self.stop(); path.write_bytes(raw)
        schedule(path)  # Reject unsupported playback messages before opening a device.
        self.host.stop()
        # Use getattr to compute previous.
        previous=getattr(self.host,'_independent_output_stop',None)
        # Handle the case where previous.
        if previous:previous()
        self.host._independent_output_stop=self.stop
        # Handle a missing player.
        if self.player is None: self.player=WindowsPlayer()
        # Use midi sequence to compute midi sequence.
        self.player.midi_sequence=MidiSequence(path,self.player.device_id)
        # Set on status.
        self.status.set(('A 原版' if original else 'B 当前版本')+'正在全曲播放；同一 Microsoft GS 钢琴，非模型音频。')

    # Save.
    def save(self): self.status.set('已另存（不代表音乐认可）：'+str(self.require().save(self.folder/'revisions')))
    # Export.
    def export(self): self.status.set('原始时序与控制器保留，已导出：'+str(self.require().export(self.folder/'exports')))

    def destroyed(self,event):
        # Handle the case where event.widget is self.
        if event.widget is self:
            # After cancel.
            self.after_cancel(self.timer)
            try:
                # Handle the case where self.player.
                if self.player: self.player.close()
            finally: self.temp.cleanup()


# Open workspace.
def open_workspace(host, request=None):
    # Use toplevel on tk to compute window.
    window=tk.Toplevel(host.root); window.title('钢琴和声候选 · 独立版本'); window.geometry('1100x700')
    return HarmonyPanel(window,host,request)
