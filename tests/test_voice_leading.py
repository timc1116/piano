import copy

import pytest

from piano_assistant.model import new_piece, validate_piece
from piano_assistant.voice_leading import analyze_voice_leading, voice_leading_markdown
from piano_assistant.analysis import analyze
from piano_assistant.report import critique_context, report_markdown


def fixture(groups, roles=None, step=0.5, duration=0.4):
    p = new_piece(__file__, "fixture", max(0, (len(groups) - 1) * step + duration))
    p["notes"] = [{"id": "%d_%d" % (i, j), "pitch": pitch, "start": i * step,
                   "end": i * step + duration, "velocity": 80, "velocity_source": "fixture"}
                  for i, group in enumerate(groups) for j, pitch in enumerate(group)]
    if roles:
        p["annotations"] = {"version": "1", "notes": [
            {"note_id": n["id"], "role": {"value": roles[int(n["id"].split("_")[1])], "status": "user_confirmed"},
             "hand": {"value": None, "status": "unknown"}, "locked": True} for n in p["notes"]]}
    return validate_piece(p)


def hypothesis(p, index=0):
    return analyze_voice_leading(p)["hypotheses"][index]


@pytest.mark.parametrize("delta,kind", [(0,"common_pitch"), (1,"semitone"), (-1,"semitone"),
    (2,"whole_tone"), (-2,"whole_tone"), (3,"leap_semitones"), (-7,"leap_semitones"), (24,"leap_semitones")])
def test_hand_calculated_single_line(delta, kind):
    p = fixture([[60], [60 + delta]], ["melody"])
    e, = hypothesis(p)["edges"]
    assert (e["from_note_id"], e["to_note_id"]) == ("0_0", "1_0")
    assert e["signed_semitones"] == delta and e["distance_kind"] == kind
    assert e["same_pitch_class"] == (delta % 12 == 0)
    assert e["status"] == "candidate" and not e["confirmed"] and e["confidence"] is None
    assert e["location"]["start"]["position"] is None
    if delta == 24:
        assert hypothesis(p, 1)["edges"] == []


@pytest.mark.parametrize("target,motion", [([50,74],"parallel_semitone"), ([50,75],"similar_semitone"),
    ([50,70],"contrary"), ([48,74],"oblique"), ([48,72],"stationary")])
def test_two_lines_known_arithmetic(target, motion):
    p = fixture([[48,72], target], ["bass","melody"])
    for h in analyze_voice_leading(p)["hypotheses"]:
        m, = h["motions"]
        assert m["motion"] == motion and m["status"] == "candidate"
        assert m["vertical_semitones"] == [24, target[1]-target[0]]
        assert len(set(m["note_ids"])) == 4


def test_role_crossing_is_conditional_and_graph_can_disagree():
    p = fixture([[60,72], [74,58]], ["melody","bass"])
    role, graph = analyze_voice_leading(p)["hypotheses"]
    m, = role["motions"]
    assert m["crossing"] and m["motion"] == "unknown" and m["conditional_motion"] == "contrary"
    assert m["status"] == "ambiguous"
    assert {(e["from_note_id"],e["to_note_id"]) for e in role["edges"]} != {
        (e["from_note_id"],e["to_note_id"]) for e in graph["edges"] if e["status"] == "candidate"}


def test_unison_boundary_unknown_even_with_roles():
    p = fixture([[60,72], [66,66]], ["melody","bass"])
    m, = hypothesis(p)["motions"]
    assert m["unison_boundary"] and m["motion"] == "unknown"
    assert hypothesis(p,1)["motions"] == []


@pytest.mark.parametrize("groups", [[[60,62],[61,63],[62,64]], [[60,60],[62,62]], [[60,72],[64,68],[68,64]]])
def test_graph_competition_preserved(groups):
    h = hypothesis(fixture(groups), 1)
    assert any(e["status"] == "ambiguous" for e in h["edges"])
    assert h["motions"] == []
    assert h["unpaired_note_ids"]
    assert "ambiguous" in voice_leading_markdown(analyze_voice_leading(fixture(groups)))


