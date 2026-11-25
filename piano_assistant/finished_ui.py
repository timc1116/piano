"""Finished-output workspace inside piano; no automatic final selection."""
import copy
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import finished_score as fs
from .climax_ui import ClimaxPanel
from .score_view import ScoreWindow


class FinishedPanel(ClimaxPanel):
    def __init__(self, parent, host):
        self.finished = None
        self.selecting = False
        super().__init__(parent, host)
        self.folder = Path(str(host.session.path)+'.finished')
        controls = ttk.Frame(self)
        controls.pack(fill='x', before=self.roll)
        for label, call in [('选择 / 重开成品版本',self.open_version),('试听绑定成品音频',self.play_audio),
                            ('节拍与量化预览',self.preview),('查看来源',self.sources)]:
            ttk.Button(controls,text=label,command=self.guard(call)).pack(side='left')
        self.status.set('尚未选择成品。测试候选不是最终成品；选择只影响此工作区。')
        self.timer = self.after(100,self.tick)

    def button(self,parent,text,call):
        if text in ('使用主时间轴选区','生成 / 另存新编配','导入 MIDI','原钢琴组件验证 / 建谱','载入弦乐乐句计划','打开编配版本'):
            return
        super().button(parent,text,call)

    def check_source(self):
        if hasattr(self,'source_status'):
            self.source_status.set('成品未选择' if self.finished is None else
                f"{self.finished['label']} · {self.finished['output_id']} / r{self.finished['revision']} · 非最终认可；演奏 MIDI 与量化谱分开保存")

    def open_version(self):
        self.idle()
        path=filedialog.askopenfilename(parent=self,filetypes=[('成品版本','*.finished.json')])
        if not path: return
        value=fs.validate(json.loads(Path(path).read_text('utf8')))
        old=self.finished
        self.finished=value
        self.selecting=True
        try:
            self.commit(copy.deepcopy(value['document']))
        except Exception:
            self.finished=old
            raise
        finally:
            self.selecting=False
        self.history.clear(); self.future.clear()

    def commit(self,doc,history_mode=True):
        if self.finished is None:
            raise ValueError('请先选择已登记的成品版本')
        candidate=self.finished if self.selecting else fs.revise(self.finished,doc)
        path=fs.save(candidate,self.folder/'outputs')
        from .climax import save_revision
        save_revision(doc,self.folder/'versions')
        self.finished=candidate
        super().commit(doc,history_mode)
        self.status.set('当前版本已保存：'+str(path)+'；修改后旧音频不代表当前音符，需重新制作试听。')

    def refresh_score(self):
        self.check_source()
        if self.score_window is not None and self.score_window.winfo_exists():
            self.score_window.destroy()
        self.score_window=None

    def show_score(self):
        if self.finished is None or self.finished['notation'] is None:
            raise ValueError('当前成品尚无已确认谱面；请检查自身节拍、左右手及量化预览')
        if self.score_window is not None and self.score_window.winfo_exists():
            self.score_window.destroy()
        self.score_window=ScoreWindow(self,self.finished['notation']['document'],self.folder/'scores')

    def play_audio(self):
        if self.finished is None: raise ValueError('请先选择成品')
        fs.validate(self.finished)
        if self.finished['audio_document_sha256']!=self.finished['document_sha256']:
            raise ValueError('此音频属于修改前版本；请制作当前 MIDI 试听，或重开原成品作对比')
        import soundfile as sf
        path=self.finished['assets']['audio']['path']
        info=sf.info(path)
        self.host.require_player(); self.host.stop()
        self.host.player.play_recording(path,0,info.duration)
        self.status.set('正在试听绑定成品音频：'+self.finished['label'])

    def render(self):
        self.idle()
        if self.finished is None: raise ValueError('请先选择成品')
        from .climax_job import ClimaxJob
        from .climax_render import render_comparison
        import uuid
        doc=copy.deepcopy(self.document)
        doc['source'].pop('recording',None)
        output=self.folder/'previews'/uuid.uuid4().hex
        self.job_kind='render'
        self.job=ClimaxJob(lambda cancel,progress:render_comparison(doc,output,cancel=cancel,progress=progress)).start()

    def sources(self):
        if self.finished is None: raise ValueError('请先选择成品')
        window=tk.Toplevel(self); window.title('成品来源与版本')
        text=tk.Text(window,width=100,height=30);text.pack(fill='both',expand=True)
        text.insert('1.0',json.dumps({k:v for k,v in self.finished.items() if k not in ('document','notation')},ensure_ascii=False,indent=2))
        text.configure(state='disabled')

    def export_part(self):
        self.idle()
        if self.finished is None: raise ValueError('请先选择成品')
        from .ensemble_score import available_parts
        from .climax_midi import export_bytes, atomic_create
        snapshot=copy.deepcopy(self.document)
        parts=available_parts(snapshot)
        window=tk.Toplevel(self);window.title('导出成品演奏分轨（不量化）')
        box=ttk.Combobox(window,state='readonly',values=[name+' ['+ident+']' for ident,name in parts],width=60)
        box.pack()
        def export_selected():
            if box.current()<0: raise ValueError('请选择实际存在的乐器')
            ident=parts[box.current()][0]
            raw=export_bytes(snapshot,metadata=False,base_only=True) if ident=='source-piano' else export_bytes(snapshot,metadata=False,only_track=ident,audible=False)
            path=filedialog.asksaveasfilename(parent=window,defaultextension='.mid')
            if path: atomic_create(path,raw);window.destroy()
        ttk.Button(window,text='导出此版本分轨 MIDI',command=self.guard(export_selected)).pack()

    def preview(self):
        if self.finished is None: raise ValueError('请先选择成品')
        snapshot=copy.deepcopy(self.finished)
        window=tk.Toplevel(self);window.title('成品独立节拍 / 手别与量化预览')
        ttk.Label(window,text='填写已核实的成品网格 JSON 与逐音 left/right；null 表示未知，不能出谱。\n不继承原曲网格；取消不改原数据。踏板保留原 MIDI，谱面不表现。').pack()
        editor=tk.Text(window,width=100,height=18);editor.pack(fill='both',expand=True)
        editor.insert('1.0',json.dumps(dict(grid=None,subdivisions=4,
            hands={n['id']:None for n in snapshot['document']['source']['piece']['notes']}),ensure_ascii=False,indent=2))
        output=tk.Text(window,width=100,height=16);output.pack(fill='both',expand=True)
        pending={}
        def calculate():
            config=json.loads(editor.get('1.0','end'))
            pending.clear()
            proposal=fs.proposal(snapshot,config['grid'],config['hands'],config['subdivisions'])
            pending['value']=proposal
            output.delete('1.0','end');output.insert('1.0',json.dumps({k:proposal[k] for k in ('rows','issues','policy')},ensure_ascii=False,indent=2))
        def accept():
            if 'value' not in pending: raise ValueError('请先生成并检查预览')
            value=fs.confirm(self.finished,pending['value'])
            path=fs.save(value,self.folder/'outputs')
            self.finished=value;self.refresh_score()
            self.status.set('另存谱面版本：'+str(path));window.destroy()
        ttk.Button(window,text='生成逐音预览',command=self.guard(calculate)).pack(side='left')
        ttk.Button(window,text='确认上述预览并另存',command=self.guard(accept)).pack(side='left')
        ttk.Button(window,text='取消 / 返回',command=window.destroy).pack(side='left')

    def tick(self):
        self.poll()
        self.timer=self.after(100,self.tick)

    def destroy(self):
        self.after_cancel(self.timer)
        self.host.stop()
        self.refresh_score()
        super().destroy()


def open_workspace(parent,host):
    window=tk.Toplevel(parent);window.title('Piano — 模型成品工作区');window.geometry('1200x850')
    panel=FinishedPanel(window,host);panel.pack(fill='both',expand=True)
    window.protocol('WM_DELETE_WINDOW',lambda:(panel.destroy(),window.destroy()))
    return panel
