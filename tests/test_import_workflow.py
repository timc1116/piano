from pathlib import Path
import shutil
from threading import Event

import pytest

from piano_assistant import import_workflow as workflow
from piano_assistant import project_store
from piano_assistant.import_workflow import ImportCancelled, ImportJob, publish_analysis
from piano_assistant.model import write_json
from test_project_store import inputs


def analysis_package(folder, inputs):
    folder.mkdir(parents=True)
    shutil.copy2(inputs['piece_path'], folder / 'piece.json')
    shutil.copy2(inputs['midi_path'], folder / 'transcription.mid')
    write_json(folder / 'status.json', {
        'state': 'complete', 'midi': {'state': 'available'}})


def terminal_events(job):
    job.thread.join(5)
    assert not job.thread.is_alive()
    return list(job.drain())


def available_backends(*_args, **_kwargs):
    return [dict(name='basic-pitch', available=True, detail='ready')]


def test_publish_analysis_creates_verified_project_only_after_complete_package(tmp_path, inputs):
    analysis = tmp_path / 'analysis'
    analysis_package(analysis, inputs)
    project = tmp_path / 'created.piano'
    result = publish_analysis(inputs['recording'], analysis, project)
    assert result['head'] == 'original'
    assert project_store.inspect_project(project)['assets']['recording']['sha256'] == inputs['binding']['recording_sha256']

    incomplete = tmp_path / 'incomplete'
    incomplete.mkdir()
    write_json(incomplete / 'status.json', {'state': 'failed', 'midi': {'state': 'unavailable'}})
    with pytest.raises(ValueError, match='playable MIDI'):
        publish_analysis(inputs['recording'], incomplete, tmp_path / 'never.piano')
    assert not (tmp_path / 'never.piano').exists()


def test_import_job_success_failure_and_cleanup(tmp_path, inputs, monkeypatch):
    monkeypatch.setattr(workflow, 'backend_statuses', available_backends)

    def success(_source, output, backend):
        assert backend == 'basic-pitch'
        analysis_package(output, inputs)

    project = tmp_path / 'success.piano'
    job = ImportJob(inputs['recording'], 'basic-pitch', project, runner=success)
    job.start()
    events = terminal_events(job)
    assert events[-1][0] == 'complete'
    assert project_store.inspect_project(project)['head'] == 'original'
    assert not list(tmp_path.glob('.piano-ui-import-*'))

    def failure(_source, _output, _backend):
        raise RuntimeError('fixture transcription failed')

    failed_project = tmp_path / 'failed.piano'
    failed = ImportJob(inputs['recording'], 'basic-pitch', failed_project, runner=failure)
    failed.start()
    events = terminal_events(failed)
    assert events[-1] == ('failed', 'fixture transcription failed')
    assert not failed_project.exists()
    assert not list(tmp_path.glob('.piano-ui-import-*'))


def test_import_job_cancel_has_terminal_event_and_no_partial_project(tmp_path, inputs, monkeypatch):
    monkeypatch.setattr(workflow, 'backend_statuses', available_backends)
    entered = Event()
    holder = {}

    def cancellable(_source, _output, _backend):
        entered.set()
        assert holder['job'].cancelled.wait(5)
        raise ImportCancelled('Import canceled')

    project = tmp_path / 'cancelled.piano'
    job = holder['job'] = ImportJob(inputs['recording'], 'basic-pitch', project, runner=cancellable)
    job.start()
    assert entered.wait(5)
    job.cancel()
    assert terminal_events(job)[-1] == ('cancelled', 'Import canceled')
    assert not project.exists()
    assert not list(tmp_path.glob('.piano-ui-import-*'))


def test_import_job_rejects_missing_audio_backend_existing_and_bad_suffix(tmp_path, inputs, monkeypatch):
    monkeypatch.setattr(workflow, 'backend_statuses', available_backends)
    missing = ImportJob(tmp_path / 'missing.wav', 'basic-pitch', tmp_path / 'x.piano')
    with pytest.raises(ValueError, match='does not exist'):
        missing.start()
    unavailable = ImportJob(inputs['recording'], 'transkun', tmp_path / 'x.piano')
    with pytest.raises(ValueError, match='not available'):
        unavailable.start()
    bad = ImportJob(inputs['recording'], 'basic-pitch', tmp_path / 'x.sqlite')
    with pytest.raises(ValueError, match=r'\.piano'):
        bad.start()
    existing = tmp_path / 'exists.piano'
    existing.write_bytes(b'keep')
    collision = ImportJob(inputs['recording'], 'basic-pitch', existing)
    with pytest.raises(FileExistsError):
        collision.start()
    assert existing.read_bytes() == b'keep'


def test_backend_statuses_are_runtime_checks_without_loading_models(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow, 'find_spec', lambda name: object())
    rows = workflow.backend_statuses(tmp_path)
    assert rows[0]['available'] is True
    assert rows[1]['available'] is False
    (tmp_path / '.venv-transkun' / 'Scripts').mkdir(parents=True)
    (tmp_path / '.venv-transkun' / 'Scripts' / 'python.exe').write_bytes(b'fixture')
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts' / 'transkun_worker.py').write_text('# fixture')
    assert workflow.backend_statuses(tmp_path)[1]['available'] is False
    model = tmp_path / '.venv-transkun/Lib/site-packages/transkun/pretrained'
    model.mkdir(parents=True)
    for name in ('2.0.pt', '2.0.conf'):
        (model / name).write_bytes(b'fixture')
    assert workflow.backend_statuses(tmp_path)[1]['available'] is True
