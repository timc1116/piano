from piano_assistant.constraints import source_reference
import copy

import pytest

from piano_assistant.annotations import annotate
from piano_assistant.analysis import analyze
from piano_assistant.model import new_piece, validate_piece, write_json, read_json
from piano_assistant.pipeline import run_analysis
from piano_assistant.revision import apply_edits
from piano_assistant.voice_candidates import estimate_voices, annotation_draft, estimate_voices_file, voices_markdown


def piece(groups, step=0.5, duration=0.4):
    result = new_piece(__file__, {"name": "synthetic_test"}, max(0, (len(groups) - 1) * step + duration))
    result["notes"] = [{"id": "n%02d-%02d" % (i, j), "pitch": pitch, "velocity": 80,
                        "start": i * step, "end": i * step + duration}
                       for i, group in enumerate(groups) for j, pitch in enumerate(group)]
    return validate_piece(result)


def label(value, status="user_confirmed"):
    return {"value": value, "status": status}


def tagged(obj, *updates):
    return annotate(obj, {"version": "1", "status": "user_confirmed", "updates": list(updates)})


def test_single_melody_continuity_and_unknown_hand():
    obj = piece([[60], [62], [64], [62]])
    before = copy.deepcopy(obj)
    result = estimate_voices(obj)
    assert obj == before and result == estimate_voices(obj)
    assert len(result["strands"]) == 1
    assert result["strands"][0]["note_ids"] == [n["id"] for n in obj["notes"]]
    assert all(r["role"]["value"] == "melody" and r["role"]["status"] == "candidate" for r in result["notes"])
    assert all(r["hand"]["value"] is None and r["hand"]["alternatives"] == ["left", "right"] for r in result["notes"])
    with pytest.raises(ValueError, match="user_confirmed"):
        annotate(obj, annotation_draft(result))


def test_melody_accompaniment_strands_without_guessing_highest():
    obj = piece([[48, 72], [50, 74], [48, 76], [47, 74]])
    result = estimate_voices(obj)
    assert {tuple(s["note_ids"]) for s in result["strands"]} == {
        tuple("n%02d-00" % i for i in range(4)), tuple("n%02d-01" % i for i in range(4))}
    assert all(r["role"]["value"] is None for r in result["notes"])
    assert annotation_draft(result)["updates"] == []
    # Deliberately place the user-confirmed melody in the lower line and left hand up high.
    obj = tagged(obj, {"note_id": "n00-00", "role": label("melody"), "hand": label("right"), "locked": True},
                 {"note_id": "n00-01", "role": label("inner"), "hand": label("left")})
    before = copy.deepcopy(obj)
    result = estimate_voices(obj)
    assert obj == before
    for row in result["notes"]:
        low = row["note_id"].endswith("00")
        assert row["role"]["value"] == ("melody" if low else "inner")
        assert row["hand"]["value"] == ("right" if low else "left")
        assert row["role"]["status"] == "candidate"
    draft = annotation_draft(result)
    assert len(draft["updates"]) == 6
    assert all("locked" not in u for u in draft["updates"])
    draft["status"] = "user_confirmed"  # Simulated explicit acceptance of candidate labels.
    updated = annotate(obj, draft)
    assert updated["notes"] == obj["notes"]
    assert updated["annotations"]["notes"][:2] == obj["annotations"]["notes"]
    with pytest.raises(ValueError, match="locked"):
        apply_edits(updated, {**({"edits": [{"note_id": "n00-00", "set": {"pitch": 49}}]}), "source": source_reference(updated)})


@pytest.mark.parametrize("groups", [
    [[60, 72], [64, 68], [68, 64], [72, 60]],  # Crossing identities cannot be recovered by rank.
    [[60, 62], [61, 63], [62, 64], [63, 65]],  # Left/right overlap.
    [[60, 60], [62, 62], [64, 64]],             # Unison shared pitches.
])
def test_crossing_overlap_and_unison_preserve_ambiguity(groups):
    obj = tagged(piece(groups), {"note_id": "n00-00", "role": label("melody"), "hand": label("left"), "locked": True})
    result = estimate_voices(obj)
    assert any(e["status"] == "ambiguous" for e in result["links"])
    assert any(r["ambiguity_reasons"] for r in result["notes"])
    assert all(r["role"]["value"] is None and r["hand"]["value"] is None for r in result["notes"])
    assert annotation_draft(result)["updates"] == []
    assert result["notes"][0]["saved_annotation"]["locked"] is True
    assert result["notes"][0]["saved_annotation"]["role"] == label("melody")


