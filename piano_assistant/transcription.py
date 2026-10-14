"""Stable facade: legacy transcribe(source, output_dir) still uses Basic Pitch."""

from pathlib import Path

from .audio import decode_audio  # preserve the original import location
from .backends import get_backend
from .backends.base import TranscriptionRequest, validate_result


def transcribe(source, output_dir, backend="basic-pitch"):
    adapter = get_backend(backend)
    request = TranscriptionRequest(Path(source).resolve(), Path(output_dir).resolve())
    piece = adapter.transcribe(request)
    validate_result(piece, request, adapter.capabilities)
    piece["engine"]["backend_contract_version"] = "1"
    piece["engine"]["capabilities"] = adapter.capabilities.to_dict()
    return piece
