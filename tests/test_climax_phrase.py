import copy
import json
from threading import Event

import pytest

from piano_assistant.climax import Cancelled,edit_document,save_revision
from piano_assistant.climax_phrase import PhraseStringGenerator,validate_plan,overlap
from piano_assistant.climax_midi import canonical,digest,export_bytes,import_arranged_midi,read_midi,source_bytes
from tests.test_climax import source


@pytest.fixture
def plan(source):
    return dict(schema='climax-string-plan-1',source_midi_sha256=source['midi_sha256'],
        source_piece_sha256=source['piece_sha256'],
        review=dict(status='provisional_audition',generation_authorized=True,evidence='fixture authorized audition; not confirmed harmony'),
        selection=dict(start=6.,end=14.,context_start=2.,context_end=20.,timing_basis='fixture'),
        intent='test support',apex=8.,release_guard_seconds=.25,melody_note_ids=[],
        timing=dict(status='unknown',beats=None,bars=None),
        harmony=[dict(start=2.,end=7.,pcs=[0,4,7],label='C'),
                 dict(start=7.,end=20.,pcs=[0,4,7,9],label='Am7')],
        rests=[dict(start=2.,end=4.),dict(start=15.,end=20.)],
        phrases=[dict(id='main',start=4.,end=15.,role='support',entry_reason='fixture phrase',exit_reason='fixture gap',range=[60,76],
            stages=[dict(start=4.,end=8.,label='develop',target=64,voices=1,velocity=53),
                    dict(start=8.,end=10.,label='apex',target=68,voices=2,velocity=55),
                    dict(start=10.,end=15.,label='exit',target=64,voices=1,velocity=48)],
            expression=[dict(time=4.,value=30),dict(time=8.,value=60),dict(time=10.,value=55),dict(time=15.,value=0)])])


def test_plan_is_actual_input_common_tones_tied_and_full_sounding_harmony(source,plan,tmp_path):
    before=copy.deepcopy(source);original_plan=copy.deepcopy(plan)
    doc=PhraseStringGenerator().generate(source,plan)
    assert source==before and plan==original_plan
    assert len(doc['tracks'])==1 and doc['tracks'][0]['program']==48
    assert doc['plan_sha256']==digest(canonical(plan))
    assert doc['phrase_plan']==plan
    assert doc['analysis']['review']['status']=='provisional_audition'
    notes=doc['tracks'][0]['notes']
    assert any(n['start']<7<n['end'] for n in notes) # across harmonic analysis change
    assert any(n['start']<8<n['end'] for n in notes) # retained voice across stage
    assert sum(n['start']<=8<n['end'] for n in notes)==2
    assert sum(n['start']<=6<n['end'] for n in notes)==1
    for n in notes:
        for h in plan['harmony']:
            if overlap(n['start'],n['end']+.25,h['start'],h['end']):
                assert n['pitch']%12 in h['pcs']
        assert not any(overlap(n['start'],n['end'],r['start'],r['end']) for r in plan['rests'])
    path=tmp_path/'result.mid';path.write_bytes(export_bytes(doc))
    restored=import_arranged_midi(path)
    assert restored['phrase_plan']==plan
    assert source_bytes(restored)==source_bytes(doc)
    original,_=read_midi(source_bytes(doc));exported,_=read_midi(path.read_bytes())
    assert [[m.dict() for m in t] for t in original.tracks]==[[m.dict() for m in t] for t in exported.tracks[:len(original.tracks)]]


@pytest.mark.parametrize('bad',['unreviewed','wrong_source','wrong_scope','rest_overlap','fake_apex','unknown_harmony'])
def test_bad_plan_fails_explicitly_without_source_mutation(source,plan,bad):
    before=copy.deepcopy(source)
    if bad=='unreviewed':plan['review']['generation_authorized']=False
    elif bad=='wrong_source':plan['source_midi_sha256']='wrong'
    elif bad=='wrong_scope':plan['selection']['end']=99
    elif bad=='rest_overlap':plan['rests'][0]['end']=5
    elif bad=='fake_apex':plan['apex']=9
    else:plan['harmony'][0].update(pcs=[],status='unknown')
    with pytest.raises(ValueError):
        PhraseStringGenerator().generate(source,plan)
    assert source==before


def test_plan_changes_affect_notes_not_only_labels(source,plan):
    old=PhraseStringGenerator().generate(source,plan)
    plan['phrases'][0]['stages'][1]['voices']=1
    new=PhraseStringGenerator().generate(source,plan)
    assert len(old['tracks'][0]['notes'])!=len(new['tracks'][0]['notes'])


def test_cancel_edit_regenerate_and_save_failure_keep_old_version(source,plan,tmp_path):
    old=PhraseStringGenerator().generate(source,plan)
    track=old['tracks'][0]
    edited=edit_document(old,track['id'],note_id=track['notes'][0]['id'],changes={'velocity':30})
    path=save_revision(edited,tmp_path/'versions');frozen=path.read_bytes()
    stop=Event()
    def cancel_after_plan(message):
        if '共同音' in message:stop.set()
    with pytest.raises(Cancelled):
        PhraseStringGenerator().generate(source,plan,cancel=stop,progress=cancel_after_plan,baseline=edited)
    assert path.read_bytes()==frozen
    new=PhraseStringGenerator().generate(source,plan,baseline=edited)
    assert new['id']!=edited['id'] and new['baseline']['sha256']==digest(canonical(edited))
    bad=tmp_path/'file';bad.write_text('keep')
    with pytest.raises(OSError):save_revision(new,bad)
    assert bad.read_text()=='keep' and path.read_bytes()==frozen


def test_render_cancel_publishes_nothing(source,plan,tmp_path,monkeypatch):
    import piano_assistant.climax_render as renderer
    doc=PhraseStringGenerator().generate(source,plan)
    exe=tmp_path/'synth';exe.write_bytes(b'fixture');font=tmp_path/'font';font.write_bytes(b'fixture')
    monkeypatch.setattr(renderer,'resolve_tools',lambda *args:(exe,font))
    def cancelled(*args,**kwargs):raise Cancelled('fixture cancel')
    monkeypatch.setattr(renderer,'run_process',cancelled)
    with pytest.raises(Cancelled):renderer.render_comparison(doc,tmp_path/'out')
    assert not (tmp_path/'out').exists() and not list(tmp_path.glob('.climax-render-*'))


def test_preset_guard_refuses_unverified_font(source,plan,tmp_path,monkeypatch):
    import piano_assistant.climax_render as renderer
    plan['soundfont_sha256']='another font'
    doc=PhraseStringGenerator().generate(source,plan)
    fake=tmp_path/'fake';fake.write_bytes(b'fixture')
    monkeypatch.setattr(renderer,'resolve_tools',lambda *args:(fake,fake))
    with pytest.raises(ValueError,match='音源'):renderer.render_comparison(doc,tmp_path/'out')
    assert not (tmp_path/'out').exists()
