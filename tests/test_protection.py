import copy
import json
import subprocess
import sys

import pytest

from piano_assistant.annotations import annotate
from piano_assistant.constraints import source_reference, constrain
from piano_assistant.correction import apply_correction, correct_file
from piano_assistant.midi_io import export_midi, import_midi, MidiExportError
from piano_assistant.model import new_piece, read_json, write_json
from piano_assistant.pipeline import run_analysis
from piano_assistant.protection import protect, validate_transition
from piano_assistant.revision import apply_edits, compare, revise_file


@pytest.fixture
def piece(tmp_path):
    source = tmp_path / 'source.wav'
    source.write_bytes(b'protection symbolic fixture')
    p = new_piece(source, {'name': 'fixture'}, 6)
    p['notes'] = [dict(id=ident, pitch=pitch, start=start, end=end, velocity=80)
                  for ident, pitch, start, end in [('cross', 60, .5, 1.5), ('in', 64, 2, 3),
                                                  ('after', 67, 4, 5)]]
    p['pedals'] = [{'time': 0, 'value': 127}, {'time': 6, 'value': 0}]
    return p


def policy(p, mode='Strict', selection=None, allowed=None, included=None, locks=None, ranges=None):
    selection = selection or {'start': 1, 'end': 4}
    return dict(version='1', status='user_confirmed', source=source_reference(p), mode=mode,
                selection=selection, allowed_range=allowed or (dict(start=0, end=6) if mode == 'Free' else selection),
                included_notes=included or [], locked_note_ids=locks or [], locked_ranges=ranges or [])


def correction(p, op='update', ident='in', changes=None):
    operation = dict(op=op, note_id=ident, reason='engineering test only')
    if op != 'delete':
        operation['set'] = changes or {'velocity': 81}
    return dict(version='1', kind='transcription_correction', source=source_reference(p), operations=[operation])


def test_strict_before_after_add_delete_and_half_open(piece):
    p = protect(piece, policy(piece))
    before = copy.deepcopy(p)
    for proposal in (correction(p, ident='cross'), correction(p, 'delete', 'cross'),
                     correction(p, ident='after'), correction(p, changes={'end': 4.01}),
                     correction(p, 'add', 'new', dict(pitch=50, velocity=70, start=4, end=5))):
        with pytest.raises(ValueError, match='allowed_range'):
            apply_correction(p, proposal)
    added = apply_correction(p, correction(p, 'add', 'new', dict(pitch=50, velocity=70, start=3, end=4)))
    assert len(added['notes']) == 4
    assert p == before
    assert len(apply_correction(p, correction(p, 'delete'))['notes']) == 2


@pytest.mark.parametrize('mode', ['Strict', 'Adjacent', 'Free'])
@pytest.mark.parametrize('operation', ['update', 'delete', 'add', 'move', 'labels'])
def test_all_modes_honor_note_and_fragment_locks(piece, mode, operation):
    p = protect(piece, policy(piece, mode, ranges=[dict(start=2.5, end=3.5)], locks=['after']))
    if operation == 'labels':
        with pytest.raises(ValueError, match='locked'):
            annotate(p, dict(version='1', status='user_confirmed', updates=[
                dict(note_id='in', role=dict(value='inner', status='user_confirmed'))]))
        return
    proposal = correction(p, operation if operation in ('update', 'delete') else 'update')
    if operation == 'add':
        proposal = correction(p, 'add', 'new', dict(pitch=50, velocity=70, start=3, end=4))
    if operation == 'move':
        proposal = correction(p, ident='cross', changes=dict(start=2, end=3))
    with pytest.raises(ValueError):
        apply_correction(p, proposal)
    with pytest.raises(ValueError, match='locked'):
        apply_correction(p, correction(p, ident='after'))


def test_adjacent_actual_range_and_diff(piece):
    p = protect(piece, policy(piece, 'Adjacent', allowed=dict(start=0, end=5)))
    result = apply_correction(p, correction(p, ident='after'))
    delta = compare(p, result)
    assert delta['changes'][0]['outside_selection'] is True
    assert delta['editing_scope']['allowed_range'] == dict(start=0, end=5)
    result = apply_correction(p, correction(p))
    assert compare(p, result)['changes'][0]['outside_selection'] is False


def test_crossing_explicit_snapshot_no_creep_or_new_note_exception(piece):
    p = protect(piece, policy(piece, included=[dict(id='cross', start=.5, end=1.5)]))
    result = apply_correction(p, correction(p, ident='cross', changes=dict(start=.6)))
    with pytest.raises(ValueError, match='allowed_range'):
        apply_correction(result, correction(result, ident='cross', changes=dict(start=.4)))
    deleted = apply_correction(p, correction(p, 'delete', 'cross'))
    with pytest.raises(ValueError, match='allowed_range'):
        apply_correction(deleted, correction(deleted, 'add', 'cross', dict(pitch=60, start=.5, end=1.5, velocity=80)))
    assert compare(p, result)['changes'][0]['outside_selection'] is True


@pytest.mark.parametrize('change', [dict(mode='Experimental'), dict(allowed_range=dict(start=0,end=6)),
                                    dict(selection=None), dict(included_notes=[dict(id='in', start=2,end=3)]),
                                    dict(included_notes=[dict(id='cross', start=.4,end=1.5)]),
                                    dict(locked_ranges=[None]), dict(locked_note_ids=['missing']), dict(extra=True)])
def test_bad_configuration_rejected(piece, change):
    proposal = policy(piece)
    proposal.update(change)
    with pytest.raises(ValueError):
        protect(piece, proposal)


