"""Local, reproducible real-material engineering evidence; never a listening verdict."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf

from piano_assistant import project_store
from piano_assistant.climax_midi import canonical,digest,import_arranged_midi,read_midi,source_bytes
from piano_assistant.climax_render import loudness


def verify(folder):
    folder=Path(folder)
    doc=json.loads((folder/'arrangement.climax.json').read_text('utf8'))
    restored=import_arranged_midi(folder/'arrangement.mid')
    before,_=read_midi(source_bytes(doc));after,_=read_midi((folder/'arrangement.mid').read_bytes())
    assert [[m.dict() for m in t] for t in before.tracks]==[[m.dict() for m in t] for t in after.tracks[:len(before.tracks)]]
    report=json.loads((folder/'audio/render.json').read_text('utf8'))
    a,sr=sf.read(folder/'audio/before.wav',always_2d=True)
    b,sr_b=sf.read(folder/'audio/after.wav',always_2d=True)
    assert a.shape==b.shape and sr==sr_b==44100
    assert max(np.max(np.abs(a)),np.max(np.abs(b)))<1
    assert np.sqrt(np.mean((a-b)**2))>1e-4
    levels=[loudness(folder/'audio'/name,None) for name in ('before.wav','after.wav')]
    assert abs(levels[0]['input_i']-levels[1]['input_i'])<.25
    stems=[]
    for path in (folder/'audio/stems').glob('*.wav'):
        value,rate=sf.read(path,always_2d=True)
        assert rate==sr and value.shape==a.shape
        assert np.max(np.abs(value))>1e-6
        stems.append(dict(name=path.name,peak=float(np.max(np.abs(value)))))
    result=dict(source_tracks_preserved=True,source_midi_sha256=digest(source_bytes(doc)),
                source_analysis_sha256=doc['source']['piece_sha256'],tracks=len(doc['tracks']),
                added_notes=sum(len(t['notes']) for t in doc['tracks']),frames=len(a),sample_rate=sr,
                measured_loudness=levels,difference_rms=float(np.sqrt(np.mean((a-b)**2))),
                aligned_non_silent_stems=stems,musical_listening='not_reviewed')
    path=folder/'verification.json'
    if path.exists():
        raise FileExistsError(path)
    path.write_bytes(canonical(result))
    return result


def prepare_demo(output):
    base=ROOT/'work/cross-work-value-F3-B/transcription/unnamed'
    piece=json.loads((base/'piece.json').read_text('utf8'))
    original=Path(piece['source']['path'])
    binding=dict(recording_sha256=piece['source']['sha256'],input_sha256=piece['source']['sha256'],
                 start_seconds=0.,end_seconds=piece['duration_seconds'])
    return project_store.create_project(output,original,original,base/'piece.json',base/'transcription.mid',binding)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder')
    parser.add_argument('--demo-project')
    args=parser.parse_args()
    result=verify(args.folder)
    if args.demo_project:
        prepare_demo(args.demo_project)
        result['demo_project']=args.demo_project
    print(json.dumps(result,ensure_ascii=True))
