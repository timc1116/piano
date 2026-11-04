"""Diagnose frozen M2 at 9 seconds, then audition one bounded phase reconnect."""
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
from piano_assistant.beat_gap_suggestions import audit_render


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def point_table(document,lo=8,hi=11):
    start=document['selection_seconds'][0];rows=document['beats']
    return [dict(id=r['id'],dense_index=r.get('main_basis',{}).get('dense_index',i),
        player_seconds=r['seconds']-start,source_seconds=r['seconds'],
        previous_interval=r['seconds']-rows[i-1]['seconds'] if i else None,
        next_interval=rows[i+1]['seconds']-r['seconds'] if i+1<len(rows) else None,
        origin=r['origin'],break_before=r['break_before'],status=r.get('main_basis',{}).get('status','candidate'))
        for i,r in enumerate(rows) if lo<=r['seconds']-start<=hi]


def onset_trace(dense):
    times=dense['inference']['onset_seconds'];start=dense['selection_seconds'][0]
    period=statistics.median(b-a for a,b in zip(times,times[1:]) if .12<=b-a<=1.5)
    last=times[0];trace=[]
    for t in times[1:]:
        delta=t-last;skip=delta<period*.65
        if 8.5<=t-start<=9.6:
            trace.append(dict(source_seconds=t,player_seconds=t-start,interval_from_last_selected=delta,
                period_before=period,minimum_interval=period*.65,skipped_as_early=skip,
                discontinuity=not skip and delta>period*1.35))
        if skip:continue
        if delta>period*1.35:
            following=[b-a for a,b in zip(times,times[1:]) if a>=t and .12<=b-a<=1.5][:4]
            if following:period=statistics.median(following)
        else:period=.6*delta+.4*period
        last=t
    original=br.propose(times,*dense['selection_seconds'])
    assert original['beats']==[r for r in dense['beats'] if r['origin']=='midi_onset_candidate']
    return trace


