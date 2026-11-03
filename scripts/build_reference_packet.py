"""Prepare blank human references and model disagreement queues, not truth labels."""
import argparse
import csv
from pathlib import Path
import sys
import numpy as np
import mir_eval
import soundfile as sf

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from piano_assistant.model import read_json,write_json,sha256


def build(root):
    out = root / 'human-review'
    out.mkdir(exist_ok=False)
    summary = []
    for row in read_json(root/'inputs/inputs.json')['samples']:
        sample = row['id']
        target = out/sample
        target.mkdir()
        pieces = {backend:read_json(root/(sample+'-'+backend)/'piece.json') for backend in ('basic-pitch','transkun')}
        for backend,piece in pieces.items():
            with (target/(backend+'-notes.csv')).open('w',newline='',encoding='utf-8-sig') as stream:
                writer = csv.DictWriter(stream,fieldnames=['id','pitch','start','end','velocity'])
                writer.writeheader()
                writer.writerows({k:n[k] for k in writer.fieldnames} for n in piece['notes'])
        def arrays(piece):
            notes = piece['notes']
            return np.array([[n['start'],n['end']] for n in notes]).reshape(-1,2),np.array([440*2**((n['pitch']-69)/12) for n in notes])
        a,p = arrays(pieces['basic-pitch'])
        b,q = arrays(pieces['transkun'])
        pairs = mir_eval.transcription.match_notes(a,p,b,q,offset_ratio=None)
        unmatched = []
        for backend,matched in [('basic-pitch',{i for i,j in pairs}),('transkun',{j for i,j in pairs})]:
            unmatched.extend(dict(n,backend=backend,classification='unreviewed_model_disagreement')
                             for i,n in enumerate(pieces[backend]['notes']) if i not in matched)
        # Rank fixed five-second windows by unmatched events, not alleged error severity.
        duration = row['end_seconds']-row['start_seconds']
        windows = [{'start':float(t),'end':min(float(t+5),duration),
                    'unmatched_events':sum(t <= n['start'] < t+5 for n in unmatched)} for t in range(0,int(duration),5)]
        windows.sort(key=lambda w:(-w['unmatched_events'],w['start']))
        selected = [dict(start=0.,end=min(10.,duration),reason='fixed opening window before human review')]
        # Keep the challenge windows disjoint from the fixed opening. Five-second
        # bins are mutually disjoint, so filtering the opening is sufficient.
        eligible = [w for w in windows if w['start'] >= selected[0]['end']]
        selected.extend(dict(w,reason='model disagreement; not confirmed error') for w in eligible[:2])
        if len(selected) != 3:
            raise ValueError('Three disjoint human-review windows are required')
        audio,sr = sf.read(row['clip'],dtype='float32')
        for index,w in enumerate(selected):
            clip = target/('review-%d.wav'%index)
            sf.write(clip,audio[round(w['start']*sr):round(w['end']*sr)],sr,subtype='FLOAT')
            w['audio'] = str(clip.resolve())
            w['audio_sha256'] = sha256(clip)
            # Times remain relative to the parent clip, not the review audio file.
            write_json(target/('reference-%d.draft.json'%index),{
                'schema_version':'v06-human-reference-1','status':'draft','reviewer':'','reviewed_at':None,
                'clip_sha256':row['clip_sha256'],'source_sha256':row['source_sha256'],
                'window_seconds':[w['start'],w['end']],'time_basis':'parent clip seconds; not snippet-relative',
                'coverage':'pending','unresolved_count':None,'offsets_reviewed':False,'offset_semantics':None,
                'notes':[],'correction_work':None,'instructions':'Blank template is NOT a silence reference; annotate all pitches/onsets, resolve doubts, then mark reviewed.'})
        review = {'sample':sample,'status':'not_human_reviewed','matched_model_pairs':len(pairs),
                  'unmatched_model_events':unmatched,'windows':selected,
                  'warning':'Agreement does not establish truth; both models can miss the same note. Review all audible notes.'}
        write_json(target/'review-queue.json',review)
        summary.append({'sample':sample,'matched_model_pairs':len(pairs),
                        'unmatched_basic_pitch':sum(n['backend']=='basic-pitch' for n in unmatched),
                        'unmatched_transkun':sum(n['backend']=='transkun' for n in unmatched),'windows':selected})
    write_json(out/'summary.json',summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root',required=True,type=Path)
    build(parser.parse_args().root)
