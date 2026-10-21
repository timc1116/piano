import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.model import read_json
from piano_assistant.pipeline import run_analysis
from piano_assistant.quality import review_quality

ROOT = Path(__file__).resolve().parents[1]


def note(ident, start=0., end=1., pitch=60, track=0):
    return {"id": ident, "start": start, "end": end, "pitch": pitch,
            "velocity": 70, "track": track, "program": 0, "origin": "audio_transcription",
            "activation_score": None, "confidence": None, "velocity_source": "model_prediction"}


def piece(notes, engine="basic-pitch"):
    result = read_json(ROOT / "examples/first_audio_run/piece.json")
    result["notes"] = notes
    result["duration_seconds"] = max([n["end"] for n in notes] + [0.])
    result["engine"]["name"] = engine
    return result


def flags(p, kind):
    return [f for f in review_quality(p)[1] if f["kind"] == kind]


@pytest.mark.parametrize("gap,end,expected", [(0.03, 1.03, True), (0.03001, 1.03, False),
                                              (0., 0.016, True), (0.02, 0.1, True),
                                              (0.02001, 0.1, False)])
def test_duplicate_boundaries(gap, end, expected):
    p = piece([note("a", end=end), note("b", start=gap, end=end + gap)])
    assert bool(flags(p, "possible_duplicate")) == expected


@pytest.mark.parametrize("change", ["track", "program", "pitch", "repeat"])
def test_legitimate_unisons_and_repetitions(change):
    a, b = note("a"), note("b")
    if change == "repeat":
        b.update(start=1., end=2.)
    else:
        b[change] += 1
    assert not flags(piece([a, b]), "possible_duplicate")


def test_resonance_boundary_and_backend_semantics():
    notes = [note("long", end=2.)] + [note(str(i), start=t, end=t + 0.1, pitch=62+i)
                                                  for i, t in enumerate([0.4, 0.8, 1.2])]
    found = flags(piece(notes), "possible_resonance")
    assert len(found) == 1
    assert found[0]["evidence"]["sustained_note_id"] == "long"
    assert found[0]["evidence"]["later_onset_groups"] == 3
    assert not flags(piece(notes, "transkun"), "possible_resonance")
    notes[0]["end"] = 1.999
    assert not flags(piece(notes), "possible_resonance")
    notes[0]["end"] = 2.
    assert not flags(piece(notes[:-1]), "possible_resonance")
    for n in notes[1:]:
        n.update(start=0.5, end=0.6)
    assert not flags(piece(notes), "possible_resonance")  # One chord is one onset group.


def test_density_half_open_threshold_tail_and_track_separation():
    notes = [note(str(i), i / 25., i / 25. + 0.03, 48+i) for i in range(25)]
    p = piece(notes)
    found = flags(p, "high_onset_density")
    assert len(found) == 1
    assert found[0]["evidence"]["onset_count"] == 25
    assert not flags(piece(notes[:24]), "high_onset_density")
    notes[-1].update(start=1., end=1.03)  # Right edge is excluded.
    assert not flags(piece(notes), "high_onset_density")
    notes[-1].update(start=.96, end=.99, track=1)
    assert not flags(piece(notes), "high_onset_density")
    assert not flags(piece([note("short", end=.001)]), "high_onset_density")


@pytest.mark.parametrize("source", ["midi", "unknown", "revision"])
def test_rules_follow_note_provenance_instead_of_version_name(source):
    p = piece([note("a"), note("b")])
    if source == "revision":
        p.update(version_id="revision-1", parent_version="original")
    else:
        for n in p["notes"]:
            n["origin"] = "source_midi" if source == "midi" else "unknown"
    meta, found = review_quality(p)
    if source == 'revision':
        assert meta['status'] == 'assessed'
        assert [f['kind'] for f in found] == ['possible_duplicate']
        return
    assert meta["status"] == "not_applicable"
    assert found == []


def test_evidence_is_deterministic_read_only_and_unknown_confidence():
    p = piece([note("b"), note("a")])
    before = copy.deepcopy(p)
    result = analyze(p)
    assert p == before
    p["notes"].reverse()
    assert review_quality(p) == review_quality(before)
    for f in result["review_flags"]:
        assert f["confidence"] is None
        assert set(f["note_ids"]).issubset({"a", "b"})
        assert f["start"] < f["end"]
        assert f["evidence"]
    assert result["quality_review"]["confidence"] is None
    empty = analyze(piece([]))
    assert empty["review_flags"][0]["kind"] == "no_notes"
    assert empty["quality_review"]["status"] == "not_applicable"


def test_cli_saved_json_preserves_piece_and_exposes_review(tmp_path):
    p = piece([note("a"), note("b")])
    source = tmp_path / "source.json"
    source.write_text(json.dumps(p), encoding="utf-8")
    before = source.read_bytes()
    out = tmp_path / "out"
    completed = subprocess.run([sys.executable, "-m", "piano_assistant", "analyze", str(source),
                                "--out", str(out)], cwd=ROOT, capture_output=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["notes"] == 2
    assert source.read_bytes() == before
    assert read_json(out / "piece.json") == p
    result = read_json(out / "analysis.json")
    assert result["review_flags"][0]["kind"] == "possible_duplicate"
    assert "30 ms" in (out / "report.md").read_text(encoding="utf-8")
    assert '"possible_duplicate"' in (out / "critique_context.md").read_text(encoding="utf-8")
    assert read_json(out / "status.json")["creative_critique"] == "pending_agent"
    assert read_json(out / "status.json")["state"] == "analysis_only"
    assert not list(out.glob("*.mid"))


def test_selected_backend_runtime_failure_never_falls_back(tmp_path, monkeypatch):
    import piano_assistant.transcription as transcription
    from piano_assistant.backends import TRANSKUN

    calls = []

    class FailingBackend:
        capabilities = TRANSKUN

        def transcribe(self, request):
            calls.append("transkun")
            raise RuntimeError("intentional worker failure")

    def get_backend(name):
        assert name == "transkun"
        return FailingBackend()

    monkeypatch.setattr(transcription, "get_backend", get_backend)
    out = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="intentional worker failure"):
        run_analysis(ROOT / "examples/fixtures/block_chords.wav", out, backend="transkun")
    assert calls == ["transkun"]
    assert read_json(out / "status.json")["state"] == "failed"
    assert not (out / "piece.json").exists()
