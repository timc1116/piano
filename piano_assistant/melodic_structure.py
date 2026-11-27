"""Read-only pattern relationships under explicit continuity and grid conditions."""

from bisect import bisect_right
from collections import defaultdict
from copy import deepcopy
from itertools import combinations
import math

from .model import validate_piece
from .rhythm import analyze_rhythm, interval, locate
from .time_grid import TimeGrid
from .voice_candidates import estimate_voices


PARAMETERS = {"fragment_lengths": [3, 4, 6], "feature_tolerance": 1e-6,
              "max_fragments": 600, "max_pair_checks": 50000,
              "max_relationships": 2000, "max_sequences": 200,
              "phrase_gap_seconds": 0.5, "section_gap_seconds": 1.0,
              "pulse_guard_quarters": 0.05}
LIMITATIONS = [
    "线条来自未确认连续性图；角色不是线条身份，未知角色不自动称旋律，真实准确率未验证。",
    "3/4/6音滑窗只是片段假设；半音音程相同不证明核心动机或作曲意图，跨线条关系不证明同一声部。",
    "exact_repeat仅指音高、起音间隔及原音符时长特征；不含力度、踏板、重音和听觉身份。秒级相同不证明谱面节奏相同。",
    "模进仅识别同线条三个连续片段的等半音移调，不覆盖调内模进、倒影或逆行。",
    "切分只检查指定主拍层次的弱位起音跨主拍延续；不涵盖所有切分、swing、重音或踏板听感。",
    "乐句/段落仅由原音符空隙提出，无终止/可听静音或正式曲式保证，不强制verse/chorus。",
    "长音、踏板、交错起音及隐藏交叉可导致误连/断连；阈值未校准，截断后不能声称完整搜索。",
]


def _span(clock, notes):
    # Assemble the tuple for start, end.
    start, end = min(n["start"] for n in notes), max(n["end"] for n in notes)
    return {"note_ids": [n["id"] for n in notes], "start": start, "end": end,
            "location": interval(clock, start, end)}


# Close.
def _close(a, b):
    return len(a) == len(b) and all(abs(x-y) <= PARAMETERS["feature_tolerance"] for x, y in zip(a, b))


def _features(clock, notes):
    use_grid = clock is not None and all(n["start"] >= clock.grid["origin_seconds"] for n in notes)
    # Collect the selected entries as starts.
    starts = [clock.seconds_to_beat(n["start"]) if use_grid else n["start"] for n in notes]
    # Collect the selected entries as ends.
    ends = [clock.seconds_to_beat(n["end"]) if use_grid else n["end"] for n in notes]
    # Collect the selected entries as intervals.
    intervals = [b["pitch"]-a["pitch"] for a, b in zip(notes, notes[1:])]
    # Collect the selected entries as ioi.
    ioi = [b-a for a, b in zip(starts, starts[1:])]
    # Collect the selected entries as durations.
    durations = [b-a for a, b in zip(starts, ends)]
    return {"pitches": [n["pitch"] for n in notes], "intervals_semitones": intervals,
            "contour": ["up" if v > 0 else "down" if v < 0 else "same" for v in intervals],
            "rhythm_basis": "quarter_beats" if use_grid else "seconds",
            "ioi": ioi, "durations": durations, "onset_coordinate": starts[0]}


def _relationship(a, b):
    # Exit early when a['end'] > b['start'] or set(a['note_ids']) & set(b['note_ids']).
    if a["end"] > b["start"] or set(a["note_ids"]) & set(b["note_ids"]):
        return None
    av, bv = a["ioi"] + a["durations"], b["ioi"] + b["durations"]
    # Divide to calculate scale.
    scale = bv[0] / av[0]
    # Choose rhythm based on _close(av, bv).
    rhythm = "same" if _close(av, bv) else "uniform_scale" if _close([v*scale for v in av], bv) else "changed"
    # Subtract to find shift.
    shift = b["pitches"][0] - a["pitches"][0]
    # Choose kind based on rhythm == 'same'.
    kind = ("exact_repeat" if shift == 0 else "transposed") if rhythm == "same" else (
        "rhythm_changed" if shift == 0 else "transposed_rhythm_changed")
    return {"from_fragment_id": a["id"], "to_fragment_id": b["id"],
            "strand_ids": [a["strand_id"], b["strand_id"]],
            "same_candidate_strand": a["strand_id"] == b["strand_id"],
            "kind": kind, "shift_semitones": shift, "rhythm_relation": rhythm,
            "rhythm_scale": scale if rhythm in ("same", "uniform_scale") else None,
            "rhythm_basis": a["rhythm_basis"], "status": "candidate", "confirmed": False,
            "confidence": None}


