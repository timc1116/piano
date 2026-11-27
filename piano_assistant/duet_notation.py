"""Offline DuET preview for solo-piano drafts, not synchronized ensembles."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

# Use with name on Path(__file__) to compute worker.
WORKER = Path(__file__).with_name('_duet_worker.py')
CHECKPOINT = '89e07104358ca55ed3c8048c3d83b224c28e4ee0aa59e76a0ab0a9189ad114e0'
PREFIX = 'DuET · '
FALLBACK = 'DuET 不可用，已用原有流程 · '
GENERATION_ERRORS = (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, subprocess.SubprocessError)

def _runtime():
    # Use path to compute config.
    config = Path(os.environ.get('PIANO_DUET_CONFIG',
                  WORKER.parents[1] / '.piano-local' / 'duet.json'))
    try:
        # Use loads on json to compute options.
        options = json.loads(config.read_text('utf-8-sig'))
    except FileNotFoundError:
        options = {}
    # Evaluate the condition for python.
    python = os.environ.get('PIANO_DUET_PYTHON') or options.get('python')
    model = os.environ.get('PIANO_DUET_MODEL') or options.get('model')
    # Reject this input when not python or not model.
    if not python or not model:
        raise FileNotFoundError('Local DuET runtime or weights are not configured')
    # Snapshot env as a dict.
    env = dict(os.environ, HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               TRANSFORMERS_OFFLINE='1', PYTHONIOENCODING='utf-8')
    # Setdefault on env.
    env.setdefault('PIANO_DUET_LIBRARIES', os.pathsep.join(options.get('libraries', [])))
    # Setdefault on env.
    env.setdefault('PIANO_DUET_FONT', options.get('font', ''))
    return Path(python), Path(model), env


def _has_confirmation(value):
    # Handle the case where isinstance(value, dict).
    if isinstance(value, dict):
        # Exit early when value.get('status') == 'user_confirmed'.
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
    # Exit early when any((note.get('program', 0) != 0 for note in piece['notes'])).
    if any(note.get('program', 0) != 0 for note in piece['notes']):
        return False
    if _has_confirmation({k: piece.get(k) for k in ('time_grid','key_signature','annotations','notation_voices')}):
        return False
    return not any(section.get(key) for section in sections
                   for key in ('nativeGrid','lockedGrid','draftMeter','localRange','gridConfirmed','handConfirmed','voiceConfirmed','rangeConfirmed'))

# Check attacks.
def _check_attacks(path, piece):
    """Validate basic XML/piano structure, then report rather than reject differing attacks."""
    # Use getroot to compute root.
    root = ET.parse(path).getroot()
    # Look up 'part' on root for parts.
    parts = root.findall('part')
    # Reject this input when root.tag != 'score-partwise' or len(parts) != 1.
    if root.tag != 'score-partwise' or len(parts) != 1:
        raise ValueError('DuET returned an unexpected part layout')
    if not any(m.findtext('attributes/staves') == '2' for m in parts[0].findall('measure')):
        raise ValueError('DuET score does not have a grand staff')
    # Snapshot chromatic as a dict.
    chromatic = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))
    # Use counter to compute observed.
    observed = Counter()
    # Process note from parts[0].findall('./measure/note').
    for note in parts[0].findall('./measure/note'):
        # Look up 'pitch' on note for pitch.
        pitch = note.find('pitch')
        # Handle a missing pitch.
        if pitch is None:
            # Handle a missing note.find('rest').
            if note.find('rest') is None:
                raise ValueError('DuET returned a note without pitch or rest')
            continue
        # Combine the values for midi.
        midi = 12 * (int(pitch.findtext('octave', '')) + 1) + chromatic[pitch.findtext('step')]
        # Accumulate midi for this step.
        midi += int(pitch.findtext('alter', '0'))
        if not 21 <= midi <= 108 or note.findtext('staff', '1') not in ('1', '2'):
            raise ValueError('DuET returned a note outside the grand staff or playable piano range')
        if note.find('grace') is None and int(note.findtext('duration', '0')) <= 0:
            raise ValueError('DuET returned an invalid note duration')
        # Handle the case where not any((t.get('type') == 'stop' for t in note.findall('tie'))).
        if not any(t.get('type') == 'stop' for t in note.findall('tie')):
            observed[midi] += 1
    # Reject this input when no observed.
    if not observed:
        raise ValueError('DuET score has no playable attacks')
    # Use counter to compute original.
    original = Counter(note['pitch'] for note in piece['notes'])
    return dict(original=sum(original.values()), score=sum(observed.values()),
                missing_by_pitch=dict(original - observed), extra_by_pitch=dict(observed - original))


def make_score(piece, folder):
    """Return a symbolic preview file. Never use the model score MIDI as performance MIDI."""
    from .project_store import _render_midi

    # Use runtime to compute python, model, env.
    python, model, env = _runtime()
    # Divide to calculate weights.
    weights = model / 'model.safetensors'
    if not all(p.is_file() for p in (python, WORKER, weights, model / 'config.json')):
        raise FileNotFoundError('Local DuET runtime or weights are not installed')
    # Use sha256 on hashlib to compute h.
    h = hashlib.sha256()
    # Keep open on weights scoped to this block.
    with weights.open('rb') as stream:
        # Process block from iter(lambda : stream.read(1024 * 1024), b'').
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            # Merge these entries into h.
            h.update(block)
    # Reject this input when h.hexdigest() != CHECKPOINT.
    if h.hexdigest() != CHECKPOINT:
        raise ValueError('DuET local weights are not the vetted revision')
    # Divide to calculate source.
    source = folder / 'performance.mid'
    # Write bytes on source.
    source.write_bytes(_render_midi(piece))
    # Divide to calculate output.
    output = folder / 'duet'
    # Use run on subprocess to compute result.
    result = subprocess.run([str(python), '-I', '-B', str(WORKER), str(source), '--input-type', 'midi',
                             '--model', str(model), '--offline', '--device', 'cpu', '--threads', '2',
                             '--no-auto-runs', '--no-auto-gliss', '-o', str(output)],
                            cwd=folder, env=env, capture_output=True, timeout=180,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    # Write bytes.
    (folder / 'duet.log').write_bytes(result.stdout + b'\n' + result.stderr)
    # Reject this input when result.returncode.
    if result.returncode:
        raise RuntimeError('Local DuET process failed')
    # Use loads on json to compute report.
    report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    if report.get('status') != 'complete' or report.get('weights_sha256') != CHECKPOINT:
        raise ValueError('DuET did not report a complete result from the vetted weights')
    # Divide to calculate xml.
    xml = output / 'score.musicxml'
    # Use check attacks to compute review.
    review = _check_attacks(xml, piece)
    # Write text.
    (folder / 'duet-attack-review.json').write_text(json.dumps(review, indent=2), encoding='utf-8')
    return xml

# Render preview.
def render_preview(xml):
    # Use runtime to compute python, , env.
    python, _, env = _runtime()
    # Use run on subprocess to compute result.
    result = subprocess.run([str(python), '-I', '-B', str(WORKER), '--preview', str(xml)],
                            cwd=xml.parent, env=env, capture_output=True, timeout=60,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    # Write bytes.
    (xml.parent / 'duet-preview.log').write_bytes(result.stdout + b'\n' + result.stderr)
    # Order the entries for pages.
    pages = sorted(xml.parent.glob('duet-page-*.png'))
    # Reject this input when result.returncode or not pages.
    if result.returncode or not pages:
        raise ValueError('Local DuET preview failed')
    return pages
