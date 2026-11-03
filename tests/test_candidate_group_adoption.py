import json
import sqlite3

import pytest

from piano_assistant import project_store as store
from piano_assistant.candidate_store import save_batch
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_candidates import CALL, baseline, request_for, response
from tests.test_project_store import inputs, project


class Player:
    device_name = 'test'
    def stop(self): pass
    def close(self): pass
    def status(self): return {'mode': 'stopped', 'position_ms': 0}


def generated_with_two_groups(project, baseline):
    request = request_for(baseline)
    reply = response(request)
    for slot, pitch in zip(reply['candidates'], (72, 73, 74)):
        slot['groups'].append({
            'id': 'g2', 'reason': 'Independent upper response',
            'operations': [{
                'op': 'add', 'note_id': 'response-' + slot['strategy'].lower(),
                'set': {'pitch': pitch, 'start': 2.25, 'end': 2.5, 'velocity': 60},
                'reason': 'synthetic independent group',
            }],
        })
    result = save_batch(project, request, reply, CALL, 1)
    return result['slots'][0]['version_id']


def test_partial_group_adoption_applies_only_complete_selected_groups(project, baseline):
    candidate_id = generated_with_two_groups(project, baseline)
    candidate = store.read_version(project, candidate_id)
    feedback = store.save_candidate_feedback(
        project, candidate_id, 'needs_changes', 'Keep g1 but reject the upper response',
        {'start': 0, 'end': 3}, 2)['feedback']

    result = store.decide_candidate_groups(project, candidate_id, ['g1'], 3)
    adopted = store.read_version(project)
    decisions = store.list_candidate_group_decisions(project, candidate_id)

    assert result['revision'] == 4 and adopted['version_id'].startswith('group-adoption-')
    assert next(note for note in adopted['notes'] if note['id'] == 'a')['pitch'] == 61
    assert not any(note['id'].startswith('response-') for note in adopted['notes'])
    assert adopted['parent_version'] == baseline['version_id']
    assert adopted['adoption']['plan']['decisions'] == [
        {'group_id': 'g1', 'decision': 'accept'},
        {'group_id': 'g2', 'decision': 'reject'},
    ]
    assert decisions[0]['result_version_id'] == adopted['version_id']
    assert store.list_candidate_feedback(project, candidate_id) == [feedback]
    assert [row['action'] for row in store.inspect_project(project)['history'][-2:]] == [
        'feedback', 'adopt_groups']
    assert store.read_version(project, candidate_id) == candidate


def test_reject_all_groups_records_final_decision_without_moving_head(project, baseline):
    candidate_id = generated_with_two_groups(project, baseline)
    before = store.read_version(project)
    result = store.decide_candidate_groups(project, candidate_id, [], 2)

    assert result['head'] == before['version_id'] and store.read_version(project) == before
    assert result['comparison']['changes'] == []
    record = store.list_candidate_group_decisions(project, candidate_id)[0]
    assert record['result_version_id'] is None
    assert all(row['decision'] == 'reject' for row in record['plan']['decisions'])
    assert store.inspect_project(project)['history'][-1]['action'] == 'reject_groups'
    with pytest.raises(ValueError, match='already been decided'):
        store.decide_candidate_groups(project, candidate_id, ['g2'], 3)
    with pytest.raises(ValueError, match='final decision'):
        store.adopt_candidate(project, candidate_id, 3)


def test_group_route_cannot_redecide_a_whole_adopted_candidate(project, baseline):
    candidate_id = generated_with_two_groups(project, baseline)
    store.adopt_candidate(project, candidate_id, 2)
    store.restore_project(project, baseline['version_id'], 3)
    with pytest.raises(ValueError, match='already been adopted'):
        store.decide_candidate_groups(project, candidate_id, ['g1'], 4)


@pytest.mark.parametrize('failure', ['unknown', 'stale', 'render'])
def test_group_decision_failure_rolls_back_everything(project, baseline, monkeypatch, failure):
    candidate_id = generated_with_two_groups(project, baseline)
    before = project.read_bytes()
    if failure == 'render':
        original_render = store._render_midi
        def fail_group_result(piece):
            if piece['version_id'].startswith('group-adoption-'):
                raise OSError('render failed')
            return original_render(piece)
        monkeypatch.setattr(store, '_render_midi', fail_group_result)
    accepted = ['missing'] if failure == 'unknown' else ['g1']
    revision = 1 if failure == 'stale' else 2
    with pytest.raises((ValueError, OSError)):
        store.decide_candidate_groups(project, candidate_id, accepted, revision)
    assert project.read_bytes() == before


def test_group_decision_archive_replay_rejects_tampering(project, baseline):
    candidate_id = generated_with_two_groups(project, baseline)
    store.decide_candidate_groups(project, candidate_id, ['g1'], 2)
    with sqlite3.connect(project) as db:
        raw = db.execute('SELECT record FROM candidate_group_decisions').fetchone()[0]
        record = json.loads(raw)
        record['plan']['decisions'][0]['decision'] = 'reject'
        changed = store._json(record).encode('utf-8')
        db.execute('UPDATE candidate_group_decisions SET record=?, sha256=?',
                   (changed, store._hash(changed)))
    with pytest.raises(ValueError):
        store.inspect_project(project)


def test_ui_submits_selected_groups_as_one_atomic_decision(project, baseline, monkeypatch):
    candidate_id = generated_with_two_groups(project, baseline)
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesno',
                        lambda *args, **kwargs: True)
    try:
        window.session.refresh(candidate_id)
        window.refresh_view()
        assert window.candidate_group_list.size() == 2
        window.candidate_group_list.selection_set(1)
        window.decide_candidate_groups()
        saved = window.session.piece
        assert next(note for note in saved['notes'] if note['id'] == 'a')['pitch'] == 60
        assert any(note['id'] == 'response-conservative' for note in saved['notes'])
        assert store.inspect_project(project)['history'][-1]['action'] == 'adopt_groups'
    finally:
        window.close()
