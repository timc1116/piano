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


# Keep cover order fields together as one record.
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
    # Use path to compute path.
    path = Path(os.environ.get('PIANO_COVER_PROFILES',
                Path(__file__).resolve().parents[1] / '.piano-local' / 'cover-orders.json'))
    try:
        # Use loads on json to compute rows.
        rows = json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return None
    # Choose digest based on model is not None.
    digest = model.binding.get('recording_sha256') if model is not None else None
    # Process index, row from enumerate(rows).
    for index, row in enumerate(rows):
        if not (model is None and index == 0) and (not digest or row['upload_digest'] != digest):
            continue
        # Snapshot settings as a dict.
        settings = dict(row)
        # Use pop on settings to compute active.
        active = settings.pop('active_order', False)
        # Process name from ('base', 'folder', 'preview', 'upload').
        for name in ('base', 'folder', 'preview', 'upload'):
            # Divide to calculate settings[name].
            settings[name] = path.parent / settings[name]
        folder = settings['folder']
        # Divide to calculate marker.
        marker = folder / 'active-order.txt'
        # Handle the case where active and marker.is_file().
        if active and marker.is_file():
            # Use strip to compute name.
            name = marker.read_text('utf8').strip()
            if not re.fullmatch(r'order-[0-9]+', name) or not (folder / name).is_dir():
                raise ValueError('本地订单目录无效。')
            # Divide to calculate settings['folder'].
            settings['folder'] = folder / name
        return CoverOrder(**settings)
    return None


def legacy_order():
    # Use project order to compute spec.
    spec = project_order(None)
    # Handle a missing spec.
    if spec is None:
        raise ValueError('未配置本地订单，请打开工程。')
    return spec


# Test audio.
def test_audio():
    # Use legacy order to compute spec.
    spec = legacy_order()
    if sha256(spec.preview.read_bytes()).hexdigest() != spec.preview_digest:
        raise ValueError('录音与已核对的预览不一致。')
    return spec.preview


def key_path():
    return Path(os.environ['LOCALAPPDATA']) / 'PianoWorkspace/suno-api-io-test/test-key.txt'


# Test key.
def test_key():
    # Use key path to compute path.
    path = key_path()
    try:
        # Use strip to compute key.
        key = path.read_text(encoding='utf-8-sig').strip()
    except FileNotFoundError:
        key = ''
    # Reject this input when no key.
    if not key:
        raise ValueError('等待在本机 test-key.txt 保存测试 Key，尚未查询余额。')
    # Use splitlines on key to compute lines.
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
    # Use test key to compute key.
    key = test_key()
    try:
        # Keep session on requests scoped to this block.
        with requests.Session() as client:
            client.trust_env = False
            # Look up ORIGIN + '/api/user/balance' on client for response.
            response = client.get(ORIGIN + '/api/user/balance',
                                  headers={'Authorization': 'Bearer ' + key},
                                  allow_redirects=False, timeout=(10, 25))
            # Reject this input when response.status_code != 200.
            if response.status_code != 200:
                raise ValueError(f'余额查询返回 HTTP {response.status_code}。')
            # Use json on response to compute payload.
            payload = response.json()
    except requests.RequestException:
        raise ValueError('余额查询连接失败或响应格式异常。') from None
    try:
        balance = payload['data']['balance']
        if payload.get('success') is not True or balance['amount_unit'] != 'yuan':
            raise ValueError
        # Collect the selected entries as amounts.
        amounts = [Decimal(str(balance[name])) for name in ('effective_amount', 'today_consumed_amount')]
        # Reject this input when not all((number.is_finite() for number in amounts)).
        if not all(number.is_finite() for number in amounts):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation):
        raise ValueError('服务未返回可核实的人民币余额。') from None
    return tuple(amounts)


# Save record.
def save_record(path, data, *, exclusive=False):
    """Publish complete records; an exclusive marker never replaces another attempt."""
    staged = None
    try:
        # Keep named temporary file scoped to this block.
        with NamedTemporaryFile('w', encoding='utf8', dir=path.parent, delete=False) as f:
            # Use path to compute staged.
            staged = Path(f.name)
            # Dump on json.
            json.dump(data, f, ensure_ascii=False, indent=2)
            # Flush on f.
            f.flush()
            # Fsync on os.
            os.fsync(f.fileno())
        # Handle the case where exclusive.
        if exclusive:
            # Link on os.
            os.link(staged, path)
        else:
            # Replace on os.
            os.replace(staged, path)
    finally:
        # Use the available staged.
        if staged is not None:
            # Unlink on staged.
            staged.unlink(missing_ok=True)


