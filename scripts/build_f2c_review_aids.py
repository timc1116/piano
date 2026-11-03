"""Render local model transcriptions for the frozen F2-C human-review windows.

These files are listening aids only. They are never human reference truth.
"""

import hashlib
import json
from pathlib import Path
import subprocess
import wave


ROOT = Path(__file__).resolve().parents[1]
F2B = ROOT / "work" / "real-acceptance-F2-B"
HUMAN = F2B / "human-review"
FLUIDSYNTH = (ROOT / "work/emotion-feasibility/render-tools/fluidsynth/"
              "fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe")
SOUNDFONT = ROOT / "work/emotion-feasibility/render-tools/GeneralUser-GS.sf2"
SAMPLES = ("cs327", "dayongqiaolu-17", "recording-290")
BACKENDS = ("basic-pitch", "transkun")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(midi, wav):
    result = subprocess.run(
        [str(FLUIDSYNTH), "-ni", "-F", str(wav), "-T", "wav", "-O", "s16",
         "-r", "44100", "-g", "0.2", "-R", "0", "-C", "0",
         str(SOUNDFONT), str(midi)],
        capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError("FluidSynth failed: " + result.stderr[-500:])


def clip(source, target, start, end):
    with wave.open(str(source), "rb") as incoming:
        rate = incoming.getframerate()
        first = round(start * rate)
        count = round((end - start) * rate)
        incoming.setpos(min(first, incoming.getnframes()))
        frames = incoming.readframes(count)
        params = incoming.getparams()
    with wave.open(str(target), "wb") as outgoing:
        outgoing.setparams(params)
        outgoing.writeframes(frames)


def main():
    if not FLUIDSYNTH.is_file() or not SOUNDFONT.is_file():
        raise FileNotFoundError("Local FluidSynth or SoundFont is unavailable")
    manifest = {
        "schema_version": "v06-f2c-review-aids-1",
        "warning": "Model renders are listening aids only and are not human reference truth.",
        "network_access": False,
        "items": [],
    }
    for sample in SAMPLES:
        queue = json.loads((HUMAN / sample / "review-queue.json").read_text(encoding="utf-8"))
        for backend in BACKENDS:
            midi = F2B / f"{sample}-{backend}" / "transcription.mid"
            rendered = HUMAN / sample / f"{backend}-full-render.wav"
            render(midi, rendered)
            for index, window in enumerate(queue["windows"]):
                target = HUMAN / sample / f"review-{index}-{backend}-aid.wav"
                clip(rendered, target, window["start"], window["end"])
                manifest["items"].append({
                    "sample": sample,
                    "window_index": index,
                    "window_seconds": [window["start"], window["end"]],
                    "backend": backend,
                    "audio": str(target),
                    "audio_sha256": sha256(target),
                })
            rendered.unlink()
    output = HUMAN / "review-aids-manifest.json"
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": str(output), "items": len(manifest["items"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
