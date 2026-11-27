"""Map user-confirmed musical coordinates to the authoritative performance seconds.

Tempo segments are piecewise constant in quarter-note beat space; meter segments
map bar numbers onto those beats. The two maps interpret the performance and
never rewrite note onset or release times.
"""

import copy
import hashlib
import json
import math
from bisect import bisect_right

BOUNDARY_TOLERANCE_QUARTERS = 1e-9


def _number(value, name, minimum=0, positive=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or value < minimum or (positive and value == 0)):
        raise ValueError("Invalid " + name)
    return value


def _keys(obj, keys, name):
    # Reject this input when not isinstance(obj, dict) or set(obj) != set(keys).
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("Invalid fields in " + name)


# Validate grid.
def validate_grid(grid, *, allow_candidate=False):
    """Validate exact grid shape and monotonic tempo/meter segment boundaries."""
    # Keys.
    _keys(grid, ("version", "status", "origin_seconds", "tempo_map", "meter_map", "pickup_quarters"), "time_grid")
    if grid["version"] != "1" or grid["status"] not in (("candidate", "user_confirmed") if allow_candidate else ("user_confirmed",)):
        raise ValueError("Unsupported or unconfirmed time_grid")
    # Number.
    _number(grid["origin_seconds"], "origin_seconds")
    # Use number to compute pickup.
    pickup = _number(grid["pickup_quarters"], "pickup_quarters")
    tempi, meters = grid["tempo_map"], grid["meter_map"]
    if not isinstance(tempi, list) or not tempi or not isinstance(meters, list):
        raise ValueError("tempo_map must be nonempty; meter_map must be a list")
    previous = -1
    # Process point from tempi.
    for point in tempi:
        # Keys.
        _keys(point, ("beat", "bpm"), "tempo_map")
        # Use number to compute beat.
        beat = _number(point["beat"], "tempo beat")
        # Number.
        _number(point["bpm"], "bpm", positive=True)
        # Reject this input when beat <= previous.
        if beat <= previous:
            raise ValueError("tempo_map beats must increase strictly")
        previous = beat
    # Reject this input when tempi[0]['beat'] != 0.
    if tempi[0]["beat"] != 0:
        raise ValueError("tempo_map must start at beat 0")
    previous = 0
    # Process point from meters.
    for point in meters:
        # Keys.
        _keys(point, ("bar", "numerator", "denominator"), "meter_map")
        bar, num, den = point["bar"], point["numerator"], point["denominator"]
        # Reject this input when type(bar) is not int or bar <= previous.
        if type(bar) is not int or bar <= previous:
            raise ValueError("meter_map bars must be strictly increasing positive integers")
        # Reject this input when type(num) is not int or not 1 <= num <= 255.
        if type(num) is not int or not 1 <= num <= 255:
            raise ValueError("Invalid meter numerator")
        # Reject this input when type(den) is not int or den not in (1, 2, 4, 8, 16, 32, 64, 128).
        if type(den) is not int or den not in (1, 2, 4, 8, 16, 32, 64, 128):
            raise ValueError("Invalid meter denominator")
        previous = bar
    # Reject this input when meters and meters[0]['bar'] != 1.
    if meters and meters[0]["bar"] != 1:
        raise ValueError("meter_map must start at bar 1")
    if pickup and (not meters or pickup >= meters[0]["numerator"] * 4 / meters[0]["denominator"]):
        raise ValueError("Pickup requires known meter and must be shorter than a full bar")
    return grid


