"""Project-scoped, immutable upload-cover operation. No method here calls Suno by default."""
from dataclasses import replace
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import urlsplit
from uuid import uuid4

from . import suno_api_io
from .windows_data import data_path

MAX_UPLOAD = 20 * 1024 * 1024
MAX_DOWNLOAD = 32 * 1024 * 1024
FORMATS = {'.wav', '.m4a', '.mp3'}
CDN_HOSTS = {'www.suno-api.io', 'cdn.suno.ai', 'cdn1.suno.ai', 'cdn2.suno.ai',
             'cdn.suno.com', 'cdn1.suno.com', 'cdn2.suno.com',
             'cdn.suno-api.io', 'media.suno-api.io',
             'suno-api-hk-1437223057.cos.ap-hongkong.myqcloud.com'}
DIGEST = re.compile(r'[0-9a-f]{64}')


MIN_INPUT_SECONDS = 20.0


def require_duration(duration):
    if not math.isfinite(duration) or duration < MIN_INPUT_SECONDS:
        raise ValueError('扩写需要至少 20 秒的输入录音。')
    return duration


def verified_duration(path):
    import soundfile as sf
    media = Path(path)
    try:
        if media.suffix.lower() == '.wav':
            return require_duration(sf.info(str(media)).duration)
        from .playback import decode_recording
        with tempfile.TemporaryDirectory(prefix='piano-cover-duration-') as folder:
            wave = Path(folder)/'input.wav'
            decode_recording(media, wave)
            return require_duration(sf.info(str(wave)).duration)
    except ValueError:
        raise
    except (RuntimeError, OSError) as exc:
        raise ValueError('无法验证输入录音时长。') from exc