@pytest.mark.parametrize('field,value', [('tempo', {'bpm': 99}), ('pedals', []), ('time_grid', None),
                                        ('protection', None), ('duration_seconds', 7), ('source', {})])
def test_independent_checker_rejects_global_or_permission_changes(piece, field, value):
    p = protect(piece, policy(piece))
    other = copy.deepcopy(p)
    if field == 'time_grid':
        other[field] = dict(version='1', status='user_confirmed', origin_seconds=0,
                            tempo_map=[dict(beat=0,bpm=99)], meter_map=[], pickup_quarters=0)
    elif value is None:
        other.pop(field, None)
    else:
        other[field] = value
    with pytest.raises(ValueError):
        validate_transition(p, other)


def test_independent_checker_actual_notes_and_voice_ownership(piece):
    p = protect(piece, policy(piece, locks=['in']))
    for field, value in [('pitch', 65), ('start', 2.1), ('end', 3.1), ('velocity', 81), ('track', 1)]:
        other = copy.deepcopy(p)
        other['notes'][1][field] = value
        with pytest.raises(ValueError):
            validate_transition(p, other)
    other = copy.deepcopy(p)
    other['notes'].pop(1)
    with pytest.raises(ValueError):
        validate_transition(p, other)
    with pytest.raises(ValueError, match='locked'):
        annotate(p, dict(version='1', status='user_confirmed', updates=[
            dict(note_id='in', hand=dict(value='left', status='user_confirmed'))]))


def test_preserved_voice_deletion_and_unknown_insertion_rejected(piece):
    tagged = annotate(piece, dict(version='1', status='user_confirmed', updates=[
        dict(note_id=n['id'], role=dict(value='melody' if n['id']=='in' else 'inner', status='user_confirmed'))
        for n in piece['notes']]))
    p = constrain(tagged, dict(version='1', status='user_confirmed', source=source_reference(tagged),
                              preserve_roles=['melody'], editable_range=None))
    for proposal in [correction(p, 'delete'), correction(p, 'add', 'new', dict(pitch=50,start=3,end=4,velocity=80))]:
        with pytest.raises(ValueError, match='preserved voice'):
            apply_correction(p, proposal)


def test_revise_source_unknown_fields_numeric_and_no_disk_on_failure(piece, tmp_path):
    good = dict(source=source_reference(piece), edits=[dict(note_id='in', set=dict(velocity=81))])
    result = apply_edits(piece, good)
    assert result['notes'][1]['velocity'] == 81
    proposals = [dict(edits=good['edits']), {**good, 'source': source_reference(result)}, {**good, 'bogus': 1},
                 {**good, 'edits': [dict(note_id='in', set=dict(start=True))]},
                 {**good, 'edits': [{**good['edits'][0], 'extra': True}]}]
    source, plan = tmp_path/'piece.json', tmp_path/'plan.json'
    write_json(source, piece)
    for i, proposal in enumerate(proposals):
        write_json(plan, proposal)
        out = tmp_path/str(i)
        with pytest.raises(ValueError):
            revise_file(source, plan, out)
        assert not out.exists()


def test_all_export_paths_reject_overlap_or_short_tick_and_preserve_json(piece, tmp_path):
    for kind in ('overlap', 'short'):
        p = copy.deepcopy(piece)
        p['notes'][1].update(pitch=60, start=1, end=1.2)
        if kind == 'short':
            p['notes'][1].update(pitch=64, start=2, end=2.00001)
        destination = tmp_path/(kind+'.mid')
        destination.write_bytes(b'existing')
        with pytest.raises(MidiExportError):
            export_midi(p, destination)
        assert destination.read_bytes() == b'existing'
        source = tmp_path/(kind+'.json')
        write_json(source,p)
        out = tmp_path/kind
        summary = run_analysis(source,out)
        assert summary['state']=='analysis_only' and not list(out.glob('*.mid'))
        assert read_json(out/'piece.json')==p
        proposal = tmp_path/(kind+'-plan.json')
        write_json(proposal,correction(p))
        with pytest.raises(MidiExportError):
            correct_file(source,proposal,tmp_path/(kind+'-correct'))
        assert not (tmp_path/(kind+'-correct')).exists()


def test_safe_metadata_versions_keep_identical_midi(piece, tmp_path):
    protected = protect(piece,policy(piece))
    for name,p in [('before',piece),('after',protected)]:
        export_midi(p,tmp_path/(name+'.mid'))
    assert (tmp_path/'before.mid').read_bytes()==(tmp_path/'after.mid').read_bytes()
    restored=import_midi(tmp_path/'after.mid')
    assert [(n['pitch'],n['start'],n['end']) for n in restored['notes']]==[(60,.5,1.5),(64,2,3),(67,4,5)]


def test_protect_cli_saved_reload(piece,tmp_path):
    source,plan=tmp_path/'piece.json',tmp_path/'policy.json'
    write_json(source,piece)
    write_json(plan,policy(piece,locks=['in']))
    out=tmp_path/'protected'
    result=subprocess.run([sys.executable,'-m','piano_assistant','protect',str(source),str(plan),'--out',str(out)],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr
    saved=read_json(out/'piece.json')
    assert read_json(out/'analysis.json')['protection']==saved['protection']
    assert 'allowed_range' in (out/'report.md').read_text(encoding='utf-8')
    with pytest.raises(ValueError,match='locked'):
        apply_correction(saved,correction(saved))
