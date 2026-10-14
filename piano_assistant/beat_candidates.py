"""Conservative audio beat evidence, separate from user-confirmed time grids."""

from pathlib import Path

import numpy as np

SAMPLE_RATE = 22050
HOP_LENGTH = 256
POLICY = {
    "minimum_duration_seconds": 4.0,
    "silence_peak": 1e-5,
    "minimum_onsets": 6,
    "minimum_beats": 4,
    "maximum_onset_interval_cv": 0.18,
    "maximum_beat_interval_cv": 0.12,
    "alignment_tolerance_seconds": 0.07,
    "minimum_beat_onset_alignment": 0.75,
    "maximum_constant_grid_residual_seconds": 0.07,
}


def estimate_beats(samples, sample_rate=SAMPLE_RATE):
    """Accept mono decoded audio. Unknown is a successful, evidence-bearing result.

    The interval gate intentionally rejects many mixed rhythms as well as rubato.
    It does not classify free rhythm or certify musical beat level/downbeat.
    """
    import librosa
    y = np.asarray(samples, dtype=float)
    if type(sample_rate) is not int or sample_rate != SAMPLE_RATE:
        raise ValueError("Expected decoded audio at 22050 Hz")
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError("Expected nonempty finite mono audio")
    duration = len(y) / sample_rate
    result = {
        "schema_version": "1", "status": "unknown", "confidence": None,
        "method": {"name": "librosa.beat.beat_track", "librosa_version": librosa.__version__,
                   "policy_version": "1", "sample_rate": sample_rate, "hop_length": HOP_LENGTH,
                   "start_bpm": 120.0, "tightness": 100, "trim": True,
                   "thresholds": dict(POLICY)},
        "duration_seconds": duration, "reasons": [], "candidates": [],
        "evidence": {"onset_seconds": [], "tracked_beat_seconds": [],
                     "tracker_bpm": None, "onset_interval_cv": None,
                     "beat_interval_cv": None, "beat_onset_alignment": None,
                     "constant_grid_max_residual_seconds": None},
        "warnings": ["候选未经用户确认；不能据此量化或修改原始音符。",
                     "半速/倍速、起拍相位、拍号和弱起未确定；confidence 未校准。",
                     "规则偏保守，复杂节奏也可能拒判；拒判不代表没有节拍。"],
    }
    if np.max(np.abs(y)) <= POLICY["silence_peak"]:
        result["reasons"].append("silent_or_near_silent")
        return result
    if duration < POLICY["minimum_duration_seconds"]:
        result["reasons"].append("too_short")
        return result
    envelope = librosa.onset.onset_strength(y=y, sr=sample_rate, hop_length=HOP_LENGTH)
    onsets = librosa.onset.onset_detect(onset_envelope=envelope, sr=sample_rate,
                                       hop_length=HOP_LENGTH, units="time")
    onsets = onsets[(onsets >= 0) & (onsets < duration)]
    evidence = result["evidence"]
    evidence["onset_seconds"] = onsets.tolist()
    if len(onsets) < POLICY["minimum_onsets"]:
        result["reasons"].append("insufficient_onsets")
        return result
    tempo, beats = librosa.beat.beat_track(onset_envelope=envelope, sr=sample_rate,
                                         hop_length=HOP_LENGTH, start_bpm=120.0,
                                         tightness=100, trim=True, units="time")
    bpm = float(np.asarray(tempo).reshape(-1)[0])
    beats = beats[(beats >= 0) & (beats < duration)]
    evidence["tracked_beat_seconds"] = beats.tolist()
    evidence["tracker_bpm"] = bpm if np.isfinite(bpm) and bpm > 0 else None
    if evidence["tracker_bpm"] is None or len(beats) < POLICY["minimum_beats"]:
        result["reasons"].append("insufficient_beats")
        return result
    onset_intervals, beat_intervals = np.diff(onsets), np.diff(beats)
    onset_cv = float(np.std(onset_intervals) / np.mean(onset_intervals))
    beat_cv = float(np.std(beat_intervals) / np.mean(beat_intervals))
    # Search neighboring onsets without allocating a beats x onsets matrix.
    indices = np.searchsorted(onsets, beats)
    left = onsets[np.clip(indices - 1, 0, len(onsets) - 1)]
    right = onsets[np.clip(indices, 0, len(onsets) - 1)]
    distance = np.minimum(np.abs(beats - left), np.abs(beats - right))
    alignment = float(np.mean(distance <= POLICY["alignment_tolerance_seconds"]))
    evidence.update(onset_interval_cv=onset_cv, beat_interval_cv=beat_cv,
                    beat_onset_alignment=alignment)
    period, origin = np.polyfit(np.arange(len(beats)), beats, 1)
    origin = max(0.0, float(origin))
    residual = float(np.max(np.abs(beats - (origin + np.arange(len(beats)) * period))))
    evidence["constant_grid_max_residual_seconds"] = residual
    if residual > POLICY["maximum_constant_grid_residual_seconds"]:
        result["reasons"].append("constant_grid_drift")
    if onset_cv > POLICY["maximum_onset_interval_cv"]:
        result["reasons"].append("irregular_onsets_possible_rubato_or_mixed_rhythm")
    if beat_cv > POLICY["maximum_beat_interval_cv"]:
        result["reasons"].append("unstable_beat_intervals")
    if alignment < POLICY["minimum_beat_onset_alignment"]:
        result["reasons"].append("weak_beat_onset_alignment")
    if result["reasons"]:
        return result
    result["status"] = "candidate"
    # A linear fit avoids long-term drift caused by frame-quantized tracker BPM.
    fitted_bpm = float(60 / period)
    for label, factor in (("half", 0.5), ("tracked", 1.0), ("double", 2.0)):
        result["candidates"].append({
            "id": label, "relative_pulse_rate": factor,
            "grid_draft": {"version": "1", "status": "candidate",
                           "origin_seconds": origin,
                           "tempo_map": [{"beat": 0, "bpm": fitted_bpm * factor}],
                           "meter_map": [], "pickup_quarters": 0},
        })
    result["warnings"].append("三个速度假设共享暂定原点，未穷举相位；半速可相差一个原跟踪拍。")
    return result


