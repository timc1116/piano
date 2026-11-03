"""Resolve the reopened recording-290 opening reference from explicit user review."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "work/real-acceptance-F2-B/human-review/recording-290"
SOURCE = FOLDER / "reference-0.reviewed.json"
MANIFEST = FOLDER / "dispute-2/manifest.json"
OUTPUT = FOLDER / "reference-0.reviewed-v2.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite {OUTPUT}")
    reference = read_json(SOURCE)
    manifest = read_json(MANIFEST)
    removed = manifest["removed_hypothesis_only_not_reference_truth"]
    removed_ids = {row["candidate_note_id"] for row in removed}
    kept = [note for note in reference["notes"] if note["candidate_note_id"] not in removed_ids]
    actually_removed = [note for note in reference["notes"] if note["candidate_note_id"] in removed_ids]
    if len(removed_ids) != 5 or len(actually_removed) != 5:
        raise ValueError("Expected exactly five user-confirmed extra C5 notes")
    for index, note in enumerate(kept):
        note["id"] = f"reference-0-v2-{index:04d}"
    reference.update({
        "reviewed_at": "2026-10-31T19:49:46.5223242+08:00",
        "notes": kept,
        "review_basis": {
            "original_audio_reviewed": True,
            "starting_candidate_backend": "transkun",
            "focused_variant": "dispute-2/opening-transkun-without-five-c5.wav",
            "user_confirmation": "C解决了",
            "model_output_was_not_automatically_promoted": True,
            "supersedes": "reference-0.reviewed.json",
        },
        "correction_work": {
            "starting_candidate_backend": "transkun",
            "add_note": 0,
            "delete_note": 5,
            "change_pitch": 0,
            "move_onset": 0,
            "change_end": 0,
            "change_velocity": 0,
            "edited_unique_notes": 5,
            "wall_elapsed_seconds": None,
            "active_listening_seconds": None,
            "active_listening_time_status": "not_separately_measured",
            "complete": True,
        },
        "resolved_dispute": {
            "removed_candidate_note_ids": sorted(removed_ids),
            "removed_pitch": 72,
            "removed_count": 5,
            "ending_feedback_resolution": "continuation_after_45_seconds_excluded_by_frozen_clip_boundary",
        },
        "instructions": "Reviewed v2 onset/pitch reference. Offsets remain unreviewed and are not scored.",
    })
    OUTPUT.write_text(json.dumps(reference, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "notes": len(kept), "deleted": 5}, ensure_ascii=False))


if __name__ == "__main__":
    main()
