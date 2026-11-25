from piano_assistant.metric_spelling import spell,add_beams,boundaries
from piano_assistant.musicxml_io import DIVISIONS
from xml.etree import ElementTree as E

def bar(n=6,d=4,implicit=False,ticks=0):
    return dict(start_tick=0,duration=ticks or n*DIVISIONS*4//d,implicit=implicit,
                meter=dict(numerator=n,denominator=d))

def test_dotted_half_from_strong_start_and_split_at_weak_entrance():
    q=DIVISIONS
    assert spell(0,3*q+q//8,bar(),(3,3))==(3*q,q//8)
    assert spell(0,3*q+q//8,bar(),(2,2,2))==(3*q,q//8)
    large=spell(2*q+q//2,4*q,bar(),(3,3))
    assert large==(q//2,q)

def test_rests_complete_exactly_and_pickup_grouping():
    q=DIVISIONS
    assert spell(0,6*q,bar(),(3,3),rest=True)==(3*q,3*q)
    r=spell(2*q+q//2,6*q,bar(),(3,3),rest=True)
    assert r==(q//2,3*q)
    assert boundaries(bar(implicit=True,ticks=2*q),(3,3))[0]==()

def test_beams_respect_independent_groups_voices_and_chords():
    root=E.Element('score-partwise')
    measure=E.SubElement(E.SubElement(root,'part'),'measure')
    def note(*,kind='eighth',dur=480,chord=False,rest=False):
        n=E.SubElement(measure,'note')
        if chord:E.SubElement(n,'chord')
        E.SubElement(n,'rest' if rest else 'pitch')
        E.SubElement(n,'duration').text=str(dur)
        E.SubElement(n,'voice').text='1'
        E.SubElement(n,'type').text=kind
        E.SubElement(n,'staff').text='1'
        return n
    start=note(kind='half',dur=1920)
    a,b=note(),note()
    member=note(chord=True)
    c,d=note(),note()
    add_beams(E.ElementTree(root),[bar()],(3,3))
    assert [n.findtext('beam') for n in (a,b,c,d)]==['begin','end','begin','end']
    assert member.find('beam') is None and start.find('beam') is None


def test_long_note_spelling_respects_bar_and_other_meters():
    q=DIVISIONS
    assert spell(0,3*q,bar(),(2,2,2))==(3*q,)
    assert spell(q,4*q,bar(),(2,2,2))==(q,2*q)
    assert spell(q,5*q,bar(),(2,2,2))==(q,3*q)
    assert spell(0,3*q,bar(6,8))==(3*q,)
    assert spell(q,2*q,bar(6,8))==(q//2,q//2)
    assert spell(0,3*q,bar(3,4))==(3*q,)
