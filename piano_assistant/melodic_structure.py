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
    start, end = min(n["start"] for n in notes), max(n["end"] for n in notes)
    return {"note_ids": [n["id"] for n in notes], "start": start, "end": end,
            "location": interval(clock, start, end)}


def _close(a, b):
    return len(a) == len(b) and all(abs(x-y) <= PARAMETERS["feature_tolerance"] for x, y in zip(a, b))


def _features(clock, notes):
    use_grid = clock is not None and all(n["start"] >= clock.grid["origin_seconds"] for n in notes)
    starts = [clock.seconds_to_beat(n["start"]) if use_grid else n["start"] for n in notes]
    ends = [clock.seconds_to_beat(n["end"]) if use_grid else n["end"] for n in notes]
    intervals = [b["pitch"]-a["pitch"] for a, b in zip(notes, notes[1:])]
    ioi = [b-a for a, b in zip(starts, starts[1:])]
    durations = [b-a for a, b in zip(starts, ends)]
    return {"pitches": [n["pitch"] for n in notes], "intervals_semitones": intervals,
            "contour": ["up" if v > 0 else "down" if v < 0 else "same" for v in intervals],
            "rhythm_basis": "quarter_beats" if use_grid else "seconds",
            "ioi": ioi, "durations": durations, "onset_coordinate": starts[0]}


def _relationship(a, b):
    if a["end"] > b["start"] or set(a["note_ids"]) & set(b["note_ids"]):
        return None
    av, bv = a["ioi"] + a["durations"], b["ioi"] + b["durations"]
    scale = bv[0] / av[0]
    rhythm = "same" if _close(av, bv) else "uniform_scale" if _close([v*scale for v in av], bv) else "changed"
    shift = b["pitches"][0] - a["pitches"][0]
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
    buckets = defaultdict(list)
    for f in fragments:
        buckets[(tuple(f["intervals_semitones"]), f["rhythm_basis"])].append(f)
    relations = []
    exhausted = False
    for bucket in buckets.values():
        for a, b in combinations(bucket, 2):
            if coverage["pair_checks"] >= PARAMETERS["max_pair_checks"]:
                coverage["truncation_reasons"].append("pair_check_limit")
                exhausted = True
                break
            coverage["pair_checks"] += 1
            relation = _relationship(a, b)
            if relation is not None:
                if len(relations) >= PARAMETERS["max_relationships"]:
                    coverage["truncation_reasons"].append("relationship_limit")
                    exhausted = True
                    break
                relation["id"] = "relationship-%04d" % len(relations)
                relations.append(relation)
        if exhausted:
            break
    # Consecutive, nonoverlapping fragments on one candidate strand only.
    lookup = {(f["strand_id"], f["offset"], len(f["note_ids"])): f for f in fragments}
    sequences = []
    for a in fragments:
        size = len(a["note_ids"])
        b = lookup.get((a["strand_id"], a["offset"]+size, size))
        c = lookup.get((a["strand_id"], a["offset"]+size*2, size))
        if b is None or c is None or any(f["rhythm_basis"] != a["rhythm_basis"] or
                f["intervals_semitones"] != a["intervals_semitones"] for f in (b,c)):
            continue
        ab, bc = _relationship(a,b), _relationship(b,c)
        if not ab or not bc or ab["kind"] != "transposed" or bc["kind"] != "transposed":
            continue
        if ab["shift_semitones"] != bc["shift_semitones"] or not _close(
                [b["onset_coordinate"]-a["onset_coordinate"]], [c["onset_coordinate"]-b["onset_coordinate"]]):
            continue
        if len(sequences) >= PARAMETERS["max_sequences"]:
            coverage["truncation_reasons"].append("sequence_limit")
            break
        sequences.append({"id": "sequence-%04d" % len(sequences), "strand_id": a["strand_id"],
                          "fragment_ids": [f["id"] for f in (a,b,c)],
                          "shift_semitones": ab["shift_semitones"], "status": "candidate",
                          "confidence": None, "confirmed": False})
    return relations, sequences


