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
# Use data path to compute default sample root.
DEFAULT_SAMPLE_ROOT = data_path('work/user-samples')


def file_sha256(path):
    # Use sha256 on hashlib to compute digest.
    digest = hashlib.sha256()
    # Keep open on Path(path) scoped to this block.
    with Path(path).open('rb') as stream:
        # Process block from iter(lambda : stream.read(1024 * 1024), b'').
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            # Merge these entries into digest.
            digest.update(block)
    return digest.hexdigest()


def _supported_files(root):
    # Exit early when not root.exists().
    if not root.exists():
        return
    # Process path from root.rglob('*').
    for path in root.rglob('*'):
        # Handle the case where path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS.
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            yield path


def register_local_sample(source, sample_root=DEFAULT_SAMPLE_ROOT, received=None):
    """Register one local file, returning an auditable independent result."""
    # Use resolve to compute source.
    source = Path(source).expanduser().resolve()
    # Use resolve on Path(sample_root) to compute root.
    root = Path(sample_root).resolve()
    # Reject this input when not source.is_file().
    if not source.is_file():
        raise ValueError('Dropped path is not a readable file')
    # Use lower on suffix to compute extension.
    extension = source.suffix.lower()
    # Reject this input when extension not in SUPPORTED_EXTENSIONS.
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError('Supported formats: M4A, MP3, WAV, MID, MIDI')
    size = source.stat().st_size
    # Reject this input when size <= 0.
    if size <= 0:
        raise ValueError('Empty sample files are not accepted')
    # Use file sha256 to compute digest.
    digest = file_sha256(source)
    # Mkdir on root.
    root.mkdir(parents=True, exist_ok=True)
    # Process existing from _supported_files(root).
    for existing in _supported_files(root):
        # Exit early when existing.resolve() == source.
        if existing.resolve() == source:
            return _result('already_registered', source, existing, digest, size)
        if existing.stat().st_size == size and file_sha256(existing) == digest:
            return _result('already_registered', source, existing, digest, size)

    # Normalize day to text.
    day = str(received or date.today())
    # Divide to calculate destination.
    destination = root / ('%s-%s' % (day, digest[:12]))
    # Reject this input when destination.exists().
    if destination.exists():
        raise ValueError('Sample registry destination already exists but no matching media was found')
    # Divide to calculate staging.
    staging = root / ('.incoming-' + uuid.uuid4().hex)
    # Mkdir on staging.
    staging.mkdir()
    try:
        # Combine the values for local name.
        local_name = 'sample' + extension
        # Divide to calculate copied.
        copied = staging / local_name
        # Copy2 on shutil.
        shutil.copy2(str(source), str(copied))
        # Reject this input when copied.stat().st_size != size or file_sha256(copied) != digest.
        if copied.stat().st_size != size or file_sha256(copied) != digest:
            raise ValueError('Copied sample failed byte/hash verification')
        # Assemble the mapping for manifest.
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
        # Write text.
        (staging / 'manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        # Replace on os.
        os.replace(str(staging), str(destination))
    except Exception:
        # Handle the case where staging.exists().
        if staging.exists():
            # Rmtree on shutil.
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
