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
# Combine the values for authorize.
AUTHORIZE = ISSUER + '/api/accounts/authorize'
# Combine the values for token.
TOKEN = ISSUER + '/api/accounts/oauth/token'
# Combine the values for jwks.
JWKS = ISSUER + '/.well-known/jwks.json'
RESOURCE = 'https://api.openai.com/v1'
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
# Use data path to compute default folder.
DEFAULT_FOLDER = data_path('work/.chatgpt-auth')


# Group the state and operations for auth error.
class AuthError(ValueError):
    pass


def dpapi(data, decrypt=False):
    """Encrypt for the current Windows user; never persist a plaintext token."""
    # Reject this input when os.name != 'nt'.
    if os.name != 'nt':
        raise AuthError('Credential storage currently requires Windows DPAPI')
    # Group the state and operations for blob.
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
    # Use create string buffer on ctypes to compute buffer.
    buffer = ctypes.create_string_buffer(data)
    # Use blob to compute incoming.
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    # Use blob to compute outgoing.
    outgoing = Blob()
    # Use win dll on ctypes to compute crypt.
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    # Use win dll on ctypes to compute kernel.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    # Choose fn based on decrypt.
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    # Assemble the list for argtypes.
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise AuthError('Windows credential encryption/decryption failed')
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        # Local free on kernel.
        kernel.LocalFree(outgoing.data)


@contextmanager
def vault(folder=DEFAULT_FOLDER):
    """Serialize login/refresh/use so rotating tokens cannot race across processes."""
    import msvcrt
    # Use path to compute folder.
    folder = Path(folder)
    # Mkdir on folder.
    folder.mkdir(parents=True, exist_ok=True)
    # Keep open scoped to this block.
    with (folder / 'session.lock').open('a+b') as lock:
        # Seek on lock.
        lock.seek(0)
        # Handle the case where os.fstat(lock.fileno()).st_size == 0.
        if os.fstat(lock.fileno()).st_size == 0:
            # Write on lock.
            lock.write(b'0')
            # Flush on lock.
            lock.flush()
        # Seek on lock.
        lock.seek(0)
        try:
            # Locking on msvcrt.
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise AuthError('Another ChatGPT operation is running; retry after it finishes') from None
        try:
            # Divide to calculate path.
            path = folder / 'credentials.dpapi'
            # Choose data based on path.exists().
            data = json.loads(dpapi(path.read_bytes(), True)) if path.exists() else {
                'host_id': 'urn:uuid:' + str(uuid.uuid4()), 'accounts': {}, 'active': None}
            # Save.
            def save():
                # Use dpapi to compute encrypted.
                encrypted = dpapi(json.dumps(data, allow_nan=False).encode('utf-8'))
                # Use mkstemp on tempfile to compute fd, name.
                fd, name = tempfile.mkstemp(prefix='auth-', dir=folder)
                try:
                    # Keep fdopen on os scoped to this block.
                    with os.fdopen(fd, 'wb') as stream:
                        # Write on stream.
                        stream.write(encrypted)
                        # Flush on stream.
                        stream.flush()
                        # Fsync on os.
                        os.fsync(stream.fileno())
                    # Replace on os.
                    os.replace(name, path)
                finally:
                    # Handle the case where os.path.exists(name).
                    if os.path.exists(name):
                        # Unlink on os.
                        os.unlink(name)
            save()  # Persist host ID even if the first login is cancelled.
            yield data, save
        finally:
            # Seek on lock.
            lock.seek(0)
            # Locking on msvcrt.
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


