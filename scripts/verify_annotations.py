"""Saved synthetic reference: actual CLI annotation/lock/unlock/reload checks."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json, sha256
from piano_assistant.constraints import source_reference


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = ROOT / "work/0.3-C/trial-1/corrected/piece.json"
    baseline = source.with_name("revised.mid")
    original = read_json(source)
    fingerprint = sha256(source)
    locked, editable = [n["id"] for n in original["notes"][:2]]

    def cli(name, arguments, expected=0):
        result = subprocess.run([sys.executable, "-m", "piano_assistant", *map(str, arguments)],
                                cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + ".stdout.log")).write_bytes(result.stdout)
        (out / (name + ".stderr.log")).write_bytes(result.stderr)
        assert result.returncode == expected, result.stderr
        return result

    def annotation_plan(name, updates):
        path = out / (name + ".json")
        write_json(path, {"version": "1", "status": "user_confirmed", "updates": updates})
        return path

    config = annotation_plan("labels", [
        {"note_id": locked, "role": {"value": "melody", "status": "user_confirmed"},
         "hand": {"value": "right", "status": "candidate"}, "locked": True},
        {"note_id": editable, "role": {"value": "inner", "status": "user_confirmed"}}])
    cli("annotate", ["annotate", source, config, "--out", out / "tagged"])
    tagged = read_json(out / "tagged/piece.json")
    for key in ("notes", "pedals", "source", "engine", "tempo", "meter", "duration_seconds", "time_grid"):
        assert tagged[key] == original[key]
    assert tagged["parent_version"] == original["version_id"]
    assert read_json(out / "tagged/comparison.json")["changes"] == []
    cli("reload", ["analyze", out / "tagged/piece.json", "--out", out / "reloaded"])
    assert tagged == read_json(out / "reloaded/piece.json")
    assert read_json(out / "tagged/analysis.json") == read_json(out / "reloaded/analysis.json")
    for name in ("tagged", "reloaded"):
        assert sha256(out / name / "revised.mid") == sha256(baseline)
        assert "melody / user_confirmed" in (out / name / "report.md").read_text(encoding="utf-8")
        assert '"locked": true' in (out / name / "critique_context.md").read_text(encoding="utf-8")
    cli("no-overwrite", ["annotate", source, config, "--out", out / "tagged"], 1)
    assert read_json(out / "tagged/piece.json") == tagged

    revision_plan = out / "edit-unlocked.json"
    write_json(revision_plan, {"source": source_reference(tagged), "edits": [{"note_id": editable, "set": {"pitch": original["notes"][1]["pitch"] + 1}}]})
    cli("revise", ["revise", out / "reloaded/piece.json", revision_plan, "--out", out / "revised"])
    revised = read_json(out / "revised/piece.json")
    assert revised["notes"][0] == original["notes"][0]
    assert revised["annotations"]["notes"][0]["locked"] is True
    assert revised["annotations"]["notes"][1]["role"]["status"] == "candidate"
    assert len(read_json(out / "revised/comparison.json")["changes"]) == 1
    locked_plan = out / "edit-locked.json"
    write_json(locked_plan, {"source": source_reference(revised), "locked_note_ids": [], "edits": [{"note_id": locked, "set": {"velocity": 99}}]})
    failure = cli("reject-locked", ["revise", out / "revised/piece.json", locked_plan, "--out", out / "rejected"], 1)
    assert b"Cannot edit locked note" in failure.stderr
    assert not (out / "rejected").exists()

    # A malformed plan cannot downgrade a lock or write a partial result.
    invalid = annotation_plan("invalid", [{"note_id": locked, "locked": False}, {"note_id": "missing", "locked": True}])
    cli("reject-invalid", ["annotate", out / "revised/piece.json", invalid, "--out", out / "invalid"], 1)
    assert not (out / "invalid").exists()
    unlock = annotation_plan("unlock", [{"note_id": locked, "locked": False}])
    cli("unlock", ["annotate", out / "revised/piece.json", unlock, "--out", out / "unlocked"])
    unlocked = read_json(out / "unlocked/piece.json")
    assert unlocked["notes"] == revised["notes"]
    assert unlocked["annotations"]["notes"][0]["locked"] is False
    assert sha256(out / "unlocked/revised.mid") == sha256(out / "revised/revised.mid")
    rebound = read_json(locked_plan)
    rebound['source'] = source_reference(unlocked)
    write_json(out / 'edit-unlocked-current.json', rebound)
    cli("edit-after-unlock", ["revise", out / "unlocked/piece.json", out / 'edit-unlocked-current.json', "--out", out / "after-unlock"])
    after = read_json(out / "after-unlock/piece.json")
    assert after["notes"][0]["velocity"] == 99
    cli("final-reload", ["analyze", out / "after-unlock/piece.json", "--out", out / "final-reload"])
    assert after == read_json(out / "final-reload/piece.json")
    assert sha256(source) == fingerprint
    assert tagged == read_json(out / "tagged/piece.json")
    evidence = {"scope": "24-note saved synthetic reference; simulated user annotations, not real user approval",
                "source": str(source), "source_sha256": fingerprint, "source_unchanged": True,
                "note_count": len(original["notes"]), "annotation_events_metadata_grid_unchanged": True,
                "annotation_midi_bytes_equal": True, "baseline_midi_sha256": sha256(baseline),
                "piece_and_analysis_reload_equal": True, "locked_note_id": locked,
                "lock_survives_reload_and_other_note_edit": True, "empty_plan_locks_cannot_unlock": True,
                "invalid_plan_atomic": True, "existing_output_rejected": True,
                "pitch_edit_demotes_label_to_candidate": True,
                "explicit_unlock_then_edit_passed": True, "prior_versions_unchanged": True}
    write_json(out / "verification.json", evidence)
    print(out / "verification.json")


if __name__ == "__main__":
    main()
