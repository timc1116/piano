"""Read-only source inspection and controlled local preset response probes.

Publishes new evidence files, never changes the baseline or source performance.
"""
import argparse
import io
import json
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import mido
import numpy as np
import soundfile as sf
from piano_assistant.climax_midi import canonical,digest,atomic_create
from piano_assistant.climax_render import resolve_tools,run_process
from piano_assistant.harmonic_windows import candidates,_pedal_releases


def inspect(doc):
    piece=doc['source']['piece']
    lo,hi=doc['selection']['context_start'],doc['selection']['context_end']
    notes=[n for n in piece['notes'] if n['start']<hi and n['end']>lo]
    # Lowest-register *new bass* attacks: excludes repeated arpeggio tones above
    # MIDI 47. Not a claim that every attack below this cutoff changes harmony.
    anchors=[lo]+[n['start'] for n in notes if n['pitch']<=47 and n['start']>lo]+[hi]
    anchors=sorted(set(anchors))
    groups=[]
    for t in anchors:
        if groups and t-groups[-1]<.15:
            continue
        groups.append(t)
    releases=_pedal_releases(piece)
    spans=[]
    for a,b in zip(groups,groups[1:]):
        attacks=[n for n in notes if a<=n['start']<b]
        bass=sorted((n for n in attacks if n['pitch']<64),key=lambda n:n['start'])
        # Bass and broken-chord succession dominate, not high passing figures.
        options=candidates(bass)
        options.sort(key=lambda c:(len(c['extra_pitch_classes']),len(c['chord_pitch_classes'])))
        spans.append(dict(start=a,end=b,bass_notes=[dict(id=n['id'],pitch=n['pitch'],time=n['start']) for n in bass],
            candidates=options[:6],confidence=None,status='unconfirmed_bass_span',
            short_upper_events=[n['id'] for n in attacks if n['pitch']>=64 and n['end']-n['start']<.15],
            short_event_meaning='possible passing/ornament/transcription release; not classified from duration alone',
            pedal_carry_ids=[n['id'] for n in notes if n['end']<=a<releases[n['id']]],
            uncertainty='bass change is evidence, not automatic harmonic confirmation'))
    return dict(source_midi_sha256=doc['source']['midi_sha256'],scope=doc['selection'],
        timing=dict(meter=piece.get('meter'),tempo=piece.get('tempo'),confirmed_grid=piece.get('time_grid'),
                    bars=None,beats=None,reason='No confirmed grid in this source; MIDI encoding tempo is not musical BPM'),
        melody=dict(status='unknown',confirmed_ids=[],policy='No highest-note melody or density-to-emotion inference'),
        harmonic_spans=spans,phrase_boundaries=dict(status='pending_manual_review',
            candidates=[dict(time=30.33,reason='renewed low C# and registral reset'),
                        dict(time=32.96,reason='B/D#/F# co-onset and sustained upper structure'),
                        dict(time=34.28,reason='new G# bass after B/F# span'),
                        dict(time=39.42,reason='sparser C#/F# gesture near selection end')]),
        apex=dict(status='pending_user_confirmation',choices=[32.96,35.17]),
        previous_generator=doc['generator'],old_notes=sum(len(t['notes']) for t in doc['tracks']),
        old_cc=sum(len(t['controllers']) for t in doc['tracks']))


