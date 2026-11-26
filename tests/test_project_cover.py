
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from decimal import Decimal
from hashlib import sha256

import pytest
import requests

from piano_assistant import project_cover as pc
from piano_assistant import suno_api_io as api


def write_wave(path, seconds):
    import wave
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','PCM'))
        stream.writeframes(bytes(2*round(seconds*8000)))


@pytest.mark.parametrize('seconds,allowed', [(19.99,False),(20.00,True),(20.01,True)])
def test_verified_duration_gate(order, seconds, allowed):
    write_wave(order.recording,seconds)
    order.binding.update(recording_sha256=sha256(order.recording.read_bytes()).hexdigest(), end_seconds=seconds)
    if not allowed:
        with pytest.raises(ValueError):
            pc.capture(order,'synthetic','keep melody',seconds)
        with pytest.raises(ValueError):
            pc.capture(order,'synthetic','keep melody',20.)
        assert pc.current(order)==('new',None)
        return
    snap=pc.capture(order,'synthetic','keep melody',seconds)
    assert snap['duration']==seconds
    assert pc.execute(snap,run=lambda **_:True) is True


@pytest.fixture
def order(tmp_path, monkeypatch):
    source=tmp_path/'fresh.wav'; write_wave(source,20.)
    base=tmp_path/'original.piano'; base.write_bytes(b'unchanged project')
    model=SimpleNamespace(recording=source, base=base, piece={'piece_id':'piece-A','version_id':'version-1'},
        binding={'recording_sha256':sha256(source.read_bytes()).hexdigest(),'start_seconds':0.,'end_seconds':20.})
    monkeypatch.setenv('PIANO_ASSISTANT_DATA_ROOT',str(tmp_path/'private'))
    monkeypatch.setattr(api,'account_balance',lambda:(Decimal('.6'),Decimal(0)))
    monkeypatch.setattr(api,'api',lambda *a: {'data':{'catalog':{'meta':{'generation_price':'0.60'}}}})
    monkeypatch.setattr(requests,'Session',lambda:pytest.fail("the real network was requested"))
    return model


def respond(payload, status=200):
    r=requests.Response()
    r.status_code=status
    r._content=json.dumps(payload).encode()
    r._content_consumed=True
    return r


def test_generic_submit_immutable_and_receipt_bound(order):
    assert pc.current(order)==('new',None)
    snap=pc.capture(order,'Brand-new piece','retain theme',20.)
    folder=snap['folder']
    assert not folder.exists()
    client=Mock()
    client.post.return_value=respond({'code':200,'data':{'clips':[{'song_id':'x'},{'song_id':'y'}]}})
    def run(*,approve_new,order_spec):
        assert approve_new and order_spec.base.read_bytes()==order.base.read_bytes()
        return api.submit_once(client,order_spec)
    assert pc.execute(snap,run=run)==['x','y']
    assert client.post.call_count==1
    body=client.post.call_args.kwargs['json']
    assert body['prompt']=='retain theme' and body['instrumental'] and not body['max_mode']
    state,spec=pc.current(order)
    assert state=='accepted'
    assert spec.operation['snapshot_sha256']==sha256(order.base.read_bytes()).hexdigest()
    result=pc.recover(spec,run=lambda **kwargs: kwargs)
    assert not result['approve_new'] and result['order_spec'].operation==spec.operation
    with pytest.raises(ValueError): pc.execute(snap,run=run)
    clone=SimpleNamespace(**vars(order))
    clone.piece=dict(order.piece,piece_id='piece-B')
    assert pc.current(clone)==('other-project',None)
    rec=folder/'receipt.json'
    receipt=json.loads(rec.read_text('utf8'))
    receipt['operation']['piece_id']='not this project'
    rec.write_text(json.dumps(receipt),'utf8')
    assert pc.current(order)[0]=='unknown'
    with pytest.raises(ValueError):pc.recover(spec,run=lambda **_:pytest.fail('unsafe refetch'))
    assert client.post.call_count==1


def test_unknown_after_lost_direct_reply_never_retries(order):
    snap=pc.capture(order,'fresh','required change',20.)
    client=Mock()
    client.post.side_effect=requests.ReadTimeout()
    run=lambda **kwargs: api.submit_once(client,kwargs['order_spec'])
    with pytest.raises(ValueError):pc.execute(snap,run=run)
    assert pc.current(order)[0]=='unknown'
    with pytest.raises(ValueError):pc.execute(snap,run=run)
    assert client.post.call_count==1


def test_changed_base_or_audio_and_excerpt_stay_local(order):
    snap=pc.capture(order,'fresh','fixture',20.)
    order.base.write_bytes(b'changed project')
    with pytest.raises(ValueError):pc.execute(snap,run=lambda **_:pytest.fail('changed base'))
    assert not snap['folder'].exists()
    with pytest.raises(ValueError):pc.capture(order,'fresh','excerpt check',10.)
    order.recording.write_bytes(b'different recording')
    with pytest.raises(ValueError):pc.capture(order,'fresh','fixture',20.)
    assert not snap['folder'].exists()


@pytest.mark.parametrize('url', ['http://cdn1.suno.ai/a', 'https://127.0.0.1/a',
    'https://cdn1.suno.ai.evil.example/a','https://cdn1.suno.ai@evil.example/a',
    'https://cdn1.suno.ai:81/a'])
def test_invalid_media_route_never_contacts_host(tmp_path,url):
    media=Mock()
    with pytest.raises(ValueError):
        pc.download(media,url,tmp_path/'candidate.mp3')
    media.get.assert_not_called()

@pytest.mark.parametrize('host', [
    'cdn.suno-api.io', 'media.suno-api.io',
    'suno-api-hk-1437223057.cos.ap-hongkong.myqcloud.com',
])
def test_documented_media_host_is_trusted_by_exact_name(host):
    assert pc.trusted_media_url('https://' + host + '/audio.mp3?signature=fixture')
    assert not pc.trusted_media_url('https://' + host + '.example.com/audio.mp3')
