from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import subprocess
import sys

import pytest

from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import new_piece, read_json, sha256, write_json


@pytest.fixture
def inputs(tmp_path):
    import wave
    audio = tmp_path / "phone.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\0\0" * 8000 * 4)
    piece = new_piece(audio, {"name": "fixture"}, 4)
    piece["notes"] = [{"id": "a", "pitch": 60, "start": .25, "end": 1., "velocity": 80,
                       "track": 0, "program": 0, "origin": "audio_transcription"},
                      {"id": "b", "pitch": 64, "start": 1.25, "end": 2., "velocity": 70,
                       "track": 0, "program": 0, "origin": "audio_transcription"}]
    piece["pedals"] = [{"time": .5, "value": 127, "track": 0}, {"time": 2.5, "value": 0, "track": 0}]
    piece_path, midi = tmp_path / "piece.json", tmp_path / "initial.mid"
    write_json(piece_path, piece)
    export_midi(piece, midi)
    binding = {"recording_sha256": sha256(audio), "input_sha256": sha256(audio), "start_seconds": 0, "end_seconds": 4}
    return dict(recording=audio, input_audio=audio, piece_path=piece_path, midi_path=midi, binding=binding)


@pytest.fixture
def project(tmp_path, inputs):
    path = tmp_path / "project.piano"
    store.create_project(path, **inputs)
    return path


def plan(piece, pitch=61):
    return {"version": "1", "kind": "transcription_correction", "source": source_reference(piece),
            "operations": [{"op": "update", "note_id": "a", "set": {"pitch": pitch}, "reason": "test only"}]}


def test_annotation_transaction_preserves_music_and_replays(project):
    original = store.read_version(project)
    original_midi = store.inspect_project(project)['versions'][0]['midi_hash']
    proposal = dict(version='1', status='user_confirmed', updates=[
        dict(note_id='a', role=dict(value='melody', status='user_confirmed')),
        dict(note_id='b', role=dict(value='inner', status='user_confirmed'))])
    result = store.annotate_project(project, proposal, 0)
    saved = store.read_version(project)
    assert result['revision'] == 1 and result['comparison']['changes'] == []
    assert {row['note_id']: row['role']['value'] for row in saved['annotations']['notes']} == {
        'a': 'melody', 'b': 'inner'}
    info = store.inspect_project(project)
    assert info['history'][-1]['action'] == 'annotate'
    version = next(row for row in info['versions'] if row['version_id'] == saved['version_id'])
    assert version['kind'] == 'annotation' and version['midi_hash'] == original_midi
    assert saved['notes'] == original['notes'] and saved['pedals'] == original['pedals']
    with pytest.raises(ValueError, match='Stale'):
        store.annotate_project(project, proposal, 0)
    store.restore_project(project, 'original', 1)
    store.restore_project(project, saved['version_id'], 2)
    assert store.read_version(project) == saved


def test_grid_transaction_preserves_music_and_replays(project):
    original = store.read_version(project)
    original_midi = store.inspect_project(project)['versions'][0]['midi_hash']
    config = dict(version='1', status='user_confirmed', origin_seconds=.25,
                  tempo_map=[dict(beat=0, bpm=96)],
                  meter_map=[dict(bar=1, numerator=3, denominator=4)],
                  pickup_quarters=0)
    result = store.confirm_grid_project(project, config, 0)
    saved = store.read_version(project)
    assert result['revision'] == 1 and result['comparison']['changes'] == []
    assert saved['time_grid'] == config
    assert saved['notes'] == original['notes'] and saved['pedals'] == original['pedals']
    info = store.inspect_project(project)
    assert info['history'][-1]['action'] == 'grid'
    version = next(row for row in info['versions'] if row['version_id'] == saved['version_id'])
    assert version['kind'] == 'grid' and version['midi_hash'] == original_midi
    with pytest.raises(ValueError, match='Stale'):
        store.confirm_grid_project(project, config, 0)
    store.restore_project(project, 'original', 1)
    store.restore_project(project, saved['version_id'], 2)
    assert store.read_version(project) == saved


