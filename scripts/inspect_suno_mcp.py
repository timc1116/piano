"""Official OAuth and read-only MCP tool discovery for the Windows workspace.

Run interactively. Never uploads project data or calls a generation tool.
"""
import base64
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


RESOURCE = 'https://api.suno.com/mcp'
SCOPES = 'profile:read library:read'
ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def official(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.suno.com') or parsed.username:
        raise ValueError('Expected official Suno HTTPS endpoint')
    return url


def request(url, body=None, *, form=False, headers=None):
    data = None if body is None else (urlencode(body) if form else json.dumps(body)).encode()
    fields = {'User-Agent': 'PianoWorkspace/1.0', 'Accept': 'application/json',
              'Content-Type': 'application/x-www-form-urlencoded' if form else 'application/json'}
    fields.update(headers or {})
    req = Request(official(url), data=data, headers=fields)
    try:
        with build_opener(NoRedirect).open(req, timeout=30) as response:
            if response.headers.get_content_type() == 'text/event-stream':
                for line in response:
                    if line.startswith(b'data:'):
                        result = json.loads(line[5:])
                        if result.get('id') == body.get('id'):
                            return result, response.headers
                raise ValueError('MCP stream ended without a reply')
            raw = response.read()
            return json.loads(raw) if raw else {}, response.headers
    except HTTPError as exc:
        # Response bodies can contain account data. Only report defined OAuth error names.
        try:
            reason = json.loads(exc.read()).get('error')
        except (ValueError, UnicodeError):
            reason = None
        detail = reason if reason in ('invalid_client', 'invalid_scope', 'invalid_redirect_uri',
                                      'invalid_client_metadata', 'access_denied', 'invalid_grant',
                                      'invalid_token', 'insufficient_scope', 'sign in to Suno to use this server') else ''
        if url == RESOURCE:
            import re
            challenge = exc.headers.get('WWW-Authenticate', '')
            detail += ' ' + ' '.join(re.findall(r'(?:error|scope)="[a-zA-Z0-9_: .-]+"', challenge))
        raise RuntimeError(f'{urlsplit(url).path}: HTTP {exc.code} {detail}') from None


def discover(token):
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json, text/event-stream'}
    def rpc(method, ident=None, params=None):
        message = dict(jsonrpc='2.0', method=method)
        if ident is not None:
            message['id'] = ident
        if params is not None:
            message['params'] = params
        reply, response = request(RESOURCE, message, headers=headers)
        if 'error' in reply:
            raise RuntimeError(f'MCP {method} error {reply["error"].get("code")}')
        return reply.get('result', {}), response
    info, response = rpc('initialize', 1, dict(protocolVersion='2025-06-18', capabilities={},
                                                clientInfo=dict(name='Piano Workspace', version='1.0')))
    headers['MCP-Protocol-Version'] = info['protocolVersion']
    if response.get('Mcp-Session-Id'):
        headers['Mcp-Session-Id'] = response['Mcp-Session-Id']
    rpc('notifications/initialized')
    tools = []
    params = {}
    while True:
        page, _ = rpc('tools/list', 2, params)
        tools.extend(page['tools'])
        if not page.get('nextCursor'):
            break
        params = {'cursor': page['nextCursor']}
    return tools


def main():
    metadata, _ = request('https://api.suno.com/.well-known/oauth-protected-resource/mcp')
    issuer = urlsplit(official(metadata['authorization_servers'][0]))
    config, _ = request('https://' + issuer.netloc + '/.well-known/oauth-authorization-server' + issuer.path)
    if config['issuer'] != issuer.geturl() or 'S256' not in config['code_challenge_methods_supported']:
        raise ValueError('Unexpected Suno authorization metadata')
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    result = {}
    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == '/received' and result:
                self.receipt()
                result['receipt'] = True
                return
            params = parse_qs(url.query)
            if url.path != '/callback' or params.get('state') != [state]:
                self.send_error(404)
                return
            result.update(params)
            self.send_response(303)
            self.send_header('Location', '/received')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()

        def receipt(self):
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write('已返回 Piano，可关闭此页。'.encode())
    cache = Path(os.environ['LOCALAPPDATA']) / 'PianoWorkspace' / 'suno-public-client.json'
    saved = json.loads(cache.read_text('utf8')) if cache.exists() else {}
    with HTTPServer(('127.0.0.1', saved.get('port', 0)), Callback) as server:
        port = server.server_port
        redirect = f'http://127.0.0.1:{port}/callback'
        if not saved:
            registered, _ = request(config['registration_endpoint'], dict(
                client_name='Piano 钢琴工作区', redirect_uris=[redirect], response_types=['code'],
                grant_types=['authorization_code'], token_endpoint_auth_method='none', scope=SCOPES))
            saved = dict(client_id=registered['client_id'], port=port)
            cache.parent.mkdir(parents=True, exist_ok=True)
            with cache.open('x', encoding='utf8') as stream:
                json.dump(saved, stream)
        common = dict(client_id=saved['client_id'], redirect_uri=redirect, resource=RESOURCE)
        auth_url = official(config['authorization_endpoint']) + '?' + urlencode(dict(
            **common, response_type='code', scope=SCOPES, state=state, code_challenge=challenge,
            code_challenge_method='S256'))
        if not webbrowser.open(auth_url):
            raise RuntimeError('Could not open the official authorization page')
        print('Official Suno authorization opened. Waiting for account approval.', flush=True)
        deadline = time.monotonic() + 600
        server.timeout = 1
        while not result and time.monotonic() < deadline:
            server.handle_request()
        receipt_deadline = time.monotonic() + 3
        while result and not result.get('receipt') and time.monotonic() < receipt_deadline:
            server.handle_request()
    if not result.get('code'):
        raise RuntimeError('Authorization declined or timed out')
    tokens, _ = request(config['token_endpoint'], dict(**common, grant_type='authorization_code',
                                code=result['code'][0], code_verifier=verifier), form=True)
    print('Token exchange completed. Granted scopes:', tokens.get('scope', '(not specified)'), flush=True)
    tools = discover(tokens['access_token'])
    output = ROOT / 'work/suno-cover-20261121/tool-catalog.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(tools, ensure_ascii=False, indent=2), encoding='utf8')
    print('Read-only discovery completed:', len(tools), 'tool definitions', flush=True)


if __name__ == '__main__':
    main()
