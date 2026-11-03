"""Local-only sample registration for the desktop drop zone.

Registration copies a supported file into the ignored ``work/user-samples``
area, or reuses an existing byte-identical sample.  It never transcribes,
opens a project, sends data to a provider, or changes the source file.
"""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid

from .windows_data import data_path


SUPPORTED_EXTENSIONS = ('.m4a', '.mp3', '.wav', '.mid', '.midi')
DEFAULT_SAMPLE_ROOT = data_path('work/user-samples')


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _supported_files(root):
    if not root.exists():
        return
    for path in root.rglob('*'):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            yield path


def register_local_sample(source, sample_root=DEFAULT_SAMPLE_ROOT, received=None):
    """Register one local file, returning an auditable independent result."""
    source = Path(source).expanduser().resolve()
    root = Path(sample_root).resolve()
    if not source.is_file():
        raise ValueError('Dropped path is not a readable file')
    extension = source.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError('Supported formats: M4A, MP3, WAV, MID, MIDI')
    size = source.stat().st_size
    if size <= 0:
        raise ValueError('Empty sample files are not accepted')
    digest = file_sha256(source)
    root.mkdir(parents=True, exist_ok=True)
    for existing in _supported_files(root):
        if existing.resolve() == source:
            return _result('already_registered', source, existing, digest, size)
        if existing.stat().st_size == size and file_sha256(existing) == digest:
            return _result('already_registered', source, existing, digest, size)

    day = str(received or date.today())
    destination = root / ('%s-%s' % (day, digest[:12]))
    if destination.exists():
        raise ValueError('Sample registry destination already exists but no matching media was found')
    staging = root / ('.incoming-' + uuid.uuid4().hex)
    staging.mkdir()
    try:
        local_name = 'sample' + extension
        copied = staging / local_name
        shutil.copy2(str(source), str(copied))
        if copied.stat().st_size != size or file_sha256(copied) != digest:
            raise ValueError('Copied sample failed byte/hash verification')
        manifest = {
            'version': 'local_sample_manifest_1',
            'received_date': day,
            'user_label': source.name,
            'local_copy': local_name,
            'source_path': str(source),
            'bytes': size,
            'sha256': digest,
            'authorization': {
                'status': 'local_sample_only',
                'allowed': ['project-local registration and testing'],
                'not_allowed_without_separate_authorization': [
                    'external upload', 'model call', 'public redistribution'
                ],
            },
            'processing': {
                'transcription': 'not_run',
                'project_creation': 'not_run',
                'music_evaluation': 'not_run',
            },
        }
        (staging / 'manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(str(staging), str(destination))
    except Exception:
        if staging.exists():
            shutil.rmtree(str(staging))
        raise
    return _result('registered', source, destination / local_name, digest, size)


def _result(status, source, local, digest, size):
    return {
        'version': 'local_sample_registration_1',
        'status': status,
        'source_name': source.name,
        'source_path': str(source),
        'local_path': str(local.resolve()),
        'bytes': size,
        'sha256': digest,
        'authorization': 'local_sample_only',
        'transcription': 'not_run',
        'external_transfer': False,
    }
