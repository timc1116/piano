"""Conservative audio beat evidence, separate from user-confirmed time grids.

This module estimates a listening hypothesis, not a trusted notation fact.
Tracker pulses, onset regularity, grid residual, and metric contrast are kept
as separate evidence fields so ambiguity can be exposed instead of converted
into an authoritative tempo or meter.  Every returned meter mapping remains
an unconfirmed candidate until an explicit review path adopts it.
"""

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
    "minimum_metric_pulses": 8,
    "metric_salience_window_seconds": 0.06,
    "minimum_metric_contrast": 0.08,
}

METER_LEVELS = (
    # Each hypothesis specifies the visual meter and the quarter-note duration
    # represented by one detected pulse.  The tuple is finite by design:
    # the tracker proposes interpretations, rather than learning arbitrary meters.
    (3, 4, 3, 1.0),
    (3, 8, 3, 0.5),
    (6, 8, 2, 1.5),
    (6, 4, 6, 1.0),
    (2, 4, 2, 1.0),
    (4, 4, 4, 1.0),
)


def _pulse_salience(envelope, pulse_times, sample_rate):
    """Sample onset strength around fitted pulses without claiming loudness."""
    radius = max(1, int(round(POLICY["metric_salience_window_seconds"]
                              * sample_rate / HOP_LENGTH)))
    values = []
    for seconds in pulse_times:
        center = int(round(seconds * sample_rate / HOP_LENGTH))
        left, right = max(0, center-radius), min(len(envelope), center+radius+1)
        values.append(float(np.max(envelope[left:right])) if right > left else 0.0)
    values = np.asarray(values, dtype=float)
    peak = float(np.max(values)) if len(values) else 0.0
    return values / peak if peak > 0 else values


def _performance_tempo_map(pulse_times, quarter_notes_per_pulse):
    """Encode tracked timing without quantizing or hiding performed rubato."""
    intervals = np.diff(pulse_times)
    return [dict(beat=float(index * quarter_notes_per_pulse),
                 bpm=float(60 * quarter_notes_per_pulse / interval))
            for index, interval in enumerate(intervals)]


def _metric_rows(envelope, pulse_times, quarter_bpm, sample_rate, performance_timing=False):
    """Rank fixed meter hypotheses using downbeat-pulse salience contrast.

    A row is a complete grid hypothesis, not a classification: it carries its
    phase, tempo/meter maps, pickup estimate, and evidence counts together.
    Candidates within 0.03 evidence-score points are retained as alternatives.
    """
    pulse_times = np.asarray(pulse_times, dtype=float)
    if len(pulse_times) < POLICY["minimum_metric_pulses"]:
        return dict(status="insufficient_metric_pulses", pulse_seconds=pulse_times.tolist(),
                    pulse_salience=[], hypotheses=[], preferred_hypothesis_ids=[])
    origin = float(pulse_times[0])
    salience = _pulse_salience(envelope, pulse_times, sample_rate)
    rows = []
    for numerator, denominator, pulses_per_bar, quarters_per_pulse in METER_LEVELS:
        best = None
        for phase in range(pulses_per_bar):
            indices = np.arange(len(pulse_times))
            down = indices % pulses_per_bar == phase
            if int(np.sum(down)) < 2 or int(np.sum(~down)) < 2:
                continue
            down_mean = float(np.mean(salience[down]))
            other_mean = float(np.mean(salience[~down]))
            score = (down_mean - other_mean) / max(1e-9, float(np.mean(salience)))
            tempo_map = (_performance_tempo_map(pulse_times, quarters_per_pulse)
                         if performance_timing else
                         [dict(beat=0, bpm=float(quarter_bpm * quarters_per_pulse))])
            representative = float(np.median([point['bpm'] for point in tempo_map]))
            row = dict(
                id="%d-%d-phase-%d" % (numerator, denominator, phase),
                meter=dict(numerator=numerator, denominator=denominator),
                detected_pulses_per_bar=pulses_per_bar,
                detected_pulse_quarters=quarters_per_pulse,
                downbeat_phase_pulses=phase,
                representative_bpm=representative,
                evidence_score=score,
                evidence=dict(downbeat_salience_mean=down_mean,
                              other_pulse_salience_mean=other_mean,
                              downbeat_count=int(np.sum(down)), pulse_count=len(pulse_times)),
                grid_draft=dict(version="1", status="candidate", origin_seconds=float(origin),
                    tempo_map=tempo_map,
                    meter_map=[dict(bar=1, numerator=numerator, denominator=denominator)],
                    pickup_quarters=float(phase * quarters_per_pulse)))
            if best is None or (row["evidence_score"], -phase) > (best["evidence_score"], -best["downbeat_phase_pulses"]):
                best = row
        if best:
            rows.append(best)
    rows.sort(key=lambda r: (-r["evidence_score"], r["meter"]["numerator"],
                            r["meter"]["denominator"], r["downbeat_phase_pulses"]))
    top = rows[0]["evidence_score"] if rows else 0.0
    preferred = [r["id"] for r in rows if top-r["evidence_score"] <= 0.03]
    status = ("ranked_alternatives" if rows and top >= POLICY["minimum_metric_contrast"]
              else "ambiguous")
    return dict(status=status, pulse_seconds=pulse_times.tolist(),
                pulse_salience=salience.tolist(), hypotheses=rows,
                preferred_hypothesis_ids=preferred)


