"""Official ChatGPT plan OAuth. No API-key fallback or Codex credential reuse."""

import base64
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid
import webbrowser

import requests

from .windows_data import data_path

ISSUER = 'https://auth.openai.com'
AUTHORIZE = ISSUER + '/api/accounts/authorize'
TOKEN = ISSUER + '/api/accounts/oauth/token'
JWKS = ISSUER + '/.well-known/jwks.json'
RESOURCE = 'https://api.openai.com/v1'
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
DEFAULT_FOLDER = data_path('work/.chatgpt-auth')


class AuthError(ValueError):
    pass


def dpapi(data, decrypt=False):
    """Encrypt for the current Windows user; never persist a plaintext token."""
    if os.name != 'nt':
        raise AuthError('Credential storage currently requires Windows DPAPI')
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
    buffer = ctypes.create_string_buffer(data)
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise AuthError('Windows credential encryption/decryption failed')
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        kernel.LocalFree(outgoing.data)


@contextmanager
def vault(folder=DEFAULT_FOLDER):
    """Serialize login/refresh/use so rotating tokens cannot race across processes."""
    import msvcrt
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'session.lock').open('a+b') as lock:
        lock.seek(0)
        if os.fstat(lock.fileno()).st_size == 0:
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise AuthError('Another ChatGPT operation is running; retry after it finishes') from None
        try:
            path = folder / 'credentials.dpapi'
            data = json.loads(dpapi(path.read_bytes(), True)) if path.exists() else {
                'host_id': 'urn:uuid:' + str(uuid.uuid4()), 'accounts': {}, 'active': None}
            def save():
                encrypted = dpapi(json.dumps(data, allow_nan=False).encode('utf-8'))
                fd, name = tempfile.mkstemp(prefix='auth-', dir=folder)
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(encrypted)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(name, path)
                finally:
                    if os.path.exists(name):
                        os.unlink(name)
            save()  # Persist host ID even if the first login is cancelled.
            yield data, save
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


