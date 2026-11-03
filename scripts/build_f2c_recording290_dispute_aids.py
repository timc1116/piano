"""Build focused local listening aids for the reopened recording-290 review."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import soundfile as sf


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.midi_io import export_midi


F2B = ROOT / "work" / "real-acceptance-F2-B"
OUT = F2B / "human-review" / "recording-290" / "dispute-2"
FLUIDSYNTH = (ROOT / "work/emotion-feasibility/render-tools/fluidsynth/"
              "fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe")
SOUNDFONT = ROOT / "work/emotion-feasibility/render-tools/GeneralUser-GS.sf2"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(midi, wav):
    result = subprocess.run(
        [str(FLUIDSYNTH), "-ni", "-F", str(wav), "-T", "wav", "-O", "s16",
         "-r", "44100", "-g", "0.2", "-R", "0", "-C", "0",
         str(SOUNDFONT), str(midi)],
        capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(result.stderr[-500:])


def clip(source, target, start, end):
    audio, rate = sf.read(str(source), always_2d=True)
    frames = audio[round(start * rate):round(end * rate)]
    sf.write(str(target), frames, rate, subtype="PCM_16")


def main():
    if OUT.exists():
        raise FileExistsError(f"Refusing to overwrite focused review evidence: {OUT}")
    OUT.mkdir(parents=True)
    piece = json.loads((F2B / "recording-290-transkun/piece.json").read_text(encoding="utf-8"))
    removed = [n for n in piece["notes"] if n["pitch"] == 72 and n["start"] < 9.0]
    variant = dict(piece)
    variant["notes"] = [n for n in piece["notes"] if n not in removed]
    midi = OUT / "transkun-without-five-opening-c5.mid"
    rendered = OUT / "transkun-without-five-opening-c5-full.wav"
    export_midi(variant, midi)
    render(midi, rendered)

    original = F2B / "inputs/recording-290-clip.wav"
    transkun = F2B / "human-review/recording-290/transkun-full-review.wav"
    files = {
        "opening-original.wav": (original, 3.5, 9.5),
        "opening-transkun.wav": (transkun, 3.5, 9.5),
        "opening-transkun-without-five-c5.wav": (rendered, 3.5, 9.5),
        "ending-original.wav": (original, 40.0, 45.0),
        "ending-transkun.wav": (transkun, 40.0, 45.0),
    }
    manifest_files = []
    for name, (source, start, end) in files.items():
        target = OUT / name
        clip(source, target, start, end)
        manifest_files.append({
            "name": name,
            "path": str(target),
            "parent_seconds": [start, end],
            "sha256": sha256(target),
        })
    manifest = {
        "schema_version": "v06-f2c-recording290-dispute-aids-1",
        "purpose": "Resolve later user feedback that invalidated the prior opening-window review and full-recording usability decision.",
        "network_access": False,
        "removed_hypothesis_only_not_reference_truth": [
            {"candidate_note_id": n["id"], "pitch": n["pitch"], "start": n["start"], "end": n["end"]}
            for n in removed
        ],
        "files": manifest_files,
        "warning": "The five-note removal is a listening hypothesis only. User confirmation is required before changing the reference.",
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "removed": len(removed), "files": len(files)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
