"""Record one explicitly user-reviewed F2-C reference window.

This helper never decides that a model is correct. It requires an explicit user
confirmation string and records the candidate only as the reviewed starting
draft, with fresh reference IDs and unreviewed offset semantics.
"""

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
F2B = ROOT / "work" / "real-acceptance-F2-B"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", required=True)
    parser.add_argument("--window", required=True, type=int)
    parser.add_argument("--backend", required=True, choices=("basic-pitch", "transkun"))
    parser.add_argument("--reviewed-at", required=True)
    parser.add_argument("--confirmation", required=True)
    parser.add_argument("--wall-seconds", required=True, type=float)
    args = parser.parse_args()

    folder = F2B / "human-review" / args.sample
    draft_path = folder / f"reference-{args.window}.draft.json"
    output = folder / f"reference-{args.window}.reviewed.json"
    if output.exists():
        raise FileExistsError(f"Preserve reviewed evidence; refusing to overwrite {output}")
    draft = read_json(draft_path)
    piece = read_json(F2B / f"{args.sample}-{args.backend}" / "piece.json")
    start, end = draft["window_seconds"]
    selected = [n for n in piece["notes"] if start <= n["start"] < end]
    notes = []
    for index, note in enumerate(selected):
        notes.append({
            "id": f"reference-{args.window}-{index:04d}",
            "pitch": note["pitch"],
            "start": note["start"],
            "end": note["end"],
            "onset_pitch_review": "user_confirmed_against_original_audio",
            "candidate_backend": args.backend,
            "candidate_note_id": note["id"],
            "end_status": "retained_for_container_validity_not_human_offset_truth",
        })
    reviewed = dict(draft)
    reviewed.update({
        "status": "reviewed",
        "reviewer": "user",
        "reviewed_at": args.reviewed_at,
        "coverage": "all_notes_in_window",
        "unresolved_count": 0,
        "offsets_reviewed": False,
        "offset_semantics": None,
        "notes": notes,
        "review_basis": {
            "original_audio_reviewed": True,
            "candidate_backend": args.backend,
            "user_confirmation": args.confirmation,
            "model_output_was_not_automatically_promoted": True,
        },
        "correction_work": {
            "starting_candidate_backend": args.backend,
            "add_note": 0,
            "delete_note": 0,
            "change_pitch": 0,
            "move_onset": 0,
            "change_end": 0,
            "change_velocity": 0,
            "edited_unique_notes": 0,
            "wall_elapsed_seconds": args.wall_seconds,
            "active_listening_seconds": None,
            "active_listening_time_status": "not_separately_measured",
            "complete": True,
        },
        "instructions": "Reviewed onset/pitch reference. Offsets remain unreviewed and are not scored.",
    })
    output.write_text(json.dumps(reviewed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "notes": len(notes)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
