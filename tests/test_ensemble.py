import copy
import hashlib
import json
import wave

import pytest

from piano_assistant.ensemble import new_ensemble, validate_ensemble


def _piece(audio_hash):
    return {
        "schema_version": "1.0", "piece_id": "legacy-piece", "version_id": "original",
        "parent_version": None, "source": {"path": "fixture.wav", "sha256": audio_hash},
        "engine": {"name": "fixture"}, "duration_seconds": 4.0,
        "notes": [{"id": "n000000", "pitch": 60, "start": 0.0, "end": 1.0,
                   "velocity": 80, "track": 0, "program": 0, "origin": "source_midi"}],
        "pedals": [], "tempo": {"status": "unknown", "bpm": None},
        "meter": {"status": "unknown", "value": None}, "warnings": [],
        "preferences": {"style": "neutral", "preserve_original_idea": True},
    }


def _track(ident, instrument, role, program, channel, is_drum, pitch):
    return {
        "id": ident, "kind": "instrument", "name": ident,
        "instrument": instrument, "role": role, "program": program,
        "bank_msb": 0, "bank_lsb": 0, "channel": channel, "is_drum": is_drum,
        "gain_db": -6.0, "pan": 0.0,
        "notes": [{"id": ident + "-n1", "pitch": pitch, "start": 1.0, "end": 2.0,
                   "velocity": 72,
                   "origin": {"type": "generated_arrangement", "track_id": ident}}],
        "controllers": [],
    }


@pytest.fixture
def ensemble_fixture(tmp_path):
    audio = tmp_path / "base.wav"
    with wave.open(str(audio), "wb") as output:
        output.setparams((1, 2, 8000, 32000, "NONE", "not compressed"))
        output.writeframes(b"\0\0" * 32000)
    digest = hashlib.sha256(audio.read_bytes()).hexdigest()
    piece = _piece(digest)
    arrangement = new_ensemble(piece, audio, 4.0, "synthetic-mi-a1")
    arrangement["tracks"].extend([
        _track("violin", "violin", "phrase_response", 40, 0, False, 67),
        _track("guitar", "acoustic_guitar_nylon", "harmonic_support", 24, 1, False, 55),
        _track("drums", "light_drums", "section_pulse", 0, 9, True, 36),
    ])
    return audio, piece, arrangement


def test_synthetic_base_violin_guitar_and_drums_validate_and_roundtrip(ensemble_fixture):
    audio, piece, arrangement = ensemble_fixture
    before = copy.deepcopy(piece)
    assert validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece) is arrangement
    assert piece == before
    restored = json.loads(json.dumps(arrangement))
    validate_ensemble(restored, source_audio=audio, legacy_piece=piece)
    assert [(track["id"], track.get("program"), track.get("channel"), track.get("is_drum"))
            for track in restored["tracks"]] == [
                ("base-audio", None, None, None), ("violin", 40, 0, False),
                ("guitar", 24, 1, False), ("drums", 0, 9, True)]


@pytest.mark.parametrize("channel,is_drum", [(2, True), (9, False)])
def test_drum_and_melodic_routing_cannot_be_confused(ensemble_fixture, channel, is_drum):
    audio, piece, arrangement = ensemble_fixture
    arrangement["tracks"][-1]["channel"] = channel
    arrangement["tracks"][-1]["is_drum"] = is_drum
    with pytest.raises(ValueError, match="Drums require"):
        validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece)


def test_generated_note_must_stay_on_shared_timeline(ensemble_fixture):
    audio, piece, arrangement = ensemble_fixture
    arrangement["tracks"][1]["notes"][0]["end"] = 4.5
    with pytest.raises(ValueError, match="shared timeline"):
        validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece)


def test_actual_base_audio_bytes_are_protected(ensemble_fixture):
    audio, piece, arrangement = ensemble_fixture
    audio.write_bytes(audio.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="Base audio source mismatch"):
        validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece)


def test_legacy_piece_binding_must_match_without_rewriting_piece(ensemble_fixture):
    audio, piece, arrangement = ensemble_fixture
    before = copy.deepcopy(piece)
    arrangement["source"]["version_id"] = "different"
    with pytest.raises(ValueError, match="Legacy piano source mismatch"):
        validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece)
    assert piece == before


def test_instrument_tracks_have_independent_channels(ensemble_fixture):
    audio, piece, arrangement = ensemble_fixture
    arrangement["tracks"][2]["channel"] = 0
    with pytest.raises(ValueError, match="distinct MIDI channels"):
        validate_ensemble(arrangement, source_audio=audio, legacy_piece=piece)
