"""Freeze BR2.3 R and the explicit subsequent user review; offline only."""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant import beat_review as br, rhythm_reference as rr, symbolic_source as src
from piano_assistant.climax_midi import canonical,digest


def write(path,value):
    with path.open('x',encoding='utf-8') as f:
        f.write(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True)
    args=p.parse_args();out=Path(args.out).resolve()
    old=ROOT/'work/tail-main-review-20261104-02'
    request_path=ROOT/'work/T2-exploration-unnamed-phrase-20261103-01/request/context.json'
    previous=json.loads((old/'protected-before.json').read_text(encoding='utf-8'))
    assert all(digest(Path(k).read_bytes())==v for k,v in previous.items())
    protected=set(map(Path,previous))|{f for f in old.rglob('*') if f.is_file()}|{request_path,
        ROOT/'docs/TAIL_MAIN_REVIEW.md',ROOT/'docs/handoffs/2026-11-04-tail-main-BR2-3.md'}
    hashes={str(f):digest(f.read_bytes()) for f in sorted(protected)}
    out.mkdir(parents=True,exist_ok=False);write(out/'protected-before.json',hashes)
    d=br.History(old/'R-tail-candidate.sqlite').read()
    assert d==json.loads((old/'R-tail-candidate.json').read_text(encoding='utf-8'))
    assert d['revision']==1 and d['status']=='candidate' and len(d['beats'])==40
    br.require_fresh(d);start,end=d['selection_seconds'];rows=d['beats']
    with src.capture(d['source']['kind'],d['source']['path']) as snap:
        events_before=canonical(snap['info']['events']);raw_before=snap['raw']
        note_count=len(snap['notes']);event_count=len(snap['info']['events'])
    feedback=dict(status=rr.STATUS,date='2026-11-04',precise_point_confirmation=False,
        whole_grid_confirmed=False,selection_source_seconds=[start,end],
        selection_full_player_seconds=[0,end-start],reviewed_version='BR2.3 R revision 1',
        quote='主拍候选 2 前约 9 秒符合我心里的拍子；9 秒附近接续后，我认为后面的节拍有所改善、大致可以。尾段修正候选 R 我听后认为大致合适。',
        pulse_continuity=dict(quote='这首曲子在休止或延音时内在拍子仍继续',scope='this_piece_only',
                              exact_missing_positions_known=False),
        subdivision_feedback='此前 B 的较密点击可作为可能细分参考；主拍更慢，比例不能假定整段固定。',
        segments=[])
    for ident,part,description in [
        ('prefix_approximately_matches',rows[:21],'主拍2前约9秒符合，非逐点精确确认'),
        ('first_reconnection_broadly_suitable',rows[21:30],'9秒附近接续后有所改善、大致可以'),
        ('tail_R_broadly_suitable',rows[30:],'尾段R大致合适，保留边界与末点的算法不确定性')]:
        feedback['segments'].append(dict(id=ident,point_ids=[r['id'] for r in part],
            source_point_range=[part[0]['seconds'],part[-1]['seconds']],
            full_player_point_range=[part[0]['seconds']-start,part[-1]['seconds']-start],
            description=description,status=rr.STATUS,precise_point_confirmation=False))
    lineage=[ROOT/'work/main-pulse-review-20261104-01/M2-main.json',
        ROOT/'work/main-reconnection-review-20261104-01/R-local-reconnection.json',old/'R-tail-candidate.json']
    source_rows=[{r['id']:r for r in json.loads(path.read_text(encoding='utf-8'))['beats']} for path in lineage]
    dense=d['pulse_layers']['dense_document']
    assert dense==json.loads((ROOT/'work/main-pulse-review-20261104-01/B-dense.json').read_text(encoding='utf-8'))
    dense_rows={r['id']:r for r in dense['beats']}
    point_sources=[]
    for i,row in enumerate(rows):
        first=next(path for path,mapping in zip(lineage,source_rows) if mapping.get(row['id'])==row)
        dense_id=row['main_basis']['dense_id']
        point_sources.append(dict(id=row['id'],source_seconds=row['seconds'],player_seconds=row['seconds']-start,
            previous_interval=None if i==0 else row['seconds']-rows[i-1]['seconds'],
            next_interval=None if i+1==len(rows) else rows[i+1]['seconds']-row['seconds'],
            point_sha256=digest(canonical(row)),first_matching_candidate_file=str(first),
            origin=row['origin'],basis=row['main_basis'],dense_id=dense_id,
            dense_origin=dense_rows[dense_id]['origin'],
            segment=next(s['id'] for s in feedback['segments'] if row['id'] in s['point_ids']),
            listening_status=rr.STATUS,precise_point_confirmation=False))
    provenance=dict(candidate_archive=dict(path=str(old/'R-tail-candidate.sqlite'),
        sha256=digest((old/'R-tail-candidate.sqlite').read_bytes()),revision=1),
        candidate_json=dict(path=str(old/'R-tail-candidate.json'),sha256=digest((old/'R-tail-candidate.json').read_bytes())),
        audition=dict(path=str(old/'R-tail-candidate.wav'),sha256=digest((old/'R-tail-candidate.wav').read_bytes()),
                      page=str(old/'LISTEN.html'),full_player_zero_source_seconds=start),
        lineage=[dict(path=str(f),sha256=digest(f.read_bytes())) for f in lineage],
        point_sources=point_sources,
        older_feedback='Retained in candidate snapshot as history; latest feedback is this reference.feedback',
        project_scope='Bound to named standalone MIDI/audio. Other-process editor drafts are unknown.')
    reference=rr.make_reference(d,feedback,provenance)
    write(out/'reference.json',reference);write(out/'user-feedback.json',feedback)
    write(out/'point-provenance.json',point_sources)
    for source,name in [(old/'R-tail-candidate.sqlite','candidate.sqlite'),
                        (old/'R-tail-candidate.json','candidate.json'),
                        (old/'R-tail-candidate.wav','reviewed-R.wav'),(request_path,'t1-context-original.json')]:
        shutil.copyfile(source,out/name);assert source.read_bytes()==(out/name).read_bytes()
    assert br.History(out/'candidate.sqlite').read()==d
    reread=json.loads((out/'reference.json').read_text(encoding='utf-8'));rr.validate_reference(reread)
    request=json.loads(request_path.read_text(encoding='utf-8'))
    bundle=rr.export_bundle(request,out/'model-context.json',reread,include_subdivisions=True)
    assert rr.validate_bundle(json.loads((out/'model-context.json').read_text(encoding='utf-8')),reread)==request
    main_only=rr.export_bundle(request,out/'model-context-main-only.json',reread)
    assert main_only['optional_context']['rhythm_reference']['subdivisions'] is None
    assert rr.validate_bundle(rr.make_bundle(request))==request
    audit=reference['audit'];write(out/'coverage-audit.json',audit)
    with src.capture(d['source']['kind'],d['source']['path']) as snap:
        assert events_before==canonical(snap['info']['events']) and raw_before==snap['raw']
    assert hashes=={str(f):digest(f.read_bytes()) for f in sorted(protected)}
    br.require_fresh(d)
    verification=dict(status='reference_saved_not_precisely_confirmed',protected_files=len(hashes),protected_changed=[],
        candidate_revision=1,candidate_count=len(rows),dense_count=len(dense_rows),candidate_byte_copies=True,
        source_midi_events=event_count,source_midi_notes=note_count,source_midi_bytes_and_events_unchanged=True,
        source_audio_unchanged=True,reference_save_reload=True,archive_save_reload=True,
        bundle_save_reload_and_t1_validation=True,base_t1_context_unchanged=True,without_grid_compatible=True,
        full_player_zero_source_seconds=start,selection_end_source_seconds=end,
        real_accuracy=None,browser_device_retested=False,model_called=False,generation_authorized=False)
    write(out/'verification.json',verification)
    lines=['# 当前片段听审参考：大致合适，非逐拍确认','',
        '已冻结BR2.3 R 40点及B76个可能细分；原文件不变。原曲 %.12f–%.12f秒，完整试听0=原曲起点；旧局部播放器秒+7=完整试听秒。'%(start,end),
        '','主拍2前约9秒符合；首次接续大致可以；尾段R大致合适。全部为片段级近似反馈，不是每点精确位置/拍号/小节首拍确认。',
        '','reference.json含原候选快照、来源哈希、逐点来源及本次反馈；candidate.sqlite/json是R字节副本，reviewed-R.wav也是已听版本字节副本。model-context.json含原T1请求及可选主拍/B层；main-only版不含细分。',
        '','T1请求的旧编配角色/情绪是历史配置，本次不重新授权生成。封装不是原T1 import直接输入；未来使用前调用rhythm_reference.validate_bundle，取回原t1_context，再走原T1提案/原轨校验。不得跳过过期检查。',
        '','## 逐点来源与间隔','',
        '|ID|完整试听秒|原曲秒|前间隔秒|来源阶段|B点|历史算法状态|听审范围|',
        '|---|---:|---:|---:|---|---|---|---|']
    for r in point_sources:
        previous='—' if r['previous_interval'] is None else '%.6f'%r['previous_interval']
        lines.append('|%s|%.6f|%.6f|%s|%s|%s|%s|%s|'%(r['id'],r['player_seconds'],r['source_seconds'],previous,
            Path(r['first_matching_candidate_file']).parent.name,r['dense_id'],r['basis']['status'],r['segment']))
    lines+=['','## 保留疑点','',
        '档案与音频覆盖完整选区，不等于起止之间每个内在拍子都被标出。无重复点/35ms点击重叠；间隔中位%.6f秒。以下保留算法断点及数值提示，不解释成应停拍：'%audit['interval_median_seconds']]
    lines+=['- %.6f–%.6f秒：%s。'%(*u['player_seconds'],u['reason']) for u in audit['uncertain_intervals']]
    lines+=['','末段16.823958→17.151563为0.327604秒；末点后0.658854秒、首点前0.239062秒未外推。原曲脉搏持续的用户反馈不确定这些未标位置。拍号/首拍/谱面时值未知，细分比例未知，旧算法pause字样仅为历史假设。',
        '','原MIDI%d音/%d事件逐项不变；%d保护文件hash不变。保存回读、时间换算及原T1校验通过。单元测试见tests.xml和项目报告。没有本轮音频重渲染或浏览器/物理播放复测；声学对齐仍只是登记offset0。'%(note_count,event_count,len(hashes)),
        '','下一步等待用户决定是否进行编配实验；不得自动生成、量化、推断拍号或补齐末段。']
    (out/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(verification,ensure_ascii=False))


if __name__=='__main__':main()