def _patterns(fragments, coverage):
    # Create buckets buckets on first use.
    buckets = defaultdict(list)
    # Process f from fragments.
    for f in fragments:
        # Append.
        buckets[(tuple(f["intervals_semitones"]), f["rhythm_basis"])].append(f)
    relations = []
    exhausted = False
    # Process bucket from buckets.values().
    for bucket in buckets.values():
        # Process a, b from combinations(bucket, 2).
        for a, b in combinations(bucket, 2):
            # Handle the case where coverage['pair_checks'] >= PARAMETERS['max_pair_checks'].
            if coverage["pair_checks"] >= PARAMETERS["max_pair_checks"]:
                # Collect 'pair_check_limit' in coverage['truncation_reasons'].
                coverage["truncation_reasons"].append("pair_check_limit")
                exhausted = True
                break
            coverage["pair_checks"] += 1
            # Use relationship to compute relation.
            relation = _relationship(a, b)
            # Use the available relation.
            if relation is not None:
                # Handle the case where len(relations) >= PARAMETERS['max_relationships'].
                if len(relations) >= PARAMETERS["max_relationships"]:
                    # Collect 'relationship_limit' in coverage['truncation_reasons'].
                    coverage["truncation_reasons"].append("relationship_limit")
                    exhausted = True
                    break
                # Use the remainder for relation['id'].
                relation["id"] = "relationship-%04d" % len(relations)
                # Collect relation in relations.
                relations.append(relation)
        # Handle the case where exhausted.
        if exhausted:
            break
    # Consecutive, nonoverlapping fragments on one candidate strand only.
    lookup = {(f["strand_id"], f["offset"], len(f["note_ids"])): f for f in fragments}
    sequences = []
    # Process a from fragments.
    for a in fragments:
        # Count items for size.
        size = len(a["note_ids"])
        # Use get on lookup to compute b.
        b = lookup.get((a["strand_id"], a["offset"]+size, size))
        # Use get on lookup to compute c.
        c = lookup.get((a["strand_id"], a["offset"]+size*2, size))
        if b is None or c is None or any(f["rhythm_basis"] != a["rhythm_basis"] or
                f["intervals_semitones"] != a["intervals_semitones"] for f in (b,c)):
            continue
        # Assemble the tuple for ab, bc.
        ab, bc = _relationship(a,b), _relationship(b,c)
        if not ab or not bc or ab["kind"] != "transposed" or bc["kind"] != "transposed":
            continue
        if ab["shift_semitones"] != bc["shift_semitones"] or not _close(
                [b["onset_coordinate"]-a["onset_coordinate"]], [c["onset_coordinate"]-b["onset_coordinate"]]):
            continue
        # Handle the case where len(sequences) >= PARAMETERS['max_sequences'].
        if len(sequences) >= PARAMETERS["max_sequences"]:
            # Collect 'sequence_limit' in coverage['truncation_reasons'].
            coverage["truncation_reasons"].append("sequence_limit")
            break
        # Collect this entry in sequences.
        sequences.append({"id": "sequence-%04d" % len(sequences), "strand_id": a["strand_id"],
                          "fragment_ids": [f["id"] for f in (a,b,c)],
                          "shift_semitones": ab["shift_semitones"], "status": "candidate",
                          "confidence": None, "confirmed": False})
    return relations, sequences


