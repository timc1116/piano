"""S9: source-measured six-slot cycles, shared by both hands.

The six-slot accompaniment period is an analysis hypothesis, not a confirmed
3/4 or 6/8 signature. No listening or automatic musical acceptance is claimed.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import mido
import numpy as np
import pretty_midi
import soundfile as sf
from scipy.signal import find_peaks, stft

import build_a3_literal_sample_coda as prefix
import build_a3_thematic_coda as render

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/symbolic-model-benchmark/aria-a3-shared-pulse-v9'
SAMPLE = prefix.SAMPLE_MIDI
BRIDGE = prefix.SOURCE


def note_at(notes, time, pitch=None):
    eligible = [n for n in notes if pitch is None or n.pitch == pitch]
    note = min(eligible, key=lambda n: abs(n.start-time))
    assert abs(note.start-time) < .035, (time, pitch, note.start)
    return note


def analyze():
    sample = pretty_midi.PrettyMIDI(str(SAMPLE))
    notes = [n for inst in sample.instruments for n in inst.notes]
    # Full, independently observable six-attack accompaniment cycles.
    annotations = [
        (26.407, 44, 27.694, 45, [44, 51, 56, 59, 63, 59]),
        (27.694, 45, 28.992, 44, [45, 52, 57, 49, 52, 57]),
        (36.859, 42, 38.207, 40, [42, 49, 54, 58, 61, 58]),
        (38.207, 40, 39.464, 37, [40, 47, 52, 56, 59, 56]),
        (44.015, 44, 45.570, 44, [44, 51, 56, 61, 68, 51]),
    ]
    cycles = []
    for start, bass, end, end_bass, pitches in annotations:
        a, b = note_at(notes,start,bass).start, note_at(notes,end,end_bass).start
        selected = []
        last = a-.02
        for slot,pitch in enumerate(pitches):
            eligible = [n for n in notes if n.pitch == pitch and a-.01 <= n.start < b-.01 and n.start > last]
            n = min(eligible, key=lambda n: abs(n.start-(a+(b-a)*slot/6)))
            selected.append(n.start)
            last = n.start+.01
        phase = (np.array(selected)-a)/(b-a)
        cycles.append(dict(start=a,end=b,duration=b-a,onsets=selected,
                           phases=phase.tolist(),pitches=pitches,
                           max_equal_slot_deviation_seconds=float(max(abs(phase-np.arange(6)/6))*(b-a))))

    bridge = pretty_midi.PrettyMIDI(str(BRIDGE))
    bn = [n for inst in bridge.instruments for n in inst.notes]
    bass = sorted([n.start for n in bn if 152 <= n.start < 161.4 and n.pitch < 45])
    # There are no extra very-low attacks inside these observed bridge cycles.
    period = float(np.median(np.diff(bass)))
    join = note_at(bn,158.690,39).start
    pickup = note_at(bn,158.260,75).start
    partial = [dict(time=n.start,pitch=n.pitch,duration=n.end-n.start,velocity=n.velocity)
               for n in bn if 158 <= n.start < join and n.pitch < 68]
    # Ordered sample ending rhythms, annotated top-line candidates. They are
    # diagnostic evidence, not a blind highest-note melody extraction.
    melodic_cells = []
    for a,b,targets in [
        (35.604,36.859,[(35.604,71),(36.423,73),(36.628,71)]),
        (36.859,38.207,[(36.878,70),(37.309,75),(37.741,70)]),
        (38.207,39.464,[(38.224,68),(38.857,70),(39.097,68)]),
    ]:
        actual=[note_at(notes,t,p) for t,p in targets]
        melodic_cells.append(dict(start=a,end=b,pitches=[n.pitch for n in actual],
            onsets=[n.start for n in actual],
            nearest_slots=[int(round((n.start-a)/(b-a)*6)) for n in actual]))

    # Audio onset evidence is supplementary: peaks are not voice or meter labels.
    wav,sr=sf.read(prefix.SAMPLE_WAV,always_2d=True)
    mono=wav.mean(axis=1)
    _,tt,zz=stft(mono,fs=sr,nperseg=1024,noverlap=804,boundary=None)
    flux=np.maximum(np.diff(np.log1p(100*np.abs(zz)),axis=1),0).sum(axis=0)
    peaks,_=find_peaks(flux,distance=max(1,round(.06*sr/220)),prominence=float(np.percentile(flux,65))*.25)
    peak_times=tt[1:][peaks]
    for c in cycles:
        c['audio_nearest_flux_peak_offsets_seconds']=[float(peak_times[np.argmin(abs(peak_times-t))]-t) for t in c['onsets']]
    return dict(meter_status='unconfirmed; six-slot performed-cycle hypothesis only',
        source_midi_sha256=render.sha256(SAMPLE),source_wav_sha256=render.sha256(prefix.SAMPLE_WAV),
        cycles=cycles,source_melody_cells=melodic_cells,
        bridge_bass_anchors=bass,bridge_cycle_period_seconds=period,
        join_seconds=join,pickup_seconds=pickup,partial_cycle_accompaniment=partial,
        limitations=['Top-line annotations have not been aurally verified.',
        'Flux peaks cannot establish meter or distinguish voices.',
        'The last source cycle includes a melody attack at slot 4 and is a rallentando timing reference.'])


def compose(audit):
    mid=mido.MidiFile(str(BRIDGE))
    assert mid.ticks_per_beat==500
    assert [m.tempo for m in mid.tracks[0] if m.type=='set_tempo']==[500000]
    events=prefix.copy_prefix_at(mid)
    # Both hands use one source-derived timing map, including slight rubato.
    normal=audit['cycles'][:4]
    normal_period=float(np.median([c['duration'] for c in normal]))
    start=audit['join_seconds']
    grid=[]
    durations=[]
    for i in range(9):
        template=normal[i%4] if i<7 else audit['cycles'][4]
        phase=np.array(template['phases'])
        length=audit['bridge_cycle_period_seconds']*(template['duration']/normal_period)
        if i==0: length=audit['bridge_cycle_period_seconds']
        grid.extend((start+phase*length).tolist())
        durations.append(length)
        start+=length
    grid.append(start)

    def t(slot):
        return float(np.interp(slot,np.arange(len(grid)),grid))

    order=70000
    # Complete the existing partial cycle; 158 s is inside it, not a downbeat.
    for n in audit['partial_cycle_accompaniment']:
        order=render.add_note(events,round(n['time']*1000),n['pitch'],round(n['duration']*1000),n['velocity'],order)
    # One new pickup occupies the preceding cycle's fourth subdivision.
    pickup=audit['pickup_seconds']
    for index,(tick,rank,message) in enumerate(events):
        if message.type in ('note_on','note_off') and message.note==71 and (message.type=='note_off' or message.velocity==0) and tick>158000:
            events[index]=(round((pickup-.025)*1000),rank,message)

    harmonies=[
        [44,51,56,59,63,59], # G#m
        [37,44,52,56,63,59], # C#m9
        [42,49,54,59,61,59], # F#sus
        [40,47,52,56,63,59], # Emaj7
        [37,44,52,56,63,59], # C#m9
        [42,49,54,59,61,58], # F#sus -> F#
        [39,47,54,59,63,59], # B/D#
        [44,51,56,59,63,59], # G#m
        [44,51,56,59,63,59], # final resonance
    ]
    for cell,pitches in enumerate(harmonies):
        for slot,pitch in enumerate(pitches):
            if cell==8 and slot in (3,5): continue
            pos=cell*6+slot
            # Carry the preceding R2 touch/overlap, with no added sustain pedal.
            endpos=cell*6+6 if slot<3 else min(pos+2,cell*6+6)
            length=max(.09,t(endpos)-t(pos)-.025)
            if cell==8: length=max(length,t(54)-t(pos)+.6)
            v=[49,39,41,45,46,40][slot]-(4 if cell>=7 else 0)
            order=render.add_note(events,round(t(pos)*1000),pitch,round(length*1000),v,order)

    # Ordered rhythmic cells from the sample are kept in order; pitches form
    # a new arch and answer. Longer notes span slots and preserve phrase phase.
    melody=[
        (0,68,4,69),(4,70,1,71),(5,71,1,72),
        (6,73,2,76),(8,71,2,72),(10,70,2,68),
        (12,68,3,69),(15,66,1,65),(16,68,4,67),
        (20,64,3.25,61),
        (26,66,1,64),(27,68,1,68),(28,70,2,71),
        (30,71,4,73),(34,70,2,67),
        (36,68,3,68),(39,70,1,66),(40,66,2,62),
        (42,68,12,65),
    ]
    order=render.add_note(events,round(pickup*1000),70,round((t(0)-pickup-.025)*1000),65,order)
    ledger=[dict(time=pickup,pitch=70,cycle=-1,slot=4,role='pickup')]
    for pos,pitch,length,v in melody:
        end=t(pos+length)-(.035 if pos<42 else -.6)
        order=render.add_note(events,round(t(pos)*1000),pitch,round((end-t(pos))*1000),v,order)
        ledger.append(dict(time=t(pos),end=end,pitch=pitch,cycle=pos//6,slot=pos%6))

    events.sort(key=lambda row:(row[0],row[1]))
    out=mido.MidiFile(type=0,ticks_per_beat=500)
    track=mido.MidiTrack();out.tracks.append(track)
    last=0
    for tick,_,msg in events:
        msg=copy.copy(msg);msg.time=tick-last;track.append(msg);last=tick
    track.append(mido.MetaMessage('end_of_track',time=500))
    midi=OUT/'A3-S9-shared-pulse-full.mid';out.save(midi)
    audit.update(target_grid_seconds=grid,target_cycle_lengths=durations,
                 new_melody=ledger,phrase_rest_slots=[23.25,26],
                 first_partial_cycle_preserved=True,
                 no_new_pedal=True,
                 melody_grid_alignment_max_error_ms=max(abs(round(t(p)*1000)/1000-t(p))*1000 for p,_,_,_ in melody))
    return midi


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    audit=analyze()
    midi=compose(audit)
    full=OUT/'A3-S9-shared-pulse-full.wav'
    render.render(midi,full)
    context=OUT/'A3-S9-context-from-145s.wav'
    focus=OUT/'A3-S9-changed-from-158s.wav'
    render.crop(full,context,145,None);render.crop(full,focus,158,None)
    reference=OUT/'sample-original-29s-to-end.wav'
    audio,sr=sf.read(prefix.SAMPLE_WAV,always_2d=True)
    sf.write(reference,audio[round(29*sr):],sr,subtype='PCM_16')
    # Audition-only common gain; the full master stays unscaled for prefix QA.
    ca,cr=sf.read(context,always_2d=True)
    audition_gain=min(.10/float(np.sqrt(np.mean(ca*ca))),.90/float(np.max(abs(ca))))
    for p in (context,focus):
        x,r=sf.read(p,always_2d=True)
        sf.write(p,x*audition_gain,r,subtype='PCM_16')
    matched=OUT/'sample-reference-level-matched.wav'
    x,r=sf.read(reference,always_2d=True)
    ref_gain=min(.10/float(np.sqrt(np.mean(x*x))),.90/float(np.max(abs(x))))
    sf.write(matched,x*ref_gain,r,subtype='PCM_16')
    checks=render.validate_midi(midi)
    assert checks['unmatched_note_offs']==checks['active_notes_at_end']==0
    exact=render.read_prefix(prefix.SOURCE_WAV,158)==render.read_prefix(full,158)
    assert exact
    files=[midi,full,context,focus,reference,matched]
    manifest=dict(status='awaiting_user_listening_not_adopted',
        method='sample-derived six-slot map shared by melody and accompaniment; ordered rhythmic cells, newly composed pitch line',
        prefix_audio_exact_before_158s=exact,midi_validation=checks,
        end_includes_natural_release=True,
        audition_gain=audition_gain,reference_gain=ref_gain,
        audition_context_change_begins_at_seconds=13.0,
        limitations=audit['limitations'],
        files={p.name:dict(sha256=render.sha256(p),**(render.wav_stats(p) if p.suffix=='.wav' else {})) for p in files})
    for name,data in [('analysis.json',audit),('manifest.json',manifest)]:
        (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))
    print('source slot groups:',[c['nearest_slots'] for c in audit['source_melody_cells']])
    print('source cycle lengths:',[round(c['duration'],3) for c in audit['cycles']])
    print('audio peak offsets:',[round(float(np.median(np.abs(c['audio_nearest_flux_peak_offsets_seconds']))),3) for c in audit['cycles']])


if __name__=='__main__':main()
