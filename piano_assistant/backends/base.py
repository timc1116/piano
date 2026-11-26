"""Backend contract v1, independent from model dependencies and environment."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Protocol

from ..model import sha256, validate_piece


@dataclass(frozen=True)
class BackendCapabilities:
    """Declared transcription semantics used to validate an adapter's output.

    These fields describe what the backend can support; they do not imply that
    an uncertain measurement (for example calibrated confidence) was produced.
    """
    name: str
    sample_rate: int
    pedal_estimation: bool
    offset_semantics: str
    velocity_source: str
    calibrated_confidence: bool
    runtime: str
    environment: str

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class TranscriptionRequest:
    """Immutable input/output boundary shared by every transcription backend."""
    source: Path
    output_dir: Path


class TranscriptionBackend(Protocol):
    """Structural interface: adapters need no shared concrete base class."""
    capabilities: BackendCapabilities

    def transcribe(self, request: TranscriptionRequest) -> dict:
        """Return schema 1.0 piece; save intermediates only in request.output_dir."""
        ...


def validate_result(piece, request, capabilities):
    """Enforce the common Piece, provenance, and evidence contract.

    Backends may use different libraries, but downstream analysis must receive
    the same schema and must not mistake unsupported evidence for a measurement.
    """
    validate_piece(piece)
    if piece["engine"]["name"] != capabilities.name:
        raise ValueError("Backend result has the wrong engine name")
    if piece["source"]["sha256"] != sha256(request.source):
        raise ValueError("Backend result source hash does not match input")
    if Path(piece["source"]["path"]).resolve() != request.source.resolve():
        raise ValueError("Backend result source path does not match input")
    if not capabilities.pedal_estimation and piece["pedals"]:
        raise ValueError("Backend cannot report unestimated pedal events")
    for note in piece["notes"]:
        # Provenance and capability checks prevent adapters from overstating certainty.
        if note.get("origin") != "audio_transcription":
            raise ValueError("Audio backend must preserve transcription provenance")
        if "confidence" not in note or "activation_score" not in note:
            raise ValueError("Backend must explicitly represent unknown evidence as null")
        if not capabilities.calibrated_confidence and note["confidence"] is not None:
            raise ValueError("Uncalibrated backend cannot report confidence probabilities")
        if note.get("velocity_source") != capabilities.velocity_source:
            raise ValueError("Backend velocity provenance does not match capabilities")
    json.dumps(piece, allow_nan=False)
    return piece