def _syncopation(clock, strands, by_id):
    rows = []
    # Process strand from strands.
    for strand in strands:
        # Collect the selected entries as notes.
        notes = [by_id[k] for k in strand["note_ids"]]
        # Process n from notes.
        for n in notes:
            row = {"note_id": n["id"], "strand_id": strand["id"], "status": "unknown",
                   "reason": "unusable_strand", "location": interval(clock,n["start"],n["end"]),
                   "crossed_pulse": None, "confidence": None, "confirmed": False}
            # Collect row in rows.
            rows.append(row)
            # Skip this entry when strand['status'] != 'candidate'.
            if strand["status"] != "candidate":
                continue
            # Handle the case where clock is None or not clock.meters.
            if clock is None or not clock.meters:
                row["reason"] = "no_confirmed_meter"
                continue
            # Handle the case where n['start'] < clock.grid['origin_seconds'].
            if n["start"] < clock.grid["origin_seconds"]:
                row["reason"] = "before_grid_origin"
                continue
            # Assemble the tuple for start, end.
            start, end = clock.seconds_to_beat(n["start"]), clock.seconds_to_beat(n["end"])
            # Use beat to position on clock to compute pos.
            pos = clock.beat_to_position(start)
            # Handle the case where pos['bar'] == 0.
            if pos["bar"] == 0:
                row["reason"] = "pickup_metric_hierarchy_unknown"
                continue
            # Take the largest value for index.
            index = max(0, bisect_right(clock.bars, pos["bar"]) - 1)
            meter = clock.meters[index]
            signature = (meter["numerator"], meter["denominator"])
            # Choose pulse based on signature in ((2, 4), (3, 4), (4, 4)).
            pulse = 1.0 if signature in ((2,4),(3,4),(4,4)) else 1.5 if signature in ((6,8),(9,8),(12,8)) else None
            # Handle a missing pulse.
            if pulse is None:
                row["reason"] = "unsupported_metric_hierarchy"
                continue
            if index+1 < len(clock.meters) and end > clock.meter_beats[index+1]:
                row["reason"] = "crosses_meter_change"
                continue
            # Use position to beat on clock to compute bar start.
            bar_start = clock.position_to_beat(pos["bar"],1)
            # Subtract to find offset.
            offset = start-bar_start
            guard = PARAMETERS["pulse_guard_quarters"]
            # Merge these entries into row.
            row.update(status="not_detected", reason="on_or_near_main_pulse")
            # Skip this entry when abs(offset - round(offset / pulse) * pulse) <= guard.
            if abs(offset-round(offset/pulse)*pulse) <= guard:
                continue
            # Combine the values for target.
            target = bar_start + (math.floor(offset/pulse)+1)*pulse
            row["reason"] = "does_not_sustain_across_next_pulse"
            # Skip this entry when end <= target + guard.
            if end <= target + guard:
                continue
            row["reason"] = "strand_reattacks_on_target_pulse"
            if any(m["id"] != n["id"] and m["start"] >= clock.grid["origin_seconds"] and
                   abs(clock.seconds_to_beat(m["start"])-target) <= guard for m in notes):
                continue
            # Merge these entries into row.
            row.update(status="candidate", reason="off_pulse_sustain_across_main_pulse",
                       crossed_pulse=locate(clock,clock.beat_to_seconds(target)), pulse_quarters=pulse)
    return {"status": "candidate" if any(r["status"] == "candidate" for r in rows) else
            "not_detected" if any(r["status"] == "not_detected" for r in rows) else "unknown",
            "checks": rows, "confirmed": False, "confidence": None}


def _boundaries(clock, strands, by_id, rhythm):
    phrases, phrase_boundaries = [], []
    # Process strand from strands.
    for strand in strands:
        # Skip this entry when strand['status'] != 'candidate'.
        if strand["status"] != "candidate":
            continue
        # Collect the selected entries as notes.
        notes = [by_id[k] for k in strand["note_ids"]]
        cuts = []
        # Process i, a, b from enumerate(zip(notes, notes[1:])).
        for i, (a,b) in enumerate(zip(notes,notes[1:])):
            # Handle the case where b['start'] - a['end'] >= PARAMETERS['phrase_gap_seconds'].
            if b["start"]-a["end"] >= PARAMETERS["phrase_gap_seconds"]:
                # Collect i + 1 in cuts.
                cuts.append(i+1)
                # Collect this entry in phrase boundaries.
                phrase_boundaries.append({"strand_id": strand["id"], "note_ids": [a["id"],b["id"]],
                    "start": a["end"], "end": b["start"], "location": interval(clock,a["end"],b["start"]),
                    "status": "candidate", "basis": "strand_note_gap"})
        # Handle the case where cuts.
        if cuts:
            # Combine the values for endpoints.
            endpoints = [0]+cuts+[len(notes)]
            # Process left, right from zip(endpoints, endpoints[1:]).
            for left,right in zip(endpoints,endpoints[1:]):
                # Collect this entry in phrases.
                phrases.append(dict(_span(clock,notes[left:right]), strand_id=strand["id"],
                                    status="candidate", basis="strand_gap_partition", label=None))
    # Order the entries for notes.
    notes = sorted(by_id.values(), key=lambda n:(n["start"],n["pitch"],n["id"]))
    # Collect the selected entries as gaps.
    gaps = [g for g in rhythm["rest_candidates"] if g["kind"] == "internal" and
            g["duration_seconds"] >= PARAMETERS["section_gap_seconds"]]
    section_boundaries, sections = [], []
    # Process gap from gaps.
    for gap in gaps:
        # Collect the selected entries as adjacent.
        adjacent = [n["id"] for n in notes if n["end"] == gap["start"] or n["start"] == gap["end"]]
        # Collect this entry in section boundaries.
        section_boundaries.append(dict(deepcopy(gap), note_ids=adjacent, status="candidate", basis="global_note_gap"))
    # Handle the case where gaps.
    if gaps:
        # Combine the values for starts.
        starts = [notes[0]["start"]]+[g["end"] for g in gaps]
        # Combine the values for ends.
        ends = [g["start"] for g in gaps]+[max(n["end"] for n in notes)]
        # Process start, end from zip(starts, ends).
        for start,end in zip(starts,ends):
            # Collect the selected entries as members.
            members = [n for n in notes if start <= n["start"] < end]
            # Handle the case where members.
            if members:
                # Collect this entry in sections.
                sections.append(dict(_span(clock,members),status="candidate",label=None,basis="global_gap_partition"))
    return {"status": "candidate" if phrase_boundaries or section_boundaries else "unknown",
            "phrase_boundaries": phrase_boundaries, "phrase_candidates": phrases,
            "section_boundaries": section_boundaries, "section_candidates": sections,
            "form_label": None, "confirmed": False, "confidence": None}


