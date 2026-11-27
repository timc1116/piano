"""Read-only, conservative continuity strands; no automatic annotation writes."""

import copy
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .annotations import empty_annotation
from .model import read_json, validate_piece, write_json


PARAMETERS = {"onset_tolerance_seconds": 0.08, "overlap_seconds": 0.08,
              "max_gap_seconds": 1.0, "max_interval_semitones": 12,
              "ambiguity_margin": 4.0, "gap_weight": 2.0, "minimum_strand_notes": 3}
LIMITATIONS = [
    "连续性线条不是已确认旋律、低音或手分配；最高音不自动视为旋律。",
    "代价不是概率，confidence未知；阈值未经真实钢琴录音校准。",
    "交错起音、长音/踏板、大跳和隐含交叉可能误连或断连；未知不代表没有声部。",
    "无确认锚点的多声部角色及左右手保持未知；单线条也可能是伴奏。",
    "候选不修改作品、已保存标签或锁；用户确认后才通过annotate保存。",
]


def _unknown(field, reason):
    """Represent insufficient evidence explicitly instead of inventing a label."""
    return {"value": None, "status": "unknown", "confidence": None,
            "alternatives": ["melody", "bass", "inner"] if field == "role" else ["left", "right"],
            "reason": reason, "anchor_note_ids": []}


