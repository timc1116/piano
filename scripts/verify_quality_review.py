"""Re-analyze saved C evidence without model inference or overwriting sources."""

import argparse
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.model import read_json, sha256, write_json
from piano_assistant.pipeline import run_analysis


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("comparison", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--audio-smoke-root", type=Path)
    args = parser.parse_args()
    sources = sorted(args.comparison.glob("*/piece.json"))
    if len(sources) != 22:
        raise ValueError("Expected all 22 saved comparison pieces")
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    for source in sources:
        before = sha256(source)
        original = read_json(source)
        out = args.out / source.parent.name
        run_analysis(source, out)
        assert sha256(source) == before
        assert read_json(out / "piece.json") == original
        assert sha256(out / "transcription.mid") == sha256(source.parent / "transcription.mid")
        analysis = read_json(out / "analysis.json")
        ids = {n["id"] for n in original["notes"]}
        for flag in analysis["review_flags"]:
            assert set(flag["note_ids"]).issubset(ids)
            assert 0 <= flag["start"] <= flag["end"] <= original["duration_seconds"]
            assert flag["confidence"] is None and flag["evidence"]
        assert analysis["quality_review"]["eligible_note_count"] == len(ids)
        rows.append({"sample": source.parent.name, "source_sha256": before,
                     "notes": len(ids), "flags": dict(Counter(f["kind"] for f in analysis["review_flags"])),
                     "piece_unchanged": True, "midi_bytes_unchanged": True})
    result = {"status": "passed", "pieces_checked": len(rows), "rules_version": "0.2-D.1",
              "rules_sha256": sha256(ROOT / "piano_assistant/quality.py"),
              "accuracy": "not evaluated; heuristic flags are not error labels", "results": rows}
    if args.audio_smoke_root:
        result["audio_smoke"] = []
        for folder, backend in [("default-audio-1", "basic-pitch"), ("transkun-audio-1", "transkun")]:
            out = args.audio_smoke_root / folder
            actual = read_json(out / "piece.json")
            baseline = args.comparison / ("block_chords--" + backend)
            original = read_json(baseline / "piece.json")
            assert actual["engine"]["name"] == backend
            assert actual["notes"] == original["notes"] and actual["pedals"] == original["pedals"]
            assert sha256(out / "transcription.mid") == sha256(baseline / "transcription.mid")
            assert read_json(out / "status.json")["state"] == "complete"
            assert read_json(out / "analysis.json")["quality_review"]["rules_version"] == "0.2-D.1"
            result["audio_smoke"].append({"folder": folder, "backend": backend, "notes": len(actual["notes"]),
                                          "notes_pedals_and_midi_unchanged_from_C": True})
    write_json(args.out / "verification.json", result)
    print("Verified %d pieces, note references, immutable source/representation and identical MIDI bytes" % len(rows))


if __name__ == "__main__":
    main()
