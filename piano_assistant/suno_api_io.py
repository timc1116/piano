"""Single-submit Cover orders bound to verified local recordings."""
import base64
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from uuid import uuid4

import requests


ORIGIN = 'https://www.suno-api.io'


@dataclass(frozen=True)
class CoverOrder:
    name: str
    folder: Path
    base: Path
    preview: Path
    preview_digest: str
    upload: Path
    upload_digest: str
    title: str
    prompt: str
    style: str
    operation: dict = None

    @property
    def result(self):
        return self.folder / (self.name + '-Cover.piano')


def project_order(model):
    """Look up optional legacy orders by the digest of the open recording."""
    path = Path(os.environ.get('PIANO_COVER_PROFILES',
                Path(__file__).resolve().parents[1] / '.piano-local' / 'cover-orders.json'))
    try:
        rows = json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return None
    digest = model.binding.get('recording_sha256') if model is not None else None
    for index, row in enumerate(rows):
        if not (model is None and index == 0) and (not digest or row['upload_digest'] != digest):
            continue
        settings = dict(row)
        active = settings.pop('active_order', False)
        for name in ('base', 'folder', 'preview', 'upload'):
            settings[name] = path.parent / settings[name]
        folder = settings['folder']
        marker = folder / 'active-order.txt'
        if active and marker.is_file():
            name = marker.read_text('utf8').strip()
            if not re.fullmatch(r'order-[0-9]+', name) or not (folder / name).is_dir():
                raise ValueError('本地订单目录无效。')
            settings['folder'] = folder / name
        return CoverOrder(**settings)
    return None


def legacy_order():
    spec = project_order(None)
    if spec is None:
        raise ValueError('未配置本地订单，请打开工程。')
    return spec


def test_audio():
    spec = legacy_order()
    if sha256(spec.preview.read_bytes()).hexdigest() != spec.preview_digest:
        raise ValueError('录音与已核对的预览不一致。')
    return spec.preview


def key_path():
    return Path(os.environ['LOCALAPPDATA']) / 'PianoWorkspace/suno-api-io-test/test-key.txt'


def test_key():
    path = key_path()
    try:
        key = path.read_text(encoding='utf-8-sig').strip()
    except FileNotFoundError:
        key = ''
    if not key:
        raise ValueError('等待在本机 test-key.txt 保存测试 Key，尚未查询余额。')
    lines = key.splitlines()
    if len(lines) == 2 and lines[0].startswith('名称=') and lines[1].startswith('密钥='):
        key = lines[1][len('密钥='):].strip()
    elif len(lines) == 2 and re.match(r'^sk[-_]', lines[1].strip(), re.I):
        # A plain two-line file uses the first line as a local display name.
        key = lines[1].strip()
    if not key or key.startswith(('名称=', '密钥=')) or not key.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError('请填写单行 Key，或分两行填写「名称=…」和「密钥=…」。')
    return key


def account_balance():
    key = test_key()
    try:
        with requests.Session() as client:
            client.trust_env = False
            response = client.get(ORIGIN + '/api/user/balance',
                                  headers={'Authorization': 'Bearer ' + key},
                                  allow_redirects=False, timeout=(10, 25))
            if response.status_code != 200:
                raise ValueError(f'余额查询返回 HTTP {response.status_code}。')
            payload = response.json()
    except requests.RequestException:
        raise ValueError('余额查询连接失败或响应格式异常。') from None
    try:
        balance = payload['data']['balance']
        if payload.get('success') is not True or balance['amount_unit'] != 'yuan':
            raise ValueError
        amounts = [Decimal(str(balance[name])) for name in ('effective_amount', 'today_consumed_amount')]
        if not all(number.is_finite() for number in amounts):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation):
        raise ValueError('服务未返回可核实的人民币余额。') from None
    return tuple(amounts)


def save_record(path, data, *, exclusive=False):
    """Publish complete records; an exclusive marker never replaces another attempt."""
    staged = None
    try:
        with NamedTemporaryFile('w', encoding='utf8', dir=path.parent, delete=False) as f:
            staged = Path(f.name)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if exclusive:
            os.link(staged, path)
        else:
            os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def api(client, endpoint, body=None, query=None):
    try:
        response = client.request('GET' if body is None else 'POST', ORIGIN + endpoint,
                                  json=body, params=query, timeout=(20, 320),
                                  allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f'{endpoint} 返回 HTTP {response.status_code}')
        return response.json()
    except requests.RequestException as exc:
        raise ValueError(f'{endpoint} 网络或响应异常（{type(exc).__name__}）') from None


