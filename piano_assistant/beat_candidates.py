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
    # Take the largest value for radius.
    radius = max(1, int(round(POLICY["metric_salience_window_seconds"]
                              * sample_rate / HOP_LENGTH)))
    values = []
    # Process seconds from pulse_times.
    for seconds in pulse_times:
        # Normalize center to an integer.
        center = int(round(seconds * sample_rate / HOP_LENGTH))
        left, right = max(0, center-radius), min(len(envelope), center+radius+1)
        # Collect this entry in values.
        values.append(float(np.max(envelope[left:right])) if right > left else 0.0)
    # Use asarray on np to compute values.
    values = np.asarray(values, dtype=float)
    # Choose peak based on len(values).
    peak = float(np.max(values)) if len(values) else 0.0
    return values / peak if peak > 0 else values


def _performance_tempo_map(pulse_times, quarter_notes_per_pulse):
    """Encode tracked timing without quantizing or hiding performed rubato."""
    # Use diff on np to compute intervals.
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
    # Use asarray on np to compute pulse times.
    pulse_times = np.asarray(pulse_times, dtype=float)
    # Exit early when len(pulse_times) < POLICY['minimum_metric_pulses'].
    if len(pulse_times) < POLICY["minimum_metric_pulses"]:
        return dict(status="insufficient_metric_pulses", pulse_seconds=pulse_times.tolist(),
                    pulse_salience=[], hypotheses=[], preferred_hypothesis_ids=[])
    # Normalize origin to a floating-point value.
    origin = float(pulse_times[0])
    # Use pulse salience to compute salience.
    salience = _pulse_salience(envelope, pulse_times, sample_rate)
    rows = []
    # Process numerator, denominator, pulses per bar, quarters per pulse from METER_LEVELS.
    for numerator, denominator, pulses_per_bar, quarters_per_pulse in METER_LEVELS:
        best = None
        # Process phase from range(pulses_per_bar).
        for phase in range(pulses_per_bar):
            # Use arange on np to compute indices.
            indices = np.arange(len(pulse_times))
            down = indices % pulses_per_bar == phase
            # Skip this entry when int(np.sum(down)) < 2 or int(np.sum(~down)) < 2.
            if int(np.sum(down)) < 2 or int(np.sum(~down)) < 2:
                continue
            # Normalize down mean to a floating-point value.
            down_mean = float(np.mean(salience[down]))
            # Normalize other mean to a floating-point value.
            other_mean = float(np.mean(salience[~down]))
            # Divide to calculate score.
            score = (down_mean - other_mean) / max(1e-9, float(np.mean(salience)))
            # Choose tempo map based on performance_timing.
            tempo_map = (_performance_tempo_map(pulse_times, quarters_per_pulse)
                         if performance_timing else
                         [dict(beat=0, bpm=float(quarter_bpm * quarters_per_pulse))])
            # Normalize representative to a floating-point value.
            representative = float(np.median([point['bpm'] for point in tempo_map]))
            # Snapshot row as a dict.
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
        # Handle the case where best.
        if best:
            # Collect best in rows.
            rows.append(best)
    # Sort on rows.
    rows.sort(key=lambda r: (-r["evidence_score"], r["meter"]["numerator"],
                            r["meter"]["denominator"], r["downbeat_phase_pulses"]))
    # Choose top based on rows.
    top = rows[0]["evidence_score"] if rows else 0.0
    # Collect the selected entries as preferred.
    preferred = [r["id"] for r in rows if top-r["evidence_score"] <= 0.03]
    status = ("ranked_alternatives" if rows and top >= POLICY["minimum_metric_contrast"]
              else "ambiguous")
    return dict(status=status, pulse_seconds=pulse_times.tolist(),
                pulse_salience=salience.tolist(), hypotheses=rows,
                preferred_hypothesis_ids=preferred)


def _meter_hypotheses(envelope, duration, pulse_period, origin, pulse_bpm, sample_rate):
    # Use arange on np to compute pulse times.
    pulse_times = np.arange(origin, duration, pulse_period)
    return _metric_rows(envelope, pulse_times, pulse_bpm, sample_rate)


