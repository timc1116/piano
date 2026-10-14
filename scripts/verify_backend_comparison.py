"""Audit saved matrix completeness, provenance, metric reproducibility and MIDI output."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.backends import get_backend
from piano_assistant.backends.base import TranscriptionRequest, validate_result
from piano_assistant.model import read_json, sha256, write_json
from benchmark import metrics
from verify_transkun_trial import main as verify_transkun


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory')
    args = parser.parse_args()
    root = Path(args.directory).resolve()
    result = read_json(root / 'comparison.json')
    cases = read_json(ROOT / 'examples/fixtures/manifest.json')['cases'] + ['real_pistachio_15s']
    expected = {(name, backend) for name in cases for backend in ('basic-pitch', 'transkun')}
    actual = [(j['case'], j['backend']) for j in result['jobs']]
    assert result['state'] == 'complete' and len(actual) == len(expected) and set(actual) == expected
    for job in result['jobs']:
        assert job['status'] == 'passed' and job['exit_code'] == 0
        output = root / (job['case'] + '--' + job['backend'])
        piece = read_json(output / 'piece.json')
        source = Path(piece['source']['path'])
        validate_result(piece, TranscriptionRequest(source, output), get_backend(job['backend']).capabilities)
        assert sha256(source) == result['protocol']['inputs'][job['case']]['audio_sha256']
        assert job['engine'] == piece['engine'] and job['notes'] == len(piece['notes'])
        assert job['pedal_events'] == len(piece['pedals'])
        if job['reference_available']:
            reference = ROOT / 'examples/fixtures' / (job['case'] + '.mid')
            assert sha256(reference) == result['protocol']['inputs'][job['case']]['reference_sha256']
            assert metrics(reference, output / 'transcription.mid') == job['metrics']
        else:
            assert job['metrics'] is None
        if job['backend'] == 'transkun':
            original = sys.argv
            try:
                sys.argv = ['verify_transkun_trial.py', str(output)]
                verify_transkun()
            finally:
                sys.argv = original
    write_json(root / 'verification.json', {'status': 'passed', 'jobs': len(actual),
               'synthetic_jobs': 20, 'unlabelled_real_jobs': 2, 'transkun_midi_checks': 11,
               'limitations': 'No real-piano accuracy, physical pedal accuracy or comparable offsets established.'})
    print('Comparison audit passed: 22 jobs')


if __name__ == '__main__':
    main()
