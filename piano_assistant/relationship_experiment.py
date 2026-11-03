"""Isolated RP1 CLI: immutable baseline + pre-note plan -> labeled audition.

python -m piano_assistant.relationship_experiment --baseline OLD.json --plan PLAN.json --out NEW_DIR
"""
import argparse
import copy
import json
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .climax import checkpoint, validate_document
from .climax_midi import atomic_create, canonical, digest
from .climax_render import render_comparison, loudness, publish_directory
from .arrangement_evaluation import controlled, verify_midi
from .relationship_phrase import RelationshipPhraseGenerator, validate_plan, VERSION, PARAMETERS


def run(baseline_path, plan_path, output, *, render=True, cancel=None, progress=None):
    output=Path(output)
    if output.exists():raise FileExistsError(output)
    baseline_bytes=Path(baseline_path).read_bytes();plan_bytes=Path(plan_path).read_bytes()
    baseline=json.loads(baseline_bytes);validate_document(baseline)
    plan=json.loads(plan_bytes);source=baseline['source'];validate_plan(plan,source)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.rp1-',dir=output.parent) as tmp:
        folder=Path(tmp)
        # These are persisted BEFORE any target melody exists.
        atomic_create(folder/'input-source.json',canonical(source))
        atomic_create(folder/'relationship-plan.json',plan_bytes)
        atomic_create(folder/'baseline-original.climax.json',baseline_bytes)
        alternate=copy.deepcopy(plan)
        changed=next((p for p in alternate['phrases'] if p['relation']!='silence'),None)
        if changed is None:raise ValueError('Need one audible relationship for the ablation')
        changed['relation']='answer' if changed['relation']=='extend' else 'extend'
        atomic_create(folder/'alternate-relationship-plan.json',canonical(alternate))
        generator=RelationshipPhraseGenerator()
        new=generator.generate(source,plan,baseline=baseline,cancel=cancel,progress=progress)
        alt=generator.generate(source,alternate,baseline=baseline,cancel=cancel,progress=progress)
        old=controlled(baseline,plan['selection'])
        docs={'B-old':old,'C-RP1':new,'E-relation-change':alt}
        roundtrip={}
        for name,doc in docs.items():
            atomic_create(folder/(name+'.climax.json'),canonical(doc))
            roundtrip[name]=verify_midi(doc,folder/(name+'.mid'))
        atomic_create(folder/'source-mapping.json',canonical(new['composition_trace']['source_mapping']))
        atomic_create(folder/'composition-trace.json',canonical(new['composition_trace']))
        score=lambda d:[(n['pitch'],n['start'],n['end']) for n in d['tracks'][0]['notes']]
        report=dict(generator=VERSION,baseline_generator=baseline['generator'],parameters=PARAMETERS,
            input_baseline_sha256=digest(baseline_bytes),plan_sha256=digest(plan_bytes),
            source_midi_sha256=source['midi_sha256'],roundtrip=roundtrip,
            status=new['composition_trace']['status'],review=plan['analysis']['review'],
            relation_ablation=dict(changed_field='first non-silent phrase.relation only',
                actual_score_changed=score(new)!=score(alt),original=score(new),alternate=score(alt),
                original_status=new['composition_trace']['status'],alternate_status=alt['composition_trace']['status']),
            source_unchanged=new['source']==source and alt['source']==source,
            music_verdict='not listened; not validated',rendered=False,
            implementation_sha256={p.name:digest(p.read_bytes()) for p in [Path(__file__),Path(__file__).with_name('relationship_phrase.py')]})
        if render:
            recording=source.get('recording')
            if not recording:raise ValueError('Original recording unavailable; refusing an unlabeled synthetic piano substitute')
            audio_path=Path(recording['path'])
            if digest(audio_path.read_bytes())!=recording['sha256']:raise ValueError('Original audio changed')
            renders={}
            for name,doc in docs.items():
                checkpoint(cancel,progress,'渲染 '+name+' / '+doc['generator'])
                renders[name]=render_comparison(doc,folder/(name+'-render'),base_audio=str(audio_path),
                    audio_offset=recording.get('offset',0.),fixed_calibration_db=23.,cancel=cancel,progress=progress)
            for key in ('synth_sha256','soundfont_sha256','frames','source_midi_sha256'):
                if len({r['report'][key] for r in renders.values()})!=1:raise ValueError('Unmatched render conditions')
            paths={'A-piano':renders['B-old']['before'],**{k:v['after'] for k,v in renders.items()}}
            levels={k:loudness(v,cancel) for k,v in paths.items()}
            target=min([-20.]+[v['input_i'] for v in levels.values()])
            safety=min([0.]+[-2-v['input_tp']-target+v['input_i'] for v in levels.values()])
            gains={}
            for name,path in paths.items():
                checkpoint(cancel)
                pcm,rate=sf.read(path,always_2d=True)
                gains[name]=target+safety-levels[name]['input_i']
                sf.write(folder/(name+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            for name,solo_name in [('C-RP1','D-RP1-solo'),('E-relation-change','F-relation-solo')]:
                stem=folder/(name+'-render')/'stems'/(docs[name]['tracks'][0]['id']+'.wav')
                pcm,rate=sf.read(stem,always_2d=True)
                sf.write(folder/(solo_name+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            peaks={}
            for path in folder.glob('*.wav'):
                pcm,rate=sf.read(path,always_2d=True)
                if rate!=44100 or not np.isfinite(pcm).all() or np.max(np.abs(pcm))>=1:raise ValueError('Invalid/clipped render')
                peaks[path.name]=float(np.max(np.abs(pcm)))
            report.update(rendered=True,audio=dict(method='integrated LUFS, not RMS; solo exact in-mix level',
                levels={k:loudness(folder/(k+'.wav'),cancel) for k in paths},peaks=peaks,
                soundfont_sha256=renders['C-RP1']['report']['soundfont_sha256'],
                synth_sha256=renders['C-RP1']['report']['synth_sha256'],
                fixed_expression='GM40; velocity60; CC11=70; dry; +23dB calibration, -7dB track gain'))
            import html
            labels=[('A-piano','A 原钢琴'),('B-old','B 旧基线：'+baseline['generator']+'（统一音源/表达重渲染）'),
                    ('C-RP1','C 新合奏：'+VERSION),('D-RP1-solo','D RP1独奏（合奏内电平）'),
                    ('E-relation-change','E 只改关系计划的合奏'),('F-relation-solo','F 关系对照独奏')]
            page='<meta charset="utf-8"><title>RP1 隔离验证</title><h1>RP1 开发试听，不是已验证的改善</h1>'
            page+='<p>所有按钮均指向本次文件，不调用默认生成器。允许评价：无改善 / 不加声部更好。分析状态：'+html.escape(plan['analysis']['review']['status'])+'</p>'
            for name,label in labels:page+='<h2>'+html.escape(label)+'</h2><audio controls preload="none" src="'+name+'.wav"></audio>'
            atomic_create(folder/'LISTEN.html',page.encode('utf8'))
        atomic_create(folder/'verification.json',canonical(report))
        if Path(baseline_path).read_bytes()!=baseline_bytes or Path(plan_path).read_bytes()!=plan_bytes:
            raise ValueError('Inputs changed during experiment')
        checkpoint(cancel)
        publish_directory(folder,output,cancel)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='RP1 isolated whole-phrase experiment; default generator unchanged')
    parser.add_argument('--baseline',required=True);parser.add_argument('--plan',required=True)
    parser.add_argument('--out',required=True);parser.add_argument('--no-render',action='store_true')
    args=parser.parse_args()
    result=run(args.baseline,args.plan,args.out,render=not args.no_render,progress=print)
    print(json.dumps(dict(status=result['status'],plan_effect=result['relation_ablation']['actual_score_changed'],rendered=result['rendered'])))
