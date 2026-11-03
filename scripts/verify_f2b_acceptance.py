"""Verify F2-B artifacts without repeating local model inference."""
from pathlib import Path
import sys

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.midi_io import import_midi
from piano_assistant.model import read_json, sha256, write_json
from scripts.reference_metrics import score


def main():
    root = ROOT / "work/real-acceptance-F2-B"
    checks = []

    def check(name, condition):
        checks.append({"name": name, "passed": bool(condition)})
        if not condition:
            raise AssertionError(name)

    inputs = read_json(root / "inputs/inputs.json")
    check("three-independent-source-records", len(inputs["samples"]) == 3
          and len({row["source_sha256"] for row in inputs["samples"]}) == 3)
    for row in inputs["samples"]:
        sample = row["id"]
        check(sample + ":source", sha256(row["source"]) == row["source_sha256"])
        check(sample + ":clip", sha256(row["clip"]) == row["clip_sha256"])
        check(sample + ":duration", 30 <= row["end_seconds"] - row["start_seconds"] <= 60)
        for backend in ("basic-pitch", "transkun"):
            path = root / (sample + "-" + backend)
            result = read_json(path / "baseline.json")
            piece = read_json(path / "piece.json")
            midi = import_midi(path / "transcription.mid")
            check(path.name + ":complete", result["state"] == "complete")
            check(path.name + ":source-unchanged", result["source_unchanged"] is True)
            check(path.name + ":clip-unchanged", result["clip_unchanged"] is True)
            check(path.name + ":piece-binding", piece["source"]["sha256"] == row["clip_sha256"])
            check(path.name + ":piece-hash", sha256(path / "piece.json") == result["piece_sha256"])
            check(path.name + ":midi-hash", sha256(path / "transcription.mid") == result["midi_sha256"])
            check(path.name + ":roundtrip", result["midi_roundtrip"]["pitch_velocity_track_equal"]
                  and result["midi_roundtrip"]["max_time_error_seconds"] < .000261)
            a, b = piece["pedals"], midi["pedals"]
            check(path.name + ":pedal-roundtrip", len(a) == len(b) and all(
                x["value"] == y["value"] and x.get("track", 0) == y.get("track", 0)
                and abs(x["time"] - y["time"]) < .000261 for x, y in zip(a, b)))
            check(path.name + ":accuracy-not-invented", result["accuracy"] is None
                  and result["accuracy_status"] == "not_measured_no_reviewed_reference")

        queue = read_json(root / "human-review" / sample / "review-queue.json")
        check(sample + ":three-review-windows", len(queue["windows"]) == 3)
        previous = []
        samples, rate = sf.read(row["clip"], dtype="float32")
        for index, window in enumerate(queue["windows"]):
            check(sample + ":window-disjoint-" + str(index), all(
                window["end"] <= old["start"] or old["end"] <= window["start"]
                for old in previous))
            previous.append(window)
            snippet, snippet_rate = sf.read(window["audio"], dtype="float32")
            expected = samples[round(window["start"] * rate):round(window["end"] * rate)]
            check(sample + ":snippet-" + str(index), snippet_rate == rate
                  and np.array_equal(snippet, expected))
            draft = read_json(root / "human-review" / sample /
                              ("reference-%d.draft.json" % index))
            rejected = False
            try:
                score(draft, read_json(root / (sample + "-basic-pitch") / "piece.json"))
            except ValueError:
                rejected = True
            check(sample + ":draft-rejected-" + str(index), rejected)

    result = {
        "state": "passed",
        "check_count": len(checks),
        "checks": checks,
        "accuracy": "not_measured_pending_complete_human_references",
        "clean_machine_acceptance": False,
        "network_access": False,
        "notes": "Artifact integrity only; no transcription-accuracy or music-value claim.",
    }
    write_json(root / "verification.json", result)
    print("%d F2-B integrity checks passed" % len(checks))


if __name__ == "__main__":
    main()