def test_protection_transaction_replay_restore_and_cli(project, tmp_path):
    original = store.read_version(project)
    assets = store.inspect_project(project)['assets']
    proposal = dict(version='1', status='user_confirmed', source=source_reference(original), mode='Strict',
                    selection=dict(start=0,end=3), allowed_range=dict(start=0,end=3),
                    included_notes=[], locked_note_ids=['a'], locked_ranges=[dict(start=2,end=3)])
    config = tmp_path/'protect.json'
    write_json(config, proposal)
    result = subprocess.run([sys.executable, '-m', 'piano_assistant', 'project-protect', str(project), str(config),
                             '--expected-revision', '0'], capture_output=True,text=True,timeout=30)
    assert result.returncode == 0, result.stderr
    saved = store.read_version(project)
    assert saved['protection'] == proposal
    with pytest.raises(ValueError,match='locked'):
        store.correct_project(project, plan(saved), 1)
    assert store.inspect_project(project)['revision'] == 1
    with pytest.raises(ValueError,match='Stale'):
        store.protect_project(project, proposal, 0)
    store.restore_project(project, 'original', 1)
    store.restore_project(project, saved['version_id'], 2)
    assert store.read_version(project)==saved
    assert store.inspect_project(project)['assets']==assets
    # A corrupt protection version cannot smuggle notes through metadata replay,
    # even when its row hash is recomputed by an external writer.
    changed = dict(saved, notes=[])
    data = store._json(changed).encode('utf-8')
    with sqlite3.connect(project) as db:
        db.execute('UPDATE versions SET piece=?,piece_hash=? WHERE id=?',
                   (data,store._hash(data),saved['version_id']))
    with pytest.raises(ValueError):
        store.inspect_project(project)


def test_exact_assets_and_relocatable_archive(project, inputs, tmp_path):
    before = store.inspect_project(project)
    expected = {name: inputs[key].read_bytes() for name, key in {
        "recording": "recording", "transcription_input": "input_audio", "initial_piece": "piece_path", "initial_midi": "midi_path"}.items()}
    for path in {inputs[key] for key in ("recording", "input_audio", "piece_path", "midi_path")}:
        path.unlink()
    moved = tmp_path / "moved.piano"
    project.rename(moved)
    after = store.inspect_project(moved)
    assert before["assets"] == after["assets"]
    for name, data in expected.items():
        output = tmp_path / name
        store.export_asset(moved, name, output)
        assert output.read_bytes() == data
    assert after["head"] == "original" and after["review_status"] == "not_verified"


def test_correction_restore_reopen_preserves_every_version(project, tmp_path):
    initial = store.inspect_project(project)
    piece = store.read_version(project)
    result = store.correct_project(project, plan(piece), 0)
    assert result["revision"] == 1 and result["comparison"]["changes"]
    assert store.read_version(project)["notes"][0]["pitch"] == 61
    store.restore_project(project, "original", 1)
    assert store.read_version(project) == piece
    store.restore_project(project, result["head"], 2)
    final = store.inspect_project(project)
    assert final["revision"] == 3 and len(final["versions"]) == 2
    assert final["assets"] == initial["assets"] and final["versions"][0] == initial["versions"][0]
    out = tmp_path / "export"
    store.export_version(project, out)
    assert read_json(out / "piece.json") == store.read_version(project)
    store._verify_midi(store.read_version(project), out / "version.mid")


def test_bad_source_and_stale_revision_make_no_changes(project):
    original = store.read_version(project)
    proposal = plan(original)
    proposal["source"]["piece_id"] = "wrong"
    before = project.read_bytes()
    with pytest.raises(ValueError, match="source mismatch"):
        store.correct_project(project, proposal, 0)
    with pytest.raises(ValueError, match="Stale"):
        store.correct_project(project, plan(original), 9)
    assert project.read_bytes() == before


