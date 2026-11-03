"""Mechanical QA for the ACE-Step continuation benchmark."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "work" / "open-model-continuation-benchmark"
SOURCE = BENCH / "input" / "unnamed-prefix-43.9s.wav"
FULL = BENCH / "ace-step" / "ACE-Step-full-original-plus-continuation.wav"
CONT = BENCH / "ace-step" / "ACE-Step-continuation-only-60s.wav"
TRANSITION = BENCH / "ace-step" / "ACE-Step-transition-window-38.9-53.9s.wav"
BOUNDARY_SECONDS = 43.9


def as_2d(audio: np.ndarray) -> np.ndarray:
    return audio[:, None] if audio.ndim == 1 else audio


def rms(audio: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))


def dbfs(value: float) -> float:
    return float(20.0 * np.log10(max(value, 1e-12)))


def duration(path: Path) -> float:
    info = sf.info(path)
    return float(info.frames / info.samplerate)


def main() -> None:
    source, source_sr = sf.read(SOURCE, always_2d=True, dtype="float32")
    full, full_sr = sf.read(FULL, always_2d=True, dtype="float32")
    continuation, continuation_sr = sf.read(CONT, always_2d=True, dtype="float32")

    if source_sr != full_sr:
        source = resample_poly(source, full_sr, source_sr, axis=0).astype(np.float32)

    boundary = round(BOUNDARY_SECONDS * full_sr)
    prefix = full[:boundary]
    source = source[: len(prefix)]
    channels = min(prefix.shape[1], source.shape[1])
    prefix = prefix[:, :channels]
    source = source[:, :channels]

    source_flat = source.reshape(-1).astype(np.float64)
    prefix_flat = prefix.reshape(-1).astype(np.float64)
    gain = float(np.dot(source_flat, prefix_flat) / max(np.dot(source_flat, source_flat), 1e-12))
    residual = prefix_flat - gain * source_flat
    correlation = float(np.corrcoef(source_flat, prefix_flat)[0, 1])
    normalized_rmse = float(rms(residual) / max(rms(prefix_flat), 1e-12))

    half_second = round(0.5 * full_sr)
    pre = full[boundary - half_second : boundary]
    post = full[boundary : boundary + half_second]
    boundary_jump = float(np.max(np.abs(full[boundary] - full[boundary - 1])))
    nearby = full[boundary - full_sr : boundary + full_sr]
    nearby_diffs = np.abs(np.diff(nearby, axis=0)).reshape(-1)
    nearby_p999 = float(np.percentile(nearby_diffs, 99.9))

    frame = round(0.02 * continuation_sr)
    frame_count = len(continuation) // frame
    frames = continuation[: frame_count * frame].reshape(frame_count, frame, -1)
    frame_rms = np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=(1, 2)))
    nonsilent_fraction = float(np.mean(frame_rms > 10 ** (-60 / 20)))

    fade = round(1.5 * continuation_sr)
    before_fade = continuation[-2 * fade : -fade]
    final_fade = continuation[-fade:]

    report = {
        "files": {
            "source_prefix": str(SOURCE.resolve()),
            "full": str(FULL.resolve()),
            "continuation_only": str(CONT.resolve()),
            "transition_window": str(TRANSITION.resolve()),
        },
        "sample_rates_hz": {
            "source": source_sr,
            "generated": full_sr,
            "continuation": continuation_sr,
        },
        "durations_seconds": {
            "source_prefix": duration(SOURCE),
            "full": duration(FULL),
            "continuation_only": duration(CONT),
            "transition_window": duration(TRANSITION),
        },
        "preserved_prefix": {
            "correlation_after_resampling": correlation,
            "optimal_gain": gain,
            "normalized_rmse_after_gain": normalized_rmse,
        },
        "boundary_at_43_9_seconds": {
            "pre_0_5s_rms_dbfs": dbfs(rms(pre)),
            "post_0_5s_rms_dbfs": dbfs(rms(post)),
            "single_sample_jump": boundary_jump,
            "nearby_first_difference_p99_9": nearby_p999,
            "jump_over_nearby_p99_9": float(boundary_jump / max(nearby_p999, 1e-12)),
        },
        "continuation": {
            "rms_dbfs": dbfs(rms(continuation)),
            "peak_dbfs": dbfs(float(np.max(np.abs(continuation)))),
            "nonsilent_20ms_frame_fraction_above_minus_60dbfs": nonsilent_fraction,
            "pre_fade_1_5s_rms_dbfs": dbfs(rms(before_fade)),
            "final_1_5s_rms_dbfs": dbfs(rms(final_fade)),
        },
    }

    output = BENCH / "analysis.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
