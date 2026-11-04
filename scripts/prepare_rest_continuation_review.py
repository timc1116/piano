"""BR1.2: two explicit listening alternatives for the user-identified normal rest."""
import argparse
import html
import json
import shutil
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant import beat_review as br
from piano_assistant.beat_gap_suggestions import rest_continuation_options,heard_suitable


def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous',required=True)
    parser.add_argument('--original',required=True)
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    old=Path(args.previous).resolve();original=Path(args.original).resolve();out=Path(args.out).resolve()
    d=br.History(old/'suggested-review.sqlite').read()
    if d!=json.loads((old/'suggested-candidate.json').read_text(encoding='utf-8')):
        raise ValueError('Saved edits differ from the previously heard snapshot; select intended version first')
    br.require_fresh(d)
    accepted_ids=d['gap_suggestions']['added_ids']
    if len(accepted_ids)!=3:raise ValueError('This feedback refers specifically to the three prior additions')
    assessment=next(e for e in d['gap_suggestions']['assessments'] if e['anchor_ids']==['b0006','b0007'])
    start,end=d['selection_seconds'];left,right=assessment['anchor_seconds']
    if max(abs(left-start-1.37),abs(right-start-2.17))>.005:
        raise ValueError('Requested player interval does not match these exact candidate boundaries')
    feedback='前三个新增补点听起来合适。'
    rest=dict(status='user_declared_normal_rest',anchor_ids=['b0006','b0007'],
        quote='我确认试听时间 1.37–2.17 秒对应的是正常休止，节拍应该持续；前三个新增补点听起来合适。',
        requested_player_seconds=[1.37,2.17],matched_player_seconds=[left-start,right-start],
        exact_source_seconds=[left,right],scope='Rest type and continuing pulse only; count and new positions unconfirmed')
    baseline,options=rest_continuation_options(d,assessment['gap_id'],rest,accepted_ids,feedback)
    protected=list(dict.fromkeys([p for folder in (old,original) for p in folder.rglob('*') if p.is_file()]+
        [Path(d['source_spec'][k]) for k in ('path','audio')]))
    before={str(p):br.digest(p.read_bytes()) for p in protected}
    out.mkdir(parents=True,exist_ok=False)
    write(out/'protected-before.json',before)
    write(out/'user-feedback.json',dict(date='2026-11-04',rest=rest,heard_suitable_ids=accepted_ids,
        heard_suitable_quote=feedback,whole_grid_confirmation=False,meter_confirmation=False,downbeat_confirmation=False))
    shutil.copyfile(original/'candidate.json',out/'original-70-candidate.json')
    shutil.copyfile(original/'review.sqlite',out/'original-70-review.sqlite')
    shutil.copyfile(old/'suggested-candidate.json',out/'previous-73-candidate.json')
    shutil.copyfile(original/'B-recording-candidate-clicks.wav',out/'original-70-clicks.wav')
    shutil.copyfile(old/'B-suggested-clicks.wav',out/'A-previous-73-clicks.wav')
    base=br.History(out/'A-reviewed-baseline.sqlite').append(baseline,0)
    write(out/'A-reviewed-baseline.json',base)
    y,sr=sf.read(str(original/'decoded-recording.wav'),dtype='float32')
    a,rate=sf.read(str(out/'A-previous-73-clicks.wav'))
    assert sr==rate
    assert np.max(np.abs(br.render_clicks(y,sr,base)-a))<=2/2**23
    checks=[];saved_options=[]
    for option in options:
        cycles=option['rest_continuation']['cycles'];name='B-four-cycles' if cycles==4 else 'C-three-cycles'
        saved=br.History(out/(name+'.sqlite')).append(option,0)
        assert br.History(out/(name+'.sqlite')).read()==saved
        oldids={r['id'] for r in d['beats']}
        assert [r for r in saved['beats'] if r['id'] in oldids]==d['beats']
        assert sum(heard_suitable(saved,r) for r in saved['beats'])==3
        write(out/(name+'.json'),saved);saved_options.append((name,saved))
        rendered=br.render_clicks(y,sr,saved)
        sf.write(str(out/(name+'.wav')),rendered,sr,subtype='PCM_24')
        b,_=sf.read(str(out/(name+'.wav')))
        mask=np.zeros(len(a),dtype=bool)
        new=[r for r in saved['beats'] if r['id'] not in oldids]
        for r in new:
            i=round((r['seconds']-start)*sr);mask[i:i+int(.035*sr)]=True
        outside=float(np.max(np.abs((b-a)[~mask])))
        assert outside==0 and np.max(np.abs(b))<.98
        # Exercise save/read/edit/delete/undo on memory only, keeping delivery revision1 frozen.
        edit=br.EditSession(saved)
        edit.update(new[0]['id'],seconds=new[0]['seconds']+.01);edit.undo();assert edit.value==saved
        edit.delete(new[0]['id']);edit.undo();assert edit.value==saved
        assert br.History(out/(name+'.sqlite')).read()==saved
        checks.append(dict(variant=name,new_seconds=[r['seconds'] for r in new],
            new_player_seconds=[r['seconds']-start for r in new],count=len(new),total_points=len(saved['beats']),
            outside_new_windows_max_abs_difference=outside,peak=float(np.max(np.abs(b))),
            sample_rate=sr,frames=len(b),save_reload_equal=True,move_delete_undo_equal=True,
            delivered_revision=saved['revision'],status=saved['status'],
            tempo_hypothesis=saved['rest_continuation']))
    after={str(p):br.digest(p.read_bytes()) for p in protected}
    assert before==after
    br.require_fresh(base)
    write(out/'verification.json',dict(status='awaiting_user_listening',variants=checks,
        original_points_preserved=73,heard_suitable_points=3,protected_files=len(before),protected_changed=[],
        prior_audio_byte_identical=(out/'A-previous-73-clicks.wav').read_bytes()==(old/'B-suggested-clicks.wav').read_bytes(),
        sources_before=before,sources_after=after,source_music_modified=False,whole_grid_confirmed=False,
        real_position_reference=None,real_accuracy=None,independent_gain_change=False,
        sample_rate=sr,frames=len(a),duration_seconds=len(a)/sr,
        normalization='Same original PCM and 880Hz / gain .18 / 35ms clicks; no separate normalization',
        alignment='Original registered offset0; not acoustically reverified'))
    nearby=[dict(id=r['id'],source_seconds=r['seconds'],player_seconds=r['seconds']-start,
                 break_before=r['break_before']) for r in d['beats'] if left-1<r['seconds']<right+1]
    write(out/'timing-evidence.json',dict(mapping='source_seconds = player_seconds + selection_start',
        selection_start=start,rounded_user_range=[1.37,2.17],exact_source_range=[left,right],
        exact_player_range=[left-start,right-start],nearby_original_points=nearby,
        previous_assessment=assessment,accepted_points=[r for r in d['beats'] if r['id'] in accepted_ids]))
    table=[]
    for name,saved in saved_options:
        m=saved['rest_continuation']
        for index,t in enumerate(m['proposed_seconds'],1):
            table.append('<tr><td>%s · 新点%d</td><td>%.6f</td><td>%.6f</td><td>待试听；%s</td></tr>'%(
                'B（补3点）' if m['cycles']==4 else 'C（补2点）',index,t,t-start,
                '较接近两侧速度，休止内略加速再回速' if m['cycles']==4 else '较慢备选，需明显减速再回速，证据较弱'))
    accepted='、'.join('%.6f秒（播放器%.6f秒）'%(r['seconds'],r['seconds']-start) for r in d['beats'] if r['id'] in accepted_ids)
    content='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>正常休止处两种补点候选</title>