# Group the state and operations for time grid.
class TimeGrid:
    """Bidirectional piecewise conversion among seconds, beats, bars, and beat positions.

    Segment start coordinates are precomputed once. ``bisect_right`` selects
    the segment beginning at an exact change point; after the last point, its
    final tempo or meter continues. Times before the origin are undefined.
    """

    # Set up the time grid state and dependencies.
    def __init__(self, grid, *, allow_candidate=False):
        # Use deepcopy on copy to compute grid.
        self.grid = copy.deepcopy(validate_grid(grid, allow_candidate=allow_candidate))
        # Read tempi from self.grid['tempo_map'].
        self.tempi = self.grid["tempo_map"]
        # Collect the selected entries as beats.
        self.beats = [p["beat"] for p in self.tempi]
        # Assemble the list for seconds.
        self.seconds = [self.grid["origin_seconds"]]
        # Integrate each constant-BPM span to cache the second at every change.
        for left, right in zip(self.tempi, self.tempi[1:]):
            # Divide to calculate delta.
            delta = (right["beat"] - left["beat"]) * 60 / left["bpm"]
            # Combine the values for value.
            value = self.seconds[-1] + delta
            # Reject this input when not math.isfinite(value) or value <= self.seconds[-1].
            if not math.isfinite(value) or value <= self.seconds[-1]:
                raise ValueError("Tempo intervals exceed numeric precision")
            # Collect value in seconds.
            self.seconds.append(value)
        self.meters = self.grid["meter_map"]
        # Collect the selected entries as bars.
        self.bars = [p["bar"] for p in self.meters]
        # Choose meter beats based on self.meters.
        self.meter_beats = [self.grid["pickup_quarters"]] if self.meters else []
        # Convert bar changes to beat offsets; meter changes need not be uniform.
        for left, right in zip(self.meters, self.meters[1:]):
            # Combine the values for value.
            value = self.meter_beats[-1] + (right["bar"] - left["bar"]) * self._length(left)
            # Reject this input when not math.isfinite(value) or value <= self.meter_beats[-1].
            if not math.isfinite(value) or value <= self.meter_beats[-1]:
                raise ValueError("Meter intervals exceed numeric precision")
            # Collect value in meter beats.
            self.meter_beats.append(value)

    @staticmethod
    def _length(meter):
        return meter["numerator"] * 4 / meter["denominator"]

    def seconds_to_beat(self, seconds):
        """Convert elapsed performance time using the active tempo segment."""
        # Number.
        _number(seconds, "seconds", minimum=self.seconds[0])
        # Subtract to find index.
        index = bisect_right(self.seconds, seconds) - 1
        return _number(self.beats[index] + (seconds - self.seconds[index]) * self.tempi[index]["bpm"] / 60, "computed beat")

    def beat_to_seconds(self, beat):
        """Convert quarter-note beat position to seconds using the active tempo."""
        # Number.
        _number(beat, "beat")
        # Subtract to find index.
        index = bisect_right(self.beats, beat) - 1
        return _number(self.seconds[index] + (beat - self.beats[index]) * 60 / self.tempi[index]["bpm"], "computed seconds")

    def beat_to_position(self, beat):
        """Return bar/denominator-beat position, including bar zero for a pickup."""
        # Number.
        _number(beat, "beat")
        # Reject this input when not self.meters.
        if not self.meters:
            raise ValueError("Meter is unknown; bar position unavailable")
        pickup = self.grid["pickup_quarters"]
        # Exit early when beat < pickup - BOUNDARY_TOLERANCE_QUARTERS.
        if beat < pickup - BOUNDARY_TOLERANCE_QUARTERS:
            return {"bar": 0, "beat_in_bar": 1 + beat * self.meters[0]["denominator"] / 4}
        # Subtract to find index.
        index = bisect_right(self.meter_beats, beat + BOUNDARY_TOLERANCE_QUARTERS) - 1
        # Read meter from self.meters[index].
        meter = self.meters[index]
        # Subtract to find offset.
        offset = beat - self.meter_beats[index]
        # Use length to compute length.
        length = self._length(meter)
        # Scale the value for boundary.
        boundary = round(offset / length) * length
        # Handle the case where abs(offset - boundary) <= BOUNDARY_TOLERANCE_QUARTERS.
        if abs(offset - boundary) <= BOUNDARY_TOLERANCE_QUARTERS:
            offset = boundary
        # Use floor on math to compute bars.
        bars = math.floor(offset / length)
        return {"bar": meter["bar"] + bars,
                "beat_in_bar": 1 + (offset - bars * length) * meter["denominator"] / 4}

    def position_to_beat(self, bar, beat_in_bar):
        """Convert a displayed bar position back to quarter-note beat coordinates."""
        # Reject this input when not self.meters.
        if not self.meters:
            raise ValueError("Meter is unknown; bar position unavailable")
        # Reject this input when type(bar) is not int or bar < 0.
        if type(bar) is not int or bar < 0:
            raise ValueError("Invalid bar")
        # Number.
        _number(beat_in_bar, "beat_in_bar", minimum=1)
        # Take the largest value for index.
        index = max(0, bisect_right(self.bars, bar) - 1)
        meter = self.meters[index]
        # Divide to calculate offset.
        offset = (beat_in_bar - 1) * 4 / meter["denominator"]
        # Handle the case where bar == 0.
        if bar == 0:
            # Reject this input when not offset < self.grid['pickup_quarters'].
            if not offset < self.grid["pickup_quarters"]:
                raise ValueError("Position outside pickup")
            return offset
        # Reject this input when offset >= self._length(meter).
        if offset >= self._length(meter):
            raise ValueError("Position outside bar; use next bar beat 1")
        return _number(self.meter_beats[index] + (bar - meter["bar"]) * self._length(meter) + offset, "computed beat")

    def seconds_to_position(self, seconds):
        return self.beat_to_position(self.seconds_to_beat(seconds))

    def position_to_seconds(self, bar, beat_in_bar):
        return self.beat_to_seconds(self.position_to_beat(bar, beat_in_bar))


def confirm_grid(piece, config):
    """Explicit user operation; preserve source metadata and all performed events."""
    from .model import validate_piece
    # Validate piece.
    validate_piece(piece)
    # Time grid.
    TimeGrid(config)
    # Use deepcopy on copy to compute updated.
    updated = copy.deepcopy(piece)
    # Use deepcopy on copy to compute updated['time_grid'].
    updated["time_grid"] = copy.deepcopy(config)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "grid": config}, sort_keys=True,
                                          allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    # Combine the values for updated['version_id'].
    updated["version_id"] = "grid-" + fingerprint
    return validate_piece(updated)


def confirm_grid_file(source, config_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    # Use read json to compute original.
    original = read_json(source)
    # Use confirm grid to compute updated.
    updated = confirm_grid(original, read_json(config_file))
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use save artifacts to compute result.
        result = save_artifacts(updated, output)
        # Write json.
        write_json(output / "comparison.json", compare(original, updated))
        return result
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