def _valid_ids(ids):
    return (isinstance(ids, list) and bool(ids) and
            all(isinstance(i, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', i) for i in ids)
            and len(set(ids)) == len(ids))


def _read_receipt(order_spec=None):
    spec = order_spec or legacy_order()
    try:
        order = json.loads((spec.folder/'order.json').read_text('utf8'))
        r = json.loads((spec.folder/'receipt.json').read_text('utf8'))
    except (OSError, ValueError):
        return {}
    # Old receipts were bare lists and could have been synthesized by title search.
    if (isinstance(order, dict) and isinstance(r, dict) and order.get('local_attempt_id')
            and order.get('upload_sha256') == spec.upload_digest
            and r.get('local_attempt_id') == order['local_attempt_id']
            and r.get('source') == '/api/music/upload-cover'
            and (spec.operation is None or order.get('operation') == spec.operation == r.get('operation'))):
        return r
    return {}


def order_state(order_spec=None):
    spec = order_spec or legacy_order()
    if not (spec.folder/'order.json').exists():
        return 'new'
    r = _read_receipt(spec)
    if r.get('state') == 'accepted' and _valid_ids(r.get('song_ids')):
        return 'accepted'
    return 'rejected' if r.get('state') == 'rejected' else 'unknown'


def support_reference(spec):
    """A reference for support only; never use it to adopt or resend an order."""
    receipt = _read_receipt(spec)
    headers = receipt.get('trace_headers')
    headers = headers if isinstance(headers, dict) else {}
    for value in (receipt.get('provider_request_id'), headers.get('X-Request-ID'),
                  headers.get('X-Trace-ID'), headers.get('CF-Ray')):
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', value):
            return value
    return ''


def submit_once(client, order_spec=None):
    spec = order_spec or legacy_order()
    marker = spec.folder/'order.json'
    if marker.exists():
        raise FileExistsError('这段录音已有订单，不会重发。')
    if sha256(spec.preview.read_bytes()).hexdigest() != spec.preview_digest:
        raise ValueError('已选录音的预览校验失败。')
    audio = spec.upload.read_bytes()
    if sha256(audio).hexdigest() != spec.upload_digest:
        raise ValueError('上传副本与已核对的录音不一致。')
    if order_spec is not None:
        catalog = api(client, '/api/pricing/catalog')
        try:
            price = Decimal(str(catalog['data']['catalog']['meta']['generation_price']))
        except (KeyError, TypeError, InvalidOperation):
            raise ValueError('无法核对标准 Cover 的实时价格。') from None
        if not price.is_finite() or not Decimal('0') < price <= Decimal('0.60'):
            raise ValueError('实时标准 Cover 价格不在批准范围内。')
    available, consumed = account_balance()
    if available < Decimal('0.60'):
        raise ValueError('测试账户余额不足 ¥0.60。')
    body = dict(model='suno-v6', title=spec.title, file_name=spec.upload.name,
                file_base64=base64.b64encode(audio).decode('ascii'), prompt=spec.prompt,
                style=spec.style, instrumental=True, max_mode=False,
                waitAudio=False)
    # The exclusive marker must survive even a lost response or a second Windows instance.
    local_id = uuid4().hex
    save_record(marker, dict(
        title=spec.title, local_attempt_id=local_id, sha256=spec.preview_digest, available=str(available),
        upload_sha256=spec.upload_digest, upload_bytes=len(audio),
        options={k:v for k,v in body.items() if k != 'file_base64'},
        today_consumed=str(consumed), submitted_at=time.time(),
        **({'operation': spec.operation} if spec.operation else {})), exclusive=True)
    endpoint = '/api/music/upload-cover'
    record = dict(local_attempt_id=local_id, source=endpoint, state='unknown',
                  phase='awaiting_headers', http_status=None, request_write_complete=None,
                  response_bytes_read=0)
    if spec.operation:
        record['operation'] = spec.operation
    started = time.monotonic()
    receipt_path = spec.folder/'receipt.json'
    finalized = False

    def persist():
        record['elapsed_seconds'] = round(time.monotonic() - started, 3)
        save_record(receipt_path, record)

    try:
        with client.post(ORIGIN + endpoint, json=body, stream=True, timeout=(20, 320),
                         allow_redirects=False) as response:
            record.update(http_status=response.status_code, phase='reading_response')
            for name in ('X-Request-ID', 'X-Trace-ID', 'CF-Ray'):
                value = response.headers.get(name, '')
                if re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', value):
                    record.setdefault('trace_headers', {})[name] = value
            try:
                persist()  # Preserve the support reference if the worker exits while reading.
            except OSError:
                # A busy file must not prevent reading and saving a usable final receipt.
                pass
            received = bytearray()
            for chunk in response.iter_content(8192):
                if spec.operation and len(received)+len(chunk)>512*1024:
                    raise ValueError('受理未知：回执超过安全大小。')
                received.extend(chunk)
                record['response_bytes_read'] = len(received)
            record['phase'] = 'parsing_json'
            reply = json.loads(received)
            record['phase'] = 'checking_receipt'
            if not isinstance(reply, dict):
                raise ValueError('受理未知：响应格式无法识别。')
            data = reply.get('data')
            record['response_fields'] = [k for k in reply if re.fullmatch('[A-Za-z_]{1,32}', k)]
            if isinstance(data, dict):
                record['data_fields'] = [k for k in data if re.fullmatch('[A-Za-z_]{1,32}', k)]
            for container in (reply, data):
                trace = container.get('request_id') if isinstance(container, dict) else None
                if isinstance(trace, str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', trace):
                    record['provider_request_id'] = trace
            code = reply.get('code')
            if isinstance(code, int):
                record['provider_code'] = code
            rejected_codes = (400, 401, 402, 403, 413, 415, 422)
            if (response.status_code in (200, *rejected_codes) and code in rejected_codes
                    and (response.status_code == 200 or response.status_code == code)):
                record.update(state='rejected', provider_code=code)
                persist()
                finalized = True
                raise ValueError(f'服务商明确拒绝请求（{code}）。')
            clips = data.get('clips') if isinstance(data, dict) else None
            ids = [c.get('song_id') if isinstance(c, dict) else None for c in clips] if isinstance(clips, list) else None
            success = code == 200 or (code is None and reply.get('success') is True)
            if response.status_code != 200 or not success or not _valid_ids(ids) or (spec.operation and len(ids)>2):
                raise ValueError('受理未知：缺少可核实的服务商歌曲编号。')
            record.update(state='accepted', song_ids=ids)
            persist()  # Collection/restart can now use the exact song IDs without a new upload.
            finalized = True
            return ids
    except (requests.RequestException, json.JSONDecodeError, UnicodeDecodeError) as exc:
        record['exception_type'] = type(exc).__name__
        raise ValueError('受理未知：未取得完整可验证的回执。') from None
    finally:
        if not finalized:
            persist()


def collect(client, ids, spec):
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        rows = api(client, '/api/music/query', dict(model='suno-v6', song_ids=','.join(ids)))
        if not isinstance(rows, list):
            raise ValueError('歌曲状态响应格式异常。')
        songs = {r['song_id']: r for r in rows if r.get('song_id') in ids}
        states = {i: songs.get(i, {}).get('status', 'pending') for i in ids}
        save_record(spec.folder/'status.json', states)
        if all(s in ('complete', 'completed', 'failed', 'error', 'cancelled') for s in states.values()):
            break
        time.sleep(10)
    else:
        raise ValueError('本次任务仍在处理，可继续查询。')
    files = []
    with requests.Session() as media:
        media.trust_env = False
        for index, ident in enumerate(ids, 1):
            if states[ident] not in ('complete', 'completed'):
                continue
            from .project_cover import CandidateUnavailable, download, save_candidate_response

            url = songs[ident].get('audio_url')
            path = spec.folder / f'candidate-{index}.mp3'
            try:
                download(media, url, path)
            except (CandidateUnavailable, requests.RequestException):
                # API origin is fixed; never forward authentication to a redirect.
                try:
                    with client.post(ORIGIN + '/api/music/download-file',
                                     json={'song_id': ident, 'kind': 'song'},
                                    stream=True, timeout=(15, 120), allow_redirects=False) as response:
                        save_candidate_response(response, path, require_audio_type=True)
                except (CandidateUnavailable, requests.RequestException):
                    raise ValueError('扩写已完成，但音频暂未取回。请用原订单重查，不用重新提交。') from None
            files.append(path)
    if not files:
        raise ValueError('服务未生成可用候选。')
    return files


def run_cover(*, approve_new=False, order_spec=None):
    from . import arrangement_audio
    from .phrase_trial import publish
    from .workspace_model import WorkspaceModel
    spec = order_spec or legacy_order()
    state = order_state(spec)
    if state == 'rejected':
        raise ValueError('本次请求已被服务商明确拒绝。')
    if state == 'unknown' or (state == 'new' and not approve_new):
        raise ValueError('受理未知：缺少本次提交的服务商关联键。')
    if state == 'accepted' and spec.result.exists():
        if spec.operation:
            from .project_cover import prove_result
            return prove_result(spec,_read_receipt(spec)['song_ids'])
        return spec.result
    if state == 'new':
        from .project_cover import verified_duration
        verified_duration(spec.upload)
    model = WorkspaceModel(spec.base)
    try:
        if model.binding['recording_sha256'] != spec.upload_digest:
            raise ValueError('测试工程与本次录音不匹配。')
        with requests.Session() as client:
            client.trust_env = False
            client.headers['Authorization'] = 'Bearer ' + test_key()
            try:
                ids = _read_receipt(spec)['song_ids'] if state == 'accepted' else submit_once(client, spec)
                files = collect(client, ids, spec)
            finally:
                if (spec.folder/'order.json').exists():
                    try:
                        available, consumed = account_balance()
                    except ValueError:
                        pass
                    else:
                        save_record(spec.folder/'balance-after.json', dict(available=str(available),
                                    today_consumed=str(consumed), checked_at=time.time()))
        # Each staged filename is numbered by its receipt position, not response order.
        candidates = [(ids[int(audio.stem.rsplit('-', 1)[-1])-1], audio) for audio in files]

        def add_candidates(path):
            arrangement_audio.add_cover_batch(path, candidates, model.piece['duration_seconds'])
            if spec.operation:
                from .project_cover import prove_result
                prove_result(spec, ids, expected_ids={song for song, _ in candidates}, candidate_path=path)

        return publish(model.base, spec.result, add_candidates)
    finally:
        model.close()