def test_multi_inner_role_never_selects_by_pitch_or_id():
    h = hypothesis(fixture([[60,67],[62,69]], ["inner","inner"]))
    assert len(h["edges"]) == 4 and all(e["status"] == "ambiguous" for e in h["edges"])
    assert h["motions"] == [] and h["status"] == "unknown"
    assert all("missing_or_multiple_role_notes" in e["reasons"] for e in h["edges"])


def test_unknown_role_blocks_role_condition_without_promoting_candidate():
    p = fixture([[48,72],[50,74]], ["bass","melody"])
    p["annotations"]["notes"][1]["role"]["status"] = "candidate"
    h = hypothesis(p)
    assert h["status"] == "unknown" and h["motions"] == []
    assert any("unconfirmed_roles_in_transition" in e["reasons"] for e in h["edges"])
    assert hypothesis(p,1)["status"] == "candidate"


def test_missing_role_does_not_skip_intervening_group():
    p = fixture([[60],[62],[64]], ["melody"])
    p["annotations"]["notes"][1]["role"]["value"] = "inner"
    h = hypothesis(p)
    assert h["edges"] == [] and h["status"] == "unknown"
    assert any("missing_or_multiple_role_notes" in d["reasons"] for d in h["diagnostics"])


@pytest.mark.parametrize("step,duration", [(2,0.4), (0.5,0.8)])
def test_time_gates_reject_even_confirmed_roles(step,duration):
    h = hypothesis(fixture([[60],[62]], ["melody"], step, duration))
    assert h["status"] == "unknown"
    assert "gap_or_overlap_outside_gate" in h["edges"][0]["reasons"]


def test_older_same_role_still_sounding_blocks_pair():
    p = fixture([[60],[62],[64]], ["inner"])
    p["notes"][0]["end"] = 1.3
    h = hypothesis(p)
    last = h["edges"][-1]
    assert last["status"] == "ambiguous" and last["evidence"]["held_note_ids"] == ["0_0"]


@pytest.mark.parametrize("groups", [[], [[60]], [[60],[90]], [[60,72]]])
def test_unknown_without_usable_edges(groups):
    r = analyze_voice_leading(fixture(groups))
    assert r["status"] == "unknown" and r["selected_hypothesis"] is None


def test_pedal_does_not_invent_common_tone_or_oblique_edge():
    p = fixture([[48,72],[74]], ["bass","melody"])
    p["notes"][0]["end"] = 0.9
    p["annotations"]["notes"][-1]["role"]["value"] = "melody"
    p["pedals"] = [{"time":0,"value":127},{"time":0.9,"value":0}]
    r = analyze_voice_leading(p)
    assert all(not h["motions"] for h in r["hypotheses"])
    assert all(e["distance_kind"] != "common_pitch" for h in r["hypotheses"] for e in h["edges"])


def test_protection_determinism_locations_and_reports():
    p = fixture([[48,72],[49,71],[56,71]], ["bass","melody"])
    p["time_grid"] = {"version":"1","status":"user_confirmed","origin_seconds":0.25,
        "tempo_map":[{"beat":0,"bpm":120}],"meter_map":[{"bar":1,"numerator":4,"denominator":4}],"pickup_quarters":0}
    before = copy.deepcopy(p)
    r = analyze_voice_leading(p)
    assert p == before and r == analyze_voice_leading(p)
    edges = r["hypotheses"][0]["edges"]
    assert edges[0]["location"]["start"]["status"] == "before_grid_origin"
    assert edges[0]["location"]["end"]["position"]["beat_in_bar"] == 1.5
    p["notes"].reverse()
    rr = analyze_voice_leading(p)
    assert r["hypotheses"] == rr["hypotheses"] and r["groups"] == rr["groups"]
    a = analyze(before)
    assert a["voice_leading"] == r
    assert "声部进行条件候选" in report_markdown(before,a)
    assert "voice_leading 的确认角色条件" in critique_context(before,a)
    assert "未确认" in voice_leading_markdown(r)
