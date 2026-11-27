"""Derived rhythm evidence; no quantization or acoustic-silence claim."""

from bisect import bisect_left
import math

from .time_grid import TimeGrid


def locate(clock, seconds):
    """Locate a performance time without treating an unconfirmed grid as fact."""
    result = {"seconds": seconds, "beat": None, "position": None,
              "status": "no_confirmed_grid"}
    # Handle a missing clock.
    if clock is None:
        return result
    # Handle the case where seconds < clock.grid['origin_seconds'].
    if seconds < clock.grid["origin_seconds"]:
        result["status"] = "before_grid_origin"
        return result
    # Use seconds to beat on clock to compute result['beat'].
    result["beat"] = clock.seconds_to_beat(seconds)
    result["status"] = "meter_unknown"
    # Handle the case where clock.meters.
    if clock.meters:
        # Use beat to position on clock to compute result['position'].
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
    # Choose clock based on 'time_grid' in piece.
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    # Order the entries for notes.
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["id"]))
    duration = piece["duration_seconds"]
    # Collect the selected entries as locations.
    locations = [{"note_id": n["id"], "location": interval(clock, n["start"], n["end"])} for n in notes]
    # Union of note intervals, including overlaps across tracks. Pedals do not
    # extend these intervals: a symbolic gap may still contain audible sound.
    occupied = []
    # Process note from notes.
    for note in notes:
        # Assemble the tuple for start, end.
        start, end = note["start"], min(note["end"], duration)
        # Handle the case where occupied and start <= occupied[-1][1].
        if occupied and start <= occupied[-1][1]:
            # Take the largest value for occupied[-1][1].
            occupied[-1][1] = max(occupied[-1][1], end)
        else:
            # Collect start, end in occupied.
            occupied.append([start, end])
    gaps = []
    cursor = 0.0
    # Process start, end from occupied + [[duration, duration]].
    for start, end in occupied + [[duration, duration]]:
        # Handle the case where start > cursor.
        if start > cursor:
            # Choose kind based on not notes.
            kind = "whole_piece" if not notes else "leading" if cursor == 0 else "trailing" if start == duration else "internal"
            # Collect this entry in gaps.
            gaps.append({"start": cursor, "end": start, "duration_seconds": start - cursor,
                         "kind": kind, "location": interval(clock, cursor, start)})
        # Take the largest value for cursor.
        cursor = max(cursor, end)
    # Collect the selected entries as starts.
    starts = [n["start"] for n in notes]
    # Keep exact onset values separate; near-simultaneous attacks are not merged.
    distinct = sorted(set(starts))
    windows = []
    # Fixed seconds windows remain comparable when the grid is edited.
    for index in range(math.ceil(duration / 2)):
        # Assemble the tuple for start, end.
        start, end = index * 2.0, min((index + 1) * 2.0, duration)
        left, right = bisect_left(starts, start), bisect_left(starts, end)
        # Subtract to find count.
        count = right - left
        # Subtract to find onset count.
        onset_count = bisect_left(distinct, end) - bisect_left(distinct, start)
        # Collect this entry in windows.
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
    # Choose clock based on 'time_grid' in piece.
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    # Process each collection.
    for collection in (analysis["segments"], analysis["review_flags"], analysis["outer_voice_candidates"]):
        # Process item from collection.
        for item in collection:
            # Use interval to compute item['location'].
            item["location"] = interval(clock, item["start"], item.get("end", item["start"]))
    # Process segment from analysis['segments'].
    for segment in analysis["segments"]:
        position = segment["location"]["start"]["position"]
        # Choose segment['measure'] based on position is not None.
        segment["measure"] = position["bar"] if position is not None else None
    # Process motif from analysis['motif_candidates'].
    for motif in analysis["motif_candidates"]:
        # Process item from motif['occurrences'].
        for item in motif["occurrences"]:
            # Use interval to compute item['location'].
            item["location"] = interval(clock, item["start"], item["end"])
