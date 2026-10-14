"""Conditional note-to-note motion, with separate role and continuity hypotheses."""

from collections import defaultdict
from copy import deepcopy
from itertools import combinations

from .model import validate_piece
from .rhythm import interval
from .time_grid import TimeGrid
from .voice_candidates import estimate_voices, PARAMETERS as VOICE_PARAMETERS


PARAMETERS = {"onset_tolerance_seconds": 0.08, "overlap_seconds": 0.08,
              "max_gap_seconds": 1.0, "leap_min_semitones": 3}
LIMITATIONS = [
    "所有配对与运动均为条件候选，角色确认不等于线条身份确认；confidence未知。",
    "确认角色视图只比较相邻起音组，要求两组全部角色已确认且该角色各有一个音，无其他同角色持续音。",
    "连续性视图沿用0.4-B图；歧义与非近优连接保留，不当作已选定运动；不同视图不合并或排名。",
    "共同音仅指配对的两个起音音高相同，不证明连续保持、同一手或听觉解决；八度位移不是共同音。",
    "跳进为绝对距离至少3半音的工程分组；缺少音名拼写，不能可靠恢复谱面级进、跳进或通用音程。",
    "parallel_semitone仅指同向等半音移动；同向不等半音不能排除谱面平行三度或六度。",
    "双线运动只比较相同起止组、四个不同音符且无配对歧义的两条边；交叉/同音另标未知，不据此判错。",
    "长音、交错节奏、踏板残响及隐含交叉可能漏配或误配；不推断持续音斜向运动、不确认功能解决。",
    "阈值未经真实录音校准，不写回事件、网格、标签、锁或约束；没有自动修改或风格优劣判断。",
]


def analyze_voice_leading(piece):
    validate_piece(piece)
    voices = estimate_voices(piece)
    notes = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    by_id = {n["id"]: n for n in notes}
    clock = TimeGrid(piece["time_grid"]) if "time_grid" in piece else None
    groups, indices = [], {}
    for n in notes:
        if not groups or n["start"] - groups[-1][0]["start"] > PARAMETERS["onset_tolerance_seconds"]:
            groups.append([])
        groups[-1].append(n)
        indices[n["id"]] = len(groups) - 1
    saved = {r["note_id"]: r["role"] for r in piece.get("annotations", {}).get("notes", [])}
    rows = {r["note_id"]: r for r in voices["notes"]}

    def confirmed_role(n):
        r = saved.get(n["id"], {})
        return r.get("value") if r.get("status") == "user_confirmed" else None

    def edge(a, b, status, reasons, **evidence):
        delta = b["pitch"] - a["pitch"]
        return {"from_note_id": a["id"], "to_note_id": b["id"],
                "from_group": indices[a["id"]], "to_group": indices[b["id"]],
                "from_pitch": a["pitch"], "to_pitch": b["pitch"],
                "start": a["start"], "end": b["start"],
                "location": interval(clock, a["start"], b["start"]),
                "gap_seconds": b["start"] - a["end"],
                "signed_semitones": delta, "absolute_semitones": abs(delta),
                "direction": "up" if delta > 0 else "down" if delta < 0 else "stationary",
                "distance_kind": "common_pitch" if delta == 0 else "semitone" if abs(delta) == 1
                    else "whole_tone" if abs(delta) == 2 else "leap_semitones",
                "same_pitch_class": delta % 12 == 0,
                "status": status, "confirmed": False, "confidence": None,
                "reasons": sorted(set(reasons)), "evidence": evidence}

    continuity = []
    for link in voices["links"]:
        a, b = by_id[link["from_note_id"]], by_id[link["to_note_id"]]
        reasons = rows[a["id"]]["ambiguity_reasons"] + rows[b["id"]]["ambiguity_reasons"]
        status = "candidate" if link["status"] == "connected" and not reasons else (
            "alternative" if link["status"] == "alternative" else "ambiguous")
        if status == "alternative":
            reasons = reasons + ["not_mutually_near_optimal"]
        continuity.append(edge(a, b, status, reasons, original_link=deepcopy(link),
                               from_strand_id=rows[a["id"]]["strand_id"],
                               to_strand_id=rows[b["id"]]["strand_id"],
                               from_saved_role=deepcopy(saved.get(a["id"])),
                               to_saved_role=deepcopy(saved.get(b["id"]))))

    role_edges, diagnostics = [], []
    for i, (left, right) in enumerate(zip(groups, groups[1:])):
        unknown = [n["id"] for n in left + right if confirmed_role(n) is None]
        for role in ("melody", "bass", "inner"):
            aa = [n for n in left if confirmed_role(n) == role]
            bb = [n for n in right if confirmed_role(n) == role]
            if not aa and not bb:
                continue
            reasons = []
            if unknown:
                reasons.append("unconfirmed_roles_in_transition")
            if len(aa) != 1 or len(bb) != 1:
                reasons.append("missing_or_multiple_role_notes")
            # An older still-sounding member makes the role polyphonic even if
            # each attack group contains just one new member of this role.
            members = {n["id"] for n in aa + bb}
            held = [n["id"] for n in notes if n["id"] not in members and confirmed_role(n) == role
                    and any(n["start"] < g[0]["start"] and n["end"] > g[0]["start"] for g in (left, right))]
            if held:
                reasons.append("other_role_note_still_active")
            for a in aa:
                for b in bb:
                    pair_reasons = list(reasons)
                    gap = b["start"] - a["end"]
                    if gap < -PARAMETERS["overlap_seconds"] - 1e-9 or gap > PARAMETERS["max_gap_seconds"] + 1e-9:
                        pair_reasons.append("gap_or_overlap_outside_gate")
                    role_edges.append(edge(a, b, "ambiguous" if pair_reasons else "candidate", pair_reasons,
                                           role=role, unknown_note_ids=unknown, held_note_ids=held))
            diagnostics.append({"from_group": i, "to_group": i + 1, "role": role,
                                "from_note_ids": [n["id"] for n in aa], "to_note_ids": [n["id"] for n in bb],
                                "unknown_note_ids": unknown, "held_note_ids": held, "reasons": reasons})

    hypotheses = []
    for ident, edges in (("confirmed_role_condition", role_edges), ("continuity_condition", continuity)):
        transitions = defaultdict(list)
        for j, e in enumerate(edges):
            e["id"] = ident + "-%05d" % j
            if e["status"] == "candidate":
                transitions[(e["from_group"], e["to_group"])].append(e)
        motions = []
        for (left, right), candidates in transitions.items():
            for a, b in combinations(candidates, 2):
                ids = [a["from_note_id"], a["to_note_id"], b["from_note_id"], b["to_note_id"]]
                if len(set(ids)) != 4:
                    continue
                x, y = a["signed_semitones"], b["signed_semitones"]
                before = b["from_pitch"] - a["from_pitch"]
                after = b["to_pitch"] - a["to_pitch"]
                crossing = before * after < 0
                unison = before == 0 or after == 0
                kind = ("stationary" if x == y == 0 else "oblique" if x == 0 or y == 0 else
                        "contrary" if x * y < 0 else "parallel_semitone" if x == y else "similar_semitone")
                motions.append({"edge_ids": [a["id"], b["id"]], "note_ids": ids,
                                "from_group": left, "to_group": right,
                                "signed_movements": [x, y], "vertical_semitones": [abs(before), abs(after)],
                                "conditional_motion": kind, "motion": "unknown" if crossing or unison else kind,
                                "crossing": crossing, "unison_boundary": unison,
                                "status": "ambiguous" if crossing or unison else "candidate",
                                "confirmed": False, "confidence": None,
                                "location": interval(clock, groups[left][0]["start"], groups[right][0]["start"])})
        used = {k for e in edges if e["status"] == "candidate" for k in (e["from_note_id"], e["to_note_id"])}
        hypotheses.append({"id": ident, "status": "candidate" if used else "unknown", "edges": edges,
                           "motions": motions, "unpaired_note_ids": sorted(set(by_id) - used),
                           "diagnostics": diagnostics if ident == "confirmed_role_condition" else [],
                           "candidate_edge_count": sum(e["status"] == "candidate" for e in edges)})
    return {"version": "1", "method": "conditional_note_motion_v1", "source": deepcopy(voices["source"]),
            "status": "candidate" if any(h["status"] == "candidate" for h in hypotheses) else "unknown",
            "selected_hypothesis": None, "confirmed": False, "confidence": None,
            "parameters": dict(PARAMETERS), "continuity_parameters": dict(VOICE_PARAMETERS),
            "groups": [{"id": i, "start": g[0]["start"], "note_ids": [n["id"] for n in g]} for i, g in enumerate(groups)],
            "hypotheses": hypotheses, "limitations": list(LIMITATIONS)}


