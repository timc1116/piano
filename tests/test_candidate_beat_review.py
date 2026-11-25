from pathlib import Path
from hashlib import sha256
import xml.etree.ElementTree as ET

import numpy as np
import soundfile as sf
import pytest

from piano_assistant import candidate_beat_review as beat, candidate_score as score, duet_review as duet
from test_candidate_score import profile


def example(tmp, *, weak=False):
    rate=22050
    length=20
    x=np.zeros(rate*length,dtype=np.float32)
    if not weak:
        pulse=np.sin(2*np.pi*850*np.arange(900)/rate)*np.exp(-150*np.arange(900)/rate)
        for b in range(38):
            onset=round((.15+b*.5)*rate)
            x[onset:onset+len(pulse)] += (.9 if b%4==0 else .45)*pulse
    path=tmp/("quiet.wav" if weak else "rhythmic.wav")
    sf.write(path,x,rate)
    return dict(id=sha256(path.read_bytes()).hexdigest(),path=str(path),duration=length)


def test_runs_existing_local_detector_on_exact_mix(tmp_path):
    row=example(tmp_path)
    result=beat.detect(row)
    assert result["status"]=="candidate",result
    assert abs(result["bpm"]-120)<3
    assert "meter" not in result and "first" not in result
    quiet=example(tmp_path,weak=True)
    assert beat.detect(quiet)==dict(bpm=None,pulse=None,status="weak")
    with pytest.raises(ValueError):
        beat.detect(dict(row,id="0"*64))


def test_same_start_and_level_preview(tmp_path):
    row=example(tmp_path)
    pair=[tmp_path/"dry.wav",tmp_path/"wet.wav"]
    length,start=beat.render_review(row,dict(bpm=120,meter=3,first=1.15,pickup=2),pair)
    assert length==pytest.approx(12) and start==pytest.approx(.15,abs=1/22050)
    dry,sr=sf.read(pair[0]);wet,_=sf.read(pair[1])
    assert len(dry)==len(wet)
    assert np.any(np.abs(dry-wet)>0.01)
    assert np.array_equal(dry[5000:6000],wet[5000:6000])


def test_reviewed_pickup_and_fractional_end_export(profile,tmp_path,monkeypatch):
    source,row=profile
    source["tracks"]=source["tracks"][:2]
    guided=beat.timing(row,dict(bpm=120,first=1.25,meter=3,pickup=2))
    assert guided["beats"][0]==.25 and guided["beats"][-1]==4
    assert guided["clock"]["tail"]==.5
    doc=score.bind_tracks(dict(source,**{k:v for k,v in guided.items() if k not in ("candidate","song")}),row,tmp_path)
    assert doc["clock"]["pickup"]==2 and doc["clock"]["first"]==1.25
    monkeypatch.setattr(duet,"render_musicxml",lambda p:[p])
    monkeypatch.setattr(duet,"run_process",lambda args:Path(args[2]).write_bytes(b"offline renderer"))
    checked=[]
    monkeypatch.setattr(duet,"label_midi",lambda path,key,quarters,labels,**opts:checked.append(quarters))
    pages,issues=duet.generate(doc,tmp_path/"scores")
    assert len(pages)==3 and all(q==7.5 for q in checked)
    xml=ET.parse(pages["Ensemble"][0])
    for part in xml.findall("part"):
        assert part.findtext("measure/attributes/time/beats")=="3"
        assert part.findall("measure")[0].get("implicit")=="yes"
        assert part.findall("measure")[-1].get("implicit")=="yes"
    plain=beat.timing(row,dict(bpm=120,first=0.,meter=4,pickup=0))
    assert plain["beats"]==[i*.5 for i in range(9)]
    with pytest.raises(ValueError):
        score.bind_tracks(dict(source,clock={**doc["clock"],"tail":1}),row,tmp_path)


def test_guard_leading_audio(tmp_path):
    row=example(tmp_path)
    beat.leading_guard(Path(row["path"]),.12)
    with pytest.raises(ValueError,match="before reviewed"):
        beat.leading_guard(Path(row["path"]),.35)