# Estimate voices.
def estimate_voices(piece):
    """Build read-only continuity strands and role/hand hypotheses.

    Attacks are grouped by a fixed onset anchor. Each note considers only the
    first later onset group with eligible successors; link cost is semitone
    distance plus a penalty for positive silence. Links near the best incoming
    and outgoing costs stay ambiguous unless they are mutually unique. Crossed
    or unison rank transitions are also downgraded. Finally, chains become role
    candidates only with enough notes and unambiguous user anchors (except a
    single continuous line, which is merely a melody candidate). No annotation
    is written and no confidence probability is claimed.
    """
    # Validate piece.
    validate_piece(piece)
    p = PARAMETERS
    # Order the entries for notes.
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    # Index the selected entries as by id.
    by_id = {n["id"]: n for n in notes}
    groups, group_index = [], {}
    # Process n from notes.
    for n in notes:
        if not groups or n["start"] - groups[-1][0]["start"] > p["onset_tolerance_seconds"]:
            # Collect this entry in groups.
            groups.append([])
        # Collect n in groups[-1].
        groups[-1].append(n)
        # Subtract to find group_index[n['id']].
        group_index[n["id"]] = len(groups) - 1
    links, outgoing, incoming = [], defaultdict(list), defaultdict(list)
    # Process n from notes.
    for n in notes:
        # Process group from groups[group_index[n['id']] + 1:].
        for group in groups[group_index[n["id"]] + 1:]:
            # Handle the case where group[0]['start'] - n['end'] > p['max_gap_seconds'].
            if group[0]["start"] - n["end"] > p["max_gap_seconds"]:
                break
            # Collect the selected entries as eligible.
            eligible = [m for m in group if -p["overlap_seconds"] - 1e-9 <= m["start"] - n["end"]
                        <= p["max_gap_seconds"] + 1e-9]
            # Skip this entry when no eligible.
            if not eligible:
                continue
            # Process m from eligible.
            for m in eligible:
                # Use abs to compute interval.
                interval = abs(m["pitch"] - n["pitch"])
                # Skip this entry when interval > p['max_interval_semitones'].
                if interval > p["max_interval_semitones"]:
                    continue
                # Subtract to find gap.
                gap = m["start"] - n["end"]
                # Overlap is allowed; only positive gaps add to the continuity cost.
                edge = {"from_note_id": n["id"], "to_note_id": m["id"],
                        "interval_semitones": interval, "gap_seconds": gap,
                        "cost": interval + p["gap_weight"] * max(0, gap), "status": "alternative"}
                # Collect edge in links.
                links.append(edge)
                # Collect edge in outgoing[n['id']].
                outgoing[n["id"]].append(edge)
                # Collect edge in incoming[m['id']].
                incoming[m["id"]].append(edge)
            # Do not skip an inconvenient earlier group to force a pitch match.
            break

    def near(edges):
        """Retain alternatives within a fixed cost margin, not a probability band."""
        # Take the smallest value for best.
        best = min(e["cost"] for e in edges)
        return [e for e in edges if e["cost"] <= best + p["ambiguity_margin"] + 1e-9]

    # Index the selected entries as forward.
    forward = {ident: near(edges) for ident, edges in outgoing.items()}
    # Index the selected entries as backward.
    backward = {ident: near(edges) for ident, edges in incoming.items()}
    # Create ambiguous buckets on first use.
    ambiguous = defaultdict(set)
    # Process edge from links.
    for edge in links:
        a, b = edge["from_note_id"], edge["to_note_id"]
        # Handle the case where edge in forward[a] and edge in backward[b].
        if edge in forward[a] and edge in backward[b]:
            # Handle the case where len(forward[a]) == len(backward[b]) == 1.
            if len(forward[a]) == len(backward[b]) == 1:
                edge["status"] = "connected"
            else:
                edge["status"] = "ambiguous"
                # Collect 'competing_continuations' in ambiguous[a].
                ambiguous[a].add("competing_continuations")
                # Collect 'competing_continuations' in ambiguous[b].
                ambiguous[b].add("competing_continuations")
    # Rank-reversing admitted pairs are evidence of possible crossings, not resolved identities.
    transitions = defaultdict(list)
    # Process edge from links.
    for edge in links:
        # Handle the case where edge['status'] == 'connected'.
        if edge["status"] == "connected":
            # Append.
            transitions[(group_index[edge["from_note_id"]], group_index[edge["to_note_id"]])].append(edge)
    # Process edges from transitions.values().
    for edges in transitions.values():
        # Process i, edge from enumerate(edges).
        for i, edge in enumerate(edges):
            # Process other from edges[i + 1:].
            for other in edges[i + 1:]:
                a, b = by_id[edge["from_note_id"]], by_id[edge["to_note_id"]]
                c, d = by_id[other["from_note_id"]], by_id[other["to_note_id"]]
                # Handle the case where (a['pitch'] - c['pitch']) * (b['pitch'] - d['pitch']) <= 0.
                if (a["pitch"] - c["pitch"]) * (b["pitch"] - d["pitch"]) <= 0:
                    # Process item from (edge, other).
                    for item in (edge, other):
                        item["status"] = "ambiguous"
                        # Process key from ('from_note_id', 'to_note_id').
                        for key in ("from_note_id", "to_note_id"):
                            # Collect 'crossing_or_unison' in ambiguous[item[key]].
                            ambiguous[item[key]].add("crossing_or_unison")
    # Mutual-unique links form forward-only chains; ambiguous edges never join strands.
    successors = {e["from_note_id"]: e["to_note_id"] for e in links if e["status"] == "connected"}
    # Snapshot predecessors as a set.
    predecessors = set(successors.values())
    chains = []
    # Process n from notes.
    for n in notes:
        # Handle the case where n['id'] not in predecessors.
        if n["id"] not in predecessors:
            chain, ident = [], n["id"]
            # Keep processing while ident is not None.
            while ident is not None:
                # Collect ident in chain.
                chain.append(ident)
                # Look up ident on successors for ident.
                ident = successors.get(ident)
            # Collect chain in chains.
            chains.append(chain)
    # Saved annotations are anchors only; this read-only estimator never overwrites them.
    saved = {e["note_id"]: e for e in piece.get("annotations", {}).get("notes", [])}
    strands, rows = [], []
    # Process i, chain from enumerate(chains).
    for i, chain in enumerate(chains):
        strand = {"id": "voice-%04d" % i, "note_ids": chain,
                  "start": min(by_id[k]["start"] for k in chain),
                  "end": max(by_id[k]["end"] for k in chain),
                  "status": "candidate" if len(chain) >= p["minimum_strand_notes"] else "unknown",
                  "confidence": None}
        # Process field from ('role', 'hand').
        for field in ("role", "hand"):
            # Use unknown to compute suggestion.
            suggestion = _unknown(field, "insufficient_continuity")
            # Handle the case where len(chain) >= p['minimum_strand_notes'].
            if len(chain) >= p["minimum_strand_notes"]:
                # Collect the selected entries as anchors.
                anchors = [k for k in chain if k in saved and saved[k][field]["status"] == "user_confirmed"]
                # Deduplicate entries for values.
                values = {saved[k][field]["value"] for k in anchors}
                # Handle the case where any((k in ambiguous for k in chain)).
                if any(k in ambiguous for k in chain):
                    # Use unknown to compute suggestion.
                    suggestion = _unknown(field, "ambiguous_continuity")
                elif len(values) > 1:
                    # Use unknown to compute suggestion.
                    suggestion = _unknown(field, "conflicting_confirmed_labels")
                elif len(values) == 1 or (field == "role" and len(chains) == 1):
                    # Choose value based on values.
                    value = next(iter(values)) if values else "melody"
                    suggestion = {"value": value, "status": "candidate", "confidence": None,
                                  "alternatives": [], "reason": "confirmed_anchor_continuity" if values else "single_continuous_line",
                                  "anchor_note_ids": anchors}
                else:
                    # Use unknown to compute suggestion.
                    suggestion = _unknown(field, "unanchored_polyphony" if field == "role" else "hand_not_observable")
            strand[field] = suggestion
        # Collect strand in strands.
        strands.append(strand)
        # Process ident from chain.
        for ident in chain:
            # Collect this entry in rows.
            rows.append({"note_id": ident, "strand_id": strand["id"],
                         "saved_annotation": copy.deepcopy(saved.get(ident, empty_annotation(ident))),
                         "role": copy.deepcopy(strand["role"]), "hand": copy.deepcopy(strand["hand"]),
                         "ambiguity_reasons": sorted(ambiguous.get(ident, []))})
    return {"version": "1", "method": "mutual_continuity_v1", "parameters": dict(p),
            "source": {"piece_id": piece["piece_id"], "version_id": piece["version_id"],
                       "piece_sha256": hashlib.sha256(json.dumps(piece, sort_keys=True, allow_nan=False).encode()).hexdigest()},
            "status": "candidate" if any(s["status"] == "candidate" for s in strands) else "unknown",
            "confidence": None, "strands": strands, "notes": sorted(rows, key=lambda r: r["note_id"]),
            "links": links, "limitations": list(LIMITATIONS)}


