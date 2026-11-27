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

# Assemble the mapping for mood labels.
MOOD_LABELS={'自动（保守）':'auto','温暖、展开':'warm','悲伤 / 舒缓、克制':'tender','节奏推进':'driving'}


# Group the state and operations for climax panel.
class ClimaxPanel(ttk.Frame):
    # Set up the climax panel state and dependencies.
    def __init__(self,parent,host):
        # Init on super().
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
        # Use path to compute folder.
        self.folder=Path(str(host.session.path)+'.climax')
        # Use string var on tk to compute start.
        self.start=tk.StringVar(self,value=host.start.get())
        # Use string var on tk to compute end.
        self.end=tk.StringVar(self,value=host.end.get())
        # Use string var on tk to compute mood.
        self.mood=tk.StringVar(self,value=host.t('自动（保守）'))
        # Use string var on tk to compute track choice.
        self.track_choice=tk.StringVar(self)
        # Use string var on tk to compute gain.
        self.gain=tk.StringVar(self,value='-7')
        # Use boolean var on tk to compute muted.
        self.muted=tk.BooleanVar(self,value=False)
        # Use variable on i18n to compute status.
        self.status=host.i18n.variable(
            self,'本地规则首版 · 选择高潮范围；生成会保留原钢琴和已有编配版本。')
        # Use variable on i18n to compute plan.
        self.plan=host.i18n.variable(self)
        self.selected=[]
        # Use frame on ttk to compute bar.
        bar=ttk.Frame(self)
        # Pack on bar.
        bar.pack(fill='x')
        # Use frame on ttk to compute selection.
        selection=ttk.Frame(bar)
        # Pack on selection.
        selection.pack(fill='x')
        # Button.
        self.button(selection,'使用主时间轴选区',self.use_selection)
        for text,var in [('高潮从',self.start),('到',self.end)]:
            # Pack.
            ttk.Label(selection,text=text).pack(side='left')
            # Pack.
            ttk.Entry(selection,textvariable=var,width=7,style='Muse.Metric.TEntry').pack(side='left')
        # Use frame on ttk to compute mood row.
        mood_row=ttk.Frame(bar)
        # Pack on mood row.
        mood_row.pack(fill='x')
        # Use combobox on ttk to compute mood box.
        self.mood_box=ttk.Combobox(
            mood_row,textvariable=self.mood,values=[host.t(label) for label in MOOD_LABELS],
            state='readonly',width=25)
        # Pack on mood box.
        self.mood_box.pack(side='left',fill='x',expand=True)
        # Button.
        self.button(mood_row,'生成 / 另存新编配',self.generate)
        # Button.
        self.button(mood_row,'取消',self.cancel)
        # Use frame on ttk to compute controls.
        controls=ttk.Frame(self)
        # Pack on controls.
        controls.pack(fill='x')
        # Use combobox on ttk to compute track box.
        self.track_box=ttk.Combobox(controls,textvariable=self.track_choice,state='readonly',width=27)
        # Pack on track box.
        self.track_box.pack(side='left')
        # Bind on track box.
        self.track_box.bind('<<ComboboxSelected>>',lambda _:self.show_track())
        # Pack.
        ttk.Checkbutton(controls,text='静音',variable=self.muted,command=self.guard(self.mix)).pack(side='left')
        # Pack.
        ttk.Label(controls,text='音量 dB',style='Muse.Micro.TLabel').pack(side='left')
        # Pack.
        ttk.Entry(controls,textvariable=self.gain,width=6,style='Muse.Metric.TEntry').pack(side='left')
        # Use frame on ttk to compute edit actions.
        edit_actions=ttk.Frame(self)
        # Pack on edit actions.
        edit_actions.pack(fill='x')
        # Button.
        self.button(edit_actions,'应用',self.mix)
        # Button.
        self.button(edit_actions,'撤销',self.undo)
        # Button.
        self.button(edit_actions,'重做',self.redo)
        # Button.
        self.button(edit_actions,'删音',self.delete)
        # Button.
        self.button(edit_actions,'加音',self.add)
        # Use piano roll to compute roll.
        self.roll=PianoRoll(self,self.select,
            lambda ident,changes,reason:self.guard(lambda:self.edit(ident,changes,reason))(),
            lambda ident:self.guard(lambda:self.edit_dialog(ident))())
        # Use frame on ttk to compute playback.
        playback=ttk.Frame(self)
        # Pack on playback.
        playback.pack(fill='x')
        # Use frame on ttk to compute playback row one.
        playback_row_one=ttk.Frame(playback)
        # Pack on playback row one.
        playback_row_one.pack(fill='x')
        # Button.
        self.button(playback_row_one,'制作 A/B 试听',self.render)
        # Button.
        self.button(playback_row_one,'A 原钢琴',lambda:self.play('before'))
        # Button.
        self.button(playback_row_one,'B 编配',lambda:self.play('after'))
        # Button.
        self.button(playback_row_one,'停止',host.stop)
        # Use frame on ttk to compute playback row two.
        playback_row_two=ttk.Frame(playback)
        # Pack on playback row two.
        playback_row_two.pack(fill='x')
        # Button.
        self.button(playback_row_two,'导出多轨 MIDI',self.export)
        # Button.
        self.button(playback_row_two,'打开编配版本',self.open_version)
        # Button.
        self.button(playback_row_two,'导入 MIDI',self.open_midi)
        # Button.
        self.button(playback_row_two,'编配计划',self.show_plan)
        # Use frame on ttk to compute planning.
        planning=ttk.Frame(self)
        # Pack on planning.
        planning.pack(fill='x')
        # Button.
        self.button(planning,'载入弦乐乐句计划',self.open_phrase_plan)
        # Button.
        self.button(planning,'软件内总谱',self.show_score)
        # Button.
        self.button(planning,'原钢琴组件验证 / 建谱',self.piano_score)
        # Button.
        self.button(planning,'导出所选轨 MIDI',self.export_part)
        # Handle the case where type(self) is ClimaxPanel.
        if type(self) is ClimaxPanel:
            # Button.
            self.button(planning,'模型成品工作区',self.open_finished)
        # Use variable on i18n to compute source status.
        self.source_status=host.i18n.variable(self)
        # Pack.
        ttk.Label(self,textvariable=self.source_status,foreground='#9c3500',wraplength=900).pack(fill='x')
        # Pack.
        ttk.Label(self,textvariable=self.plan,wraplength=800).pack(anchor='w')
        # Pack.
        ttk.Label(self,textvariable=self.status,wraplength=800).pack(anchor='w')
        # Pack on roll.
        self.roll.pack(fill='both',expand=True)

    def button(self,parent,text,call):
        # Pack.
        ttk.Button(parent,text=text,command=self.guard(call)).pack(side='left',padx=2,pady=2)

    # Open finished.
    def open_finished(self):
        from .finished_ui import open_workspace
        # Open workspace.
        open_workspace(self,self.host)

    def guard(self,call):
        # Run.
        def run():
            try:
                # Call.
                call()
            except Exception as error:
                # Set on status.
                self.status.set(str(error))
                # Showerror on messagebox.
                messagebox.showerror(self.host.t('高潮编配'),
                                     self.host.t(str(error)),parent=self)
        return run

    # Set language.
    def set_language(self):
        # Use get on mood to compute selected.
        selected = self.mood.get()
        # Use next to compute label.
        label = next((source for source in MOOD_LABELS
                      if selected in (source, EN.get(source, source))),
                     next(iter(MOOD_LABELS)))
        # Configure on mood box.
        self.mood_box.configure(values=[self.host.t(source) for source in MOOD_LABELS])
        # Set on mood.
        self.mood.set(self.host.t(label))
        # Check source.
        self.check_source()

    def selected_mood(self):
        return next(value for label, value in MOOD_LABELS.items()
                    if self.host.t(label) == self.mood.get())

    def idle(self):
        # Use the available job.
        if self.job is not None:
            raise ValueError('请先等待任务完成或取消；现有音符仍可查看')

    def use_selection(self):
        self.imported_source=None
        # Use interval on host to compute a, b.
        a,b=self.host.interval()
        # Set on start.
        self.start.set(str(a))
        # Set on end.
        self.end.set(str(b))

    def capture_source(self):
        # Use the available imported source.
        if self.imported_source is not None:
            return copy.deepcopy(self.imported_source)
        if not self.host.resolve_draft('高潮编配'):
            return None
        # Keep connection on store scoped to this block.
        with store._connection(self.host.session.path) as db:
            # Use load on store to compute state, assets, versions, .
            state,assets,versions,_=store._load(db)
            ident=self.host.session.piece['version_id']
            # Read value from versions[ident].
            value=versions[ident]
            # Use bind source to compute source.
            source=bind_source(value['piece'],value['midi'],dict(path=str(self.host.session.path),revision=state[2],version_id=ident))
            original_performance=value['midi']==versions['original']['midi']
            # Use loads on json to compute binding.
            binding=json.loads(state[3])
            recording=assets['recording']
        # Handle the case where no original performance.
        if not original_performance:
            source['preview_note']='当前钢琴已有修改，A/B 使用当前 MIDI 合成；不拿旧录音冒充修改后的钢琴。'
            return source
        # Divide to calculate audio path.
        audio_path=self.folder/'assets'/(recording['sha256']+Path(recording['filename']).suffix)
        # Handle the case where not audio_path.exists().
        if not audio_path.exists():
            # Atomic create.
            atomic_create(audio_path,recording['data'])
        elif digest(audio_path.read_bytes())!=recording['sha256']:
            raise ValueError('编配基础录音副本校验失败')
        # Snapshot source['recording'] as a dict.
        source['recording']=dict(path=str(audio_path.resolve()),sha256=recording['sha256'],offset=binding['start_seconds'])
        return source

    # Generate.
    def generate(self):
        # Idle.
        self.idle()
        # Use capture source to compute source.
        source=self.capture_source()
        # Handle a missing source.
        if source is None:
            return
        start,end,mood=float(self.start.get()),float(self.end.get()),self.selected_mood()
        # A fresh ID is a new version family. Current edits already have durable snapshots.
        self.job_kind='generate'
        # Use deepcopy on copy to compute plan.
        plan=copy.deepcopy(self.loaded_phrase_plan or (self.document or {}).get('phrase_plan'))
        # Use the available plan.
        if plan is not None:
            from .climax_countermelody import plan_backend
            # Use plan backend to compute generator, validate plan.
            generator,validate_plan=plan_backend(plan)
            # Validate plan.
            validate_plan(plan,source,start,end)
            # Use deepcopy on copy to compute baseline.
            baseline=copy.deepcopy(self.document)
            # Preserve durable user edits before a new generated version family.
            if baseline is not None:
                # Save revision.
                save_revision(baseline,self.folder/'versions')
            # Use start to compute job.
            self.job=ClimaxJob(lambda cancel,progress:generator().generate(
                source,plan,cancel=cancel,progress=progress,baseline=baseline)).start()
            backend_name=generator.name
        else:
            # Use start to compute job.
            self.job=ClimaxJob(lambda cancel,progress:RuleClimaxGenerator().generate(source,start,end,mood,cancel,progress)).start()
            backend_name=RuleClimaxGenerator.name
        # Set on status.
        self.status.set('正在后台编配：%s；原版本保留。' % backend_name)

    def commit(self,doc, history_mode=True):
        # Validate document.
        validate_document(doc)
        # Use save revision to compute path.
        path=save_revision(doc,self.folder/'versions')
        # Handle the case where history_mode.
        if history_mode:
            # Use the available document.
            if self.document is not None:
                # Collect copy.deepcopy(self.document) in history.
                self.history.append(copy.deepcopy(self.document))
            # Clear on future.
            self.future.clear()
        self.document=doc
        # Refresh score.
        self.refresh_score()
        self.loaded_phrase_plan=None
        # Set on start.
        self.start.set(str(doc['selection']['start']))
        # Set on end.
        self.end.set(str(doc['selection']['end']))
        # Use next to compute label.
        label = next((label for label,value in MOOD_LABELS.items()
                      if value==doc['mood']['requested']), next(iter(MOOD_LABELS)))
        # Set on mood.
        self.mood.set(self.host.t(label))
        self.rendered=None
        # Stop on host.
        self.host.stop()
        # Collect the selected entries as self.track_box['values'].
        self.track_box['values']=[t['name']+' · '+t['role'] for t in doc['tracks']]
        # Handle the case where doc['tracks'].
        if doc['tracks']:
            # Current on track box.
            self.track_box.current(0)
            # Show track.
            self.show_track()
        else:
            # Set on track choice.
            self.track_choice.set('')
            # Set piece on roll.
            self.roll.set_piece(doc['source']['piece'])
        # Set on status.
        self.status.set('已保存 %s：%s；试听尚待评价。' % (doc['generator'], path))

    # Refresh score.
    def refresh_score(self):
        # Check source.
        self.check_source()
        if self.score_window is not None and self.score_window.winfo_exists():
            # Set document on score window.
            self.score_window.set_document(self.document)

    # Show score.
    def show_score(self):
        # Handle a missing document.
        if self.document is None:
            raise ValueError('先生成或打开编配版本（可仅包含钢琴）')
        if self.score_window is not None and self.score_window.winfo_exists():
            # Lift on score window.
            self.score_window.lift()
        else:
            from .score_view import ScoreWindow
            # Use score window to compute score window.
            self.score_window=ScoreWindow(self,self.document,self.folder/'scores')
        # Check source.
        self.check_source()

    def current_track(self):
        # Reject this input when self.document is None or not self.document['tracks'].
        if self.document is None or not self.document['tracks']:
            raise ValueError('请先生成或打开一份编配')
        # Use current on track box to compute index.
        index=self.track_box.current()
        return self.document['tracks'][max(0,index)]

    # Show track.
    def show_track(self):
        # Use current track to compute track.
        track=self.current_track()
        self.selected=[]
        # Set on gain.
        self.gain.set(str(track['gain_db']))
        # Set on muted.
        self.muted.set(track['muted'])
        # Set piece on roll.
        self.roll.set_piece(track_piece(self.document,track['id']))
        scope=self.document['selection']
        # Show interval on roll.
        self.roll.show_interval(scope['context_start'],scope['context_end'])
        # Set on plan.
        self.plan.set('%s · %d 音 · %s · 原钢琴独立保留；编辑后需重新制作试听。' %
                      (track['name'],len(track['notes']),track['role']))

    # Select.
    def select(self,ids,interval):
        self.selected=ids

    def edit(self,ident,changes,reason):
        # Idle.
        self.idle()
        track_id=self.current_track()['id']
        # Commit.
        self.commit(edit_document(self.document,track_id,note_id=ident,changes=changes))
        # Use next to compute index.
        index=next(i for i,t in enumerate(self.document['tracks']) if t['id']==track_id)
        # Current on track box.
        self.track_box.current(index)
        # Show track.
        self.show_track()

    def edit_dialog(self,ident):
        from .review_ui import note_edit_dialog
        # Use next to compute note.
        note=next(n for n in self.current_track()['notes'] if n['id']==ident)
        # Use note edit dialog to compute changes.
        changes=note_edit_dialog(self,note,translate=self.host.i18n.text)
        # Handle the case where changes.
        if changes:
            # Edit.
            self.edit(ident,changes,'精确编辑新增音符')

    def mix(self):
        # Idle.
        self.idle()
        ident=self.current_track()['id']
        # Use edit document to compute updated.
        updated=edit_document(self.document,ident,changes=dict(gain_db=float(self.gain.get()),muted=self.muted.get()))
        # Commit.
        self.commit(updated)
        # Current on track box.
        self.track_box.current(next(i for i,t in enumerate(updated['tracks']) if t['id']==ident))
        # Show track.
        self.show_track()

    def delete(self):
        # Idle.
        self.idle()
        # Reject this input when not self.selected.
        if not self.selected:
            raise ValueError('先点击新增声部中的音符')
        ident=self.current_track()['id']
        doc=self.document
        # Process note id from self.selected.
        for note_id in self.selected:
            # Use edit document to compute doc.
            doc=edit_document(doc,ident,note_id=note_id,delete=True)
        # Commit.
        self.commit(doc)
        self.selected=[]

    def add(self):
        # Idle.
        self.idle()
        from .review_ui import note_edit_dialog
        # Use current track to compute track.
        track=self.current_track()
        a=self.document['selection']['start']
        # Snapshot note as a dict.
        note=dict(pitch=min(track['range'][1],max(track['range'][0],60)),start=a,end=min(a+.5,self.document['selection']['context_end']),velocity=60)
        # Use note edit dialog to compute changes.
        changes=note_edit_dialog(self,dict(note,id='new'),translate=self.host.i18n.text)
        # Handle the case where changes.
        if changes:
            # Merge these entries into note.
            note.update(changes)
            # Commit.
            self.commit(edit_document(self.document,track['id'],add=note))

    # Restore history.
    def restore_history(self, source, destination):
        # Idle.
        self.idle()
        # Reject this input when no source.
        if not source:
            raise ValueError('当前会话没有可恢复的编配步骤；历史文件可通过打开编配版本恢复')
        # Use deepcopy on copy to compute current.
        current=copy.deepcopy(self.document)
        # Use deepcopy on copy to compute restored.
        restored=copy.deepcopy(source[-1])
        # Combine the values for restored['revision'].
        restored['revision']=max(restored['revision'],current['revision'])+1
        restored['parent_revision']=current['revision']
        # Commit.
        self.commit(restored, history_mode=False)
        # Use the available imported source.
        if self.imported_source is not None:
            # Use deepcopy on copy to compute imported source.
            self.imported_source=copy.deepcopy(restored['source'])
        # Pop on source.
        source.pop()
        # Collect current in destination.
        destination.append(current)

    def undo(self):
        # Restore history.
        self.restore_history(self.history, self.future)

    def redo(self):
        # Restore history.
        self.restore_history(self.future, self.history)

    # Check source.
    def check_source(self):
        # Handle a missing document.
        if self.document is None: return
        source=self.document['source']
        # Look up 'project' on source for project.
        project=source.get('project')
        current=self.host.session.piece
        # Handle the case where no project.
        if not project:
            notice='独立导入来源；未绑定当前钢琴工程。'
        elif (Path(project['path']).resolve()!=Path(self.host.session.path).resolve()
              or source['piece_sha256']!=digest(canonical(current))):
            notice='钢琴来源已变化或属于其他工程；当前谱与播放仍使用编配保存的旧来源。原钢琴组件验证可另建纯琴版本；新源编配请先使用主时间轴选区再生成。'
        else:
            notice='编配来源与当前已保存钢琴版本一致。'
        # Handle the case where getattr(self.host, 'draft_piece', current) != current.
        if getattr(self.host,'draft_piece',current)!=current:
            # Use the remainder for notice.
            notice='%s 主编辑器有未保存修改，尚未进入编配。' % notice
        # Set on source status.
        self.source_status.set(notice)
        if self.score_window is not None and self.score_window.winfo_exists():
            # Set on source notice.
            self.score_window.source_notice.set(self.host.t(notice))

    def piano_score(self):
        # Idle.
        self.idle()
        self.imported_source=None
        # Use capture source to compute source.
        source=self.capture_source()
        # Handle a missing source.
        if source is None: return
        duration=source['piece']['duration_seconds']
        # Snapshot doc as a dict.
        doc=dict(schema='piano-climax-1',id='piano-'+uuid.uuid4().hex,revision=0,parent_revision=None,
            source=source, selection=dict(start=0,end=duration,context_start=0,context_end=duration),
            generator='saved-piano-score',mood=dict(requested='auto',effective='warm'),
            analysis={},plan=[],warnings=[],tracks=[])
        # Commit.
        self.commit(doc)
        # Show score.
        self.show_score()

    # Export part.
    def export_part(self):
        # Idle.
        self.idle()
        # Handle a missing document.
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
        part_id=self.score_window.part_id if self.score_window is not None and self.score_window.winfo_exists() else None
        # Handle a missing part id.
        if part_id is None:
            raise ValueError('请先在软件内总谱窗口选择一个乐器分谱')
        # Choose raw based on part_id == 'source-piano'.
        raw=export_bytes(self.document,metadata=False,base_only=True) if part_id=='source-piano' else export_bytes(
            self.document,metadata=False,only_track=part_id,audible=False)
        # Use asksaveasfilename on filedialog to compute path.
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.mid',filetypes=[(self.host.t('分轨 MIDI'),'*.mid')])
        # Handle the case where path.
        if path:
            # Atomic create.
            atomic_create(path,raw)
            # Set on status.
            self.status.set('已导出所选乐器演奏 MIDI（独立文件不含编配编辑清单）：%s' % path)

    # Render.
    def render(self):
        # Idle.
        self.idle()
        # Handle a missing document.
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
        # Use deepcopy on copy to compute doc.
        doc=copy.deepcopy(self.document)
        # Divide to calculate output.
        output=self.folder/'previews'/uuid.uuid4().hex
        # Look up 'recording' on doc['source'] for recording.
        recording=doc['source'].get('recording')
        if recording and digest(Path(recording['path']).read_bytes())!=recording['sha256']:
            raise ValueError('原录音校验失败，无法制作对比')
        self.job_kind='render'
        # Use start to compute job.
        self.job=ClimaxJob(lambda cancel,progress:render_comparison(doc,output,cancel=cancel,progress=progress,
            base_audio=recording['path'] if recording else None,audio_offset=recording['offset'] if recording else 0)).start()

    # Play.
    def play(self,side):
        # Handle a missing rendered.
        if self.rendered is None:
            raise ValueError('请先制作当前版本 A/B 试听')
        # Require player on host.
        self.host.require_player()
        # Stop on host.
        self.host.stop()
        report=self.rendered['report']
        # Play recording on player.
        self.host.player.play_recording(self.rendered[side],0,report['frames']/report['sample_rate'])
        # Set on status.
        self.status.set('正在播放 %s；A/B 已匹配测量响度。%s' % (
            self.host.t('原钢琴' if side=='before' else '编配'),
            self.host.t('基础为当前钢琴 MIDI 合成试听。'
                        if 'MIDI synthesis' in report['base_kind'] else '基础为原录音片段。')))

    # Export.
    def export(self):
        # Idle.
        self.idle()
        # Handle a missing document.
        if self.document is None: raise ValueError('请先打开编配或当前钢琴谱')
        # Use asksaveasfilename on filedialog to compute path.
        path=filedialog.asksaveasfilename(
            parent=self, title=self.host.t('导出多轨 MIDI'), defaultextension='.mid',
            filetypes=[(self.host.t('多轨 MIDI'),'*.mid')])
        # Handle the case where path.
        if path:
            # Atomic create.
            atomic_create(path,export_bytes(self.document))
            # Set on status.
            self.status.set('已导出可回读多轨 MIDI：%s' % path)

    # Open version.
    def open_version(self):
        # Idle.
        self.idle()
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('打开编配版本'),
            initialdir=str(self.folder/'versions'),
            filetypes=[(self.host.t('编配版本'),'*.climax.json')])
        # Handle the case where path.
        if path:
            # Use loads on json to compute doc.
            doc=json.loads(Path(path).read_text('utf8'))
            # Commit.
            self.commit(validate_document(doc))
            # Use deepcopy on copy to compute imported source.
            self.imported_source=copy.deepcopy(doc['source'])

    # Open midi.
    def open_midi(self):
        # Idle.
        self.idle()
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('导入 MIDI'), filetypes=[('MIDI','*.mid *.midi')])
        # Exit early when no path.
        if not path:
            return
        from .climax_midi import has_arrangement_manifest,read_midi
        # Use read bytes on Path(path) to compute raw.
        raw=Path(path).read_bytes()
        # Use read midi to compute midi, .
        midi,_=read_midi(raw)
        # Use has arrangement manifest to compute ours.
        ours=has_arrangement_manifest(midi)
        # Handle the case where ours.
        if ours:
            # Use import arranged midi to compute doc.
            doc=import_arranged_midi(path)
            # Commit.
            self.commit(doc)
            # Use deepcopy on copy to compute imported source.
            self.imported_source=copy.deepcopy(doc['source'])
        else:
            # Use bind source to compute imported source.
            self.imported_source=bind_source(import_midi(path),raw)
            duration=self.imported_source['piece']['duration_seconds']
            # Set on start.
            self.start.set('0')
            # Set on end.
            self.end.set(str(duration))
            # Set on status.
            self.status.set('已加载 MIDI 钢琴来源：%s；请指定高潮范围。' % Path(path).name)

    # Show plan.
    def show_plan(self):
        # Current track.
        self.current_track()
        # Use toplevel on tk to compute window.
        window=tk.Toplevel(self)
        # Title on window.
        window.title(self.host.t('可检查的高潮编配计划'))
        # Prepare text for this step.
        text=tk.Text(window,wrap='word',width=90,height=32)
        # Pack on text.
        text.pack(fill='both',expand=True)
        # Insert on text.
        text.insert('1.0',json.dumps({k:self.document[k] for k in ('selection','mood','generator','plan','analysis','warnings','phrase_plan') if k in self.document},ensure_ascii=False,indent=2))
        # Configure on text.
        text.configure(state='disabled')

    # Open phrase plan.
    def open_phrase_plan(self):
        # Idle.
        self.idle()
        # Use askopenfilename on filedialog to compute path.
        path=filedialog.askopenfilename(
            parent=self, title=self.host.t('弦乐乐句计划'),
            filetypes=[(self.host.t('弦乐乐句计划'),'*.json')])
        # Handle the case where path.
        if path:
            from .climax_countermelody import plan_backend
            # Use loads on json to compute plan.
            plan=json.loads(Path(path).read_text('utf8'))
            # Use plan backend to compute generator, validate plan.
            generator,validate_plan=plan_backend(plan)
            # Use capture source to compute source.
            source=self.capture_source()
            # Handle a missing source.
            if source is None:
                return
            # Validate plan.
            validate_plan(plan,source)
            self.loaded_phrase_plan=plan
            # Set on start.
            self.start.set(str(plan['selection']['start']))
            # Set on end.
            self.end.set(str(plan['selection']['end']))
            # Look up 'review' on plan for review.
            review=plan.get('review',plan.get('analysis',{}).get('review',{}))
            # Set on status.
            self.status.set('已载入 %s；下次只生成一条弦乐。分析状态：%s' %
                            (generator.name, review.get('status','unknown')))

    def cancel(self):
        # Handle the case where self.job.
        if self.job:
            # Set on cancel.
            self.job.cancel.set()
            # Set on status.
            self.status.set('正在取消；已有编配和原工程保持可用。')

    def poll(self):
        try:
            # Check source.
            self.check_source()
            # Poll result.
            self._poll_result()
        except Exception as error:
            self.job=None
            # Set on status.
            self.status.set('结果未采用，已有版本保留：%s' % error)

    def _poll_result(self):
        # Handle a missing job.
        if self.job is None:
            return
        # Process kind, payload from self.job.drain().
        for kind,payload in self.job.drain():
            # Handle the case where kind == 'progress'.
            if kind=='progress':
                # Set on status.
                self.status.set(payload)
            else:
                job_kind=self.job_kind
                # Join on thread.
                self.job.thread.join()
                self.job=None
                # Handle the case where kind == 'done'.
                if kind=='done':
                    # Handle the case where job_kind == 'generate'.
                    if job_kind=='generate':
                        # Look up 'project' on payload['source'] for project.
                        project=payload['source'].get('project')
                        if project and (project['revision']!=self.host.session.revision or
                                        project['version_id']!=self.host.session.piece['version_id']):
                            # Use save revision to compute path.
                            path=save_revision(payload,self.folder/'versions')
                            # Set on status.
                            self.status.set('钢琴版本已变化；结果另存待手动打开：%s' % path)
                        else:
                            # Commit.
                            self.commit(payload)
                    else:
                        self.rendered=payload
                        # Set on status.
                        self.status.set('A/B 已生成并匹配响度；可试听。文件：%s' % payload['after'])
                else:
                    # Set on status.
                    self.status.set(
                        '已取消：%s' % payload if kind=='cancelled'
                        else '失败，原版本保留：%s' % payload)

    def destroy(self):
        # Cancel.
        self.cancel()
        self.host=None
        # Destroy on super().
        super().destroy()
        # Child.master retains this frame; break these cycles on the UI thread.
        self.roll=None
        self.track_box=None