def analyze_melodic_structure(piece):
    # Validate piece.
    validate_piece(piece)
    # Choose clock based on 'time_grid' in piece.
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    # Use estimate voices to compute voices.
    voices = estimate_voices(piece)
    # Index the selected entries as by id.
    by_id = {n["id"]: n for n in piece["notes"]}
    # Deduplicate entries for ambiguous.
    ambiguous = {r["note_id"] for r in voices["notes"] if r["ambiguity_reasons"]}
    strands, fragments = [], []
    coverage = {"eligible_fragment_count": 0, "pair_checks": 0, "truncation_reasons": []}
    # Process s from voices['strands'].
    for s in voices["strands"]:
        # Collect the selected entries as notes.
        notes = [by_id[k] for k in s["note_ids"]]
        reasons = []
        # Handle the case where len(notes) < 3.
        if len(notes) < 3:
            # Collect 'fewer_than_three_notes' in reasons.
            reasons.append("fewer_than_three_notes")
        # Handle the case where any((n['id'] in ambiguous for n in notes)).
        if any(n["id"] in ambiguous for n in notes):
            # Collect 'ambiguous_continuity' in reasons.
            reasons.append("ambiguous_continuity")
        # Handle the case where s['role']['reason'] == 'conflicting_confirmed_labels'.
        if s["role"]["reason"] == "conflicting_confirmed_labels":
            # Collect 'conflicting_confirmed_roles' in reasons.
            reasons.append("conflicting_confirmed_roles")
        # Snapshot strand as a dict.
        strand = dict(_span(clock,notes), id=s["id"], status="unknown" if reasons else "candidate",
                      reasons=reasons, role=deepcopy(s["role"]), confirmed=False, confidence=None)
        # Collect strand in strands.
        strands.append(strand)
        # Skip this entry when reasons.
        if reasons:
            continue
        # Merge these entries into strand.
        strand.update(_features(clock,notes))
        # Collect the selected entries as strand['note_locations'].
        strand["note_locations"] = [{"note_id": n["id"], "location": interval(clock,n["start"],n["end"])} for n in notes]
        # Accumulate coverage['eligible_fragment_count'] for this step.
        coverage["eligible_fragment_count"] += sum(max(0,len(notes)-size+1) for size in PARAMETERS["fragment_lengths"])
    # Deterministic chronological enumeration, with explicit bounded coverage.
    options = []
    # Process s from strands.
    for s in strands:
        # Skip this entry when s['status'] != 'candidate'.
        if s["status"] != "candidate":
            continue
        # Process offset, k from enumerate(s['note_ids']).
        for offset,k in enumerate(s["note_ids"]):
            # Collect by_id[k]['start'], s['id'], offset, s in options.
            options.append((by_id[k]["start"],s["id"],offset,s))
    # Process , , offset, s from sorted(options, key=lambda x: x[:3]).
    for _, _, offset, s in sorted(options, key=lambda x:x[:3]):
        # Process size from PARAMETERS['fragment_lengths'].
        for size in PARAMETERS["fragment_lengths"]:
            ids = s["note_ids"][offset:offset+size]
            # Skip this entry when len(ids) != size.
            if len(ids) != size:
                continue
            # Handle the case where len(fragments) >= PARAMETERS['max_fragments'].
            if len(fragments) >= PARAMETERS["max_fragments"]:
                break
            # Collect the selected entries as notes.
            notes = [by_id[k] for k in ids]
            # Collect this entry in fragments.
            fragments.append(dict(_span(clock,notes), **_features(clock,notes),
                                  id="fragment-%04d" % len(fragments), strand_id=s["id"], offset=offset,
                                  status="candidate", confirmed=False, confidence=None))
        # Handle the case where len(fragments) >= PARAMETERS['max_fragments'].
        if len(fragments) >= PARAMETERS["max_fragments"]:
            break
    # Handle the case where len(fragments) < coverage['eligible_fragment_count'].
    if len(fragments) < coverage["eligible_fragment_count"]:
        # Collect 'fragment_limit' in coverage['truncation_reasons'].
        coverage["truncation_reasons"].append("fragment_limit")
    # Use patterns to compute relationships, sequences.
    relationships, sequences = _patterns(fragments,coverage)
    # Merge these entries into coverage.
    coverage.update(retained_fragment_count=len(fragments), complete=not coverage["truncation_reasons"])
    return {"version": "1", "method": "continuity_conditioned_patterns_v1", "status": "candidate" if fragments else "unknown",
            "confirmed": False, "confidence": None, "parameters": deepcopy(PARAMETERS), "coverage": coverage,
            "strands": strands, "fragments": fragments, "relationships": relationships, "sequence_candidates": sequences,
            "syncopation": _syncopation(clock,strands,by_id),
            "structure": _boundaries(clock,strands,by_id,analyze_rhythm(piece)), "limitations": list(LIMITATIONS)}


