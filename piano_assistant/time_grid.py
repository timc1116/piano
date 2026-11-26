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
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("Invalid fields in " + name)


def validate_grid(grid, *, allow_candidate=False):
    """Validate exact grid shape and monotonic tempo/meter segment boundaries."""
    _keys(grid, ("version", "status", "origin_seconds", "tempo_map", "meter_map", "pickup_quarters"), "time_grid")
    if grid["version"] != "1" or grid["status"] not in (("candidate", "user_confirmed") if allow_candidate else ("user_confirmed",)):
        raise ValueError("Unsupported or unconfirmed time_grid")
    _number(grid["origin_seconds"], "origin_seconds")
    pickup = _number(grid["pickup_quarters"], "pickup_quarters")
    tempi, meters = grid["tempo_map"], grid["meter_map"]
    if not isinstance(tempi, list) or not tempi or not isinstance(meters, list):
        raise ValueError("tempo_map must be nonempty; meter_map must be a list")
    previous = -1
    for point in tempi:
        _keys(point, ("beat", "bpm"), "tempo_map")
        beat = _number(point["beat"], "tempo beat")
        _number(point["bpm"], "bpm", positive=True)
        if beat <= previous:
            raise ValueError("tempo_map beats must increase strictly")
        previous = beat
    if tempi[0]["beat"] != 0:
        raise ValueError("tempo_map must start at beat 0")
    previous = 0
    for point in meters:
        _keys(point, ("bar", "numerator", "denominator"), "meter_map")
        bar, num, den = point["bar"], point["numerator"], point["denominator"]
        if type(bar) is not int or bar <= previous:
            raise ValueError("meter_map bars must be strictly increasing positive integers")
        if type(num) is not int or not 1 <= num <= 255:
            raise ValueError("Invalid meter numerator")
        if type(den) is not int or den not in (1, 2, 4, 8, 16, 32, 64, 128):
            raise ValueError("Invalid meter denominator")
        previous = bar
    if meters and meters[0]["bar"] != 1:
        raise ValueError("meter_map must start at bar 1")
    if pickup and (not meters or pickup >= meters[0]["numerator"] * 4 / meters[0]["denominator"]):
        raise ValueError("Pickup requires known meter and must be shorter than a full bar")
    return grid


class TimeGrid:
    """Bidirectional piecewise conversion among seconds, beats, bars, and beat positions.

    Segment start coordinates are precomputed once. ``bisect_right`` selects
    the segment beginning at an exact change point; after the last point, its
    final tempo or meter continues. Times before the origin are undefined.
    """

    def __init__(self, grid, *, allow_candidate=False):
        self.grid = copy.deepcopy(validate_grid(grid, allow_candidate=allow_candidate))
        self.tempi = self.grid["tempo_map"]
        self.beats = [p["beat"] for p in self.tempi]
        self.seconds = [self.grid["origin_seconds"]]
        # Integrate each constant-BPM span to cache the second at every change.
        for left, right in zip(self.tempi, self.tempi[1:]):
            delta = (right["beat"] - left["beat"]) * 60 / left["bpm"]
            value = self.seconds[-1] + delta
            if not math.isfinite(value) or value <= self.seconds[-1]:
                raise ValueError("Tempo intervals exceed numeric precision")
            self.seconds.append(value)
        self.meters = self.grid["meter_map"]
        self.bars = [p["bar"] for p in self.meters]
        self.meter_beats = [self.grid["pickup_quarters"]] if self.meters else []
        # Convert bar changes to beat offsets; meter changes need not be uniform.
        for left, right in zip(self.meters, self.meters[1:]):
            value = self.meter_beats[-1] + (right["bar"] - left["bar"]) * self._length(left)
            if not math.isfinite(value) or value <= self.meter_beats[-1]:
                raise ValueError("Meter intervals exceed numeric precision")
            self.meter_beats.append(value)

    @staticmethod
    def _length(meter):
        return meter["numerator"] * 4 / meter["denominator"]

    def seconds_to_beat(self, seconds):
        """Convert elapsed performance time using the active tempo segment."""
        _number(seconds, "seconds", minimum=self.seconds[0])
        index = bisect_right(self.seconds, seconds) - 1
        return _number(self.beats[index] + (seconds - self.seconds[index]) * self.tempi[index]["bpm"] / 60, "computed beat")

    def beat_to_seconds(self, beat):
        """Convert quarter-note beat position to seconds using the active tempo."""
        _number(beat, "beat")
        index = bisect_right(self.beats, beat) - 1
        return _number(self.seconds[index] + (beat - self.beats[index]) * 60 / self.tempi[index]["bpm"], "computed seconds")

    def beat_to_position(self, beat):
        """Return bar/denominator-beat position, including bar zero for a pickup."""
        _number(beat, "beat")
        if not self.meters:
            raise ValueError("Meter is unknown; bar position unavailable")
        pickup = self.grid["pickup_quarters"]
        if beat < pickup - BOUNDARY_TOLERANCE_QUARTERS:
            return {"bar": 0, "beat_in_bar": 1 + beat * self.meters[0]["denominator"] / 4}
        index = bisect_right(self.meter_beats, beat + BOUNDARY_TOLERANCE_QUARTERS) - 1
        meter = self.meters[index]
        offset = beat - self.meter_beats[index]
        length = self._length(meter)
        boundary = round(offset / length) * length
        if abs(offset - boundary) <= BOUNDARY_TOLERANCE_QUARTERS:
            offset = boundary
        bars = math.floor(offset / length)
        return {"bar": meter["bar"] + bars,
                "beat_in_bar": 1 + (offset - bars * length) * meter["denominator"] / 4}

    def position_to_beat(self, bar, beat_in_bar):
        """Convert a displayed bar position back to quarter-note beat coordinates."""
        if not self.meters:
            raise ValueError("Meter is unknown; bar position unavailable")
        if type(bar) is not int or bar < 0:
            raise ValueError("Invalid bar")
        _number(beat_in_bar, "beat_in_bar", minimum=1)
        index = max(0, bisect_right(self.bars, bar) - 1)
        meter = self.meters[index]
        offset = (beat_in_bar - 1) * 4 / meter["denominator"]
        if bar == 0:
            if not offset < self.grid["pickup_quarters"]:
                raise ValueError("Position outside pickup")
            return offset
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
    validate_piece(piece)
    TimeGrid(config)
    updated = copy.deepcopy(piece)
    updated["time_grid"] = copy.deepcopy(config)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "grid": config}, sort_keys=True,
                                          allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "grid-" + fingerprint
    return validate_piece(updated)


def confirm_grid_file(source, config_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    updated = confirm_grid(original, read_json(config_file))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        result = save_artifacts(updated, output)
        write_json(output / "comparison.json", compare(original, updated))
        return result
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
