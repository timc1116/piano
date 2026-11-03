"""S13: reshape the complete continuation melody using Suno's large-scale arc.

The user's source (before 44 s), all retained accompaniment, and S12's
sample-derived hopeful cadence from 165.286 s are preserved.  The melody from
44.0 to 165.286 s is recomposed in fifteen unequal phrases that follow the
reference's high opening, lower/slower middle, renewed late lift and release.
No Suno note sequence is copied.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

import mido
import numpy as np
import soundfile as sf

import build_a3_thematic_coda as audio


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "work/symbolic-model-benchmark/aria-a3-hopeful-sample-cadence-v12"
SOURCE_MIDI = SOURCE_DIR / "A3-S12-hopeful-sample-cadence-full.mid"
SOURCE_WAV = SOURCE_DIR / "A3-S12-hopeful-sample-cadence-full.wav"
SOURCE_MANIFEST = SOURCE_DIR / "manifest.json"
SUNO_ANALYSIS = (
    ROOT
    / "work/symbolic-model-benchmark/suno-ending-reference/official/"
    / "full-transcription/full-melody-analysis.json"
)
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-suno-full-melody-v13"

START_MS = 44_000
CADENCE_MS = 165_286


# Fifteen phrases map the first 120 seconds of the Suno reference onto the
# continuation's 44.0-165.286 s development.  The final Suno release behavior
# is already represented by S12's separately composed hopeful cadence.
PHRASES = [
    (44.0, 52.0, [75, 78, 80, 82, 83, 82, 80, 78, 76, 75], "theme_statement_rising"),
    (52.0, 60.0, [78, 80, 82, 83, 85, 87, 85, 83, 82, 80], "first_high_crest"),
    (60.0, 68.0, [82, 80, 78, 76, 75, 73, 71, 73, 71], "crest_release"),
    (68.0, 76.0, [71, 73, 75, 76, 78, 76, 75, 73, 71, 73], "lower_answer"),
    (76.0, 84.0, [68, 71, 73, 75, 76, 75, 73, 71, 70, 71], "register_descent"),
    (84.0, 92.0, [71, 73, 75, 73, 70, 68, 70, 68], "first_breath"),
    (92.0, 100.0, [75, 78, 80, 82, 80, 78, 76, 75, 73, 71], "middle_reawakening"),
    (100.0, 108.0, [71, 73, 75, 76, 78, 76, 75, 73, 71], "varied_answer"),
    (108.0, 116.0, [68, 71, 73, 76, 78, 76, 75], "slower_middle"),
    (116.0, 124.0, [71, 73, 75, 78, 80, 78, 76, 75, 73], "middle_lift"),
    (124.0, 132.0, [68, 71, 70, 68, 70, 68], "sparse_low_point"),
    (132.0, 140.0, [71, 73, 76, 75, 73, 71, 73, 71], "theme_fragment_return"),
    (140.0, 148.0, [73, 75, 78, 80, 82, 83, 82, 80, 78, 76], "late_renewal"),
    (148.0, 156.0, [68, 73, 76, 78, 80, 82, 83], "climax_approach"),
    (156.0, 165.286, [75, 78, 80, 82, 83, 85, 87, 85, 83, 82], "late_climax_and_settle"),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def parse(path: Path):
    midi = mido.MidiFile(str(path))
    if len(midi.tracks) != 1 or midi.ticks_per_beat != 500:
        raise RuntimeError("S12 MIDI timing contract changed")
    events = []
    notes = []
    waiting: dict[tuple[int, int], deque] = defaultdict(deque)
    tick = 0
    for index, message in enumerate(midi.tracks[0]):
        tick += message.time
        events.append((tick, index, copy.copy(message)))
        key = (getattr(message, "channel", 0), getattr(message, "note", -1))
        if message.type == "note_on" and message.velocity > 0:
            waiting[key].append((tick, index, message.velocity))
        elif message.type == "note_off" or (message.type == "note_on" and message.velocity == 0):
            if not waiting[key]:
                raise RuntimeError(f"Unmatched note-off in source at {tick}: {message}")
            start, on_index, velocity = waiting[key].popleft()
            notes.append({
                "start": start,
                "end": tick,
                "pitch": message.note,
                "channel": message.channel,
                "velocity": velocity,
                "on_index": on_index,
                "off_index": index,
            })
    if any(waiting.values()):
        raise RuntimeError("Source has active notes at end")
    return midi, events, notes


def choose_onsets(candidates: list[dict], count: int, start: float, end: float) -> list[dict]:
    if len(candidates) < count:
        raise RuntimeError(f"Only {len(candidates)} source melody onsets for {count} targets in {start}-{end}")
    # Avoid edge crowding while retaining the source performance's actual
    # rubato attack locations.  Greedy uniqueness is deterministic.
    targets = np.linspace(start + 0.07 * (end - start), start + 0.86 * (end - start), count)
    available = list(candidates)
    chosen = []
    for target in targets:
        note = min(available, key=lambda item: abs(item["start"] / 1000 - target))
        chosen.append(note)
        available.remove(note)
    chosen.sort(key=lambda item: item["start"])
    return chosen


def add_note(events, start: int, end: int, pitch: int, velocity: int, order: int) -> int:
    events.append((start, order, mido.Message("note_on", note=pitch, velocity=velocity, channel=0)))
    events.append((end, order + 1, mido.Message("note_on", note=pitch, velocity=0, channel=0)))
    return order + 2


def build_midi(target: Path) -> tuple[dict, list[dict]]:
    source, events, notes = parse(SOURCE_MIDI)
    replaced = [
        note for note in notes
        if START_MS <= note["start"] < CADENCE_MS and note["pitch"] >= 68
    ]
    drop = {index for note in replaced for index in (note["on_index"], note["off_index"])}
    kept = [
        (tick, index, message)
        for tick, index, message in events
        if index not in drop and message.type != "end_of_track"
    ]

    selected = []
    for phrase_index, (start, end, pitches, role) in enumerate(PHRASES):
        candidates = [note for note in replaced if start * 1000 <= note["start"] < end * 1000]
        source_notes = choose_onsets(candidates, len(pitches), start, end)
        for local_index, (note, pitch) in enumerate(zip(source_notes, pitches)):
            selected.append({
                "phrase": phrase_index,
                "role": role,
                "source_onset": note["start"],
                "start": note["start"],
                "pitch": pitch,
                "source_pitch": note["pitch"],
                "velocity": min(86, max(58, note["velocity"] - 2 + (2 if local_index == len(pitches) // 2 else 0))),
            })
    selected.sort(key=lambda note: note["start"])

    # Legato structural tones with explicit breath before each next phrase.
    phrase_ends = {index: round(end * 1000) for index, (_, end, _, _) in enumerate(PHRASES)}
    for index, note in enumerate(selected):
        next_start = selected[index + 1]["start"] if index + 1 < len(selected) else CADENCE_MS
        same_phrase = index + 1 < len(selected) and selected[index + 1]["phrase"] == note["phrase"]
        if same_phrase:
            end = min(note["start"] + 1150, next_start - 65)
        else:
            end = min(note["start"] + 1450, phrase_ends[note["phrase"]] - 260, next_start - 120)
        note["end"] = max(note["start"] + 240, end)

    order = 200_000
    for note in selected:
        order = add_note(kept, note["start"], note["end"], note["pitch"], note["velocity"], order)

    kept.sort(key=lambda item: (item[0], item[1]))
    result = mido.MidiFile(type=0, ticks_per_beat=source.ticks_per_beat)
    track = mido.MidiTrack()
    result.tracks.append(track)
    previous = 0
    for tick, _, message in kept:
        cloned = copy.copy(message)
        cloned.time = tick - previous
        if cloned.time < 0:
            raise RuntimeError("Non-monotonic event")
        track.append(cloned)
        previous = tick
    track.append(mido.MetaMessage("end_of_track", time=500))
    result.save(target)

    before = Counter((n["start"], n["end"], n["pitch"], n["channel"], n["velocity"]) for n in notes)
    _, _, after_notes = parse(target)
    after = Counter((n["start"], n["end"], n["pitch"], n["channel"], n["velocity"]) for n in after_notes)
    replaced_id = Counter((n["start"], n["end"], n["pitch"], n["channel"], n["velocity"]) for n in replaced)
    new_id = Counter((n["start"], n["end"], n["pitch"], 0, n["velocity"]) for n in selected)
    if before - replaced_id != after - new_id:
        raise RuntimeError("A retained accompaniment/source note changed")
    return {
        "removed_source_melody_notes": len(replaced),
        "new_melody_notes": len(selected),
        "all_non_replaced_note_tuples_exact": True,
    }, selected


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    suno = json.loads(SUNO_ANALYSIS.read_text(encoding="utf-8"))
    source_manifest = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    midi = OUT / "A3-S13-suno-full-melody.mid"
    full = OUT / "A3-S13-suno-full-melody.wav"
    counts, ledger = build_midi(midi)
    audio.render(midi, full)

    prefix_exact = audio.read_prefix(SOURCE_WAV, START_MS / 1000) == audio.read_prefix(full, START_MS / 1000)
    if not prefix_exact:
        raise RuntimeError("Rendered source prefix changed")
    checks = audio.validate_midi(midi)
    if checks["unmatched_note_offs"] or checks["active_notes_at_end"]:
        raise RuntimeError(f"MIDI validation failed: {checks}")

    # The unchanged cadence is protected at the exact MIDI note-tuple level.
    _, _, source_notes = parse(SOURCE_MIDI)
    _, _, target_notes = parse(midi)
    source_cadence = Counter(
        (n["start"], n["end"], n["pitch"], n["channel"], n["velocity"])
        for n in source_notes if n["start"] >= CADENCE_MS
    )
    target_cadence = Counter(
        (n["start"], n["end"], n["pitch"], n["channel"], n["velocity"])
        for n in target_notes if n["start"] >= CADENCE_MS
    )
    cadence_exact = source_cadence == target_cadence
    if not cadence_exact:
        raise RuntimeError("S12 hopeful cadence changed")

    gain = source_manifest["audition_gain"]
    files = [midi, full]
    exports = [
        ("full-audition", 0.0, None),
        ("opening-development-39-76s", 39.0, 76.0),
        ("middle-76-132s", 76.0, 132.0),
        ("late-and-ending-from-132s", 132.0, None),
    ]
    for label, start, end in exports:
        for version, source_wav in (("S12", SOURCE_WAV), ("S13", full)):
            path = OUT / f"A3-{version}-{label}.wav"
            audio.crop(source_wav, path, start, end)
            samples, rate = sf.read(path, always_2d=True)
            if float(np.max(np.abs(samples))) * gain >= 0.95:
                raise RuntimeError(f"Audition gain clips {path.name}")
            sf.write(path, samples * gain, rate, subtype="PCM_16")
            files.append(path)

    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "user_intent": "optimize the complete continuation melody according to the Suno reference",
        "scope": {
            "source_exact_before_seconds": START_MS / 1000,
            "melody_recomposed_seconds": [START_MS / 1000, CADENCE_MS / 1000],
            "s12_hopeful_sample_cadence_exact_from_seconds": CADENCE_MS / 1000,
        },
        "method": "Suno large-scale register/density/form arc; new project-theme melody, no literal Suno note transfer",
        "suno_full_analysis_sha256": sha256(SUNO_ANALYSIS),
        "suno_reference_summary": suno["formal_regions"],
        "form": [
            {"seconds": [start, end], "role": role, "pitches": pitches}
            for start, end, pitches, role in PHRASES
        ],
        "verification": {
            "prefix_pcm_exact": prefix_exact,
            "cadence_note_tuples_exact": cadence_exact,
            **counts,
            "midi": checks,
        },
        "comparison_same_gain": True,
        "audition_gain": gain,
        "melody_ledger": ledger,
        "limitations": [
            "Automatic Suno transcription informs only broad contour, density and register.",
            "Musical quality and voice separation require user listening; S13 is not adopted yet.",
        ],
        "files": {
            path.name: {
                "sha256": sha256(path),
                **(audio.wav_stats(path) if path.suffix.lower() == ".wav" else {}),
            }
            for path in files
        },
    }
    if not all(info.get("peak", 0.1) < 0.95 for info in manifest["files"].values()):
        raise RuntimeError("A rendered WAV clips")
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in manifest.items() if key not in ("melody_ledger", "files")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
