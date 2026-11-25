from fractions import Fraction as F
from pathlib import Path

from piano_assistant.jianpu_harmony import Suggestion, suggest


def _score(tmp, name, notes, div, *, piano=False, bpm=84, ns=False):
    def note(step, octave=None, duration=None, chord=False):
        value = "<rest/>" if step == "rest" else (
            f"<pitch><step>{step[0]}</step><alter>{1 if '#' in step else 0}</alter>"
            f"<octave>{octave}</octave></pitch>"
        )
        return f"<note>{'<chord/>' if chord else ''}{value}<duration>{duration}</duration></note>"
    body = "".join(note(*n) for n in notes)
    path = tmp / (name + ".musicxml")
    namespace = 'xmlns="urn:musicxml"' if ns else ""
    prog = 1 if piano else 41
    path.write_text(f"""<score-partwise {namespace}>
      <part-list><score-part id="P"><part-name>Part</part-name>
      <midi-instrument><midi-program>{prog}</midi-program></midi-instrument>
      </score-part></part-list>
      <part id="P"><measure number="1"><attributes>
      <divisions>{div}</divisions><time><beats>6</beats><beat-type>8</beat-type></time>
      </attributes><direction><sound tempo="{bpm}"/></direction>{body}</measure></part>
      </score-partwise>""", encoding="utf-8")
    return path


def test_suggests_broken_chord_under_a_melody_rest_without_requiring_same_division(tmp_path):
    melody = _score(tmp_path, "violin", [("rest", None, 12), ("G", 4, 12)], 8, ns=True)
    piano = _score(tmp_path, "piano", [
        ("F", 2, 12), ("A", 3, 12, True), ("C", 4, 12), ("rest", None, 48)
    ], 24, piano=True)
    before = [p.read_bytes() for p in (melody, piano)]
    assert suggest(melody, piano) == (Suggestion(0, F(0), "F", ""),)
    assert before == [p.read_bytes() for p in (melody, piano)]


def test_does_not_guess_bass_or_accompany_across_an_unmatched_clock(tmp_path):
    melody = _score(tmp_path, "violin", [("G", 4, 24)], 8)
    tones = [("C", 2, 24), ("E", 4, 24, True), ("G", 4, 24, True)]
    piano = _score(tmp_path, "wrong-time", tones, 8, piano=True, bpm=85)
    assert suggest(melody, piano) == ()
    wrong_instrument = _score(tmp_path, "wrong-instrument", tones, 8)
    assert suggest(melody, wrong_instrument) == ()
    competing_basses = _score(tmp_path, "wrong-bass", tones + [("G", 2, 24, True)],
                              8, piano=True)
    assert suggest(melody, competing_basses) == ()
    open_fifth = _score(tmp_path, "unknown-third", [tones[0], tones[2]], 8, piano=True)
    assert suggest(melody, open_fifth) == ()


def test_nonzero_onset_and_accidental_root_and_optional_explicit_bass():
    node = Suggestion(1, F(1, 2), "C#", "m7", "Eb").as_musicxml(960)
    assert node.findtext("root/root-step") == "C"
    assert node.findtext("root/root-alter") == "1"
    assert node.findtext("bass/bass-step") == "E"
    assert node.findtext("bass/bass-alter") == "-1"
    assert node.findtext("kind") == "minor-seventh"
    assert node.findtext("offset") == "480"




def test_all_bar_harmony_carry_inversion_change_and_silence(tmp_path):
    from piano_assistant.jianpu_harmony import analyze
    from piano_assistant.jianpu_score import build
    from xml.etree import ElementTree as ET
    def note(name,octave,units,*,chord=False,tie=''):
        return (f'<note>{"<chord/>" if chord else ""}<pitch><step>{name}</step><octave>{octave}</octave></pitch>'
                f'<duration>{units}</duration>{f"<tie type={chr(34)}{tie}{chr(34)}/>" if tie else ""}'
                f'<type>{"quarter" if units==4 else "half"}</type>'
                f'{f"<notations><tied type={chr(34)}{tie}{chr(34)}/></notations>" if tie else ""}</note>')
    def score(part,program):
        prefix=('<score-partwise version="4.0"><part-list><score-part id="P"><part-name>Part</part-name>'
                '<midi-instrument id="P-I1"><midi-channel>1</midi-channel>'
                f'<midi-program>{program}</midi-program></midi-instrument></score-part></part-list><part id="P">')
        attrs='<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>'
        return prefix+''.join(f'<measure number="{i+1}">{attrs if i==0 else ""}{m}</measure>' for i,m in enumerate(part))+'</part></score-partwise>'
    def together(chord,units,tie=''):
        return ''.join(note(name,octave,units,chord=(i>0),tie=tie)
                       for i,(name,octave) in enumerate(chord))
    c=[('C',3),('E',4),('G',4)]
    f=[('F',3),('A',4),('C',5)]
    rest='<note><rest/><duration>8</duration><type>half</type></note>'
    notes=[together(c,8,'start'),together(c,8,'stop'),
           together([('E',3),('C',4),('G',4)],4)+together(f,4),
           rest,together([('E',3),('B',3)],8)]
    mel=tmp_path/'violin.musicxml';p=tmp_path/'base.musicxml'
    mel.write_text(score([rest,rest,note('A',4,8),rest,note('B',4,8)],41),'utf8')
    p.write_text(score(notes,1),'utf8')
    before=mel.read_bytes(),p.read_bytes()
    rows=analyze(mel,p)
    assert [(r.measure_index,r.offset,r.state,r.chord.root if r.chord else None,r.chord.bass if r.chord else None)
            for r in rows]==[(0,F(0),'chord','C',None),(1,F(0),'chord','C',None),
                             (2,F(0),'chord','C','E'),(2,F(1),'chord','F',None),
                             (3,F(0),'no-accompaniment',None,None),(4,F(0),'uncertain',None,None)]
    artifact=build(mel,'D',p,language='en')
    result=ET.fromstring(artifact.musicxml)
    assert b'D/F' in artifact.svg and b'N.C.' in artifact.svg and b'Unclear' in artifact.svg
    assert result.find('part/measure[@number="3"]/harmony/bass').findtext('bass-step')=='F'
    assert result.find('part/measure[@number="3"]/harmony[2]').findtext('offset')=='4'
    assert result.findtext('part/measure[@number="4"]/direction/direction-type/words')=='N.C.'
    assert result.findtext('part/measure[@number="5"]/direction/direction-type/words')=='?'
    assert before==(mel.read_bytes(),p.read_bytes())
