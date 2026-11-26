import base64
from decimal import Decimal
from dataclasses import replace
from hashlib import sha256
import json
from unittest.mock import MagicMock, Mock

import pytest
import requests

from piano_assistant import suno_api_io as cover


@pytest.fixture
def order(tmp_path, monkeypatch):
    sample = tmp_path / 'sample.wav'
    sample.write_bytes(b'local audio fixture')
    digest = sha256(sample.read_bytes()).hexdigest()
    profile = dict(name='Fixture', folder=str(tmp_path), base='source.piano',
                   preview=str(sample), preview_digest=digest, upload=str(sample), upload_digest=digest,
                   title='Fixture', prompt='Instrumental', style='piano')
    config = tmp_path / 'profiles.json'
    config.write_text(json.dumps([profile]), encoding='utf8')
    monkeypatch.setenv('PIANO_COVER_PROFILES', str(config))
    monkeypatch.setattr(cover, 'account_balance', lambda: (Decimal('0.6'), Decimal('0')))
    monkeypatch.setattr(requests.Session, 'request', lambda *a, **k: pytest.fail('unexpected HTTP'))
    return sample


def response(status, content):
    reply = requests.Response()
    reply.status_code = status
    reply.headers['X-Request-ID'] = 'fake-trace'
    reply._content = content
    reply._content_consumed = True
    return reply


def test_no_receipt_restart_is_offline_and_never_resends(order):
    client = Mock()
    client.post.side_effect = requests.ReadTimeout()
    with pytest.raises(ValueError, match='受理未知'):
        cover.submit_once(client)
    assert cover.order_state() == 'unknown'
    saved = json.loads((order.parent/'receipt.json').read_text('utf8'))
    assert saved['http_status'] is None and saved['request_write_complete'] is None
    assert saved['exception_type'] == 'ReadTimeout'
    for approve in (False, True):
        with pytest.raises(ValueError, match='受理未知'):
            cover.run_cover(approve_new=approve)
    with pytest.raises(FileExistsError):
        cover.submit_once(client)
    client.post.assert_called_once()


@pytest.mark.parametrize('order_doc,receipt', [
    ({'title': 'Fixture'}, None),
    ({'title': 'Fixture'}, ['unproven-history-id']),
    ({'local_attempt_id': 'a'}, {'local_attempt_id': 'b', 'source': '/api/music/upload-cover',
                                 'state': 'accepted', 'song_ids': ['another-song']}),
])
def test_unlinked_receipts_do_not_query_or_bind(order, order_doc, receipt):
    (order.parent/'order.json').write_text(json.dumps(order_doc))
    if receipt is not None:
        (order.parent/'receipt.json').write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match='受理未知'):
        cover.run_cover()


def test_explicit_rejection_survives_restart(order):
    client = Mock()
    client.post.return_value = response(403, b'{"code":403,"message":"forbidden"}')
    with pytest.raises(ValueError, match='拒绝'):
        cover.submit_once(client)
    assert cover.order_state() == 'rejected'
    with pytest.raises(ValueError, match='拒绝'):
        cover.run_cover(approve_new=True)
    client.post.assert_called_once()


def test_success_persists_only_direct_response_ids(order):
    client = Mock()
    client.post.return_value = response(200, b'{"code":200,"request_id":"provider-abc","data":{"clips":[{"song_id":"clip-1"}]}}')
    assert cover.submit_once(client) == ['clip-1']
    receipt = cover._read_receipt()
    params = client.post.call_args.kwargs['json']
    assert base64.b64decode(params['file_base64']) == order.read_bytes()
    assert params['instrumental'] is True and params['max_mode'] is False
    assert cover.order_state() == 'accepted' and receipt['song_ids'] == ['clip-1']
    assert receipt['provider_request_id'] == 'provider-abc'
    assert receipt['local_attempt_id'] != receipt['provider_request_id']
    assert receipt['trace_headers']['X-Request-ID'] == 'fake-trace'
    assert 'file_base64' not in receipt


def test_undecodable_response_preserves_status(order):
    client = Mock()
    client.post.return_value = response(200, b'{"')
    with pytest.raises(ValueError, match='受理未知'):
        cover.submit_once(client)
    saved = cover._read_receipt()
    assert saved['phase'] == 'parsing_json' and saved['http_status'] == 200
    assert saved['response_bytes_read'] == 2


def test_partial_response_preserves_delivered_bytes(order):
    def interrupted(_):
        yield b'abc'
        raise requests.exceptions.ChunkedEncodingError()
    client = Mock()
    client.post.return_value = response(200, b'')
    client.post.return_value.iter_content = interrupted
    with pytest.raises(ValueError, match='受理未知'):
        cover.submit_once(client)
    saved = cover._read_receipt()
    assert saved['phase'] == 'reading_response' and saved['response_bytes_read'] == 3


def test_marker_is_not_published_if_staging_fails(order, monkeypatch):
    def interrupted(_doc, stream, **_options):
        stream.write('{')
        raise OSError('simulated interrupted disk write')

    monkeypatch.setattr(cover.json, 'dump', interrupted)
    client = Mock()
    with pytest.raises(OSError):
        cover.submit_once(client)
    assert cover.order_state() == 'new'
    client.post.assert_not_called()
    assert len(list(order.parent.iterdir())) == 2


def test_response_headers_survive_before_body_finishes(order):
    spec = cover.legacy_order()
    client = Mock()
    reply = response(200, b'')

    def interrupted(_):
        assert cover.order_state(spec) == 'unknown'
        assert cover.support_reference(spec) == 'fake-trace'
        assert cover._read_receipt(spec)['phase'] == 'reading_response'
        raise requests.exceptions.ChunkedEncodingError()
        yield b''

    reply.iter_content = interrupted
    client.post.return_value = reply
    with pytest.raises(ValueError, match='受理未知'):
        cover.submit_once(client)
    assert cover.support_reference(spec) == 'fake-trace'
    client.post.assert_called_once()


