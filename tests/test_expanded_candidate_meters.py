from pathlib import Path
from fractions import Fraction
from hashlib import sha256
import xml.etree.ElementTree as ET

import mido
import numpy as np
import pytest
import soundfile as sf

from piano_assistant import candidate_beat_review as beat, duet_review, jianpu_score, jianpu_melody

SETS=[
 (2,2,(1,1),'half',60,2.,(2,1),4),
 (5,4,(1,1,1,1,1),'quarter',120,1.,(2,1,1,1,1),5),
 (5,8,(2,3),'eighth',240,.5,(2,0,1,0,0),2.5),
 (5,8,(3,2),'eighth',240,.5,(2,0,0,1,0),2.5),
 (7,8,(2,2,3),'eighth',240,.5,(2,0,1,0,1,0,0),3.5),
 (7,8,(2,3,2),'eighth',240,.5,(2,0,1,0,0,1,0),3.5),
 (7,8,(3,2,2),'eighth',240,.5,(2,0,0,1,0,1,0),3.5),
 (6,8,(3,3),'dotted-quarter',80,1.5,(2,1),3),
 (3,4,(1,1,1),'quarter',120,1.,(2,1,1),3),
]

@pytest.mark.parametrize('n,d,groups,unit,bpm,spacing,accents,bar',SETS)
def test_expanded_meter_clock_score_click_midi(tmp_path,n,d,groups,unit,bpm,spacing,accents,bar):
    rate=16000
    clip=tmp_path/'candidate.wav';sf.write(clip,np.zeros(round(bar*rate),dtype=np.float32),rate)
    row=dict(id=sha256(clip.read_bytes()).hexdigest(),duration=float(bar),path=str(clip))
    settings=dict(meter=n,denominator=d,grouping=list(groups),tap_unit=unit,bpm=bpm,first=0.,pickup=0,confirmed=True)
    doc=beat.timing(row,settings)
    assert doc['clock']['denominator']==d and doc['clock']['grouping']==list(groups)
    assert len(doc['beats'])==int(2*bar)+1 and np.diff(doc['beats'])==pytest.approx(.5)
    assert beat.click_pattern(n,unit,d,list(groups))==(spacing,accents)
    beat.render_review(row,settings,(tmp_path/'dry.wav',tmp_path/'clicks.wav'))
    clicks,_=sf.read(tmp_path/'clicks.wav')
    peak = [np.max(np.abs(clicks[round(i*spacing*.5*rate):round(i*spacing*.5*rate)+500])) for i in range(len(accents))]
    assert peak==pytest.approx([(.047,.088,.145)[a] for a in accents],abs=.014)
    notes=[dict(id=str(i),pitch=66+i%4,start=i*.25,end=(i+1)*.25,velocity=70) for i in range(int(bar*4))]
    doc['title']='Meter trial'
    generated=duet_review.engrave('Violin',notes,[],doc,tmp_path)
    xml=generated.getroot()
    assert len(xml.findall('.//measure'))==2
    assert [(int(t.findtext('beats')),int(t.findtext('beat-type'))) for t in xml.findall('.//attributes/time')]==[(n,d)]
    assert all(float(s.get('tempo'))==pytest.approx(120) for s in xml.findall('.//sound[@tempo]'))
    met=xml.find('.//metronome')
    assert met.findtext('beat-unit')==('half' if d==2 else 'eighth' if len(set(groups))>1 else 'quarter')
    assert (met.find('beat-unit-dot') is not None)==(n==6 and d==8)
    if len(set(groups))>1:
        hint='+'.join(map(str,groups))
        assert xml.findtext('.//miscellaneous-field[@name="meter-grouping"]')==hint
        assert any(z.text==hint for z in xml.findall('.//direction-type/words'))
        # Raw written beam branches match note group order, not only time signature.
        one=xml.findall('.//part/measure')[0]
        levels=[x.findtext("beam[@number='1']") for x in one.findall('note[pitch]')]
        assert levels==[level for group in groups for level in ['begin']+['continue']*(group-2)+['end']]
        jp=jianpu_score.build(ET.tostring(xml,encoding='utf-8'))
        assert hint.encode() in jp.svg
    midi=mido.MidiFile(ticks_per_beat=960)
    midi.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=500000),mido.MetaMessage('time_signature',numerator=4,denominator=4)]))
    midi.tracks.append(mido.MidiTrack([mido.Message('note_on',note=64,velocity=72),mido.Message('note_off',note=64,velocity=0,time=960)]))
    path=tmp_path/'score.mid';midi.save(path)
    duet_review.label_midi(path,'Violin',bar*2,labels=['solo'],meter_doc=doc)
    actual=mido.MidiFile(path)
    meter=next(x for x in actual.tracks[0] if x.type=='time_signature')
    assert (meter.numerator,meter.denominator)==(n,d)
    assert meter.clocks_per_click==round(24*spacing)
    assert [m.type for m in actual.tracks[1]]==['track_name','note_on','note_off','end_of_track']
    assert next(m for m in actual.tracks[1] if m.type=='note_off').time==960
    if len(set(groups))>1:
        assert next(x for x in actual.tracks[0] if x.type=='marker').text==f'Beat grouping: {hint} (eighth notes)'

def test_meter_group_and_pickup_validation():
    row=dict(id='a',duration=8.)
    good=dict(meter=5,denominator=8,grouping=[3,2],tap_unit='eighth',bpm=240,first=.25,pickup=1)
    a=beat.timing(row,good)
    assert a['beats'][0]==0 and a['clock']['pickup']==1
    with pytest.raises(ValueError,match='grouping'):beat.timing(row,dict(good,grouping=[2,2]))
    with pytest.raises(ValueError,match='tap unit'):beat.timing(row,dict(good,tap_unit='dotted-quarter'))
    with pytest.raises(ValueError,match='meter'):beat.timing(row,dict(good,denominator=16))
    with pytest.raises(ValueError,match='meter'):beat.timing(row,dict(good,meter=13))
