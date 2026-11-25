"""Cover returns through actual local archive and provider-query code, with no HTTP."""
from decimal import Decimal
import io
from unittest.mock import Mock
import wave

import pytest

from piano_assistant import arrangement_audio, project_cover, project_store, suno_api_io
from piano_assistant.workspace_model import WorkspaceModel
from test_project_store import inputs, project


def _wave(sample):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'PCM'))
        stream.writeframes(sample.to_bytes(2, 'little', signed=True) * 800)
    return buf.getvalue()


def _spec(tmp_path, base, name, song_ids, *, legacy=False):
    folder = tmp_path / name
    folder.mkdir()
    preview = tmp_path / 'phone.wav'
    digest = project_cover.file_hash(preview)
    operation = None if legacy else {
        'piece_id': project_store.read_version(base)['piece_id'],
        'snapshot_sha256': project_cover.file_hash(base),
    }
    spec = suno_api_io.CoverOrder(name, folder, base, preview, digest, preview, digest,
                                 'fixture title', 'fixture prompt', 'fixture style', operation)
    marker = dict(local_attempt_id='mock-receipt-'+name, upload_sha256=digest, operation=operation)
    suno_api_io.save_record(folder/'order.json', marker)
    suno_api_io.save_record(folder/'receipt.json', dict(marker, source='/api/music/upload-cover',
                                                        state='accepted', song_ids=song_ids))
    return spec


def _rows(path):
    model = WorkspaceModel(path)
    try:
        return [(r['label'], r.get('songId'), r.get('coverVersion'), r['id']) for r in model.mixes]
    finally:
        model.close()


@pytest.mark.parametrize('legacy_first', [False, True])
def test_cover_two_orders_recover_and_keep_edited_name(project, tmp_path, monkeypatch, legacy_first):
    original = project_cover.file_hash(project)
    monkeypatch.setattr(suno_api_io, 'test_key', lambda: 'fake-test-key')
    monkeypatch.setattr(suno_api_io, 'account_balance', lambda: (Decimal(0), Decimal(0)))
    monkeypatch.setattr(suno_api_io, 'submit_once', Mock(side_effect=AssertionError('must not submit')))
    song_samples = {song: i + 20 for i, song in enumerate(['song-1', 'song-2', 'song-3', 'song-4'])}
    seen = []
    def query(client, endpoint, body):
        assert endpoint == '/api/music/query'
        ids=body['song_ids'].split(',')
        seen.append(ids)
        return [dict(song_id=song, status='complete' if song in song_samples else 'failed',
                     audio_url='https://cdn1.suno.ai/'+song) for song in reversed(ids)]

    def download(url, **kwargs):
        song = url.rsplit('/', 1)[-1]
        reply = Mock(status_code=200, content=_wave(song_samples[song]))
        reply.iter_content.return_value = [reply.content]
        reply.__enter__ = Mock(return_value=reply)
        reply.__exit__ = Mock()
        return reply

    class FakeSession:
        def __init__(self):
            self.headers = {}
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        get = staticmethod(download)

    monkeypatch.setattr(suno_api_io, 'api', query)
    monkeypatch.setattr(suno_api_io.requests, 'Session', FakeSession)
    ids1 = ['song-1', 'failed-peer', 'song-2']
    first = _spec(tmp_path, project, 'job-one', ids1, legacy=legacy_first)
    output1 = suno_api_io.run_cover(order_spec=first)
    rows1 = _rows(output1)
    assert [(name,song,num) for name,song,num,_ in rows1] == [
        ('修改版 1','song-1',1), ('修改版 2','song-2',2)]
    assert sorted(p.name for p in first.folder.glob('*.mp3')) == ['candidate-1.mp3','candidate-3.mp3']
    with project_store._connection(output1, write=True) as db:
        db.execute("UPDATE imported_mixes SET label=? WHERE id=?", ('团体演出用', rows1[0][3]))
    first_hash = project_cover.file_hash(output1)
    same = suno_api_io.run_cover(order_spec=first) if legacy_first else project_cover.recover(first)
    assert same == output1 and project_cover.file_hash(output1) == first_hash

    ids2 = ['song-3', 'song-1', 'song-4']
    second = _spec(tmp_path, output1, 'job-two', ids2)
    output2 = project_cover.recover(second)
    rows2 = _rows(output2)
    assert [(name,song,num) for name,song,num,_ in rows2] == [
        ('团体演出用','song-1',1), ('修改版 2','song-2',2),
        ('修改版 3','song-3',3), ('修改版 4','song-4',4)]
    assert rows2[0][3] == rows1[0][3] and rows2[1] == rows1[1]
    before = project_cover.file_hash(output2)
    assert project_cover.recover(second) == output2
    assert project_cover.file_hash(output2) == before
    assert seen == [ids1,ids2] and suno_api_io.submit_once.call_count == 0
    assert project_cover.file_hash(project) == original
    assert project_cover.file_hash(output1) == first_hash
    assert project_store.inspect_project(output2)['assets'] == project_store.inspect_project(project)['assets']

    from piano_assistant.qt_workspace import WorkspaceBridge
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication.instance() or QCoreApplication([])
    bridge = WorkspaceBridge()
    # Use the actual app model and its state exported to the QML mix list without playing sound.
    bridge.model = WorkspaceModel(output2)
    try:
        assert [r['label'] for r in bridge.state['mixes']] == [r[0] for r in rows2]
        assert [r['songId'] for r in bridge.state['mixes']] == [r[1] for r in rows2]
    finally:
        bridge.close()


def test_existing_legacy_label_and_numbered_custom_name_are_not_migrated(project, tmp_path):
    legacy = tmp_path/'old.wav'; legacy.write_bytes(_wave(91))
    custom = tmp_path/'custom.wav'; custom.write_bytes(_wave(92))
    upcoming = tmp_path/'new.wav'; upcoming.write_bytes(_wave(93))
    legacy_id = arrangement_audio.add(project, legacy, 4., label='project-suno-api.io-3')
    custom_id = arrangement_audio.add(project, custom, 4., label='修改版 6')
    new_id, = arrangement_audio.add_cover_batch(project, [('new-song',upcoming)], 4.)
    assert _rows(project) == [
        ('project-suno-api.io-3',None,None,legacy_id),
        ('修改版 6',None,None,custom_id),
        ('修改版 7','new-song',7,new_id)]
    assert arrangement_audio.add_cover_batch(project, [('new-song',tmp_path/'does-not-exist.mp3')], 4.) == [new_id]


def test_wrong_new_provider_link_does_not_prove_result(project, tmp_path):
    old_audio=tmp_path/'old.wav'; old_audio.write_bytes(_wave(95))
    new_audio=tmp_path/'new.wav'; new_audio.write_bytes(_wave(96))
    arrangement_audio.add_cover_batch(project, [('retained',old_audio)], 4.)
    other_audio=tmp_path/'other.wav'; other_audio.write_bytes(_wave(97))
    spec = _spec(tmp_path,project,'forged-test',['expected'])
    from piano_assistant.phrase_trial import publish
    publish(project,spec.result,
            lambda path:arrangement_audio.add_cover_batch(path,
                [('expected',new_audio),('wrong-new-song',other_audio)], 4.))
    with pytest.raises(ValueError, match='音频编号'):
        project_cover.recover(spec)
