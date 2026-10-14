import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from piano_assistant.backends import BASIC_PITCH, get_backend
from piano_assistant.backends.base import TranscriptionRequest, validate_result
from piano_assistant.model import read_json
from piano_assistant.pipeline import run_analysis

ROOT = Path(__file__).resolve().parents[1]


def evidence():
    piece = read_json(ROOT / "examples/first_audio_run/piece.json")
    source = ROOT / "examples/fixtures/block_chords.wav"
    piece["source"]["path"] = str(source)
    return piece, TranscriptionRequest(source, ROOT / "work")


def test_contract_accepts_legacy_audio():
    piece, request = evidence()
    before = copy.deepcopy(piece)
    assert validate_result(piece, request, BASIC_PITCH) == before
    assert piece == before


@pytest.mark.parametrize("defect", ["confidence", "missing_confidence", "velocity", "origin", "hash", "engine", "pedal", "time"])
def test_contract_rejects_misleading_evidence(defect):
    piece, request = evidence()
    if defect == "confidence":
        piece["notes"][0]["confidence"] = 0.9
    elif defect == "missing_confidence":
        del piece["notes"][0]["confidence"]
    elif defect == "velocity":
        piece["notes"][0]["velocity_source"] = "measured"
    elif defect == "origin":
        piece["notes"][0]["origin"] = "source_midi"
    elif defect == "hash":
        piece["source"]["sha256"] = "wrong"
    elif defect == "engine":
        piece["engine"]["name"] = "other"
    elif defect == "pedal":
        piece["pedals"] = [{"time": 0, "value": 127}]
    else:
        piece["notes"][0]["start"] = -1
    with pytest.raises(ValueError):
        validate_result(piece, request, BASIC_PITCH)


def test_listing_does_not_load_models():
    code = "from piano_assistant.backends import list_backends; import sys; assert list_backends(); assert not any(m in sys.modules for m in ['basic_pitch','onnxruntime','torch','tensorflow'])"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=30)


def test_unknown_backend_fails_without_fallback(tmp_path):
    with pytest.raises(ValueError, match="No fallback"):
        get_backend("unregistered")
    output = tmp_path / "failed"
    with pytest.raises(ValueError, match="No fallback"):
        run_analysis(ROOT / "examples/fixtures/block_chords.wav", output, backend="unregistered")
    assert read_json(output / "status.json")["state"] == "failed"
    assert not (output / "piece.json").exists()


def test_backend_option_does_not_retranscribe_saved_piece(tmp_path):
    with pytest.raises(ValueError, match="only to audio"):
        run_analysis(ROOT / "examples/midi_reference/piece.json", tmp_path / "result", backend="basic-pitch")
    assert not (tmp_path / "result").exists()
