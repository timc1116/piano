"""Exercise existing archive copies; no transcription or human accuracy claims."""

import argparse
import copy
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant import project_store as store
from piano_assistant.model import sha256, write_json
from piano_assistant.playback import WindowsPlayer, decode_recording, write_audition_midi
from piano_assistant.quality import review_quality
from piano_assistant.review_session import ReviewSession


def verify(source, output, desktop=False):
    output.mkdir(parents=True, exist_ok=False)
    source_hash = sha256(source)
    path = output/'review.piano'
    shutil.copyfile(source, path)
    before = store.inspect_project(path)
    session = ReviewSession(path)
    if session.head != 'original':
        session.refresh('original')
        session.restore()
    original = copy.deepcopy(session.piece)
    quality = review_quality(original)
    session.review_decision('skipped', 'automated engineering check', 'Not a human listening verification')
    skipped = session.head
    assert session.review['status'] == 'not_verified'
    assert quality == review_quality(session.piece)
    session.protect(dict(mode='Strict', selection=dict(start=0,end=original['duration_seconds']),
                         allowed_range=dict(start=0,end=original['duration_seconds']),
                         included_notes=[], locked_note_ids=[], locked_ranges=[]))
    assert quality == review_quality(session.piece)
    first = session.piece['notes'][0]
    session.correct([dict(op='update', note_id=first['id'], reason='diagnostic velocity only',
                          set={'velocity': first['velocity']-1 if first['velocity'] > 1 else 2})])
    session.correct([dict(op='add', note_id='engineering-test-only', reason='diagnostic insertion',
                          set=dict(pitch=next(p for p in range(128) if p not in {n['pitch'] for n in session.piece['notes']}),
                                   start=.1,end=.2,velocity=40))])
    session.correct([dict(op='delete', note_id='engineering-test-only', reason='diagnostic deletion')])
    assert session.review['status'] == 'not_verified'
    session.refresh(skipped)
    session.restore()
    assert session.piece['notes'] == original['notes']
    assert session.review['workflow'] == 'skipped'
    store.export_version(path, output/'export')
    store._verify_midi(session.piece, output/'export/version.mid')
    clip = write_audition_midi(session.piece, 0, 2, output/'audition.mid')
    store._verify_midi(clip, output/'audition.mid')
    raw = output/'recording.source'
    store.export_asset(path, 'recording', raw)
    decode_recording(raw, output/'recording.wav')
    evidence = dict(source=str(source), source_sha256=source_hash, project=str(path),
                    review=store.inspect_project(path)['listening_review'],
                    checks=['source_unchanged', 'assets_unchanged', 'skip_remains_unverified',
                            'quality_survives_review_and_protect', 'update_add_delete', 'restore_reopen',
                            'version_midi_roundtrip', 'piano_excerpt_roundtrip', 'original_recording_decoded'],
                    listening_acceptance='pending_user')
    if desktop:
        player = WindowsPlayer()
        try:
            player.play_piece(session.piece, 0, 2)
            # MCI's sequencer cursor advances at MIDI events, not every wall-clock
            # millisecond (the first cs327 note is after 1 s). Allow that silence.
            deadline = time.monotonic() + 4
            midi_states = []
            while time.monotonic() < deadline:
                time.sleep(.1)
                midi_state = player.status()
                midi_states.append(midi_state)
                if midi_state['position_ms'] > 0:
                    break
            assert midi_state['mode'] in ('playing', 'stopped') and midi_state['position_ms'] > 0, midi_states
            player.stop()
            offset = session.binding['start_seconds']
            player.play_recording(output/'recording.wav', offset, offset+2)
            time.sleep(.3)
            audio_state = player.status()
            assert audio_state['mode'] == 'playing' and audio_state['position_ms'] > 0, audio_state
            evidence['playback'] = dict(device=player.device_name, midi=midi_state, midi_progress=midi_states, recording=audio_state,
                                        acoustic_output_verified=False)
        finally:
            player.close()
        from piano_assistant.review_ui import ReviewWindow, create_root
        root = create_root()
        window = ReviewWindow(root, path)
        try:
            root.update()
            assert len(window.notes.get_children()) == len(original['notes'])
            window.notes.selection_set(original['notes'][0]['id'])
            window.select_note()
            assert window.fields['pitch'].get() == str(original['notes'][0]['pitch'])
            window.start.set('0')
            window.end.set('2')
            window.populate_notes()
            window.play_midi()
            root.update()
            time.sleep(.2)
            assert window.player.status()['mode'] == 'playing'
            window.stop()
            window.full_range()
            window.poll()
            root.update()
            evidence['desktop'] = dict(title=root.title(), size=[root.winfo_width(),root.winfo_height()],
                                        note_rows=len(window.notes.get_children()),
                                        editing_tested_by='ReviewSession update/add/delete above')
            # Capture this test window only; no unrelated desktop content.
            try:
                from PIL import ImageGrab
                box = (root.winfo_rootx(), root.winfo_rooty(),
                       root.winfo_rootx()+root.winfo_width(), root.winfo_rooty()+root.winfo_height())
                ImageGrab.grab(bbox=box).save(output/'desktop.png')
                evidence['desktop']['capture'] = str(output/'desktop.png')
            except ImportError:
                evidence['desktop']['capture'] = None
        finally:
            window.close()
    assert store.inspect_project(path)['assets'] == before['assets']
    assert sha256(source) == source_hash
    write_json(output/'verification.json', evidence)
    return evidence


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--desktop-check', action='store_true')
    args = parser.parse_args()
    print(json.dumps(verify(args.source, args.out, args.desktop_check), ensure_ascii=False))