def test_conflicting_anchors_do_not_propagate_and_fields_independent():
    obj = tagged(piece([[60], [62], [64], [65]]),
                 {"note_id": "n00-00", "role": label("melody"), "hand": label("left")},
                 {"note_id": "n03-00", "role": label("bass")})
    result = estimate_voices(obj)
    assert all(r["role"]["reason"] == "conflicting_confirmed_labels" for r in result["notes"])
    assert all(r["hand"]["value"] == "left" for r in result["notes"])
    assert all("role" not in u for u in annotation_draft(result)["updates"])


def test_saved_candidate_is_not_anchor_or_overwritten_and_locked_unknown_skipped():
    obj = tagged(piece([[60], [62], [64], [65]]),
                 {"note_id": "n00-00", "role": label("bass", "candidate"), "hand": label("right", "candidate")},
                 {"note_id": "n01-00", "locked": True})
    result = estimate_voices(obj)
    draft = annotation_draft(result)
    assert all(r["hand"]["value"] is None for r in result["notes"])
    assert [u["note_id"] for u in draft["updates"]] == ["n02-00", "n03-00"]
    result["notes"][0]["saved_annotation"]["locked"] = True
    assert obj["annotations"]["notes"][0]["locked"] is False


@pytest.mark.parametrize("groups,step", [([], 0.5), ([[60]], 0.5), ([[60], [62]], 0.5),
                                        ([[60], [80], [60]], 0.5), ([[60], [62], [64]], 2.0)])
def test_insufficient_evidence_is_unknown(groups, step):
    result = estimate_voices(piece(groups, step=step))
    assert result["status"] == "unknown"
    assert annotation_draft(result)["updates"] == []


def test_reordered_input_has_same_graph_and_all_notes_once():
    obj = piece([[48, 72], [50, 74], [48, 76], [47, 74]])
    first = estimate_voices(obj)
    obj["notes"].reverse()
    second = estimate_voices(obj)
    for key in ("notes", "strands", "links"):
        assert first[key] == second[key]
    ids = [ident for s in first["strands"] for ident in s["note_ids"]]
    assert len(ids) == len(set(ids)) == len(obj["notes"])
    assert set(ids) == {n["id"] for n in obj["notes"]}


def test_legato_tolerance_and_long_overlap_do_not_force_connection():
    result = estimate_voices(piece([[60], [62], [64]], duration=0.55))
    assert len(result["strands"]) == 1
    result = estimate_voices(piece([[60], [62], [64]], duration=0.8))
    assert result["status"] == "unknown"
    assert all(e["gap_seconds"] >= -0.08 - 1e-9 for e in result["links"])


def test_report_analysis_reloading_and_safe_output(tmp_path):
    obj = tagged(piece([[60], [62], [64]]), {"note_id": "n00-00", "locked": True})
    source = tmp_path / "piece.json"
    write_json(source, obj)
    before = source.read_bytes()
    estimate_voices_file(source, tmp_path / "voices")
    candidate = read_json(tmp_path / "voices/voice_candidates.json")
    assert candidate == analyze(obj)["voice_candidates"]
    assert source.read_bytes() == before
    assert "未知" in voices_markdown(candidate)
    assert not (tmp_path / "voices/piece.json").exists()
    with pytest.raises(FileExistsError):
        estimate_voices_file(source, tmp_path / "voices")
    run_analysis(source, tmp_path / "reload")
    assert read_json(tmp_path / "reload/piece.json") == obj
    assert read_json(tmp_path / "reload/analysis.json")["voice_candidates"] == candidate
    assert "声部连续性候选" in (tmp_path / "reload/report.md").read_text(encoding="utf-8")
    assert "voice_candidates 是独立连续性候选" in (tmp_path / "reload/critique_context.md").read_text(encoding="utf-8")
    bad = copy.deepcopy(obj)
    bad["notes"][0]["pitch"] = 200
    write_json(tmp_path / "bad.json", bad)
    with pytest.raises(ValueError):
        estimate_voices_file(tmp_path / "bad.json", tmp_path / "bad-output")
    assert not (tmp_path / "bad-output").exists()
