"""Regression coverage for draft/formal separation and version-bound full score review."""
from copy import deepcopy
import pytest
from piano_assistant import full_score_review as review
from piano_assistant.musicxml_io import read_musicxml_structure


def passage():
    return dict(piece_id='fixture',version_id='v1',duration_seconds=12,
                notes=[dict(id=str(i),start=t,end=t+.4,pitch=p,velocity=80)
                       for i,(t,p) in enumerate([(1,60),(2,55),(11,61)])])


def test_review_requires_each_window_and_rejects_stale_confirmation(tmp_path):
    piece=passage()
    saved={}
    sections=review.build(piece,None,saved)
    with pytest.raises(ValueError):
        review.write_score(piece,sections,tmp_path/'blocked.xml',False)
    for i in range(len(sections)):
        saved=review.update(piece,saved,sections,i,'confirmGrid',sections[i]['gridText'])
        text='\n'.join(n['id']+' '+('右' if n['hand']=='right' else '左')+' '+n['voice'] for n in sections[i]['notes'])
        saved=review.update(piece,saved,sections,i,'notes',text)
        sections=review.build(piece,None,saved)
    assert not review.requirement(sections)
    target=tmp_path/'formal.xml'
    review.write_score(piece,sections,target,False)
    assert len(read_musicxml_structure(target)['notes'])==3
    changed=deepcopy(piece)
    changed['notes'][0]['pitch']+=1
    assert review.requirement(review.build(changed,None,saved))


def test_failed_batch_does_not_confirm_any_note():
    piece=passage()
    sections=review.build(piece,None,{})
    with pytest.raises(ValueError):
        review.update(piece,{},sections,0,'notes','0 右 1\n2 左 1')
    assert sections[0]['hands']==2


def test_local_pulses_reused_only_inside_accepted_range():
    from piano_assistant import local_notation as local
    piece=passage()
    doc=local.blank(piece,[1.,1.4,1.8,2.2,2.6],melody=['0','1'])
    doc.update(meter=2,bars=[0,2],voices={'0':'旋律','1':'内声'},
               voice_notes={'0':[60,1,1.4],'1':[55,2,2.4]},accepted='v1')
    s=review.build(piece,doc,{})
    assert len(s[0]['fixedBeats'])==5 and not s[0]['gridOK'] and not s[1]['fixedBeats']
    with pytest.raises(ValueError):
        review.update(piece,{},s,0,'grid',s[0]['gridText'].replace('1.4 ','1.41 '))
    doc['accepted']=None
    assert not review.build(piece,doc,{})[0]['fixedBeats']
def test_preview_6_4_choice_is_not_confirmation_or_default_signature(tmp_path):
    import xml.etree.ElementTree as E
    p=passage();s=review.build(p,None,{})
    file=tmp_path/'unknown.xml';review.write_score(p,s,file,True)
    assert E.parse(file).find('.//time').get('print-object')=='no'
    saved=review.update(p,{},s,0,'draftMeter','6/4')
    s=review.build(p,None,saved)
    assert s[0]['draftMeter']=='6/4' and not any(x['gridOK'] for x in s)
    file=tmp_path/'six.xml';review.write_score(p,s,file,True)
    time=E.parse(file).find('.//time')
    assert (time.findtext('beats'),time.findtext('beat-type'),time.get('print-object'))==('6','4',None)
    saved=review.update(p,saved,s,0,'confirmGrid',s[0]['gridText'])
    assert not review.build(p,None,saved)[0]['quickMeter']

def test_automatic_chord_and_release_first():
    notes=[
       dict(id=str(i),pitch=55+i,start=a,end=b,hand='left',handOK=True,voice='saved' if i==0 else '',voiceOK=i==0)
       for i,(a,b) in enumerate([(0,1),(0,1),(0,2),(0,3),(0,4),(1,5)])]
    out=review.allocate_voices(notes,lambda t:t); d={n['id']:n for n in out}
    assert d['0']['voice']==d['1']['voice']==d['5']['voice']=='saved'
    assert all(n['hand']=='left' for n in out)

def test_unreviewed_dense_preview_discloses_omissions_without_changing_original(tmp_path):
    import xml.etree.ElementTree as E
    p=passage()
    p['notes']=[dict(id=str(i),start=1,end=1.5+i*.25,pitch=45+i,velocity=80) for i in range(9)]
    copy=deepcopy(p)
    sections=review.build(p,None,{})
    xml=tmp_path/'simplified.xml'
    review.write_score(p,sections,xml,True)
    assert p==copy
    assert E.parse(xml).findtext(".//miscellaneous-field[@name='score-only-omitted-notes']")=='8'
    assert [n['pitch'] for n in read_musicxml_structure(xml)['notes']]==[53]
    sections[0]['notes'][0].update(handOK=True)
    with pytest.raises(review.VoiceCapacity):
        review.write_score(p,sections,tmp_path/'explicit.xml',True)