def _exploratory_metric_candidates(envelope, beats, sample_rate):
    """Rank meter over tracker pulses even when a constant grid drifts."""
    alternatives = []
    # Process label, factor from (('half', 0.5), ('tracked', 1.0), ('double', 2.0)).
    for label, factor in (("half", .5), ("tracked", 1.), ("double", 2.)):
        # Handle the case where factor == 0.5.
        if factor == .5:
            pulses = beats[::2]
        elif factor == 2:
            # Divide to calculate mids.
            mids = (beats[:-1] + beats[1:]) / 2
            # Use sort on np to compute pulses.
            pulses = np.sort(np.r_[beats, mids])
        else:
            pulses = beats
        # Skip this entry when len(pulses) < 2.
        if len(pulses) < 2:
            continue
        # Normalize pulse bpm to a floating-point value.
        pulse_bpm = float(60 / np.median(np.diff(pulses)))
        # Collect this entry in alternatives.
        alternatives.append(dict(
            id=label, relative_pulse_rate=factor,
            metric_analysis=_metric_rows(envelope, pulses, pulse_bpm, sample_rate,
                                         performance_timing=True)))
    return alternatives


# Estimate beats.
def estimate_beats(samples, sample_rate=SAMPLE_RATE):
    """Accept mono decoded audio. Unknown is a successful, evidence-bearing result.

    The interval gate intentionally rejects many mixed rhythms as well as rubato.
    It does not classify free rhythm or certify musical beat level/downbeat.
    """
    import librosa
    # Use asarray on np to compute y.
    y = np.asarray(samples, dtype=float)
    # Reject this input when type(sample_rate) is not int or sample_rate != SAMPLE_RATE.
    if type(sample_rate) is not int or sample_rate != SAMPLE_RATE:
        raise ValueError("Expected decoded audio at 22050 Hz")
    # Reject this input when y.ndim != 1 or not y.size or (not np.all(np.isfinite(y))).
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError("Expected nonempty finite mono audio")
    # Divide to calculate duration.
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
    # Handle the case where np.max(np.abs(y)) <= POLICY['silence_peak'].
    if np.max(np.abs(y)) <= POLICY["silence_peak"]:
        # Collect 'silent_or_near_silent' in result['reasons'].
        result["reasons"].append("silent_or_near_silent")
        return result
    # Handle the case where duration < POLICY['minimum_duration_seconds'].
    if duration < POLICY["minimum_duration_seconds"]:
        # Collect 'too_short' in result['reasons'].
        result["reasons"].append("too_short")
        return result
    # Use onset strength on onset to compute envelope.
    envelope = librosa.onset.onset_strength(y=y, sr=sample_rate, hop_length=HOP_LENGTH)
    # Use onset detect on onset to compute onsets.
    onsets = librosa.onset.onset_detect(onset_envelope=envelope, sr=sample_rate,
                                       hop_length=HOP_LENGTH, units="time")
    onsets = onsets[(onsets >= 0) & (onsets < duration)]
    evidence = result["evidence"]
    # Use tolist on onsets to compute evidence['onset_seconds'].
    evidence["onset_seconds"] = onsets.tolist()
    # Handle the case where len(onsets) < POLICY['minimum_onsets'].
    if len(onsets) < POLICY["minimum_onsets"]:
        # Collect 'insufficient_onsets' in result['reasons'].
        result["reasons"].append("insufficient_onsets")
        return result
    # Use beat track on beat to compute tempo, beats.
    tempo, beats = librosa.beat.beat_track(onset_envelope=envelope, sr=sample_rate,
                                         hop_length=HOP_LENGTH, start_bpm=120.0,
                                         tightness=100, trim=True, units="time")
    # Normalize bpm to a floating-point value.
    bpm = float(np.asarray(tempo).reshape(-1)[0])
    beats = beats[(beats >= 0) & (beats < duration)]
    # Use tolist on beats to compute evidence['tracked_beat_seconds'].
    evidence["tracked_beat_seconds"] = beats.tolist()
    # Choose evidence['tracker_bpm'] based on np.isfinite(bpm) and bpm > 0.
    evidence["tracker_bpm"] = bpm if np.isfinite(bpm) and bpm > 0 else None
    if evidence["tracker_bpm"] is None or len(beats) < POLICY["minimum_beats"]:
        # Collect 'insufficient_beats' in result['reasons'].
        result["reasons"].append("insufficient_beats")
        return result
    onset_intervals, beat_intervals = np.diff(onsets), np.diff(beats)
    # Normalize onset cv to a floating-point value.
    onset_cv = float(np.std(onset_intervals) / np.mean(onset_intervals))
    # Normalize beat cv to a floating-point value.
    beat_cv = float(np.std(beat_intervals) / np.mean(beat_intervals))
    # Search neighboring onsets without allocating a beats x onsets matrix.
    indices = np.searchsorted(onsets, beats)
    left = onsets[np.clip(indices - 1, 0, len(onsets) - 1)]
    right = onsets[np.clip(indices, 0, len(onsets) - 1)]
    # Use minimum on np to compute distance.
    distance = np.minimum(np.abs(beats - left), np.abs(beats - right))
    # Normalize alignment to a floating-point value.
    alignment = float(np.mean(distance <= POLICY["alignment_tolerance_seconds"]))
    # Merge these entries into evidence.
    evidence.update(onset_interval_cv=onset_cv, beat_interval_cv=beat_cv,
                    beat_onset_alignment=alignment)
    # Use polyfit on np to compute period, origin.
    period, origin = np.polyfit(np.arange(len(beats)), beats, 1)
    # Take the largest value for origin.
    origin = max(0.0, float(origin))
    # Normalize residual to a floating-point value.
    residual = float(np.max(np.abs(beats - (origin + np.arange(len(beats)) * period))))
    evidence["constant_grid_max_residual_seconds"] = residual
    # Handle the case where residual > POLICY['maximum_constant_grid_residual_seconds'].
    if residual > POLICY["maximum_constant_grid_residual_seconds"]:
        # Collect 'constant_grid_drift' in result['reasons'].
        result["reasons"].append("constant_grid_drift")
    # Handle the case where onset_cv > POLICY['maximum_onset_interval_cv'].
    if onset_cv > POLICY["maximum_onset_interval_cv"]:
        # Collect this entry in result['reasons'].
        result["reasons"].append("irregular_onsets_possible_rubato_or_mixed_rhythm")
    # Handle the case where beat_cv > POLICY['maximum_beat_interval_cv'].
    if beat_cv > POLICY["maximum_beat_interval_cv"]:
        # Collect 'unstable_beat_intervals' in result['reasons'].
        result["reasons"].append("unstable_beat_intervals")
    # Handle the case where alignment < POLICY['minimum_beat_onset_alignment'].
    if alignment < POLICY["minimum_beat_onset_alignment"]:
        # Collect 'weak_beat_onset_alignment' in result['reasons'].
        result["reasons"].append("weak_beat_onset_alignment")
    # Handle the case where result['reasons'].
    if result["reasons"]:
        # If beat tracking itself is stable and aligned, preserve the refusal
        # of a constant grid but still expose performance-following meter
        # alternatives for listening. They remain explicitly exploratory.
        if (beat_cv <= POLICY["maximum_beat_interval_cv"]
                and alignment >= POLICY["minimum_beat_onset_alignment"]):
            # Use exploratory metric candidates to compute result['exploratory_candidates'].
            result["exploratory_candidates"] = _exploratory_metric_candidates(
                envelope, beats, sample_rate)
            # Collect this entry in result['warnings'].
            result["warnings"].append(
                "固定网格因速度伸缩或混合节奏被拒绝；另列跟随演奏拍点的探索候选，仅供试听确认。")
        return result
    result["status"] = "candidate"
    # A linear fit avoids long-term drift caused by frame-quantized tracker BPM.
    fitted_bpm = float(60 / period)
    # Process label, factor from (('half', 0.5), ('tracked', 1.0), ('double', 2.0)).
    for label, factor in (("half", 0.5), ("tracked", 1.0), ("double", 2.0)):
        # Divide to calculate pulse period.
        pulse_period = period / factor
        # Use meter hypotheses to compute metric.
        metric = _meter_hypotheses(envelope, duration, pulse_period, origin,
                                   fitted_bpm * factor, sample_rate)
        # Collect this entry in result['candidates'].
        result["candidates"].append({
            "id": label, "relative_pulse_rate": factor,
            "grid_draft": {"version": "1", "status": "candidate",
                           "origin_seconds": origin,
                           "tempo_map": [{"beat": 0, "bpm": fitted_bpm * factor}],
                           "meter_map": [], "pickup_quarters": 0},
            "metric_analysis": metric,
        })
    # Collect this entry in result['warnings'].
    result["warnings"].append("拍号分母和复合拍层级可能仅凭起音强度无法区分；并列候选须试听确认。")
    return result


