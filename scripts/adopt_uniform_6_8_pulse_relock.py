"""Adopt the user-accepted 6/8 pulse-relock preview as one project version."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant import project_store
from piano_assistant.correction import apply_correction
from piano_assistant.hesitation import (
    hesitation_plan, uniform_ensemble_timing_proposals)
from piano_assistant.midi_io import export_midi


PROJECT = ROOT / 'work/user-projects/大涌橋路-17-bb53c2c6.piano'
PREVIEW = ROOT / 'work/melody-flow-C/uniform-6-8-pulse-relock-validation/After/version.mid'
OUT = ROOT / 'work/melody-flow-C/adopted-pulse-relock-r26'
EXPECTED_HEAD = 'correction-a5618c45608771b8'
EXPECTED_REVISION = 25
EXPECTED_PROJECT_SHA256 = '9540d62393d5f745ad801bc7cf9243881ec892a073865e564647b9e9fa09e811'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    before_info = project_store.inspect_project(PROJECT)
    before_hash = sha256(PROJECT)
    if (before_info['head'], before_info['revision'], before_hash) != (
            EXPECTED_HEAD, EXPECTED_REVISION, EXPECTED_PROJECT_SHA256):
        raise ValueError('Project changed since the accepted preview; adoption stopped')

    piece = project_store.read_version(PROJECT)
    result = uniform_ensemble_timing_proposals(
        piece, pulse_relock_ranges=[(47, 60)],
        melody_freeze_ranges=[(47, 60)])
    plan = hesitation_plan(piece, result['proposals'])
    expected = apply_correction(piece, plan)

    with tempfile.TemporaryDirectory() as temporary:
        expected_midi = Path(temporary) / 'expected.mid'
        export_midi(expected, expected_midi)
        if expected_midi.read_bytes() != PREVIEW.read_bytes():
            raise ValueError('Accepted preview no longer matches the generated adoption plan')

    transaction = project_store.correct_project(
        PROJECT, plan, EXPECTED_REVISION)
    saved = project_store.read_version(PROJECT)
    after_info = project_store.inspect_project(PROJECT)
    if saved != expected:
        raise ValueError('Saved project version differs from the accepted plan')
    if (transaction['head'], transaction['revision']) != (
            expected['version_id'], EXPECTED_REVISION + 1):
        raise ValueError('Unexpected project transaction result')

    OUT.mkdir(parents=True, exist_ok=False)
    export = project_store.export_version(PROJECT, OUT / 'saved-export')
    saved_midi = OUT / 'saved-export/version.mid'
    verification = {
        'accepted_preview': str(PREVIEW.resolve()),
        'before': {
            'project_sha256': before_hash,
            'head': before_info['head'],
            'revision': before_info['revision'],
        },
        'after': {
            'project_sha256': sha256(PROJECT),
            'head': after_info['head'],
            'revision': after_info['revision'],
            'history_last': after_info['history'][-1],
        },
        'proposal_count': len(result['proposals']),
        'operation_count': len(plan['operations']),
        'melody_changes_47_60': sum(
            row['melody_note_id'] is not None and
            47 <= row['start_before'] < 60 for row in result['proposals']),
        'saved_piece_equals_prevalidated_piece': saved == expected,
        'saved_midi_equals_accepted_preview': saved_midi.read_bytes() == PREVIEW.read_bytes(),
        'saved_midi_sha256': sha256(saved_midi),
        'export': export,
        'transaction': transaction,
        'user_feedback': '可以 很棒 完美',
    }
    (OUT / 'plan.json').write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (OUT / 'verification.json').write_text(
        json.dumps(verification, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(verification, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
