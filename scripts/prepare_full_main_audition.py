"""Freeze the existing 39-point candidate for full-excerpt listening, without edits."""
import argparse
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
from piano_assistant.audio import decode_audio
from piano_assistant.beat_gap_suggestions import audit_render


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reconnection',required=True)
    parser.add_argument('--main-review',required=True)
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    previous,main_review,out=[Path(x).resolve() for x in (args.reconnection,args.main_review,args.out)]
    current=br.History(previous/'R-local-reconnection.sqlite').read()
    original=br.History(previous/'O-original-M2.sqlite').read()
    for name,doc in [('R-local-reconnection',current),('O-original-M2',original)]:
        if doc!=json.loads((previous/(name+'.json')).read_text(encoding='utf-8')):
            raise ValueError('Archive differs from heard JSON snapshot: '+name)
        br.require_fresh(doc)
    if any(current[k]!=original[k] for k in ('source','source_spec','selection_seconds')):
        raise ValueError('Different sources/selections; cannot silently mix auditions')
    meta=current['pulse_layers']['reconnection'];rows=current['beats'];start,end=current['selection_seconds']
    prefix=[r for r in rows if r['seconds']<=meta['protected_through_seconds']]
    local=[r for r in rows if meta['protected_through_seconds']<r['seconds']<=meta['repair_through_seconds']]
    tail=[r for r in rows if r['seconds']>meta['repair_through_seconds']]
    assert prefix==[r for r in original['beats'] if r['seconds']<=meta['protected_through_seconds']]
    assert local==meta['new_main_points']
    assert tail==[r for r in original['beats'] if r['seconds']>meta['repair_through_seconds']]
    assert [len(prefix),len(local),len(tail)]==[21,9,9]
    historical=json.loads((previous/'protected-before.json').read_text(encoding='utf-8'))
    assert all(br.digest(Path(k).read_bytes())==v for k,v in historical.items())
    protected=list(dict.fromkeys([Path(k) for k in historical]+[p for p in previous.rglob('*') if p.is_file()]+
        [ROOT/'docs/MAIN_PULSE_RECONNECTION.md',ROOT/'docs/handoffs/2026-11-04-main-reconnection-BR2-1.md']))
    before={str(p):br.digest(p.read_bytes()) for p in protected}
    out.mkdir(parents=True,exist_ok=False);write(out/'protected-before.json',before)
    copies={
        'A-recording.wav':main_review/'A-recording.wav',
        'B-current-main.wav':previous/'R-local-reconnection.wav',
        'C-original-M2.wav':previous/'O-original-M2.wav',
        'current-candidate.sqlite':previous/'R-local-reconnection.sqlite',
        'current-candidate.json':previous/'R-local-reconnection.json',
        'original-M2.sqlite':previous/'O-original-M2.sqlite',
        'original-M2.json':previous/'O-original-M2.json'}
    for name,source in copies.items():shutil.copyfile(source,out/name)
    feedback=dict(quote='局部接续修正版让后面的节拍好了，我认为大致可以，但没有逐点精确确认。',
        prior_feedback='主拍候选2的前约9秒符合心里的节拍。',
        unreviewed_tail='局部修正到原试听约12.9秒为止，之后仍沿用旧候选，尚未听审。',
        scope='Approximate segment-level feedback only; all points and grid remain candidate',
        candidate_document_sha256=br.digest(br.canonical(current)),candidate_revision=current['revision'],
        candidate_unchanged=True,whole_grid_confirmed=False,meter=None,downbeat=None)
    write(out/'user-feedback.json',feedback)
    provenance=[]
    statuses={'prefix':'前段：用户认为约吻合，未逐点精确确认',
              'reconnection':'局部接续：用户认为大致可以，未逐点精确确认',
              'tail':'后段：沿用旧主拍2，尚待听审'}
    for i,r in enumerate(rows):
        segment='prefix' if r in prefix else 'reconnection' if r in local else 'tail'
        basis=r['main_basis']
        provenance.append(dict(number=i+1,id=r['id'],source_seconds=r['seconds'],full_player_seconds=r['seconds']-start,
            old_local_player_seconds=r['seconds']-start-7 if 7<=r['seconds']-start<=14 else None,
            previous_interval=r['seconds']-rows[i-1]['seconds'] if i else None,
            next_interval=rows[i+1]['seconds']-r['seconds'] if i+1<len(rows) else None,
            segment=segment,listening_status=statuses[segment],grid_status='candidate',
            origin=r['origin'],dense_id=basis['dense_id'],dense_origin=basis['dense_origin'],
            algorithm_status=basis['status'],point_sha256=br.digest(br.canonical(r)),downbeat=None,meter=None))
    write(out/'point-provenance.json',dict(candidate_sha256=feedback['candidate_document_sha256'],points=provenance))
    intervals=[b['seconds']-a['seconds'] for a,b in zip(rows,rows[1:])]
    median=statistics.median(intervals)
    interval_rows=[dict(left_id=a['id'],right_id=b['id'],full_player_seconds=[a['seconds']-start,b['seconds']-start],
        source_seconds=[a['seconds'],b['seconds']],duration=dt,relative_to_median=dt/median)
        for a,b,dt in zip(rows,rows[1:],intervals)]
    joins=[interval_rows[len(prefix)-1],interval_rows[len(prefix)+len(local)-1]]
    flags=[dict(x,reason='Longer than 1.25 times whole-excerpt median; listening flag, not detected musical error')
        for x in interval_rows if x['duration']>1.25*median or x['duration']<.65*median]
    audit=dict(duplicates=len(rows)!=len({r['seconds'] for r in rows}),
        click_windows_overlap=any(dt<.035 for dt in intervals),joins=joins,
        interval_min_median_max=[min(intervals),median,max(intervals)],flags=flags,
        trailing_audio_seconds=end-rows[-1]['seconds'],last_click_player_seconds=rows[-1]['seconds']-start,
        alteration_performed=False,
        options=['Keep current candidate and judge the flagged timing by listening.',
                 'Switch to original recording at the same time; if needed supply one or two main-pulse anchors for a later revision.'],
        unknown='Natural slowdown versus missing/wrong pulse cannot be resolved from timestamps alone. No extrapolation after last click.')
    write(out/'join-audit.json',audit)
    decode_audio(current['source_spec']['audio'],out/'decoded-reference.wav')
    y,sr=sf.read(str(out/'decoded-reference.wav'),dtype='float32');offset=current['source']['audio_mapping']['start_seconds']
    sample_start=round((start+offset)*sr);frames=round((end-start)*sr)
    clean,rate=sf.read(str(out/'A-recording.wav'));assert rate==sr and len(clean)==frames
    assert np.max(np.abs(clean-y[sample_start:sample_start+frames]))<=1/2**23
    renders={};audio=[]
    for name,doc in [('B-current-main.wav',current),('C-original-M2.wav',original)]:
        pcm,rate=sf.read(str(out/name));assert rate==sr
        renders[name]=audit_render(y,pcm,clean,sr,doc)
        assert renders[name]['render_rebuild_max_abs_error']<=1/2**23
        assert renders[name]['off_click_window_residual_peak']==0
        assert all(e['residual_peak']>.1 for e in renders[name]['events'])
    for name in ('A-recording.wav','B-current-main.wav','C-original-M2.wav'):
        pcm,rate=sf.read(str(out/name));info=sf.info(str(out/name))
        assert len(pcm)==frames and rate==sr and np.isfinite(pcm).all() and max(abs(pcm))<.98
        audio.append(dict(file=name,frames=len(pcm),sample_rate=rate,duration=len(pcm)/rate,
            channels=info.channels,subtype=info.subtype,peak=float(max(abs(pcm))),
            sha256=br.digest((out/name).read_bytes()),byte_identical_to_previous=True))
    mapping=dict(selection_source_seconds=[start,end],full_player_zero_source_seconds=start,
        full_player_zero_audio_seconds_nominal=start+offset,
        actual_first_audio_sample_seconds=sample_start/sr,sample_rounding_seconds=sample_start/sr-start-offset,
        old_local_player_zero_full_seconds=7,old_local_player_zero_source_seconds=start+7,
        old_local_equation='full_player = old_local_player + 7',
        equation='source_seconds = full_player_seconds + selection_start',
        junction_points=[provenance[i] for i in (len(prefix)-1,len(prefix),len(prefix)+len(local)-1,len(prefix)+len(local))])
    write(out/'time-mapping.json',mapping)
    assert br.History(out/'current-candidate.sqlite').read()==current
    br.require_fresh(current)
    after={str(p):br.digest(p.read_bytes()) for p in protected};assert before==after
    write(out/'verification.json',dict(status='awaiting_full_excerpt_listening',candidate_revision=current['revision'],
        candidate_status=current['status'],point_count=len(rows),segment_counts=[len(prefix),len(local),len(tail)],
        protected_files=len(before),protected_changed=[],all_copies_byte_identical=all((out/n).read_bytes()==s.read_bytes() for n,s in copies.items()),
        audio=audio,render_checks=renders,archive_roundtrip_equal=True,point_changes=0,
        audio_file_decoding_verified=True,browser_playback_verified=False,physical_device_verified=False,
        alignment='registered zero offset; not acoustically verified',real_accuracy=None,
        source_music_modified=False,T1_changed=False,tests_scope='Artifact checks only; no application code changed or regression suite rerun'))
    table=''.join('<tr class="%s"><td>%d</td><td>%.6f</td><td>%.6f</td><td>%s</td><td>%s<br>%s</td><td>%s</td></tr>'%(
        r['segment'],r['number'],r['full_player_seconds'],r['source_seconds'],
        '—' if r['previous_interval'] is None else '%.6f'%r['previous_interval'],
        html.escape(r['id']),html.escape(r['dense_id']+' / '+r['dense_origin']),r['listening_status']) for r in provenance)
    junction_table=''.join('<tr><td>%s</td><td>%.6f</td><td>%.6f</td><td>%.6f</td></tr>'%(
        label,r['full_player_seconds'],r['old_local_player_seconds'],r['source_seconds']) for label,r in zip(
            ['前段最后一点','接续第一点','接续最后一点','未听审后段第一点'],mapping['junction_points']))
    audio_html=''.join('<h2>%s</h2><audio id="%s" controls preload="metadata" src="%s"></audio>'%(label,ident,name)
        for label,ident,name in [('A 原录音','a','A-recording.wav'),('B 当前主拍 · 39点，候选状态','b','B-current-main.wav'),
                                ('C 未经局部修正的原主拍2 · 38点','c','C-original-M2.wav')])
    page='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>完整片段 · 当前主拍听审</title>