def voice_leading_markdown(result):
    lines = ["## 声部进行条件候选（voice_leading）", "", "配对未获用户确认；所有数值仅在列出的配对条件下成立。", ""]
    for h in result["hypotheses"]:
        lines += ["### " + h["id"], "", "状态：%s；可用候选边 %d；未配对音符：%s。" % (
            h["status"], h["candidate_edge_count"], ", ".join(h["unpaired_note_ids"]) or "无"), "",
            "| 配对音符 | 起音秒数 | 半音位移 | 类型 | 状态 / 歧义 |", "| --- | --- | --- | --- | --- |"]
        for e in h["edges"][:80]:
            lines.append("| %s → %s | %.6g → %.6g | %+d | %s | %s / %s |" % (
                e["from_note_id"], e["to_note_id"], e["start"], e["end"], e["signed_semitones"],
                e["distance_kind"], e["status"], ", ".join(e["reasons"]) or "条件配对，未确认"))
        lines += ["", "双线运动（仅比较同一组转换的可用候选边）："]
        for m in h["motions"][:80]:
            lines.append("- %s：%s / %s；条件计算=%s；交叉=%s，同音边界=%s。" % (
                ", ".join(m["note_ids"]), m["motion"], m["status"], m["conditional_motion"], m["crossing"], m["unison_boundary"]))
        if not h["motions"]:
            lines.append("- 无可比较配对，保持未知；不代表没有声部运动。")
        lines.append("展示边 %d/%d、双线运动 %d/%d；完整证据和缺失/多音角色诊断见JSON，顺序不代表排名。" % (
            min(80, len(h["edges"])), len(h["edges"]), min(80, len(h["motions"])), len(h["motions"])))
    return "\n".join(lines + [""] + ["- " + x for x in result["limitations"]]) + "\n"
