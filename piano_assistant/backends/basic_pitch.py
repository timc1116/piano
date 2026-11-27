import contextlib
from importlib.metadata import version
import sys

import numpy as np
from ..audio import decode_audio
from ..model import new_piece, sha256, validate_piece
from . import BASIC_PITCH
from .base import TranscriptionRequest


# Transcribe.
def _transcribe(request):
    source, output_dir = request.source, request.output_dir
    # Divide to calculate decoded.
    decoded = output_dir / "decoded.wav"
    # Use decode audio to compute duration.
    duration = decode_audio(source, decoded, sample_rate=BASIC_PITCH.sample_rate)
    # Delay heavy imports until transcription is requested; stdout remains machine-readable.
    with contextlib.redirect_stdout(sys.stderr):
        from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
        from basic_pitch.inference import Model, predict
        # Use build icassp 2022 model path to compute model path.
        model_path = build_icassp_2022_model_path(FilenameSuffix.onnx)
        # Use model to compute model.
        model = Model(model_path)
        # Use predict to compute raw, , events.
        raw, _, events = predict(str(decoded), model, onset_threshold=0.5, frame_threshold=0.3,
                                 minimum_note_length=90, minimum_frequency=27.5, maximum_frequency=4187,
                                 multiple_pitch_bends=False)
    # Savez compressed on np.
    np.savez_compressed(output_dir / "model_outputs.npz", **raw)
    # Use new piece to compute piece.
    piece = new_piece(source, {"name": "basic-pitch", "version": version("basic-pitch"),
                              "runtime": "onnx", "runtime_version": version("onnxruntime"),
                              "model_sha256": sha256(model_path),
                              "parameters": {"onset_threshold": 0.5, "frame_threshold": 0.3, "minimum_note_length_ms": 90}}, duration)
    # Process event from sorted(events, key=lambda e: (e[0], e[2])).
    for event in sorted(events, key=lambda e: (e[0], e[2])):
        start, end, pitch, activation = event[:4]
        start, end = max(0.0, float(start)), min(duration, float(end))
        # Skip this entry when end <= start.
        if end <= start:
            continue
        # Normalize score to a floating-point value.
        score = float(np.clip(activation, 0, 1))
        # Collect this entry in piece['notes'].
        piece["notes"].append({"id": "n%06d" % len(piece["notes"]), "pitch": int(pitch),
                               "start": start, "end": end, "velocity": max(1, min(127, round(score * 127))),
                               "velocity_source": "model_activation_proxy", "activation_score": score,
                               "confidence": None, "origin": "audio_transcription", "track": 0, "program": 0})
    piece["warnings"] = [
        "Activation scores are uncalibrated model evidence, not probabilities of correct notes",
        "Velocity is an activation proxy, not measured keyboard velocity",
        "Pedal was not estimated; note ends may include resonance; no quantization applied",
        "Basic Pitch analyzes 88 pitches; higher-level analysis must not treat transcription as ground truth",
    ]
    return validate_piece(piece)


# Group the state and operations for basic pitch backend.
class BasicPitchBackend:
    capabilities = BASIC_PITCH

    # Transcribe.
    def transcribe(self, request: TranscriptionRequest) -> dict:
        return _transcribe(request)
