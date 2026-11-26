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
from .ui_language import EN

MOOD_LABELS={'自动（保守）':'auto','温暖、展开':'warm','悲伤 / 舒缓、克制':'tender','节奏推进':'driving'}


class ClimaxPanel(ttk.Frame):
    def __init__(self,parent,host):
        super().__init__(parent)
        self.host=host
        self.document=None
        self.score_window=None
        self.history=[]
        self.future=[]
        self.job=None
        self.job_kind=None
        self.rendered=None
        self.imported_source=None
        self.loaded_phrase_plan=None
        self.folder=Path(str(host.session.path)+'.climax')
        self.start=tk.StringVar(self,value=host.start.get())
        self.end=tk.StringVar(self,value=host.end.get())
        self.mood=tk.StringVar(self,value=host.t('自动（保守）'))
        self.track_choice=tk.StringVar(self)
        self.gain=tk.StringVar(self,value='-7')
        self.muted=tk.BooleanVar(self,value=False)
        self.status=host.i18n.variable(
            self,'本地规则首版 · 选择高潮范围；生成会保留原钢琴和已有编配版本。')
        self.plan=host.i18n.variable(self)
        self.selected=[]
        bar=ttk.Frame(self)
        bar.pack(fill='x')
        selection=ttk.Frame(bar)
        selection.pack(fill='x')
        self.button(selection,'使用主时间轴选区',self.use_selection)
        for text,var in [('高潮从',self.start),('到',self.end)]:
            ttk.Label(selection,text=text).pack(side='left')
            ttk.Entry(selection,textvariable=var,width=7,style='Muse.Metric.TEntry').pack(side='left')
        mood_row=ttk.Frame(bar)
        mood_row.pack(fill='x')
        self.mood_box=ttk.Combobox(
            mood_row,textvariable=self.mood,values=[host.t(label) for label in MOOD_LABELS],
            state='readonly',width=25)
        self.mood_box.pack(side='left',fill='x',expand=True)
        self.button(mood_row,'生成 / 另存新编配',self.generate)
        self.button(mood_row,'取消',self.cancel)
        controls=ttk.Frame(self)
        controls.pack(fill='x')
        self.track_box=ttk.Combobox(controls,textvariable=self.track_choice,state='readonly',width=27)
        self.track_box.pack(side='left')
        self.track_box.bind('<<ComboboxSelected>>',lambda _:self.show_track())
        ttk.Checkbutton(controls,text='静音',variable=self.muted,command=self.guard(self.mix)).pack(side='left')
        ttk.Label(controls,text='音量 dB',style='Muse.Micro.TLabel').pack(side='left')
        ttk.Entry(controls,textvariable=self.gain,width=6,style='Muse.Metric.TEntry').pack(side='left')
        edit_actions=ttk.Frame(self)
        edit_actions.pack(fill='x')
        self.button(edit_actions,'应用',self.mix)
        self.button(edit_actions,'撤销',self.undo)
        self.button(edit_actions,'重做',self.redo)
        self.button(edit_actions,'删音',self.delete)
        self.button(edit_actions,'加音',self.add)
        self.roll=PianoRoll(self,self.select,
            lambda ident,changes,reason:self.guard(lambda:self.edit(ident,changes,reason))(),
            lambda ident:self.guard(lambda:self.edit_dialog(ident))())
        playback=ttk.Frame(self)
        playback.pack(fill='x')
        playback_row_one=ttk.Frame(playback)
        playback_row_one.pack(fill='x')
        self.button(playback_row_one,'制作 A/B 试听',self.render)
        self.button(playback_row_one,'A 原钢琴',lambda:self.play('before'))
        self.button(playback_row_one,'B 编配',lambda:self.play('after'))
        self.button(playback_row_one,'停止',host.stop)
        playback_row_two=ttk.Frame(playback)
        playback_row_two.pack(fill='x')
        self.button(playback_row_two,'导出多轨 MIDI',self.export)
        self.button(playback_row_two,'打开编配版本',self.open_version)
        self.button(playback_row_two,'导入 MIDI',self.open_midi)
        self.button(playback_row_two,'编配计划',self.show_plan)
        planning=ttk.Frame(self)
        planning.pack(fill='x')
        self.button(planning,'载入弦乐乐句计划',self.open_phrase_plan)
        self.button(planning,'软件内总谱',self.show_score)
        self.button(planning,'原钢琴组件验证 / 建谱',self.piano_score)
        self.button(planning,'导出所选轨 MIDI',self.export_part)
        if type(self) is ClimaxPanel:
            self.button(planning,'模型成品工作区',self.open_finished)
        self.source_status=host.i18n.variable(self)
        ttk.Label(self,textvariable=self.source_status,foreground='#9c3500',wraplength=900).pack(fill='x')
        ttk.Label(self,textvariable=self.plan,wraplength=800).pack(anchor='w')
        ttk.Label(self,textvariable=self.status,wraplength=800).pack(anchor='w')
        self.roll.pack(fill='both',expand=True)

    def button(self,parent,text,call):
        ttk.Button(parent,text=text,command=self.guard(call)).pack(side='left',padx=2,pady=2)

    def open_finished(self):
        from .finished_ui import open_workspace
        open_workspace(self,self.host)

    def guard(self,call):
        def run():
            try:
                call()
            except Exception as error:
                self.status.set(str(error))
                messagebox.showerror(self.host.t('高潮编配'),
                                     self.host.t(str(error)),parent=self)
        return run

    def set_language(self):
        selected = self.mood.get()
        label = next((source for source in MOOD_LABELS
                      if selected in (source, EN.get(source, source))),
                     next(iter(MOOD_LABELS)))
        self.mood_box.configure(values=[self.host.t(source) for source in MOOD_LABELS])
        self.mood.set(self.host.t(label))
        self.check_source()

    def selected_mood(self):
        return next(value for label, value in MOOD_LABELS.items()
                    if self.host.t(label) == self.mood.get())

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
        start,end,mood=float(self.start.get()),float(self.end.get()),self.selected_mood()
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
        self.status.set('正在后台编配：%s；原版本保留。' % backend_name)

    def commit(self,doc, history_mode=True):
        validate_document(doc)
        path=save_revision(doc,self.folder/'versions')
        if history_mode:
            if self.document is not None:
                self.history.append(copy.deepcopy(self.document))
            self.future.clear()
        self.document=doc
        self.refresh_score()
        self.loaded_phrase_plan=None
        self.start.set(str(doc['selection']['start']))
        self.end.set(str(doc['selection']['end']))
        label = next((label for label,value in MOOD_LABELS.items()
                      if value==doc['mood']['requested']), next(iter(MOOD_LABELS)))
        self.mood.set(self.host.t(label))
        self.rendered=None
        self.host.stop()
        self.track_box['values']=[t['name']+' · '+t['role'] for t in doc['tracks']]
        if doc['tracks']:
            self.track_box.current(0)
            self.show_track()
        else:
            self.track_choice.set('')
            self.roll.set_piece(doc['source']['piece'])
        self.status.set('已保存 %s：%s；试听尚待评价。' % (doc['generator'], path))

    def refresh_score(self):
        self.check_source()
        if self.score_window is not None and self.score_window.winfo_exists():
            self.score_window.set_document(self.document)

    def show_score(self):
        if self.document is None:
            raise ValueError('先生成或打开编配版本（可仅包含钢琴）')
        if self.score_window is not None and self.score_window.winfo_exists():
            self.score_window.lift()
        else:
            from .score_view import ScoreWindow
            self.score_window=ScoreWindow(self,self.document,self.folder/'scores')
        self.check_source()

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
        changes=note_edit_dialog(self,note,translate=self.host.i18n.text)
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
        changes=note_edit_dialog(self,dict(note,id='new'),translate=self.host.i18n.text)
        if changes:
            note.update(changes)
            self.commit(edit_document(self.document,track['id'],add=note))

    def restore_history(self, source, destination):
        self.idle()
        if not source:
            raise ValueError('当前会话没有可恢复的编配步骤；历史文件可通过打开编配版本恢复')
        current=copy.deepcopy(self.document)
        restored=copy.deepcopy(source[-1])
        restored['revision']=max(restored['revision'],current['revision'])+1
        restored['parent_revision']=current['revision']
        self.commit(restored, history_mode=False)
        if self.imported_source is not None:
            self.imported_source=copy.deepcopy(restored['source'])
        source.pop()
        destination.append(current)

    def undo(self):
        self.restore_history(self.history, self.future)

    def redo(self):
        self.restore_history(self.future, self.history)

    def check_source(self):
        if self.document is None: return
        source=self.document['source']
        project=source.get('project')
        current=self.host.session.piece
        if not project:
            notice='独立导入来源；未绑定当前钢琴工程。'
        elif (Path(project['path']).resolve()!=Path(self.host.session.path).resolve()
              or source['piece_sha256']!=digest(canonical(current))):
            notice='钢琴来源已变化或属于其他工程；当前谱与播放仍使用编配保存的旧来源。原钢琴组件验证可另建纯琴版本；新源编配请先使用主时间轴选区再生成。'
        else:
            notice='编配来源与当前已保存钢琴版本一致。'
        if getattr(self.host,'draft_piece',current)!=current:
            notice='%s 主编辑器有未保存修改，尚未进入编配。' % notice
        self.source_status.set(notice)
        if self.score_window is not None and self.score_window.winfo_exists():
            self.score_window.source_notice.set(self.host.t(notice))

    def piano_score(self):
        self.idle()
        self.imported_source=None
        source=self.capture_source()
        if source is None: return
        duration=source['piece']['duration_seconds']
        doc=dict(schema='piano-climax-1',id='piano-'+uuid.uuid4().hex,revision=0,parent_revision=None,
            source=source, selection=dict(start=0,end=duration,context_start=0,context_end=duration),
            generator='saved-piano-score',mood=dict(requested='auto',effective='warm'),
            analysis={},plan=[],warnings=[],tracks=[])
        self.commit(doc)
        self.show_score()

    def export_part(self):
        self.idle()
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
        part_id=self.score_window.part_id if self.score_window is not None and self.score_window.winfo_exists() else None
        if part_id is None:
            raise ValueError('请先在软件内总谱窗口选择一个乐器分谱')
        raw=export_bytes(self.document,metadata=False,base_only=True) if part_id=='source-piano' else export_bytes(
            self.document,metadata=False,only_track=part_id,audible=False)
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.mid',filetypes=[(self.host.t('分轨 MIDI'),'*.mid')])
        if path:
            atomic_create(path,raw)
            self.status.set('已导出所选乐器演奏 MIDI（独立文件不含编配编辑清单）：%s' % path)

    def render(self):
        self.idle()
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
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
        self.status.set('正在播放 %s；A/B 已匹配测量响度。%s' % (
            self.host.t('原钢琴' if side=='before' else '编配'),
            self.host.t('基础为当前钢琴 MIDI 合成试听。'
                        if 'MIDI synthesis' in report['base_kind'] else '基础为原录音片段。')))

    def export(self):
        self.idle()
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
        path=filedialog.asksaveasfilename(
            parent=self, title=self.host.t('导出多轨 MIDI'), defaultextension='.mid',
            filetypes=[(self.host.t('多轨 MIDI'),'*.mid')])
        if path:
            atomic_create(path,export_bytes(self.document))
            self.status.set('已导出可回读多轨 MIDI：%s' % path)

    def open_version(self):
        self.idle()
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('打开编配版本'),
            initialdir=str(self.folder/'versions'),
            filetypes=[(self.host.t('编配版本'),'*.climax.json')])
        if path:
            doc=json.loads(Path(path).read_text('utf8'))
            self.commit(validate_document(doc))
            self.imported_source=copy.deepcopy(doc['source'])

    def open_midi(self):
        self.idle()
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('导入 MIDI'), filetypes=[('MIDI','*.mid *.midi')])
        if not path:
            return
        from .climax_midi import has_arrangement_manifest,read_midi
        raw=Path(path).read_bytes()
        midi,_=read_midi(raw)
        ours=has_arrangement_manifest(midi)
        if ours:
            doc=import_arranged_midi(path)
            self.commit(doc)
            self.imported_source=copy.deepcopy(doc['source'])
        else:
            self.imported_source=bind_source(import_midi(path),raw)
            duration=self.imported_source['piece']['duration_seconds']
            self.start.set('0')
            self.end.set(str(duration))
            self.status.set('已加载 MIDI 钢琴来源：%s；请指定高潮范围。' % Path(path).name)

    def show_plan(self):
        self.current_track()
        window=tk.Toplevel(self)
        window.title(self.host.t('可检查的高潮编配计划'))
        text=tk.Text(window,wrap='word',width=90,height=32)
        text.pack(fill='both',expand=True)
        text.insert('1.0',json.dumps({k:self.document[k] for k in ('selection','mood','generator','plan','analysis','warnings','phrase_plan') if k in self.document},ensure_ascii=False,indent=2))
        text.configure(state='disabled')

    def open_phrase_plan(self):
        self.idle()
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('弦乐乐句计划'),
            filetypes=[(self.host.t('弦乐乐句计划'),'*.json')])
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
            self.status.set('已载入 %s；下次只生成一条弦乐。分析状态：%s' %
                            (generator.name, review.get('status','unknown')))

    def cancel(self):
        if self.job:
            self.job.cancel.set()
            self.status.set('正在取消；已有编配和原工程保持可用。')

    def poll(self):
        try:
            self.check_source()
            self._poll_result()
        except Exception as error:
            self.job=None
            self.status.set('结果未采用，已有版本保留：%s' % error)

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
                            self.status.set('钢琴版本已变化；结果另存待手动打开：%s' % path)
                        else:
                            self.commit(payload)
                    else:
                        self.rendered=payload
                        self.status.set('A/B 已生成并匹配响度；可试听。文件：%s' % payload['after'])
                else:
                    self.status.set(
                        '已取消：%s' % payload if kind=='cancelled'
                        else '失败，原版本保留：%s' % payload)

    def destroy(self):
        self.cancel()
        self.host=None
        super().destroy()
        # Child.master retains this frame; break these cycles on the UI thread.
        self.roll=None
        self.track_box=None
