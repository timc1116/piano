import base64
from decimal import Decimal
from dataclasses import replace
from hashlib import sha256
import json
from unittest.mock import Mock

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
