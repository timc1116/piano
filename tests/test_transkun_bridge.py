from pathlib import Path
import subprocess

import pytest

from piano_assistant.backends import TRANSKUN
from piano_assistant.backends.base import TranscriptionRequest, validate_result
from piano_assistant.backends.transkun import TranskunBackend
from piano_assistant.model import new_piece
from piano_assistant.backends.transkun_events import map_events


def test_predicted_pedal_and_unknown_confidence_contract(tmp_path):
    source = tmp_path / "input.wav"
    source.write_bytes(b"contract fixture, not audio")
    piece = new_piece(source, {"name": "transkun"}, 1)
    piece["notes"] = [{"id": "n000000", "pitch": 60, "start": 0.1, "end": 0.8, "velocity": 80,
                       "origin": "audio_transcription", "velocity_source": "model_prediction",
                       "activation_score": None, "confidence": None}]
    piece["pedals"] = [{"time": 0.2, "value": 127}, {"time": 0.9, "value": 0}]
    validate_result(piece, TranscriptionRequest(source, tmp_path), TRANSKUN)
    piece["notes"][0]["confidence"] = 0.99
    with pytest.raises(ValueError, match="Uncalibrated"):
        validate_result(piece, TranscriptionRequest(source, tmp_path), TRANSKUN)


@pytest.mark.parametrize("failure", ["timeout", "exit"])
def test_worker_failure_keeps_logs_and_never_falls_back(tmp_path, monkeypatch, failure):
    monkeypatch.setattr("piano_assistant.backends.transkun.transkun_parts_present", lambda _: True)
    monkeypatch.setattr("piano_assistant.backends.transkun.decode_audio", lambda *a, **k: 1)
    def fail(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, 9)
    monkeypatch.setattr("piano_assistant.backends.transkun.subprocess.run", fail)
    with pytest.raises(RuntimeError, match="No fallback"):
        TranskunBackend().transcribe(TranscriptionRequest(tmp_path / "audio.wav", tmp_path))
    assert (tmp_path / "worker.stderr.log").exists()
    assert not (tmp_path / "worker-piece.json").exists()


def test_raw_event_mapping_clips_boundaries_and_preserves_cc64(tmp_path):
    source = tmp_path / "input.wav"
    source.write_bytes(b"fixture")
    piece = new_piece(source, {"name": "transkun"}, 1)
    raw = [
        {"start": -.1, "end": .8, "pitch": 60, "velocity": 81},
        {"start": .2, "end": 1.2, "pitch": -64, "velocity": 127},
        {"start": .3, "end": .6, "pitch": -67, "velocity": 127},
        {"start": 1.1, "end": 1.4, "pitch": 62, "velocity": 75},
    ]
    map_events(piece, raw)
    validate_result(piece, TranscriptionRequest(source, tmp_path), TRANSKUN)
    assert len(piece["notes"]) == 1
    note = piece["notes"][0]
    assert (note["start"], note["end"], note["velocity"]) == (0, .8, 81)
    assert note["confidence"] is None and note["activation_score"] is None
    assert piece["pedals"] == [{"time": .2, "value": 127, "track": 0}, {"time": 1, "value": 0, "track": 0}]
    assert "other controllers: 1" in piece["warnings"][-1]
    assert raw[0]["start"] == -.1  # raw evidence must remain untouched

def test_portable_worker_requires_nonempty_bundled_assets(tmp_path, monkeypatch):
    from piano_assistant.backends import transkun_parts_present, transkun_runtime
    monkeypatch.setenv("PIANO_PORTABLE", "1")
    python, worker, weights = transkun_runtime(tmp_path)
    assert python == tmp_path / "DuET/Runtime/python.exe"
    assert weights == tmp_path / "Transkun/Packages/transkun/pretrained"
    assert not transkun_parts_present(tmp_path)
    for path in (python, worker, weights / "2.0.conf", weights / "2.0.pt"):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"x")
    assert transkun_parts_present(tmp_path)
    (weights / "2.0.pt").write_bytes(b"")
    assert not transkun_parts_present(tmp_path)
    monkeypatch.delenv("PIANO_PORTABLE")
    assert not transkun_parts_present(tmp_path)