def _meter_hypotheses(envelope, duration, pulse_period, origin, pulse_bpm, sample_rate):
    pulse_times = np.arange(origin, duration, pulse_period)
    return _metric_rows(envelope, pulse_times, pulse_bpm, sample_rate)


def _exploratory_metric_candidates(envelope, beats, sample_rate):
    """Rank meter over tracker pulses even when a constant grid drifts."""
    alternatives = []
    for label, factor in (("half", .5), ("tracked", 1.), ("double", 2.)):
        if factor == .5:
            pulses = beats[::2]
        elif factor == 2:
            mids = (beats[:-1] + beats[1:]) / 2
            pulses = np.sort(np.r_[beats, mids])
        else:
            pulses = beats
        if len(pulses) < 2:
            continue
        pulse_bpm = float(60 / np.median(np.diff(pulses)))
        alternatives.append(dict(
            id=label, relative_pulse_rate=factor,
            metric_analysis=_metric_rows(envelope, pulses, pulse_bpm, sample_rate,
                                         performance_timing=True)))
    return alternatives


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
        "exploratory_candidates": [],
        "evidence": {"onset_seconds": [], "tracked_beat_seconds": [],
                     "tracker_bpm": None, "onset_interval_cv": None,
                     "beat_interval_cv": None, "beat_onset_alignment": None,
                     "constant_grid_max_residual_seconds": None},
        "warnings": ["候选未经用户确认；不能据此量化或修改原始音符。",
                     "半速/倍速、拍号、第一拍和弱起都是替代解释；confidence 未校准。",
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
        # If beat tracking itself is stable and aligned, preserve the refusal
        # of a constant grid but still expose performance-following meter
        # alternatives for listening. They remain explicitly exploratory.
        if (beat_cv <= POLICY["maximum_beat_interval_cv"]
                and alignment >= POLICY["minimum_beat_onset_alignment"]):
            result["exploratory_candidates"] = _exploratory_metric_candidates(
                envelope, beats, sample_rate)
            result["warnings"].append(
                "固定网格因速度伸缩或混合节奏被拒绝；另列跟随演奏拍点的探索候选，仅供试听确认。")
        return result
    result["status"] = "candidate"
    # A linear fit avoids long-term drift caused by frame-quantized tracker BPM.
    fitted_bpm = float(60 / period)
    for label, factor in (("half", 0.5), ("tracked", 1.0), ("double", 2.0)):
        pulse_period = period / factor
        metric = _meter_hypotheses(envelope, duration, pulse_period, origin,
                                   fitted_bpm * factor, sample_rate)
        result["candidates"].append({
            "id": label, "relative_pulse_rate": factor,
            "grid_draft": {"version": "1", "status": "candidate",
                           "origin_seconds": origin,
                           "tempo_map": [{"beat": 0, "bpm": fitted_bpm * factor}],
                           "meter_map": [], "pickup_quarters": 0},
            "metric_analysis": metric,
        })
    result["warnings"].append("拍号分母和复合拍层级可能仅凭起音强度无法区分；并列候选须试听确认。")
    return result


def candidate_report(result):
    lines = ["# 节拍与速度候选", "", "状态：" + result["status"], "",
             "拒判原因：" + (", ".join(result["reasons"]) or "无；仍需用户核对"), ""]
    for candidate in result["candidates"]:
        draft = candidate["grid_draft"]
        lines.append("- {}：{:.3f} BPM，暂定原点 {:.3f} 秒".format(
            candidate["id"], draft["tempo_map"][0]["bpm"], draft["origin_seconds"]))
        metric = candidate.get("metric_analysis", {})
        for row in metric.get("hypotheses", [])[:3]:
            grid = row["grid_draft"]
            meter = row["meter"]
            lines.append("  - {}/{}，第一拍相位 {} 个检测脉冲，四分音符 {:.3f} BPM，证据差 {:.3f}{}".format(
                meter["numerator"], meter["denominator"], row["downbeat_phase_pulses"],
                grid["tempo_map"][0]["bpm"], row["evidence_score"],
                "（并列优先）" if row["id"] in metric.get("preferred_hypothesis_ids", []) else ""))
    if result.get("exploratory_candidates"):
        lines += ["", "固定网格拒判；以下是跟随演奏速度变化的探索候选："]
        for candidate in result["exploratory_candidates"]:
            for row in candidate["metric_analysis"].get("hypotheses", [])[:3]:
                meter = row["meter"]
                lines.append("- {}：{}/{}，代表速度 {:.3f} BPM，第一拍相位 {}，证据差 {:.3f}".format(
                    candidate["id"], meter["numerator"], meter["denominator"],
                    row["representative_bpm"], row["downbeat_phase_pulses"], row["evidence_score"]))
    lines += ["", *result["warnings"], "",
              "请先试听核对速度、起拍、拍号和弱起。将选定 grid_draft 单独另存配置，",
              "按用户意见修改；只有明确确认后才将 status 改为 user_confirmed，",
              "再用 confirm-grid <piece.json> <配置.json> --out <新目录>。",
              "未知时也可由用户提供完整配置；不要把本报告整体传给 confirm-grid。",
              "确认的音频与作品须为同一录音、相同起点；本命令不绑定或修改作品。", ""]
    return "\n".join(lines)


def render_click_preview(samples, grid_draft, sample_rate=SAMPLE_RATE):
    """Mix an audible metronome over decoded audio for human confirmation."""
    y = np.asarray(samples, dtype=float)
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError("Expected nonempty finite mono audio")
    if type(sample_rate) is not int or sample_rate != SAMPLE_RATE:
        raise ValueError("Expected decoded audio at 22050 Hz")
    required = {"version", "status", "origin_seconds", "tempo_map", "meter_map", "pickup_quarters"}
    if not isinstance(grid_draft, dict) or set(grid_draft) != required or grid_draft.get("status") != "candidate":
        raise ValueError("Expected one candidate grid draft")
    if len(grid_draft["meter_map"]) != 1:
        raise ValueError("Preview supports one meter")
    bpm = float(grid_draft["tempo_map"][0]["bpm"])
    meter = grid_draft["meter_map"][0]
    numerator, denominator = meter["numerator"], meter["denominator"]
    if not np.isfinite(bpm) or bpm <= 0 or denominator not in (1, 2, 4, 8, 16, 32, 64, 128):
        raise ValueError("Invalid preview tempo or meter")
    unit_quarters = 4 / denominator
    bar_quarters = unit_quarters * numerator
    from .time_grid import TimeGrid
    confirmed = dict(grid_draft, status='user_confirmed')
    grid = TimeGrid(confirmed)
    out = y.astype(np.float64, copy=True)
    # Include pickup pulses before bar 1 as weak clicks.
    times = []
    beat = 0.0
    while True:
        value = grid.beat_to_seconds(beat)
        if value >= len(out) / sample_rate:
            break
        relative = (beat-grid_draft["pickup_quarters"]) / bar_quarters
        downbeat = beat >= grid_draft["pickup_quarters"] and abs(relative-round(relative)) <= 1e-6
        times.append((value, downbeat))
        beat += unit_quarters
    length = max(1, int(0.045 * sample_rate))
    t = np.arange(length) / sample_rate
    for seconds, downbeat in times:
        start = int(round(seconds * sample_rate))
        if not 0 <= start < len(out):
            continue
        frequency, gain = (1320, 0.35) if downbeat else (880, 0.20)
        click = gain * np.sin(2*np.pi*frequency*t) * np.exp(-70*t)
        size = min(length, len(out)-start)
        out[start:start+size] += click[:size]
    peak = float(np.max(np.abs(out)))
    if peak > 0.98:
        out *= 0.98/peak
    return out.astype(np.float32)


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
                "candidates": len(result["candidates"]),
                "exploratory_candidates": len(result.get("exploratory_candidates", []))}
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
