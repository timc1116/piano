"""Isolated finite TM1 audition; never changes the default generator."""
import argparse
import copy
import html
import json
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .climax import checkpoint, validate_document
from .climax_midi import atomic_create, canonical, digest
from .climax_render import render_comparison, loudness, publish_directory
from .arrangement_evaluation import controlled, verify_midi
from .relationship_phrase import RelationshipPhraseGenerator, validate_plan
from .thematic_melody import generate, VERSION, PARAMETERS


def review_analysis(source, plan, review):
    """Source-bound, explicitly provisional analyst annotation; no target notes."""
    validate_plan(plan, source)
    if review['source_midi_sha256'] != source['midi_sha256']:
        raise ValueError('Review belongs to another source')
    notes={n['id']:n for n in source['piece']['notes']}
    result=copy.deepcopy(plan)
    spans=[]
    for region in review['regions']:
        start=notes[region['from_note']]['start'];end=notes[region['until_note']]['start']
        pcs=set(region['pitch_classes'])
        evidence={notes[k]['pitch']%12 for k in region['evidence_note_ids']}
        if end<=start or not pcs or not pcs<=evidence:
            raise ValueError('Unsupported review region')
        if any(start < b and end > a for a,b,_ in spans):raise ValueError('Overlapping review')
        spans.append((start,end,region))
    harmony=[]
    for cell in plan['analysis']['harmony']:
        cuts=sorted({cell['start'],cell['end']}|{x for a,b,_ in spans for x in (a,b) if cell['start']<x<cell['end']})
        for a,b in zip(cuts,cuts[1:]):
            new=copy.deepcopy(cell);new.update(start=a,end=b)
            for lo,hi,region in spans:
                if lo<=a and b<=hi:
                    new.update(pitch_classes=region['pitch_classes'],symbol=region['symbol'],
                               review_status=review['status'],evidence_note_ids=region['evidence_note_ids'])
            harmony.append(new)
    result['analysis']['harmony']=harmony
    result['analysis']['review']=dict(status=review['status'],basis=review['basis'])
    result['analysis_sha256']=digest(canonical(result['analysis']))
    validate_plan(result,source)
    return result