def test_aba_stale_revision_rejected_after_restore(project):
    piece = store.read_version(project)
    store.correct_project(project, plan(piece), 0)
    store.restore_project(project, "original", 1)
    with pytest.raises(ValueError, match="Stale"):
        store.correct_project(project, plan(piece, 62), 0)
    result = store.correct_project(project, plan(piece), 2)
    assert result["revision"] == 3
    assert len(store.inspect_project(project)["versions"]) == 2


def test_concurrent_writers_only_one_wins(project):
    piece = store.read_version(project)
    def edit(pitch):
        try:
            return store.correct_project(project, plan(piece, pitch), 0)
        except ValueError as error:
            return str(error)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, (61, 62)))
    assert sum(isinstance(r, dict) for r in results) == 1
    assert any(isinstance(r, str) and "Stale" in r for r in results)
    assert store.inspect_project(project)["revision"] == 1


def test_transaction_rolls_back_insert_and_head_on_failure(project, monkeypatch):
    piece = store.read_version(project)
    initial = store.inspect_project(project)
    actual = store._move_head
    def fail(db, state, ident, action):
        actual(db, state, ident, action)
        raise OSError("simulated interruption before commit")
    monkeypatch.setattr(store, "_move_head", fail)
    with pytest.raises(OSError):
        store.correct_project(project, plan(piece), 0)
    assert store.inspect_project(project) == initial


def test_export_failure_does_not_commit(project, monkeypatch):
    initial = store.inspect_project(project)
    def fail(piece):
        raise OSError("simulated renderer failure")
    monkeypatch.setattr(store, "_render_midi", fail)
    with pytest.raises(OSError):
        store.correct_project(project, plan(store.read_version(project)), 0)
    assert store.inspect_project(project) == initial


def test_overlapping_correction_rejected_without_mutation(project):
    piece = store.read_version(project)
    proposal = plan(piece)
    proposal["operations"] = [{"op": "add", "note_id": "new", "reason": "test",
                               "set": {"pitch": 60, "start": .5, "end": .75, "velocity": 80}}]
    before = project.read_bytes()
    with pytest.raises(ValueError, match="Overlapping"):
        store.correct_project(project, proposal, 0)
    assert project.read_bytes() == before


@pytest.mark.parametrize("target", ["asset", "piece", "midi", "head", "history"])
def test_corruption_reported(project, target):
    with sqlite3.connect(project) as db:
        commands = {"asset": "UPDATE assets SET content=X'00' WHERE name='recording'",
                    "piece": "UPDATE versions SET piece=X'00'",
                    "midi": "UPDATE versions SET midi=X'00'",
                    "head": "UPDATE state SET head='missing'",
                    "history": "DELETE FROM history"}
        db.execute(commands[target])
    with pytest.raises(ValueError):
        store.inspect_project(project)


@pytest.mark.parametrize("field,value", [("recording_sha256", "bad"), ("input_sha256", "bad"),
                                        ("start_seconds", -1), ("end_seconds", 9), ("end_seconds", True)])
def test_wrong_binding_never_published(inputs, tmp_path, field, value):
    inputs["binding"][field] = value
    output = tmp_path / "bad.piano"
    with pytest.raises(ValueError):
        store.create_project(output, **inputs)
    assert not output.exists()


def test_wrong_initial_midi_rejected(inputs, tmp_path):
    piece = read_json(inputs["piece_path"])
    piece["notes"][0]["pitch"] = 77
    export_midi(piece, inputs["midi_path"])
    with pytest.raises(ValueError, match="MIDI roundtrip"):
        store.create_project(tmp_path / "bad.piano", **inputs)


