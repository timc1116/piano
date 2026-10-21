import copy

import pretty_midi
import pytest

from piano_assistant.annotations import annotate
from piano_assistant.constraints import constrain, source_reference
from piano_assistant.model import read_json, write_json, validate_piece
from piano_assistant.pipeline import run_analysis
from piano_assistant.revision import apply_edits, compare
from piano_assistant.time_grid import confirm_grid


@pytest.fixture
def piece(tmp_path):
    midi = pretty_midi.PrettyMIDI()
    piano = pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(80, pitch, i * .5, i * .5 + .4)
                   for i, pitch in enumerate((48, 72, 60, 64))]
    midi.instruments.append(piano)
    path = tmp_path / 'input.mid'
    midi.write(str(path))
    from piano_assistant.midi_io import import_midi
    return import_midi(path)


def tagged(piece):
    # Intentionally low melody and high bass: no inference from register.
    return annotate(piece, {'version': '1', 'status': 'user_confirmed', 'updates': [
        {'note_id': n['id'], 'role': {'value': role, 'status': 'user_confirmed'}}
        for n, role in zip(piece['notes'], ('melody', 'bass', 'inner', 'inner'))]})


def plan(piece, roles=None, interval=None):
    return {'version': '1', 'status': 'user_confirmed', 'source': source_reference(piece),
            'preserve_roles': roles or [], 'editable_range': interval}


def edit(ident, **changes):
    return {'edits': [{'note_id': ident, 'set': changes}]}


def test_source_bound_atomic_deterministic_and_immutable(piece):
    original = copy.deepcopy(piece)
    proposal = plan(piece, interval={'start': .5, 'end': 1.4})
    result = constrain(piece, proposal)
    assert result == constrain(piece, proposal) and piece == original
    assert result['notes'] == piece['notes'] and result['source'] == piece['source']
    assert result['parent_version'] == piece['version_id']
    assert compare(piece, result)['changes'] == []
    assert 'constraints_change' in compare(piece, result)
    proposal['editable_range']['start'] = 0
    assert result['constraints']['editable_range']['start'] == .5
    stale = plan(piece)
    with pytest.raises(ValueError, match='source mismatch'):
        constrain(result, stale)
    modified = copy.deepcopy(piece)
    modified['notes'][0]['velocity'] = 81  # Even unchanged version IDs cannot hide changed contents.
    with pytest.raises(ValueError, match='source mismatch'):
        constrain(modified, plan(piece))


@pytest.mark.parametrize('status', ['unknown', 'candidate', 'absent'])
def test_unconfirmed_roles_never_used_for_preservation(piece, status):
    piece = tagged(piece)
    if status == 'absent':
        piece['annotations']['notes'].pop()
    else:
        piece['annotations']['notes'][-1]['role'] = {'status': status, 'value': None if status == 'unknown' else 'inner'}
    before = copy.deepcopy(piece)
    with pytest.raises(ValueError, match='Review unconfirmed role labels'):
        constrain(piece, plan(piece, ['melody']))
    assert piece == before
    # Range-only constraints do not require role or hand labels.
    constrain(piece, plan(piece, interval={'start': 0, 'end': 1}))


@pytest.mark.parametrize('changes', [{'pitch': 49}, {'start': .1}, {'end': .3}, {'velocity': 81}, {'pitch': 48}])
def test_preserved_voices_reject_all_edits_and_same_value(piece, changes):
    piece = tagged(piece)
    saved = constrain(piece, plan(piece, ['melody', 'bass']))
    assert saved['constraints']['protected_notes'] == [
        {'note_id': 'n000000', 'role': 'melody'}, {'note_id': 'n000001', 'role': 'bass'}]
    with pytest.raises(ValueError, match='preserved voice'):
        apply_edits(saved, {**(edit('n000000', **changes)), "source": source_reference(saved)})
    with pytest.raises(ValueError, match='preserved voice'):
        apply_edits(saved, {**(edit('n000001', velocity=90)), "source": source_reference(saved)})
    assert saved['notes'] == piece['notes']


@pytest.mark.parametrize('ident,changes', [
    ('n000000', {'start': .5, 'end': .8}),  # Cannot import outside notes into the range.
    ('n000003', {'velocity': 90}),
    ('n000001', {'start': .49}),
    ('n000002', {'end': 1.4000001}),
    ('n000002', {'start': 1.4, 'end': 1.5}),
])
def test_range_checks_before_and_after_full_interval(piece, ident, changes):
    saved = constrain(piece, plan(piece, interval={'start': .5, 'end': 1.4}))
    with pytest.raises(ValueError, match='editable_range'):
        apply_edits(saved, {**(edit(ident, **changes)), "source": source_reference(saved)})


def test_boundary_straddling_and_exact_containment(piece):
    saved = constrain(piece, plan(piece, interval={'start': .2, 'end': .7}))
    for ident in ('n000000', 'n000001'):
        with pytest.raises(ValueError, match='editable_range'):
            apply_edits(saved, {**(edit(ident, velocity=90)), "source": source_reference(saved)})
    saved = constrain(piece, plan(piece, interval={'start': .5, 'end': 1.4}))
    result = apply_edits(saved, {**(edit('n000001', start=.5, end=1.4)), "source": source_reference(saved)})
    assert result['notes'][1]['end'] == 1.4


