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
    validate_piece(piece)
    p = PARAMETERS
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    by_id = {n["id"]: n for n in notes}
    groups, group_index = [], {}
    for n in notes:
        if not groups or n["start"] - groups[-1][0]["start"] > p["onset_tolerance_seconds"]:
            groups.append([])
        groups[-1].append(n)
        group_index[n["id"]] = len(groups) - 1
    links, outgoing, incoming = [], defaultdict(list), defaultdict(list)
    for n in notes:
        for group in groups[group_index[n["id"]] + 1:]:
            if group[0]["start"] - n["end"] > p["max_gap_seconds"]:
                break
            eligible = [m for m in group if -p["overlap_seconds"] - 1e-9 <= m["start"] - n["end"]
                        <= p["max_gap_seconds"] + 1e-9]
            if not eligible:
                continue
            for m in eligible:
                interval = abs(m["pitch"] - n["pitch"])
                if interval > p["max_interval_semitones"]:
                    continue
                gap = m["start"] - n["end"]
                # Overlap is allowed; only positive gaps add to the continuity cost.
                edge = {"from_note_id": n["id"], "to_note_id": m["id"],
                        "interval_semitones": interval, "gap_seconds": gap,
                        "cost": interval + p["gap_weight"] * max(0, gap), "status": "alternative"}
                links.append(edge)
                outgoing[n["id"]].append(edge)
                incoming[m["id"]].append(edge)
            # Do not skip an inconvenient earlier group to force a pitch match.
            break

    def near(edges):
        """Retain alternatives within a fixed cost margin, not a probability band."""
        best = min(e["cost"] for e in edges)
        return [e for e in edges if e["cost"] <= best + p["ambiguity_margin"] + 1e-9]

    forward = {ident: near(edges) for ident, edges in outgoing.items()}
    backward = {ident: near(edges) for ident, edges in incoming.items()}
    ambiguous = defaultdict(set)
    for edge in links:
        a, b = edge["from_note_id"], edge["to_note_id"]
        if edge in forward[a] and edge in backward[b]:
            if len(forward[a]) == len(backward[b]) == 1:
                edge["status"] = "connected"
            else:
                edge["status"] = "ambiguous"
                ambiguous[a].add("competing_continuations")
                ambiguous[b].add("competing_continuations")
    # Rank-reversing admitted pairs are evidence of possible crossings, not resolved identities.
    transitions = defaultdict(list)
    for edge in links:
        if edge["status"] == "connected":
            transitions[(group_index[edge["from_note_id"]], group_index[edge["to_note_id"]])].append(edge)
    for edges in transitions.values():
        for i, edge in enumerate(edges):
            for other in edges[i + 1:]:
                a, b = by_id[edge["from_note_id"]], by_id[edge["to_note_id"]]
                c, d = by_id[other["from_note_id"]], by_id[other["to_note_id"]]
                if (a["pitch"] - c["pitch"]) * (b["pitch"] - d["pitch"]) <= 0:
                    for item in (edge, other):
                        item["status"] = "ambiguous"
                        for key in ("from_note_id", "to_note_id"):
                            ambiguous[item[key]].add("crossing_or_unison")
    # Mutual-unique links form forward-only chains; ambiguous edges never join strands.
    successors = {e["from_note_id"]: e["to_note_id"] for e in links if e["status"] == "connected"}
    predecessors = set(successors.values())
    chains = []
    for n in notes:
        if n["id"] not in predecessors:
            chain, ident = [], n["id"]
            while ident is not None:
                chain.append(ident)
                ident = successors.get(ident)
            chains.append(chain)
    # Saved annotations are anchors only; this read-only estimator never overwrites them.
    saved = {e["note_id"]: e for e in piece.get("annotations", {}).get("notes", [])}
    strands, rows = [], []
    for i, chain in enumerate(chains):
        strand = {"id": "voice-%04d" % i, "note_ids": chain,
                  "start": min(by_id[k]["start"] for k in chain),
                  "end": max(by_id[k]["end"] for k in chain),
                  "status": "candidate" if len(chain) >= p["minimum_strand_notes"] else "unknown",
                  "confidence": None}
        for field in ("role", "hand"):
            suggestion = _unknown(field, "insufficient_continuity")
            if len(chain) >= p["minimum_strand_notes"]:
                anchors = [k for k in chain if k in saved and saved[k][field]["status"] == "user_confirmed"]
                values = {saved[k][field]["value"] for k in anchors}
                if any(k in ambiguous for k in chain):
                    suggestion = _unknown(field, "ambiguous_continuity")
                elif len(values) > 1:
                    suggestion = _unknown(field, "conflicting_confirmed_labels")
                elif len(values) == 1 or (field == "role" and len(chains) == 1):
                    value = next(iter(values)) if values else "melody"
                    suggestion = {"value": value, "status": "candidate", "confidence": None,
                                  "alternatives": [], "reason": "confirmed_anchor_continuity" if values else "single_continuous_line",
                                  "anchor_note_ids": anchors}
                else:
                    suggestion = _unknown(field, "unanchored_polyphony" if field == "role" else "hand_not_observable")
            strand[field] = suggestion
        strands.append(strand)
        for ident in chain:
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
    for row in candidates["notes"]:
        saved = row["saved_annotation"]
        if saved["locked"]:
            continue
        update = {"note_id": row["note_id"]}
        for field in ("role", "hand"):
            if saved[field]["status"] == "unknown" and row[field]["status"] == "candidate":
                update[field] = {"value": row[field]["value"], "status": "candidate"}
        if len(update) > 1:
            updates.append(update)
    return {"version": "1", "status": "candidate", "updates": updates}


def voices_markdown(candidates):
    lines = ["## 声部连续性候选", "", "仅供核对，不自动确认角色或左右手，也不更改已保存标签与锁。", "",
             "| 线条 | 时间（秒） | 音符 ID | 角色候选 / 原因 | 手候选 / 原因 |",
             "| --- | --- | --- | --- | --- |"]
    for s in candidates["strands"]:
        lines.append("| %s | %.6g–%.6g | %s | %s / %s | %s / %s |" % (
            s["id"], s["start"], s["end"], ", ".join(s["note_ids"]),
            s["role"]["value"] or "未知", s["role"]["reason"], s["hand"]["value"] or "未知", s["hand"]["reason"]))
    if not candidates["notes"]:
        lines.append("无音符，保持未知。")
    for row in candidates["notes"]:
        if row["ambiguity_reasons"]:
            lines.append("- %s：%s；竞争连接见JSON links。" % (row["note_id"], ", ".join(row["ambiguity_reasons"])))
    lines += [""] + ["- " + s for s in candidates["limitations"]]
    return "\n".join(lines) + "\n"


def estimate_voices_file(source, output):
    candidates = estimate_voices(read_json(source))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        write_json(output / "voice_candidates.json", candidates)
        draft = annotation_draft(candidates)
        write_json(output / "annotation_plan.draft.json", draft)
        (output / "report.md").write_text(voices_markdown(candidates) +
            "\n草稿status=candidate不能直接提交；先核对同一源作品版本，再按用户明确意见另存annotate计划。\n"
            "空updates表示无可建议项。完整来源指纹见voice_candidates.json的source。\n", encoding="utf-8")
        write_json(output / "status.json", {"state": "complete", "stage": "voice_candidates", "confirmation": "pending_user"})
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
    return {"output": str(output.resolve()), "status": candidates["status"], "suggested_notes": len(draft["updates"])}
