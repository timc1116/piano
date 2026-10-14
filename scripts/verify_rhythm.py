"""Actual CLI reanalysis and synthetic grid correction, without retranscription."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json, sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = ROOT / "work/0.3-B/trial-1/confirmed/piece.json"
    baseline = ROOT / "work/0.3-B/trial-1/confirmed/revised.mid"
    original = read_json(source)
    fingerprint = sha256(source)

    def cli(name, arguments):
        result = subprocess.run([sys.executable, "-m", "piano_assistant", *map(str, arguments)],
                                cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + ".stdout.log")).write_bytes(result.stdout)
        (out / (name + ".stderr.log")).write_bytes(result.stderr)
        assert result.returncode == 0, result.stderr

    cli("analyze", ["analyze", source, "--out", out / "original-grid"])
    first = read_json(out / "original-grid/analysis.json")
    assert first["segments"][0]["measure"] == 1
    assert first["rhythm"]["note_locations"][0]["location"]["start"]["position"] == {"bar": 1, "beat_in_bar": 1}
    grid = original["time_grid"]
    grid["origin_seconds"] = 0
    write_json(out / "corrected-grid.json", grid)
    cli("correct", ["confirm-grid", source, out / "corrected-grid.json", "--out", out / "corrected"])
    cli("reload", ["analyze", out / "corrected/piece.json", "--out", out / "reloaded"])
    corrected = read_json(out / "corrected/piece.json")
    analysis = read_json(out / "corrected/analysis.json")
    assert analysis["rhythm"]["note_locations"][0]["location"]["start"]["position"] == {"bar": 1, "beat_in_bar": 2}
    assert analysis == read_json(out / "reloaded/analysis.json")
    assert corrected == read_json(out / "reloaded/piece.json")
    for key in ("notes", "pedals", "source", "tempo", "meter", "duration_seconds"):
        assert corrected[key] == original[key]
    midi_hashes = [sha256(baseline)] + [sha256(out / name / "revised.mid") for name in ("original-grid", "corrected", "reloaded")]
    assert len(set(midi_hashes)) == 1
    assert sha256(source) == fingerprint
    assert sum(w["note_onset_count"] for w in analysis["rhythm"]["density_windows"]) == len(original["notes"])
    evidence = {"scope": "saved synthetic 24-note reference; simulated correction, not real-user confirmation",
                "source": str(source), "source_sha256": fingerprint, "source_unchanged": True,
                "events_and_metadata_unchanged": True, "json_reload_equal": True,
                "analysis_reload_equal": True, "midi_sha256": midi_hashes[0], "midi_bytes_equal": True,
                "first_note_position_before": {"bar": 1, "beat_in_bar": 1},
                "first_note_position_after": {"bar": 1, "beat_in_bar": 2},
                "note_count": len(original["notes"]), "density_count_conserved": True,
                "rest_candidate_count": len(analysis["rhythm"]["rest_candidates"])}
    write_json(out / "verification.json", evidence)
    print(out / "verification.json")


if __name__ == "__main__":
    main()
