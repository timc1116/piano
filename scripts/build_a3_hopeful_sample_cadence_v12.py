"""S12: end the complete continuation with the sample's hopeful cadence.

The cadence is derived from the user's sample transcription. Its final G#
minor-to-G# major third shift is retained; melody and voicing are newly written.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path

import mido
import numpy as np
import pretty_midi
import soundfile as sf

import build_a3_melody_development_v10 as common
import build_a3_thematic_coda as audio

ROOT=Path(__file__).resolve().parents[1]
SOURCE_DIR=ROOT/'work/symbolic-model-benchmark/aria-a3-suno-reference-v11'
SOURCE_MIDI=SOURCE_DIR/'A3-S11-melody-development-full.mid'
SOURCE_WAV=SOURCE_DIR/'A3-S11-melody-development-full.wav'
SAMPLE_MIDI=ROOT/'work/cross-work-value-F3-B/transcription/unnamed/transcription.mid'
SAMPLE_WAV=ROOT/'work/cross-work-value-F3-B/transcription/unnamed/decoded.wav'
GRID_FILE=ROOT/'work/symbolic-model-benchmark/aria-a3-shared-pulse-v9/analysis.json'
OUT=ROOT/'work/symbolic-model-benchmark/aria-a3-hopeful-sample-cadence-v12'


def sample_note(notes,time,pitch,tolerance=.09):
    note=min((n for n in notes if n.pitch==pitch),key=lambda n:abs(n.start-time))
    assert abs(note.start-time)<tolerance
    return dict(time=note.start,pitch=note.pitch,end=note.end,velocity=note.velocity)


def analyze_sample_cadence():
    pm=pretty_midi.PrettyMIDI(str(SAMPLE_MIDI))
    notes=[n for inst in pm.instruments for n in inst.notes]
    # Harmonic labels are candidates grounded in the listed attacks; the
    # user's affect description (hopeful) is authoritative for this edit.
    chords=[
        dict(symbol='B',start=40.503,evidence=[(40.503,47),(40.697,51),(40.932,54)]),
        dict(symbol='C#m/G#',start=41.593,evidence=[(41.593,44),(41.810,49),(42.017,52),(42.248,56)]),
        dict(symbol='F#',start=42.646,evidence=[(42.646,42),(42.874,49),(43.087,54),(43.295,58)]),
        dict(symbol='G#m',start=44.015,evidence=[(44.015,44),(44.271,51),(44.543,56),(44.015,71)]),
        dict(symbol='G#',start=45.262,evidence=[(45.262,51),(45.570,44),(45.632,48),(45.691,68)]),
    ]
    for chord in chords:
        chord['notes']=[sample_note(notes,t,p) for t,p in chord.pop('evidence')]
        chord['pitch_classes']=sorted({n['pitch']%12 for n in chord['notes']})
    assert chords[-2]['pitch_classes']==[3,8,11]  # D#, G#, B
    assert chords[-1]['pitch_classes']==[0,3,8]   # B#, D#, G#
    return dict(
        status='candidate_harmony_from_automatic_transcription_with_user_confirmed_affect',
        source_midi_sha256=audio.sha256(SAMPLE_MIDI),
        progression=[c['symbol'] for c in chords],chords=chords,
        hopeful_device='final G# minor becomes G# major by raising B to B# (C), while retaining G# and D#',
        adaptation='Use the five-chord progression at the end of the complete continuation; write new voicings and melody.',
        limitation='Chord labels derive from automatic transcription; user listening remains the musical acceptance test.')


def copy_prefix(mid,cut):
    events=[]; active=Counter(); absolute=0; order=-1_000_000
    for msg in mid.tracks[0]:
        absolute+=msg.time
        if msg.type=='end_of_track':continue
        on=msg.type=='note_on' and msg.velocity>0
        off=msg.type=='note_off' or (msg.type=='note_on' and msg.velocity==0)
        key=(getattr(msg,'channel',0),getattr(msg,'note',-1))
        keep=absolute<cut
        if absolute<cut and on:active[key]+=1
        elif off and active[key]>0:active[key]-=1;keep=True
        if keep:
            clone=copy.copy(msg);clone.time=0;events.append((absolute,order,clone));order+=1
    assert not any(active.values())
    return events


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    cadence=analyze_sample_cadence()
    audit=json.loads(GRID_FILE.read_text(encoding='utf-8'))
    grid=list(audit['target_grid_seconds'])
    # Extend one further rallentando cycle for the G#-major light at the end.
    phase=np.array(audit['cycles'][4]['phases'])
    start=grid[-1]; final_length=1.78
    grid.extend((start+phase[1:]*final_length).tolist())
    grid.append(start+final_length)
    def t(pos):return float(np.interp(pos,np.arange(len(grid)),grid))

    cut=round(t(30)*1000)
    source=mido.MidiFile(str(SOURCE_MIDI))
    events=copy_prefix(source,cut)
    order=110000
    # Five full cycles reproduce the sample's harmonic function, using new
    # open voicings. The last cycle changes only the third: B -> B# (C).
    harmony=[
        [35,42,47,54,59,63],  # B(add open fifth)
        [44,49,52,56,61,59],  # C#m/G#
        [42,49,54,58,61,66],  # F#
        [44,51,56,59,63,68],  # G#m
        [44,51,56,60,63,68],  # G# major; C is B#
    ]
    ledger=[]
    for cell,pitches in enumerate(harmony,5):
        for slot,pitch in enumerate(pitches):
            pos=cell*6+slot
            endpos=cell*6+6 if slot<3 else min(pos+2,cell*6+6)
            end=t(endpos)-.025
            if cell==9:end=t(60)+1.8
            velocity=max(32,[48,39,42,45,47,41][slot]-(cell-5)*2)
            order=audio.add_note(events,round(t(pos)*1000),pitch,round((end-t(pos))*1000),velocity,order)
            ledger.append(dict(role='harmony',symbol=cadence['progression'][cell-5],cycle=cell,slot=slot,
                               time=t(pos),end=end,pitch=pitch,velocity=velocity))

    # Preserve the Suno-informed second crest; cadence answers it with a new
    # sample-rhythm phrase and spells the last G# major G#-D#-B#-G#.
    melody=[
        (30,85,4,69),(34,83,2,64),                    # B: C#6 -> B5
        (36,83,3,65),(39,80,1,62),(40,76,2,59),       # C#m/G#
        (42,82,3,65),(45,83,1,63),(46,82,2,60),       # F# answering rise
        (48,80,3,62),(51,82,1,60),(52,83,2,58),       # G#m hopeful lift
        (54,80,3,58),(57,75,1,55),(58,72,2,54),       # G#: G# D# B#
        (60,68,0,52),                                 # final G# resonance
    ]
    melody_ledger=[]
    for index,(pos,pitch,length,velocity) in enumerate(melody):
        start_time=t(pos)
        end=t(pos+length)-.035 if length else t(60)+3.0
        order=audio.add_note(events,round(start_time*1000),pitch,round((end-start_time)*1000),velocity,order)
        melody_ledger.append(dict(role='melody',position=pos,time=start_time,end=end,pitch=pitch,velocity=velocity))
    assert all(a['end']<=b['time'] for a,b in zip(melody_ledger,melody_ledger[1:]))

    events.sort(key=lambda row:(row[0],row[1]))
    result=mido.MidiFile(type=0,ticks_per_beat=source.ticks_per_beat)
    track=mido.MidiTrack();result.tracks.append(track);previous=0
    for tick,_,msg in events:
        msg=copy.copy(msg);msg.time=tick-previous;track.append(msg);previous=tick
    track.append(mido.MetaMessage('end_of_track',time=500))
    midi=OUT/'A3-S12-hopeful-sample-cadence-full.mid';result.save(midi)
    full=OUT/'A3-S12-hopeful-sample-cadence-full.wav';audio.render(midi,full)

    prefix_seconds=cut/1000
    exact=audio.read_prefix(SOURCE_WAV,prefix_seconds)==audio.read_prefix(full,prefix_seconds)
    assert exact
    checks=audio.validate_midi(midi)
    assert checks['unmatched_note_offs']==checks['active_notes_at_end']==0
    files=[midi,full]
    gain=json.loads((SOURCE_DIR/'manifest.json').read_text())['audition_gain']
    for label,path in [('S11',SOURCE_WAV),('S12',full)]:
        context=OUT/f'A3-{label}-context-from-145s.wav'
        ending=OUT/f'A3-{label}-ending-from-163s.wav'
        audio.crop(path,context,145,None);audio.crop(path,ending,163,None)
        for p in (context,ending):
            x,sr=sf.read(p,always_2d=True);assert float(np.max(abs(x)))*gain<.95
            sf.write(p,x*gain,sr,subtype='PCM_16');files.append(p)
    sample_ref=OUT/'sample-original-ending-39s.wav'
    x,sr=sf.read(SAMPLE_WAV,always_2d=True);x=x[round(39*sr):]
    target_rms=audio.wav_stats(OUT/'A3-S12-ending-from-163s.wav')['rms']
    ref_gain=min(target_rms/float(np.sqrt(np.mean(x*x))),.9/float(np.max(abs(x))))
    sf.write(sample_ref,x*ref_gain,sr,subtype='PCM_16');files.append(sample_ref)

    manifest=dict(status='awaiting_user_listening_not_adopted',
        user_intent='complete continuation must end hopefully using the sample ending chords',
        sample_cadence=cadence,source_s11_sha256=audio.sha256(SOURCE_MIDI),
        source_prefix_pcm_exact_before_seconds=prefix_seconds,source_prefix_pcm_exact=exact,
        changed_from_full_track_seconds=prefix_seconds,
        progression_used=cadence['progression'],final_minor_to_major_third=True,
        suno_reference_scope='two-stage melodic arc and diminuendo only; harmony comes from sample',
        harmony_ledger=ledger,melody_ledger=melody_ledger,
        audition_gain=gain,comparison_same_gain=True,midi_validation=checks,
        limitations=['Sample chord labels are transcription-derived candidates.',
                     'Hopeful affect is a user requirement; S12 still requires listening acceptance.'],
        files={p.name:dict(sha256=audio.sha256(p),**(audio.wav_stats(p) if p.suffix=='.wav' else {})) for p in files})
    assert all(v.get('peak',.1)<.95 for v in manifest['files'].values())
    (OUT/'sample-cadence-analysis.json').write_text(json.dumps(cadence,ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in manifest.items() if k not in ('harmony_ledger','melody_ledger','files','sample_cadence')},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
