"""Resumable, isolated-process benchmark. Synthetic onset accuracy only."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, sha256
from benchmark import metrics


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--max-jobs', type=int, default=22)
    args = parser.parse_args()
    destination = Path(args.out).resolve()
    fixtures = ROOT / 'examples/fixtures'
    cases = [(n, fixtures / (n + '.wav'), fixtures / (n + '.mid'))
             for n in read_json(fixtures / 'manifest.json')['cases']]
    cases.append(('real_pistachio_15s', ROOT / 'work/external/pistachio-15s.wav', None))
    protocol = {'version': 1, 'onset_tolerance_seconds': .05, 'pitch_tolerance_cents': 50,
                'offset_metrics': None, 'pedal_metrics': None,
                'reason': 'Synthetic decay is not key release or physical pedal ground truth; real audio has no reference.',
                'timing': 'Fresh CLI process per job, wall time includes decode/model loading/analysis/export; local CPU.',
                'inputs': {n: {'audio_sha256': sha256(a), 'reference_sha256': sha256(r) if r else None}
                           for n, a, r in cases}}
    path = destination / 'comparison.json'
    if args.resume:
        result = read_json(path)
        if result['protocol'] != protocol:
            raise ValueError('Protocol/input changed; use a new output directory')
    else:
        destination.mkdir(parents=True, exist_ok=False)
        result = {'protocol': protocol, 'jobs': [], 'state': 'running'}
        save(path, result)
    count = 0
    for name, audio, reference in cases:
        for backend in ('basic-pitch', 'transkun'):
            if any(j['case'] == name and j['backend'] == backend for j in result['jobs']):
                continue  # failures are evidence too; rerun in a new benchmark directory
            if count >= args.max_jobs or (destination / 'STOP').exists():
                result['state'] = 'checkpoint'
                save(path, result)
                return
            output = destination / (name + '--' + backend)
            log = destination / (output.name + '.log')
            job = {'case': name, 'backend': backend, 'status': 'failed', 'reference_available': reference is not None}
            if output.exists():
                raise ValueError('Unrecorded output exists; preserve it and use a new output directory: ' + str(output))
            started = time.perf_counter()
            try:
                with log.open('w', encoding='utf-8') as stream:
                    # Inner Transkun timeout is 600s. Outer limit allows cleanup/export.
                    completed = subprocess.run([sys.executable, '-m', 'piano_assistant', 'analyze', str(audio),
                                                '--backend', backend, '--out', str(output)], cwd=ROOT,
                                               stdout=stream, stderr=subprocess.STDOUT, timeout=720)
                job['exit_code'] = completed.returncode
                if completed.returncode:
                    raise RuntimeError('CLI failed; inspect ' + log.name)
                piece = read_json(output / 'piece.json')
                if read_json(output / 'status.json')['state'] != 'complete':
                    raise ValueError('CLI artifacts incomplete')
                if piece['source']['sha256'] != protocol['inputs'][name]['audio_sha256']:
                    raise ValueError('Source hash mismatch')
                job.update(status='passed', engine=piece['engine'], notes=len(piece['notes']),
                           pedal_events=len(piece['pedals']), duration_seconds=piece['duration_seconds'],
                           warnings=piece['warnings'])
                job['metrics'] = metrics(reference, output / 'transcription.mid') if reference else None
                if (output / 'telemetry.json').exists():
                    job['worker_telemetry'] = read_json(output / 'telemetry.json')
            except Exception as exc:
                job.update(status='failed', error=str(exc))
            job['wall_seconds'] = round(time.perf_counter() - started, 3)
            result['jobs'].append(job)
            save(path, result)
            print(json.dumps({k: job[k] for k in ('case', 'backend', 'status', 'wall_seconds')}), flush=True)
            count += 1
    result['state'] = 'complete' if all(j['status'] == 'passed' for j in result['jobs']) else 'complete_with_failures'
    save(path, result)


if __name__ == '__main__':
    main()
