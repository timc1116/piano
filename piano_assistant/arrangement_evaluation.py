"""Fixed source/split manifests and controlled local arrangement comparisons."""
import copy
import json
import math
import os
from pathlib import Path
import random
import tempfile

import numpy as np
import soundfile as sf

from .climax import RuleClimaxGenerator,bind_source,checkpoint
from .climax_midi import canonical,digest,atomic_create,export_bytes,import_arranged_midi,source_bytes,read_midi
from .climax_render import render_comparison,loudness
from .arrangement_analysis import analyze
from .arrangement_planner import plan
from .arrangement_generation import MotifPlanGenerator


def validate_manifest(manifest,root):
    if manifest.get('schema')!='arrangement-evaluation-1':raise ValueError('Invalid evaluation manifest')
    groups={};hashes={};ids=set()
    for case in manifest['cases']:
        if case['id'] in ids:raise ValueError('Duplicate evaluation identity')
        ids.add(case['id'])
        if case['split'] not in ('development','holdout'):raise ValueError('Invalid split')
        group=case.get('parent_work_id',case['work_id'])
        if group in groups and groups[group]!=case['split']:raise ValueError('Work family leaks across development/holdout')
        groups[group]=case['split']
        if case['split']=='holdout' and case.get('used_for_tuning'):raise ValueError('Exposed holdout must become development')
        if not case.get('permission') or not case.get('permission_evidence'):raise ValueError('Missing material permission evidence')
        for kind in ('midi','piece','recording'):
            asset=case[kind];path=Path(root)/asset['path']
            if digest(path.read_bytes())!=asset['sha256']:raise ValueError('Frozen evaluation asset changed: '+kind)
        sha=case['midi']['sha256']
        if sha in hashes and hashes[sha]!=case['split']:raise ValueError('Identical source leaks across splits')
        hashes[sha]=case['split']
    for path,sha in manifest['implementation'].items():
        if digest((Path(root)/path).read_bytes())!=sha:raise ValueError('Implementation changed after protocol freeze: '+path)
    return manifest


def controlled(doc,selection):
    """Composition isolation: same violin preset and flat expression, same mix.

    Preserve baseline note pitch/timing; this is not the old production audio.
    Only its first bowed track is in scope; no added bass/drums.
    """
    doc=copy.deepcopy(doc);doc['selection']=copy.deepcopy(selection)
    doc['tracks']=doc['tracks'][:1]
    for track in doc['tracks']:
        track.update(program=40,bank_msb=0,bank_lsb=0,gain_db=-7.,pan=-.18,muted=False,articulation='sustained-gm')
        for note in track['notes']:note['velocity']=60
        track['controllers']=[dict(time=selection['context_start'],number=11,value=70)]
    doc['evaluation_override']='score-only comparison: first string track, GM40, velocity60, CC11=70, gain -7, pan -.18'
    return doc


def verify_midi(doc,path):
    atomic_create(path,export_bytes(doc));back=import_arranged_midi(path)
    raw,_=read_midi(source_bytes(doc));out,_=read_midi(path.read_bytes())
    if [[m.dict() for m in t] for t in raw.tracks]!=[[m.dict() for m in t] for t in out.tracks[:len(raw.tracks)]]:
        raise ValueError('Original MIDI messages changed')
    expected=sorted((n['pitch'],n['velocity'],n['start'],n['end']) for t in doc['tracks'] for n in t['notes'])
    actual=sorted((n['pitch'],n['velocity'],n['start'],n['end']) for t in back['tracks'] for n in t['notes'])
    if len(expected)!=len(actual) or any(a[:2]!=b[:2] or max(abs(a[2]-b[2]),abs(a[3]-b[3]))>.002 for a,b in zip(expected,actual)):
        raise ValueError('Generated MIDI roundtrip differs')
    return dict(original_tracks_equal=True,roundtrip_tolerance_seconds=.002)