def candidate_report(result):
    lines = ["# 节拍与速度候选", "", "状态：" + result["status"], "",
             "拒判原因：" + (", ".join(result["reasons"]) or "无；仍需用户核对"), ""]
    # Process candidate from result['candidates'].
    for candidate in result["candidates"]:
        draft = candidate["grid_draft"]
        # Collect this entry in lines.
        lines.append("- {}：{:.3f} BPM，暂定原点 {:.3f} 秒".format(
            candidate["id"], draft["tempo_map"][0]["bpm"], draft["origin_seconds"]))
        # Look up 'metric_analysis' on candidate for metric.
        metric = candidate.get("metric_analysis", {})
        # Process row from metric.get('hypotheses', [])[:3].
        for row in metric.get("hypotheses", [])[:3]:
            grid = row["grid_draft"]
            meter = row["meter"]
            # Collect this entry in lines.
            lines.append("  - {}/{}，第一拍相位 {} 个检测脉冲，四分音符 {:.3f} BPM，证据差 {:.3f}{}".format(
                meter["numerator"], meter["denominator"], row["downbeat_phase_pulses"],
                grid["tempo_map"][0]["bpm"], row["evidence_score"],
                "（并列优先）" if row["id"] in metric.get("preferred_hypothesis_ids", []) else ""))
    # Handle the case where result.get('exploratory_candidates').
    if result.get("exploratory_candidates"):
        lines += ["", "固定网格拒判；以下是跟随演奏速度变化的探索候选："]
        # Process candidate from result['exploratory_candidates'].
        for candidate in result["exploratory_candidates"]:
            # Process each row.
            for row in candidate["metric_analysis"].get("hypotheses", [])[:3]:
                meter = row["meter"]
                # Collect this entry in lines.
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


