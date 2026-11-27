"""Stable transcription facade used by the CLI and desktop application.

Backend selection happens here, while the backend contract validates every
result before it enters the analysis and export pipeline.
"""

from pathlib import Path

from .audio import decode_audio  # preserve the original import location
from .backends import get_backend
from .backends.base import TranscriptionRequest, validate_result


# Transcribe.
def transcribe(source, output_dir, backend="basic-pitch"):
    """Transcribe one source with an explicitly registered backend."""
    # Use get backend to compute adapter.
    adapter = get_backend(backend)
    # Use transcription request to compute request.
    request = TranscriptionRequest(Path(source).resolve(), Path(output_dir).resolve())
    # Use transcribe on adapter to compute piece.
    piece = adapter.transcribe(request)
    # Validate result.
    validate_result(piece, request, adapter.capabilities)
    piece["engine"]["backend_contract_version"] = "1"
    # Use to dict on capabilities to compute piece['engine']['capabilities'].
    piece["engine"]["capabilities"] = adapter.capabilities.to_dict()
    return piece
