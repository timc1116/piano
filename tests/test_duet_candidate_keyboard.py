"""Standalone piano must preserve the score used for playing with the other parts."""
from copy import deepcopy
import xml.etree.ElementTree as ET

import pytest

from piano_assistant import candidate_score as cs, duet_notation, duet_review as duet, keyboard_score, workspace_score
from test_candidate_score import profile


def _fake_aligned(monkeypatch):
    monkeypatch.setattr(duet, 'render_musicxml', lambda p: [p])
    monkeypatch.setattr(duet, 'run_process', lambda args: args[2].write_bytes(b'mock midi'))
    monkeypatch.setattr(duet, 'label_midi', lambda *a, **k: None)
    monkeypatch.setattr(workspace_score, '_render_preview', lambda p,*_: [p])


@pytest.mark.parametrize('available', [False, True])
def test_piano_only_inference_and_unchanged_shared_score(profile,tmp_path,monkeypatch,available):
    _fake_aligned(monkeypatch)
    source,row=profile
    profile=cs.bind_tracks(source,row,tmp_path)
    before=deepcopy(profile)
    called=[]
    def standalone(piece,path):
        called.append(piece)
        assert piece['piece_id']==row['id']
        assert sorted(n['pitch'] for n in piece['notes'])==[40,72]
        assert [p['value'] for p in piece['pedals']]==[127,0]
        assert all(n['track']==0 and n['program']==0 and n['start']==.5 for n in piece['notes'])
        if not available:
            raise FileNotFoundError('local model missing')
        path.write_text(
            '<score-partwise><work><work-title>sole-piano</work-title></work><part><measure>'
            '<attributes><staves>2</staves><time><beats>3</beats><beat-type>4</beat-type></time></attributes>'
            '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration></note>'
            '</measure></part></score-partwise>', encoding='utf8')
        return 'DuET · model stub'
    monkeypatch.setattr(workspace_score,'write_duet_draft',standalone)
    aligned_dir, revised_dir=tmp_path/'before',tmp_path/'revised'
    base,_=duet.generate(profile,aligned_dir)
    pages,issues=duet.generate(profile,revised_dir,standalone_piano=True)
    assert len(called)==1 and profile==before
    for key in base:
        for ext in ('.musicxml','.mid'):
            assert (aligned_dir/key/(key+ext)).read_bytes()==(revised_dir/key/(key+ext)).read_bytes()
    key=profile['tracks']['keys']['key']
    solo=cs.solo_key(key)
    rows={r['key']:r for r in cs.score_rows(profile,pages,issues)}
    assert rows[key]['label'].endswith('对齐总谱')
    assert '不是 DuET' in rows['Ensemble']['status']
    if available:
        assert solo in rows and 'DuET' in rows[solo]['label'] and solo in pages
        xml=revised_dir/solo/(solo+'.musicxml')
        assert ET.parse(xml).findtext('work/work-title').endswith('DuET')
        assert ET.parse(xml).findtext('.//time/beats')=='3'
        assert not xml.with_suffix('.mid').exists()
    else:
        assert solo not in pages and 'DuET 不可用' in rows[key]['status']


def test_unreviewed_keyboard_draft_routes_to_duet_but_treble_and_reviewed_do_not():
    piece=dict(notes=[dict(program=0)], keyboard_draft=dict(candidate_id='cover-A'))
    assert duet_notation.keyboard_eligible(piece)
    assert not duet_notation.keyboard_eligible(dict(piece, keyboard_draft=dict(piece['keyboard_draft'],treble_only=True)))
    assert not duet_notation.keyboard_eligible(dict(piece, keyboard_draft=dict(piece['keyboard_draft'],excerpt_quarters=12)))
    assert not duet_notation.keyboard_eligible(dict(piece, time_grid={'status':'user_confirmed'}))
    assert not duet_notation.keyboard_eligible(dict(piece, notes=[dict(program=40)]))


@pytest.mark.parametrize('available',[True, False])
def test_keyboard_project_keeps_engraver_as_labeled_fallback(monkeypatch,tmp_path,available):
    piece=dict(version_id='v1', notes=[dict(pitch=60)], keyboard_draft=dict(candidate_id='cover-A'))
    def attempt(__,path):
        if not available: raise FileNotFoundError
        path.write_bytes(b'duet-score')
        return 'DuET · local'
    def fallback(__,path):
        path.write_bytes(b'older-clock-score')
        return 'old clock'
    monkeypatch.setattr(workspace_score,'write_duet_draft',attempt)
    monkeypatch.setattr(workspace_score,'_render_preview',lambda *a: [])
    monkeypatch.setattr(keyboard_score,'notation',fallback)
    monkeypatch.setattr(keyboard_score,'render_musicxml',lambda *a,**k:[])
    out=keyboard_score.render(piece,tmp_path,prefer_duet=True)
    try:
        assert out.xml==(b'duet-score' if available else b'older-clock-score')
        assert out.alignment.startswith(duet_notation.PREFIX if available else duet_notation.FALLBACK)
    finally:
        out.folder.cleanup()
