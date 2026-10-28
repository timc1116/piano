from copy import deepcopy

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.melody_flow import melody_flow_evidence
from piano_assistant.candidates import build_request, validate_request, digest
from test_melodic_structure import fixture, grid


def evidence(piece):
    return melody_flow_evidence(piece, analyze(piece))


def test_spacing_is_observed_not_declared_hesitation_and_inputs_unchanged():
    p = fixture([60, 62, 64, 65, 67], [0, .5, 1, 2, 2.5])
    a = analyze(p)
    before = deepcopy((p, a))
    r = melody_flow_evidence(p, a)
    assert (p, a) == before
    cue, = [c for c in r['connections']['items'] if c['review_cue'] == 'longer_local_spacing']
    assert cue['note_ids'] == ['n2', 'n3']
    assert cue['ioi_ratio_to_neighbors'] == 2
    assert cue['note_gap_seconds'] == pytest.approx(.7)
    assert cue['status'] == 'observation' and cue['confidence'] is None
    assert not r['lines']['items'][0]['confirmed_melody_note_ids']


def test_confirmed_tempo_change_not_misreported_as_long_spacing():
    p = fixture([60, 62, 64, 65, 67], [0, .5, 1, 2, 3], [.3]*5)
    p['time_grid'] = grid(tempi=[dict(beat=0, bpm=120), dict(beat=2, bpm=60)])
    r = evidence(p)
    assert r['connections']['total'] == 4
    assert all(c['ioi'] == pytest.approx(1) for c in r['connections']['items'])
    assert all(c['review_cue'] == 'context' for c in r['connections']['items'])
    assert all(c['rhythm_basis'] == 'quarter_beats' for c in r['connections']['items'])


def test_motif_variation_retains_exact_reference_and_changed_rhythm():
    p = fixture([60, 62, 61]*2, [0, .5, 1, 1.5, 2, 2.8])
    rows = evidence(p)['motif_comparisons']['items']
    row, = [r for r in rows if r['reference']['note_ids'] == ['n0', 'n1', 'n2']
            and r['comparison']['note_ids'] == ['n3', 'n4', 'n5']]
    assert row['rhythm_relation'] == 'changed'
    assert row['comparison']['ioi'] == pytest.approx([.5, .8])
    assert row['status'] == 'pattern_similarity_not_confirmed_core_motif'


def test_unanchored_polyphony_has_no_invented_top_note_melody():
    p = fixture([48, 72, 50, 74, 52, 76], [0, 0, .5, .5, 1, 1])
    r = evidence(p)
    assert r['status'] == 'insufficient_role_or_continuity'
    assert r['lines']['total'] == r['connections']['total'] == 0


def test_sustained_melody_includes_later_accompaniment_attack_without_calling_it_error():
    p = fixture([72, 74, 76, 61], [0, 1, 2, .4], [.9, .9, .9, .4])
    # Isolate the observation layer from the known limitations of voice separation.
    a = dict(melodic_structure=dict(strands=[dict(id='m', note_ids=['n0', 'n1', 'n2'],
        status='candidate', role=dict(value='melody', status='candidate'))]))
    r = melody_flow_evidence(p, a)
    row = r['accompaniment_interactions']['items'][0]
    other, = row['other_voice_overlaps']['items']
    assert other['note_id'] == 'n3' and other['attack_offset_seconds'] == .4
    assert other['pitch_class_distance'] == 1
    assert other['role']['status'] == 'unknown'
    assert row['status'] == 'observation'


def test_conflicting_confirmed_role_excludes_line():
    p = fixture([60, 62, 64])
    p['annotations'] = dict(notes=[dict(note_id='n1', role=dict(value='bass', status='user_confirmed'))])
    a = dict(melodic_structure=dict(strands=[dict(id='m', note_ids=['n0', 'n1', 'n2'],
        status='candidate', role=dict(value='melody', status='candidate'))]))
    assert melody_flow_evidence(p, a)['lines']['total'] == 0


def test_coverage_is_explicit_and_context_does_not_expand_permission():
    p = fixture([60, 62, 64, 65]*30)
    r = evidence(p)
    assert r['connections']['total'] == 119 and r['connections']['omitted'] == 55
    analysis = analyze(p)
    p['protection'] = dict(allowed_range=dict(start=20, end=22))
    r = melody_flow_evidence(p, analysis)
    assert r['read_only_context_range'] == dict(start=18, end=24)
    assert all(c['start'] < 24 and c['end'] > 18 for c in r['connections']['items'])
    assert p['protection']['allowed_range'] == dict(start=20, end=22)