def evaluate_case(case,root,output,cancel=None,progress=None):
    """Run one frozen-source controlled comparison and publish a verification package.

    The baseline and candidate receive the same piano source, fixed instrument
    preset, selection, calibration, loudness target, and safety gain.  Composition
    notes and an expression-only MIDI arm are checked separately; only listening
    by a human supplies the final music verdict.  Published files and the report
    describe which comparisons are mechanically controlled and which remain unknown.
    """
    root=Path(root);output=Path(output)
    if output.exists():raise FileExistsError(output)
    piece=json.loads((root/case['piece']['path']).read_text('utf8'))
    source=bind_source(piece,(root/case['midi']['path']).read_bytes())
    source['recording']=dict(path=str(root/case['recording']['path']),sha256=case['recording']['sha256'],offset=0.)
    a=analyze(source,*case['selection'],evidence=case.get('affect'),cancel=cancel,progress=progress)
    p=plan(source,a,cancel,progress)
    with tempfile.TemporaryDirectory(prefix='.arrange-eval-',dir=output.parent) as tmp:
        folder=Path(tmp)
        # Publish actual inputs before compilation, not post-hoc interpretation.
        atomic_create(folder/'analysis.json',canonical(a));atomic_create(folder/'plan.json',canonical(p))
        new=MotifPlanGenerator().generate(source,p,cancel=cancel,progress=progress)
        if case.get('baseline_document'):
            snapshot=(root/case['baseline_document']['path']).read_bytes()
            if digest(snapshot)!=case['baseline_document']['sha256']:raise ValueError('Baseline changed')
            old=json.loads(snapshot)
            if old['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline source mismatch')
            # Use exactly the same piano source/recording metadata in both arms.
            old['source']=copy.deepcopy(source)
        else:old=RuleClimaxGenerator().generate(source,*case['selection'],cancel=cancel)
        atomic_create(folder/'baseline-original.climax.json',canonical(old))
        old=controlled(old,p['selection']);new=controlled(new,p['selection'])
        for name,doc in [('old',old),('new',new)]:
            atomic_create(folder/(name+'.climax.json'),canonical(doc))
            verify_midi(doc,folder/(name+'.mid'))
        kwargs=dict(base_audio=source['recording']['path'],fixed_calibration_db=23.,cancel=cancel,progress=progress)
        old_audio=render_comparison(old,folder/'old-render',**kwargs)
        new_audio=render_comparison(new,folder/'new-render',**kwargs)
        for key in ('synth_sha256','soundfont_sha256','frames','source_midi_sha256'):
            if old_audio['report'][key]!=new_audio['report'][key]:raise ValueError('Comparison conditions differ')
        paths={'original':old_audio['before'],'old':old_audio['after'],'new':new_audio['after']}
        levels={k:loudness(v,cancel) for k,v in paths.items()}
        target=min([-20.]+[v['input_i'] for v in levels.values()])
        safety=min([0.]+[-2.-v['input_tp']-target+v['input_i'] for v in levels.values()])
        gains={}
        for name,path in paths.items():
            checkpoint(cancel)
            audio,rate=sf.read(path,always_2d=True);gains[name]=target+safety-levels[name]['input_i']
            sf.write(folder/(name+'.wav'),audio*10**(gains[name]/20),rate,subtype='PCM_24')
        solo,rate=sf.read(folder/'new-render/stems'/(new['tracks'][0]['id']+'.wav'),always_2d=True)
        solo*=10**(gains['new']/20)
        sf.write(folder/'new-solo.wav',solo,rate,subtype='PCM_24')
        # Fixed note score, expression-only arm. Pitch/onset/offset are checked
        # explicitly; MIDI bytes differ because velocity/controllers change.
        expressive_plan=copy.deepcopy(p);expressive_plan['expression_mode']='source_velocity_phrase'
        expressive=MotifPlanGenerator().generate(source,expressive_plan,cancel=cancel)
        score=lambda d:[(n['pitch'],n['start'],n['end']) for t in d['tracks'] for n in t['notes']]
        if score(expressive)!=score(new):raise ValueError('Expression experiment changed composition')
        atomic_create(folder/'expression-only-plan.json',canonical(expressive_plan))
        verify_midi(expressive,folder/'expression-only.mid')
        expression_audio=render_comparison(expressive,folder/'expression-render',**kwargs)
        atomic_create(folder/'expression-only.wav',Path(expression_audio['after']).read_bytes())
        measured={k:loudness(folder/(k+'.wav'),cancel) for k in paths}
        peaks={}
        for name in (*paths,'new-solo','expression-only'):
            audio,sr=sf.read(folder/(name+'.wav'),always_2d=True)
            if sr!=44100 or not np.isfinite(audio).all() or np.max(np.abs(audio))>=1:raise ValueError('Invalid/clipped audio')
            peaks[name]=float(np.max(np.abs(audio)))
        report=dict(case_id=case['id'],status=p['status'],music_verdict='pending_human_listening',
            composition_version=new['generator'],baseline_version=old['generator'],
            affect_consumption=p['affect_consumption'],notes_new=len(new['tracks'][0]['notes']),
            phrases=len(p['phrases']),candidates=p['candidates_considered'],
            source_midi_sha256=source['midi_sha256'],plan_sha256=digest(canonical(p)),
            original_tracks_equal=True,roundtrip_tolerance_seconds=.002,
            note_score_identical_in_expression_test=True,
            audio=dict(loudness_method='integrated LUFS; no RMS normalization between arms',levels=measured,peaks=peaks,
                solo_policy='exact level in new mix, not independently normalized',
                expression_comparison='same pitch/onset/offset, different velocity/CC11 only',
                synth_sha256=new_audio['report']['synth_sha256'],soundfont_sha256=new_audio['report']['soundfont_sha256']),
            limits=p['limitations'])
        atomic_create(folder/'verification.json',canonical(report))
        checkpoint(cancel)
        os.rename(folder,output)
    return report


def blind_order(case_ids,seed):
    """Create deterministic per-case display shuffles for human listening review."""
    rng=random.Random(seed);result={}
    for ident in sorted(case_ids):
        order=['original','old','new'];rng.shuffle(order);result[ident]=order
    return result
