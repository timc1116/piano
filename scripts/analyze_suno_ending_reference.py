"""Decode and transcribe the existing Suno ending locally for comparison."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.audio import decode_audio
from piano_assistant.transcription import transcribe
from piano_assistant.midi_io import export_midi

OUT=ROOT/'work/symbolic-model-benchmark/suno-ending-reference/official'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    args=parser.parse_args()
    source=args.source.resolve()
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    OUT.mkdir(parents=True,exist_ok=True)
    provenance=OUT/'provenance.json'
    if provenance.exists():
        prior=json.loads(provenance.read_text(encoding='utf-8'))
        assert prior['sha256']==source_hash, 'Source changed; use a distinct output directory.'
    provenance.write_text(json.dumps(dict(source=str(source),sha256=source_hash,
        supplied_by_user=True,purpose='local analysis of existing Suno ending',
        source_page='https://suno.com/song/cb884741-065d-4360-acc7-c9dddc71aef9'),
        ensure_ascii=False,indent=2),encoding='utf-8')
    full=OUT/'decoded-full.wav'
    if not full.exists(): decode_audio(source,full,sample_rate=44100)
    x,sr=sf.read(full,always_2d=True)
    duration=len(x)/sr
    first=max(0,duration-45)
    excerpt=OUT/'ending-last-45s.wav'
    if not excerpt.exists(): sf.write(excerpt,x[round(first*sr):],sr,subtype='PCM_16')
    target=OUT/'transcription';target.mkdir(exist_ok=True)
    cache=target/'piece.json'
    if cache.exists(): piece=json.loads(cache.read_text(encoding='utf-8'))
    else:
        piece=transcribe(excerpt,target,backend='transkun')
        cache.write_text(json.dumps(piece,ensure_ascii=False,indent=2),encoding='utf-8')
        export_midi(piece,target/'transcription.mid')
    notes=sorted(piece['notes'],key=lambda n:n['start'])
    groups=[]
    for n in notes:
        if not groups or n['start']-groups[-1][0]['start']>.055:groups.append([n])
        else:groups[-1].append(n)
    grouped=[]
    for g in groups:
        grouped.append(dict(source_time=first+g[0]['start'],excerpt_time=g[0]['start'],
            notes=[dict(pitch=n['pitch'],start=n['start'],end=n['end'],velocity=n['velocity']) for n in g]))
    energy=[]
    for start in np.arange(max(0,duration-30),duration,2):
        y=x[round(start*sr):round(min(start+2,duration)*sr)]
        energy.append(dict(time=float(start),rms=float(np.sqrt(np.mean(y*y)))))
    report=dict(source_duration_seconds=duration,excerpt_start_seconds=first,
        automatic_transcription_not_verified=True,notes=len(notes),onset_groups=grouped,
        final_note_attack_seconds=first+max(n['start'] for n in notes),
        final_note_release_seconds=first+max(n['end'] for n in notes),
        last30s_energy_2s=energy)
    (OUT/'ending-analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='onset_groups'},ensure_ascii=False,indent=2))
    for g in grouped:
        if g['source_time']<duration-30:continue
        print(f"{g['source_time']:.3f} "+' | '.join(f"p{n['pitch']} d{n['end']-n['start']:.2f} v{n['velocity']}" for n in g['notes']))


if __name__=='__main__':main()