def _syncopation(clock, strands, by_id):
    rows = []
    for strand in strands:
        notes = [by_id[k] for k in strand["note_ids"]]
        for n in notes:
            row = {"note_id": n["id"], "strand_id": strand["id"], "status": "unknown",
                   "reason": "unusable_strand", "location": interval(clock,n["start"],n["end"]),
                   "crossed_pulse": None, "confidence": None, "confirmed": False}
            rows.append(row)
            if strand["status"] != "candidate":
                continue
            if clock is None or not clock.meters:
                row["reason"] = "no_confirmed_meter"
                continue
            if n["start"] < clock.grid["origin_seconds"]:
                row["reason"] = "before_grid_origin"
                continue
            start, end = clock.seconds_to_beat(n["start"]), clock.seconds_to_beat(n["end"])
            pos = clock.beat_to_position(start)
            if pos["bar"] == 0:
                row["reason"] = "pickup_metric_hierarchy_unknown"
                continue
            index = max(0, bisect_right(clock.bars, pos["bar"]) - 1)
            meter = clock.meters[index]
            signature = (meter["numerator"], meter["denominator"])
            pulse = 1.0 if signature in ((2,4),(3,4),(4,4)) else 1.5 if signature in ((6,8),(9,8),(12,8)) else None
            if pulse is None:
                row["reason"] = "unsupported_metric_hierarchy"
                continue
            if index+1 < len(clock.meters) and end > clock.meter_beats[index+1]:
                row["reason"] = "crosses_meter_change"
                continue
            bar_start = clock.position_to_beat(pos["bar"],1)
            offset = start-bar_start
            guard = PARAMETERS["pulse_guard_quarters"]
            row.update(status="not_detected", reason="on_or_near_main_pulse")
            if abs(offset-round(offset/pulse)*pulse) <= guard:
                continue
            target = bar_start + (math.floor(offset/pulse)+1)*pulse
            row["reason"] = "does_not_sustain_across_next_pulse"
            if end <= target + guard:
                continue
            row["reason"] = "strand_reattacks_on_target_pulse"
            if any(m["id"] != n["id"] and m["start"] >= clock.grid["origin_seconds"] and
                   abs(clock.seconds_to_beat(m["start"])-target) <= guard for m in notes):
                continue
            row.update(status="candidate", reason="off_pulse_sustain_across_main_pulse",
                       crossed_pulse=locate(clock,clock.beat_to_seconds(target)), pulse_quarters=pulse)
    return {"status": "candidate" if any(r["status"] == "candidate" for r in rows) else
            "not_detected" if any(r["status"] == "not_detected" for r in rows) else "unknown",
            "checks": rows, "confirmed": False, "confidence": None}


def _boundaries(clock, strands, by_id, rhythm):
    phrases, phrase_boundaries = [], []
    for strand in strands:
        if strand["status"] != "candidate":
            continue
        notes = [by_id[k] for k in strand["note_ids"]]
        cuts = []
        for i, (a,b) in enumerate(zip(notes,notes[1:])):
            if b["start"]-a["end"] >= PARAMETERS["phrase_gap_seconds"]:
                cuts.append(i+1)
                phrase_boundaries.append({"strand_id": strand["id"], "note_ids": [a["id"],b["id"]],
                    "start": a["end"], "end": b["start"], "location": interval(clock,a["end"],b["start"]),
                    "status": "candidate", "basis": "strand_note_gap"})
        if cuts:
            endpoints = [0]+cuts+[len(notes)]
            for left,right in zip(endpoints,endpoints[1:]):
                phrases.append(dict(_span(clock,notes[left:right]), strand_id=strand["id"],
                                    status="candidate", basis="strand_gap_partition", label=None))
    notes = sorted(by_id.values(), key=lambda n:(n["start"],n["pitch"],n["id"]))
    gaps = [g for g in rhythm["rest_candidates"] if g["kind"] == "internal" and
            g["duration_seconds"] >= PARAMETERS["section_gap_seconds"]]
    section_boundaries, sections = [], []
    for gap in gaps:
        adjacent = [n["id"] for n in notes if n["end"] == gap["start"] or n["start"] == gap["end"]]
        section_boundaries.append(dict(deepcopy(gap), note_ids=adjacent, status="candidate", basis="global_note_gap"))
    if gaps:
        starts = [notes[0]["start"]]+[g["end"] for g in gaps]
        ends = [g["start"] for g in gaps]+[max(n["end"] for n in notes)]
        for start,end in zip(starts,ends):
            members = [n for n in notes if start <= n["start"] < end]
            if members:
                sections.append(dict(_span(clock,members),status="candidate",label=None,basis="global_gap_partition"))
    return {"status": "candidate" if phrase_boundaries or section_boundaries else "unknown",
            "phrase_boundaries": phrase_boundaries, "phrase_candidates": phrases,
            "section_boundaries": section_boundaries, "section_candidates": sections,
            "form_label": None, "confirmed": False, "confidence": None}


