"""Freeze existing authorized development works, then run local controlled tests.

No holdout is invented. The four existing works have already been exposed in
earlier development; adjacent clips and synthetic variants are not new works.
"""
import argparse
import html
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.climax_midi import canonical,digest,atomic_create
from piano_assistant.arrangement_evaluation import validate_manifest,evaluate_case,blind_order

MODULES=['piano_assistant/'+x+'.py' for x in ('arrangement_analysis','arrangement_planner','arrangement_generation','arrangement_evaluation',
    'climax','climax_midi','climax_render','voice_candidates','harmonic_windows','functional_harmony','expression_evidence')]+['scripts/evaluate_arrangement.py']


def asset(path):
    path=Path(path)
    return dict(path=path.as_posix(),sha256=digest((ROOT/path).read_bytes()))


def freeze(path):
    cases=[]
    for index,name in enumerate(('unnamed','C269','D404','D770')):
        folder=Path('work/cross-work-value-F3-B/transcription')/name
        piece=json.loads((ROOT/folder/'piece.json').read_text('utf8'))
        case=dict(id='work-'+str(index+1),work_id=name,split='development',used_for_tuning=True,
            permission='user authorized private local evaluation; not redistribution',
            permission_evidence='docs/iterations/v0.6-cross-work-value-F3-B.md: four independent works confirmed',
            midi=asset(folder/'transcription.mid'),piece=asset(folder/'piece.json'),recording=asset(folder/'decoded.wav'),
            selection=[piece['duration_seconds']/3,2*piece['duration_seconds']/3],
            selection_status='fixed middle third for engineering coverage; not a confirmed climax',
            affect_labels_status='unknown; no density/mode-derived emotional truth')
        if name=='unnamed':
            baseline=Path('work/climax-countermelody-V1/audition-balanced/piano-violin.climax.json')
            doc=json.loads((ROOT/baseline).read_text('utf8'))
            case.update(baseline_document=asset(baseline),selection=[doc['selection']['start'],doc['selection']['end']],
                        selection_status='prior user-selected region from immutable baseline, not a generator special case')
            case['affect']=dict(schema='arrangement-affect-1',source_midi_sha256=case['midi']['sha256'],regions=[
                dict(start=case['selection'][0],end=case['selection'][1],authority='user_reported',confidence=None,
                    valence=['restrained_sadness'],activation=['high'],tension=['peak'],style=['epic'],
                    basis='用户：当前测试曲目在高潮处具有史诗感、克制的悲伤，但情绪达到顶点；新版有呼吸感却过于明亮。仅本曲本段诊断。')])
            case['affect_labels_status']='user diagnosis for this region only; not objective emotion ground truth'
        cases.append(case)
    manifest=dict(schema='arrangement-evaluation-1',version='AE1.1',cases=cases,
        implementation={p:digest((ROOT/p).read_bytes()) for p in MODULES},
        algorithm_seed=0,blind_seed=20261102,
        holdout_count=0,missing=['independent unseen authorized recordings','reviewed bright/joyful example',
            'reviewed tense/driving example','reviewed calm/lyrical example','confirmed phrase/melody/harmonic references'],
        exposure_policy='Any work whose result informs tuning is development. Group all adjacent clips/transpositions/tempo variants by parent_work_id. Record a new manifest version, never relabel an exposed work as unseen.',
        render_policy='same original recording; GM40 bank0; velocity60 and CC11=70 for both composition arms; fixed +23dB calibration/-7dB user gain; -20 integrated LUFS with common safety; dry FluidSynth',
        inclusion_policy='previously authorized local user works only; no MAESTRO/EMOPIA redistribution or heldout claims',
        interpretation='engineering and listening protocol only; no cross-song quality claim before independent human evaluation')
    atomic_create(path,canonical(manifest))
    return manifest


