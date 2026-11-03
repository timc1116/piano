"""Aggregate the nine reviewed F2-C windows without changing frozen thresholds."""

import hashlib
import json
from pathlib import Path

import mir_eval
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
F2B = ROOT / "work" / "real-acceptance-F2-B"
HUMAN = F2B / "human-review"
SAMPLES = ("cs327", "dayongqiaolu-17", "recording-290")
BACKENDS = ("basic-pitch", "transkun")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def arrays(notes):
    intervals = np.array([[n["start"], n["end"]] for n in notes], dtype=float).reshape(-1, 2)
    pitches = np.array([440 * 2 ** ((n["pitch"] - 69) / 12) for n in notes])
    return intervals, pitches


def prf(matched, estimated, reference):
    precision = matched / estimated if estimated else 0.0
    recall = matched / reference if reference else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
    }


def error_summary(values):
    return {
        "count": len(values),
        "median_seconds": float(np.median(values)) if values else None,
        "p95_seconds": float(np.percentile(values, 95)) if values else None,
        "max_seconds": max(values) if values else None,
    }


def score_recording(sample, backend):
    piece = read_json(F2B / f"{sample}-{backend}" / "piece.json")
    matched = estimated = reference = 0
    errors = []
    per_window = []
    corrections = []
    for index in range(3):
        reference_name = ("reference-0.reviewed-v2.json"
                          if sample == "recording-290" and index == 0
                          else f"reference-{index}.reviewed.json")
        reviewed = read_json(HUMAN / sample / reference_name)
        if (reviewed["status"] != "reviewed" or reviewed["coverage"] != "all_notes_in_window"
                or reviewed["unresolved_count"] != 0):
            raise ValueError(f"Incomplete reviewed reference: {sample} window {index}")
        start, end = reviewed["window_seconds"]
        ref = reviewed["notes"]
        est = [n for n in piece["notes"] if start <= n["start"] < end]
        ref_intervals, ref_pitches = arrays(ref)
        est_intervals, est_pitches = arrays(est)
        pairs = [] if not ref or not est else mir_eval.transcription.match_notes(
            ref_intervals, ref_pitches, est_intervals, est_pitches,
            onset_tolerance=0.05, pitch_tolerance=50, offset_ratio=None,
            offset_min_tolerance=0.05)
        window_errors = [abs(ref[i]["start"] - est[j]["start"]) for i, j in pairs]
        window_corrections = sum(
            reviewed["correction_work"].get(key, 0)
            for key in ("add_note", "delete_note", "change_pitch", "move_onset", "change_end", "change_velocity"))
        matched += len(pairs)
        estimated += len(est)
        reference += len(ref)
        errors.extend(window_errors)
        corrections.append(window_corrections)
        per_window.append({
            "window_index": index,
            "window_seconds": [start, end],
            "matched": len(pairs),
            "estimated_notes": len(est),
            "reference_notes": len(ref),
            **prf(len(pairs), len(est), len(ref)),
            "onset_absolute_error": error_summary(window_errors),
            "note_corrections": window_corrections,
        })
    return {
        "sample": sample,
        "backend": backend,
        "matched": matched,
        "estimated_notes": estimated,
        "reference_notes": reference,
        "unmatched_estimate": estimated - matched,
        "unmatched_reference": reference - matched,
        **prf(matched, estimated, reference),
        "onset_absolute_error": error_summary(errors),
        "window_note_corrections": corrections,
        "windows_with_zero_to_two_corrections": sum(value <= 2 for value in corrections),
        "windows": per_window,
    }