def candidate_report(result):
    lines = ["# 节拍与速度候选", "", "状态：" + result["status"], "",
             "拒判原因：" + (", ".join(result["reasons"]) or "无；仍需用户核对"), ""]
    for candidate in result["candidates"]:
        draft = candidate["grid_draft"]
        lines.append("- {}：{:.3f} BPM，暂定原点 {:.3f} 秒".format(
            candidate["id"], draft["tempo_map"][0]["bpm"], draft["origin_seconds"]))
    lines += ["", *result["warnings"], "",
              "请先试听核对速度、起拍、拍号和弱起。将选定 grid_draft 单独另存配置，",
              "按用户意见修改；只有明确确认后才将 status 改为 user_confirmed，",
              "再用 confirm-grid <piece.json> <配置.json> --out <新目录>。",
              "未知时也可由用户提供完整配置；不要把本报告整体传给 confirm-grid。",
              "确认的音频与作品须为同一录音、相同起点；本命令不绑定或修改作品。", ""]
    return "\n".join(lines)


def estimate_grid_file(source, output):
    from .audio import decode_audio
    from .model import sha256, write_json
    import soundfile as sf
    source, output = Path(source), Path(output)
    if not source.is_file() or source.suffix.lower() in (".json", ".mid", ".midi"):
        raise ValueError("estimate-grid requires an audio file")
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        fingerprint = sha256(source)
        decoded = output / "decoded.wav"
        decode_audio(source, decoded, sample_rate=SAMPLE_RATE)
        samples, sr = sf.read(str(decoded), dtype="float32")
        result = estimate_beats(samples, sr)
        if sha256(source) != fingerprint:
            raise ValueError("Source changed during estimation")
        result["source"] = {"path": str(source.resolve()), "sha256": fingerprint}
        write_json(output / "beat_candidates.json", result)
        (output / "report.md").write_text(candidate_report(result), encoding="utf-8")
        write_json(output / "status.json", {"state": "complete", "stage": "beat_candidates",
                                            "estimate_status": result["status"]})
        return {"output": str(output.resolve()), "estimate_status": result["status"],
                "candidates": len(result["candidates"])}
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
