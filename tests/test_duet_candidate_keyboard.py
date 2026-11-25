"""Exercise the strict candidate UI policy without external model or UI dependencies."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
import xml.etree.ElementTree as ET

import pytest

from piano_assistant import candidate_score as cs, duet_alignment, duet_notation, duet_review as duet, keyboard_score, workspace_score
from test_candidate_score import profile


def _fake_aligned(monkeypatch):
    monkeypatch.setattr(duet, 'render_musicxml', lambda p: [p])
    monkeypatch.setattr(duet, 'run_process', lambda args: args[2].write_bytes(b'mock midi'))
    monkeypatch.setattr(duet, 'label_midi', lambda *a, **k: None)
    monkeypatch.setattr(workspace_score, '_render_preview', lambda p,*_: [p])


def _pitch(step, octave, duration=4, staff=1, before='', after='', voice=1):
    return (f'<note>{before}<pitch><step>{step}</step><octave>{octave}</octave></pitch>'
            f'<duration>{duration}</duration><voice>{voice}</voice><staff>{staff}</staff>{after}</note>')


def test_read_score_pickup_and_changed_meter_ties_chords_grace(tmp_path):
    path=tmp_path/'score.musicxml'
    path.write_text('<score-partwise><part id="P">'
          '<measure number="0" implicit="yes"><attributes><divisions>4</divisions>'
          '<time><beats>3</beats><beat-type>4</beat-type></time></attributes>'
          +_pitch('C',5,2,after='<tie type="start"/>')
          +_pitch('E',5,2,before='<chord/>')
          +'</measure><measure number="1"><attributes><time><beats>2</beats>'
           '<beat-type>4</beat-type></time></attributes>'
          +_pitch('C',5,4,voice=2,after='<notations><tied type="stop"/></notations>')
          +_pitch('G',5,0,before='<grace/>')
          +_pitch('A',5,4)
          +'</measure><measure number="2"><attributes><divisions>8</divisions></attributes>'
          +_pitch('F',5,8)+'</measure></part></score-partwise>',encoding='utf8')
    atoms,_,_=duet_alignment.read_score(path)
    assert [(n['pitch'],n['on'],n['end'],n['grace']) for n in atoms]==[
        (72,0,Fraction(3,2),False),(76,0,Fraction(1,2),False),
        (79,Fraction(3,2),Fraction(3,2),True),(81,Fraction(3,2),Fraction(5,2),False),
        (77,Fraction(5,2),Fraction(7,2),False)]


def _model_engraving(piece,path,is_keyboard):
    pitches=sorted(n['pitch'] for n in piece['notes'])
    if is_keyboard:
        assert pitches==[40,72,84]
        document=_pitch('C',5,4,staff=2)+_pitch('E',2,4,staff=1)
    else:
        assert len(pitches)==3 and pitches[0]>=65
        def pitch(p):
            step,octave='CDEFGAB'[[0,2,4,5,7,9,11].index(p%12)],p//12-1
            return _pitch(step,octave,4,staff=2)
        document=pitch(pitches[0])+pitch(pitches[1])
    # Both model fixtures deliberately omit the third input attack.
    path.write_text('<score-partwise><work><work-title>DuET fixture</work-title></work><part><measure>'
        '<attributes><divisions>4</divisions><staves>2</staves><time><beats>4</beats><beat-type>4</beat-type>'
        '</time></attributes>'+document+'</measure></part></score-partwise>',encoding='utf-8')
    return 'DuET · model fixture'


@pytest.mark.parametrize('failure',[None,'keys','lead'])
def test_all_choices_use_separate_duet_model_events(profile,tmp_path,monkeypatch,failure):
    _fake_aligned(monkeypatch)
    source,row=profile
    source['tracks']=[spec for spec in source['tracks'] if spec['id'] in ('keys','lead')]
    doc=cs.bind_tracks(source,row,tmp_path)
    before=deepcopy(doc)
    called=[]
    piano=doc['tracks']['keys']['key']
    strings=doc['tracks']['lead']['key']
    actual=cs._events
    def events(d,s,f):
        notes,pedals=actual(d,s,f)
        if s['program']==0:
            for n in notes:
                if n['pitch']==40:
                    n['start']=1.25
            notes.append(dict(id='dropped-input',pitch=84,velocity=85,start=2.,end=2.25))
        else:
            notes += [dict(id='kept-strings',pitch=69,velocity=66,start=1.25,end=1.5),
                      dict(id='dropped-strings',pitch=84,velocity=66,start=2.,end=2.25)]
        return notes,pedals
    def infer(piece,path):
        called.append(piece['source_key'])
        assert piece['piece_id']==row['id']
        piano_input=piece['source_key']==piano
        assert all(n['program']==0 for n in piece['notes'])
        assert [p['value'] for p in piece['pedals']]==([127,0] if piano_input else [])
        if (piano_input and failure=='keys') or (not piano_input and failure=='lead'):
            raise FileNotFoundError('No local output')
        return _model_engraving(piece,path,piano_input)
    monkeypatch.setattr(cs,'_events',events)
    monkeypatch.setattr(workspace_score,'write_duet_draft',infer)
    strict=tmp_path/'strict'
    pages,issues=duet.generate(doc,strict,standalone_piano=True)
    assert called==[piano,strings] and doc==before
    solo=cs.solo_key(piano)
    rows={r['key']:r for r in cs.score_rows(doc,pages,issues,duet_only=True)}
    assert strings in rows and 'DuET' in rows[strings]['label']
    if failure is None:
        assert set(pages)=={'Ensemble',piano,solo,strings}
        tree=ET.parse(strict/'Ensemble/Ensemble.musicxml')
        attrs=lambda notes:Counter((n['pitch'],n['staff'],n['on'],n['end']) for n in notes)
        for part, expected, program in ((piano,{(40,1):1,(72,2):1},'1'),(strings,{(67,1):1,(69,1):1},'41')):
            out=strict/part/(part+'.musicxml')
            aligned=duet_alignment.read_score(out)[0]
            total=duet_alignment.read_score(strict/'Ensemble/Ensemble.musicxml',part=tree.find(f'part[@id="{part}"]'))[0]
            assert attrs(aligned)==attrs(total)
            assert Counter((n['pitch'],n['staff']) for n in aligned)==expected
            assert ET.parse(out).findtext('.//midi-program')==program
        assert 'DuET' in rows[piano]['label'] and 'DuET' in rows[solo]['label']
    else:
        unavailable=piano if failure=='keys' else strings
        assert 'Ensemble' not in pages and '未发布' in rows['Ensemble']['status']
        assert unavailable not in pages and '未发布旧谱' in rows[unavailable]['status']
        assert not (strict/'Ensemble').exists() and not (strict/unavailable).exists()
        assert (solo in pages)==(failure!='keys')


def test_unreviewed_keyboard_draft_routes_to_duet_but_reviewed_does_not():
    piece=dict(notes=[dict(program=0)], keyboard_draft=dict(candidate_id='cover-A'))
    assert duet_notation.keyboard_eligible(piece)
    assert not duet_notation.keyboard_eligible(dict(piece, keyboard_draft=dict(piece['keyboard_draft'],treble_only=True)))
    assert not duet_notation.keyboard_eligible(dict(piece, keyboard_draft=dict(piece['keyboard_draft'],excerpt_quarters=12)))
    assert not duet_notation.keyboard_eligible(dict(piece, time_grid={'status':'user_confirmed'}))
    assert not duet_notation.keyboard_eligible(dict(piece, notes=[dict(program=40)]))


@pytest.mark.parametrize('available',[True,False])
def test_independent_editor_keeps_its_existing_fallback_outside_candidate_desk(monkeypatch,tmp_path,available):
    piece=dict(version_id='v1',notes=[dict(pitch=60)],keyboard_draft=dict(candidate_id='cover-A'))
    def attempt(__,path):
        if not available: raise FileNotFoundError
        path.write_bytes(b'duet-score')
        return 'DuET · local'
    def fallback(__,path):
        path.write_bytes(b'older-clock-score')
        return 'old clock'
    monkeypatch.setattr(workspace_score,'write_duet_draft',attempt)
    monkeypatch.setattr(workspace_score,'_render_preview',lambda *a:[])
    monkeypatch.setattr(keyboard_score,'notation',fallback)
    monkeypatch.setattr(keyboard_score,'render_musicxml',lambda *a,**k:[])
    out=keyboard_score.render(piece,tmp_path,prefer_duet=True)
    try:
        assert out.xml==(b'duet-score' if available else b'older-clock-score')
        assert out.alignment.startswith(duet_notation.PREFIX if available else duet_notation.FALLBACK)
    finally:
        out.folder.cleanup()
