"""Local real-audio evidence; never infer accuracy without a reviewed reference."""
import argparse
import json
from pathlib import Path
import platform
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json, sha256


def prepare(out):
    import numpy as np
    import soundfile as sf
    from piano_assistant.audio import decode_audio
    out.mkdir(parents=True, exist_ok=False)
    manifest = read_json(ROOT / 'work/user-samples/2026-10-14-v06/manifest.json')
    result = {'device': {'platform': platform.platform(), 'cpu': os.environ.get('PROCESSOR_IDENTIFIER'),
                         'logical_cpus': os.cpu_count(), 'python': sys.version},
              'accuracy': 'not_measured_no_reviewed_reference', 'samples': []}
    for item in manifest['files']:
        source = Path(item['saved'])
        if source.suffix.lower() not in ('.wav', '.m4a'):
            continue
        if sha256(source) != item['sha256']:
            raise ValueError('Source hash mismatch')
        full = out / (source.stem + '-decoded-full.wav')
        started = time.perf_counter()
        duration = decode_audio(source, full, 44100)
        decode_seconds = time.perf_counter() - started
        audio, sr = sf.read(full, dtype='float32')
        # Fixed first 45 seconds, chosen before any model output, no cherry-picking.
        clip = out / (source.stem + '-clip.wav')
        frames = min(len(audio), 45 * sr)
        sf.write(clip, audio[:frames], sr, subtype='FLOAT')
        record = {'id': source.stem, 'source': str(source), 'source_sha256': sha256(source),
                  'source_duration_seconds': duration, 'decode_seconds': decode_seconds,
                  'clip': str(clip.resolve()), 'clip_sha256': sha256(clip),
                  'start_seconds': 0, 'end_seconds': frames / sr,
                  'selection': 'first min(45,duration) seconds; before transcription',
                  'peak_absolute': float(np.max(np.abs(audio))),
                  'fraction_abs_at_least_1': float(np.mean(np.abs(audio) >= 1)),
                  'rms': float(np.sqrt(np.mean(audio.astype(float) ** 2))),
                  'provenance': 'identity/independence/category pending user confirmation'}
        result['samples'].append(record)
        write_json(out / 'inputs.json', result)
        print(json.dumps(record), flush=True)


def run(inputs, sample, backend, out):
    out.mkdir(parents=True, exist_ok=False)
    row = next(x for x in read_json(inputs)['samples'] if x['id'] == sample)
    source = Path(row['clip'])
    if sha256(source) != row['clip_sha256']:
        raise ValueError('Clip hash changed')
    record = {'sample': row, 'backend': backend, 'state': 'running',
              'accuracy': None, 'accuracy_status': 'not_measured_no_reviewed_reference',
              'startup': 'fresh process and model; OS/disk caches uncontrolled; not true hot inference',
              'timings': {}, 'generation_seconds': None, 'render_seconds': None}
    write_json(out / 'baseline.json', record)
    started = time.perf_counter()
    try:
        from piano_assistant.backends import get_backend
        from piano_assistant.transcription import transcribe
        from piano_assistant import pipeline
        import importlib
        adapter = get_backend(backend)
        module = importlib.import_module(type(adapter).__module__)
        original_decode = module.decode_audio
        def timed_decode(*args, **kwargs):
            stamp = time.perf_counter()
            value = original_decode(*args, **kwargs)
            record['timings']['backend_decode_seconds'] = time.perf_counter() - stamp
            return value
        module.decode_audio = timed_decode
        stamp = time.perf_counter()
        piece = transcribe(source, out, backend)
        record['timings']['transcribe_including_decode_seconds'] = time.perf_counter() - stamp
        write_json(out / 'piece.json', piece)  # retain transcription even if analysis fails
        original_analyze, original_export = pipeline.analyze, pipeline.export_midi
        def timed_analyze(*args):
            stamp = time.perf_counter()
            value = original_analyze(*args)
            record['timings']['analysis_seconds'] = time.perf_counter() - stamp
            return value
        def timed_export(*args):
            stamp = time.perf_counter()
            value = original_export(*args)
            record['timings']['midi_export_seconds'] = time.perf_counter() - stamp
            return value
        pipeline.analyze, pipeline.export_midi = timed_analyze, timed_export
        stamp = time.perf_counter()
        pipeline.save_artifacts(piece, out)
        record['timings']['analysis_and_artifacts_seconds'] = time.perf_counter() - stamp
        restored = pipeline.import_midi(out / 'transcription.mid')
        key = lambda n: (n.get('track', 0), n['pitch'], n['start'], n['end'])
        a, b = sorted(piece['notes'], key=key), sorted(restored['notes'], key=key)
        pairs_ok = len(a) == len(b) and all((x['pitch'], x['velocity'], x.get('track', 0)) ==
                                                       (y['pitch'], y['velocity'], y.get('track', 0)) for x, y in zip(a, b))
        record['midi_roundtrip'] = {'note_count_equal': len(a) == len(b), 'pitch_velocity_track_equal': pairs_ok,
            'max_time_error_seconds': max([abs(x[t] - y[t]) for x, y in zip(a,b) for t in ('start','end')], default=0) if pairs_ok else None}
        record.update(state='complete', engine=piece['engine'], notes=len(a), pedals=len(piece['pedals']),
                      source_unchanged=sha256(row['source']) == row['source_sha256'],
                      clip_unchanged=sha256(source) == row['clip_sha256'],
                      piece_sha256=sha256(out / 'piece.json'), midi_sha256=sha256(out / 'transcription.mid'))
    except Exception as exc:
        record.update(state='failed', error=repr(exc))
        raise
    finally:
        record['timings']['total_seconds'] = time.perf_counter() - started
        write_json(out / 'baseline.json', record)
        print(json.dumps(record), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare', 'run'])
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--inputs', type=Path)
    parser.add_argument('--sample')
    parser.add_argument('--backend', choices=['basic-pitch', 'transkun'])
    args = parser.parse_args()
    if args.mode == 'prepare':
        prepare(args.out)
    else:
        run(args.inputs, args.sample, args.backend, args.out)
