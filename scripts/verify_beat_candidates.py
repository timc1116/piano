"""Save real CLI evidence on deterministic synthetic pulses; no transcription."""

import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import new_piece, read_json, sha256, write_json
from piano_assistant.midi_io import export_midi


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    output = Path(args.out).resolve()
    output.mkdir(parents=True, exist_ok=False)
    sr = 22050
    cases = {
        "stable": (0.5 + np.arange(24) * 0.5, "candidate"),
        "changing": (np.r_[0.5, 0.5 + np.cumsum([0.5] * 10 + [0.8] * 10)], "unknown"),
        "free": (np.r_[0.5, 0.5 + np.cumsum([0.21, 1.3, 0.38, 0.89, 1.61, 0.27,
                                            0.52, 1.2, 0.33, 1.73, 0.41])], "unknown"),
        "silence": (np.array([]), "unknown"),
    }
    evidence = {"scope": "synthetic pulses; not real-piano accuracy", "cases": {}}

    def cli(name, arguments, expected=0):
        run = subprocess.run([sys.executable, "-m", "piano_assistant", *arguments],
                             cwd=ROOT, capture_output=True, timeout=120)
        (output / (name + ".stdout.log")).write_bytes(run.stdout)
        (output / (name + ".stderr.log")).write_bytes(run.stderr)
        assert run.returncode == expected, run.stderr

    for name, (times, expected) in cases.items():
        duration = float(times[-1] + 1) if times.size else 6
        y = np.zeros(int(duration * sr), dtype=np.float32)
        t = np.arange(int(0.09 * sr)) / sr
        tone = 0.7 * np.sin(2 * np.pi * 880 * t) * np.exp(-60 * t)
        for onset in times:
            start = int(onset * sr)
            y[start:start + len(tone)] += tone
        audio = output / (name + ".wav")
        sf.write(audio, y, sr)
        fingerprint = sha256(audio)
        cli(name, ["estimate-grid", str(audio), "--out", str(output / name)])
        result = read_json(output / name / "beat_candidates.json")
        assert result["status"] == expected
        assert sha256(audio) == fingerprint == result["source"]["sha256"]
        evidence["cases"][name] = {"status": result["status"], "reasons": result["reasons"],
                                    "audio_sha256": fingerprint, "source_unchanged": True,
                                    "reference_onset_seconds": times.tolist(),
                                    "diagnostics": result["evidence"]}
    audio = output / "stable.wav"
    times = cases["stable"][0]
    piece = new_piece(audio, {"name": "synthetic-reference"}, float(times[-1] + 1))
    piece["notes"] = [{"id": "n%06d" % i, "pitch": 81, "velocity": 80,
                       "start": float(t), "end": float(t + 0.09), "confidence": None,
                       "activation_score": None, "track": 0, "program": 0}
                      for i, t in enumerate(times)]
    source = output / "reference-piece.json"
    write_json(source, piece)
    source_hash = sha256(source)
    export_midi(piece, output / "baseline.mid")
    candidates = read_json(output / "stable/beat_candidates.json")
    draft = copy.deepcopy(candidates["candidates"][1]["grid_draft"])
    write_json(output / "unconfirmed.json", draft)
    cli("reject-unconfirmed", ["confirm-grid", str(source), str(output / "unconfirmed.json"),
                               "--out", str(output / "must-not-exist")], expected=1)
    assert not (output / "must-not-exist").exists()
    # Simulated user correction from known synthetic reference, not a real user's confirmation.
    draft.update(status="user_confirmed", origin_seconds=0.5,
                 tempo_map=[{"beat": 0, "bpm": 120}],
                 meter_map=[{"bar": 1, "numerator": 4, "denominator": 4}])
    write_json(output / "corrected-grid.json", draft)
    cli("confirm", ["confirm-grid", str(source), str(output / "corrected-grid.json"),
                    "--out", str(output / "confirmed")])
    cli("reload", ["analyze", str(output / "confirmed/piece.json"), "--out", str(output / "reloaded")])
    confirmed = read_json(output / "confirmed/piece.json")
    for key in ("notes", "pedals", "source", "tempo", "meter", "duration_seconds"):
        assert confirmed[key] == piece[key]
    assert sha256(source) == source_hash
    assert confirmed == read_json(output / "reloaded/piece.json")
    assert confirmed["time_grid"] == draft
    assert sha256(output / "baseline.mid") == sha256(output / "confirmed/revised.mid") == sha256(output / "reloaded/revised.mid")
    evidence["correction"] = {"simulated_user_on_synthetic_reference": True,
                              "unconfirmed_rejected": True, "source_unchanged": True,
                              "events_unchanged": True, "json_reload_equal": True,
                              "midi_bytes_equal": True, "notes": len(piece["notes"])}
    write_json(output / "verification.json", evidence)
    print(json.dumps({"output": str(output), "cases": {k: v["status"] for k, v in evidence["cases"].items()},
                      "correction": evidence["correction"]}))


if __name__ == "__main__":
    main()