def api(client, endpoint, body=None, query=None):
    try:
        # Use request on client to compute response.
        response = client.request('GET' if body is None else 'POST', ORIGIN + endpoint,
                                  json=body, params=query, timeout=(20, 320),
                                  allow_redirects=False)
        # Reject this input when response.status_code != 200.
        if response.status_code != 200:
            raise ValueError(f'{endpoint} 返回 HTTP {response.status_code}')
        return response.json()
    except requests.RequestException as exc:
        raise ValueError(f'{endpoint} 网络或响应异常（{type(exc).__name__}）') from None


def _valid_ids(ids):
    return (isinstance(ids, list) and bool(ids) and
            all(isinstance(i, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', i) for i in ids)
            and len(set(ids)) == len(ids))


# Read receipt.
def _read_receipt(order_spec=None):
    # Evaluate the condition for spec.
    spec = order_spec or legacy_order()
    try:
        # Use loads on json to compute order.
        order = json.loads((spec.folder/'order.json').read_text('utf8'))
        # Use loads on json to compute r.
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
    # Exit early when not (spec.folder / 'order.json').exists().
    if not (spec.folder/'order.json').exists():
        return 'new'
    # Use read receipt to compute r.
    r = _read_receipt(spec)
    # Exit early when r.get('state') == 'accepted' and _valid_ids(r.get('song_ids')).
    if r.get('state') == 'accepted' and _valid_ids(r.get('song_ids')):
        return 'accepted'
    return 'rejected' if r.get('state') == 'rejected' else 'unknown'


def support_reference(spec):
    """A reference for support only; never use it to adopt or resend an order."""
    # Use read receipt to compute receipt.
    receipt = _read_receipt(spec)
    # Look up 'trace_headers' on receipt for headers.
    headers = receipt.get('trace_headers')
    # Choose headers based on isinstance(headers, dict).
    headers = headers if isinstance(headers, dict) else {}
    # Process each value.
    for value in (receipt.get('provider_request_id'), headers.get('X-Request-ID'),
                  headers.get('X-Trace-ID'), headers.get('CF-Ray')):
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', value):
            return value
    return ''


# Submit once.
def submit_once(client, order_spec=None):
    spec = order_spec or legacy_order()
    # Divide to calculate marker.
    marker = spec.folder/'order.json'
    # Reject this input when marker.exists().
    if marker.exists():
        raise FileExistsError('这段录音已有订单，不会重发。')
    if sha256(spec.preview.read_bytes()).hexdigest() != spec.preview_digest:
        raise ValueError('已选录音的预览校验失败。')
    # Use read bytes on upload to compute audio.
    audio = spec.upload.read_bytes()
    # Reject this input when sha256(audio).hexdigest() != spec.upload_digest.
    if sha256(audio).hexdigest() != spec.upload_digest:
        raise ValueError('上传副本与已核对的录音不一致。')
    # Use the available order spec.
    if order_spec is not None:
        # Use api to compute catalog.
        catalog = api(client, '/api/pricing/catalog')
        try:
            # Use decimal to compute price.
            price = Decimal(str(catalog['data']['catalog']['meta']['generation_price']))
        except (KeyError, TypeError, InvalidOperation):
            raise ValueError('无法核对标准 Cover 的实时价格。') from None
        if not price.is_finite() or not Decimal('0') < price <= Decimal('0.60'):
            raise ValueError('实时标准 Cover 价格不在批准范围内。')
    # Use account balance to compute available, consumed.
    available, consumed = account_balance()
    # Reject this input when available < Decimal('0.60').
    if available < Decimal('0.60'):
        raise ValueError('测试账户余额不足 ¥0.60。')
    # Snapshot body as a dict.
    body = dict(model='suno-v6', title=spec.title, file_name=spec.upload.name,
                file_base64=base64.b64encode(audio).decode('ascii'), prompt=spec.prompt,
                style=spec.style, instrumental=True, max_mode=False,
                waitAudio=False)
    # The exclusive marker must survive even a lost response or a second Windows instance.
    local_id = uuid4().hex
    # Save record.
    save_record(marker, dict(
        title=spec.title, local_attempt_id=local_id, sha256=spec.preview_digest, available=str(available),
        upload_sha256=spec.upload_digest, upload_bytes=len(audio),
        options={k:v for k,v in body.items() if k != 'file_base64'},
        today_consumed=str(consumed), submitted_at=time.time(),
        **({'operation': spec.operation} if spec.operation else {})), exclusive=True)
    endpoint = '/api/music/upload-cover'
    # Snapshot record as a dict.
    record = dict(local_attempt_id=local_id, source=endpoint, state='unknown',
                  phase='awaiting_headers', http_status=None, request_write_complete=None,
                  response_bytes_read=0)
    # Handle the case where spec.operation.
    if spec.operation:
        record['operation'] = spec.operation
    # Use monotonic on time to compute started.
    started = time.monotonic()
    # Divide to calculate receipt path.
    receipt_path = spec.folder/'receipt.json'
    finalized = False

    def persist():
        # Round the computed record['elapsed_seconds'].
        record['elapsed_seconds'] = round(time.monotonic() - started, 3)
        # Save record.
        save_record(receipt_path, record)

    try:
        # Keep post on client scoped to this block.
        with client.post(ORIGIN + endpoint, json=body, stream=True, timeout=(20, 320),
                         allow_redirects=False) as response:
            # Merge these entries into record.
            record.update(http_status=response.status_code, phase='reading_response')
            # Process name from ('X-Request-ID', 'X-Trace-ID', 'CF-Ray').
            for name in ('X-Request-ID', 'X-Trace-ID', 'CF-Ray'):
                # Look up name on headers for value.
                value = response.headers.get(name, '')
                # Handle the case where re.fullmatch('[A-Za-z0-9._:-]{1,128}', value).
                if re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', value):
                    record.setdefault('trace_headers', {})[name] = value
            try:
                persist()  # Preserve the support reference if the worker exits while reading.
            except OSError:
                # A busy file must not prevent reading and saving a usable final receipt.
                pass
            # Use bytearray to compute received.
            received = bytearray()
            # Process chunk from response.iter_content(8192).
            for chunk in response.iter_content(8192):
                # Reject this input when spec.operation and len(received) + len(chunk) > 512 * 1024.
                if spec.operation and len(received)+len(chunk)>512*1024:
                    raise ValueError('受理未知：回执超过安全大小。')
                # Merge these entries into received.
                received.extend(chunk)
                # Count items for record['response_bytes_read'].
                record['response_bytes_read'] = len(received)
            record['phase'] = 'parsing_json'
            # Use loads on json to compute reply.
            reply = json.loads(received)
            record['phase'] = 'checking_receipt'
            # Reject this input when not isinstance(reply, dict).
            if not isinstance(reply, dict):
                raise ValueError('受理未知：响应格式无法识别。')
            # Look up 'data' on reply for data.
            data = reply.get('data')
            # Collect the selected entries as record['response_fields'].
            record['response_fields'] = [k for k in reply if re.fullmatch('[A-Za-z_]{1,32}', k)]
            # Handle the case where isinstance(data, dict).
            if isinstance(data, dict):
                # Collect the selected entries as record['data_fields'].
                record['data_fields'] = [k for k in data if re.fullmatch('[A-Za-z_]{1,32}', k)]
            # Process container from (reply, data).
            for container in (reply, data):
                # Choose trace based on isinstance(container, dict).
                trace = container.get('request_id') if isinstance(container, dict) else None
                if isinstance(trace, str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', trace):
                    record['provider_request_id'] = trace
            # Look up 'code' on reply for code.
            code = reply.get('code')
            # Handle the case where isinstance(code, int).
            if isinstance(code, int):
                record['provider_code'] = code
            rejected_codes = (400, 401, 402, 403, 413, 415, 422)
            if (response.status_code in (200, *rejected_codes) and code in rejected_codes
                    and (response.status_code == 200 or response.status_code == code)):
                # Merge these entries into record.
                record.update(state='rejected', provider_code=code)
                # Persist.
                persist()
                finalized = True
                raise ValueError(f'服务商明确拒绝请求（{code}）。')
            # Choose clips based on isinstance(data, dict).
            clips = data.get('clips') if isinstance(data, dict) else None
            # Choose ids based on isinstance(clips, list).
            ids = [c.get('song_id') if isinstance(c, dict) else None for c in clips] if isinstance(clips, list) else None
            success = code == 200 or (code is None and reply.get('success') is True)
            if response.status_code != 200 or not success or not _valid_ids(ids) or (spec.operation and len(ids)>2):
                raise ValueError('受理未知：缺少可核实的服务商歌曲编号。')
            # Merge these entries into record.
            record.update(state='accepted', song_ids=ids)
            persist()  # Collection/restart can now use the exact song IDs without a new upload.
            finalized = True
            return ids
    except (requests.RequestException, json.JSONDecodeError, UnicodeDecodeError) as exc:
        record['exception_type'] = type(exc).__name__
        raise ValueError('受理未知：未取得完整可验证的回执。') from None
    finally:
        # Handle the case where no finalized.
        if not finalized:
            # Persist.
            persist()


# Collect.
def collect(client, ids, spec):
    # Combine the values for deadline.
    deadline = time.monotonic() + 1200
    # Keep processing while time.monotonic() < deadline.
    while time.monotonic() < deadline:
        # Use api to compute rows.
        rows = api(client, '/api/music/query', dict(model='suno-v6', song_ids=','.join(ids)))
        # Reject this input when not isinstance(rows, list).
        if not isinstance(rows, list):
            raise ValueError('歌曲状态响应格式异常。')
        # Index the selected entries as songs.
        songs = {r['song_id']: r for r in rows if r.get('song_id') in ids}
        # Index the selected entries as states.
        states = {i: songs.get(i, {}).get('status', 'pending') for i in ids}
        # Save record.
        save_record(spec.folder/'status.json', states)
        if all(s in ('complete', 'completed', 'failed', 'error', 'cancelled') for s in states.values()):
            break
        # Sleep on time.
        time.sleep(10)
    else:
        raise ValueError('本次任务仍在处理，可继续查询。')
    files = []
    # Keep session on requests scoped to this block.
    with requests.Session() as media:
        media.trust_env = False
        # Process index, ident from enumerate(ids, 1).
        for index, ident in enumerate(ids, 1):
            # Skip this entry when states[ident] not in ('complete', 'completed').
            if states[ident] not in ('complete', 'completed'):
                continue
            from .project_cover import CandidateUnavailable, download, save_candidate_response

            # Look up 'audio_url' on songs[ident] for url.
            url = songs[ident].get('audio_url')
            # Divide to calculate path.
            path = spec.folder / f'candidate-{index}.mp3'
            try:
                # Download.
                download(media, url, path)
            except (CandidateUnavailable, requests.RequestException):
                # API origin is fixed; never forward authentication to a redirect.
                try:
                    # Keep post on client scoped to this block.
                    with client.post(ORIGIN + '/api/music/download-file',
                                     json={'song_id': ident, 'kind': 'song'},
                                    stream=True, timeout=(15, 120), allow_redirects=False) as response:
                        # Save candidate response.
                        save_candidate_response(response, path, require_audio_type=True)
                except (CandidateUnavailable, requests.RequestException):
                    raise ValueError('扩写已完成，但音频暂未取回。请用原订单重查，不用重新提交。') from None
            # Collect path in files.
            files.append(path)
    # Reject this input when no files.
    if not files:
        raise ValueError('服务未生成可用候选。')
    return files


# Run cover.
def run_cover(*, approve_new=False, order_spec=None):
    from . import arrangement_audio
    from .phrase_trial import publish
    from .workspace_model import WorkspaceModel
    spec = order_spec or legacy_order()
    # Use order state to compute state.
    state = order_state(spec)
    # Reject this input when state == 'rejected'.
    if state == 'rejected':
        raise ValueError('本次请求已被服务商明确拒绝。')
    # Reject this input when state == 'unknown' or (state == 'new' and (not approve_new)).
    if state == 'unknown' or (state == 'new' and not approve_new):
        raise ValueError('受理未知：缺少本次提交的服务商关联键。')
    # Handle the case where state == 'accepted' and spec.result.exists().
    if state == 'accepted' and spec.result.exists():
        # Handle the case where spec.operation.
        if spec.operation:
            from .project_cover import prove_result
            return prove_result(spec,_read_receipt(spec)['song_ids'])
        return spec.result
    # Handle the case where state == 'new'.
    if state == 'new':
        from .project_cover import verified_duration
        # Verified duration.
        verified_duration(spec.upload)
    # Use workspace model to compute model.
    model = WorkspaceModel(spec.base)
    try:
        # Reject this input when model.binding['recording_sha256'] != spec.upload_digest.
        if model.binding['recording_sha256'] != spec.upload_digest:
            raise ValueError('测试工程与本次录音不匹配。')
        # Keep session on requests scoped to this block.
        with requests.Session() as client:
            client.trust_env = False
            # Combine the values for client.headers['Authorization'].
            client.headers['Authorization'] = 'Bearer ' + test_key()
            try:
                # Choose ids based on state == 'accepted'.
                ids = _read_receipt(spec)['song_ids'] if state == 'accepted' else submit_once(client, spec)
                # Use collect to compute files.
                files = collect(client, ids, spec)
            finally:
                # Handle the case where (spec.folder / 'order.json').exists().
                if (spec.folder/'order.json').exists():
                    try:
                        # Use account balance to compute available, consumed.
                        available, consumed = account_balance()
                    except ValueError:
                        pass
                    else:
                        # Save record.
                        save_record(spec.folder/'balance-after.json', dict(available=str(available),
                                    today_consumed=str(consumed), checked_at=time.time()))
        # Each staged filename is numbered by its receipt position, not response order.
        candidates = [(ids[int(audio.stem.rsplit('-', 1)[-1])-1], audio) for audio in files]

        def add_candidates(path):
            # Add cover batch on arrangement audio.
            arrangement_audio.add_cover_batch(path, candidates, model.piece['duration_seconds'])
            # Handle the case where spec.operation.
            if spec.operation:
                from .project_cover import prove_result
                # Prove result.
                prove_result(spec, ids, expected_ids={song for song, _ in candidates}, candidate_path=path)

        return publish(model.base, spec.result, add_candidates)
    finally:
        # Close on model.
        model.close()