# Group the state and operations for transport.
class Transport:
    # Set up the transport state and dependencies.
    def __init__(self, proxy=None):
        # Prepare session for this step.
        self.session = requests.Session()
        # Handle the case where proxy.
        if proxy:
            # Reject this input when urlsplit(proxy).scheme not in ('http', 'https').
            if urlsplit(proxy).scheme not in ('http', 'https'):
                raise AuthError('Proxy must use http or https')
            self.session.trust_env = False
            self.session.proxies = {'http': proxy, 'https': proxy}

    def request(self, method, url, **kwargs):
        if urlsplit(url).scheme != 'https' or urlsplit(url).netloc not in ('auth.openai.com', 'api.openai.com'):
            raise AuthError('Unexpected OpenAI endpoint')
        try:
            # Use pop on kwargs to compute timeout.
            timeout = kwargs.pop('timeout', (15, 60))
            # Use request on session to compute response.
            response = self.session.request(method, url, timeout=timeout, allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise AuthError('OpenAI network connection failed; check network/proxy settings') from None
        # Handle the case where not 200 <= response.status_code < 300.
        if not 200 <= response.status_code < 300:
            code = 'request_failed'
            try:
                # Use json on response to compute body.
                body = response.json()
                # Look up 'error' on body for error.
                error = body.get('error', {})
                # Choose value based on isinstance(error, dict).
                value = error.get('code') if isinstance(error, dict) else error
                if isinstance(value, str) and len(value) < 100 and all(c.isalnum() or c == '_' for c in value):
                    code = value
            except (ValueError, AttributeError):
                pass
            status = response.status_code
            # Close on response.
            response.close()
            raise AuthError('OpenAI HTTP %s: %s (no paid API fallback)' % (status, code))
        return response

    def json(self, method, url, **kwargs):
        # Keep request scoped to this block.
        with self.request(method, url, **kwargs) as response:
            try:
                return response.json()
            except ValueError:
                raise AuthError('OpenAI returned invalid JSON') from None


# Verify identity.
def verify_identity(token, client_id, nonce, keys):
    import jwt
    try:
        # Use get unverified header on jwt to compute header.
        header = jwt.get_unverified_header(token)
        # Reject this input when header.get('alg') not in ('RS256', 'ES256').
        if header.get('alg') not in ('RS256', 'ES256'):
            raise AuthError('Unsupported identity signature algorithm')
        # Collect the selected entries as matches.
        matches = [k for k in keys['keys'] if k.get('kid') == header.get('kid')]
        # Reject this input when len(matches) != 1.
        if len(matches) != 1:
            raise AuthError('Identity signing key not found')
        key = jwt.PyJWK.from_dict(matches[0], algorithm=header['alg']).key
        # Use decode on jwt to compute claims.
        claims = jwt.decode(token, key, algorithms=[header['alg']], audience=client_id,
                            issuer=ISSUER, leeway=5,
                            options={'require': ['sub', 'exp', 'iat', 'nonce']})
        # Reject this input when not isinstance(claims['sub'], str) or not claims['sub'].
        if not isinstance(claims['sub'], str) or not claims['sub']:
            raise AuthError('Invalid account identity')
        # Reject this input when not secrets.compare_digest(str(claims['nonce']), nonce).
        if not secrets.compare_digest(str(claims['nonce']), nonce):
            raise AuthError('Identity nonce mismatch')
        # Reject this input when 'azp' in claims and claims['azp'] != client_id.
        if 'azp' in claims and claims['azp'] != client_id:
            raise AuthError('Identity authorized party mismatch')
        return claims
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise AuthError('ChatGPT identity verification failed') from None


def token_record(tokens, client_id, identity, previous=None):
    # Look up 'scope' on tokens for scopes.
    scopes = tokens.get('scope', '')
    if not isinstance(scopes, str) or not {'chatgpt.tokens.use.direct', 'resource.invoke'} <= set(scopes.split()):
        raise AuthError('ChatGPT plan usage permission was not granted')
    # Reject this input when tokens.get('token_type', '').lower() != 'bearer'.
    if tokens.get('token_type', '').lower() != 'bearer':
        raise AuthError('Unsupported token type')
    # Look up 'expires_in' on tokens for expires.
    expires = tokens.get('expires_in')
    # Reject this input when type(expires) not in (int, float) or not 0 < expires <= 31536000.
    if type(expires) not in (int, float) or not 0 < expires <= 31536000:
        raise AuthError('Invalid token expiry')
    # Snapshot result as a dict.
    result = dict(previous or {}, client_id=client_id, subject=identity['sub'],
                  email=identity.get('email'), scopes=scopes.split(), expires_at=time.time() + expires)
    # Process field from ('access_token', 'refresh_token', 'id_token').
    for field in ('access_token', 'refresh_token', 'id_token'):
        # Look up field on tokens for value.
        value = tokens.get(field, result.get(field))
        # Reject this input when not isinstance(value, str) or not value.
        if not isinstance(value, str) or not value:
            raise AuthError('Incomplete token response')
        result[field] = value
    return result


def callback_values(path, state, client_id=None):
    # Use urlsplit to compute parsed.
    parsed = urlsplit(path)
    # Reject this input when parsed.path != '/auth/callback'.
    if parsed.path != '/auth/callback':
        raise AuthError('Unexpected callback path')
    # Use parse qs to compute query.
    query = parse_qs(parsed.query, keep_blank_values=True)
    # Reject this input when any((len(v) != 1 for v in query.values())).
    if any(len(v) != 1 for v in query.values()):
        raise AuthError('Duplicate callback parameter')
    # Reject this input when not secrets.compare_digest(query.get('state', [''])[0], state).
    if not secrets.compare_digest(query.get('state', [''])[0], state):
        raise AuthError('Callback state mismatch')
    # Reject this input when 'error' in query.
    if 'error' in query:
        raise AuthError('ChatGPT authorization was denied or failed')
    issued = query.get('client_id', [client_id])[0]
    code = query.get('code', [''])[0]
    # Reject this input when not issued or issued == 'dynamic_agent_client' or (not code).
    if not issued or issued == 'dynamic_agent_client' or not code:
        raise AuthError('Incomplete ChatGPT registration')
    # Reject this input when client_id and client_id != issued.
    if client_id and client_id != issued:
        raise AuthError('Returning account client ID mismatch')
    return issued, code


def login(transport, folder=DEFAULT_FOLDER, account=None, timeout=300, cancelled=None):
    # Keep vault scoped to this block.
    with vault(folder) as (data, save):
        # Choose previous based on account.
        previous = data['accounts'].get(account) if account else None
        # Reject this input when account and previous is None.
        if account and previous is None:
            raise AuthError('Unknown account registration')
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        received = {}
        # Group the state and operations for handler.
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # Callback URLs contain a one-time credential.
            def do_GET(self):
                try:
                    # Use callback values to compute issued, code.
                    issued, code = callback_values(self.path, state, previous['client_id'] if previous else None)
                except AuthError:
                    # Send response.
                    self.send_response(400)
                    # End headers.
                    self.end_headers()
                    # Write on wfile.
                    self.wfile.write(b'Authorization not accepted. Check the app and try again.')
                    # Ignore unrelated requests; a matching denial ends this attempt.
                    if parse_qs(urlsplit(self.path).query).get('state') == [state]:
                        received['error'] = 'Authorization failed or was denied'
                    return
                # Merge these entries into received.
                received.update(client_id=issued, code=code)
                # Send response.
                self.send_response(200)
                # Send header.
                self.send_header('Content-Type', 'text/plain; charset=utf-8')
                # Send header.
                self.send_header('Cache-Control', 'no-store')
                # Send header.
                self.send_header('Referrer-Policy', 'no-referrer')
                # End headers.
                self.end_headers()
                # Write on wfile.
                self.wfile.write(b'Authorization received. Return to Piano Assistant for verification.')
        # Group the state and operations for callback server.
        class CallbackServer(HTTPServer):
            # Get request.
            def get_request(self):
                # Use get request on super() to compute connection, address.
                connection, address = super().get_request()
                # Settimeout on connection.
                connection.settimeout(2)
                return connection, address
        # Keep callback server scoped to this block.
        with CallbackServer(('127.0.0.1', 0), Handler) as server:
            server.timeout = 1
            # Use the remainder for redirect.
            redirect = 'http://127.0.0.1:%d/auth/callback' % server.server_port
            # Snapshot params as a dict.
            params = dict(client_id=previous['client_id'] if previous else 'dynamic_agent_client',
                          ext_agent_host_id=data['host_id'], response_type='code', redirect_uri=redirect,
                          scope=SCOPES, resource=RESOURCE, state=state, nonce=nonce,
                          code_challenge_method='S256', code_challenge=base64.urlsafe_b64encode(
                              hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='))
            # Handle the case where previous.
            if previous:
                # Handle the case where previous.get('id_token').
                if previous.get('id_token'):
                    params['id_token_hint'] = previous['id_token']
            else:
                params['agent_name_hint'] = 'AI Piano Composition Assistant'
            # Reject this input when not webbrowser.open(AUTHORIZE + '?' + urlencode(params)).
            if not webbrowser.open(AUTHORIZE + '?' + urlencode(params)):
                raise AuthError('Could not open the system browser')
            print('Complete Continue with ChatGPT in the browser. Waiting up to %d seconds.' % timeout, flush=True)
            # Combine the values for deadline.
            deadline = time.monotonic() + timeout
            # Keep processing while not received and time.monotonic() < deadline.
            while not received and time.monotonic() < deadline:
                # Reject this input when cancelled is not None and cancelled().
                if cancelled is not None and cancelled():
                    raise AuthError('ChatGPT authorization cancelled')
                # Handle request on server.
                server.handle_request()
        # Reject this input when no received.
        if not received:
            raise AuthError('ChatGPT authorization timed out; run login again')
        # Reject this input when 'error' in received.
        if 'error' in received:
            raise AuthError(received['error'])
        # Reject this input when cancelled is not None and cancelled().
        if cancelled is not None and cancelled():
            raise AuthError('ChatGPT authorization cancelled')
        # Use json on transport to compute tokens.
        tokens = transport.json('POST', TOKEN, data=dict(grant_type='authorization_code',
            client_id=received['client_id'], code=received['code'], code_verifier=verifier,
            redirect_uri=redirect, resource=RESOURCE))
        # Use verify identity to compute identity.
        identity = verify_identity(tokens.get('id_token', ''), received['client_id'], nonce,
                                   transport.json('GET', JWKS))
        # Reject this input when previous and identity['sub'] != previous['subject'].
        if previous and identity['sub'] != previous['subject']:
            raise AuthError('Returning account identity mismatch')
        # Use token record to compute record.
        record = token_record(tokens, received['client_id'], identity)
        key = hashlib.sha256((record['client_id'] + '\0' + record['subject']).encode()).hexdigest()[:16]
        data['accounts'][key] = record
        data['active'] = key
        # Save.
        save()
        return {'state': 'authenticated', 'account': key, 'email': record['email'],
                'billing': 'chatgpt_plan', 'inference': 'not_tested'}


def active_record(data, save, transport):
    # Look up data['active'] on data['accounts'] for record.
    record = data['accounts'].get(data['active'])
    # Reject this input when not record or not record.get('access_token').
    if not record or not record.get('access_token'):
        raise AuthError('Sign in with ChatGPT first')
    # Handle the case where record['expires_at'] <= time.time() + 60.
    if record['expires_at'] <= time.time() + 60:
        # Use json on transport to compute tokens.
        tokens = transport.json('POST', TOKEN, data=dict(grant_type='refresh_token',
            client_id=record['client_id'], refresh_token=record['refresh_token'], resource=RESOURCE))
        # Identity remains bound to this verified registration. Never trust a new
        # unverified ID-token hint on refresh; require interactive sign-in if changed.
        if tokens.get('id_token') and tokens['id_token'] != record['id_token']:
            tokens['id_token'] = record['id_token']
        # Setdefault on tokens.
        tokens.setdefault('scope', ' '.join(record['scopes']))
        # Use token record to compute updated.
        updated = token_record(tokens, record['client_id'],
                               {'sub': record['subject'], 'email': record['email']}, record)
        data['accounts'][data['active']] = updated
        # Save.
        save()
        record = updated
    return record


def models(transport, record):
    # Use json on transport to compute body.
    body = transport.json('GET', RESOURCE + '/models',
                          headers={'Authorization': 'Bearer ' + record['access_token']})
    # Look up 'models' on body for values.
    values = body.get('models')
    # Reject this input when not isinstance(values, list).
    if not isinstance(values, list):
        raise AuthError('Unexpected ChatGPT account model catalog')
    return [{'id': m['slug'], 'name': m.get('display_name', m['slug'])}
            for m in values if m.get('visibility') == 'list' and isinstance(m.get('slug'), str)]


def probe(transport, record, model):
    # Reject this input when model not in {m['id'] for m in models(transport, record)}.
    if model not in {m['id'] for m in models(transport, record)}:
        raise AuthError('Model is not available to this ChatGPT account')
    # Keep request on transport scoped to this block.
    with transport.request('POST', RESOURCE + '/responses', stream=True,
            headers={'Authorization': 'Bearer ' + record['access_token']},
            json={'model': model, 'store': False, 'stream': True,
                  'input': [{'role': 'user', 'content': 'Reply with exactly: PIANO_CONNECTION_OK'}]}) as response:
        return consume_stream(response.iter_lines())


def consume_stream(lines, expected_text='PIANO_CONNECTION_OK', cancelled=None, max_seconds=120):
    """Never count partial output as a completed connection test."""
    total, started, chunks = 0, time.monotonic(), []
    # Start an empty list for text chunks.
    text_chunks = []
    # Process raw from lines.
    for raw in lines:
        # Reject this input when cancelled is not None and cancelled().
        if cancelled is not None and cancelled():
            raise AuthError('Generation cancelled')
        # Accumulate total for this step.
        total += len(raw)
        # Reject this input when total > 2000000 or time.monotonic() - started > max_seconds.
        if total > 2_000_000 or time.monotonic() - started > max_seconds:
            raise AuthError('Connection test exceeded response limits')
        # Choose line based on isinstance(raw, bytes).
        line = raw.decode('utf-8') if isinstance(raw, bytes) else raw
        # Handle the case where no line.
        if not line:
            # Skip this entry when no chunks.
            if not chunks:
                continue
            # Use join on '\n' to compute payload.
            payload = '\n'.join(chunks)
            chunks = []
            # Handle the case where payload == '[DONE]'.
            if payload == '[DONE]':
                break
            # Use loads on json to compute event.
            event = json.loads(payload)
            # Look up 'type' on event for kind.
            kind = event.get('type')
            # Handle the case where kind == 'response.output_text.delta'.
            if kind == 'response.output_text.delta':
                # Look up 'delta' on event for delta.
                delta = event.get('delta')
                # Reject this input when not isinstance(delta, str).
                if not isinstance(delta, str):
                    raise AuthError('Invalid connection text delta')
                # Collect delta in text chunks.
                text_chunks.append(delta)
            # Reject this input when kind in ('response.failed', 'response.incomplete', 'error').
            if kind in ('response.failed', 'response.incomplete', 'error'):
                raise AuthError('ChatGPT connection test failed or was incomplete; no paid fallback')
            # Handle the case where kind == 'response.completed'.
            if kind == 'response.completed':
                # Look up 'response' on event for result.
                result = event.get('response', {})
                # Reject this input when result.get('status') != 'completed'.
                if result.get('status') != 'completed':
                    raise AuthError('Invalid completed response')
                # Use join on '' to compute output.
                output = ''.join(c.get('text', '') for item in result.get('output', [])
                                 if item.get('type') == 'message' for c in item.get('content', [])
                                 if c.get('type') == 'output_text')
                # Use join on '' to compute streamed.
                streamed = ''.join(text_chunks)
                # Reject this input when output and streamed and (output != streamed).
                if output and streamed and output != streamed:
                    raise AuthError('Completed and streamed connection text disagree')
                # This endpoint can omit output from the terminal event. Text
                # deltas are usable only after a successful completed event.
                output = output or streamed
                # Handle a missing expected text.
                if expected_text is None:
                    # Reject this input when not output.strip().
                    if not output.strip():
                        raise AuthError('Completed response has no text')
                    return {'text': output, 'model': result.get('model'), 'usage': result.get('usage')}
                # Reject this input when output.strip() != expected_text.
                if output.strip() != expected_text:
                    raise AuthError('Connection response did not match the test')
                return {'state': 'connection_verified', 'billing': 'chatgpt_plan',
                        'model': result.get('model'), 'usage': result.get('usage'),
                        'candidate_generation': 'not_implemented'}
        elif line.startswith('data:'):
            # Collect line[5:].lstrip() in chunks.
            chunks.append(line[5:].lstrip())
    raise AuthError('Stream ended without response.completed')


def status(folder=DEFAULT_FOLDER):
    # Keep vault scoped to this block.
    with vault(folder) as (data, save):
        return {'active': data['active'], 'billing': 'chatgpt_plan',
                'accounts': [{'id': key, 'email': value['email'],
                              'signed_in': bool(value.get('access_token'))}
                             for key, value in data['accounts'].items()]}


def logout(transport, folder=DEFAULT_FOLDER):
    # Keep vault scoped to this block.
    with vault(folder) as (data, save):
        # Look up data['active'] on data['accounts'] for record.
        record = data['accounts'].get(data['active'])
        confirmed = False
        # Handle the case where record and record.get('refresh_token').
        if record and record.get('refresh_token'):
            try:
                # Use json on transport to compute discovery.
                discovery = transport.json('GET', ISSUER + '/.well-known/openid-configuration')
                # Look up 'revocation_endpoint' on discovery for endpoint.
                endpoint = discovery.get('revocation_endpoint', '')
                # Reject this input when urlsplit(endpoint).netloc != 'auth.openai.com'.
                if urlsplit(endpoint).netloc != 'auth.openai.com':
                    raise AuthError('Invalid revocation endpoint')
                # Keep request on transport scoped to this block.
                with transport.request('POST', endpoint, data={
                    'token': record['refresh_token'], 'token_type_hint': 'refresh_token',
                    'client_id': record['client_id']}):
                    confirmed = True
            except AuthError:
                pass
            # Process key from ('access_token', 'refresh_token', 'id_token').
            for key in ('access_token', 'refresh_token', 'id_token'):
                # Pop on record.
                record.pop(key, None)
            # Save.
            save()
        return {'state': 'signed_out', 'remote_revocation_confirmed': confirmed,
                'notice': None if confirmed else 'Remote revocation not confirmed; disconnect in ChatGPT Settings'}