def annotation_draft(candidates):
    """Prepare suggestions only for unlocked notes whose saved role/hand is unknown."""
    updates = []
    # Process row from candidates['notes'].
    for row in candidates["notes"]:
        saved = row["saved_annotation"]
        # Skip this entry when saved['locked'].
        if saved["locked"]:
            continue
        update = {"note_id": row["note_id"]}
        # Process field from ('role', 'hand').
        for field in ("role", "hand"):
            if saved[field]["status"] == "unknown" and row[field]["status"] == "candidate":
                update[field] = {"value": row[field]["value"], "status": "candidate"}
        # Handle the case where len(update) > 1.
        if len(update) > 1:
            # Collect update in updates.
            updates.append(update)
    return {"version": "1", "status": "candidate", "updates": updates}


def voices_markdown(candidates):
    # Assemble the list for lines.
    lines = ["## 声部连续性候选", "", "仅供核对，不自动确认角色或左右手，也不更改已保存标签与锁。", "",
             "| 线条 | 时间（秒） | 音符 ID | 角色候选 / 原因 | 手候选 / 原因 |",
             "| --- | --- | --- | --- | --- |"]
    # Process s from candidates['strands'].
    for s in candidates["strands"]:
        # Collect this entry in lines.
        lines.append("| %s | %.6g–%.6g | %s | %s / %s | %s / %s |" % (
            s["id"], s["start"], s["end"], ", ".join(s["note_ids"]),
            s["role"]["value"] or "未知", s["role"]["reason"], s["hand"]["value"] or "未知", s["hand"]["reason"]))
    # Handle the case where not candidates['notes'].
    if not candidates["notes"]:
        lines.append("无音符，保持未知。")
    # Process row from candidates['notes'].
    for row in candidates["notes"]:
        # Handle the case where row['ambiguity_reasons'].
        if row["ambiguity_reasons"]:
            # Collect this entry in lines.
            lines.append("- %s：%s；竞争连接见JSON links。" % (row["note_id"], ", ".join(row["ambiguity_reasons"])))
    # Accumulate lines for this step.
    lines += [""] + ["- " + s for s in candidates["limitations"]]
    return "\n".join(lines) + "\n"


# Estimate voices file.
def estimate_voices_file(source, output):
    # Use estimate voices to compute candidates.
    candidates = estimate_voices(read_json(source))
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Write json.
        write_json(output / "voice_candidates.json", candidates)
        # Use annotation draft to compute draft.
        draft = annotation_draft(candidates)
        # Write json.
        write_json(output / "annotation_plan.draft.json", draft)
        # Write text.
        (output / "report.md").write_text(voices_markdown(candidates) +
            "\n草稿status=candidate不能直接提交；先核对同一源作品版本，再按用户明确意见另存annotate计划。\n"
            "空updates表示无可建议项。完整来源指纹见voice_candidates.json的source。\n", encoding="utf-8")
        # Write json.
        write_json(output / "status.json", {"state": "complete", "stage": "voice_candidates", "confirmation": "pending_user"})
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
    return {"output": str(output.resolve()), "status": candidates["status"], "suggested_notes": len(draft["updates"])}