def melodic_structure_markdown(result):
    lines = ["## 旋律、节奏与段落条件候选", "", "melodic_structure：全部未确认，角色不等于线条身份。", "",
             "搜索覆盖：%s；保留片段 %d / %d；关系检查 %d；截断原因 %s。" % (
                 "完整（仅声明窗口范围）" if result["coverage"]["complete"] else "部分",
                 result["coverage"]["retained_fragment_count"], result["coverage"]["eligible_fragment_count"],
                 result["coverage"]["pair_checks"], ", ".join(result["coverage"]["truncation_reasons"]) or "无")]
    # Index the selected entries as lookup.
    lookup = {f["id"]:f for f in result["fragments"]}
    rows = []
    # Process r from result['relationships'].
    for r in result["relationships"]:
        a,b = lookup[r["from_fragment_id"]],lookup[r["to_fragment_id"]]
        # Collect this entry in rows.
        rows.append("%s → %s：%.6g–%.6g秒 [%s] → %.6g–%.6g秒 [%s]；%s，移调%d半音，节奏%s（%s）；跨线条=%s" % (
            a["id"],b["id"],a["start"],a["end"],", ".join(a["note_ids"]),b["start"],b["end"],", ".join(b["note_ids"]),
            r["kind"],r["shift_semitones"],r["rhythm_relation"],r["rhythm_basis"],not r["same_candidate_strand"]))
    # Show.
    def show(title, items):
        # Merge these entries into lines.
        lines.extend(["", "%s：显示%d / %d项。" % (title,min(40,len(items)),len(items))])
        # Merge these entries into lines.
        lines.extend("- "+s for s in items[:40])
        # Handle the case where no items.
        if not items:
            lines.append("无候选或证据不足；不表示不存在。")
    # Show.
    show("动机关系",rows)
    # Show.
    show("线条轮廓",["%s：%.6g–%.6g秒；%s；音程%s；轮廓%s；原因%s" % (
        s["id"],s["start"],s["end"],s["status"],s.get("intervals_semitones",[]),s.get("contour",[]),s["reasons"]) for s in result["strands"]])
    # Show.
    show("严格半音模进",["%s；%s；每次%d半音" % (s["strand_id"],", ".join(s["fragment_ids"]),s["shift_semitones"]) for s in result["sequence_candidates"]])
    # Show.
    show("切分检查",["%s：%.6g–%.6g秒；%s / %s" % (s["note_id"],s["location"]["start"]["seconds"],s["location"]["end"]["seconds"],s["status"],s["reason"]) for s in result["syncopation"]["checks"]])
    # Process each key, title.
    for key,title in (("phrase_boundaries","乐句边界"),("phrase_candidates","乐句跨度"),("section_boundaries","段落边界"),("section_candidates","段落跨度")):
        # Show.
        show(title,["%.6g–%.6g秒；%s；%s" % (s["start"],s["end"],", ".join(s["note_ids"]),s["basis"]) for s in result["structure"][key]])
    # Accumulate lines for this step.
    lines += [""]+["- "+s for s in result["limitations"]]
    return "\n".join(lines)+"\n"
