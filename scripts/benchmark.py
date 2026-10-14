"""End-to-end synthetic benchmark; report scores, never label it real-piano accuracy."""

import argparse
import json
from pathlib import Path
import sys
import time

import mir_eval
import numpy as np
import pretty_midi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant.model import read_json, write_json
from piano_assistant.pipeline import run_analysis


def metrics(reference, estimate):
    def arrays(notes):
        return (np.array([[n.start, n.end] for n in notes], dtype=float).reshape((-1, 2)),
                np.array([pretty_midi.note_number_to_hz(n.pitch) for n in notes]))
    ref = [n for i in pretty_midi.PrettyMIDI(str(reference)).instruments for n in i.notes]
    est = [n for i in pretty_midi.PrettyMIDI(str(estimate)).instruments for n in i.notes]
    a, p = arrays(ref)
    b, q = arrays(est)
    precision, recall, f1, _ = mir_eval.transcription.precision_recall_f1_overlap(a, p, b, q, onset_tolerance=0.05, offset_ratio=None)
    return {"reference_notes": len(ref), "estimated_notes": len(est), "onset_precision": precision,
            "onset_recall": recall, "onset_f1": f1, "offset_metrics": "not comparable: synthesized decay differs from key release"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="work/benchmark")
    parser.add_argument("--cases", nargs="*")
    args = parser.parse_args()
    root = Path("examples/fixtures")
    destination = Path(args.out)
    destination.mkdir(parents=True, exist_ok=False)
    names = args.cases or read_json(root / "manifest.json")["cases"]
    results = []
    for name in names:
        started = time.perf_counter()
        output = destination / name
        run_analysis(root / (name + ".wav"), output)
        result = {"case": name, "seconds": round(time.perf_counter() - started, 2),
                  **metrics(root / (name + ".mid"), output / "transcription.mid")}
        results.append(result)
        print(json.dumps(result), flush=True)
        write_json(destination / "metrics.json", {"kind": "synthetic only", "onset_tolerance_seconds": 0.05,
                   "pitch_tolerance_cents": 50, "cases": results})


if __name__ == "__main__":
    main()
