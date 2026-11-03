"""Replay saved RP1 plans and audit controlled development deliveries locally."""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.climax_midi import canonical,digest,atomic_create,import_arranged_midi
from piano_assistant.relationship_phrase import RelationshipPhraseGenerator


def audit(root):
    results=[]
    for folder in sorted(Path(root).iterdir()):
        if not (folder/'verification.json').exists():continue
        read=lambda name:json.loads((folder/name).read_text('utf8'))
        source=read('input-source.json');baseline=read('baseline-original.climax.json')
        report=read('verification.json')
        plans=[read('relationship-plan.json'),read('alternate-relationship-plan.json')]
        changed=copy.deepcopy(plans[0]);first=next(p for p in changed['phrases'] if p['relation']!='silence')
        first['relation']='answer' if first['relation']=='extend' else 'extend'
        assert changed==plans[1], 'More than relationship changed'
        for filename,sha in report['implementation_sha256'].items():
            assert digest((ROOT/'piano_assistant'/filename).read_bytes())==sha, 'Implementation changed: '+filename
        for name,plan in zip(('C-RP1','E-relation-change'),plans):
            assert 'notes' not in plan['phrases'][0] and 'pitches' not in plan['phrases'][0]
            generated=RelationshipPhraseGenerator().generate(source,plan,baseline=baseline)
            saved=read(name+'.climax.json')
            assert generated==saved, 'Full replay differs'
            imported=import_arranged_midi(folder/(name+'.mid'))
            assert imported['source']==source and imported['tracks'][0]['id']==saved['tracks'][0]['id']
            assert saved['tracks'][0]['program']==40 and not saved['tracks'][0]['is_drum']
        assert digest((folder/'baseline-original.climax.json').read_bytes())==report['input_baseline_sha256']
        conditions=[read(name+'-render/render.json') for name in ('B-old','C-RP1','E-relation-change')]
        for field in ('synth_sha256','soundfont_sha256','source_midi_sha256','sample_rate','frames','context_start','context_end'):
            assert len({r[field] for r in conditions})==1,'Render mismatch: '+field
        levels=[v['input_i'] for v in report['audio']['levels'].values()]
        assert max(levels)-min(levels)<=.1
        assert max(report['audio']['peaks'].values())<1
        results.append(dict(case=folder.name,full_replay_equal=True,only_relation_changed=True,
            original_source_equal=True,midi_readback=True,matched_render=True,
            integrated_lufs=levels[0],music_status='not listened; no quality conclusion'))
    result=dict(cases=results,holdout_count=0,development_only=True)
    atomic_create(Path(root)/'replay-audit.json',canonical(result))
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder');audit(parser.parse_args().folder)
