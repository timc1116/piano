"""Climax tab in the existing Tk editor, reusing PianoRoll and WindowsPlayer."""
import copy
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid

from . import project_store as store
from .climax import (RuleClimaxGenerator, bind_source, canonical, digest, edit_document,
                     save_revision, track_piece, validate_document)
from .climax_job import ClimaxJob
from .climax_midi import atomic_create, export_bytes, import_arranged_midi
from .climax_render import render_comparison
from .midi_io import import_midi
from .piano_roll import PianoRoll

MOOD_LABELS={'自动（保守）':'auto','温暖、展开':'warm','悲伤 / 舒缓、克制':'tender','节奏推进':'driving'}


class ClimaxPanel(ttk.Frame):
    def __init__(self,parent,host):
        super().__init__(parent)
        self.host=host
        self.document=None
        self.history=[]
        self.job=None
        self.job_kind=None
        self.rendered=None
        self.imported_source=None
        self.loaded_phrase_plan=None
        self.folder=Path(str(host.session.path)+'.climax')
        self.start=tk.StringVar(self,value=host.start.get())
        self.end=tk.StringVar(self,value=host.end.get())
        self.mood=tk.StringVar(self,value='自动（保守）')
        self.track_choice=tk.StringVar(self)
        self.gain=tk.StringVar(self,value='-7')
        self.muted=tk.BooleanVar(self,value=False)
        self.status=tk.StringVar(self,value='本地规则首版 · 选择高潮范围；生成会保留原钢琴和已有编配版本。')
        self.plan=tk.StringVar(self)
        self.selected=[]
        bar=ttk.Frame(self)
        bar.pack(fill='x')
        self.button(bar,'使用主时间轴选区',self.use_selection)
        for text,var in [('高潮从',self.start),('到',self.end)]:
            ttk.Label(bar,text=text).pack(side='left')
            ttk.Entry(bar,textvariable=var,width=7).pack(side='left')
        ttk.Combobox(bar,textvariable=self.mood,values=list(MOOD_LABELS),state='readonly',width=19).pack(side='left')
        self.button(bar,'生成 / 另存新编配',self.generate)
        self.button(bar,'取消',self.cancel)
        controls=ttk.Frame(self)
        controls.pack(fill='x')
        self.track_box=ttk.Combobox(controls,textvariable=self.track_choice,state='readonly',width=27)
        self.track_box.pack(side='left')
        self.track_box.bind('<<ComboboxSelected>>',lambda _:self.show_track())
        ttk.Checkbutton(controls,text='静音',variable=self.muted,command=self.guard(self.mix)).pack(side='left')
        ttk.Label(controls,text='音量 dB').pack(side='left')
        ttk.Entry(controls,textvariable=self.gain,width=5).pack(side='left')
        self.button(controls,'应用',self.mix)
        self.button(controls,'撤销',self.undo)
        self.button(controls,'删音',self.delete)
        self.button(controls,'加音',self.add)
        self.roll=PianoRoll(self,self.select,
            lambda ident,changes,reason:self.guard(lambda:self.edit(ident,changes,reason))(),
            lambda ident:self.guard(lambda:self.edit_dialog(ident))())
        self.roll.pack(fill='both',expand=True)
        playback=ttk.Frame(self)
        playback.pack(fill='x')
        self.button(playback,'制作 A/B 试听',self.render)
        self.button(playback,'A 原钢琴',lambda:self.play('before'))
        self.button(playback,'B 编配',lambda:self.play('after'))
        self.button(playback,'停止',host.stop)
        self.button(playback,'导出多轨 MIDI',self.export)
        self.button(playback,'打开编配版本',self.open_version)
        self.button(playback,'导入 MIDI',self.open_midi)
        self.button(playback,'编配计划',self.show_plan)
        planning=ttk.Frame(self)
        planning.pack(fill='x')
        self.button(planning,'载入弦乐乐句计划',self.open_phrase_plan)
        ttk.Label(self,textvariable=self.plan,wraplength=800).pack(anchor='w')
        ttk.Label(self,textvariable=self.status,wraplength=800).pack(anchor='w')

    def button(self,parent,text,call):
        ttk.Button(parent,text=text,command=self.guard(call)).pack(side='left',padx=2,pady=2)

    def guard(self,call):
        def run():
            try:
                call()
            except Exception as error:
                self.status.set(str(error))
                messagebox.showerror('高潮编配',str(error),parent=self)
        return run

    def idle(self):
        if self.job is not None:
            raise ValueError('请先等待任务完成或取消；现有音符仍可查看')

    def use_selection(self):
        self.imported_source=None
        a,b=self.host.interval()
        self.start.set(str(a))
        self.end.set(str(b))

    def capture_source(self):
        if self.imported_source is not None:
            return copy.deepcopy(self.imported_source)
        if not self.host.resolve_draft('高潮编配'):
            return None
        with store._connection(self.host.session.path) as db:
            state,assets,versions,_=store._load(db)
            ident=self.host.session.piece['version_id']
            value=versions[ident]
            source=bind_source(value['piece'],value['midi'],dict(path=str(self.host.session.path),revision=state[2],version_id=ident))
            original_performance=value['midi']==versions['original']['midi']
            binding=json.loads(state[3])
            recording=assets['recording']
        if not original_performance:
            source['preview_note']='当前钢琴已有修改，A/B 使用当前 MIDI 合成；不拿旧录音冒充修改后的钢琴。'
            return source
        audio_path=self.folder/'assets'/(recording['sha256']+Path(recording['filename']).suffix)
        if not audio_path.exists():
            atomic_create(audio_path,recording['data'])
        elif digest(audio_path.read_bytes())!=recording['sha256']:
            raise ValueError('编配基础录音副本校验失败')
        source['recording']=dict(path=str(audio_path.resolve()),sha256=recording['sha256'],offset=binding['start_seconds'])
        return source

    def generate(self):
        self.idle()
        source=self.capture_source()
        if source is None:
            return
        start,end,mood=float(self.start.get()),float(self.end.get()),MOOD_LABELS[self.mood.get()]
        # A fresh ID is a new version family. Current edits already have durable snapshots.
        self.job_kind='generate'
        plan=copy.deepcopy(self.loaded_phrase_plan or (self.document or {}).get('phrase_plan'))
        if plan is not None:
            from .climax_countermelody import plan_backend
            generator,validate_plan=plan_backend(plan)
            validate_plan(plan,source,start,end)
            baseline=copy.deepcopy(self.document)
            # Preserve durable user edits before a new generated version family.
            if baseline is not None:
                save_revision(baseline,self.folder/'versions')
            self.job=ClimaxJob(lambda cancel,progress:generator().generate(
                source,plan,cancel=cancel,progress=progress,baseline=baseline)).start()
            backend_name=generator.name
        else:
            self.job=ClimaxJob(lambda cancel,progress:RuleClimaxGenerator().generate(source,start,end,mood,cancel,progress)).start()
            backend_name=RuleClimaxGenerator.name
        self.status.set('正在后台编配：'+backend_name+'；原版本保留。')

    def commit(self,doc):
        validate_document(doc)
        path=save_revision(doc,self.folder/'versions')
        if self.document is not None:
            self.history.append(copy.deepcopy(self.document))
        self.document=doc
        self.loaded_phrase_plan=None
        self.start.set(str(doc['selection']['start']))
        self.end.set(str(doc['selection']['end']))
        self.mood.set(next((label for label,value in MOOD_LABELS.items() if value==doc['mood']['requested']),
                          next(label for label,value in MOOD_LABELS.items() if value=='auto')))
        self.rendered=None
        self.host.stop()
        self.track_box['values']=[t['name']+' · '+t['role'] for t in doc['tracks']]
        if doc['tracks']:
            self.track_box.current(0)
            self.show_track()
        self.status.set('已保存 '+doc['generator']+'：'+str(path)+'；试听尚待评价。')

    def current_track(self):
        if self.document is None or not self.document['tracks']:
            raise ValueError('请先生成或打开一份编配')
        index=self.track_box.current()
        return self.document['tracks'][max(0,index)]

    def show_track(self):
        track=self.current_track()
        self.selected=[]
        self.gain.set(str(track['gain_db']))
        self.muted.set(track['muted'])
        self.roll.set_piece(track_piece(self.document,track['id']))
        scope=self.document['selection']
        self.roll.show_interval(scope['context_start'],scope['context_end'])
        self.plan.set('%s · %d 音 · %s · 原钢琴独立保留；编辑后需重新制作试听。' %
                      (track['name'],len(track['notes']),track['role']))

    def select(self,ids,interval):
        self.selected=ids

    def edit(self,ident,changes,reason):
        self.idle()
        track_id=self.current_track()['id']
        self.commit(edit_document(self.document,track_id,note_id=ident,changes=changes))
        index=next(i for i,t in enumerate(self.document['tracks']) if t['id']==track_id)
        self.track_box.current(index)
        self.show_track()

    def edit_dialog(self,ident):
        from .review_ui import note_edit_dialog
        note=next(n for n in self.current_track()['notes'] if n['id']==ident)
        changes=note_edit_dialog(self,note)
        if changes:
            self.edit(ident,changes,'精确编辑新增音符')

    def mix(self):
        self.idle()
        ident=self.current_track()['id']
        updated=edit_document(self.document,ident,changes=dict(gain_db=float(self.gain.get()),muted=self.muted.get()))
        self.commit(updated)
        self.track_box.current(next(i for i,t in enumerate(updated['tracks']) if t['id']==ident))
        self.show_track()

    def delete(self):
        self.idle()
        if not self.selected:
            raise ValueError('先点击新增声部中的音符')
        ident=self.current_track()['id']
        doc=self.document
        for note_id in self.selected:
            doc=edit_document(doc,ident,note_id=note_id,delete=True)
        self.commit(doc)
        self.selected=[]

    def add(self):
        self.idle()
        from .review_ui import note_edit_dialog
        track=self.current_track()
        a=self.document['selection']['start']
        note=dict(pitch=min(track['range'][1],max(track['range'][0],60)),start=a,end=min(a+.5,self.document['selection']['context_end']),velocity=60)
        changes=note_edit_dialog(self,dict(note,id='new'))
        if changes:
            note.update(changes)
            self.commit(edit_document(self.document,track['id'],add=note))

    def undo(self):
        self.idle()
        if not self.history:
            raise ValueError('本次会话没有可撤销的编配改动；已存版本可通过“打开编配版本”恢复')
        restored=copy.deepcopy(self.history[-1])
        restored['revision']=max(restored['revision'],self.document['revision'])+1
        restored['parent_revision']=self.document['revision']
        path=save_revision(restored,self.folder/'versions')
        self.history.pop()
        self.document=restored
        self.start.set(str(restored['selection']['start']))
        self.end.set(str(restored['selection']['end']))
        self.mood.set(next((label for label,value in MOOD_LABELS.items() if value==restored['mood']['requested']),
                          next(label for label,value in MOOD_LABELS.items() if value=='auto')))
        self.rendered=None
        self.host.stop()
        self.track_box['values']=[t['name']+' · '+t['role'] for t in restored['tracks']]
        self.track_box.current(0)
        self.show_track()
        self.status.set('已恢复并另存：'+str(path))

    def render(self):
        self.idle()
        self.current_track()
        doc=copy.deepcopy(self.document)
        output=self.folder/'previews'/uuid.uuid4().hex
        recording=doc['source'].get('recording')
        if recording and digest(Path(recording['path']).read_bytes())!=recording['sha256']:
            raise ValueError('原录音校验失败，无法制作对比')
        self.job_kind='render'
        self.job=ClimaxJob(lambda cancel,progress:render_comparison(doc,output,cancel=cancel,progress=progress,
            base_audio=recording['path'] if recording else None,audio_offset=recording['offset'] if recording else 0)).start()

    def play(self,side):
        if self.rendered is None:
            raise ValueError('请先制作当前版本 A/B 试听')
        self.host.require_player()
        self.host.stop()
        report=self.rendered['report']
        self.host.player.play_recording(self.rendered[side],0,report['frames']/report['sample_rate'])
        self.status.set('正在播放 '+('原钢琴' if side=='before' else '编配')+'；A/B 已匹配测量响度。'+
                       ('基础为当前钢琴 MIDI 合成试听。' if 'MIDI synthesis' in report['base_kind'] else '基础为原录音片段。'))

    def export(self):
        self.idle()
        self.current_track()
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.mid',filetypes=[('多轨 MIDI','*.mid')])
        if path:
            atomic_create(path,export_bytes(self.document))
            self.status.set('已导出可回读多轨 MIDI：'+path)

    def open_version(self):
        self.idle()
        path=filedialog.askopenfilename(parent=self,initialdir=str(self.folder/'versions'),filetypes=[('编配版本','*.climax.json')])
        if path:
            doc=json.loads(Path(path).read_text('utf8'))
            self.commit(validate_document(doc))
            self.imported_source=copy.deepcopy(doc['source'])

    def open_midi(self):
        self.idle()
        path=filedialog.askopenfilename(parent=self,filetypes=[('MIDI','*.mid *.midi')])
        if not path:
            return
        from .climax_midi import PREFIX,read_midi
        raw=Path(path).read_bytes()
        midi,_=read_midi(raw)
        ours=any(m.type=='text' and m.text.startswith(PREFIX) for t in midi.tracks for m in t)
        if ours:
            doc=import_arranged_midi(path)
            self.commit(doc)
            self.imported_source=copy.deepcopy(doc['source'])
        else:
            self.imported_source=bind_source(import_midi(path),raw)
            duration=self.imported_source['piece']['duration_seconds']
            self.start.set('0')
            self.end.set(str(duration))
            self.status.set('已加载 MIDI 钢琴来源：'+Path(path).name+'；请指定高潮范围。')

    def show_plan(self):
        self.current_track()
        window=tk.Toplevel(self)
        window.title('可检查的高潮编配计划')
        text=tk.Text(window,wrap='word',width=90,height=32)
        text.pack(fill='both',expand=True)
        text.insert('1.0',json.dumps({k:self.document[k] for k in ('selection','mood','generator','plan','analysis','warnings','phrase_plan') if k in self.document},ensure_ascii=False,indent=2))
        text.configure(state='disabled')

    def open_phrase_plan(self):
        self.idle()
        path=filedialog.askopenfilename(parent=self,filetypes=[('弦乐乐句计划','*.json')])
        if path:
            from .climax_countermelody import plan_backend
            plan=json.loads(Path(path).read_text('utf8'))
            generator,validate_plan=plan_backend(plan)
            source=self.capture_source()
            if source is None:
                return
            validate_plan(plan,source)
            self.loaded_phrase_plan=plan
            self.start.set(str(plan['selection']['start']))
            self.end.set(str(plan['selection']['end']))
            review=plan.get('review',plan.get('analysis',{}).get('review',{}))
            self.status.set('已载入 '+generator.name+'；下次只生成一条弦乐。分析状态：'+review.get('status','unknown'))

    def cancel(self):
        if self.job:
            self.job.cancel.set()
            self.status.set('正在取消；已有编配和原工程保持可用。')

    def poll(self):
        try:
            self._poll_result()
        except Exception as error:
            self.job=None
            self.status.set('结果未采用，已有版本保留：'+str(error))

    def _poll_result(self):
        if self.job is None:
            return
        for kind,payload in self.job.drain():
            if kind=='progress':
                self.status.set(payload)
            else:
                job_kind=self.job_kind
                self.job.thread.join()
                self.job=None
                if kind=='done':
                    if job_kind=='generate':
                        project=payload['source'].get('project')
                        if project and (project['revision']!=self.host.session.revision or
                                        project['version_id']!=self.host.session.piece['version_id']):
                            path=save_revision(payload,self.folder/'versions')
                            self.status.set('钢琴版本已变化；结果另存待手动打开：'+str(path))
                        else:
                            self.commit(payload)
                    else:
                        self.rendered=payload
                        self.status.set('A/B 已生成并匹配响度；可试听。文件：'+payload['after'])
                else:
                    self.status.set(('已取消：' if kind=='cancelled' else '失败，原版本保留：')+payload)

    def destroy(self):
        self.cancel()
        self.host=None
        super().destroy()
        # Child.master retains this frame; break these cycles on the UI thread.
        self.roll=None
        self.track_box=None
