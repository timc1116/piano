"""Actual CLI evidence for 0.5-A. No transcription or user-label approval."""

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.model import new_piece, read_json, sha256, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    out = Path(parser.parse_args().out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    checks = []

    def check(name, condition):
        checks.append({'name': name, 'passed': bool(condition)})
        write_json(out / 'checks.json', checks)
        assert condition, name

    def cli(name, source):
        result = subprocess.run([sys.executable, '-m', 'piano_assistant', 'analyze', str(source),
                                 '--out', str(out / name)], cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + '.stdout.log')).write_bytes(result.stdout)
        (out / (name + '.stderr.log')).write_bytes(result.stderr)
        check(name + ': CLI exit', result.returncode == 0)
        return read_json(out / name / 'analysis.json')

    seed = out / 'fixture-source.txt'
    seed.write_text('Synthetic symbolic fixtures: not user performances.', encoding='utf-8')
    voicings = [[60, 64, 67], [60, 64, 67, 69], [53, 60, 64, 69],
                [55, 59, 62, 65], [60, 64, 67, 74]]
    expected = ['C', 'Am7/C', 'Fmaj7', 'G7', 'Cadd9']
    signatures = []
    for name, step in (('block', 0), ('arpeggio', .2)):
        piece = new_piece(seed, 'fixture', 10)
        for chord_index, pitches in enumerate(voicings):
            for i, pitch in enumerate(pitches):
                start = chord_index * 2 + i * step
                piece['notes'].append({'id': 'n%d_%d' % (chord_index, i), 'pitch': pitch,
                    'start': start, 'end': start + .15, 'velocity': 80, 'track': 0,
                    'velocity_source': 'fixture', 'confidence': None, 'activation_score': None})
        source = out / (name + '.json')
        write_json(source, piece)
        result = cli(name, source)
        check(name + ': source representation unchanged', read_json(out / name / 'piece.json') == piece)
        windows = result['harmony']['hypotheses'][1]['windows']
        check(name + ': five windows', len(windows) == 5)
        found = [w['interpretations'][0]['candidates'] for w in windows]
        check(name + ': expected exact chords', all(any(c['symbol'] == symbol and
              c['fit'] == 'exact_pitch_classes' for c in candidates) for symbol, candidates in zip(expected, found)))
        signatures.append([{(c['root_pc'], c['quality'], c['inversion'], c['fit']) for c in candidates}
                           for candidates in found])
        check(name + ': nonchord alternative retained', any(c['symbol'] == 'C' and
              c['unexplained_note_ids'] == ['n4_3'] for c in found[-1]))
    check('block/arpeggio: same candidate sets', signatures[0] == signatures[1])

    piece = new_piece(seed, 'fixture', 6)
    piece['notes'] = [dict(n) for n in read_json(out / 'block.json')['notes'][:3]]
    piece['notes'][0].update(pitch=48, end=.2)
    piece['notes'][1].update(pitch=52, end=4)
    piece['notes'][2].update(pitch=55, end=.2, track=1)
    for i, pitch in enumerate([62, 66, 69]):
        piece['notes'].append({'id': 'new%d' % i, 'pitch': pitch, 'start': 2, 'end': 2.2,
                              'velocity': 80, 'track': 0, 'velocity_source': 'fixture'})
    piece['pedals'] = [{'time': 0, 'value': 127, 'track': 0}, {'time': 3, 'value': 0, 'track': 0}]
    write_json(out / 'sustain-pedal.json', piece)
    result = cli('sustain-pedal', out / 'sustain-pedal.json')
    window = result['harmony']['hypotheses'][1]['windows'][1]
    check('sustain separated from pedal', window['held_note_ids'] == ['n0_1'] and window['pedal_note_ids'] == ['n0_0'])
    check('pedal same track only', 'n0_2' not in window['interpretations'][2]['note_ids'])
    check('pedal source untouched', read_json(out / 'sustain-pedal/piece.json') == piece)

    # Real saved constrained synthetic reference from the preceding stage.
    source = ROOT / 'work/0.4-C/trial-1/constrained/piece.json'
    before = read_json(source)
    source_hash = sha256(source)
    baseline_midi = sha256(source.with_name('revised.mid'))
    first = cli('protected-reference', source)
    saved = out / 'protected-reference/piece.json'
    check('protected reference: complete piece unchanged', read_json(saved) == before)
    check('protected reference: MIDI bytes unchanged', sha256(out / 'protected-reference/revised.mid') == baseline_midi)
    second = cli('reload-reference', saved)
    check('reload: identical analysis', second == first)
    check('reload: complete piece unchanged', read_json(out / 'reload-reference/piece.json') == before)
    check('reload: MIDI bytes unchanged', sha256(out / 'reload-reference/revised.mid') == baseline_midi)
    check('original source hash unchanged', sha256(source) == source_hash)
    for name in ('report.md', 'critique_context.md'):
        content = (out / 'reload-reference' / name).read_text(encoding='utf-8')
        check(name + ': harmonic evidence and protection visible', 'harmony' in content and 'protected_notes' in content)
    summary = {'stage': '0.5-A', 'status': 'passed', 'checks': checks,
               'source': str(source), 'source_sha256': source_hash, 'baseline_midi_sha256': baseline_midi,
               'output': str(out), 'limits': ['Synthetic reference only; no real transcription accuracy claim',
               'No user sample correspondence assumed; no audio transcription or label confirmation performed']}
    write_json(out / 'verification.json', summary)
    print('Passed %d checks; %s' % (len(checks), out))


if __name__ == '__main__':
    main()
