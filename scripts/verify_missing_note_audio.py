"""Summarize local loopback controls and user-marked note evidence; never edit the archive."""
import json
from pathlib import Path
import sys

import numpy as np
from scipy.io import wavfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from piano_assistant import project_store as store
from piano_assistant.model import sha256,write_json
from piano_assistant.review_marks import marks_state
from piano_assistant.midi_output import schedule


def read(path):
    rate,data=wavfile.read(path)
    return rate,data.mean(axis=1)


def offset(rate,data,first_note):
    window=round(rate*.01)
    envelope=np.sqrt(np.mean(data[:len(data)//window*window].reshape(-1,window)**2,axis=1))
    return float(np.flatnonzero(envelope>.003)[0]*.01-first_note)


def band_amplitudes(rate,data,start,duration,pitch):
    x=data[round(start*rate):round((start+duration)*rate)]
    spec=np.abs(np.fft.rfft(x*np.hanning(len(x))))
    freq=np.fft.rfftfreq(len(x),1/rate)
    fundamental=440*2**((pitch-69)/12)
    return [float(np.max(spec[np.abs(freq-fundamental*k)<10])) for k in (1,2,3)]


def run(project,folder):
    before=sha256(project)
    piece=store.read_version(project)
    marks=marks_state(piece)
    assert marks['status']=='located' and len(marks['marks'])==5
    waves={name:read(folder/(name+'.wav')) for name in
           ('before','cs327-direct','omitted-direct','dense-control','dense-direct')}
    offsets={name:offset(*waves[name],min(n['start'] for n in piece['notes']))
             for name in ('before','cs327-direct','omitted-direct')}
    events,_=schedule(folder/'before.mid')
    rows=[]
    for mark in marks['marks']:
        note=next(n for n in piece['notes'] if n['id']==mark['note_ids'][0])
        assert any(abs(t-note['start'])<=.001 and data==bytes([0x90,note['pitch'],note['velocity']]) for t,data in events)
        duration=min(.3,(note['end']-note['start'])*.65)
        amps={name:band_amplitudes(*waves[name],note['start']+offsets[name]+.035,duration,note['pitch'])
              for name in offsets}
        rows.append(dict(note=note,mark=mark,encoded_note_on_present=True,band_amplitudes=amps,
                         direct_to_omitted_fundamental_ratio=amps['cs327-direct'][0]/max(amps['omitted-direct'][0],1e-8)))
    controls={}
    for name in ('dense-control','dense-direct'):
        rate,data=waves[name]
        # The 2.5-second isolated C reference identifies the endpoint latency in
        # both recordings even when MCI completely drops the first dense chord.
        window=round(rate*.01)
        rms=np.sqrt(np.mean(data[:len(data)//window*window].reshape(-1,window)**2,axis=1))
        start=int(2.5/.01)
        latency=float((start+np.flatnonzero(rms[start:int(4/.01)]>.003)[0])*.01-2.5)
        metrics=[]
        for t in (.5,8.5,10.5):
            x=data[round((t+latency+.1)*rate):round((t+latency+.4)*rate)]
            metrics.append(dict(start=t,rms=float(np.sqrt(np.mean(x*x))),
                fundamentals=[band_amplitudes(rate,data,t+latency+.1,.3,p)[0] for p in (60,64,67)]))
        controls[name]=dict(latency=latency,chords=metrics)
    assert controls['dense-control']['chords'][0]['rms']==0
    assert controls['dense-control']['chords'][1]['rms']==0
    assert all(c['rms']>.005 and min(c['fundamentals'])>10 for c in controls['dense-direct']['chords'])
    assert sha256(project)==before
    result=dict(project=str(project.resolve()),project_sha256=before,version=piece['version_id'],
        marks_preserved=True,source_unchanged_during_verification=True,offsets=offsets,
        marked_notes=rows,controls=controls,
        limitation='Loopback captures the default output mix; spectral energy is not user listening acceptance. '
                   'Latency estimated from first note; overlapping harmonics and reverb remain.')
    write_json(folder/'audio-verification.json',result)
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
