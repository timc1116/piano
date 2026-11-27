"""Build conservative symbolic music evidence from one Piece JSON object.

This module deliberately does not turn an heuristic into a confirmed melody,
chord, harmony, beat, or performance judgment.  Each result carries a status
and enough provenance for a later human or AI to verify its source.
"""

from collections import defaultdict
from copy import deepcopy

from music21 import chord, harmony, note as m21note, stream

from .model import validate_piece
from .quality import review_quality
from .listening_review import review_state
from .rhythm import analyze_rhythm, attach_locations
from .voice_candidates import estimate_voices
from .harmonic_windows import analyze_harmony
from .functional_harmony import analyze_functional_harmony
from .voice_leading import analyze_voice_leading
from .melodic_structure import analyze_melodic_structure


def note_name(pitch):
    return m21note.Note(pitch).nameWithOctave.replace("-", "b")


def onset_groups(notes, tolerance=0.08):
    """Sort notes and group attacks within ``tolerance`` of each group's first attack.

    This is fixed-anchor grouping, not a chain of pairwise-near attacks; the
    resulting groups are analysis windows, not confirmed beats or measures.
    """
    groups = []
    # Process note from sorted(notes, key=lambda n: (n['start'], n['pitch'])).
    for note in sorted(notes, key=lambda n: (n["start"], n["pitch"])):
        # Handle the case where not groups or note['start'] - groups[-1][0]['start'] > tolerance.
        if not groups or note["start"] - groups[-1][0]["start"] > tolerance:
            # Collect this entry in groups.
            groups.append([])
        # Collect note in groups[-1].
        groups[-1].append(note)
    return groups


def chord_candidate(notes, basis):
    """Return a symbolic chord hypothesis only when at least three pitch classes exist."""
    # Exit early when len({n['pitch'] % 12 for n in notes}) < 3.
    if len({n["pitch"] % 12 for n in notes}) < 3:
        return None
    # Use chord on chord to compute obj.
    obj = chord.Chord(sorted({n["pitch"] for n in notes}))
    # Use chord symbol figure from chord on harmony to compute figure.
    figure = harmony.chordSymbolFigureFromChord(obj)
    return {"symbol": str(figure), "common_name": obj.commonName,
            "bass": note_name(min(n["pitch"] for n in notes)),
            "pitches": [note_name(p) for p in sorted({n["pitch"] for n in notes})],
            "note_ids": [n["id"] for n in notes], "basis": basis,
            "confidence": None, "status": "candidate"}