def stimulus(velocity=60,expression=100,mode='hold',modulation=0,release=64,program=48,pitch=64):
    midi=mido.MidiFile(ticks_per_beat=1000)
    track=mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=1000000),
        mido.Message('control_change',control=0,value=0),mido.Message('control_change',control=32,value=0),
        mido.Message('program_change',program=program),mido.Message('control_change',control=7,value=100),
        mido.Message('control_change',control=10,value=64),mido.Message('control_change',control=11,value=expression),
        mido.Message('control_change',control=1,value=modulation),
        mido.Message('control_change',control=72,value=release)])
    spans=[(0.,2.,pitch)] if mode=='hold' else [(0.,1.10 if mode=='overlap' else 1.,pitch),(1.,2.,pitch+2)]
    events=[]
    for a,b,p in spans:
        events.extend([(round(a*1000),1,mido.Message('note_on',note=p,velocity=velocity)),
                       (round(b*1000),0,mido.Message('note_off',note=p))])
    t=0
    for tick,_,msg in sorted(events,key=lambda e:(e[0],e[1])):
        track.append(msg.copy(time=tick-t));t=tick
    track.append(mido.MetaMessage('end_of_track',time=4000-t))
    midi.tracks=[track]
    stream=io.BytesIO();midi.save(file=stream)
    return stream.getvalue()


def probe(folder,program=48,pitch=64):
    exe,font=resolve_tools()
    folder.mkdir()
    cases={'velocity40':dict(velocity=40),'velocity80':dict(velocity=80),
           'cc11_40':dict(expression=40),'cc11_100':dict(expression=100),
           'held':{},'reattack':dict(mode='reattack'),'overlap100ms':dict(mode='overlap'),
           'cc1_127':dict(modulation=127),'release40':dict(release=40),
           'held_repeat':{}}
    result={}
    audio={}
    for name,kwargs in cases.items():
        path=folder/(name+'.mid');path.write_bytes(stimulus(program=program,pitch=pitch,**kwargs))
        wav=folder/(name+'.wav')
        run_process([exe,'-ni','-q','-R','0','-C','0','-g','0.65','-r','44100','-F',wav,font,path])
        value,rate=sf.read(wav,always_2d=True)
        audio[name]=value
        # Envelope windows measure actual preset attack and release, not a
        # generic claim about all GM strings. No normalization before measurement.
        mono=np.mean(value**2,axis=1)
        envelope=np.sqrt(np.array([np.mean(mono[i:i+441]) for i in range(0,len(mono),441)]))
        sustain=float(np.sqrt(np.mean(value[22050:39690]**2)))
        reached=np.where(envelope[:100]>=sustain*.9)[0]
        tail=np.where(envelope[200:]>=max(1e-8,sustain*.001))[0]
        result[name]=dict(rms_0p5_to_0p9=sustain,peak=float(np.max(np.abs(value))),
            attack_to_90pct_sustain_seconds=float(reached[0]*.01) if len(reached) else None,
            release_above_minus60db_seconds=float(tail[-1]*.01) if len(tail) else 0,
            midi_sha256=digest(path.read_bytes()),wav_sha256=digest(wav.read_bytes()))
    a,b=audio['held'],audio['cc1_127']
    length=min(len(a),len(b))
    result['cc1_difference_rms']=float(np.sqrt(np.mean((a[:length]-b[:length])**2)))
    result['velocity80_over40_rms_db']=float(20*np.log10(result['velocity80']['rms_0p5_to_0p9']/result['velocity40']['rms_0p5_to_0p9']))
    result['cc11_100_over40_rms_db']=float(20*np.log10(result['cc11_100']['rms_0p5_to_0p9']/result['cc11_40']['rms_0p5_to_0p9']))
    result['scope']=f'program{program}/bank0/pitch{pitch}, same local preset; RMS amplitude response only, no proven dynamic layers or true legato'
    result['unverified']=['keyswitch','bowing','real legato transition samples','velocity timbral layers']
    result['synth_sha256']=digest(exe.read_bytes());result['soundfont_sha256']=digest(font.read_bytes())
    atomic_create(folder/'response.json',canonical(result))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('baseline');p.add_argument('--out',required=True);p.add_argument('--probe',action='store_true')
    args=p.parse_args();folder=Path(args.out);folder.mkdir(parents=True,exist_ok=True)
    doc=json.loads(Path(args.baseline).read_text('utf8'))
    atomic_create(folder/'music-evidence.json',canonical(inspect(doc)))
    if args.probe:
        print(json.dumps(probe(folder/'preset-probe'),ensure_ascii=True))