def test_constraints_survive_reload_grid_relabel_unlock_and_repeated_edits(piece, tmp_path):
    piece = tagged(piece)
    piece = annotate(piece, {'version': '1', 'status': 'user_confirmed',
                            'updates': [{'note_id': 'n000003', 'locked': True}]})
    saved = constrain(piece, plan(piece, ['melody', 'bass'], {'start': 0, 'end': piece['duration_seconds']}))
    path = tmp_path / 'saved.json'
    write_json(path, saved)
    run_analysis(path, tmp_path / 'reloaded')
    loaded = read_json(tmp_path / 'reloaded/piece.json')
    assert loaded == saved
    assert read_json(tmp_path / 'reloaded/analysis.json')['constraints'] == saved['constraints']
    report = (tmp_path / 'reloaded/report.md').read_text(encoding='utf-8')
    assert '已保存的修改约束' in report
    loaded = confirm_grid(loaded, {'version': '1', 'status': 'user_confirmed', 'origin_seconds': .2,
                                  'tempo_map': [{'beat': 0, 'bpm': 60}], 'meter_map': [], 'pickup_quarters': 0})
    with pytest.raises(ValueError, match='preserved voice'):
        annotate(loaded, {'version': '1', 'status': 'user_confirmed', 'updates': [
            {'note_id': 'n000000', 'role': {'value': 'inner', 'status': 'user_confirmed'}, 'locked': False}]})
    for velocity in (90, 91):
        loaded = apply_edits(loaded, {**(edit('n000002', velocity=velocity)), "source": source_reference(loaded)})
        assert loaded['constraints'] == saved['constraints']
        with pytest.raises(ValueError, match='preserved voice'):
            apply_edits(loaded, {**(edit('n000000', pitch=49)), "source": source_reference(loaded)})
        with pytest.raises(ValueError, match='locked'):
            apply_edits(loaded, {**(edit('n000003', pitch=65)), "source": source_reference(loaded)})
    # Clearing the intent layer is explicit and cannot remove a separate note lock.
    cleared = constrain(loaded, plan(loaded))
    apply_edits(cleared, {**(edit('n000000', pitch=49)), "source": source_reference(cleared)})
    with pytest.raises(ValueError, match='locked'):
        apply_edits(cleared, {**(edit('n000003', pitch=65)), "source": source_reference(cleared)})


def test_pitch_edit_of_inner_does_not_reresolve_saved_roles(piece):
    piece = tagged(piece)
    saved = constrain(piece, plan(piece, ['melody']))
    changed = apply_edits(saved, {**(edit('n000002', pitch=61)), "source": source_reference(saved)})
    assert changed['annotations']['notes'][2]['role']['status'] == 'candidate'
    apply_edits(changed, {**(edit('n000002', pitch=62)), "source": source_reference(changed)})
    with pytest.raises(ValueError, match='Review unconfirmed'):
        constrain(changed, plan(changed, ['melody']))


@pytest.mark.parametrize('interval', [{}, {'start': True, 'end': 1}, {'start': 0, 'end': float('nan')},
                                      {'start': 0, 'end': float('inf')}, {'start': -1, 'end': 1},
                                      {'start': 1, 'end': 1}, {'start': 0, 'end': 100},
                                      {'start': 0, 'end': 1, 'unit': 'bars'}])
def test_invalid_range_rejected(piece, interval):
    with pytest.raises(ValueError):
        constrain(piece, plan(piece, interval=interval))


@pytest.mark.parametrize('roles', [['melody', 'melody'], ['inner'], [True], 'melody'])
def test_invalid_roles_rejected(piece, roles):
    proposal = plan(piece)
    proposal['preserve_roles'] = roles
    with pytest.raises(ValueError):
        constrain(piece, proposal)


def test_absent_role_candidate_operation_and_incomplete_plan_rejected(piece):
    piece = tagged(piece)
    for e in piece['annotations']['notes']:
        e['role']['value'] = 'inner'
    with pytest.raises(ValueError, match='Each preserved role'):
        constrain(piece, plan(piece, ['melody']))
    proposal = plan(piece)
    proposal['status'] = 'candidate'
    with pytest.raises(ValueError):
        constrain(piece, proposal)
    proposal = plan(piece)
    del proposal['editable_range']
    with pytest.raises(ValueError):
        constrain(piece, proposal)


@pytest.mark.parametrize('field,value', [('protected_notes', []), ('protected_notes', [{'note_id': 'missing', 'role': 'melody'}]),
                                        ('status', 'candidate'), ('source', {}), ('editable_range', {'start': 1, 'end': 0})])
def test_saved_constraints_validate_on_load(piece, field, value):
    piece = tagged(piece)
    saved = constrain(piece, plan(piece, ['melody']))
    saved['constraints'][field] = value
    with pytest.raises(ValueError):
        validate_piece(saved)


def test_revision_cannot_override_constraints_and_failures_atomic(piece):
    saved = constrain(piece, plan(piece, interval={'start': .5, 'end': 1.4}))
    for field in ('constraints', 'preserve_roles', 'editable_range'):
        proposal = edit('n000001', pitch=73)
        proposal[field] = None
        with pytest.raises(ValueError, match='Use constrain'):
            apply_edits(saved, {**(proposal), "source": source_reference(saved)})
    before = copy.deepcopy(saved)
    proposal = {'edits': [{'note_id': 'n000001', 'set': {'pitch': 73}},
                          {'note_id': 'n000000', 'set': {'velocity': 90}}]}
    with pytest.raises(ValueError):
        apply_edits(saved, {**(proposal), "source": source_reference(saved)})
    assert saved == before
