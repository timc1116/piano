"""Versioned, read-only review heuristics; never a transcription accuracy score.

The output is a pair of ``(metadata, flags)``: metadata records rule scope and
limitations, while each flag carries note IDs, a time span, measured evidence,
and a listening-review status. Nothing in this module changes the Piece.
"""

from bisect import bisect_left
from collections import defaultdict
from copy import deepcopy

# Keep thresholds together so reports can preserve exactly which rule set ran.
# These are review triggers, not calibrated probabilities or quality weights.
RULES = {
    "possible_duplicate": {"max_onset_gap_seconds": 0.03, "min_overlap_ratio": 0.8},
    "possible_resonance": {"min_duration_seconds": 2.0, "min_later_onset_groups": 3,
                           "onset_group_seconds": 0.08},
    "high_onset_density": {"window_seconds": 1.0, "min_notes": 25},
    "transcription_review": {"activation_below": 0.5},
}


def _flag(kind, notes, evidence, message):
    """Normalize one heuristic into the shared, non-verdict review-record shape."""
    return {"kind": kind, "note_ids": [n["id"] for n in notes],
            "start": min(n["start"] for n in notes), "end": max(n["end"] for n in notes),
            "status": "needs_listening_review", "confidence": None,
            "evidence": evidence, "message": message}


def review_quality(piece):
    """Return descriptive review metadata and flags without editing ``piece``.

    Low activation is reported wherever that stored signal exists. Shape-based
    duplicate, resonance, and density rules only inspect retained audio-
    transcription notes, grouped by track and program. Unknown or revised
    provenance is not inferred to be acoustic evidence.

    The algorithms are deliberately conservative prompts: same-pitch overlap
    uses a shorter-note ratio; resonance requires a long note spanning several
    later attack groups; density uses one-second half-open windows. Thresholds
    are not calibrated, and every result requires listening against the source.
    """
    duplicate = RULES["possible_duplicate"]
    resonance = RULES["possible_resonance"]
    density = RULES["high_onset_density"]
    activation_threshold = RULES["transcription_review"]["activation_below"]
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    flags = []
    # This legacy signal is distinct from the provenance-gated shape heuristics below.
    for n in notes:
        if n.get("activation_score") is not None and n["activation_score"] < activation_threshold:
            flags.append(_flag("transcription_review", [n],
                               {"activation_score": n["activation_score"], "threshold": activation_threshold},
                               "较低模型激活；先核对录音，不据此判断弹错或自动改音。"))
    eligible = [n for n in notes if n.get("origin") == "audio_transcription"]
    metadata = {"rules_version": "0.6-3C.1", "method": "uncalibrated_heuristics",
                "confidence": None, "thresholds": deepcopy(RULES),
                "scope": "retained_audio_notes_per_track_program",
                "eligible_note_count": len(eligible),
                "status": "assessed" if eligible else "not_applicable",
                "resonance_status": "assessed" if eligible and piece["engine"]["name"] == "basic-pitch" else "not_applicable",
                "limitations": ["规则阈值未经真实录音校准；不输出质量分数或正确概率。",
                                "未触发不代表准确；漏音、真实踏板和残响均需原录音核对。",
                                "规则检查仍保留音频转录来源的音符；标签、锁定或版本名不消除疑点。已编辑、MIDI和未知来源音符不作为声学证据，局部编辑后覆盖不完整。",
                                "低激活仅复述已有 activation_score；残响规则仅适用于 Basic Pitch 的声学结束语义。"]}
    # Separate tracks/programs so coincident notes in different parts are not duplicates.
    tracks = defaultdict(list)
    for n in eligible:
        tracks[(n.get("track", 0), n.get("program", 0))].append(n)
    for track_notes in tracks.values():
        by_pitch = defaultdict(list)
        for n in track_notes:
            by_pitch[n["pitch"]].append(n)
        for same_pitch in by_pitch.values():
            for i, a in enumerate(same_pitch):
                for b in same_pitch[i + 1:]:
                    gap = b["start"] - a["start"]
                    # Notes are sorted by start; later pairs cannot qualify past this gap.
                    if gap > duplicate["max_onset_gap_seconds"] + 1e-9:
                        break
                    overlap = max(0., min(a["end"], b["end"]) - b["start"])
                    # Normalize by the shorter note so the test is symmetric in duration.
                    ratio = overlap / min(a["end"] - a["start"], b["end"] - b["start"])
                    if ratio >= duplicate["min_overlap_ratio"] - 1e-9:
                        flags.append(_flag("possible_duplicate", [a, b],
                                           {"pitch": a["pitch"], "onset_gap_seconds": gap,
                                            "overlap_ratio_of_shorter_note": ratio},
                                           "同音高起音相距不超过 30 ms，重叠至少占较短音的 80%；疑似重复音，也可能是有意叠奏，请回听后确认。"))
        if metadata["resonance_status"] == "assessed":
            for n in track_notes:
                if n["end"] - n["start"] < resonance["min_duration_seconds"]:
                    continue
                later = [b for b in track_notes if n["start"] + resonance["onset_group_seconds"] < b["start"] < n["end"]]
                anchors = []
                for b in later:
                    # Compare to each group's first attack, not a chaining neighbor.
                    if not anchors or b["start"] - anchors[-1] > resonance["onset_group_seconds"]:
                        anchors.append(b["start"])
                if len(anchors) >= resonance["min_later_onset_groups"]:
                    flags.append(_flag("possible_resonance", [n] + later,
                                       {"sustained_note_id": n["id"], "duration_seconds": n["end"] - n["start"],
                                        "later_onset_groups": len(anchors), "group_starts": anchors},
                                       "音符持续至少 2 秒并跨越至少 3 组后续起音；可能有残响尾音堆叠，也可能是有意长音或踏板。仅凭音符无法区分，请核对录音，勿自动截短。"))
        starts = [n["start"] for n in track_notes]
        i = 0
        while i < len(track_notes):
            stop = starts[i] + density["window_seconds"]
            # bisect_left makes the count cover [start, stop), excluding the right edge.
            j = bisect_left(starts, stop, lo=i)
            if j - i >= density["min_notes"]:
                flags.append(_flag("high_onset_density", track_notes[i:j],
                                   {"window_start": starts[i], "window_end_exclusive": stop,
                                    "onset_count": j - i, "notes_per_second": (j - i) / density["window_seconds"]},
                                   "1 秒半开窗口内至少 25 个起音，建议核对额外音或碎片化；快速琶音、装饰音和密集和弦也可能合理，这不是可演奏性判定。"))
                # Advance to the next disjoint window rather than emitting duplicates.
                i = j
            else:
                i += 1
    if not notes:
        flags.append({"kind": "no_notes", "note_ids": [], "start": 0,
                      "end": piece["duration_seconds"], "status": "needs_listening_review",
                      "confidence": None, "evidence": {"note_count": 0},
                      "message": "未识别到音符；不能据此断言录音没有音乐。"})
    return metadata, flags
