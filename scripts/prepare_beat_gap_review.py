"""Audit an existing click delivery, then publish separate conditional gap suggestions."""
import argparse
import copy
import html
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant import beat_review as br
from piano_assistant import beat_gap_suggestions as gap


REASONS = dict(two_sided_tempo_and_near_integer_phase='两侧速度走势支持近整拍续接；只作低可信建议',
    long_gap_keep_unknown='长停顿：保持未知', insufficient_two_sided_context='两侧局部证据不足',
    unstable_context='相邻间隔波动超过保守门槛', not_a_short_missing_pulse_gap='不属于可辨认的短缺拍间隙',
    extension_or_ambiguous_phase='可能延长或相位歧义', abrupt_or_unrepresentable_tempo_change='速度突变或无法表示',
    unselected_onset_conflicts_with_continuation='旧算法未选起音与续接位置冲突')


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original',required=True)
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    old=Path(args.original).resolve();out=Path(args.out).resolve()
    d=json.loads((old/'candidate.json').read_text(encoding='utf-8'))
    current=br.History(old/'review.sqlite').read()
    if d!=current:
        raise ValueError('Archive differs from listened static candidate; explicitly select the intended version first')
    br.require_fresh(d)
    protected=list(p for p in old.rglob('*') if p.is_file())
    protected.extend([Path(d['source_spec'][k]) for k in ('path','audio')])
    before={str(p):br.digest(p.read_bytes()) for p in protected}
    samples,sr=sf.read(str(old/'decoded-recording.wav'),dtype='float32')
    original_mix,rate=sf.read(str(old/'B-recording-candidate-clicks.wav'))
    original_audio,a_rate=sf.read(str(old/'A-recording.wav'))
    if sr!=rate or sr!=a_rate:raise ValueError('Sample rate mismatch')
    diagnostic=gap.audit_render(samples,original_mix,original_audio,sr,d)
    if diagnostic['render_rebuild_max_abs_error']>2/2**23:
        raise ValueError('Original rendered audio does not match candidate; resolve before proposing new beats')
    if not all(e['residual_peak']>.1 for e in diagnostic['events']):
        raise ValueError('At least one original click is absent/weak; inspect before filling')
    out.mkdir(parents=True,exist_ok=False)
    write(out/'protected-before.json',before)
    write(out/'render-audit.json',diagnostic)
    suggested=gap.suggest_gaps(d)
    added=[r for r in suggested['beats'] if gap.inferred(r)]
    assert [r for r in suggested['beats'] if not gap.inferred(r)]==d['beats']
    shutil.copyfile(old/'candidate.json',out/'original-candidate.json')
    shutil.copyfile(old/'review.sqlite',out/'original-review.sqlite')
    saved=br.History(out/'suggested-review.sqlite').append(suggested,0)
    write(out/'suggested-candidate.json',saved)
    write(out/'gap-assessments.json',saved['gap_suggestions'])
    start,end=d['selection_seconds']
    intervals=[]
    for a,b in zip(d['beats'],d['beats'][1:]):
        inside=[t for t in d['inference']['onset_seconds'] if a['seconds']+1e-8<t<b['seconds']-1e-8]
        intervals.append(dict(left_id=a['id'],right_id=b['id'],source_seconds=[a['seconds'],b['seconds']],
            player_seconds=[a['seconds']-start,b['seconds']-start],gap_seconds=b['seconds']-a['seconds'],
            unselected_onsets_inside=inside,click_events_inside=0,
            reason='No candidate timestamp inside this interval; renderer iterates only listed points'))
    write(out/'original-interval-audit.json',intervals)
    # Identical source PCM, original-click timbre/level, sample rate, crop and output subtype.
    # A stays byte-for-byte identical to the previously heard file.
    shutil.copyfile(old/'B-recording-candidate-clicks.wav',out/'A-original-clicks.wav')
    rendered=br.render_clicks(samples,sr,saved,d['source']['audio_mapping']['start_seconds'])
    sf.write(str(out/'B-suggested-clicks.wav'),rendered,sr,subtype='PCM_24')
    reloaded,_=sf.read(str(out/'B-suggested-clicks.wav'))
    mask=np.zeros(len(reloaded),dtype=bool)
    for row in added:
        i=round((row['seconds']-start)*sr)
        mask[i:i+int(.035*sr)]=True
    unchanged_error=float(np.max(np.abs((reloaded-original_mix)[~mask])))
    assert unchanged_error<=2/2**23, 'A/B gain or original click changed outside added windows'
    assert np.isfinite(reloaded).all() and np.max(np.abs(reloaded))<.98
    after={str(p):br.digest(p.read_bytes()) for p in protected}
    assert before==after,'Protected source/original delivery changed'
    br.require_fresh(saved)
    verified=dict(status='awaiting_user_listening', original_points_preserved=len(d['beats']), added_points=len(added),
        added_seconds=[r['seconds'] for r in added], added_player_seconds=[r['seconds']-start for r in added],
        protected_files=len(before), protected_changed=[], sources_before=before,sources_after=after,
        original_audio_copy_identical=(out/'A-original-clicks.wav').read_bytes()==(old/'B-recording-candidate-clicks.wav').read_bytes(),
        sample_rate=sr,frames=len(rendered),duration_seconds=len(rendered)/sr,
        outside_added_windows_max_abs_difference=unchanged_error,
        audio_peak_A=float(np.max(np.abs(original_mix))),audio_peak_B=float(np.max(np.abs(reloaded))),
        normalization='No independent gain adjustment; verified identical PCM outside added-click windows',
        clicks=dict(frequency_hz=880,gain=.18,duration_seconds=.035,decay_per_second=90),
        real_reference=None,real_accuracy=None,source_music_modified=False,auto_confirmation=False,
        meter_inference=False,downbeat_inference=False,downloads=False,model_calls=False,
        limitations=['Recording mapping still declared offset only, not acoustically verified.',
                     'No test of actual browser/device playback or human audibility.',
                     'Timing-only continuation cannot distinguish all rests from holds.'])
    write(out/'verification.json',verified)
    rows=[]
    for e in saved['gap_suggestions']['assessments']:
        if e['gap_seconds']<.36:continue
        added_text=', '.join('%.6f（播放器 %.6f）'%(t,t-start) for t in e['proposed_seconds']) or '不补，保持未知'
        period='%.4f → %.4f秒'%(e['left_period_seconds'],e['right_period_seconds']) if 'left_period_seconds' in e else '证据不足'
        phase='%.3f'%e['predicted_cycles'] if 'predicted_cycles' in e else '—'
        rows.append('<tr><td>%.6f–%.6f<br>播放器 %.6f–%.6f</td><td>%s</td><td>%s<br>预测跨度 %s 个脉冲</td><td>%s</td></tr>'%(
            *e['anchor_seconds'],e['anchor_seconds'][0]-start,e['anchor_seconds'][1]-start,added_text,period,phase,
            html.escape(REASONS.get(e['reason'],e['reason']))))
    points=''.join('<line x1="%.3f" x2="%.3f" y1="15" y2="90" stroke="%s" stroke-width="%s"/>'%(
        (r['seconds']-start)/(end-start)*1000,(r['seconds']-start)/(end-start)*1000,
        '#8a3db5' if gap.inferred(r) else '#3265b3',3 if gap.inferred(r) else 1) for r in saved['beats'])
    content='''<!doctype html><html lang="zh"><meta charset="utf-8"><title>休止处补点建议听审</title>
<style>body{font:17px system-ui;max-width:1100px;margin:32px auto;background:#f7f6f2;color:#222}audio,svg{width:100%%}td,th{padding:10px;border-bottom:1px solid #ccc;text-align:left}code{overflow-wrap:anywhere}.new{color:#8a3db5}</style>
<h1>原始点击 / 休止处补点建议</h1><p>原曲 %.6f–%.6f 秒。播放器0秒=原曲 %.6f秒。原始 %d 点保留，另提 %d 个低可信补点；全部未经确认，不推断首拍或拍号。</p>
<p>先核对原因：原70个点击全部存在于文件，重建最大差异 %.3g。空隙在候选表中已存在，不是本次检查发现的渲染漏点；未实测声卡或浏览器掉音。</p>
<h2>A 原录音＋原始点击</h2><audio id="a" controls preload="metadata" src="A-original-clicks.wav"></audio>
<h2>B 原录音＋补点建议</h2><audio id="b" controls preload="metadata" src="B-suggested-clicks.wav"></audio>
<p>两路同源录音、裁剪、采样率、点击音色/音量和输出格式。A是旧试听文件的逐字节副本；B只在新增点的35ms窗口内不同。</p>
<p>同位置切换：<button onclick="swap('a','b')">A → B</button> <button onclick="swap('b','a')">B → A</button></p>
<svg viewBox="0 0 1000 100" role="img" aria-label="蓝色原始点、紫色补点">%s</svg><p>蓝线：原始候选；<span class="new">紫线：推测补点</span>。同一种点击声方便对比，颜色区别不表示更高可信度。</p>
<table><tr><th>空隙：原曲 / 播放器秒</th><th>具体补点</th><th>两侧周期趋势</th><th>依据与不确定性</th></tr>%s</table>
<p>依据是两侧原始候选的局部间隔，均未逐点人工确认。假设脉冲继续才成立；休止、延长或恰好整拍的停顿并非总能区分。0.8秒大空隙、冲突起音和不稳定间隙保留未知，不均匀填满。</p>
<p>编辑补点（紫色）：<br><code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code></p>
<p>选中可见依据；可拖动、精确输入秒数、删除、撤销或关闭取消。此页是冻结试听快照；编辑后请在Tk内点“录音＋当前拍点”听变化。原版档案也另存为original-review.sqlite；旧目录不变。</p>
<p>没有人工真值，不报告真实准确率；没有移动钢琴音符、修改原录音/MIDI、确认拍点或开始编配。请评价新增点是否合适，也可要求保留原始版本。</p>
<script>function swap(from,to){const x=document.getElementById(from),y=document.getElementById(to);const t=x.currentTime;x.pause();y.currentTime=t;y.play();}document.querySelectorAll('audio').forEach(x=>x.addEventListener('play',()=>document.querySelectorAll('audio').forEach(y=>{if(y!==x)y.pause()})));</script></html>'''%(
        start,end,start,len(d['beats']),len(added),diagnostic['render_rebuild_max_abs_error'],points,''.join(rows),
        html.escape(str(out/'suggested-review.sqlite')))
    (out/'LISTEN.html').write_text(content,encoding='utf-8')
    print(json.dumps(dict(output=str(out),added=verified['added_seconds'],protected_files=len(before),changed=0),ensure_ascii=False))


if __name__=='__main__':main()
