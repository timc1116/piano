"""Actual CLI checks for 0.5-B, using symbolic fixtures and a saved protected piece."""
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
        run = subprocess.run([sys.executable, '-m', 'piano_assistant', 'analyze', str(source),
                              '--out', str(out / name)], cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + '.stdout.log')).write_bytes(run.stdout)
        (out / (name + '.stderr.log')).write_bytes(run.stderr)
        check(name + ': CLI exit', run.returncode == 0)
        return read_json(out / name / 'analysis.json')

    seed = out / 'source.txt'
    seed.write_text('Synthetic functional harmony fixtures, not user performances.', encoding='utf-8')
    c, f, g, d, fm, a, e = [60,64,67], [53,57,60], [55,59,62,65], [50,54,57,60], [53,56,60], [57,60,64], [52,56,59,62]
    cases = {'secondary': [f,g,c,f,d,g,c,f,c], 'borrowed': [f,g,c,f,fm,c,g,c,f],
             'ambiguous': [c,a,f,c,a,f,c,a,f], 'multiple': [g,c,e,a,f,g,c,e,a]}
    for name, chords in cases.items():
        piece = new_piece(seed, 'fixture', 18)
        piece['notes'] = [{'id': 'n%d_%d' % (i,j), 'pitch': pitch, 'start': i*2,
                          'end': i*2+.2, 'velocity': 80, 'track': 0, 'velocity_source': 'fixture'}
                         for i, chord in enumerate(chords) for j, pitch in enumerate(chord)]
        source = out / (name + '.json')
        write_json(source, piece)
        fingerprint = sha256(source)
        analysis = cli(name, source)
        check(name + ': piece unchanged', read_json(out / name / 'piece.json') == piece)
        check(name + ': source hash unchanged', sha256(source) == fingerprint)
        harmonic = analysis['functional_harmony']
        w = harmonic['hypotheses'][1]['windows'][4]
        found = [r for r in w['interpretations'][0]['readings'] if r['key_id'] == '0_major']
        if name == 'secondary':
            check('secondary: degree V', any(r['kind'] == 'secondary_dominant' and r['target_degree'] == 5 for r in found))
            check('secondary: tension and chromatic evidence', {'tension_resolution', 'chromatic_connection'} <= {r['kind'] for r in found})
        elif name == 'borrowed':
            check('borrowed: Fm retained', any(r['kind'] == 'borrowed_chord' and r['source_chord']['symbol'] == 'Fm' for r in found))
        elif name == 'ambiguous':
            check('ambiguous: unknown despite key profile', harmonic['status'] == 'unknown' and bool(analysis['key']['candidates']))
        else:
            check('multiple: C and A minor retained', {'0_major','9_minor'} <= set(w['tonality']['accepted_key_ids']))
        for file in ('report.md', 'critique_context.md'):
            check(name + ': ' + file, 'functional_harmony' in (out / name / file).read_text(encoding='utf-8'))

    source = ROOT / 'work/0.4-C/trial-1/constrained/piece.json'
    before, fingerprint = read_json(source), sha256(source)
    midi_hash = sha256(source.with_name('revised.mid'))
    first = cli('protected', source)
    second = cli('reload', out / 'protected/piece.json')
    check('reload: analysis identical', first == second)
    for name in ('protected', 'reload'):
        check(name + ': complete piece including grid labels locks constraints unchanged', read_json(out / name / 'piece.json') == before)
        check(name + ': MIDI byte identical', sha256(out / name / 'revised.mid') == midi_hash)
        current = first if name == 'protected' else second
        check(name + ': functional locations use harmony grid', all(
            a['location'] == b['location'] for h, k in zip(current['functional_harmony']['hypotheses'], current['harmony']['hypotheses'])
            for a, b in zip(h['windows'], k['windows'])))
    check('original protected source hash unchanged', sha256(source) == fingerprint)
    summary = {'stage': '0.5-B', 'status': 'passed', 'checks': checks, 'output': str(out),
               'source': str(source), 'source_sha256': fingerprint, 'baseline_midi_sha256': midi_hash,
               'limits': ['Synthetic examples only; real harmonic accuracy unverified',
                          'No audio inference, user sample parsing, or user label confirmation']}
    write_json(out / 'verification.json', summary)
    print('Passed %d checks; %s' % (len(checks), out))


if __name__ == '__main__':
    main()