def test_existing_project_and_export_never_overwritten(project, inputs, tmp_path):
    before = project.read_bytes()
    with pytest.raises(FileExistsError):
        store.create_project(project, **inputs)
    with pytest.raises(FileExistsError):
        store.export_asset(project, "recording", project)
    with pytest.raises(FileExistsError):
        store.export_version(project, tmp_path)
    assert project.read_bytes() == before


def test_missing_open_does_not_create_file(tmp_path):
    path = tmp_path / "missing.piano"
    with pytest.raises(sqlite3.OperationalError):
        store.inspect_project(path)
    assert not path.exists()


def test_initial_publication_failure_leaves_no_archive(inputs, tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("simulated publish failure")
    monkeypatch.setattr(store, "publish_new_file", fail)
    path = tmp_path / "failed.piano"
    with pytest.raises(OSError):
        store.create_project(path, **inputs)
    assert not path.exists() and not list(tmp_path.glob(".piano-create-*"))


def test_locked_note_preserved_by_project_correction(inputs, tmp_path):
    piece = read_json(inputs["piece_path"])
    piece["annotations"] = {"version": "1", "notes": [{"note_id": "a", "locked": True,
        "role": {"status": "user_confirmed", "value": "melody"}, "hand": {"status": "unknown", "value": None}}]}
    write_json(inputs["piece_path"], piece)
    path = tmp_path / "locked.piano"
    store.create_project(path, **inputs)
    with pytest.raises(ValueError, match="locked"):
        store.correct_project(path, plan(piece), 0)
    assert store.read_version(path) == piece


def test_cli_create_reopen_correct_export_restore(inputs, tmp_path):
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    def cli(*args):
        result = subprocess.run([sys.executable, "-m", "piano_assistant", *map(str, args)],
                                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    binding = tmp_path / "binding.json"
    write_json(binding, inputs["binding"])
    path = tmp_path / "cli.piano"
    cli("project-init", "--recording", inputs["recording"], "--input-audio", inputs["input_audio"],
        "--piece", inputs["piece_path"], "--midi", inputs["midi_path"], "--binding", binding, "--out", path)
    assert cli("project-open", path)["revision"] == 0
    proposal = tmp_path / "plan.json"
    write_json(proposal, plan(store.read_version(path)))
    corrected = cli("project-correct", path, proposal, "--expected-revision", 0)
    assert corrected["revision"] == 1
    cli("project-export", path, "--out", tmp_path / "saved")
    cli("project-asset", path, "recording", "--out", tmp_path / "saved.wav")
    assert cli("project-restore", path, "original", "--expected-revision", 1)["revision"] == 2
    assert cli("project-open", path)["head"] == "original"


def test_process_death_rolls_back_uncommitted_head(project):
    code = '''
import os, sys
from piano_assistant import project_store as s
from piano_assistant.constraints import source_reference
p = s.read_version(sys.argv[1])
plan = {"version":"1", "kind":"transcription_correction", "source":source_reference(p),
        "operations":[{"op":"update", "note_id":"a", "set":{"pitch":61}, "reason":"crash test"}]}
original = s._move_head
def crash(db, state, ident, action):
    db.execute("PRAGMA cache_size=1")
    original(db, state, ident, action)
    os._exit(17)
s._move_head = crash
s.correct_project(sys.argv[1], plan, 0)
'''
    before = store.inspect_project(project)
    result = subprocess.run([sys.executable, "-c", code, str(project)], capture_output=True, timeout=30)
    assert result.returncode == 17, result.stderr
    assert store.inspect_project(project) == before


def test_stored_correction_revalidated_even_if_digest_updated(project):
    result = store.correct_project(project, plan(store.read_version(project)), 0)
    piece = store.read_version(project)
    piece["notes"][0]["pitch"] = 99
    encoded = store._json(piece).encode("utf-8")
    with sqlite3.connect(project) as db:
        db.execute("UPDATE versions SET piece=?, piece_hash=? WHERE id=?", (encoded, store._hash(encoded), result["head"]))
    with pytest.raises(ValueError, match="does not match"):
        store.inspect_project(project)
