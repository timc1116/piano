from copy import deepcopy

import pytest

from piano_assistant.arrangement_plan import compile_phrase
from piano_assistant.candidates import apply_candidate, build_request
from piano_assistant.constraints import source_reference
from piano_assistant.model import new_piece
from piano_assistant.protection import protect
from piano_assistant.midi_io import export_midi
from piano_assistant.project_store import _verify_midi


@pytest.fixture
def phrase(tmp_path):
    audio = tmp_path/'fixture.wav'
    audio.write_bytes(b'hand-authored fixture, not a recording')
    p = new_piece(audio, {'name': 'fixture'}, 8)
    p['notes'] = [dict(id=f'a{i}-{j}', pitch=pitch, start=i*2., end=i*2+1.8,
                       velocity=65, track=0, program=0, origin='audio_transcription')
                  for i in range(4) for j, pitch in enumerate((48, 55, 60))]
    p['notes'] += [dict(id=f'm{i}', pitch=72+i%3, start=float(i), end=i+.8,
                        velocity=80, track=0, program=0, origin='audio_transcription')
                   for i in range(8)]
    p['notes'].sort(key=lambda n: (n['start'], n['pitch'], n['id']))
    p = protect(p, dict(version='1', status='user_confirmed', source=source_reference(p),
        mode='Strict', selection=dict(start=0, end=8), allowed_range=dict(start=0, end=8),
        included_notes=[], locked_note_ids=[f'm{i}' for i in range(8)], locked_ranges=[]))
    r = build_request(p, 0, 'Synthetic explicit accompaniment replacement')
    q = dict(version='phrase_target_1', request_sha256=r['sha256'], source=r['source'],
             span=dict(start=0, end=8), source_note_ids=[n['id'] for n in p['notes'] if n['id'][0]=='a'],
             anchor_note_ids=[f'm{i}' for i in range(8)],
             brief=dict(source_basis='Author-selected synthetic accompaniment', preserve='8 melody anchors',
                        direction='Replace block attacks with a broken pattern', arrival='Retain next phrase boundary',
                        uncertainty='Engineering fixture only; no aesthetic claim'),
             events=[dict(id=f'e{i}-{j}', source_note_id=None, pitch=pitch,
                          start=i*2+j*.3, end=i*2+j*.3+.25, velocity=60)
                     for i in range(4) for j, pitch in enumerate((48, 55, 60, 55, 60, 55))])
    return p, r, q


def test_complete_replacement_atomic_mapping_and_midi(phrase, tmp_path):
    p, r, q = phrase
    before = deepcopy((p, r, q))
    plan, audit = compile_phrase(p, r, q)
    assert len(plan['slot']['groups']) == 1
    assert audit['operation_count'] == 36 and len(audit['deleted_note_ids']) == 12
    assert audit['target_events_exact'] and audit['anchors_unchanged']
    result = apply_candidate(p, plan)
    assert len(result['notes']) == 32
    export_midi(result, tmp_path/'result.mid')
    _verify_midi(result, tmp_path/'result.mid')
    assert (p, r, q) == before


@pytest.mark.parametrize('bad', ['lock', 'span', 'target_time', 'unknown', 'duplicate', 'anchor',
                               'binding', 'bool', 'overlap', 'metadata', 'tiny', 'reuse'])
def test_reject_without_mutation(phrase, bad):
    p, r, q = phrase
    if bad == 'lock': q['source_note_ids'].append('m0'); q['anchor_note_ids'].remove('m0')
    elif bad == 'span': q['span']['end'] = 7
    elif bad == 'target_time': q['events'][0]['start'] = -1
    elif bad == 'unknown': q['source_note_ids'][0] = 'missing'
    elif bad == 'duplicate': q['events'][1]['id'] = q['events'][0]['id']
    elif bad == 'anchor': q['anchor_note_ids'].append(q['source_note_ids'][0])
    elif bad == 'binding': q['request_sha256'] = '0'*64
    elif bad == 'bool': q['events'][0]['velocity'] = True
    elif bad == 'overlap': q['events'][0].update(pitch=72, end=.7)
    elif bad == 'metadata': q['events'][0]['track'] = 1
    elif bad == 'tiny': q['events'][0]['end'] = .00001
    elif bad == 'reuse':
        q['events'][0]['source_note_id'] = q['source_note_ids'][0]
        q['events'][1]['source_note_id'] = q['source_note_ids'][0]
    before = deepcopy((p, r, q))
    with pytest.raises(ValueError): compile_phrase(p, r, q)
    assert (p, r, q) == before


def test_retain_update_subtraction_and_noop(phrase):
    p, r, q = phrase
    q['events'] = [dict(id=n['id'], source_note_id=n['id'],
                        **{k:n[k] for k in ('pitch', 'velocity', 'start', 'end')})
                   for n in p['notes'] if n['id'] in q['source_note_ids']]
    with pytest.raises(ValueError, match='retains original'): compile_phrase(p, r, q)
    q['events'][0]['velocity'] -= 5
    _, audit = compile_phrase(p, r, q)
    assert audit['operation_count'] == 1
    assert sum(m['action']=='retain' for m in audit['mapping']) == 11
    q['events'] = []
    _, audit = compile_phrase(p, r, q)
    assert audit['operation_count'] == 12 and audit['mapping'] == []


def test_budget_128_accepted_129_rejected_not_split(phrase):
    p, r, q = phrase
    q['events'] = [dict(id=f'e{i}', source_note_id=None, pitch=48,
                        start=i*.06, end=i*.06+.04, velocity=60) for i in range(116)]
    plan, audit = compile_phrase(p, r, q)
    assert audit['operation_count'] == 128 and len(plan['slot']['groups']) == 1
    q['events'].append(dict(id='extra', source_note_id=None, pitch=48, start=7., end=7.04, velocity=60))
    with pytest.raises(ValueError, match='129 operations'): compile_phrase(p, r, q)