<style>body{font:17px system-ui;max-width:1080px;margin:30px auto;background:#f7f6f2;color:#222}audio{width:100%%}td,th{padding:10px;border-bottom:1px solid #ccc;text-align:left}.ok{color:#238554}.new{color:#8a3db5}code{overflow-wrap:anywhere}</style>
<h1>正常休止处 · 两种补点候选</h1><p>你已说明此处是正常休止，节拍持续；具体补点数量和位置仍待试听。</p>
<p>播放器0秒=原曲%.6f秒。你说的1.37–2.17秒对应现有精确边界：播放器%.6f–%.6f秒／原曲%.6f–%.6f秒，长0.8秒。</p>
<p class="ok">此前三个点已试听认为合适：%s。它们在下面三路音频中完全相同；这条局部反馈不会确认整个网格、拍号或首拍。</p>
<h2>A 对照：原候选＋此前三个合适的补点（73点）</h2><audio id="a" controls preload="metadata" src="A-previous-73-clicks.wav"></audio>
<h2 class="new">B 优先试听：这一处新增3点（76点）</h2><audio id="b" controls preload="metadata" src="B-four-cycles.wav"></audio>
<h2 class="new">C 较慢备选：这一处新增2点（75点）</h2><audio id="c" controls preload="metadata" src="C-three-cycles.wav"></audio>
<p><button onclick="focusAt('a')">A 从0.9秒听</button> <button onclick="focusAt('b')">B 从0.9秒听</button> <button onclick="focusAt('c')">C 从0.9秒听</button>　同位置切换：<button onclick="swap('a')">A</button> <button onclick="swap('b')">B</button> <button onclick="swap('c')">C</button></p>
<table><tr><th>候选与序号</th><th>原曲秒</th><th>播放器秒</th><th>状态与依据</th></tr>%s</table>
<p>两侧周期估计0.217739→0.217470秒，原趋势跨空隙约3.676个间隔。B假设跨4个间隔、缺3点；瞬时周期约0.191–0.218秒。C假设跨3个间隔、缺2点；需放慢至约0.306秒。B相对更接近邻近速度，C是较弱的可听备选，均没有独立的准确位置真值。</p>
<p>两版固定原端点与端点速度，以平滑速度曲线满足各自的整数脉冲数量；只生成新点，不移动原拍点或音符，也不设等间距量化。内部速度曲线是待听假设，不是从休止里测得的事实。23.693750秒的短间隔起音仍未改成拍点。</p>
<p>同录音/裁剪/采样率/点击音色音量；A与此前B文件逐字节相同。B、C与A的差异严格局限在各自新点的35ms窗口内。</p>
<p>编辑B：<code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code><br>编辑C：<code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code></p>
<p><span class="ok">绿=此前已听合适的原位置</span>，<span class="new">紫=待听推测点</span>。拖动已认可点会使其回到待复听显示；撤销可恢复。新点可拖动、删除、撤销、关闭取消。两版分别保存，彼此不是同一网格的叠加；本页是冻结快照。</p>
<p><a href="original-70-clicks.wav">最初70点音频也保留在此</a>。所有旧档案不变，无自动确认/拍号推断/首拍推断/钢琴修改。请评价B或C，也可都不采用。</p>
<script>let active='a';const tracks=[...document.querySelectorAll('audio')];function focusAt(id){const x=document.getElementById(id);tracks.forEach(y=>y.pause());x.currentTime=.9;x.play()}function swap(id){const t=document.getElementById(active).currentTime;tracks.forEach(y=>y.pause());const x=document.getElementById(id);x.currentTime=t;x.play()}tracks.forEach(x=>x.addEventListener('play',()=>{active=x.id;tracks.forEach(y=>{if(y!==x)y.pause()})}));</script></html>'''%(
        start,left-start,right-start,left,right,accepted,''.join(table),
        html.escape(str(out/'B-four-cycles.sqlite')),html.escape(str(out/'C-three-cycles.sqlite')))
    (out/'LISTEN.html').write_text(content,encoding='utf-8')
    print(json.dumps(dict(output=str(out),variants=[dict(name=c['variant'],seconds=c['new_seconds'],player=c['new_player_seconds']) for c in checks],protected_files=len(before),changed=0),ensure_ascii=False))


if __name__=='__main__':main()