def test_new_evidence_binds_to_request_and_legacy_request_remains_valid():
    from piano_assistant.constraints import source_reference
    p = fixture([60, 62, 64])
    p['protection'] = dict(version='1', status='user_confirmed', source=source_reference(p),
        mode='Free', selection=dict(start=0, end=p['duration_seconds']),
        allowed_range=dict(start=0, end=p['duration_seconds']), included_notes=[],
        locked_note_ids=[], locked_ranges=[])
    req = build_request(p, 0, '修整旋律与伴奏')
    assert req['evidence']['melody_flow']['version'] == 'melody_flow_1'
    req['evidence'].pop('melody_flow')
    req['evidence']['prompt_revision'] = 'arrangement_judgment_4'
    req['sha256'] = digest({k: v for k, v in req.items() if k != 'sha256'})
    validate_request(p, req)


def test_uniform_motif_stretch_is_not_labelled_a_local_defect():
    p = fixture([60, 62, 61]*2, [0, .5, 1, 1.5, 2.5, 3.5], [.3]*3+[.6]*3)
    r = evidence(p)
    row, = [r for r in r['motif_comparisons']['items']
            if r['reference']['note_ids'] == ['n0', 'n1', 'n2']
            and r['comparison']['note_ids'] == ['n3', 'n4', 'n5']]
    assert row['rhythm_relation'] == 'uniform_scale'
    assert 'operations' not in r


def test_empty_input_abstains():
    r = evidence(fixture([]))
    assert r['status'] == 'insufficient_role_or_continuity'
    assert r['motif_comparisons']['total'] == r['accompaniment_interactions']['total'] == 0


def test_desktop_preset_keeps_unsaved_notes_and_generation_cancel_guard(project, monkeypatch):
    from piano_assistant import review_ui
    from piano_assistant.review_ui import ReviewWindow, create_root
    from piano_assistant.ui_language import MELODY_INTENT
    from test_piano_roll_ui import Player
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.draft_piece['notes'][0]['pitch'] += 1
        before = deepcopy(w.draft_piece)
        revision = w.session.revision
        monkeypatch.setattr(review_ui.messagebox, 'askyesno', lambda *a, **k: True)
        w.use_melody_intent()
        assert w.intent.get() == MELODY_INTENT
        assert w.draft_piece == before and w.session.revision == revision
        monkeypatch.setattr(review_ui.messagebox, 'askyesnocancel', lambda *a, **k: None)
        w.start_generation()
        assert w.generation is None and w.draft_piece == before
    finally:
        w.discard_draft(confirm=False)
        w.close()


# Reuse a fully synthetic SQLite project; no credentials or real recordings.
from test_project_store import project, inputs


def test_joint_melody_accompaniment_candidate_saves_without_replacing_original(project, tmp_path):
    from piano_assistant import project_store as store
    from piano_assistant.constraints import source_reference
    from piano_assistant.candidate_provider import generate_project
    from piano_assistant.candidates import encoded, STRATEGIES
    from test_candidates import CALL
    p = store.read_version(project)
    store.protect_project(project, dict(version='1', status='user_confirmed', source=source_reference(p),
        mode='Free', selection=dict(start=0, end=4), allowed_range=dict(start=0, end=4),
        included_notes=[], locked_note_ids=[], locked_ranges=[]), 0)
    original = store.read_version(project)

    class FakeProvider:
        def generate(self, request, cancelled=None):
            assert request['evidence']['melody_flow']['version'] == 'melody_flow_1'
            slots = [dict(strategy=s, status='unavailable', reason='Synthetic no change', groups=[])
                     for s in STRATEGIES]
            slots[0] = dict(strategy=STRATEGIES[0], status='proposed', reason='Synthetic paired edit',
                groups=[dict(id='paired', reason='Timing and supporting note together', operations=[
                    dict(op='update', note_id='a', set=dict(start=.3, end=1.05), reason='timing'),
                    dict(op='update', note_id='b', set=dict(velocity=65), reason='support')])])
            return encoded(dict(version='1', request_sha256=request['sha256'],
                source=request['source'], candidates=slots)).decode(), CALL

    result = generate_project(project, '修整旋律与伴奏', 1, tmp_path/'generated', provider=FakeProvider())
    assert result['slots'][0]['status'] == 'validated'
    candidate = store.read_version(project, result['slots'][0]['version_id'])
    assert len(candidate['candidate']['plan']['slot']['groups']) == 1
    assert next(n for n in candidate['notes'] if n['id'] == 'a')['start'] == .3
    assert next(n for n in candidate['notes'] if n['id'] == 'b')['velocity'] == 65
    assert store.read_version(project) == original
    store.export_version(project, tmp_path/'export', candidate['version_id'])
    store._verify_midi(candidate, tmp_path/'export'/'version.mid')
