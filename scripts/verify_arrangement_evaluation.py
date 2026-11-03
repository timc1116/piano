"""Read-only replay/ablation audit; adds one new report, never changes outputs."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant.arrangement_analysis import analyze
from piano_assistant.arrangement_planner import plan
from piano_assistant.arrangement_generation import MotifPlanGenerator
from piano_assistant.arrangement_evaluation import validate_manifest
from piano_assistant.climax_midi import canonical,digest,atomic_create,import_arranged_midi


def run(folder):
    folder=Path(folder)
    protocol=json.loads((folder/'protocol.json').read_text('utf8'));validate_manifest(protocol,ROOT)
    report=dict(protocol_unchanged=True,implementation_unchanged=True,cases=[],affect_ablation=[],music_verdict='unassessed')
    for case in protocol['cases']:
        directory=folder/case['id']
        if not directory.exists():continue
        doc=json.loads((directory/'new.climax.json').read_text('utf8'))
        p=json.loads((directory/'plan.json').read_text('utf8'))
        replay=MotifPlanGenerator().generate(doc['source'],p)
        score=lambda d:[(n['pitch'],n['start'],n['end'],n['velocity']) for t in d['tracks'] for n in t['notes']]
        assert score(replay)==score(doc)
        assert replay['tracks'][0]['controllers']==doc['tracks'][0]['controllers']
        back=import_arranged_midi(directory/'new.mid')
        assert back['source']==doc['source'] and back['phrase_plan']==p
        aa=score(back);bb=score(doc)
        assert len(aa)==len(bb) and all(a[0]==b[0] and a[3]==b[3] and abs(a[1]-b[1])<.002 and abs(a[2]-b[2])<.002 for a,b in zip(aa,bb))
        expressive=import_arranged_midi(directory/'expression-only.mid')
        assert [(n['pitch'],n['start'],n['end']) for t in expressive['tracks'] for n in t['notes']]==[(n['pitch'],n['start'],n['end']) for t in back['tracks'] for n in t['notes']]
        shapes=[]
        for name in ('original','old','new','new-solo','expression-only'):
            audio,rate=sf.read(directory/(name+'.wav'),always_2d=True)
            assert rate==44100 and np.isfinite(audio).all() and np.max(np.abs(audio))<1
            shapes.append(audio.shape)
        assert len(set(shapes))==1
        report['cases'].append(dict(id=case['id'],replay_equal=True,roundtrip_equal=True,expression_note_score_equal=True,
            audio_shape=list(shapes[0]),source_preserved=True,
            output_sha256={f.name:digest(f.read_bytes()) for f in directory.iterdir() if f.is_file()}))
        if case.get('affect'):
            unlabelled=plan(doc['source'],analyze(doc['source'],*case['selection']))
            without=MotifPlanGenerator().generate(doc['source'],unlabelled)
            report['affect_ablation'].append(dict(id=case['id'],only_change='source-bound affect evidence removed',
                without_notes=score(without),with_notes=score(doc),changed=score(without)!=score(doc),
                explanation='Evidence changes retrieval and generated notes, but this does not establish correct emotion or better music.'))
    atomic_create(folder/'audit-verification.json',canonical(report))
    return dict(cases=len(report['cases']),affect_changes=[r['changed'] for r in report['affect_ablation']],musical_improvement='not established')


if __name__=='__main__':
    print(json.dumps(run(sys.argv[1]),ensure_ascii=True))
