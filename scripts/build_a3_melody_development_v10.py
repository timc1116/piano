"""Develop S9 melody while preserving every accompaniment note and timing."""
from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

import mido
import numpy as np
import soundfile as sf

import build_a3_thematic_coda as audio

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/symbolic-model-benchmark/aria-a3-shared-pulse-v9'
OUT = ROOT / 'work/symbolic-model-benchmark/aria-a3-melody-development-v10'

# (S9 shared subdivision position, pitch, length in subdivisions, velocity).
# First arch: B-D#-C# rises to E, then folds back. Second answer develops the
# third-leap gesture from G# and reaches D# before its neighbour-note release.
# The original phrase breath and final release endpoint remain intact.
MELODY = [
    (0,71,4,69),(4,75,1,73),(5,73,1,69),
    (6,76,2,77),(8,75,2,72),(10,73,2,68),
    (12,71,3,69),(15,68,1,64),(16,70,2,66),
    (18,71,2,68),(20,68,3.25,62),
    (26,68,1,64),(27,71,1,69),(28,73,2,73),
    (30,71,3,70),(33,73,1,72),(34,70,2,66),
    (36,75,3,73),(39,73,1,68),(40,71,2,65),
    (42,70,3,64),(45,71,1,66),(46,68,8,61),
]


def events_and_notes(path):
    mid = mido.MidiFile(str(path))
    assert len(mid.tracks) == 1 and mid.ticks_per_beat == 500
    events, notes = [], []
    waiting = defaultdict(deque)
    tick = 0
    for index,msg in enumerate(mid.tracks[0]):
        tick += msg.time
        events.append((tick,index,copy.copy(msg)))
        if msg.type == 'note_on' and msg.velocity > 0:
            waiting[(msg.channel,msg.note)].append((tick,index,msg.velocity))
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            start,on_index,velocity = waiting[(msg.channel,msg.note)].popleft()
            notes.append(dict(start=start,end=tick,pitch=msg.note,channel=msg.channel,
                              velocity=velocity,on_index=on_index,off_index=index))
    assert not any(waiting.values())
    return mid,events,notes


def identity(n):
    return tuple(n[k] for k in ('start','end','pitch','channel','velocity'))


def build(melody=MELODY, output=OUT, label='S10',
          intent='third-leap motive, one E5 summit, varied lower answer and late D#5 recall, neighbour-tone final release',
          reference=None):
    output.mkdir(parents=True,exist_ok=True)
    audit = json.loads((BASE/'analysis.json').read_text(encoding='utf-8'))
    baseline_manifest = json.loads((BASE/'manifest.json').read_text(encoding='utf-8'))
    grid = audit['target_grid_seconds']
    def t(pos): return float(np.interp(pos,np.arange(len(grid)),grid))

    source,events,notes = events_and_notes(BASE/'A3-S9-shared-pulse-full.mid')
    # The pickup is deliberately retained. Identify melody by its explicit
    # provenance ledger, not by pitch threshold or automatic highest voice.
    wanted = {(round(n['time']*1000),n['pitch']) for n in audit['new_melody'] if n['cycle']>=0}
    old = [n for n in notes if (n['start'],n['pitch']) in wanted]
    assert len(old)==len(wanted)==19
    drop = {i for n in old for i in (n['on_index'],n['off_index'])}
    kept = [(tick,index,msg) for tick,index,msg in events if index not in drop and msg.type!='end_of_track']
    order=90000
    ledger=[]
    for number,(pos,pitch,length,velocity) in enumerate(melody):
        start=t(pos)
        end=t(pos+length)+(.6 if number==len(melody)-1 else -.035)
        start_ms,end_ms=round(start*1000),round(end*1000)
        order=audio.add_note(kept,start_ms,pitch,end_ms-start_ms,velocity,order)
        ledger.append(dict(position=pos,start=start_ms,end=end_ms,pitch=pitch,channel=0,velocity=velocity))
    assert all(a['end']<=b['start'] for a,b in zip(ledger,ledger[1:]))
    kept.sort(key=lambda item:(item[0],item[1]))
    result=mido.MidiFile(type=0,ticks_per_beat=source.ticks_per_beat)
    track=mido.MidiTrack();result.tracks.append(track)
    previous=0
    for tick,_,msg in kept:
        msg=copy.copy(msg);msg.time=tick-previous;track.append(msg);previous=tick
    track.append(mido.MetaMessage('end_of_track',time=500))
    midi=output/f'A3-{label}-melody-development-full.mid';result.save(midi)

    # Exact note-tuple checks protect accompaniment, pickup, dynamics and
    # all retained voices. Rendered prefix checks protect actual playback.
    _,_,after=events_and_notes(midi)
    original_retained=Counter(identity(n) for n in notes)-Counter(identity(n) for n in old)
    new_retained=Counter(identity(n) for n in after)-Counter(identity(n) for n in ledger)
    assert original_retained==new_retained
    full=output/f'A3-{label}-melody-development-full.wav'
    audio.render(midi,full)
    baseline_full=BASE/'A3-S9-shared-pulse-full.wav'
    prefix_exact=audio.read_prefix(full,158.69)==audio.read_prefix(baseline_full,158.69)
    assert prefix_exact
    files=[midi,full]
    gain=baseline_manifest['audition_gain']
    for version,source_wav in [('S9',baseline_full),(label,full)]:
        for kind,start in [('context-from-145s',145),('changed-from-158s',158)]:
            p=output/f'A3-{version}-{kind}.wav'
            audio.crop(source_wav,p,start,None)
            x,sr=sf.read(p,always_2d=True)
            assert float(np.max(abs(x)))*gain<.95
            sf.write(p,x*gain,sr,subtype='PCM_16');files.append(p)
    checks=audio.validate_midi(midi)
    assert checks['unmatched_note_offs']==checks['active_notes_at_end']==0
    manifest=dict(
        status='awaiting_user_listening_not_adopted',
        source_midi_sha256=audio.sha256(BASE/'A3-S9-shared-pulse-full.mid'),
        accepted_scope='S9 harmonic feel only; rhythm and full ending not explicitly accepted',
        prefix_pcm_exact_before_seconds=158.69,prefix_pcm_exact=prefix_exact,
        all_non_replaced_note_tuples_exact=True,retained_note_count=sum(original_retained.values()),
        old_melody_notes_including_pickup=20,new_melody_notes_including_pickup=len(melody)+1,
        preserved_phrase_rest_seconds=[t(23.25)-.035,t(26)],
        shared_grid_unchanged=True,accompaniment_unchanged=True,pickup_unchanged=True,
        audition_gain=gain,comparison_same_gain=True,
        first_difference_in_context_seconds=13.69,
        melody_ledger=ledger,midi_validation=checks,
        musical_intent=intent,reference=reference,
        limitations=['Accompaniment identity does not guarantee identical perceived harmony when melody changes.',
                     f'No aural verification or user acceptance of {label} is claimed.'],
        files={p.name:dict(sha256=audio.sha256(p),**(audio.wav_stats(p) if p.suffix=='.wav' else {})) for p in files})
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in manifest.items() if k!='melody_ledger'},ensure_ascii=False,indent=2))
    return manifest


if __name__=='__main__':build()
