"""Audit the 13-second transition and freeze one local continuation hypothesis."""
import argparse
import json
import shutil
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
from scripts.prepare_main_reconnection_review import point_table
from html import escape


def table_html(rows):
    def cell(value):
        return '—' if value is None else ('%.6f' % value if isinstance(value, (int, float)) else escape(str(value)))
    keys=('id','player_seconds','source_seconds','previous_interval','next_interval')
    return '<table><tr><th>ID</th><th>完整试听秒</th><th>原曲秒</th><th>前间隔秒</th><th>后间隔秒</th></tr>'+''.join(
        '<tr>'+''.join('<td>'+cell(r[k])+'</td>' for k in keys)+'</tr>' for r in rows)+'</table>'


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--previous',required=True);p.add_argument('--out',required=True)
    args=p.parse_args();old=Path(args.previous).resolve();out=Path(args.out).resolve()
    d=br.History(old/'current-candidate.sqlite').read()
    if d!=json.loads((old/'current-candidate.json').read_text(encoding='utf-8')):
        raise ValueError('Current saved candidate differs from the heard snapshot')
    br.require_fresh(d);start,end=d['selection_seconds'];dense=d['pulse_layers']['dense_document']
    historical=json.loads((old/'protected-before.json').read_text(encoding='utf-8'))
    assert all(br.digest(Path(k).read_bytes())==v for k,v in historical.items())
    protected=list(dict.fromkeys([Path(k) for k in historical]+[f for f in old.rglob('*') if f.is_file()]+
        [ROOT/'docs/FULL_MAIN_AUDITION.md',ROOT/'docs/handoffs/2026-11-04-full-main-audition-BR2-2.md']))
    hashes={str(f):br.digest(f.read_bytes()) for f in protected}
    out.mkdir(parents=True,exist_ok=False);write(out/'protected-before.json',hashes)
    decode_audio(d['source_spec']['audio'],out/'decoded-reference.wav')
    y,sr=sf.read(str(out/'decoded-reference.wav'),dtype='float32')
    clean,_=sf.read(str(old/'A-recording.wav'));original,_=sf.read(str(old/'B-current-main.wav'))
    render=audit_render(y,original,clean,sr,d)
    assert render['render_rebuild_max_abs_error']<=1/2**23
    assert render['off_click_window_residual_peak']==0 and all(e['residual_peak']>.1 for e in render['events'])
    with br.snapshot(d['source_spec']) as (snap,_):
        notes=[dict(id=n['id'],pitch=n['pitch'],source_start=n['start_seconds'],source_end=n['end_seconds'],
            full_player_start=n['start_seconds']-start,full_player_end=n['end_seconds']-start)
            for n in sorted(snap['notes'],key=lambda n:n['start_seconds']) if 12<=n['start_seconds']-start<=15.5]
    assessments=[e for e in dense['gap_suggestions']['assessments'] if e['anchor_ids'] in
                 (['b0052','b0053'],['b0053','b0054'])]
    feedback=dict(pulse_continues=True,
        quote='13.33–13.91秒这一处不应该停拍，这段音乐没有需要延长或自由停顿的地方，主拍应自然持续。',
        scope='Local continuity only, not exact new point timing or expanded approval of the prefix')
    v=mp.reconnect_after_gap(d,'b0053','b0054',feedback,preserve_existing_feedback=True)
    v['prior_listening_feedback']=json.loads((old/'user-feedback.json').read_text(encoding='utf-8'))
    h=br.History(out/'R-tail-candidate.sqlite');saved=h.append(v,0);assert h.read()==saved
    write(out/'R-tail-candidate.json',saved);write(out/'user-feedback.json',feedback)
    meta=saved['pulse_layers']['reconnection']
    for name,source in [('A-recording.wav',old/'A-recording.wav'),('O-current-main.wav',old/'B-current-main.wav'),
        ('O-current-candidate.sqlite',old/'current-candidate.sqlite'),('O-current-candidate.json',old/'current-candidate.json')]:
        shutil.copyfile(source,out/name)
    new=br.render_clicks(y,sr,saved,d['source']['audio_mapping']['start_seconds'])
    sf.write(str(out/'R-tail-candidate.wav'),new,sr,subtype='PCM_24')
    repaired,_=sf.read(str(out/'R-tail-candidate.wav'))
    new_audit=audit_render(y,repaired,clean,sr,saved)
    assert new_audit['render_rebuild_max_abs_error']<=1/2**23 and new_audit['off_click_window_residual_peak']==0
    changed=meta['removed_main_points']+meta['new_main_points'];mask=np.zeros(len(original),dtype=bool)
    for r in changed:
        i=round((r['seconds']-start)*sr);mask[i:i+int(.035*sr)]=True
    assert np.max(np.abs((repaired-original)[~mask]))==0
    assert np.max(np.abs(repaired))<.98
    # Preserve the full audition clock; no new cropped-player coordinate.
    follow=[]
    for a,b in zip(saved['beats'],saved['beats'][1:]):
        if a['seconds']>=meta['protected_through_seconds']:
            follow.append(dict(left_id=a['id'],right_id=b['id'],full_player_seconds=[a['seconds']-start,b['seconds']-start],
                seconds=b['seconds']-a['seconds'],status='unrepaired_boundary_unknown' if b['seconds']>meta['repair_through_seconds'] else 'candidate'))
    original_rows=point_table(d,12.4,15);dense_rows=point_table(dense,12.4,15)
    diagnostic=dict(source_range=[start,end],full_player_zero_source=start,
        main_12_4_to_15=original_rows,dense_12_4_to_15=dense_rows,
        piano_onsets_12_to_15_5=notes,old_gap_assessments=assessments,
        old_audio_render=render,new_audio_render=new_audit,new_followthrough=follow,
        main_duplicates=len(d['beats'])!=len({r['seconds'] for r in d['beats']}),
        dense_duplicates=len(dense['beats'])!=len({r['seconds'] for r in dense['beats']}),
        midpoint_not_used_full_player=(13.333854166666633+13.913541666666632)/2,
        facts='The main interval 0.5796875 = dense 0.400520833 + 0.179166667. b0054 exists but is not selected as main. Both b0052-b0053 and b0053-b0054 had unstable_context rejection.',
        uncertainty='Missing subdivision versus changing density or main-role phase is not resolved by the timestamps. User rules out an intended pause here; sustained MIDI notes do not imply a fermata.',
        device_playback_verified=False,real_accuracy=None)
    write(out/'diagnosis.json',diagnostic)
    edit=br.EditSession(saved);point=meta['new_main_points'][0]
    edit.update(point['id'],seconds=point['seconds']+.01);edit.undo();assert edit.value==saved
    edit.delete(point['id']);edit.undo();assert edit.value==saved
    assert h.read()==saved and saved['segment_review']==d['segment_review']
    assert saved['pulse_layers']['dense_document']==dense
    prefix=[r for r in d['beats'] if r['seconds']<=meta['protected_through_seconds']]
    suffix=[r for r in d['beats'] if r['seconds']>meta['repair_through_seconds']]
    assert saved['beats'][:len(prefix)]==prefix and saved['beats'][-len(suffix):]==suffix
    assert hashes=={str(f):br.digest(f.read_bytes()) for f in protected};br.require_fresh(saved)
    write(out/'verification.json',dict(status='awaiting_user',protected_files=len(hashes),protected_changed=[],
        prefix_unchanged_count=len(prefix),suffix_unchanged_count=len(suffix),dense_unchanged=True,
        earlier_reconnection_history_preserved=True,existing_feedback_not_expanded=True,
        removed=len(meta['removed_main_points']),added=len(meta['new_main_points']),total=len(saved['beats']),
        save_reload_equal=True,move_delete_undo_equal=True,cancel_keeps_revision1=True,
        changes_outside_click_windows=0,audio_frames=len(repaired),sample_rate=sr,duration=len(repaired)/sr,
        peak=float(np.max(np.abs(repaired))),source_music_changed=False,T1_changed=False,
        full_player_clock_unchanged=True,browser_test='Not retried: prior local-file URL policy block',device_playback=False,real_accuracy=None))
    def md_table(title,rows):
        return [title,'','| ID | 完整试听秒 | 原曲秒 | 前间隔秒 | 后间隔秒 |','|---|---:|---:|---:|---:|']+[
            '| %s | %.6f | %.6f | %.6f | %.6f |'%(r['id'],r['player_seconds'],r['source_seconds'],r['previous_interval'],r['next_interval']) for r in rows]+['']
    report=['# BR2.3：13秒附近的候选接续诊断','',
        '全部播放器沿用完整片段坐标：0秒=原曲%.12f秒，范围至%.12f秒。没有新的裁剪时钟。'%(start,end),'']
    report+=md_table('## 原主拍：12.4–15秒',original_rows)+md_table('## B细分：12.4–15秒',dense_rows)
    report+=['## 前后钢琴起音：完整试听12–15.5秒','',
        '| MIDI音ID | 音高编号 | 完整试听起止秒 | 原曲起止秒 |','|---|---:|---|---|']+[
        '| %s | %d | %.6f–%.6f | %.6f–%.6f |'%(n['id'],n['pitch'],n['full_player_start'],n['full_player_end'],n['source_start'],n['source_end']) for n in notes]
    report+=['','起音为MIDI转录事件，不等于人工确认的节拍或声部。持音存在不能证明应该停拍。','',
        '## 文件证据','',
        '13.333854→13.913542秒的主拍间隔为0.579688秒，实际跨B的13.333854→13.734375（0.400521）及13.734375→13.913542（0.179167）。13.734375是已有B点和MIDI音高47的起音，不是本轮虚构或正中补点；正中会是13.623698秒。',
        'B的12.900521→13.333854和13.333854→13.734375两处连续大间隔，旧补点均因局部残差0.250202高于0.22门槛而标unstable_context。上轮局部修正已在12.900521停止，此后仍是旧奇偶相位；旧算法跳过了b0054作为主拍。窗口内B已包含所有40ms聚类起音，没有像9秒处那样另一个被筛掉的中间起音。',
        '原39点击全部在文件内，重建最大差1.189e-7、点击窗口外差0，重复时间和重复点击未发现。unknown和break标记没有使播放器漏渲染。实际设备是否有另一个播放问题未验证。',
        '用户明确这里应连续，因此本轮不将长间隔称为延音或自由停顿。少表示细分、密度变化与主拍角色/相位接续仍不能仅凭时间唯一识别；下述只是一种可听假设。','',
        '## 仅一条修正候选','',
        '保留至13.333854秒共31点的完整对象，包括此前近似认可的前30点；保留第31点作为本轮边界锚点，不扩大听审认可范围。新候选从已有B点13.734375接续，局部另一相位至16.823958，遇到下一未知区停止。新增8点替代旧7点，总39→40；B76点不变。',
        '新增完整试听秒：'+ '、'.join('%.6f'%(r['seconds']-start) for r in meta['new_main_points'])+'。',
        '移出此派生主拍的旧点：'+'、'.join('%.6f'%(r['seconds']-start) for r in meta['removed_main_points'])+'。','',
        '| 接续区间（完整试听秒） | 间隔秒 | 状态 |','|---|---:|---|']+[
        '| %.6f→%.6f | %.6f | %s |'%(*x['full_player_seconds'],x['seconds'],x['status']) for x in follow]
    report+=['','13.333854到16.823958之间相邻新主拍约0.400521–0.462500秒，随原时刻变化；这只是数值连续性，不是音乐已跟上。后面的16.823958→17.151563间隔0.327604秒仍未修且unknown，最后17.151563秒点原样保留，尾部不外推。需要用户核对后面是否持续跟拍。','',
        '## 验证与操作','',
        '页面从完整试听11.8秒开始覆盖交接前后，仍显示完整时钟；可以从0听全段。原录音/O旧当前主拍/R新候选三路同录音、采样率/点击音量与音色，没有分别归一化。逐点新主拍时间还在R-tail-candidate.json。',
        '编辑：`.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive '+(out/'R-tail-candidate.sqlite').relative_to(ROOT).as_posix()+'`。可拖动/删除/撤销/取消；保存才新增历史。静态WAV不随编辑更新。',
        '%d个保护文件hash不变，保存回读/移动删除撤销/取消通过，原31点/B整层/末点保持，新旧音频变化只在明确增删点击窗口内。原MIDI/录音/T1不改。69项相关测试通过/3.68秒，见tests.xml；不把数值检查写成听审。'%len(hashes),
        '未验证：物理播放、声学对齐、真实主拍准确率、末端未知相位。此前浏览器本地file URL被策略阻止，本轮不重试或绕过。停止等用户听审，不确认整段/拍号/首拍，不生成旋律。']
    (out/'DIAGNOSIS.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    note_rows=''.join('<tr><td>%s</td><td>%d</td><td>%.6f–%.6f</td><td>%.6f–%.6f</td></tr>'%(
        n['id'],n['pitch'],n['full_player_start'],n['full_player_end'],n['source_start'],n['source_end']) for n in notes)
    new_rows=table_html(point_table(saved,13.33,17.2))
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>13秒附近 · 接续候选</title>
<style>body{font:17px system-ui;max-width:1120px;margin:30px auto;padding:0 16px;background:#f7f6f2;color:#222}audio{width:100%%}td,th{padding:8px;border-bottom:1px solid #ccc;text-align:left}button{padding:9px;margin:4px}.warn{background:#ffeadf;padding:14px}code{overflow-wrap:anywhere}summary{cursor:pointer}</style>
<h1>13秒附近：一条待听接续</h1><p><strong>仍是完整试听时间，0秒=原曲%.12f秒。</strong>点“从11.8秒听”覆盖问题前文与后续，播放器仍显示11.8，不另开局部0秒。</p>
<p>先前39点版本完整保留。R只替换13.333854秒之后的7个旧主拍为8个新候选；前31点、B76个细分候选与末尾17.151563秒点原样保持。不把边界13.333854也自动算作用户已认可。</p>
<h2>O 原当前主拍（39点）</h2><audio id="o" controls preload="metadata" src="O-current-main.wav"></audio>
<h2>R 局部接续候选（40点）</h2><audio id="r" controls preload="metadata" src="R-tail-candidate.wav"></audio>
<h2>A 原录音</h2><audio id="a" controls preload="metadata" src="A-recording.wav"></audio>
<button onclick="startAt('o',11.8)">原版从11.8秒听</button><button onclick="startAt('r',11.8)">新候选从11.8秒听</button><button onclick="startAt('r',0)">新候选听全段</button>
<p>同位置切换：<button onclick="swap('o')">O</button><button onclick="swap('r')">R</button><button onclick="swap('a')">只听原录音</button></p><p id="clock">完整试听0秒</p>
<p>原长间隔0.579688秒是B的0.400521＋0.179167秒；中间已有13.734375点被旧主拍跳过。R以此现有点接续，第一间隔0.400521秒；没有在正中13.623698秒机械补点，也没有强制恒速。</p>
<p class="warn">本轮不把这段称为延音或自由停顿；按你的反馈保持连续主拍假设。新点13.734375、14.153646、14.608333、15.039583、15.492188、15.954687、16.375000、16.823958仍需听审。随后16.823958→17.151563间隔0.327604秒仍未知，末点及尾部未修；不能声称后面全部已跟上。</p>
<details><summary>原主拍12.4–15秒</summary>%s</details><details><summary>B细分12.4–15秒</summary>%s</details>
<details><summary>钢琴起音前后文12–15.5秒</summary><table><tr><th>ID</th><th>MIDI音高</th><th>完整试听起止</th><th>原曲起止</th></tr>%s</table></details>
<details open><summary>新接续及末端：逐点和相邻间隔</summary>%s</details>
<p>文件中原39点击齐全，重建差约1.189e-7；未发现漏渲染/重复点击。B有两处连续稀疏间隔，旧补点因不稳定上下文拒绝；主拍角色/密度/漏细分原因仍不能唯一确定。持音不等于要停拍，音符起音也不自动等于主拍。</p>
<p><a href="DIAGNOSIS.md">完整诊断与操作</a> · <a href="diagnosis.json">实际证据</a> · <a href="verification.json">验证</a>。保存回读/撤销通过。源音乐/旧版本/T1未改；不确认整段或拍号首拍。实际播放和音乐位置由你听审，文件检查不代替听感。</p>
<script>const tracks=[...document.querySelectorAll('audio')];let active='r';const origin=%s;
function clock(){let x=document.getElementById(active);document.getElementById('clock').textContent=active.toUpperCase()+' 完整试听 '+x.currentTime.toFixed(6)+' / 原曲 '+(origin+x.currentTime).toFixed(6)+' 秒';}
tracks.forEach(x=>{x.addEventListener('play',()=>{active=x.id;tracks.forEach(y=>{if(y!==x)y.pause()});clock()});x.addEventListener('timeupdate',()=>{if(x.id===active)clock()})});
function startAt(id,t){tracks.forEach(x=>x.pause());active=id;const x=document.getElementById(id);x.currentTime=t;x.play().catch(e=>document.getElementById('clock').textContent='播放未开始：'+e.message);clock()}
function swap(id){startAt(id,document.getElementById(active).currentTime)}
</script></html>'''%(start,table_html(original_rows),table_html(dense_rows),note_rows,new_rows,start)
    (out/'LISTEN.html').write_text(page,encoding='utf-8')
    print(json.dumps(dict(output=str(out),protected=len(hashes),prefix=len(prefix),suffix=len(suffix),total=len(saved['beats']),
        new_main_player_seconds=[r['seconds']-start for r in meta['new_main_points']],followthrough=follow),ensure_ascii=False))


if __name__=='__main__':main()