# Render click preview.
def render_click_preview(samples, grid_draft, sample_rate=SAMPLE_RATE):
    """Mix an audible metronome over decoded audio for human confirmation."""
    # Use asarray on np to compute y.
    y = np.asarray(samples, dtype=float)
    # Reject this input when y.ndim != 1 or not y.size or (not np.all(np.isfinite(y))).
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError("Expected nonempty finite mono audio")
    # Reject this input when type(sample_rate) is not int or sample_rate != SAMPLE_RATE.
    if type(sample_rate) is not int or sample_rate != SAMPLE_RATE:
        raise ValueError("Expected decoded audio at 22050 Hz")
    required = {"version", "status", "origin_seconds", "tempo_map", "meter_map", "pickup_quarters"}
    if not isinstance(grid_draft, dict) or set(grid_draft) != required or grid_draft.get("status") != "candidate":
        raise ValueError("Expected one candidate grid draft")
    # Reject this input when len(grid_draft['meter_map']) != 1.
    if len(grid_draft["meter_map"]) != 1:
        raise ValueError("Preview supports one meter")
    # Normalize bpm to a floating-point value.
    bpm = float(grid_draft["tempo_map"][0]["bpm"])
    meter = grid_draft["meter_map"][0]
    numerator, denominator = meter["numerator"], meter["denominator"]
    if not np.isfinite(bpm) or bpm <= 0 or denominator not in (1, 2, 4, 8, 16, 32, 64, 128):
        raise ValueError("Invalid preview tempo or meter")
    # Divide to calculate unit quarters.
    unit_quarters = 4 / denominator
    # Scale the value for bar quarters.
    bar_quarters = unit_quarters * numerator
    from .time_grid import TimeGrid
    # Snapshot confirmed as a dict.
    confirmed = dict(grid_draft, status='user_confirmed')
    # Use time grid to compute grid.
    grid = TimeGrid(confirmed)
    # Use astype on y to compute out.
    out = y.astype(np.float64, copy=True)
    # Include pickup pulses before bar 1 as weak clicks.
    times = []
    beat = 0.0
    # Keep processing while True.
    while True:
        # Use beat to seconds on grid to compute value.
        value = grid.beat_to_seconds(beat)
        # Handle the case where value >= len(out) / sample_rate.
        if value >= len(out) / sample_rate:
            break
        # Divide to calculate relative.
        relative = (beat-grid_draft["pickup_quarters"]) / bar_quarters
        # Evaluate the condition for downbeat.
        downbeat = beat >= grid_draft["pickup_quarters"] and abs(relative-round(relative)) <= 1e-6
        # Collect value, downbeat in times.
        times.append((value, downbeat))
        beat += unit_quarters
    # Take the largest value for length.
    length = max(1, int(0.045 * sample_rate))
    # Divide to calculate t.
    t = np.arange(length) / sample_rate
    # Process seconds, downbeat from times.
    for seconds, downbeat in times:
        # Normalize start to an integer.
        start = int(round(seconds * sample_rate))
        # Skip this entry when not 0 <= start < len(out).
        if not 0 <= start < len(out):
            continue
        # Choose frequency, gain based on downbeat.
        frequency, gain = (1320, 0.35) if downbeat else (880, 0.20)
        # Scale the value for click.
        click = gain * np.sin(2*np.pi*frequency*t) * np.exp(-70*t)
        # Take the smallest value for size.
        size = min(length, len(out)-start)
        out[start:start+size] += click[:size]
    # Normalize peak to a floating-point value.
    peak = float(np.max(np.abs(out)))
    # Handle the case where peak > 0.98.
    if peak > 0.98:
        # Adjust out for this step.
        out *= 0.98/peak
    return out.astype(np.float32)


