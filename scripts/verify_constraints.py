"""Actual CLI constraint lifecycle on the saved 24-note synthetic reference."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json, sha256
from piano_assistant.constraints import source_reference


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    out = Path(parser.parse_args().out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = ROOT / 'work/0.4-A/trial-2/tagged/piece.json'
    original = read_json(source)
    source_hash = sha256(source)
    baseline_hash = sha256(source.with_name('revised.mid'))
    checks = []

    def cli(name, arguments, expected=0, message=None):
        result = subprocess.run([sys.executable, '-m', 'piano_assistant', *map(str, arguments)],
                                cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + '.stdout.log')).write_bytes(result.stdout)
        (out / (name + '.stderr.log')).write_bytes(result.stderr)
        assert result.returncode == expected, (name, result.stderr)
        if message:
            assert message.encode() in result.stderr, result.stderr
        checks.append(name)

    def config(name, piece, roles, interval):
        path = out / (name + '.json')
        write_json(path, {'version': '1', 'status': 'user_confirmed', 'source': source_reference(piece),
                          'preserve_roles': roles, 'editable_range': interval})
        return path

    interval = {'start': .5, 'end': 3.09}
    unconfirmed = config('unconfirmed-plan', original, ['melody', 'bass'], interval)
    cli('reject-unconfirmed', ['constrain', source, unconfirmed, '--out', out / 'unconfirmed'], 1, 'Review unconfirmed')
    assert not (out / 'unconfirmed').exists()
    # Simulated full role review; this is a validation fixture, never real-user approval.
    unlock = out / 'unlock-for-relabel.json'
    write_json(unlock, {'version': '1', 'status': 'user_confirmed', 'updates': [
        {'note_id': e['note_id'], 'locked': False} for e in original['annotations']['notes'] if e['locked']]})
    cli('unlock-for-relabel', ['annotate', source, unlock, '--out', out / 'unlocked'])
    labels = out / 'labels.json'
    updates = [{'note_id': n['id'], 'locked': any(e['note_id']==n['id'] and e['locked'] for e in original['annotations']['notes']), 'role': {'value': ('melody' if i == 1 else 'bass' if i == 2 else 'inner'),
                'status': 'user_confirmed'}} for i, n in enumerate(original['notes'])]
    write_json(labels, {'version': '1', 'status': 'user_confirmed', 'updates': updates})
    cli('label-fixture', ['annotate', out / 'unlocked/piece.json', labels, '--out', out / 'tagged'])
    tagged_path = out / 'tagged/piece.json'
    tagged = read_json(tagged_path)
    proposal = config('constraints-plan', tagged, ['melody', 'bass'], interval)
    candidate = read_json(proposal)
    candidate['status'] = 'candidate'
    write_json(out / 'candidate.json', candidate)
    cli('reject-candidate', ['constrain', tagged_path, out / 'candidate.json', '--out', out / 'candidate'], 1)
    cli('save-constraints', ['constrain', tagged_path, proposal, '--out', out / 'constrained'])
    saved_path = out / 'constrained/piece.json'
    saved = read_json(saved_path)
    for key in ('notes', 'pedals', 'annotations', 'time_grid', 'source', 'engine', 'duration_seconds', 'tempo', 'meter'):
        assert saved[key] == tagged[key]
    assert sha256(out / 'constrained/revised.mid') == baseline_hash
    comparison = read_json(out / 'constrained/comparison.json')
    assert comparison['changes'] == [] and 'constraints_change' in comparison
    cli('reload', ['analyze', saved_path, '--out', out / 'reloaded'])
    assert read_json(out / 'reloaded/piece.json') == saved
    assert read_json(out / 'reloaded/analysis.json') == read_json(out / 'constrained/analysis.json')
    assert sha256(out / 'reloaded/revised.mid') == baseline_hash
    for name in ('report.md', 'critique_context.md'):
        assert 'protected_notes' in (out / 'reloaded' / name).read_text(encoding='utf-8')
    cli('reject-stale-source', ['constrain', saved_path, proposal, '--out', out / 'stale'], 1, 'source mismatch')
    cli('reject-overwrite', ['constrain', tagged_path, proposal, '--out', out / 'constrained'], 1)
    assert read_json(saved_path) == saved

    def revision(name, path, ident, changes, expected=0, message=None):
        p = out / (name + '-plan.json')
        write_json(p, {'source': source_reference(read_json(path)), 'locked_note_ids': [], 'edits': [{'note_id': ident, 'set': changes}]})
        cli(name, ['revise', path, p, '--out', out / name], expected, message)
        if expected:
            assert not (out / name).exists()
        return out / name / 'piece.json'

    revised_path = revision('allowed-edit', saved_path, 'n000003', {'pitch': tagged['notes'][3]['pitch'] + 1})
    revised = read_json(revised_path)
    assert revised['constraints'] == saved['constraints']
    assert [n for n in revised['notes'] if n['id'] != 'n000003'] == [n for n in saved['notes'] if n['id'] != 'n000003']
    assert len(read_json(out / 'allowed-edit/comparison.json')['changes']) == 1
    revision('reject-melody', revised_path, 'n000001', {'velocity': 99}, 1, 'preserved voice')
    revision('reject-bass', revised_path, 'n000002', {'velocity': 99}, 1, 'preserved voice')
    revision('reject-lock', revised_path, 'n000000', {'velocity': 99}, 1, 'locked')
    revision('reject-outside', revised_path, 'n000006', {'velocity': 99}, 1, 'editable_range')
    revision('reject-move-out', revised_path, 'n000005', {'end': 3.10}, 1, 'editable_range')
    revision('reject-move-in', revised_path, 'n000006', {'start': 3.0, 'end': 3.09}, 1, 'editable_range')
    second_path = revision('second-edit', revised_path, 'n000004', {'velocity': 99})
    cli('final-reload', ['analyze', second_path, '--out', out / 'final-reload'])
    final = read_json(out / 'final-reload/piece.json')
    assert final == read_json(second_path) and final['constraints'] == saved['constraints']
    clear = config('explicit-clear', final, [], None)
    cli('clear-constraints', ['constrain', out / 'final-reload/piece.json', clear, '--out', out / 'cleared'])
    revision('edit-after-clear', out / 'cleared/piece.json', 'n000001', {'velocity': 99})
    revision('lock-after-clear', out / 'cleared/piece.json', 'n000000', {'velocity': 99}, 1, 'locked')
    assert sha256(source) == source_hash
    assert read_json(saved_path) == saved
    evidence = {'scope': 'saved 24-note synthetic reference; simulated confirmation only',
                'source': str(source), 'source_sha256': source_hash, 'source_unchanged': True,
                'baseline_midi_sha256': baseline_hash, 'constraint_save_and_reload_midi_bytes_equal': True,
                'constraint_save_events_grid_labels_locks_unchanged': True, 'analysis_reload_equal': True,
                'only_requested_note_changed': True, 'constraints_survive_repeated_edits': True,
                'explicit_clear_preserves_separate_locks': True, 'checks_passed': checks}
    write_json(out / 'verification.json', evidence)
    print(out / 'verification.json')


if __name__ == '__main__':
    main()
