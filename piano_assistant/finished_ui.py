"""Finished-output workspace inside piano; no automatic final selection."""
import copy
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import finished_score as fs
from .climax_ui import ClimaxPanel
from .score_view import ScoreWindow


# Group the state and operations for finished panel.
class FinishedPanel(ClimaxPanel):
    # Set up the finished panel state and dependencies.
    def __init__(self, parent, host):
        self.finished = None
        self.selecting = False
        # Init on super().
        super().__init__(parent, host)
        # Use path to compute folder.
        self.folder = Path(str(host.session.path)+'.finished')
        # Use frame on ttk to compute controls.
        controls = ttk.Frame(self)
        # Pack on controls.
        controls.pack(fill='x', before=self.roll)
        # Process each label, call.
        for label, call in [('选择 / 重开成品版本',self.open_version),('试听绑定成品音频',self.play_audio),
                            ('节拍与量化预览',self.preview),('查看来源',self.sources)]:
            # Pack.
            ttk.Button(controls,text=label,command=self.guard(call)).pack(side='left')
        # Set on status.
        self.status.set('尚未选择成品。测试候选不是最终成品；选择只影响此工作区。')
        # Use after to compute timer.
        self.timer = self.after(100,self.tick)

    def button(self,parent,text,call):
        if text in ('使用主时间轴选区','生成 / 另存新编配','导入 MIDI','原钢琴组件验证 / 建谱','载入弦乐乐句计划','打开编配版本'):
            return
        # Button on super().
        super().button(parent,text,call)

    # Check source.
    def check_source(self):
        # Handle the case where hasattr(self, 'source_status').
        if hasattr(self,'source_status'):
            # Set on source status.
            self.source_status.set('成品未选择' if self.finished is None else
                f"{self.finished['label']} · {self.finished['output_id']} / r{self.finished['revision']} · 非最终认可；演奏 MIDI 与量化谱分开保存")

    # Open version.
    def open_version(self):
        # Idle.
        self.idle()
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(parent=self,filetypes=[('成品版本','*.finished.json')])
        # Exit early when no path.
        if not path: return
        # Use validate on fs to compute value.
        value=fs.validate(json.loads(Path(path).read_text('utf8')))
        old=self.finished
        self.finished=value
        self.selecting=True
        try:
            # Commit.
            self.commit(copy.deepcopy(value['document']))
        except Exception:
            self.finished=old
            raise
        finally:
            self.selecting=False
        # Clear on history.
        self.history.clear(); self.future.clear()

    def commit(self,doc,history_mode=True):
        # Handle a missing finished.
        if self.finished is None:
            raise ValueError('请先选择已登记的成品版本')
        # Choose candidate based on self.selecting.
        candidate=self.finished if self.selecting else fs.revise(self.finished,doc)
        # Use save on fs to compute path.
        path=fs.save(candidate,self.folder/'outputs')
        from .climax import save_revision
        # Save revision.
        save_revision(doc,self.folder/'versions')
        self.finished=candidate
        # Commit on super().
        super().commit(doc,history_mode)
        # Set on status.
        self.status.set('当前版本已保存：'+str(path)+'；修改后旧音频不代表当前音符，需重新制作试听。')

    # Refresh score.
    def refresh_score(self):
        # Check source.
        self.check_source()
        if self.score_window is not None and self.score_window.winfo_exists():
            # Destroy on score window.
            self.score_window.destroy()
        self.score_window=None

    # Show score.
    def show_score(self):
        # Reject this input when self.finished is None or self.finished['notation'] is None.
        if self.finished is None or self.finished['notation'] is None:
            raise ValueError('当前成品尚无已确认谱面；请检查自身节拍、左右手及量化预览')
        if self.score_window is not None and self.score_window.winfo_exists():
            # Destroy on score window.
            self.score_window.destroy()
        # Use score window to compute score window.
        self.score_window=ScoreWindow(self,self.finished['notation']['document'],self.folder/'scores')

    # Play audio.
    def play_audio(self):
        # Handle a missing finished.
        if self.finished is None: raise ValueError('请先选择成品')
        # Validate on fs.
        fs.validate(self.finished)
        if self.finished['audio_document_sha256']!=self.finished['document_sha256']:
            raise ValueError('此音频属于修改前版本；请制作当前 MIDI 试听，或重开原成品作对比')
        import soundfile as sf
        path=self.finished['assets']['audio']['path']
        # Prepare info for this step.
        info=sf.info(path)
        # Require player on host.
        self.host.require_player(); self.host.stop()
        # Play recording on player.
        self.host.player.play_recording(path,0,info.duration)
        # Set on status.
        self.status.set('正在试听绑定成品音频：'+self.finished['label'])

    # Render.
    def render(self):
        # Idle.
        self.idle()
        # Handle a missing finished.
        if self.finished is None: raise ValueError('请先选择成品')
        from .climax_job import ClimaxJob
        from .climax_render import render_comparison
        import uuid
        # Use deepcopy on copy to compute doc.
        doc=copy.deepcopy(self.document)
        # Pop on doc['source'].
        doc['source'].pop('recording',None)
        # Divide to calculate output.
        output=self.folder/'previews'/uuid.uuid4().hex
        self.job_kind='render'
        # Use start to compute job.
        self.job=ClimaxJob(lambda cancel,progress:render_comparison(doc,output,cancel=cancel,progress=progress)).start()

    def sources(self):
        # Handle a missing finished.
        if self.finished is None: raise ValueError('请先选择成品')
        # Use toplevel on tk to compute window.
        window=tk.Toplevel(self); window.title('成品来源与版本')
        # Prepare text for this step.
        text=tk.Text(window,width=100,height=30);text.pack(fill='both',expand=True)
        # Insert on text.
        text.insert('1.0',json.dumps({k:v for k,v in self.finished.items() if k not in ('document','notation')},ensure_ascii=False,indent=2))
        # Configure on text.
        text.configure(state='disabled')

    # Export part.
    def export_part(self):
        # Idle.
        self.idle()
        # Handle a missing finished.
        if self.finished is None: raise ValueError('请先选择成品')
        from .ensemble_score import available_parts
        from .climax_midi import export_bytes, atomic_create
        # Use deepcopy on copy to compute snapshot.
        snapshot=copy.deepcopy(self.document)
        # Use available parts to compute parts.
        parts=available_parts(snapshot)
        # Use toplevel on tk to compute window.
        window=tk.Toplevel(self);window.title('导出成品演奏分轨（不量化）')
        # Use combobox on ttk to compute box.
        box=ttk.Combobox(window,state='readonly',values=[name+' ['+ident+']' for ident,name in parts],width=60)
        # Pack on box.
        box.pack()
        # Export selected.
        def export_selected():
            # Reject this input when box.current() < 0.
            if box.current()<0: raise ValueError('请选择实际存在的乐器')
            ident=parts[box.current()][0]
            # Choose raw based on ident == 'source-piano'.
            raw=export_bytes(snapshot,metadata=False,base_only=True) if ident=='source-piano' else export_bytes(snapshot,metadata=False,only_track=ident,audible=False)
            # Use asksaveasfilename on filedialog to compute path.
            path=filedialog.asksaveasfilename(parent=window,defaultextension='.mid')
            # Handle the case where path.
            if path: atomic_create(path,raw);window.destroy()
        # Pack.
        ttk.Button(window,text='导出此版本分轨 MIDI',command=self.guard(export_selected)).pack()

    # Preview.
    def preview(self):
        # Handle a missing finished.
        if self.finished is None: raise ValueError('请先选择成品')
        # Use deepcopy on copy to compute snapshot.
        snapshot=copy.deepcopy(self.finished)
        # Use toplevel on tk to compute window.
        window=tk.Toplevel(self);window.title('成品独立节拍 / 手别与量化预览')
        # Pack.
        ttk.Label(window,text='填写已核实的成品网格 JSON 与逐音 left/right；null 表示未知，不能出谱。\n不继承原曲网格；取消不改原数据。踏板保留原 MIDI，谱面不表现。').pack()
        # Use text on tk to compute editor.
        editor=tk.Text(window,width=100,height=18);editor.pack(fill='both',expand=True)
        # Insert on editor.
        editor.insert('1.0',json.dumps(dict(grid=None,subdivisions=4,
            hands={n['id']:None for n in snapshot['document']['source']['piece']['notes']}),ensure_ascii=False,indent=2))
        # Use text on tk to compute output.
        output=tk.Text(window,width=100,height=16);output.pack(fill='both',expand=True)
        pending={}
        def calculate():
            # Use loads on json to compute config.
            config=json.loads(editor.get('1.0','end'))
            # Clear on pending.
            pending.clear()
            # Prepare proposal for this step.
            proposal=fs.proposal(snapshot,config['grid'],config['hands'],config['subdivisions'])
            pending['value']=proposal
            # Delete on output.
            output.delete('1.0','end');output.insert('1.0',json.dumps({k:proposal[k] for k in ('rows','issues','policy')},ensure_ascii=False,indent=2))
        def accept():
            # Reject this input when 'value' not in pending.
            if 'value' not in pending: raise ValueError('请先生成并检查预览')
            # Use confirm on fs to compute value.
            value=fs.confirm(self.finished,pending['value'])
            # Use save on fs to compute path.
            path=fs.save(value,self.folder/'outputs')
            self.finished=value;self.refresh_score()
            # Set on status.
            self.status.set('另存谱面版本：'+str(path));window.destroy()
        # Pack.
        ttk.Button(window,text='生成逐音预览',command=self.guard(calculate)).pack(side='left')
        # Pack.
        ttk.Button(window,text='确认上述预览并另存',command=self.guard(accept)).pack(side='left')
        # Pack.
        ttk.Button(window,text='取消 / 返回',command=window.destroy).pack(side='left')

    def tick(self):
        # Poll.
        self.poll()
        # Use after to compute timer.
        self.timer=self.after(100,self.tick)

    def destroy(self):
        # After cancel.
        self.after_cancel(self.timer)
        # Stop on host.
        self.host.stop()
        # Refresh score.
        self.refresh_score()
        # Destroy on super().
        super().destroy()


# Open workspace.
def open_workspace(parent,host):
    # Use toplevel on tk to compute window.
    window=tk.Toplevel(parent);window.title('Piano — 模型成品工作区');window.geometry('1200x850')
    # Use finished panel to compute panel.
    panel=FinishedPanel(window,host);panel.pack(fill='both',expand=True)
    # Protocol on window.
    window.protocol('WM_DELETE_WINDOW',lambda:(panel.destroy(),window.destroy()))
    return panel