class Transport:
    def __init__(self, proxy=None):
        self.session = requests.Session()
        if proxy:
            if urlsplit(proxy).scheme not in ('http', 'https'):
                raise AuthError('Proxy must use http or https')
            self.session.trust_env = False
            self.session.proxies = {'http': proxy, 'https': proxy}

    def request(self, method, url, **kwargs):
        if urlsplit(url).scheme != 'https' or urlsplit(url).netloc not in ('auth.openai.com', 'api.openai.com'):
            raise AuthError('Unexpected OpenAI endpoint')
        try:
            timeout = kwargs.pop('timeout', (15, 60))
            response = self.session.request(method, url, timeout=timeout, allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise AuthError('OpenAI network connection failed; check network/proxy settings') from None
        if not 200 <= response.status_code < 300:
            code = 'request_failed'
            try:
                body = response.json()
                error = body.get('error', {})
                value = error.get('code') if isinstance(error, dict) else error
                if isinstance(value, str) and len(value) < 100 and all(c.isalnum() or c == '_' for c in value):
                    code = value
            except (ValueError, AttributeError):
                pass
            status = response.status_code
            response.close()
            raise AuthError('OpenAI HTTP %s: %s (no paid API fallback)' % (status, code))
        return response

    def json(self, method, url, **kwargs):
        with self.request(method, url, **kwargs) as response:
            try:
                return response.json()
            except ValueError:
                raise AuthError('OpenAI returned invalid JSON') from None


def verify_identity(token, client_id, nonce, keys):
    import jwt
    try:
        header = jwt.get_unverified_header(token)
        if header.get('alg') not in ('RS256', 'ES256'):
            raise AuthError('Unsupported identity signature algorithm')
        matches = [k for k in keys['keys'] if k.get('kid') == header.get('kid')]
        if len(matches) != 1:
            raise AuthError('Identity signing key not found')
        key = jwt.PyJWK.from_dict(matches[0], algorithm=header['alg']).key
        claims = jwt.decode(token, key, algorithms=[header['alg']], audience=client_id,
                            issuer=ISSUER, leeway=5,
                            options={'require': ['sub', 'exp', 'iat', 'nonce']})
        if not isinstance(claims['sub'], str) or not claims['sub']:
            raise AuthError('Invalid account identity')
        if not secrets.compare_digest(str(claims['nonce']), nonce):
            raise AuthError('Identity nonce mismatch')
        if 'azp' in claims and claims['azp'] != client_id:
            raise AuthError('Identity authorized party mismatch')
        return claims
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise AuthError('ChatGPT identity verification failed') from None


def token_record(tokens, client_id, identity, previous=None):
    scopes = tokens.get('scope', '')
    if not isinstance(scopes, str) or not {'chatgpt.tokens.use.direct', 'resource.invoke'} <= set(scopes.split()):
        raise AuthError('ChatGPT plan usage permission was not granted')
    if tokens.get('token_type', '').lower() != 'bearer':
        raise AuthError('Unsupported token type')
    expires = tokens.get('expires_in')
    if type(expires) not in (int, float) or not 0 < expires <= 31536000:
        raise AuthError('Invalid token expiry')
    result = dict(previous or {}, client_id=client_id, subject=identity['sub'],
                  email=identity.get('email'), scopes=scopes.split(), expires_at=time.time() + expires)
    for field in ('access_token', 'refresh_token', 'id_token'):
        value = tokens.get(field, result.get(field))
        if not isinstance(value, str) or not value:
            raise AuthError('Incomplete token response')
        result[field] = value
    return result


def callback_values(path, state, client_id=None):
    parsed = urlsplit(path)
    if parsed.path != '/auth/callback':
        raise AuthError('Unexpected callback path')
    query = parse_qs(parsed.query, keep_blank_values=True)
    if any(len(v) != 1 for v in query.values()):
        raise AuthError('Duplicate callback parameter')
    if not secrets.compare_digest(query.get('state', [''])[0], state):
        raise AuthError('Callback state mismatch')
    if 'error' in query:
        raise AuthError('ChatGPT authorization was denied or failed')
    issued = query.get('client_id', [client_id])[0]
    code = query.get('code', [''])[0]
    if not issued or issued == 'dynamic_agent_client' or not code:
        raise AuthError('Incomplete ChatGPT registration')
    if client_id and client_id != issued:
        raise AuthError('Returning account client ID mismatch')
    return issued, code


def login(transport, folder=DEFAULT_FOLDER, account=None, timeout=300, cancelled=None):
    with vault(folder) as (data, save):
        previous = data['accounts'].get(account) if account else None
        if account and previous is None:
            raise AuthError('Unknown account registration')
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        received = {}
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Callback URLs contain a one-time credential.
            def do_GET(self):
                try:
                    issued, code = callback_values(self.path, state, previous['client_id'] if previous else None)
                except AuthError:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b'Authorization not accepted. Check the app and try again.')
                    # Ignore unrelated requests; a matching denial ends this attempt.
                    if parse_qs(urlsplit(self.path).query).get('state') == [state]:
                        received['error'] = 'Authorization failed or was denied'
                    return
                received.update(client_id=issued, code=code)
                self.send_response(200)
                self.send_header('Content-Type', 'text/plain; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.end_headers()
                self.wfile.write(b'Authorization received. Return to Piano Assistant for verification.')
        class CallbackServer(HTTPServer):
            def get_request(self):
                connection, address = super().get_request()
                connection.settimeout(2)
                return connection, address
        with CallbackServer(('127.0.0.1', 0), Handler) as server:
            server.timeout = 1
            redirect = 'http://127.0.0.1:%d/auth/callback' % server.server_port
            params = dict(client_id=previous['client_id'] if previous else 'dynamic_agent_client',
                          ext_agent_host_id=data['host_id'], response_type='code', redirect_uri=redirect,
                          scope=SCOPES, resource=RESOURCE, state=state, nonce=nonce,
                          code_challenge_method='S256', code_challenge=base64.urlsafe_b64encode(
                              hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='))
            if previous:
                if previous.get('id_token'):
                    params['id_token_hint'] = previous['id_token']
            else:
                params['agent_name_hint'] = 'AI Piano Composition Assistant'
            if not webbrowser.open(AUTHORIZE + '?' + urlencode(params)):
                raise AuthError('Could not open the system browser')
            print('Complete Continue with ChatGPT in the browser. Waiting up to %d seconds.' % timeout, flush=True)
            deadline = time.monotonic() + timeout
            while not received and time.monotonic() < deadline:
                if cancelled is not None and cancelled():
                    raise AuthError('ChatGPT authorization cancelled')
                server.handle_request()
        if not received:
            raise AuthError('ChatGPT authorization timed out; run login again')
        if 'error' in received:
            raise AuthError(received['error'])
        if cancelled is not None and cancelled():
            raise AuthError('ChatGPT authorization cancelled')
        tokens = transport.json('POST', TOKEN, data=dict(grant_type='authorization_code',
            client_id=received['client_id'], code=received['code'], code_verifier=verifier,
            redirect_uri=redirect, resource=RESOURCE))
        identity = verify_identity(tokens.get('id_token', ''), received['client_id'], nonce,
                                   transport.json('GET', JWKS))
        if previous and identity['sub'] != previous['subject']:
            raise AuthError('Returning account identity mismatch')
        record = token_record(tokens, received['client_id'], identity)
        key = hashlib.sha256((record['client_id'] + '\0' + record['subject']).encode()).hexdigest()[:16]
        data['accounts'][key] = record
        data['active'] = key
        save()
        return {'state': 'authenticated', 'account': key, 'email': record['email'],
                'billing': 'chatgpt_plan', 'inference': 'not_tested'}


def active_record(data, save, transport):
    record = data['accounts'].get(data['active'])
    if not record or not record.get('access_token'):
        raise AuthError('Sign in with ChatGPT first')
    if record['expires_at'] <= time.time() + 60:
        tokens = transport.json('POST', TOKEN, data=dict(grant_type='refresh_token',
            client_id=record['client_id'], refresh_token=record['refresh_token'], resource=RESOURCE))
        # Identity remains bound to this verified registration. Never trust a new
        # unverified ID-token hint on refresh; require interactive sign-in if changed.
        if tokens.get('id_token') and tokens['id_token'] != record['id_token']:
            tokens['id_token'] = record['id_token']
        tokens.setdefault('scope', ' '.join(record['scopes']))
        updated = token_record(tokens, record['client_id'],
                               {'sub': record['subject'], 'email': record['email']}, record)
        data['accounts'][data['active']] = updated
        save()
        record = updated
    return record


def models(transport, record):
    body = transport.json('GET', RESOURCE + '/models',
                          headers={'Authorization': 'Bearer ' + record['access_token']})
    values = body.get('models')
    if not isinstance(values, list):
        raise AuthError('Unexpected ChatGPT account model catalog')
    return [{'id': m['slug'], 'name': m.get('display_name', m['slug'])}
            for m in values if m.get('visibility') == 'list' and isinstance(m.get('slug'), str)]


def probe(transport, record, model):
    if model not in {m['id'] for m in models(transport, record)}:
        raise AuthError('Model is not available to this ChatGPT account')
    with transport.request('POST', RESOURCE + '/responses', stream=True,
            headers={'Authorization': 'Bearer ' + record['access_token']},
            json={'model': model, 'store': False, 'stream': True,
                  'input': [{'role': 'user', 'content': 'Reply with exactly: PIANO_CONNECTION_OK'}]}) as response:
        return consume_stream(response.iter_lines())


def consume_stream(lines, expected_text='PIANO_CONNECTION_OK', cancelled=None, max_seconds=120):
    """Never count partial output as a completed connection test."""
    total, started, chunks = 0, time.monotonic(), []
    text_chunks = []
    for raw in lines:
        if cancelled is not None and cancelled():
            raise AuthError('Generation cancelled')
        total += len(raw)
        if total > 2_000_000 or time.monotonic() - started > max_seconds:
            raise AuthError('Connection test exceeded response limits')
        line = raw.decode('utf-8') if isinstance(raw, bytes) else raw
        if not line:
            if not chunks:
                continue
            payload = '\n'.join(chunks)
            chunks = []
            if payload == '[DONE]':
                break
            event = json.loads(payload)
            kind = event.get('type')
            if kind == 'response.output_text.delta':
                delta = event.get('delta')
                if not isinstance(delta, str):
                    raise AuthError('Invalid connection text delta')
                text_chunks.append(delta)
            if kind in ('response.failed', 'response.incomplete', 'error'):
                raise AuthError('ChatGPT connection test failed or was incomplete; no paid fallback')
            if kind == 'response.completed':
                result = event.get('response', {})
                if result.get('status') != 'completed':
                    raise AuthError('Invalid completed response')
                output = ''.join(c.get('text', '') for item in result.get('output', [])
                                 if item.get('type') == 'message' for c in item.get('content', [])
                                 if c.get('type') == 'output_text')
                streamed = ''.join(text_chunks)
                if output and streamed and output != streamed:
                    raise AuthError('Completed and streamed connection text disagree')
                # This endpoint can omit output from the terminal event. Text
                # deltas are usable only after a successful completed event.
                output = output or streamed
                if expected_text is None:
                    if not output.strip():
                        raise AuthError('Completed response has no text')
                    return {'text': output, 'model': result.get('model'), 'usage': result.get('usage')}
                if output.strip() != expected_text:
                    raise AuthError('Connection response did not match the test')
                return {'state': 'connection_verified', 'billing': 'chatgpt_plan',
                        'model': result.get('model'), 'usage': result.get('usage'),
                        'candidate_generation': 'not_implemented'}
        elif line.startswith('data:'):
            chunks.append(line[5:].lstrip())
    raise AuthError('Stream ended without response.completed')


def status(folder=DEFAULT_FOLDER):
    with vault(folder) as (data, save):
        return {'active': data['active'], 'billing': 'chatgpt_plan',
                'accounts': [{'id': key, 'email': value['email'],
                              'signed_in': bool(value.get('access_token'))}
                             for key, value in data['accounts'].items()]}


def logout(transport, folder=DEFAULT_FOLDER):
    with vault(folder) as (data, save):
        record = data['accounts'].get(data['active'])
        confirmed = False
        if record and record.get('refresh_token'):
            try:
                discovery = transport.json('GET', ISSUER + '/.well-known/openid-configuration')
                endpoint = discovery.get('revocation_endpoint', '')
                if urlsplit(endpoint).netloc != 'auth.openai.com':
                    raise AuthError('Invalid revocation endpoint')
                with transport.request('POST', endpoint, data={
                    'token': record['refresh_token'], 'token_type_hint': 'refresh_token',
                    'client_id': record['client_id']}):
                    confirmed = True
            except AuthError:
                pass
            for key in ('access_token', 'refresh_token', 'id_token'):
                record.pop(key, None)
            save()
        return {'state': 'signed_out', 'remote_revocation_confirmed': confirmed,
                'notice': None if confirmed else 'Remote revocation not confirmed; disconnect in ChatGPT Settings'}