def analyze_melodic_structure(piece):
    validate_piece(piece)
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    voices = estimate_voices(piece)
    by_id = {n["id"]: n for n in piece["notes"]}
    ambiguous = {r["note_id"] for r in voices["notes"] if r["ambiguity_reasons"]}
    strands, fragments = [], []
    coverage = {"eligible_fragment_count": 0, "pair_checks": 0, "truncation_reasons": []}
    for s in voices["strands"]:
        notes = [by_id[k] for k in s["note_ids"]]
        reasons = []
        if len(notes) < 3:
            reasons.append("fewer_than_three_notes")
        if any(n["id"] in ambiguous for n in notes):
            reasons.append("ambiguous_continuity")
        if s["role"]["reason"] == "conflicting_confirmed_labels":
            reasons.append("conflicting_confirmed_roles")
        strand = dict(_span(clock,notes), id=s["id"], status="unknown" if reasons else "candidate",
                      reasons=reasons, role=deepcopy(s["role"]), confirmed=False, confidence=None)
        strands.append(strand)
        if reasons:
            continue
        strand.update(_features(clock,notes))
        strand["note_locations"] = [{"note_id": n["id"], "location": interval(clock,n["start"],n["end"])} for n in notes]
        coverage["eligible_fragment_count"] += sum(max(0,len(notes)-size+1) for size in PARAMETERS["fragment_lengths"])
    # Deterministic chronological enumeration, with explicit bounded coverage.
    options = []
    for s in strands:
        if s["status"] != "candidate":
            continue
        for offset,k in enumerate(s["note_ids"]):
            options.append((by_id[k]["start"],s["id"],offset,s))
    for _, _, offset, s in sorted(options, key=lambda x:x[:3]):
        for size in PARAMETERS["fragment_lengths"]:
            ids = s["note_ids"][offset:offset+size]
            if len(ids) != size:
                continue
            if len(fragments) >= PARAMETERS["max_fragments"]:
                break
            notes = [by_id[k] for k in ids]
            fragments.append(dict(_span(clock,notes), **_features(clock,notes),
                                  id="fragment-%04d" % len(fragments), strand_id=s["id"], offset=offset,
                                  status="candidate", confirmed=False, confidence=None))
        if len(fragments) >= PARAMETERS["max_fragments"]:
            break
    if len(fragments) < coverage["eligible_fragment_count"]:
        coverage["truncation_reasons"].append("fragment_limit")
    relationships, sequences = _patterns(fragments,coverage)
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
    lookup = {f["id"]:f for f in result["fragments"]}
    rows = []
    for r in result["relationships"]:
        a,b = lookup[r["from_fragment_id"]],lookup[r["to_fragment_id"]]
        rows.append("%s → %s：%.6g–%.6g秒 [%s] → %.6g–%.6g秒 [%s]；%s，移调%d半音，节奏%s（%s）；跨线条=%s" % (
            a["id"],b["id"],a["start"],a["end"],", ".join(a["note_ids"]),b["start"],b["end"],", ".join(b["note_ids"]),
            r["kind"],r["shift_semitones"],r["rhythm_relation"],r["rhythm_basis"],not r["same_candidate_strand"]))
    def show(title, items):
        lines.extend(["", "%s：显示%d / %d项。" % (title,min(40,len(items)),len(items))])
        lines.extend("- "+s for s in items[:40])
        if not items:
            lines.append("无候选或证据不足；不表示不存在。")
    show("动机关系",rows)
    show("线条轮廓",["%s：%.6g–%.6g秒；%s；音程%s；轮廓%s；原因%s" % (
        s["id"],s["start"],s["end"],s["status"],s.get("intervals_semitones",[]),s.get("contour",[]),s["reasons"]) for s in result["strands"]])
    show("严格半音模进",["%s；%s；每次%d半音" % (s["strand_id"],", ".join(s["fragment_ids"]),s["shift_semitones"]) for s in result["sequence_candidates"]])
    show("切分检查",["%s：%.6g–%.6g秒；%s / %s" % (s["note_id"],s["location"]["start"]["seconds"],s["location"]["end"]["seconds"],s["status"],s["reason"]) for s in result["syncopation"]["checks"]])
    for key,title in (("phrase_boundaries","乐句边界"),("phrase_candidates","乐句跨度"),("section_boundaries","段落边界"),("section_candidates","段落跨度")):
        show(title,["%.6g–%.6g秒；%s；%s" % (s["start"],s["end"],", ".join(s["note_ids"]),s["basis"]) for s in result["structure"][key]])
    lines += [""]+["- "+s for s in result["limitations"]]
    return "\n".join(lines)+"\n"