# Estimate grid file.
def estimate_grid_file(source, output):
    from .audio import decode_audio
    from .model import sha256, write_json
    import soundfile as sf
    source, output = Path(source), Path(output)
    if not source.is_file() or source.suffix.lower() in (".json", ".mid", ".midi"):
        raise ValueError("estimate-grid requires an audio file")
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use sha256 to compute fingerprint.
        fingerprint = sha256(source)
        # Divide to calculate decoded.
        decoded = output / "decoded.wav"
        # Decode audio.
        decode_audio(source, decoded, sample_rate=SAMPLE_RATE)
        # Use read on sf to compute samples, sr.
        samples, sr = sf.read(str(decoded), dtype="float32")
        # Use estimate beats to compute result.
        result = estimate_beats(samples, sr)
        # Reject this input when sha256(source) != fingerprint.
        if sha256(source) != fingerprint:
            raise ValueError("Source changed during estimation")
        result["source"] = {"path": str(source.resolve()), "sha256": fingerprint}
        # Write json.
        write_json(output / "beat_candidates.json", result)
        # Write text.
        (output / "report.md").write_text(candidate_report(result), encoding="utf-8")
        # Write json.
        write_json(output / "status.json", {"state": "complete", "stage": "beat_candidates",
                                            "estimate_status": result["status"]})
        return {"output": str(output.resolve()), "estimate_status": result["status"],
                "candidates": len(result["candidates"]),
                "exploratory_candidates": len(result.get("exploratory_candidates", []))}
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
