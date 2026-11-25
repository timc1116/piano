import xml.etree.ElementTree as ET

from piano_assistant.duet_review import engrave, merge_scores


def test_tempo_backup_before_same_staff_chord_and_second_voice(tmp_path):
    notes = [dict(id=str(i), start=a, end=b, velocity=72, pitch=p)
             for i,(a,b,p) in enumerate([(0,2,72), (0,2,76), (.5,1,80)])]
    tree = engrave('Violin', notes, [], dict(beats=[0,.5,1,1.5,2,2.5,3],
                                             meter=3,title='Review'),tmp_path)
    part = tree.find("part[@id='P2']")
    bar = part.find('measure')
    tags = [e.tag for e in bar]
    assert tags.index('direction') < tags.index('backup') < tags.index('note')
    assert len(bar.findall('backup')) >= 2
    assert {n.findtext('voice') for n in bar.findall('note[pitch]')} == {'1','2'}
    assert all(n.findtext('staff')=='1' for n in part.findall('.//note'))
    assert part.find('.//chord') is not None and part.find('.//rest') is not None
    assert part.find(".//tie[@type='start']") is not None
    assert part.find(".//tie[@type='stop']") is not None
    assert len(part.findall('.//sound[@tempo]')) == 6
    assert part.find('.//metronome') is not None
    assert part.find('.//words[@print-object]') is None


def test_merge_remaps_only_colliding_notes_and_their_local_links(tmp_path):
    doc = dict(beats=[0, .5, 1, 1.5], meter=3, title='Review')
    notes = [dict(id='same', start=0, end=.5, velocity=72, pitch=74)]
    p, v = [engrave(name, notes, [], doc, tmp_path) for name in ('Piano', 'Violin')]
    href = '{http://www.w3.org/1999/xlink}href'
    old = v.find('.//note[@id]').get('id')
    for tree in (p, v):
        ET.SubElement(tree.find('part/measure'), 'link', {href: '#' + old})
    ET.SubElement(p.find('part/measure'), 'link', {href: 'elsewhere.xml#' + old})
    v.find('part/measure').set('id', 'P1-' + old)
    original = [ET.tostring(tree.getroot()) for tree in (p, v)]
    merged = merge_scores(p, v, doc['title'])
    ids = [n.get('id') for n in merged.findall('.//note[@id]')]
    assert ids == [old, 'P1-' + old + '-2']
    for part in merged.findall('part'):
        assert part.find('.//link').get(href) == '#' + part.find('.//note[@id]').get('id')
    assert merged.findall("part[@id='P1']//link")[-1].get(href) == 'elsewhere.xml#' + old
    assert ET.tostring(merge_scores(p, v, doc['title']).getroot()) == ET.tostring(merged.getroot())
    assert original == [ET.tostring(tree.getroot()) for tree in (p, v)]