def analyze(piece):
    """Build review evidence without promoting heuristics to user-confirmed facts.

    The pipeline groups attacks, proposes local chord/outer-voice patterns,
    computes available rule-based analyses, and preserves unknown statuses.
    Candidate counts and library scores are evidence for listening, not verdicts.
    """
    # Validate piece.
    validate_piece(piece)
    # Order the entries for notes.
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"]))
    # Use onset groups to compute groups.
    groups = onset_groups(notes)
    # Assemble the mapping for result.
    result = {"schema_version": "1.0", "piece_id": piece["piece_id"], "version_id": piece["version_id"],
              "note_count": len(notes), "duration_seconds": piece["duration_seconds"],
              "style": "neutral", "key": {"status": "unknown", "candidates": []},
              "tempo": piece["tempo"], "meter": piece["meter"], "segments": [],
              "outer_voice_candidates": [], "motif_candidates": [], "review_flags": [],
              "limitations": ["Onset groups use an 80 ms tolerance; not measures or confirmed harmonic rhythm",
                              "Highest/lowest notes are outer-voice candidates, not confirmed melody/bass or hand assignments",
                              "Sustained notes can reflect pedal resonance; harmonic windows and gap-based phrase/section boundaries are unconfirmed hypotheses; formal labels remain unknown",
                              "Chord names are symbolic candidates; spelling may be enharmonically ambiguous"]}
    # Handle the case where 'time_grid' in piece.
    if "time_grid" in piece:
        # Use deepcopy to compute result['time_grid'].
        result["time_grid"] = deepcopy(piece["time_grid"])
    # Handle the case where 'annotations' in piece.
    if "annotations" in piece:
        # Use deepcopy to compute result['annotations'].
        result["annotations"] = deepcopy(piece["annotations"])
    # Handle the case where 'constraints' in piece.
    if "constraints" in piece:
        # Use deepcopy to compute result['constraints'].
        result["constraints"] = deepcopy(piece["constraints"])
    # Handle the case where 'protection' in piece.
    if "protection" in piece:
        # Use deepcopy to compute result['protection'].
        result["protection"] = deepcopy(piece["protection"])
    # Process i, group from enumerate(groups).
    for i, group in enumerate(groups):
        start = group[0]["start"]
        # Choose end based on i + 1 < len(groups).
        end = groups[i + 1][0]["start"] if i + 1 < len(groups) else max(n["end"] for n in group)
        # Compare new attacks with notes still sounding at this window's start.
        active = [n for n in notes if n["start"] <= start + 0.001 and n["end"] > start + 0.001]
        # Index the selected entries as by id.
        by_id = {n["id"]: n for n in active + group}
        candidates = []
        # Process each selected, basis.
        for selected, basis in ((group, "new_onsets"), (list(by_id.values()), "onsets_plus_sustained")):
            # Use chord candidate to compute candidate.
            candidate = chord_candidate(selected, basis)
            if candidate and not any(c["note_ids"] == candidate["note_ids"] for c in candidates):
                # Collect candidate in candidates.
                candidates.append(candidate)
        # Collect this entry in result['segments'].
        result["segments"].append({"id": "s%04d" % i, "start": start, "end": end,
                                   "measure": None, "note_ids": [n["id"] for n in group], "chord_candidates": candidates})
        # Assemble the tuple for top, bottom.
        top, bottom = max(group, key=lambda n: n["pitch"]), min(group, key=lambda n: n["pitch"])
        # Collect this entry in result['outer_voice_candidates'].
        result["outer_voice_candidates"].append({"start": start, "top_note_id": top["id"], "bottom_note_id": bottom["id"],
                                                  "top": note_name(top["pitch"]), "bottom": note_name(bottom["pitch"]), "confirmed": False})
    # Handle the case where len(notes) >= 8 and len({n['pitch'] % 12 for n in notes}) >= 4.
    if len(notes) >= 8 and len({n["pitch"] % 12 for n in notes}) >= 4:
        # Use stream on stream to compute score.
        score = stream.Stream()
        # Proportional durations are adequate for a duration-weighted profile; no beat claim.
        for n in notes:
            # Use note on m21note to compute item.
            item = m21note.Note(n["pitch"], quarterLength=max(0.01, n["end"] - n["start"]))
            # Insert on score.
            score.insert(n["start"], item)
        # Use analyze on score to compute key.
        key = score.analyze("key")
        # Combine the values for candidates.
        candidates = [key] + list(key.alternateInterpretations[:2])
        result["key"] = {"status": "candidate", "method": "music21 duration-weighted key profile",
                         "candidates": [{"name": str(k), "correlation": float(k.correlationCoefficient), "confidence": None} for k in candidates]}
    result["quality_review"], result["review_flags"] = review_quality(piece)
    # Use review state to compute result['listening_review'].
    result['listening_review'] = review_state(piece)
    # Collect the selected entries as tops.
    tops = [max(g, key=lambda n: n["pitch"]) for g in groups]
    # Create patterns buckets on first use.
    patterns = defaultdict(list)
    # Repeated three-attack interval/rhythm signatures are motif candidates only.
    for i in range(len(tops) - 2):
        a, b, c = tops[i:i + 3]
        # Divide to calculate ratio.
        ratio = (c["start"] - b["start"]) / max(0.001, b["start"] - a["start"])
        signature = (b["pitch"] - a["pitch"], c["pitch"] - b["pitch"], round(ratio, 1))
        # Collect this entry in patterns[signature].
        patterns[signature].append({"start": a["start"], "end": c["end"], "note_ids": [n["id"] for n in (a, b, c)]})
    # Process signature, occurrences from patterns.items().
    for signature, occurrences in patterns.items():
        # Handle the case where len(occurrences) > 1.
        if len(occurrences) > 1:
            # Collect this entry in result['motif_candidates'].
            result["motif_candidates"].append({"intervals": list(signature[:2]), "ioi_ratio": signature[2],
                                               "occurrences": occurrences, "status": "outer_voice_pattern_only"})
    # Use analyze rhythm to compute result['rhythm'].
    result["rhythm"] = analyze_rhythm(piece)
    # Use estimate voices to compute result['voice_candidates'].
    result["voice_candidates"] = estimate_voices(piece)
    # Use analyze melodic structure to compute result['melodic_structure'].
    result["melodic_structure"] = analyze_melodic_structure(piece)
    # Use analyze voice leading to compute result['voice_leading'].
    result["voice_leading"] = analyze_voice_leading(piece)
    # Use analyze harmony to compute result['harmony'].
    result["harmony"] = analyze_harmony(piece)
    # Use analyze functional harmony to compute result['functional_harmony'].
    result["functional_harmony"] = analyze_functional_harmony(piece, result["harmony"])
    # Attach locations.
    attach_locations(piece, result)
    return result