def test_nonbinary_tail_notation_keeps_prior_beats_and_ends(tmp_path):
    from piano_assistant.musicxml_io import DIVISIONS, read_musicxml_structure
    from piano_assistant.time_grid import TimeGrid

    # The final 0.8018375 quarter is about 770 ticks, off the notation grid.
    beats=[0., .5, 1., 1.5, 1.90091875]
    doc=dict(title='Tail',meter=3,beats=beats,clock=dict(pickup=0,tail=.8018375))
    events,pedals=duet.piano_notation_events(([(1.25, beats[-1], 60, 80)],
                          [(1.25,127),(beats[-1],0)]),0.,beats[-1])
    path=tmp_path/'Keyboard.musicxml'
    xml=duet.engrave('Keyboard',events,pedals,doc,tmp_path)
    notes=read_musicxml_structure(path)['notes']
    assert len(notes)==1 and notes[0]['segments']>1
    assert len(xml.findall('.//pedal'))==2
    assert xml.findall('part/measure')[-1].get('implicit')=='yes'
    tempo={}; absolute=0
    for bar in xml.findall('part/measure'):
        cursor=farthest=0
        for event in bar:
            if event.tag=='forward':
                cursor+=int(event.findtext('duration'))
            elif event.tag=='backup':
                cursor-=int(event.findtext('duration'))
            elif event.tag=='note' and event.find('chord') is None:
                cursor+=int(event.findtext('duration'))
            elif event.tag=='direction' and event.find('sound') is not None:
                sound=event.find('sound')
                if 'tempo' in sound.attrib:
                    tempo[(absolute+cursor)/DIVISIONS]=float(sound.get('tempo'))
            farthest=max(cursor,farthest)
        absolute+=farthest
    clock=TimeGrid(dict(version='1',status='candidate',origin_seconds=0,pickup_quarters=0,
                meter_map=[dict(bar=1,numerator=3,denominator=4)],
                tempo_map=[dict(beat=q,bpm=bpm) for q,bpm in sorted(tempo.items())]),allow_candidate=True)
    assert absolute==3*960+765
    assert [clock.beat_to_seconds(i) for i in range(4)]==pytest.approx(beats[:-1])
    assert clock.beat_to_seconds(absolute/DIVISIONS)==pytest.approx(beats[-1])
    assert doc['clock']['tail']==.8018375

def test_compound_clock_clicks_and_export(profile,tmp_path,monkeypatch):
    source,row=profile
    source["tracks"]=source["tracks"][:2]
    dotted=dict(bpm=60,meter=6,first=0,pickup=0)
    eighth=dict(bpm=180,meter=6,first=0,pickup=0,tap_unit="eighth")
    simple=dict(bpm=90,meter=3,first=0,pickup=0)
    clocks=[beat.timing(row,x) for x in (dotted,eighth,simple)]
    assert clocks[0]["beats"]==clocks[1]["beats"]==clocks[2]["beats"]
    assert clocks[0]["beats"][::3]==[0,2,4]
    assert clocks[0]["clock"]["tap_unit"]=="dotted-quarter"
    assert clocks[1]["clock"]["tap_unit"]=="eighth"
    assert clocks[2]["clock"]["tap_unit"]=='quarter' and clocks[2]["clock"]["denominator"]==4
    for options,expect in [
       (dotted,[0,1,2,3]),(eighth,[i/3 for i in range(12)]),(simple,[i*2/3 for i in range(6)])]:
        paths=[tmp_path/"dry.wav",tmp_path/"wet.wav"]
        assert beat.render_review(row,options,paths)==(4,0)
        dry,sr=sf.read(paths[0]); wet,_=sf.read(paths[1])
        active=(abs(dry-wet)>.005)
        onsets=np.flatnonzero(active & ~np.r_[False,active[:-1]])
        clicks=[]
        for on in onsets:
            if not clicks or on/sr-clicks[-1]>.06:
                clicks.append(on/sr)
        assert clicks==pytest.approx(expect,abs=.004)
        amps=[max(abs(dry[round(t*sr):round((t+.01)*sr)]-wet[round(t*sr):round((t+.01)*sr)])) for t in expect]
        assert amps[0]>amps[-1]
        if options is eighth:
            assert amps[3]>amps[1] and amps[0]>amps[3]
    doc=score.bind_tracks(dict(source,**clocks[0]),row,tmp_path)
    output=tmp_path/"compound"
    monkeypatch.setattr(duet,"render_musicxml",lambda p:[p])
    monkeypatch.setattr(duet,"run_process",lambda args:Path(args[2]).write_bytes(b"offline preview stub"))
    monkeypatch.setattr(duet,"label_midi",lambda *_args,**_kwargs:None)
    pages,issues=duet.generate(doc,output)
    assert len(pages)==3 and not issues
    root=ET.parse(pages["Ensemble"][0])
    for part in root.findall("part"):
        assert part.findtext("measure/attributes/time/beats")=="6"
        assert part.findtext("measure/attributes/time/beat-type")=="8"
        assert len(part.findall("measure"))==2
    mark=root.find(".//metronome")
    assert mark.findtext("beat-unit")=="quarter" and mark.find("beat-unit-dot") is not None
    assert float(mark.findtext("per-minute"))==60
    assert float(root.find(".//sound[@tempo]").get("tempo"))==90


