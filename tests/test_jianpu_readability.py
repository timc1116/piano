import xml.etree.ElementTree as ET
from fractions import Fraction
from piano_assistant import jianpu_readability as r, jianpu_score as j

NS={'s':'http://www.w3.org/2000/svg'}
def els(data, attribute):
    t=ET.fromstring(data)
    return t.findall(f'.//s:g[@{attribute}]',NS)
def source(pitch='C', tempo=240, chord=False):
    def note(step,length,type):
        return f'<note>'+('<rest/>' if not step else f'<pitch><step>{step}</step><octave>4</octave></pitch>')+f'<duration>{length}</duration><type>{type}</type></note>'
    prefix=f'<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>6</beats><beat-type>8</beat-type></time></attributes><direction><direction-type><words print-object="no">tempo</words></direction-type><sound tempo="{tempo}"/></direction>'
    if chord:
        prefix+='<harmony><root><root-step>C</root-step></root><kind>major</kind><offset>3</offset></harmony>'
    notes=''.join(note(*a) for a in [('E',2,'eighth'),(None,1,'16th'),(pitch,2,'eighth'),('D',1,'16th'),('F',2,'eighth'),(None,4,'quarter')])
    return f'<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Melody</part-name></score-part></part-list><part id="P1"><measure number="1">{prefix}{notes}</measure></part></score-partwise>'.encode()
def test_readable_variant_extends_both_internal_and_final_notes():
    data=source()
    basic=j.build(data,language='en')
    displayed=j.build(data,language='en',make_readable=True)
    assert displayed.musicxml==basic.musicxml and displayed.staff_svg==basic.staff_svg and displayed.svg==basic.svg
    assert displayed.smoothed_gaps==2
    parse=lambda svg:[(n.get('data-note-t'),n.get('data-duration'),n.get('data-pitch')) for n in els(svg,'data-note-t')]
    a,b=parse(displayed.svg),parse(displayed.readable_svg)
    assert b==[('0','3/4','64'),a[2],a[3],('3/2','3/2','65')]
    assert 'Simplified numbered notation'.encode() in displayed.readable_svg

def test_transpositions_same_pitch_repeat_chord_and_slow_tempo_stay():
    for data in (source('E'),source(tempo=100),source(chord=True)):
        a=j.build(data,language='en',make_readable=True)
        b=j.build(data,'D',language='en',make_readable=True)
        assert a.smoothed_gaps==b.smoothed_gaps==2
        for att,e in zip(els(a.readable_svg,'data-note-t'),els(b.readable_svg,'data-note-t')):
            assert e.get('data-note-t')==att.get('data-note-t') and int(e.get('data-pitch'))==int(att.get('data-pitch'))+2
        assert [el.get('data-chord-t') for el in els(a.svg,'data-chord-t')]==[el.get('data-chord-t') for el in els(a.readable_svg,'data-chord-t')]

def test_leading_full_crossbar_repeats_and_no_retrigger():
    f=Fraction
    def ev(t,d,p=None,ties=()):
        return (f(t),f(d),None if p is None else (p,0,4),'quarter',0,set(ties),None)
    def bar(i,evs):
        return (ET.Element('measure',number=str(i)),4,(6,8),f(3),evs,[])
    data=[bar(1,[ev(0,1),ev(1,1,'C'),ev(2,1)]),
          bar(2,[ev(0,3)]),bar(3,[ev(0,'1/2'),ev('1/2','1/2'),ev(1,2,'C')])]
    after,count=r.absorb_rests(data,j.TYPES)
    assert count==4
    assert [sum(n[1] for n in b[4]) for b in after]==[3,3,3]
    assert after[0][4][0][2] is None
    assert after[0][4][1][5]=={'start'} and after[1][4][0][5]=={'start','stop'}
    assert after[2][4][0][5]=={'stop'} and after[2][4][1][5]==set()
    assert [n[0] for n in after[2][4]]==[0,1]
    assert r.absorb_rests([bar(1,[ev(0,3,'D')])],j.TYPES)[1]==0

def test_density_increases_width_and_reflows_not_shrinks():
    def bar(n, positions):
        return (ET.Element('measure',number=str(n)),32,(3,4),Fraction(3),
                [(t,Fraction(1,32),('C',0,4),'128th',0,set(),None) for t in positions],[])
    grid=[Fraction(a,32) for a in range(12)]
    w,_,plan=r.place([bar(i,grid) for i in range(4)])
    assert [p.row for p in plan]==[0,0,1,1]
    assert all(min(b-a for a,b in zip([*p.positions.values()],[*p.positions.values()][1:]))>=r.CELL for p in plan)
    assert all(p.left+p.width<=w for p in plan)
def test_offbeat_chords_lanes_avoid_collision_and_stay_on_their_own_columns():
    data=source().replace(b'<note><pitch>', b'<harmony><root><root-step>F</root-step><root-alter>1</root-alter></root><kind>major-seventh</kind><bass><bass-step>C</bass-step><bass-alter>1</bass-alter></bass></harmony><harmony><root><root-step>B</root-step><root-alter>-1</root-alter></root><kind>dominant</kind><bass><bass-step>D</bass-step></bass><offset>1</offset></harmony><note><pitch>',1)
    a=j.build(data,language='en')
    chords=els(a.svg,'data-chord-t'); notes=els(a.svg,'data-note-t')
    assert [x.get('data-chord-t') for x in chords]==['0','1/4']
    assert chords[0].get('data-x')==notes[0].get('data-x')
    assert int(chords[1].get('data-x'))-int(chords[0].get('data-x'))==r.CELL
    assert chords[0].get('data-chord-lane')!=chords[1].get('data-chord-lane')
