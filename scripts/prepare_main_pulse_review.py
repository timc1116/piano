"""Create a new local main-pulse audition from the frozen BR1.2 B snapshot."""
import argparse
import copy
import html
import json
import shutil
import statistics
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant import beat_review as br
from piano_assistant import main_pulse as mp
from piano_assistant.audio import decode_audio
from piano_assistant.beat_gap_suggestions import heard_suitable
from piano_assistant.project_store import inspect_project
from tests.test_main_pulse import synthetic_report


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous',required=True)
    parser.add_argument('--original',required=True)
    parser.add_argument('--gap-review',required=True)
    parser.add_argument('--project',required=True,help='Read-only saved MIDI correspondence check')
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    old,original,gaps,project,out=[Path(v).resolve() for v in
        (args.previous,args.original,args.gap_review,args.project,args.out)]
    d=br.History(old/'B-four-cycles.sqlite').read()
    if d!=json.loads((old/'B-four-cycles.json').read_text(encoding='utf-8')):
        raise ValueError('B archive differs from the heard snapshot; choose intended version explicitly')
    br.require_fresh(d)
    with br.snapshot(d['source_spec']) as (snap,_):
        notes=copy.deepcopy(snap['notes'])
    info=inspect_project(project)
    # Inspect verified saved blobs only. This is not a project capture for
    # generation and makes no claim about another editor's unsaved draft.
    saved_head=next(v for v in info['versions'] if v['version_id']==info['head'])
    if saved_head['midi_hash']!=d['source']['midi_sha256']:
        raise ValueError('Saved project MIDI differs from B source; do not mix versions')
    protected=list(dict.fromkeys([p for folder in (old,original,gaps) for p in folder.rglob('*') if p.is_file()]+
        [Path(d['source_spec'][k]) for k in ('path','audio')]+[project]+
        [p for p in (ROOT/'docs/ai-arrangement-plan').rglob('*') if p.is_file()]))
    before={str(p):br.digest(p.read_bytes()) for p in protected}
    out.mkdir(parents=True,exist_ok=False)
    write(out/'protected-before.json',before)
    feedback=dict(quote='我试听后认为 B 比 C 好；此前三个休止补点听起来也合适。这首曲子的内在拍子在休止和延音处继续。',
        hypothesis_quote='大多数情况下旋律音大致一拍，左手分解和弦音的时值约为旋律音的一半。',
        status='relative_preference_not_whole_grid_confirmation',
        applies_to_document_sha256=br.digest(br.canonical(d)),previous_three_point_ids=list(d['point_reviews']),
        scope='This piece and heard excerpt only; neither universal 2:1 nor a confirmed main-pulse phase')
    write(out/'user-feedback.json',feedback)
    write(out/'source-audit.json',dict(source=d['source'],selection_seconds=d['selection_seconds'],
        mapping='player_seconds = source_midi_seconds - selection_start; recording offset is explicitly 0',
        current_saved_project=info,project_midi_matches=True,project_unsaved_edits_observed=False,
        original_notes=len(notes),voice_labels='absent; one piano MIDI program, not separated hands/voices',
        dense_count=len(d['beats']),midi_onset_points=sum(r['origin']=='midi_onset_candidate' for r in d['beats']),
        inferred_points=sum(r['origin']=='inferred_gap' for r in d['beats']),
        heard_suitable_points=[r['seconds'] for r in d['beats'] if heard_suitable(d,r)],
        alignment='registered zero offset, not acoustically verified; no audio/MIDI feature fusion',
        midi_encoding_is_not_main_pulse=True))
    shutil.copyfile(old/'B-four-cycles.sqlite',out/'B-dense.sqlite')
    shutil.copyfile(old/'B-four-cycles.json',out/'B-dense.json')
    shutil.copyfile(old/'B-four-cycles.wav',out/'B-dense.wav')
    decode_audio(d['source_spec']['audio'],out/'decoded-recording.wav')
    y,sr=sf.read(str(out/'decoded-recording.wav'),dtype='float32')
    start,end=d['selection_seconds'];offset=d['source']['audio_mapping']['start_seconds']
    count=round((end-start)*sr);begin=round((start+offset)*sr)
    clean=y[begin:begin+count]
    sf.write(str(out/'A-recording.wav'),clean,sr,subtype='PCM_24')
    assert (out/'A-recording.wav').read_bytes()==(original/'A-recording.wav').read_bytes()
    original_pcm,_=sf.read(str(out/'A-recording.wav'))
    dense_pcm,rate=sf.read(str(out/'B-dense.wav'))
    assert rate==sr and np.max(np.abs(br.render_clicks(y,sr,d,offset)-dense_pcm))<=2/2**23
    variants=[];checks=[]
    for phase in (0,1):
        name='M%d-main'%(phase+1)
        candidate=mp.phase_candidate(d,phase,notes,feedback)
        h=br.History(out/(name+'.sqlite'));saved=h.append(candidate,0)
        assert h.read()==saved
        write(out/(name+'.json'),saved)
        write(out/(name+'-context.json'),br.model_context(saved,include_candidates=True))
        rendered=br.render_clicks(y,sr,saved,offset)
        # Independent unnormalized sum verifies common music/click gain.
        expected=clean.astype(float).copy();mask=np.zeros(len(expected),dtype=bool)
        click_t=np.arange(int(.035*sr))/sr
        click=.18*np.sin(2*np.pi*880*click_t)*np.exp(-90*click_t)
        for r in saved['beats']:
            i=round((r['seconds']-start)*sr);n=min(len(click),len(expected)-i)
            expected[i:i+n]+=click[:n];mask[i:i+n]=True
        assert np.max(np.abs(expected))<.98 and np.max(np.abs(expected-rendered))<1e-7
        sf.write(str(out/(name+'.wav')),rendered,sr,subtype='PCM_24')
        pcm,_=sf.read(str(out/(name+'.wav')))
        assert np.max(np.abs((pcm-original_pcm)[~mask]))==0
        edit=br.EditSession(saved)
        r=saved['beats'][1]
        edit.update(r['id'],seconds=r['seconds']+.01);edit.undo();assert edit.value==saved
        edit.delete(r['id']);edit.undo();assert edit.value==saved
        assert h.read()==saved
        periods=[b['seconds']-a['seconds'] for a,b in zip(saved['beats'],saved['beats'][1:])]
        roles=saved['pulse_layers']['note_evidence']['notes']
        stats={}
        for role in ('upper_sustained','lower_short'):
            group=[n for n in roles if n['possible_role']==role]
            distances=[min(abs(n['seconds']-r['seconds']) for r in saved['beats']) for n in group]
            stats[role]=dict(count=len(group),median_duration=statistics.median(n['duration'] for n in group) if group else None,
                onset_within_60ms=sum(t<=.06 for t in distances),
                note_to_nearest_main_median_seconds=statistics.median(distances) if distances else None,
                is_accuracy_metric=False)
        checks.append(dict(variant=name,count=len(saved['beats']),status=saved['status'],revision=saved['revision'],
            main_interval_min_median_max=[min(periods),statistics.median(periods),max(periods)],
            weak_note_support=stats,save_reload=True,move_delete_undo=True,cancel_leaves_archive=True,
            outside_click_window_difference=0,independent_unnormalized_sum_max_error=float(np.max(np.abs(expected-rendered)))))
        variants.append((name,saved))
    write(out/'synthetic-results.json',synthetic_report(d))
    after={str(p):br.digest(p.read_bytes()) for p in protected}
    assert before==after
    for _,v in variants:br.require_fresh(v)
    tracks=[('A-recording','原录音'),('B-dense','B 密集点击 · 可能细分，76点'),
            ('M1-main','主拍候选1 · B第1、3、5…点'),('M2-main','主拍候选2 · B第2、4、6…点')]
    audio=[]
    for name,label in tracks:
        data,rate=sf.read(str(out/(name+'.wav')))
        assert len(data)==count and rate==sr and np.max(np.abs(data))<.98
        audio.append(dict(file=name+'.wav',frames=len(data),sample_rate=rate,peak=float(np.max(np.abs(data))),
            sha256=br.digest((out/(name+'.wav')).read_bytes())))
    write(out/'verification.json',dict(status='awaiting_user_main_pulse_choice',variants=checks,audio=audio,
        sources_before=before,sources_after=after,protected_files=len(before),protected_changed=[],
        source_notes_changed=0,T1_state_changed=False,real_accuracy=None,real_reference=None,
        dense_audio_byte_identical=(out/'B-dense.wav').read_bytes()==(old/'B-four-cycles.wav').read_bytes(),
        shared_conditions='Same decoded recording, crop, PCM24/22050Hz; 880Hz/.18/35ms clicks; no per-track normalization',
        whole_grid_confirmed=False,meter='unknown',downbeat='unknown',quarter_note_unit='unknown'))
    rows=[]
    for name,v in variants:
        for i,r in enumerate(v['beats']):
            b=r['main_basis'];oldrow=d['beats'][b['dense_index']]
            support='此前该细分位置听合适；主拍身份待审' if heard_suitable(d,oldrow) else 'B相对偏好，未逐点确认'
            rows.append('<tr><td>%s / %d</td><td>%.6f</td><td>%.6f</td><td>%s / %s</td><td>%s</td><td>%s</td></tr>'%(
                name,i+1,r['seconds']-start,r['seconds'],html.escape(b['dense_id']),b['dense_origin'],support,
                '经过可疑间隔后相位未知' if b['status']=='unknown' else '低可信度主拍假设'))
    issues=[e for e in variants[0][1]['pulse_layers']['interval_evidence'] if e['status']=='unknown']
    issue_text='；'.join('试听 %.6f–%.6f 秒（间隔 %.6f 秒）'%(e['source_seconds'][0]-start,e['source_seconds'][1]-start,e['duration']) for e in issues)
    commands=''.join('<p><code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code></p>'%
                     html.escape(str(out/(name+'.sqlite'))) for name,_ in variants)
    audio_html=''.join('<h2>%s</h2><audio id="%s" controls preload="metadata" src="%s.wav"></audio>'%(label,name,name) for name,label in tracks)
    buttons=' '.join('<button onclick="swap(\'%s\')">%s</button>'%(name,label.split(' · ')[0]) for name,label in tracks)
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>主拍与细分候选 · BR2</title>
<style>body{font:17px system-ui;max-width:1120px;margin:32px auto;background:#f7f6f2;color:#222;padding:0 16px}audio{width:100%%}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}button{padding:8px;margin:4px}code{overflow-wrap:anywhere}.warn{background:#ffebe4;padding:14px}.green{color:#238554}textarea{width:95%%}summary{cursor:pointer}</style>
<h1>主拍与细分 · 先听两种相位</h1><p>原曲 %.6f–%.6f 秒；试听0秒=原曲 %.6f秒。录音按登记零偏移对照，尚未声学验证。B是偏好的试听方案，所有主拍仍为候选；主拍不自动等于四分音符，小节首拍/拍号未知。</p>
<p class="green">此前三个补点在原位置获得局部听审支持。B中新补的三个点仅获得方案相对偏好，不冒充逐点准确确认；B的76点保持原样。</p>
%s<p>同位置切换：%s</p><p>从试听秒数开始：<input id="seek" type="number" min="0" step="0.1" value="0"> <button onclick="seekAt()">播放当前方案</button> <button onclick="captureAnchor()">记录当前时间为锚点</button></p>
<p id="clock">尚未播放</p><p>记录的是未校准设备延迟的人工时间草稿，不自动保存或确认。少量锚点格式为“试听秒:相对拍序”；例如0.5:0; 2.5:4表示中间跨4拍，例子不是本曲答案。可听原录音时记录，再改拍序；不必标每一拍。</p>
<textarea id="anchors" rows="2" placeholder="记录后复制到Tk的少量锚点输入框；请核对时间及拍数"></textarea><button onclick="document.getElementById('anchors').value=''">清空未保存锚点草稿</button>
<p class="warn">需重点核对：%s。这些可能是缺细分、放慢、切分或额外起音。两种试听只是全局隔点假设，后续奇偶相位可能受影响，程序没有自动补满或选定一条。</p>
<p>两路主拍分别38点，继承B原来的不均匀时刻。旋律/左右手没有标注：仅用片段高音区且较长的音作为“可能上声部”，低音区且短的音作另一个弱线索；不是声部分离。起音贴近程度只作参考，不是准确率，也不强制每个旋律音为一拍。详见<a href="verification.json">统计</a>、<a href="source-audit.json">来源核查</a>。</p>
<details><summary>查看全部主拍候选、B来源及时间</summary><table><tr><th>方案/序号</th><th>试听秒</th><th>原曲秒</th><th>B来源</th><th>听审支持范围</th><th>主拍状态</th></tr>%s</table></details>
<h2>编辑与少量锚点</h2>%s
<p>选点拖动/输入原曲秒、双击添加、删除、撤销。下方细线保留B；红底为可疑间隔。两种相位按钮均从冻结B重新派生，可撤销，不会反复减半。粘贴锚点后“预览锚点修正”；按你提供的拍序数量允许三次细分或非整数局部比例，锚点可在B点之间，内部位置仍待听审。</p>
<p>只修正锚点包围的范围，不向外推。异常间隔默认只留锚点；若你明确勾选该范围节拍持续，可产生标未知的局部插值建议。长于1.5秒的单个B空隙一律不补，宁可保留未知；极慢音乐可能被保守拒绝。不会用该规则判断全曲必须停拍。</p>
<p>点击“录音＋当前拍点”听修改；“另存候选版本”写新历史；关闭取消未保存内容。可恢复历史。本页/WAV/JSON是冻结快照，不随Tk编辑更新。源MIDI/录音发生变化时Tk会提示过期并拒绝保存/试听。</p>
<p><a href="../beat-rest-review-20261104-01/LISTEN.html">此前B/C及原候选试听</a>均保留。无音符改动、量化、自动确认或生成。请先选择主拍相位或给几个锚点，再讨论拍号和乐谱。</p>
<script>const tracks=[...document.querySelectorAll('audio')];let active='A-recording';
tracks.forEach(x=>{x.addEventListener('play',()=>{active=x.id;tracks.forEach(y=>{if(y!==x)y.pause()})});x.addEventListener('timeupdate',()=>{if(x.id===active)document.getElementById('clock').textContent='试听 '+x.currentTime.toFixed(6)+' 秒 / 原曲 '+(x.currentTime+%s).toFixed(6)+' 秒';})});
function swap(id){let t=document.getElementById(active).currentTime;tracks.forEach(x=>x.pause());let x=document.getElementById(id);active=id;x.currentTime=t;x.play()}
function seekAt(){const x=document.getElementById(active);x.currentTime=Math.max(0,Math.min(x.duration||0,Number(document.getElementById('seek').value)));x.play()}
function captureAnchor(){const x=document.getElementById(active),a=document.getElementById('anchors');a.value+=(a.value.trim()?'; ':'')+x.currentTime.toFixed(6)+':待填拍序';}
</script></html>'''%(start,end,start,audio_html,buttons,issue_text,''.join(rows),commands,start)
    (out/'LISTEN.html').write_text(page,encoding='utf-8')
    print(json.dumps(dict(out=str(out),counts=[len(v['beats']) for _,v in variants],
        protected=len(before),unchanged=True,weak_note_support=[v['weak_note_support'] for v in checks],
        issues=issues),ensure_ascii=False))


if __name__=='__main__':main()