def test_compound_pickup_not_bar_phase_and_short_tie_spelling(tmp_path):
    from piano_assistant.keyboard_score import readable_note_spelling
    from piano_assistant.local_score import lengths
    from piano_assistant.musicxml_io import read_musicxml_structure
    row=dict(id="test",duration=4+1/3)
    timing=beat.timing(row,dict(bpm=60,meter=6,first=1/3,pickup=1))
    assert timing['beats'][0]==0 and timing['clock']['first']==pytest.approx(1/3)
    assert timing['clock']['pickup']==1
    assert tuple(lengths(780))==(480,240,60)
    assert readable_note_spelling(0,780,0,1440)==(720,60)
    assert readable_note_spelling(720,1500,0,1440)==(480,240,60)

    score_doc=dict(title='Compound note spelling',meter=6,beats=[i*2/3 for i in range(7)],
                   clock=dict(tap_unit='dotted-quarter',pickup=0,tail=1))
    notes=[dict(id=str(i),pitch=p,velocity=80,start=a/1440,end=b/1440)
           for i,(p,a,b) in enumerate([(65,0,780),(69,720,1500),(76,1920,1950),
                                       (76,1950,2220),(71,2640,3120)])]
    tree=duet.engrave('Violin',notes,[],score_doc,tmp_path)
    out=tmp_path/'compound-metric-spelling.musicxml'
    tree.write(out,encoding='utf-8',xml_declaration=True)
    result=read_musicxml_structure(out)['notes']
    by={n['id']:n for n in result}
    assert [n['pitch'] for n in result].count(76)==2
    assert by['0']['segments']==2 and by['1']['segments']==3
    assert by['4']['segments']==2
    assert not tree.findall('.//slur')
    assert [by[str(i)]['duration'] for i in range(5)]==pytest.approx([780/960,780/960,30/960,270/960,480/960])


def test_confirmed_clock_cannot_save_unchanged_with_another_tap_unit(tmp_path):
    row=dict(id="historical",duration=6.)
    previous=beat.timing(row,dict(bpm=60,first=0,meter=6,pickup=0,tap_unit="dotted-quarter",confirmed=True))
    previous.update(schema=score.SCHEMA,timing_pending=False,tracks={})
    target=tmp_path/"new.piano"
    with pytest.raises(ValueError,match="timing is unchanged"):
        beat.save_review(tmp_path/"old.piano",row,previous,
                         dict(bpm=180,first=0,meter=6,pickup=0,tap_unit="eighth",confirmed=True),target)
    assert not target.exists()


def test_same_bar_meter_carries_reviewed_pulse_and_pickup():
    row=dict(id="same-bar",duration=7.1)
    original=beat.timing(row,dict(bpm=141.5,first=60/141.5,meter=3,pickup=1,tap_unit="quarter",confirmed=True))
    replacement=beat.same_bar_settings(original,6)
    assert replacement["tap_unit"]=="dotted-quarter" and replacement["bpm"]==pytest.approx(141.5/1.5)
    assert replacement["pickup"]==2
    compound=beat.timing(row,replacement)
    assert compound["beats"]==pytest.approx(original["beats"])
    assert compound["clock"]["tail"]==pytest.approx(original["clock"]["tail"])
    reverse=beat.same_bar_settings(compound,3)
    assert reverse["bpm"]==pytest.approx(141.5) and reverse["pickup"]==1
    odd=beat.timing(row,dict(bpm=60,first=1/3,meter=6,pickup=1,tap_unit="dotted-quarter",confirmed=True))
    with pytest.raises(ValueError,match="pickup"):
        beat.same_bar_settings(odd,3)
