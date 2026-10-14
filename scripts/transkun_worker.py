"""Transkun-only interpreter entry point; read fixed package weights, save raw evidence."""
from importlib.metadata import version
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.backends.transkun_events import map_events
from piano_assistant.model import new_piece, read_json, sha256, validate_piece, write_json


def main():
    started = time.perf_counter()
    import moduleconf
    import psutil
    import soundfile as sf
    import torch
    import transkun
    request = read_json(sys.argv[1])
    output = Path(request["output_dir"])
    package = Path(transkun.__file__).parent
    weight, config = package / "pretrained/2.0.pt", package / "pretrained/2.0.conf"
    conf = moduleconf.parseFromFile(str(config))["Model"]
    torch.set_num_threads(4)
    model = conf.module.TransKun(conf=conf.config).to("cpu")
    # Only load the checkpoint shipped inside the pinned upstream package, not user files.
    checkpoint = torch.load(str(weight), map_location="cpu", weights_only=False)
    model.load_state_dict(checkpoint.get("best_state_dict", checkpoint.get("state_dict")), strict=True)
    model.eval()
    samples, sr = sf.read(request["decoded"], dtype="float32", always_2d=True)
    if sr != model.fs:
        raise ValueError("Decoder sample rate does not match model")
    with torch.inference_mode():
        events = model.transcribe(torch.from_numpy(samples), discardSecondHalf=False)
    raw = [{"start": float(e.start), "end": float(e.end), "pitch": int(e.pitch), "velocity": int(e.velocity),
            "hasOnset": bool(e.hasOnset), "hasOffset": bool(e.hasOffset)} for e in events]
    write_json(output / "raw-events.json", raw)
    duration = len(samples) / sr
    piece = new_piece(request["source"], {"name": "transkun", "version": version("transkun"), "runtime": "pytorch-cpu",
                      "runtime_version": torch.__version__, "model_sha256": sha256(weight), "config_sha256": sha256(config),
                      "parameters": {"threads": 4, "segment_seconds": model.segmentSizeInSecond,
                                     "hop_seconds": model.segmentHopSizeInSecond, "discard_second_half": False}}, duration)
    map_events(piece, raw)
    info = psutil.Process().memory_info()
    telemetry = {"elapsed_seconds": time.perf_counter() - started, "peak_working_set_bytes": getattr(info, "peak_wset", None),
                 "resident_bytes_at_end": info.rss, "device": "cpu", "python": sys.version, "raw_events": len(raw),
                 "notes": len(piece["notes"]), "pedal_events": len(piece["pedals"]), "weight_bytes": weight.stat().st_size}
    write_json(output / "telemetry.json", telemetry)
    write_json(output / "worker-piece.json", validate_piece(piece))


if __name__ == "__main__":
    main()