def listening_page(folder,manifest,mapping):
    chunks=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>编配盲听 AE1</title>',
        '<style>body{font:17px sans-serif;max-width:900px;margin:32px auto;padding:16px;line-height:1.7}section{border-top:1px solid #aaa;padding:20px 0}audio{width:100%}label{display:block;margin:10px 0}select{font:inherit}button{font:inherit;padding:10px}</style>',
        '<h1>编配盲听 AE1（开发集）</h1><p>三个匿名版本含原钢琴。顺序已随机；不保证新增声部更好，也不强迫选新版。全为已见开发曲目，不是泛化验证。先比较匿名版本，再听独奏/表达实验。</p>',
        '<p>按情绪、互补旋律、张力释放、演奏自然度、音乐价值分别判断。来源情绪未知时可选无法判断。</p><form id="ratings">']
    for case in manifest['cases']:
        ident=case['id']
        if ident not in mapping:continue
        chunks.append('<section><h2>'+html.escape(ident)+'</h2>')
        for index,name in enumerate(mapping[ident],1):
            target=folder/'blind'/ident/(str(index)+'.wav');target.parent.mkdir(parents=True,exist_ok=True)
            atomic_create(target,(folder/ident/(name+'.wav')).read_bytes())
            chunks.append(f'<p>版本 {index}</p><audio controls preload="none" src="blind/{ident}/{index}.wav"></audio>')
        for key,label in [('emotion','符合原曲情绪'),('melody','对旋律与钢琴互补'),('tension','张力、顶点和释放'),('expression','演奏表达自然'),('value','整体音乐价值')]:
            options=['无法判断','版本1更合适','版本2更合适','版本3更合适','没有改善','不加声部更好']
            chunks.append(f'<label>{label} <select name="{ident}-{key}">'+''.join('<option>'+x+'</option>' for x in options)+'</select></label>')
        chunks.append(f'<label>具体时间与原因 <textarea name="{ident}-comment" rows="3" style="width:100%"></textarea></label>')
        chunks.append(f'<details><summary>盲听后查看：新增声部独奏、固定音符仅改表达</summary><p>独奏保留合奏内电平；若静音，代表本次留白/未生成。</p><audio controls src="{ident}/new-solo.wav"></audio><p>固定音高/起止，仅改力度与CC11；单独对照，不用于上面的作曲盲选。</p><audio controls src="{ident}/expression-only.wav"></audio></details></section>')
    chunks.append('</form><button onclick="save()">下载评价 JSON（仅本地）</button><script>function save(){const data={protocol:"AE1",ratings:Object.fromEntries(new FormData(document.getElementById("ratings")))};const u=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=u;a.download="AE1-ratings.json";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}</script></html>')
    atomic_create(folder/'LISTEN.html',''.join(chunks).encode('utf8'))


def run(manifest_path,output,split='development'):
    manifest=json.loads(Path(manifest_path).read_text('utf8'));validate_manifest(manifest,ROOT)
    output=Path(output)
    output.mkdir(parents=True,exist_ok=False)
    atomic_create(output/'protocol.json',canonical(manifest))
    results=[]
    for case in manifest['cases']:
        if case['split']!=split:continue
        print(case['id'],flush=True)
        try:
            results.append(evaluate_case(case,ROOT,output/case['id'],progress=lambda message:None))
        except Exception as error:
            failure=dict(case_id=case['id'],status='failed',error=type(error).__name__+': '+str(error),music_verdict='not evaluated')
            atomic_create(output/(case['id']+'-failure.json'),canonical(failure));results.append(failure)
    order=blind_order([r['case_id'] for r in results if r['status']!='failed'],manifest['blind_seed'])
    atomic_create(output/'sealed-mapping.json',canonical(order))
    listening_page(output,manifest,order)
    report=dict(protocol_sha256=digest(canonical(manifest)),split=split,results=results,
                music_verdict='not evaluated; no improvements or regressions established',holdout_count=0,
                missing=manifest['missing'])
    atomic_create(output/'summary.json',canonical(report))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--freeze');parser.add_argument('--manifest');parser.add_argument('--out')
    parser.add_argument('--split',choices=['development','holdout'],default='development')
    args=parser.parse_args()
    if args.freeze:freeze(Path(args.freeze))
    else:
        result=run(args.manifest,args.out,args.split)
        print(json.dumps(dict(cases=len(result['results']),verdict=result['music_verdict']),ensure_ascii=True))
