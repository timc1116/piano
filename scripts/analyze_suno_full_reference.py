"""Transcribe and summarize the complete user-supplied Suno reference locally.

This analysis is intentionally descriptive.  Automatic highest-onset candidates
are used to measure register, density and large-scale contour; they are not
treated as a verified score or copied into the project melody.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.midi_io import export_midi
from piano_assistant.transcription import transcribe


REFERENCE = ROOT / "work/symbolic-model-benchmark/suno-ending-reference/official"
SOURCE = REFERENCE / "decoded-full.wav"
OUT = REFERENCE / "full-transcription"


def group_onsets(notes: list[dict], tolerance: float = 0.055) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for note in sorted(notes, key=lambda item: (item["start"], item["pitch"])):
        if not groups or note["start"] - groups[-1][0]["start"] > tolerance:
            groups.append([note])
        else:
            groups[-1].append(note)
    return groups


def candidate_top_line(notes: list[dict]) -> list[dict]:
    result = []
    for group in group_onsets(notes):
        eligible = [note for note in group if note["pitch"] >= 60]
        if not eligible:
            continue
        chosen = max(eligible, key=lambda note: (note["pitch"], note["velocity"]))
        result.append({
            "time": chosen["start"],
            "pitch": chosen["pitch"],
            "velocity": chosen["velocity"],
            "group_pitches": sorted(note["pitch"] for note in group),
        })
    return result


def window_summary(top: list[dict], start: float, end: float) -> dict:
    selected = [note for note in top if start <= note["time"] < end]
    if not selected:
        return {"seconds": [start, end], "candidate_attacks": 0}
    pitches = np.array([note["pitch"] for note in selected], dtype=float)
    times = np.array([note["time"] for note in selected], dtype=float)
    thirds = max(1, len(selected) // 3)
    return {
        "seconds": [start, end],
        "candidate_attacks": len(selected),
        "pitch_min": int(pitches.min()),
        "pitch_median": float(np.median(pitches)),
        "pitch_q90": float(np.percentile(pitches, 90)),
        "pitch_max": int(pitches.max()),
        "first_third_median": float(np.median(pitches[:thirds])),
        "last_third_median": float(np.median(pitches[-thirds:])),
        "median_ioi_seconds": float(np.median(np.diff(times))) if len(times) > 1 else None,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    piece_path = OUT / "piece.json"
    if piece_path.exists():
        piece = json.loads(piece_path.read_text(encoding="utf-8"))
    else:
        piece = transcribe(SOURCE, OUT, backend="transkun")
        piece_path.write_text(json.dumps(piece, ensure_ascii=False, indent=2), encoding="utf-8")
        export_midi(piece, OUT / "transcription.mid")

    top = candidate_top_line(piece["notes"])
    duration = float(piece["duration_seconds"])
    windows = []
    for start in np.arange(0.0, duration, 8.0):
        windows.append(window_summary(top, float(start), float(min(start + 8.0, duration))))

    # Four broad formal regions are deliberately coarse.  They give the next
    # composition pass an arc, not a literal melody to trace.
    formal_regions = [
        window_summary(top, 0.0, 32.0),
        window_summary(top, 32.0, 64.0),
        window_summary(top, 64.0, 96.0),
        window_summary(top, 96.0, duration),
    ]
    report = {
        "status": "automatic_full_reference_analysis_not_aurally_verified",
        "source": str(SOURCE),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest().upper(),
        "duration_seconds": duration,
        "transcribed_notes": len(piece["notes"]),
        "candidate_top_line_attacks": len(top),
        "method": "highest pitch >= C4 within 55 ms onset groups; descriptive only",
        "formal_regions": formal_regions,
        "eight_second_windows": windows,
        "candidate_top_line": top,
        "limitations": [
            "Automatic onset groups do not establish musical voice identity.",
            "Short Transkun releases are not treated as written articulation.",
            "Only large-scale phrase/register/density behavior may inform a new melody; notes are not copied.",
        ],
    }
    (OUT / "full-melody-analysis.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({key: value for key, value in report.items() if key != "candidate_top_line"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
