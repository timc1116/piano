"""Artifact verification; no assertion that the arrangement sounds better."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant.climax_midi import canonical,digest,atomic_create,import_arranged_midi,source_bytes,read_midi
from piano_assistant.climax_phrase import PhraseStringGenerator


def verify(folder,baseline):
    folder,baseline=Path(folder),Path(baseline)
    doc=json.loads((folder/'new-strings.climax.json').read_text('utf8'))
    plan=json.loads((folder/'phrase-plan.json').read_text('utf8'))
    old=json.loads((baseline/'arrangement.climax.json').read_text('utf8'))
    rebuilt=PhraseStringGenerator().generate(old['source'],plan,baseline=old)
    def music(d):
        t=d['tracks'][0]
        return dict(notes=[{k:v for k,v in n.items() if k!='id'} for n in t['notes']],
                    controllers=t['controllers'],program=t['program'],channel=t['channel'])
    assert music(rebuilt)==music(doc)
    assert doc['source']==old['source']
    back=import_arranged_midi(folder/'new-strings.mid')
    assert source_bytes(back)==source_bytes(old)
    original,_=read_midi(source_bytes(old));exported,_=read_midi((folder/'new-strings.mid').read_bytes())
    assert [[m.dict() for m in t] for t in original.tracks]==[[m.dict() for m in t] for t in exported.tracks[:len(original.tracks)]]
    files={}
    for name in ('A-original-piano','B-old-strings','C-phrase-strings','D-new-strings-solo'):
        path=folder/(name+'.wav');a,rate=sf.read(path,always_2d=True)
        assert rate==44100 and a.shape==(1124550,2) and np.isfinite(a).all() and np.max(np.abs(a))<1
        files[name]=dict(sha256=digest(path.read_bytes()),frames=len(a),rate=rate,peak=float(np.max(np.abs(a))))
    report=json.loads((folder/'comparison.json').read_text('utf8'))
    assert abs(report['final_loudness']['B-old-strings']['input_i']-report['final_loudness']['C-phrase-strings']['input_i'])<.25
    source_files=['piano_assistant/climax_phrase.py','piano_assistant/climax_midi.py','piano_assistant/climax_render.py',
                  'scripts/build_climax_repair.py','scripts/inspect_climax_repair.py','scripts/verify_climax_repair.py']
    result=dict(rebuilt_music_identical=True,source_notes_and_midi_messages_identical=True,
        baseline_document_sha256=digest((baseline/'arrangement.climax.json').read_bytes()),
        plan_sha256=digest(canonical(plan)),files=files,
        implementation_sha256={name:digest((ROOT/name).read_bytes()) for name in source_files},
        baseline_files_sha256={str(p.relative_to(baseline)):digest(p.read_bytes()) for p in baseline.rglob('*') if p.is_file()},
        listening_status='pending_user; not assessed by assistant',harmonic_status=plan['review']['harmonic_status'])
    atomic_create(folder/'verification.json',canonical(result))
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder');p.add_argument('--baseline',required=True)
    args=p.parse_args();verify(args.folder,args.baseline)