<style>body{font:17px system-ui;max-width:1120px;margin:30px auto;padding:0 16px;background:#f7f6f2;color:#222}audio{width:100%%}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}button{padding:9px;margin:4px}code{overflow-wrap:anywhere}summary{cursor:pointer}.prefix{background:#e8f3eb}.reconnection{background:#e7eefb}.tail,.warn{background:#fff0d8}.warn{padding:14px}.segments{display:flex;margin:18px 0}.segments span{padding:12px}#clock{position:sticky;top:0;background:#fff;padding:14px;border:1px solid #ccc;z-index:2}</style>
<h1>完整片段 · 当前主拍听审</h1><p><strong>这里全部是完整片段播放器，不是此前7–14秒局部播放器。</strong><br>原曲 %.12f–%.12f秒；完整试听0秒=原曲%.12f秒。旧局部播放器时间＋7秒=本页完整试听时间。</p>
<p>当前候选直接采用R-local-reconnection revision1，39点完全未改；录音和两路点击音频均保留原字节。记录你认为前段、局部接续段“大致合适”，不将整段或任一点精确标为确认；拍号/小节首拍未知。</p>
<div class="segments"><span class="prefix">前段21点<br>约吻合，未逐点确认</span><span class="reconnection">接续9点<br>大致可以，未逐点确认</span><span class="tail">后段9点<br>12.900521秒之后待听审</span></div>
%s
<p>同位置切换：<button onclick="swap('a')">A 只听原录音</button><button onclick="swap('b')">B 当前主拍</button><button onclick="swap('c')">C 旧主拍2</button></p>
<p>当前轨道跳转：<button onclick="seekAt(0)">从头</button><button onclick="seekAt(8)">8秒：第一处交接前</button><button onclick="seekAt(12.4)">12.4秒：后段交接前</button><button onclick="originalTail()">备选：只听原录音后段</button></p>
<p id="clock" aria-live="off">当前B：完整试听0秒 / 原曲%.6f秒</p>
<h2>精确交接位置</h2><table><tr><th>位置</th><th>本页完整试听秒</th><th>旧局部播放器秒</th><th>原曲秒</th></tr>%s</table>
<p>第一处交接间隔0.417188秒；第二处0.433333秒。全表无重复时间、35ms点击窗口不重叠。时间间隔看不出机械拼接造成的短促重复，但这不能证明音乐相位正确。</p>
<p class="warn">重点听审：13.333854→13.913542秒间隔0.579688秒；16.584635→17.151563秒间隔0.566927秒，均比全段中位0.438411秒长。最后点击17.151563秒后还有约0.658854秒录音。可能自然放慢，也可能仍有缺口，当前不补拍、不移动。备选是同位置切到A听原录音，必要时给1–2个锚点，下一轮再讨论接续。</p>
<details open><summary>全部39个主拍：来源、前后段归属与听审状态</summary><table><tr><th>#</th><th>完整试听秒</th><th>原曲秒</th><th>距前点秒</th><th>主拍ID／B来源</th><th>听审状态</th></tr>%s</table></details>
<p>来源中的midi_onset_candidate是起音支持的候选；inferred_gap是历史推测补点。主拍角色与这些来源分别记录；“大致合适”不改变算法的candidate/unknown状态。反馈另存user-feedback.json，不覆盖旧候选。完整逐点机器记录<a href="point-provenance.json">在这里</a>。</p>
<p>操作：先听B全段，再点“12.4秒”重点核对后段；有疑问时同位置切A。反馈请用<strong>本页完整试听秒</strong>，例如“13.9秒点击偏晚”，不要再减7。C用于对比原9秒附近的错位，后段仍来自相同旧候选。</p>
<p>全部音频22050Hz/单声道PCM24，392720帧约17.810431秒，同录音增益与880Hz点击音色，无分别归一化。音频起点取整到采样点，实际%.12f秒，比登记起点晚约%.3f微秒；无新的声学对齐或设备延迟校准。</p>
<p><a href="time-mapping.json">时间映射</a> · <a href="join-audit.json">交接/间隔核查</a> · <a href="verification.json">文件验证</a>。原录音、MIDI、既有候选/T1状态不改；不量化、不生成旋律、不确认全网格或首拍/拍号。此页为冻结试听，等待你评价12.9秒后的跟拍。</p>
<script>const tracks=[...document.querySelectorAll('audio')];let active='b';const origin=%s;
function updateClock(){const x=document.getElementById(active),t=x.currentTime;document.getElementById('clock').textContent='当前'+active.toUpperCase()+'：完整试听 '+t.toFixed(6)+' 秒 / 原曲 '+(t+origin).toFixed(6)+' 秒'+(t>12.900520834?' · 后段待听审':' · 尚未逐点精确确认');}
tracks.forEach(x=>{x.addEventListener('play',()=>{active=x.id;tracks.forEach(y=>{if(y!==x)y.pause()});updateClock()});x.addEventListener('timeupdate',()=>{if(active===x.id)updateClock()})});
function swap(id){const t=document.getElementById(active).currentTime;tracks.forEach(x=>x.pause());active=id;const x=document.getElementById(id);x.currentTime=t;x.play().catch(e=>document.getElementById('clock').textContent='播放未开始，请点音频原生播放按钮：'+e.message);updateClock()}
function seekAt(t){tracks.forEach(x=>x.pause());const x=document.getElementById(active);x.currentTime=t;x.play().catch(e=>document.getElementById('clock').textContent='播放未开始：'+e.message);updateClock()}
function originalTail(){active='a';seekAt(12.4)}
</script></html>'''%(start,end,start,audio_html,start,junction_table,table,sample_start/sr,(sample_start/sr-start-offset)*1e6,start)
    (out/'LISTEN.html').write_text(page,encoding='utf-8')
    print(json.dumps(dict(output=str(out),segments=[len(prefix),len(local),len(tail)],protected=len(before),
        joins=joins,flags=flags,first_audio_sample=sample_start/sr),ensure_ascii=False))


if __name__=='__main__':main()
