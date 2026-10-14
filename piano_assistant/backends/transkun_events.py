"""Map raw Transkun events to the shared schema without importing the model."""


def map_events(piece, raw):
    duration = piece["duration_seconds"]
    clipped = dropped = unsupported = 0
    for event in sorted(raw, key=lambda n: (n["start"], n["pitch"], n["end"])):
        start, end = max(0., event["start"]), min(duration, event["end"])
        clipped += int(start != event["start"] or end != event["end"])
        if end <= start:
            dropped += 1
            continue
        if event["pitch"] == -64:
            piece["pedals"].extend([{"time": start, "value": event["velocity"], "track": 0}, {"time": end, "value": 0, "track": 0}])
        elif event["pitch"] < 0:
            unsupported += 1
        else:
            piece["notes"].append({"id": "n%06d" % len(piece["notes"]), "pitch": event["pitch"], "start": start, "end": end,
                                   "velocity": event["velocity"], "velocity_source": "model_prediction", "confidence": None,
                                   "activation_score": None, "origin": "audio_transcription", "track": 0, "program": 0})
    piece["pedals"].sort(key=lambda e: (e["time"], e["value"]))
    piece["warnings"] = ["Transkun confidence is not calibrated; velocity is a model prediction",
                         "Bundled checkpoint predicts note ends without sustain-pedal extension",
                         "Only CC64 mapped; other controllers remain in raw-events.json",
                         "Boundary-clipped events: %d; dropped empty/outside events: %d; other controllers: %d" % (clipped, dropped, unsupported)]
    return piece
