from xml.etree import ElementTree as ET

import pytest
from piano_assistant.readable_score import _positions, prepare, simplify


def note(length, kind, stem=1, *, rest=False, extra="", staff=1, attrs=""):
    body = "<rest/>" if rest else "<pitch><step>C</step><octave>4</octave></pitch>"
    return (f"<note {attrs}>{body}<duration>{length}</duration><voice>{stem}</voice>"
            f"<type>{kind}</type><staff>{staff}</staff>{extra}</note>")


def tree(meter, content, *, implicit="no"):
    return ET.ElementTree(ET.fromstring(f"""
      <score-partwise><part id="P1"><measure implicit="{implicit}">
      <attributes><divisions>8</divisions><time><beats>{meter}</beats>
      <beat-type>4</beat-type></time></attributes>{content}</measure></part></score-partwise>
    """))


@pytest.mark.parametrize("meter", [3, 4])
def test_rest_beams_and_timing(meter):
    pair = note(4, "eighth") * 2
    rests = note(2, "16th", rest=True) * 2
    later = note(4, "eighth")
    tail = note(8, "quarter", rest=True) * (meter - 2)
    doc = tree(meter, pair + rests + later + tail)
    m = doc.find(".//measure")
    attack = lambda: [(at, length) for n, at, length in _positions(m)[0] if n.find("pitch") is not None]
    before = attack()
    assert simplify(doc) == (1, 0, 2)
    assert attack() == before
    assert [(at, l) for n, at, l in _positions(m)[0] if n.find("rest") is not None][0] == (8, 4)
    assert [n.text for n in doc.iter("beam")] == ["begin", "end"]
    assert simplify(doc) == (0, 0, 0)


def test_no_beam_across_a_beat_or_chord_rearticulation():
    content = (note(4, "eighth", rest=True) + note(4, "eighth") * 2
               + note(4, "eighth", rest=True)
               + note(4, "eighth") + note(4, "eighth", extra="<chord/>")
               + note(4, "eighth", extra='<tie type="start"/>'))
    doc = tree(3, content)
    assert simplify(doc) == (0, 0, 0)
    assert len(list(doc.iter("pitch"))) == 5


def test_duplicate_rest_same_staff_preserves_visible_entry():
    a = note(8, "quarter", rest=True) + note(8, "quarter") * 2
    b = note(8, "quarter", stem=2, rest=True) + note(8, "quarter", stem=2) * 2
    c = note(8, "quarter", stem=3, rest=True, staff=2) + note(8, "quarter", stem=3, staff=2) * 2
    doc = tree(3, (a + "<backup><duration>24</duration></backup>" +
                   b + "<backup><duration>24</duration></backup>" + c))
    assert simplify(doc) == (0, 1, 0)
    rests = [n for n in doc.iter("note") if n.find("rest") is not None]
    assert [n.get("print-object") for n in rests] == [None, "no", None]
    assert rests[1].get("print-spacing") == "yes"


def test_never_touches_pickup_or_ambiguous_meter():
    data = note(4, "eighth") * 6
    assert simplify(tree(3, data, implicit="yes")) == (0, 0, 0)
    assert simplify(tree(6, data * 2)) == (0, 0, 0)
    assert simplify(tree(3, note(4, "eighth") * 4)) == (0, 0, 0)


def test_render_and_midi_stay_bound_to_the_selected_xml(tmp_path):
    d = tmp_path / "source" / "Piano"
    d.mkdir(parents=True)
    src = d / "Piano.musicxml"
    tree(3, note(4, "eighth") * 6).write(src)
    src_mid = src.with_suffix(".mid")
    src_mid.write_bytes(b"MThd performance fixture")
    original = src.read_bytes()
    def render(xml):
        assert len(list(ET.parse(xml).iter("beam"))) == 6
        page = xml.with_suffix(".png")
        page.touch()
        return [page]
    dest = tmp_path / "readable"
    pages, changes = prepare(d.parent, dest, ("Piano",), render)
    assert changes == 6 and pages["Piano"][0].is_file()
    assert original == src.read_bytes()
    assert (dest / "Piano" / src_mid.name).read_bytes() == src_mid.read_bytes()
