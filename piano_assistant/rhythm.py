"""Derived rhythm evidence; no quantization or acoustic-silence claim."""

from bisect import bisect_left
import math

from .time_grid import TimeGrid


def locate(clock, seconds):
    """Locate a performance time without treating an unconfirmed grid as fact."""
    result = {"seconds": seconds, "beat": None, "position": None,
              "status": "no_confirmed_grid"}
    if clock is None:
        return result
    if seconds < clock.grid["origin_seconds"]:
        result["status"] = "before_grid_origin"
        return result
    result["beat"] = clock.seconds_to_beat(seconds)
    result["status"] = "meter_unknown"
    if clock.meters:
        result["position"] = clock.beat_to_position(result["beat"])
        result["status"] = "user_confirmed_grid"
    return result


def interval(clock, start, end):
    return {"start": locate(clock, start), "end": locate(clock, end)}


def analyze_rhythm(piece):
    """Return performed-time locations, event-gap candidates, and fixed density windows.

    Note intervals are unioned across tracks to find symbolic gaps; two-second
    windows count both note attacks and exact distinct onset times. These are
    descriptive measurements only: the function does not infer acoustic rests,
    include pedal sustain, quantize events, or mutate the source Piece.
    """
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["id"]))
    duration = piece["duration_seconds"]
    locations = [{"note_id": n["id"], "location": interval(clock, n["start"], n["end"])} for n in notes]
    # Union of note intervals, including overlaps across tracks. Pedals do not
    # extend these intervals: a symbolic gap may still contain audible sound.
    occupied = []
    for note in notes:
        start, end = note["start"], min(note["end"], duration)
        if occupied and start <= occupied[-1][1]:
            occupied[-1][1] = max(occupied[-1][1], end)
        else:
            occupied.append([start, end])
    gaps = []
    cursor = 0.0
    for start, end in occupied + [[duration, duration]]:
        if start > cursor:
            kind = "whole_piece" if not notes else "leading" if cursor == 0 else "trailing" if start == duration else "internal"
            gaps.append({"start": cursor, "end": start, "duration_seconds": start - cursor,
                         "kind": kind, "location": interval(clock, cursor, start)})
        cursor = max(cursor, end)
    starts = [n["start"] for n in notes]
    # Keep exact onset values separate; near-simultaneous attacks are not merged.
    distinct = sorted(set(starts))
    windows = []
    # Fixed seconds windows remain comparable when the grid is edited.
    for index in range(math.ceil(duration / 2)):
        start, end = index * 2.0, min((index + 1) * 2.0, duration)
        left, right = bisect_left(starts, start), bisect_left(starts, end)
        count = right - left
        onset_count = bisect_left(distinct, end) - bisect_left(distinct, start)
        windows.append({"start": start, "end": end, "note_ids": [n["id"] for n in notes[left:right]],
                        "note_onset_count": count, "distinct_onset_count": onset_count,
                        "notes_per_second": count / (end - start),
                        "distinct_onsets_per_second": onset_count / (end - start),
                        "location": interval(clock, start, end)})
    return {"version": "1", "basis": "performed_note_intervals", "quantized": False,
            "density_window_seconds": 2.0, "note_locations": locations,
            "rest_candidates": gaps, "density_windows": windows,
            "limitations": ["Rest candidates are gaps in the union of note events, not verified acoustic silence or notated rests; pedal and resonance are not modeled",
                            "Density counts note attacks and exact distinct onset times, not rhythmic complexity; near-simultaneous onsets remain distinct",
                            "Only user-confirmed grids provide bar coordinates; interval ends are exclusive and may name the next bar",
                            "All coordinates are derived anew; original notes and MIDI seconds are unchanged; no quantization is performed"]}


def attach_locations(piece, analysis):
    """Add confirmed-grid coordinates to analysis records without changing notes."""
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    for collection in (analysis["segments"], analysis["review_flags"], analysis["outer_voice_candidates"]):
        for item in collection:
            item["location"] = interval(clock, item["start"], item.get("end", item["start"]))
    for segment in analysis["segments"]:
        position = segment["location"]["start"]["position"]
        segment["measure"] = position["bar"] if position is not None else None
    for motif in analysis["motif_candidates"]:
        for item in motif["occurrences"]:
            item["location"] = interval(clock, item["start"], item["end"])
