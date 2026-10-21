"""Archive existing real transcriptions without running inference or human review."""

import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.model import read_json, sha256, write_json


def run(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "running", "accuracy": "not_measured", "human_corrections": "not_performed",
              "inference": "not_rerun", "samples": []}
    write_json(output / "verification.json", report)
    try:
        for sample in read_json(ROOT / "work/v0.6-stage2/inputs/inputs.json")["samples"]:
            start = time.perf_counter()
            # Transkun selected to exercise CC64 storage, not as an accuracy winner.
            baseline = ROOT / "work/v0.6-stage2" / (sample["id"] + "-transkun")
            piece_path, midi_path = baseline / "piece.json", baseline / "transcription.mid"
            sources = [Path(sample["source"]), Path(sample["clip"]), piece_path, midi_path]
            before = {str(p): sha256(p) for p in sources}
            folder = output / sample["id"]
            folder.mkdir()
            project = folder / "recording.piano"
            binding = {"recording_sha256": sample["source_sha256"], "input_sha256": sample["clip_sha256"],
                       "start_seconds": sample["start_seconds"], "end_seconds": sample["end_seconds"]}
            initial = store.create_project(project, *sources, binding)
            create_seconds = time.perf_counter() - start
            piece = store.read_version(project)
            note = piece["notes"][0]
            plan = {"version": "1", "kind": "transcription_correction", "source": source_reference(piece),
                    "operations": [{"op": "update", "note_id": note["id"],
                                    "set": {"velocity": note["velocity"] + (1 if note["velocity"] < 127 else -1)},
                                    "reason": "Mechanical persistence test only; not an audible correction or reviewed reference"}]}
            write_json(folder / "diagnostic-plan.json", plan)
            corrected = store.correct_project(project, plan, 0)
            store.export_version(project, folder / "diagnostic-export")
            store._verify_midi(store.read_version(project), folder / "diagnostic-export/version.mid")
            store.restore_project(project, "original", 1)
            # Move the archive itself. Source-removal behavior is covered by synthetic tests.
            relocated = folder / "reopened.piano"
            project.rename(relocated)
            final = store.inspect_project(relocated)
            store.export_version(relocated, folder / "initial-export")
            store.export_asset(relocated, "recording", folder / Path(sample["source"]).name)
            store.export_asset(relocated, "initial_piece", folder / "initial-exact.json")
            checks = {
                "external_sources_unchanged": before == {str(p): sha256(p) for p in sources},
                "assets_unchanged": initial["assets"] == final["assets"],
                "initial_version_unchanged": initial["versions"][0] == final["versions"][0],
                "original_head_restored": final["head"] == "original" and final["revision"] == 2,
                "history_retained": len(final["history"]) == 3 and len(final["versions"]) == 2,
                "initial_piece_semantics_exact": store.read_version(relocated) == read_json(piece_path),
                "initial_piece_bytes_exact": sha256(folder / "initial-exact.json") == before[str(piece_path)],
                "initial_midi_bytes_exact": sha256(folder / "initial-export/version.mid") == before[str(midi_path)],
                "recording_bytes_exact": sha256(folder / Path(sample["source"]).name) == sample["source_sha256"],
                "one_mechanical_change": len(corrected["comparison"]["changes"]) == 1,
                "not_marked_reviewed": final["review_status"] == "not_verified",
            }
            if not all(checks.values()):
                raise AssertionError(checks)
            write_json(folder / "project-status.json", final)
            report["samples"].append({"sample": sample["id"], "backend": "transkun", "checks": checks,
                                      "archive_create_seconds": create_seconds,
                                      "verification_total_seconds": time.perf_counter() - start,
                                      "archive_bytes": relocated.stat().st_size,
                                      "notes": len(piece["notes"]), "cc64": len(piece["pedals"]),
                                      "source_hashes": before})
        report["status"] = "passed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        write_json(output / "verification.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = run(args.out)
    print(result["status"], sum(len(s["checks"]) for s in result["samples"]), "checks")