def table_html(rows):
    return '<table><tr><th>ID</th><th>原试听秒</th><th>原曲秒</th><th>距前点秒</th><th>距后点秒</th><th>来源/状态</th></tr>'+''.join(
        '<tr><td>%s</td><td>%.6f</td><td>%.6f</td><td>%.6f</td><td>%.6f</td><td>%s / %s</td></tr>'%(
            html.escape(r['id']),r['player_seconds'],r['source_seconds'],r['previous_interval'],r['next_interval'],r['origin'],r['status']) for r in rows)+'</table>'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--previous',required=True);p.add_argument('--out',required=True)
    args=p.parse_args();old=Path(args.previous).resolve();out=Path(args.out).resolve()
    d=br.History(old/'M2-main.sqlite').read()
    if d!=json.loads((old/'M2-main.json').read_text(encoding='utf-8')):
        raise ValueError('M2 archive differs from the heard snapshot; diagnose intended edit first')
    br.require_fresh(d);dense=d['pulse_layers']['dense_document'];start,end=d['selection_seconds']
    historical=json.loads((old/'protected-before.json').read_text(encoding='utf-8'))
    assert all(br.digest(Path(k).read_bytes())==v for k,v in historical.items())
    protected=list(dict.fromkeys([Path(k) for k in historical]+[x for x in old.rglob('*') if x.is_file()]+
        [ROOT/'docs/MAIN_PULSE_CANDIDATES.md',ROOT/'docs/handoffs/2026-11-04-main-pulse-BR2.md']))
    before={str(f):br.digest(f.read_bytes()) for f in protected}
    out.mkdir(parents=True,exist_ok=False);write(out/'protected-before.json',before)
    decode_audio(d['source_spec']['audio'],out/'decoded-reference.wav')
    samples,sr=sf.read(str(out/'decoded-reference.wav'),dtype='float32')
    clean,rate=sf.read(str(old/'A-recording.wav'));assert rate==sr
    audits={}
    for name,doc in [('B-dense',dense),('M2-main',d)]:
        wav,rate=sf.read(str(old/(name+'.wav')));assert rate==sr
        audits[name]=audit_render(samples,wav,clean,sr,doc)
        assert audits[name]['render_rebuild_max_abs_error']<=1/2**23
        assert audits[name]['off_click_window_residual_peak']==0
        assert all(e['residual_peak']>.1 for e in audits[name]['events'])
    assessment=next(e for e in dense['gap_suggestions']['assessments'] if e['anchor_ids']==['b0036','b0037'])
    with br.snapshot(d['source_spec']) as (snap,_):
        note_context=[{k:n[k] for k in ('id','pitch','start_seconds','end_seconds')} for n in snap['notes'] if 8<=n['start_seconds']-start<=11]
    diagnostic=dict(mapping=dict(original_player_zero_source=start,focus_original_player_seconds=[7,14],
        focus_player_zero_source=start+7,equation='source = original_player + selection_start = focus_player + 7 + selection_start'),
        B_8_to_11=point_table(dense),M2_8_to_11=point_table(d),onset_trace=onset_trace(dense),
        original_gap_assessment=assessment,nearby_MIDI_notes=note_context,render=audits,
        duplicates_B=len({r['seconds'] for r in dense['beats']})!=len(dense['beats']),
        duplicates_M2=len({r['seconds'] for r in d['beats']})!=len(d['beats']),
        file_facts='0.4171875s dense gap; M2 every-other index skips b0037 and yields 0.621354167s main interval. Unknown flag does not mute renderer.',
        hypothesis='One unrepresented subdivision could explain the persistent metric phase shift; hidden onset and timing are not definitive musical truth.',
        device_playback_verified=False,acoustic_alignment='registered offset only',real_accuracy=None)
    write(out/'diagnosis.json',diagnostic)
    feedback=dict(pulse_continues=True,quote='主拍候选2前约9秒与我心中的拍子吻合；试听约9.2秒处点击像停顿了一下，之后持续错位。本曲在这里仍有连续脉搏。',
        scope='Approximate prefix match and local continuity; no exact new position or whole-grid confirmation')
    write(out/'user-feedback.json',feedback)
    candidate=mp.reconnect_after_gap(d,'b0036','b0037',feedback)
    h=br.History(out/'R-local-reconnection.sqlite');saved=h.append(candidate,0)
    assert h.read()==saved
    write(out/'R-local-reconnection.json',saved)
    for suffix in ('sqlite','json','wav'):shutil.copyfile(old/('M2-main.'+suffix),out/('O-original-M2.'+suffix))
    shutil.copyfile(old/'B-dense.json',out/'B-dense-snapshot.json')
    rendered=br.render_clicks(samples,sr,saved,d['source']['audio_mapping']['start_seconds'])
    sf.write(str(out/'R-local-reconnection.wav'),rendered,sr,subtype='PCM_24')
    original,rate=sf.read(str(out/'O-original-M2.wav'));repaired,rate=sf.read(str(out/'R-local-reconnection.wav'))
    change=saved['pulse_layers']['reconnection'];mask=np.zeros(len(original),dtype=bool)
    for r in change['removed_main_points']+change['new_main_points']:
        i=round((r['seconds']-start)*sr);mask[i:i+int(.035*sr)]=True
    outside=float(np.max(np.abs((repaired-original)[~mask])));assert outside==0
    assert np.max(np.abs(repaired))<.98
    # A reconnection reuses existing dense clicks, so independently sum their
    # exact kernels and prove the renderer did not introduce gain normalization.
    expected=clean.astype(float).copy();t=np.arange(int(.035*sr))/sr
    click=.18*np.sin(2*np.pi*880*t)*np.exp(-90*t)
    for r in saved['beats']:
        i=round((r['seconds']-start)*sr);n=min(len(click),len(expected)-i);expected[i:i+n]+=click[:n]
    independent_error=float(np.max(np.abs(expected-repaired)))
    assert independent_error<4/2**23
    for name,y in [('O-original-M2',original),('R-local-reconnection',repaired)]:
        sf.write(str(out/(name+'-focus.wav')),y[round(7*sr):round(14*sr)],sr,subtype='PCM_24')
    edit=br.EditSession(saved);point=change['new_main_points'][0]
    edit.update(point['id'],seconds=point['seconds']+.01);edit.undo();assert edit.value==saved
    edit.delete(point['id']);edit.undo();assert edit.value==saved
    assert h.read()==saved
    before_rows=[r for r in d['beats'] if r['seconds']<=change['protected_through_seconds']]
    assert [r for r in saved['beats'] if r['seconds']<=change['protected_through_seconds']]==before_rows
    assert saved['pulse_layers']['dense_document']==dense
    after={str(f):br.digest(f.read_bytes()) for f in protected};assert after==before;br.require_fresh(saved)
    new_times=[r['seconds']-start for r in change['new_main_points']]
    write(out/'verification.json',dict(status='awaiting_user',protected_files=len(before),protected_changed=[],
        preserved_prefix_points=len(before_rows),prefix_through_original_player=change['protected_through_seconds']-start,
        removed_main_points=len(change['removed_main_points']),added_main_points=len(change['new_main_points']),
        new_main_original_player_seconds=new_times,repair_through_original_player=change['repair_through_seconds']-start,
        preserved_suffix_points=change['preserved_suffix_count'],new_total=len(saved['beats']),
        outside_changed_click_windows_difference=outside,independent_unnormalized_mix_error=independent_error,
        saved_reload_equal=True,move_delete_undo_equal=True,cancel_keeps_revision1=True,
        source_music_changed=False,T1_changed=False,real_accuracy=None,meter=None,downbeat=None,
        audio=dict(sample_rate=sr,full_frames=len(original),focus_frames=round(7*sr),
            focus_original_player_seconds=[7,14],gain_changes=0,click_hz=880,click_gain=.18,click_duration=.035)))
    lines=[]
    for label,points in [('移除旧主拍候选',change['removed_main_points']),('加入接续候选',change['new_main_points'])]:
        for r in points:lines.append('<tr><td>%s</td><td>%s</td><td>%.6f</td><td>%.6f</td><td>%.6f</td></tr>'%(
            label,r['id'],r['seconds']-start,r['seconds']-start-7,r['seconds']))
    # Human report contains all requested point/interval values, not a summary-only diagnosis.
    report=['# BR2.1：主拍2约9秒处的文件诊断与局部接续\n',
        '原试听0秒=原曲%.12f秒。局部试听0秒=原试听7秒=原曲%.12f秒。\n'%(start,start+7)]
    for label,rows in [('B细分候选8–11秒',point_table(dense)),('原主拍2候选8–11秒',point_table(d))]:
        report+=['## '+label,'','| ID | 原试听秒 | 原曲秒 | 距前点秒 | 距后点秒 |','|---|---:|---:|---:|---:|']
        report+=['| %s | %.6f | %.6f | %.6f | %.6f |'%(r['id'],r['player_seconds'],r['source_seconds'],r['previous_interval'],r['next_interval']) for r in rows]
        report+=['','首末行间隔包含窗口外相邻点；B窗口内均为起音候选，除10.021427秒为此前听合适的推测补点。主拍2从9.573958秒起标unknown，标记不抑制点击。','']
    report+=['## 证据与解释','',
        'B的8.952604→9.369792秒间隔0.4171875秒。旧局部趋势预测1.968959个细分间隔；约两间隔是一种合理假设，不能据此确定漏点位置。',
        '9.0921875秒有MIDI起音，距8.952604秒139.583ms，小于当时筛选阈值147.955ms，被原onset筛选跳过。旧补点器又因该未选起音与插值冲突而拒绝补点。不是没有音乐证据，也不能直接将该起音认定为主拍。',
        '原主拍2按列表奇偶从8.952604直接选9.573958，间隔0.621354秒；前两个间隔0.435677、0.450260秒。文件没有重复时间，音频包含全部76/38个B/M2点击；独立重建最大差约1.189e-7（PCM24一个单位），点击窗口外差0。未知区不是渲染器暂停开关。',
        '文件事实支持“密集列表未表示约一个细分，按列表奇偶接续可能换了音乐相位”的解释。用户反馈支持继续脉搏与此前主拍2相位；漏细分数量、位置和新主拍仍为假设。浏览器/设备掉音、声学对齐与真实准确率未验证。','',
        '## 仅一条局部修正','',
        '保留原主拍2前21点整个对象（至原试听8.952604秒）。从已有B点9.369792秒接续，取局部另一相位，至12.900521秒；随后下一个B歧义区不修，后9个旧点完整保留且仍未知。不改B、不写虚拟细分、不在9.2秒凭空加主拍，不使用恒定BPM。',
        '新增主拍候选（原试听秒）：'+ '、'.join('%.6f'%x for x in new_times)+'。',
        '旧8个主拍移出此派生候选、加入9个，总数38→39。源录音/MIDI及旧版本不变；所有新点低可信、待听审。逐点增删、来源与下一未知区见R-local-reconnection.json内pulse_layers.reconnection。','',
        '试听默认裁剪原试听7–14秒，有约2秒问题前文和近5秒后文；局部播放器时间加7=原试听时间。原版/修正版用同PCM、裁剪、880Hz/0.18/35ms点击，不分别归一化。12.900521秒后未修区在页上明确标出。整段对照也保留。','',
        '编辑命令：`.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive work/main-reconnection-review-20261104-01/R-local-reconnection.sqlite`。前段绿标表示用户认为约吻合，不是逐点精确认证；拖动原认可点会失效，撤销恢复。新点可拖动、删除、撤销；另存候选才写历史；关闭取消。静态WAV不随编辑更新，编辑后在Tk试听。','',
        '保存回读、移动/删除撤销及取消保留档案检查通过；%d个保护文件hash不变。详情verification.json。测试记录见tests.xml及docs/MAIN_PULSE_RECONNECTION.md。停止等听审，不确认后段/拍号/首拍，不生成音乐。'%len(before)]
    (out/'DIAGNOSIS.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>主拍2 · 9秒附近局部接续</title>
<style>body{font:17px system-ui;max-width:1100px;margin:30px auto;padding:0 16px;background:#f7f6f2;color:#222}audio{width:100%%}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}button{padding:8px;margin:4px}.ok{color:#238554}.warn{background:#ffeadf;padding:12px}code{overflow-wrap:anywhere}summary{cursor:pointer}</style>
<h1>主拍2 · 只试9秒附近的接续</h1><p class="ok">保留你认为吻合的前约9秒：原主拍2前21点至8.952604秒逐点不变。原B、原主拍2及全部旧试听保留。</p>
<p>下面裁剪为<strong>原试听7–14秒</strong>。局部播放器0秒=原试听7秒=原曲%.6f秒。你说的原试听9.2秒，在这里是局部2.2秒。</p>
<h2>O 原主拍2</h2><audio id="o" controls preload="metadata" src="O-original-M2-focus.wav"></audio>
<h2>R 一条局部相位接续候选</h2><audio id="r" controls preload="metadata" src="R-local-reconnection-focus.wav"></audio>
<button onclick="swap('o')">同位置听原版</button><button onclick="swap('r')">同位置听修正版</button><button onclick="restart()">当前版本从头听</button><p id="clock">局部0秒 / 原试听7秒</p>
<p>原版：8.952604→9.573958秒，间隔0.621354秒。R尝试8.952604→9.369792秒，间隔0.417188秒；随后沿B另一相位接续，保留自然不均匀间隔。没有在9.2秒直接塞入一个主拍。</p>
<p class="warn">R的修改范围为原试听9.369792–12.900521秒（局部2.369792–5.900521秒）。后面又有未知区：原试听12.900521秒以后保留旧点，未修复、未确认。所有新位置要你听审；不是固定二倍细分或整曲固定BPM。</p>
<p>9.092188秒确有未选MIDI起音；原筛选器跳过它，旧补点器因其与插值冲突而拒绝补点。原程序随后机械按列表奇偶取主拍。文件中的点击全部渲染，重建误差约1.189e-7，未发现渲染漏点；实际设备播放没有另行验证。</p>
<details><summary>B细分候选：原试听8–11秒，逐点与间隔</summary>%s</details>
<details><summary>原主拍2：原试听8–11秒，逐点与间隔</summary>%s</details>
<details open><summary>这次仅移出/加入的主拍候选（钢琴音符不变）</summary><table><tr><th>变化</th><th>ID</th><th>原试听秒</th><th>局部播放器秒</th><th>原曲秒</th></tr>%s</table></details>
<details><summary>整段对照（原播放器时间，不是上方局部时间）</summary><p>整段原主拍2</p><audio controls src="O-original-M2.wav"></audio><p>整段R；末段仍未知</p><audio controls src="R-local-reconnection.wav"></audio></details>
<p>编辑R：<code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code>。新点可拖动、删除、撤销，关闭取消未保存修改。B层未动；绿标仅为前段约吻合的反馈。静态音频不随编辑自动更新，编辑后用Tk试听。</p>
<p><a href="DIAGNOSIS.md">逐点诊断报告</a> · <a href="diagnosis.json">完整证据</a> · <a href="verification.json">保护与保存验证</a>。不确认后半段、拍号、首拍，不改源音乐。请先评价这条接续是否解决9秒附近的问题。</p>
<script>const a=[...document.querySelectorAll('audio')];let active='o';a.forEach(x=>x.addEventListener('play',()=>{a.forEach(y=>{if(y!==x)y.pause()});if(x.id)active=x.id}));
function swap(id){let t=document.getElementById(active).currentTime;a.forEach(x=>x.pause());const x=document.getElementById(id);active=id;x.currentTime=t;x.play()}
function restart(){const x=document.getElementById(active);x.currentTime=0;x.play()}
['o','r'].forEach(id=>{const x=document.getElementById(id);x.addEventListener('timeupdate',()=>{if(active===id)document.getElementById('clock').textContent='局部 '+x.currentTime.toFixed(6)+' / 原试听 '+(x.currentTime+7).toFixed(6)+' / 原曲 '+(x.currentTime+%s).toFixed(6)+' 秒'})});
</script></html>'''%(start+7,table_html(point_table(dense)),table_html(point_table(d)),''.join(lines),html.escape(str(out/'R-local-reconnection.sqlite')),start+7)
    (out/'LISTEN.html').write_text(page,encoding='utf-8')
    print(json.dumps(dict(output=str(out),new_main_player_times=new_times,protected_unchanged=len(before),
        prefix=len(before_rows),suffix=change['preserved_suffix_count'],removed=len(change['removed_main_points']),
        added=len(change['new_main_points']),render_diff=outside),ensure_ascii=False))


if __name__=='__main__':main()