def file_hash(path):
    h = sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(256 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def locate(model):
    """Dedup by whole-source bytes, even across project copies and renames."""
    recording = model.binding.get('recording_sha256', '')
    piece = model.piece.get('piece_id', '')
    if not isinstance(recording, str) or not DIGEST.fullmatch(recording) or not isinstance(piece, str) or not piece:
        raise ValueError('无法核对当前项目的原录音。')
    return data_path('work/cover-orders-v1') / recording, recording, piece


def current(model):
    try:
        folder, digest, piece_id = locate(model)
    except ValueError:
        return 'unsupported', None
    file = Path(model.recording)
    if file.suffix.lower() not in FORMATS or not file.is_file():
        return 'unsupported', None
    if (folder/'order.json').exists():
        try:
            order = json.loads((folder/'order.json').read_text('utf8'))
            op = order['operation']
            if not isinstance(op, dict) or op.get('schema') != 'project-cover-v1' or op.get('source_sha256') != digest:
                return 'unknown', None
            if op.get('piece_id') != piece_id:
                return 'other-project', None
            token = op['snapshot_file']
            if not isinstance(token,str) or not re.fullmatch(r'base-[0-9a-f]{32}\.piano',token):
                return 'unknown', None
            fmt = op['format']
            if fmt not in FORMATS or not DIGEST.fullmatch(op.get('snapshot_sha256','')):
                return 'unknown', None
            title = op['title']
            spec = suno_api_io.CoverOrder('Cover', folder, folder/token, folder/('source'+fmt),
                digest, folder/('source'+fmt), digest, title, '', 'instrumental', op)
            return suno_api_io.order_state(spec), spec
        except (OSError, ValueError, KeyError, TypeError):
            return 'unknown', None
    try:
        if not 0 < file.stat().st_size <= MAX_UPLOAD:
            return 'oversize', None
    except OSError:
        return 'unsupported', None
    return 'new', None


def capture(model, title, prompt, audio_duration):
    state, spec = current(model)
    if state != 'new':
        raise ValueError('这段录音已有订单或不满足扩写条件。')
    if not math.isfinite(audio_duration) or audio_duration <= 0:
        raise ValueError('请等原录音准备好。')
    left=float(model.binding['start_seconds'])
    right=float(model.binding['end_seconds'])
    if not math.isfinite(left) or not math.isfinite(right) or abs(left) > .025 or abs(right-audio_duration) > .050:
        raise ValueError('当前工程只使用原录音的一段；请先用要发送的完整音频新建项目。')
    require_duration(audio_duration)
    prompt=prompt.strip()
    if not 1 <= len(prompt) <= 1000:
        raise ValueError('请填写扩写要求（1–1000 字）。')
    folder,digest,piece=locate(model)
    audio=Path(model.recording)
    base=Path(model.base)
    actual=verified_duration(audio)
    if abs(actual-audio_duration)>.050:
        raise ValueError('确认的时长与输入录音不符。')
    if file_hash(audio)!=digest:
        raise ValueError('原录音校验失败。')
    label=title.strip()[:100] or 'Piano'
    return dict(folder=folder, audio=audio, base=base, digest=digest, piece=piece,
                version=model.piece['version_id'], snapshot=file_hash(base), prompt=prompt,
                title=label, size=audio.stat().st_size,duration=actual)


def execute(snapshot, *, run=None):
    """Only invoke after a concrete one-time approval; old order marker wins."""
    run = suno_api_io.run_cover if run is None else run
    folder=snapshot['folder']
    audio=snapshot['audio']
    base=snapshot['base']
    if (folder/'order.json').exists():
        raise ValueError('这段录音已有订单，不会重发。')
    if audio.stat().st_size != snapshot['size'] or not 0 < snapshot['size'] <= MAX_UPLOAD or file_hash(audio)!=snapshot['digest'] or file_hash(base)!=snapshot['snapshot']:
        raise ValueError('确认后项目或音频变了，请重新核对。')
    actual=verified_duration(audio)
    if actual!=snapshot["duration"]:
        raise ValueError("确认后录音时长变了。")
    folder.mkdir(parents=True,exist_ok=True)
    archive=folder/('base-'+uuid4().hex+'.piano')
    source=folder/('source'+audio.suffix.lower())
    # Copied bytes are reverified before using the existing exclusive order marker.
    if not source.exists():
        # Only a complete file can be published, even when two instances prepare simultaneously.
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as staging:
            tmp=Path(staging.name)
            with audio.open('rb') as f: shutil.copyfileobj(f,staging)
        try:
            if file_hash(tmp)!=snapshot['digest']:raise ValueError('原录音校验失败。')
            if not source.exists():
                try: os.link(tmp,source)
                except FileExistsError: pass
        finally:
            tmp.unlink(missing_ok=True)
    shutil.copyfile(base,archive)
    op=dict(schema='project-cover-v1',piece_id=snapshot['piece'],version_id=snapshot['version'],
            source_sha256=snapshot['digest'],snapshot_sha256=snapshot['snapshot'],snapshot_file=archive.name,
            intent_sha256=sha256(snapshot['prompt'].encode('utf8')).hexdigest(),format=audio.suffix.lower(),
            title=snapshot['title'],duration_seconds=snapshot['duration'])
    spec=suno_api_io.CoverOrder('Cover',folder,archive,source,snapshot['digest'],source,snapshot['digest'],
                                snapshot['title'],snapshot['prompt'],'instrumental',op)
    try:
        if file_hash(archive)!=snapshot['snapshot'] or file_hash(source)!=snapshot['digest']:
            raise ValueError('准备发送的快照未通过校验。')
        return run(approve_new=True,order_spec=spec)
    finally:
        try: row=json.loads((folder/'order.json').read_text('utf8'))
        except (OSError,ValueError): row={}
        if row.get('operation') != op:
            archive.unlink(missing_ok=True)


def prove_result(spec, ids, *, expected_ids=None, candidate_path=None):
    from .project_store import _connection, _load
    result=spec.result if candidate_path is None else candidate_path
    with _connection(spec.base) as db:
        inherited = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cover_provider_candidates'").fetchone():
            inherited = dict(db.execute('SELECT audio_id, song_id FROM cover_provider_candidates'))
    with _connection(result) as db:
        state, _, versions, _ = _load(db)
        binding=json.loads(state[3])
        if (binding.get('recording_sha256')!=spec.upload_digest
            or versions[state[1]]['piece'].get('piece_id')!=spec.operation['piece_id']):
            raise ValueError('候选工程与本次录音或工程身份不符。')
        links=dict(db.execute('SELECT audio_id, song_id FROM cover_provider_candidates'))
        available={row[0] for row in db.execute('SELECT id FROM imported_mixes')}
        current = set(links.values()).intersection(ids)
        if (not current or not set(links) <= available
                or any(links.get(audio) != song for audio, song in inherited.items())
                or any(song not in ids and audio not in inherited for audio, song in links.items())
                or (expected_ids is not None and current != expected_ids)):
            raise ValueError('候选工程缺少本单的可核实音频编号。')
    return result


def recover(spec, *, run=None):
    run = suno_api_io.run_cover if run is None else run
    if suno_api_io.order_state(spec)!='accepted':
        raise ValueError('未取得可验证回执，不会重发。')
    if not spec.base.is_file() or file_hash(spec.base)!=spec.operation.get('snapshot_sha256'):
        raise ValueError('保存的该次项目快照校验失败。')
    if spec.result.is_file():
        return prove_result(spec,suno_api_io._read_receipt(spec)['song_ids'])
    return run(approve_new=False,order_spec=spec)


class CandidateUnavailable(ValueError):
    """Remote media unavailable; an exact-song API fallback is possible."""


def trusted_media_url(url):
    if not isinstance(url, str) or not url or any(ord(c) <= 32 or ord(c) == 127 or ord(c) == 92 for c in url):
        return False
    try:
        u = urlsplit(url)
        return (u.scheme == 'https' and u.hostname in CDN_HOSTS
                and u.port in (None, 443) and u.username is None and u.password is None)
    except ValueError:
        return False


def save_candidate_response(response, path, *, require_audio_type=False):
    if response.status_code != 200:
        raise CandidateUnavailable('候选音频暂时取不回。')
    mime = response.headers.get('Content-Type', '').partition(';')[0].strip().lower()
    if (mime and not (mime.startswith('audio/') or mime == 'application/octet-stream')
            or require_audio_type and not mime):
        raise CandidateUnavailable('服务商未返回候选音频文件。')
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        stage=Path(out.name)
        try:
            n=0
            for b in response.iter_content(65536):
                n+=len(b)
                if n>MAX_DOWNLOAD:
                    raise CandidateUnavailable('候选音频超过本机大小限制。')
                if b:
                    out.write(b)
            if not n:
                raise CandidateUnavailable('候选音频为空。')
            out.close()
            try:
                os.link(stage,path)
            except FileExistsError:
                if file_hash(stage)!=file_hash(path):
                    raise ValueError('该候选已保存不同内容，保留原文件，不覆盖。')
        finally:
            out.close()
            stage.unlink(missing_ok=True)


def download(client,url,path):
    if not trusted_media_url(url):
        raise CandidateUnavailable('候选音频地址未通过安全校验，可保留订单稍后重查。')
    with client.get(url, stream=True, allow_redirects=False, timeout=(15,120)) as response:
        save_candidate_response(response, path)