def run(baseline_path, plan_path, review_path, output, *, render=True, cancel=None, progress=None):
    output=Path(output)
    if output.exists():raise FileExistsError(output)
    inputs={name:Path(path).read_bytes() for name,path in [('baseline',baseline_path),('plan',plan_path),('review',review_path)]}
    baseline=json.loads(inputs['baseline']);validate_document(baseline)
    source=baseline['source'];plan=review_analysis(source,json.loads(inputs['plan']),json.loads(inputs['review']))
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.tm1-',dir=output.parent) as tmp:
        folder=Path(tmp)
        for name,data in inputs.items():atomic_create(folder/(name+'-original.json'),data)
        atomic_create(folder/'input-source.json',canonical(source))
        atomic_create(folder/'pregeneration-plan.json',canonical(plan))
        docs={'B-old-RP1.1':controlled(baseline,plan['selection'])}
        for concept in PARAMETERS['concepts']:
            checkpoint(cancel,progress,'生成有限整句构想 '+concept)
            docs['TM1-'+concept]=generate(source,plan,concept,baseline,cancel)
        # Same generator, only analysis corrected: keep separate from composition.
        docs['H-analysis-only-RP1.1']=RelationshipPhraseGenerator().generate(source,plan,baseline=baseline,cancel=cancel)
        checks={}
        for name,doc in docs.items():
            atomic_create(folder/(name+'.climax.json'),canonical(doc))
            checks[name]=verify_midi(doc,folder/(name+'.mid'))
        viable=[name for name in ('TM1-sequence','TM1-unfold') if docs[name]['tracks'][0]['notes']]
        report=dict(generator=VERSION,parameters=PARAMETERS,baseline_generator=baseline['generator'],
            selection='fixed sequence then unfold order, feasibility only; no listening judgement',
            selected=viable[0] if viable else None,viable=viable,roundtrip=checks,
            source_unchanged=all(d['source']==source for d in docs.values()),
            inputs_sha256={k:digest(v) for k,v in inputs.items()},
            implementation_sha256={p.name:digest(p.read_bytes()) for p in [Path(__file__),Path(__file__).with_name('thematic_melody.py'),Path(__file__).with_name('relationship_phrase.py')]},
            music_verdict='not listened; not validated',rendered=False,
            analysis_status=plan['analysis']['review']['status'])
        if render:
            recording=source.get('recording')
            if not recording:raise ValueError('Original recording unavailable')
            audio_path=Path(recording['path'])
            if digest(audio_path.read_bytes())!=recording['sha256']:raise ValueError('Recording changed')
            arms={'B-old-RP1.1':docs['B-old-RP1.1'],
                  'H-analysis-only-RP1.1':docs['H-analysis-only-RP1.1']}
            if viable:arms['C-TM1']=docs[viable[0]]
            if len(viable)>1:arms['E-TM1-alternate']=docs[viable[1]]
            renders={}
            for name,doc in arms.items():
                checkpoint(cancel,progress,'固定条件渲染 '+name)
                renders[name]=render_comparison(doc,folder/(name+'-render'),base_audio=str(audio_path),
                    audio_offset=recording.get('offset',0.),fixed_calibration_db=23.,cancel=cancel,progress=progress)
            for key in ('synth_sha256','soundfont_sha256','frames','source_midi_sha256'):
                if len({r['report'][key] for r in renders.values()})!=1:raise ValueError('Unmatched render conditions')
            paths={'A-piano':renders['B-old-RP1.1']['before'],**{k:v['after'] for k,v in renders.items()}}
            levels={k:loudness(v,cancel) for k,v in paths.items()}
            target=min([-20.]+[v['input_i'] for v in levels.values()])
            safety=min([0.]+[-2-v['input_tp']-target+v['input_i'] for v in levels.values()])
            gains={}
            for name,path in paths.items():
                pcm,rate=sf.read(path,always_2d=True)
                gains[name]=target+safety-levels[name]['input_i']
                sf.write(folder/(name+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            for name,solo in [('C-TM1','D-TM1-solo'),('E-TM1-alternate','F-alternate-solo'),
                              ('H-analysis-only-RP1.1','J-analysis-only-solo')]:
                if name not in arms:continue
                stem=folder/(name+'-render')/'stems'/(arms[name]['tracks'][0]['id']+'.wav')
                pcm,rate=sf.read(stem,always_2d=True)
                sf.write(folder/(solo+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            peaks={}
            for path in folder.glob('*.wav'):
                pcm,rate=sf.read(path,always_2d=True)
                peak=float(np.max(np.abs(pcm)))
                if rate!=44100 or not np.isfinite(pcm).all() or peak>=1:raise ValueError('Invalid/clipped audio')
                peaks[path.name]=peak
            report.update(rendered=True,audio=dict(method='integrated LUFS, not RMS; solo at in-mix level',
                levels={k:loudness(folder/(k+'.wav'),cancel) for k in paths},peaks=peaks,
                synth_sha256=renders['B-old-RP1.1']['report']['synth_sha256'],soundfont_sha256=renders['B-old-RP1.1']['report']['soundfont_sha256'],
                fixed_expression='GM40; velocity60; CC11=70; dry; calibration23dB, track gain -7dB'),
                audio_generators={k:dict(generator=d['generator'],concept=d.get('concept')) for k,d in arms.items()})
            page='<meta charset="utf-8"><title>TM1 melody audition</title><h1>TM1 有限构想试听，未验证改善</h1><p>实际文件；不是默认生成器。A/B/C/H/E 合奏匹配 LUFS；独奏保持合奏内电平。允许选择无改善或不加小提琴更好。H 只修分析、不改旧生成器。两条新构想未按听感筛选。</p>'
            if not viable:page+='<p>TM1 两种构想均被和声检查拒绝，没有可交付的新旋律。C/D 不存在；H/J 是旧 RP1.1 加候选分析修正，不能当作 TM1 成果。拒绝不等于经过听感判定。</p>'
            for name in ['A-piano','B-old-RP1.1','C-TM1','D-TM1-solo','E-TM1-alternate','F-alternate-solo','H-analysis-only-RP1.1','J-analysis-only-solo']:
                if (folder/(name+'.wav')).exists():page+='<h2>'+html.escape(name)+'</h2><audio controls preload="none" src="'+name+'.wav"></audio>'
            atomic_create(folder/'LISTEN.html',page.encode('utf8'))
        atomic_create(folder/'verification.json',canonical(report))
        for name,path in [('baseline',baseline_path),('plan',plan_path),('review',review_path)]:
            if Path(path).read_bytes()!=inputs[name]:raise ValueError('Input changed during experiment')
        checkpoint(cancel)
        publish_directory(folder,output,cancel)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('baseline','plan','review','out'):parser.add_argument('--'+key,required=True)
    parser.add_argument('--no-render',action='store_true');args=parser.parse_args()
    result=run(args.baseline,args.plan,args.review,args.out,render=not args.no_render,progress=print)
    print(json.dumps(result,ensure_ascii=False))