def test_accepted_checkpoint_exists_before_response_cleanup(order):
    spec = cover.legacy_order()
    reply = response(200, b'{"code":200,"data":{"clips":[{"song_id":"exact-id"}]}}')
    client = Mock()
    context = Mock()
    context.__enter__ = Mock(return_value=reply)

    def exiting(*_):
        assert cover.order_state(spec) == 'accepted'
        assert cover._read_receipt(spec)['song_ids'] == ['exact-id']

    context.__exit__ = Mock(side_effect=exiting)
    client.post.return_value = context
    assert cover.submit_once(client) == ['exact-id']
    context.__exit__.assert_called_once()


def test_busy_header_checkpoint_does_not_discard_final_receipt(order, monkeypatch):
    save = cover.save_record

    def busy_header(path, row, **options):
        if row.get('phase') == 'reading_response':
            raise PermissionError('simulated sharing conflict')
        save(path, row, **options)

    monkeypatch.setattr(cover, 'save_record', busy_header)
    client = Mock()
    client.post.return_value = response(200, b'{"code":200,"data":{"clips":[{"song_id":"valid-id"}]}}')
    assert cover.submit_once(client) == ['valid-id']
    assert cover.order_state() == 'accepted'
    client.post.assert_called_once()


def test_changed_audio_rejected_before_order(order):
    order.write_bytes(b'different recording')
    with pytest.raises(ValueError):
        cover.submit_once(None)
    assert not (order.parent/'order.json').exists()


def test_new_recording_uses_only_its_verified_copy_and_own_receipt(order, tmp_path):
    folder = tmp_path / 'new-order'
    folder.mkdir()
    sample = folder / 'new.m4a'
    sample.write_bytes(b'approved new recording')
    digest = sha256(sample.read_bytes()).hexdigest()
    spec = replace(cover.legacy_order(), folder=folder, preview=sample, preview_digest=digest,
                   upload=sample, upload_digest=digest, style='acoustic piano and solo violin')
    client = Mock()
    client.request.return_value = response(200, b'{"data":{"catalog":{"meta":{"generation_price":"0.9"}}}}')
    with pytest.raises(ValueError, match='价格'):
        cover.submit_once(client, spec)
    assert not (folder / 'order.json').exists()
    client.post.assert_not_called()
    client.request.return_value = response(200, b'{"data":{"catalog":{"meta":{"generation_price":"0.6"}}}}')
    client.post.return_value = response(200, b'{"code":200,"data":{"clips":[{"song_id":"new-id"}]}}')
    assert cover.submit_once(client, spec) == ['new-id']
    params = client.post.call_args.kwargs['json']
    assert params['file_name'] == sample.name
    assert base64.b64decode(params['file_base64']) == sample.read_bytes()
    assert params['style'] == spec.style and params['instrumental'] and not params['max_mode']
    assert cover.order_state(spec) == 'accepted' and cover.order_state() == 'new'
    client.post.assert_called_once()

@pytest.mark.parametrize('url', [
    'https://unlisted.example/signed?token=secret',
    'https://cdn1.suno.ai:bad/a',
    None,
    'https://cdn1.suno.ai/expired',
])
def test_collect_uses_fixed_download_for_exact_song(tmp_path, monkeypatch, url):
    from types import SimpleNamespace
    ident = '12345678-1234-4234-8234-123456789abc'
    fixed = MagicMock()
    media = MagicMock()
    media.get.return_value.__enter__.return_value = response(404, b'')
    media.__enter__.return_value = media
    monkeypatch.setattr(cover.requests, 'Session', lambda: media)
    monkeypatch.setattr(cover, 'api', lambda c, endpoint, body: [
        {'song_id': ident, 'status': 'completed', 'audio_url': url}
    ])
    reply = response(200, b'audio fixture')
    reply.headers['Content-Type'] = 'audio/mpeg'
    fixed.post.return_value.__enter__.return_value = reply
    path = tmp_path / 'candidate-1.mp3'
    assert cover.collect(fixed, [ident], SimpleNamespace(folder=tmp_path)) == [path]
    assert path.read_bytes() == b'audio fixture'
    fixed.post.assert_called_once_with(cover.ORIGIN + '/api/music/download-file',
        json={'song_id': ident, 'kind': 'song'}, stream=True, timeout=(15, 120), allow_redirects=False)
    fixed.get.assert_not_called()
    if url == 'https://cdn1.suno.ai/expired':
        assert media.get.call_count == 1
    else:
        media.get.assert_not_called()


@pytest.mark.parametrize('status,mime', [(302, 'audio/mpeg'), (200, 'application/json')])
def test_collect_rejects_non_audio_api_response(tmp_path, monkeypatch, status, mime):
    from types import SimpleNamespace
    ident = '12345678-1234-4234-8234-123456789abc'
    fixed, media = MagicMock(), MagicMock()
    media.__enter__.return_value = media
    monkeypatch.setattr(cover.requests, 'Session', lambda: media)
    monkeypatch.setattr(cover, 'api', lambda *a: [
        {'song_id': ident, 'status': 'completed', 'audio_url': 'https://unlisted.example/file'}
    ])
    reply = response(status, b'not audio')
    reply.headers.update({'Content-Type': mime, 'Location': 'https://unlisted.example/file'})
    fixed.post.return_value.__enter__.return_value = reply
    with pytest.raises(ValueError, match='原订单'):
        cover.collect(fixed, [ident], SimpleNamespace(folder=tmp_path))
    assert not list(tmp_path.glob('*.mp3'))
    assert fixed.post.call_count == 1
    media.get.assert_not_called()
