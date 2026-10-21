import copy
import json
import time
from urllib.parse import urlencode

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from piano_assistant import chatgpt_auth as auth


@pytest.fixture
def signed():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public['kid'] = 'test'
    claims = dict(sub='person', iss=auth.ISSUER, aud='client', exp=time.time()+60,
                  iat=time.time(), nonce='nonce')
    def encode(changes=None):
        return jwt.encode(dict(claims, **(changes or {})), key, algorithm='RS256', headers={'kid':'test'})
    return encode, {'keys':[public]}


def test_valid_identity(signed):
    encode, keys = signed
    assert auth.verify_identity(encode(), 'client', 'nonce', keys)['sub'] == 'person'


@pytest.mark.parametrize('changes', [dict(iss='wrong'), dict(aud='wrong'), dict(exp=1),
                                    dict(nonce='wrong'), dict(sub=''), dict(azp='other')])
def test_reject_identity(signed, changes):
    encode, keys = signed
    with pytest.raises(auth.AuthError):
        auth.verify_identity(encode(changes), 'client', 'nonce', keys)


def test_bad_signature(signed):
    encode, keys = signed
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    keys['keys'][0] = dict(json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(other.public_key())), kid='test')
    with pytest.raises(auth.AuthError):
        auth.verify_identity(encode(), 'client', 'nonce', keys)


@pytest.mark.parametrize('query', [dict(state='wrong',code='code',client_id='client'),
                                  dict(state='state',error='access_denied'),
                                  dict(state='state',code='code'),
                                  dict(state='state',code='code',client_id='dynamic_agent_client')])
def test_bad_callback(query):
    with pytest.raises(auth.AuthError):
        auth.callback_values('/auth/callback?'+urlencode(query), 'state')


def test_callback_binding():
    path = '/auth/callback?state=state&code=code&client_id=client'
    assert auth.callback_values(path, 'state') == ('client','code')
    with pytest.raises(auth.AuthError):
        auth.callback_values(path, 'state', 'other')
    with pytest.raises(auth.AuthError):
        auth.callback_values(path+'&state=state', 'state')


def test_dpapi_and_vault(tmp_path):
    value = b'access-token-do-not-print'
    assert auth.dpapi(auth.dpapi(value), True) == value
    with auth.vault(tmp_path) as (data, save):
        original_host = data['host_id']
        data['test'] = value.decode()
        save()
        with pytest.raises(auth.AuthError, match='Another'):
            with auth.vault(tmp_path):
                pass
    assert value not in (tmp_path/'credentials.dpapi').read_bytes()
    with auth.vault(tmp_path) as (data, save):
        assert data['host_id'] == original_host
        assert data['test'] == value.decode()


def tokens():
    return dict(scope=auth.SCOPES, token_type='Bearer', expires_in=3600,
                access_token='access',refresh_token='refresh',id_token='id')


@pytest.mark.parametrize('change', [dict(scope='openid email'),dict(expires_in=True),
                                   dict(expires_in=float('nan')),dict(token_type='Basic'),dict(access_token='')])
def test_token_validation(change):
    with pytest.raises(auth.AuthError):
        auth.token_record(dict(tokens(), **change), 'client', {'sub':'person'})


def stream(*events):
    return [line for e in events for line in [('data: '+json.dumps(e)).encode(), b'']]


def test_completed_probe():
    result = auth.consume_stream(stream({'type':'response.completed','response':{
        'status':'completed','model':'test','usage':{'total_tokens':12},
        'output':[{'type':'message','content':[{'type':'output_text','text':'PIANO_CONNECTION_OK'}]}]}}))
    assert result['state'] == 'connection_verified'
    assert result['usage']['total_tokens'] == 12


@pytest.mark.parametrize('kind', ['response.failed','response.incomplete','error','response.output_text.delta'])
def test_partial_or_failed_never_success(kind):
    with pytest.raises(auth.AuthError):
        auth.consume_stream(stream({'type':kind,'delta':'PIANO_CONNECTION_OK'}))


def test_network_error_redacted(monkeypatch):
    transport = auth.Transport()
    def fail(*args, **kwargs):
        raise auth.requests.ConnectionError('secret=must_not_leak')
    monkeypatch.setattr(transport.session, 'request', fail)
    with pytest.raises(auth.AuthError) as error:
        transport.json('GET', auth.JWKS)
    assert 'must_not_leak' not in str(error.value)


def test_refresh_rotation():
    record = auth.token_record(tokens(), 'client', {'sub':'person'})
    record['expires_at'] = 1
    data = {'active':'a','accounts':{'a':record}}
    class Fake:
        def json(self, method, url, **kwargs):
            assert kwargs['data']['client_id'] == 'client'
            assert 'scope' not in kwargs['data']
            return dict(tokens(), refresh_token='rotated',access_token='new')
    calls=[]
    updated = auth.active_record(data, lambda:calls.append(True), Fake())
    assert updated['refresh_token'] == 'rotated' and calls == [True]


def test_completed_probe_with_empty_terminal_output():
    events = [{'type': 'response.output_text.delta', 'delta': part}
              for part in ('PI', 'ANO', '_CONNECTION', '_OK')]
    events.append({'type': 'response.completed', 'response': {
        'status': 'completed', 'model': 'test', 'output': [], 'usage': {'total_tokens': 23}}})
    assert auth.consume_stream(stream(*events))['state'] == 'connection_verified'


@pytest.mark.parametrize('terminal', ['response.failed', 'response.incomplete', 'error', None])
def test_matching_deltas_still_require_successful_terminal(terminal):
    events = [{'type': 'response.output_text.delta', 'delta': 'PIANO_CONNECTION_OK'}]
    if terminal:
        events.append({'type': terminal})
    with pytest.raises(auth.AuthError):
        auth.consume_stream(stream(*events))


@pytest.mark.parametrize('delta', ['wrong', 123])
def test_wrong_or_invalid_streamed_text_rejected(delta):
    with pytest.raises(auth.AuthError):
        auth.consume_stream(stream({'type': 'response.output_text.delta', 'delta': delta},
            {'type': 'response.completed', 'response': {'status': 'completed', 'output': []}}))


def test_conflicting_completed_output_rejected():
    with pytest.raises(auth.AuthError, match='disagree'):
        auth.consume_stream(stream({'type': 'response.output_text.delta', 'delta': 'wrong'},
            {'type': 'response.completed', 'response': {'status': 'completed', 'output': [
                {'type': 'message', 'content': [{'type': 'output_text', 'text': 'PIANO_CONNECTION_OK'}]}]}}))