def main():
    inputs = read_json(F2B / "inputs" / "inputs.json")
    source_integrity = []
    for item in inputs["samples"]:
        source = Path(item["source"])
        clip = Path(item["clip"])
        source_integrity.append({
            "sample": item["id"],
            "source_sha256_frozen": item["source_sha256"],
            "source_sha256_current": sha256(source),
            "source_unchanged": sha256(source) == item["source_sha256"],
            "clip_sha256_frozen": item["clip_sha256"],
            "clip_sha256_current": sha256(clip),
            "clip_unchanged": sha256(clip) == item["clip_sha256"],
        })
    results = {backend: [score_recording(sample, backend) for sample in SAMPLES]
               for backend in BACKENDS}
    summaries = {}
    for backend, recordings in results.items():
        macro = {field: float(np.mean([row[field] for row in recordings]))
                 for field in ("precision", "recall", "f1")}
        all_errors = []
        for row in recordings:
            for window in row["windows"]:
                # Reconstruct the aggregate distribution from exact matched errors.
                sample = row["sample"]
                index = window["window_index"]
                reference_name = ("reference-0.reviewed-v2.json"
                                  if sample == "recording-290" and index == 0
                                  else f"reference-{index}.reviewed.json")
                reviewed = read_json(HUMAN / sample / reference_name)
                piece = read_json(F2B / f"{sample}-{backend}" / "piece.json")
                start, end = reviewed["window_seconds"]
                ref = reviewed["notes"]
                est = [n for n in piece["notes"] if start <= n["start"] < end]
                a, p = arrays(ref)
                b, q = arrays(est)
                pairs = [] if not ref or not est else mir_eval.transcription.match_notes(
                    a, p, b, q, onset_tolerance=0.05, pitch_tolerance=50,
                    offset_ratio=None, offset_min_tolerance=0.05)
                all_errors.extend(abs(ref[i]["start"] - est[j]["start"]) for i, j in pairs)
        summaries[backend] = {
            "macro": macro,
            "matched_onset_absolute_error": error_summary(all_errors),
            "unmatched_estimate": sum(row["unmatched_estimate"] for row in recordings),
            "unmatched_reference": sum(row["unmatched_reference"] for row in recordings),
            "per_recording_threshold_pass": all(
                row[field] >= 0.75 for row in recordings for field in ("precision", "recall", "f1")),
            "macro_threshold_pass": all(macro[field] >= 0.80 for field in ("precision", "recall", "f1")),
            "median_onset_threshold_pass": error_summary(all_errors)["median_seconds"] <= 0.025,
        }
        summaries[backend]["frozen_metric_thresholds_pass"] = all((
            summaries[backend]["per_recording_threshold_pass"],
            summaries[backend]["macro_threshold_pass"],
            summaries[backend]["median_onset_threshold_pass"],
        ))
    correction_pass = all(
        row["windows_with_zero_to_two_corrections"] >= 2
        for recordings in results.values() for row in recordings)
    output = {
        "schema_version": "v06-f2c-aggregate-3",
        "protocol": "docs/v0.6/REAL_RECORDING_ACCEPTANCE_F2B.md",
        "matching": {
            "library": f"mir_eval {mir_eval.__version__}",
            "one_to_one": True,
            "onset_tolerance_seconds": 0.05,
            "pitch_tolerance_cents": 50,
            "offset_scoring": "not_applicable_offsets_not_human_reviewed",
        },
        "references": {
            "reviewed_windows": 9,
            "total_reference_notes": sum(
                results["transkun"][index]["reference_notes"] for index in range(3)),
            "unresolved_notes": 0,
            "all_started_from_user_confirmed_transkun_candidate": True,
            "corrected_reference": "recording-290 window 0 deletes five user-confirmed extra C5 notes in reviewed v2",
            "warning": "Transkun was not automatically treated as truth; each window was compared with original audio, and later full-review feedback reopened and corrected recording-290 window 0.",
        },
        "source_integrity": source_integrity,
        "source_and_clip_hashes_unchanged": all(
            row["source_unchanged"] and row["clip_unchanged"] for row in source_integrity),
        "results": results,
        "summaries": summaries,
        "correction_work": {
            "windows_with_zero_to_two_corrections": sum(
                row["windows_with_zero_to_two_corrections"] for row in results["transkun"]),
            "required": 8,
            "per_recording_windows_with_zero_to_two": {
                row["sample"]: row["windows_with_zero_to_two_corrections"]
                for row in results["transkun"]
            },
            "each_recording_required": 2,
            "threshold_pass": correction_pass,
            "active_listening_seconds": None,
            "active_listening_time_status": "not_separately_measured; wall elapsed time is preserved per window",
        },
        "user_usability_confirmation": "all_three_confirmed",
        "correction_generation_ab_feedback_adoption_loop": "not_completed",
        "overall_v06_acceptance": "incomplete_required_creation_loop_not_completed",
    }
    target = HUMAN / "aggregate-metrics-v3.json"
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}")
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(target),
        "basic_pitch": summaries["basic-pitch"],
        "transkun": summaries["transkun"],
        "source_hashes_unchanged": output["source_and_clip_hashes_unchanged"],
        "overall": output["overall_v06_acceptance"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
