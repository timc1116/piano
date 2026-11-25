"""Offline DuET preview for solo-piano drafts, not synchronized ensembles."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

WORKER = Path(__file__).with_name('_duet_worker.py')
CHECKPOINT = '89e07104358ca55ed3c8048c3d83b224c28e4ee0aa59e76a0ab0a9189ad114e0'
PREFIX = 'DuET · '
FALLBACK = 'DuET 不可用，已用原有流程 · '
GENERATION_ERRORS = (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, subprocess.SubprocessError)

def _runtime():
    config = Path(os.environ.get('PIANO_DUET_CONFIG',
                  WORKER.parents[1] / '.piano-local' / 'duet.json'))
    try:
        options = json.loads(config.read_text('utf-8-sig'))
    except FileNotFoundError:
        options = {}
    python = os.environ.get('PIANO_DUET_PYTHON') or options.get('python')
    model = os.environ.get('PIANO_DUET_MODEL') or options.get('model')
    if not python or not model:
        raise FileNotFoundError('Local DuET runtime or weights are not configured')
    env = dict(os.environ, HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               TRANSFORMERS_OFFLINE='1', PYTHONIOENCODING='utf-8')
    env.setdefault('PIANO_DUET_LIBRARIES', os.pathsep.join(options.get('libraries', [])))
    env.setdefault('PIANO_DUET_FONT', options.get('font', ''))
    return Path(python), Path(model), env


def _has_confirmation(value):
    if isinstance(value, dict):
        if value.get('status') == 'user_confirmed':
            return True
        return any(_has_confirmation(item) for item in value.values())
    return isinstance(value, (list, tuple)) and any(_has_confirmation(item) for item in value)

def keyboard_eligible(piece):
    # Only full, unreviewed standalone piano, never manually remetered or a multi-instrument part.
    meta=piece.get('keyboard_draft', {})
    return bool(meta.get('candidate_id') and piece.get('notes') and not meta.get('treble_only')
                and meta.get('excerpt_quarters') is None and not _has_confirmation(
                    {k:piece.get(k) for k in ('time_grid','key_signature','annotations','notation_voices')})
                and all(n.get('program',0)==0 for n in piece['notes']))


def eligible(piece, sections):
    # Model-generated or manually reviewed variants belong to their own paths.
    if not piece.get('notes') or any(piece.get(key) for key in ('keyboard_draft', 'cover_melody', 'adoption')):
        return False
    if any(note.get('program', 0) != 0 for note in piece['notes']):
        return False
    if _has_confirmation({k: piece.get(k) for k in ('time_grid','key_signature','annotations','notation_voices')}):
        return False
    return not any(section.get(key) for section in sections
                   for key in ('nativeGrid','lockedGrid','draftMeter','localRange','gridConfirmed','handConfirmed','voiceConfirmed','rangeConfirmed'))

def _check_attacks(path, piece):
    """Validate basic XML/piano structure, then report rather than reject differing attacks."""
    root = ET.parse(path).getroot()
    parts = root.findall('part')
    if root.tag != 'score-partwise' or len(parts) != 1:
        raise ValueError('DuET returned an unexpected part layout')
    if not any(m.findtext('attributes/staves') == '2' for m in parts[0].findall('measure')):
        raise ValueError('DuET score does not have a grand staff')
    chromatic = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))
    observed = Counter()
    for note in parts[0].findall('./measure/note'):
        pitch = note.find('pitch')
        if pitch is None:
            if note.find('rest') is None:
                raise ValueError('DuET returned a note without pitch or rest')
            continue
        midi = 12 * (int(pitch.findtext('octave', '')) + 1) + chromatic[pitch.findtext('step')]
        midi += int(pitch.findtext('alter', '0'))
        if not 21 <= midi <= 108 or note.findtext('staff', '1') not in ('1', '2'):
            raise ValueError('DuET returned a note outside the grand staff or playable piano range')
        if note.find('grace') is None and int(note.findtext('duration', '0')) <= 0:
            raise ValueError('DuET returned an invalid note duration')
        if not any(t.get('type') == 'stop' for t in note.findall('tie')):
            observed[midi] += 1
    if not observed:
        raise ValueError('DuET score has no playable attacks')
    original = Counter(note['pitch'] for note in piece['notes'])
    return dict(original=sum(original.values()), score=sum(observed.values()),
                missing_by_pitch=dict(original - observed), extra_by_pitch=dict(observed - original))


def make_score(piece, folder):
    """Return a symbolic preview file. Never use the model score MIDI as performance MIDI."""
    from .project_store import _render_midi

    python, model, env = _runtime()
    weights = model / 'model.safetensors'
    if not all(p.is_file() for p in (python, WORKER, weights, model / 'config.json')):
        raise FileNotFoundError('Local DuET runtime or weights are not installed')
    h = hashlib.sha256()
    with weights.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    if h.hexdigest() != CHECKPOINT:
        raise ValueError('DuET local weights are not the vetted revision')
    source = folder / 'performance.mid'
    source.write_bytes(_render_midi(piece))
    output = folder / 'duet'
    result = subprocess.run([str(python), '-I', '-B', str(WORKER), str(source), '--input-type', 'midi',
                             '--model', str(model), '--offline', '--device', 'cpu', '--threads', '2',
                             '--no-auto-runs', '--no-auto-gliss', '-o', str(output)],
                            cwd=folder, env=env, capture_output=True, timeout=180,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    (folder / 'duet.log').write_bytes(result.stdout + b'\n' + result.stderr)
    if result.returncode:
        raise RuntimeError('Local DuET process failed')
    report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    if report.get('status') != 'complete' or report.get('weights_sha256') != CHECKPOINT:
        raise ValueError('DuET did not report a complete result from the vetted weights')
    xml = output / 'score.musicxml'
    review = _check_attacks(xml, piece)
    (folder / 'duet-attack-review.json').write_text(json.dumps(review, indent=2), encoding='utf-8')
    return xml

def render_preview(xml):
    python, _, env = _runtime()
    result = subprocess.run([str(python), '-I', '-B', str(WORKER), '--preview', str(xml)],
                            cwd=xml.parent, env=env, capture_output=True, timeout=60,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    (xml.parent / 'duet-preview.log').write_bytes(result.stdout + b'\n' + result.stderr)
    pages = sorted(xml.parent.glob('duet-page-*.png'))
    if result.returncode or not pages:
        raise ValueError('Local DuET preview failed')
    return pages
