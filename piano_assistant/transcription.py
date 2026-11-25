"""Stable transcription facade used by the CLI and desktop application.

Backend selection happens here, while the backend contract validates every
result before it enters the analysis and export pipeline.
"""

from pathlib import Path

from .audio import decode_audio  # preserve the original import location
from .backends import get_backend
from .backends.base import TranscriptionRequest, validate_result


def transcribe(source, output_dir, backend="basic-pitch"):
    """Transcribe one source with an explicitly registered backend."""
    adapter = get_backend(backend)
    request = TranscriptionRequest(Path(source).resolve(), Path(output_dir).resolve())
    piece = adapter.transcribe(request)
    validate_result(piece, request, adapter.capabilities)
    piece["engine"]["backend_contract_version"] = "1"
    piece["engine"]["capabilities"] = adapter.capabilities.to_dict()
    return piece
