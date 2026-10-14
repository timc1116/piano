"""Recheck saved evidence without repeating model inference."""
from pathlib import Path
import sys
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.model import read_json,sha256,write_json
from piano_assistant.midi_io import import_midi
from scripts.reference_metrics import score


def main():
    root = ROOT/'work/v0.6-stage2'
    checks = []
    def check(name,condition):
        checks.append({'name':name,'passed':bool(condition)})
        if not condition: raise AssertionError(name)
    old = read_json(ROOT/'work/v0.6-stage1/2026-10-14/source-hashes-before.json')
    for item in old:
        check('unchanged-existing-source:'+Path(item['Path']).name,sha256(item['Path']).lower()==item['Hash'].lower())
    for row in read_json(root/'inputs/inputs.json')['samples']:
        check(row['id']+':source',sha256(row['source'])==row['source_sha256'])
        check(row['id']+':clip',sha256(row['clip'])==row['clip_sha256'])
        for backend in ('basic-pitch','transkun'):
            path = root/(row['id']+'-'+backend)
            result = read_json(path/'baseline.json')
            piece = read_json(path/'piece.json')
            midi = import_midi(path/'transcription.mid')
            check(path.name+':complete',result['state']=='complete')
            check(path.name+':piece-binding',piece['source']['sha256']==row['clip_sha256'])
            check(path.name+':piece-hash',sha256(path/'piece.json')==result['piece_sha256'])
            check(path.name+':midi-hash',sha256(path/'transcription.mid')==result['midi_sha256'])
            check(path.name+':roundtrip',result['midi_roundtrip']['pitch_velocity_track_equal'] and result['midi_roundtrip']['max_time_error_seconds']<.000261)
            a,b=piece['pedals'],midi['pedals']
            check(path.name+':pedal-roundtrip',len(a)==len(b) and all(x['value']==y['value'] and x.get('track',0)==y.get('track',0) and abs(x['time']-y['time'])<.000261 for x,y in zip(a,b)))
            check(path.name+':accuracy-not-invented',result['accuracy'] is None)
        queue = read_json(root/'human-review'/row['id']/'review-queue.json')
        samples,sr = sf.read(row['clip'],dtype='float32')
        for index,window in enumerate(queue['windows']):
            snippet,rate=sf.read(window['audio'],dtype='float32')
            check(row['id']+':snippet-'+str(index),rate==sr and np.array_equal(snippet,samples[round(window['start']*sr):round(window['end']*sr)]))
            draft = read_json(root/'human-review'/row['id']/('reference-%d.draft.json'%index))
            rejected = False
            try: score(draft,piece)
            except ValueError: rejected=True
            check(row['id']+':draft-rejected-'+str(index),rejected)
    for backend in ('basic-pitch','transkun'):
        folder=root/('warm-'+backend)
        timing=read_json(folder/'timing.json')
        check(backend+':warm-complete',timing['state']=='complete' and timing['raw_equal'])
        for record in timing['passes']:
            check(backend+':warm-hash-'+str(record['index']),sha256(folder/('pass-%d-events.json'%record['index']))==record['raw_sha256'])
    result={'state':'passed','checks':checks,'check_count':len(checks),'existing_source_files_unchanged':len(old),
            'notes':'Real artifact integrity only, not transcription accuracy or listening validation.'}
    write_json(root/'verification.json',result)
    print('%d checks passed; %d existing source files unchanged' % (len(checks),len(old)))


if __name__ == '__main__': main()
