import copy

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.model import new_piece, validate_piece
from piano_assistant.melodic_structure import analyze_melodic_structure, PARAMETERS
from piano_assistant.report import report_markdown, critique_context
from piano_assistant.time_grid import TimeGrid


def fixture(pitches, starts=None, durations=None):
    starts = starts if starts is not None else [i*0.5 for i in range(len(pitches))]
    durations = durations if durations is not None else [0.3]*len(pitches)
    p = new_piece(__file__, "fixture", max([s+d for s,d in zip(starts,durations)]+[0]))
    p["notes"] = [{"id":"n%d" % i, "pitch":pitch, "start":start, "end":start+duration,
                   "velocity":80, "velocity_source":"fixture"}
                  for i,(pitch,start,duration) in enumerate(zip(pitches,starts,durations))]
    return validate_piece(p)


def grid(meter=(4,4), origin=0, pickup=0, tempi=None):
    return {"version":"1","status":"user_confirmed","origin_seconds":origin,
            "tempo_map":tempi or [{"beat":0,"bpm":120}],
            "meter_map":[] if meter is None else [{"bar":1,"numerator":meter[0],"denominator":meter[1]}],
            "pickup_quarters":pickup}


def matching(result, left=("n0","n1","n2"), right=("n3","n4","n5")):
    by_id = {f["id"]:f for f in result["fragments"]}
    return [r for r in result["relationships"] if tuple(by_id[r["from_fragment_id"]]["note_ids"]) == left
            and tuple(by_id[r["to_fragment_id"]]["note_ids"]) == right]


@pytest.mark.parametrize("shift,kind",[(0,"exact_repeat"),(5,"transposed"),(-7,"transposed"),(12,"transposed")])
def test_hand_calculated_repeat_and_transposition(shift,kind):
    # Separate strands when the return leap exceeds the continuity gate;
    # matching then remains similarity, without asserting the same voice.
    p = fixture([60,62,61,60+shift,62+shift,61+shift])
    r, = matching(analyze_melodic_structure(p))
    assert (r["kind"],r["shift_semitones"],r["rhythm_relation"]) == (kind,shift,"same")
    assert r["rhythm_basis"] == "seconds" and r["confidence"] is None and not r["confirmed"]


@pytest.mark.parametrize("shift,kind",[(0,"rhythm_changed"),(3,"transposed_rhythm_changed")])
def test_nonuniform_rhythm_is_not_exact(shift,kind):
    p = fixture([60,62,61,60+shift,62+shift,61+shift], [0,.5,1,1.5,2,2.8])
    r, = matching(analyze_melodic_structure(p))
    assert r["kind"] == kind and r["rhythm_relation"] == "changed" and r["rhythm_scale"] is None


def test_uniform_scale_and_final_duration_count():
    p = fixture([60,62,61]*2,[0,.5,1,1.5,2.5,3.5],[.3,.3,.3,.6,.6,.6])
    r, = matching(analyze_melodic_structure(p))
    assert r["kind"] == "rhythm_changed" and r["rhythm_relation"] == "uniform_scale"
    assert r["rhythm_scale"] == pytest.approx(2)
    p["notes"][-1]["end"] -= .1
    r, = matching(analyze_melodic_structure(p))
    assert r["rhythm_relation"] == "changed"


def test_identical_ioi_but_last_duration_differs():
    p = fixture([60,62,61]*2,durations=[.3]*5+[.2])
    r, = matching(analyze_melodic_structure(p))
    assert r["kind"] == "rhythm_changed" and r["rhythm_relation"] == "changed"


def test_same_contour_is_not_same_intervals():
    result = analyze_melodic_structure(fixture([60,62,61,60,64,61]))
    assert not matching(result)
    assert result["fragments"][0]["contour"] == ["up","down"]
    assert result["fragments"][0]["intervals_semitones"] == [2,-1]


def test_shared_notes_and_temporal_overlap_are_excluded():
    p = fixture([60]*9)
    result = analyze_melodic_structure(p)
    fragments = {f["id"]:f for f in result["fragments"]}
    assert result["relationships"]
    for r in result["relationships"]:
        a,b = fragments[r["from_fragment_id"]],fragments[r["to_fragment_id"]]
        assert not set(a["note_ids"]) & set(b["note_ids"])
        assert a["end"] <= b["start"]


def test_three_consecutive_shifted_patterns_form_sequence():
    result = analyze_melodic_structure(fixture([60,62,61,62,64,63,64,66,65]))
    seq = result["sequence_candidates"]
    assert len(seq) == 1 and seq[0]["shift_semitones"] == 2
    by_id = {f["id"]:f for f in result["fragments"]}
    assert [by_id[k]["note_ids"] for k in seq[0]["fragment_ids"]] == [["n0","n1","n2"],["n3","n4","n5"],["n6","n7","n8"]]


@pytest.mark.parametrize("pitches",[[60,62,61]*3,[60,62,61,62,64,63,65,67,66]])
def test_zero_or_unequal_shift_is_not_sequence(pitches):
    assert not analyze_melodic_structure(fixture(pitches))["sequence_candidates"]


def test_sequence_requires_rhythm_and_regular_spacing():
    p = fixture([60,62,61,62,64,63,64,66,65])
    for n in p["notes"][6:]:
        n["start"] += .2
        n["end"] += .2
    p["duration_seconds"] += .2
    assert not analyze_melodic_structure(p)["sequence_candidates"]


def test_confirmed_grid_normalizes_tempo_change_without_quantizing():
    p = fixture([60,62,61]*2,[0,.5,1,1.5,2.5,3.5],[.3,.3,.3,.6,.6,.6])
    p["time_grid"] = grid(tempi=[{"beat":0,"bpm":120},{"beat":3,"bpm":60}])
    before = copy.deepcopy(p)
    r, = matching(analyze_melodic_structure(p))
    assert r["kind"] == "exact_repeat" and r["rhythm_basis"] == "quarter_beats"
    assert p == before


def test_pre_origin_different_rhythm_units_do_not_compare():
    p = fixture([60,62,61]*2)
    p["time_grid"] = grid(origin=1.5)
    r = analyze_melodic_structure(p)
    assert not matching(r)
    assert {f["rhythm_basis"] for f in r["fragments"]} == {"seconds","quarter_beats"}


def test_unknown_meter_can_compare_beats_but_not_syncopation():
    p = fixture([60,62,61]*2)
    p["time_grid"] = grid(None)
    r = analyze_melodic_structure(p)
    assert matching(r)[0]["rhythm_basis"] == "quarter_beats"
    assert r["syncopation"]["status"] == "unknown"
    assert all(f["location"]["start"]["position"] is None for f in r["fragments"])


@pytest.mark.parametrize("pitches",[[],[60],[60,62]])
def test_insufficient_notes_remain_unknown(pitches):
    r = analyze_melodic_structure(fixture(pitches))
    assert r["status"] == "unknown" and not r["fragments"] and not r["relationships"]
    assert r["structure"]["form_label"] is None


def test_competing_inner_roles_do_not_create_melody():
    p = fixture([60,62,61,63,62,64],[0,0,.5,.5,1,1])
    p["annotations"] = {"version":"1","notes":[{"note_id":n["id"],"role":{"value":"inner","status":"user_confirmed"},
        "hand":{"value":None,"status":"unknown"},"locked":True} for n in p["notes"]]}
    r = analyze_melodic_structure(p)
    assert not r["fragments"] and any("ambiguous_continuity" in s["reasons"] for s in r["strands"])


def test_conflicting_roles_reject_whole_strand():
    p = fixture([60,62,61]*2)
    p["annotations"] = {"version":"1","notes":[{"note_id":"n%d"%i,"role":{"value":role,"status":"user_confirmed"},
        "hand":{"value":None,"status":"unknown"},"locked":False} for i,role in [(0,"melody"),(5,"bass")]]}
    r = analyze_melodic_structure(p)
    assert not r["fragments"] and r["strands"][0]["reasons"] == ["conflicting_confirmed_roles"]


def test_cross_strand_similarity_is_explicit():
    p = fixture([60,62,61]*2,[0,.5,1,4,4.5,5])
    r = analyze_melodic_structure(p)
    relation, = matching(r)
    assert relation["kind"] == "exact_repeat" and not relation["same_candidate_strand"]
    assert not r["sequence_candidates"]
    assert all(s["role"]["status"] == "unknown" for s in r["strands"])


@pytest.mark.parametrize("meter,pulse",[((2,4),1),((3,4),1),((4,4),1),((6,8),1.5),((9,8),1.5),((12,8),1.5)])
def test_supported_meter_offpulse_sustain(meter,pulse):
    p = fixture([60,62,61],[pulse*.25,pulse*.75,pulse*1.25],[pulse*.45]*3)
    p["time_grid"] = grid(meter)
    rows = analyze_melodic_structure(p)["syncopation"]["checks"]
    assert all(r["status"] == "candidate" for r in rows)
    assert rows[0]["crossed_pulse"]["beat"] == pulse
    assert rows[0]["pulse_quarters"] == pulse


def test_short_offbeat_and_onbeat_are_not_syncopation():
    p = fixture([60,62,61],[0,.25,.75],[.15]*3)
    p["time_grid"] = grid()
    rows = analyze_melodic_structure(p)["syncopation"]["checks"]
    assert rows[0]["reason"] == "on_or_near_main_pulse"
    assert rows[1]["reason"] == "does_not_sustain_across_next_pulse"
    assert not any(r["status"] == "candidate" for r in rows)


def test_pedal_never_extends_syncopation_duration():
    p = fixture([60,62,61],[.25,.75,1.25],[.1]*3)
    p["time_grid"] = grid()
    a = analyze_melodic_structure(p)
    p["pedals"] = [{"time":0,"value":127},{"time":1.35,"value":0}]
    assert analyze_melodic_structure(p) == a


def test_reattack_on_target_pulse_blocks_sustain_claim():
    p = fixture([60,62,61],[.25,.5,1],[.3,.4,.4])
    p["time_grid"] = grid()
    first = analyze_melodic_structure(p)["syncopation"]["checks"][0]
    assert first["status"] == "not_detected" and first["reason"] == "strand_reattacks_on_target_pulse"


def test_release_on_pulse_is_not_sustain_across_it():
    p = fixture([60,62,61],[.25,.75,1.25],[.25]*3)
    p["time_grid"] = grid()
    rows = analyze_melodic_structure(p)["syncopation"]["checks"]
    assert all(r["status"] == "not_detected" for r in rows)


@pytest.mark.parametrize("mode,reason",[("absent","no_confirmed_meter"),("unsupported","unsupported_metric_hierarchy"),
    ("pickup","pickup_metric_hierarchy_unknown"),("before","before_grid_origin"),("change","crosses_meter_change")])
def test_syncopation_unknown_cases(mode,reason):
    p = fixture([60,62,61],[.25,.75,1.25],[.4]*3)
    if mode != "absent":
        p["time_grid"] = grid((5,8) if mode == "unsupported" else (4,4), origin=.5 if mode == "before" else 0,
                              pickup=1 if mode == "pickup" else 0)
    if mode == "change":
        p = fixture([60,62,61],[1.75,2.25,2.75],[.4]*3)
        p["time_grid"] = grid()
        p["time_grid"]["meter_map"].append({"bar":2,"numerator":3,"denominator":4})
    assert analyze_melodic_structure(p)["syncopation"]["checks"][0]["reason"] == reason


def test_phrase_gap_and_section_gap_are_different_evidence():
    p = fixture([60,62,61,60,62,61],[0,.5,1,1.9,2.4,2.9])
    r = analyze_melodic_structure(p)["structure"]
    assert [(b["start"],b["end"]) for b in r["phrase_boundaries"]] == [(1.3,1.9)]
    assert len(r["phrase_candidates"]) == 2 and not r["section_candidates"]
    p = fixture([60,62,61]*2,[0,.5,1,4,4.5,5])
    r = analyze_melodic_structure(p)["structure"]
    assert len(r["section_candidates"]) == 2 and r["form_label"] is None
    assert r["section_boundaries"][0]["note_ids"] == ["n2","n3"]
    assert all(s["label"] is None for s in r["section_candidates"])


def test_ten_seconds_does_not_force_sections_or_phrase_completion():
    p = fixture([60,62,61]*6)
    p["duration_seconds"] = 10
    r = analyze_melodic_structure(p)["structure"]
    assert r["status"] == "unknown" and not r["section_candidates"] and not r["phrase_candidates"]


@pytest.mark.parametrize("parameter,limit,reason",[("max_fragments",3,"fragment_limit"),
    ("max_pair_checks",1,"pair_check_limit"),("max_relationships",1,"relationship_limit"),
    ("max_sequences",0,"sequence_limit")])
def test_search_limits_are_disclosed(monkeypatch,parameter,limit,reason):
    monkeypatch.setitem(PARAMETERS,parameter,limit)
    pitches = [60,62,61,62,64,63,64,66,65] if parameter == "max_sequences" else [60]*12
    r = analyze_melodic_structure(fixture(pitches))
    assert not r["coverage"]["complete"] and reason in r["coverage"]["truncation_reasons"]


def test_invalid_candidate_grid_rejected():
    p = fixture([60,62,61])
    p["time_grid"] = grid()
    p["time_grid"]["status"] = "candidate"
    with pytest.raises(ValueError,match="unconfirmed"):
        analyze_melodic_structure(p)


def test_readonly_reordering_traceability_and_reports():
    p = fixture([60,62,61]*2)
    p["time_grid"] = grid(origin=.25,pickup=1)
    original = copy.deepcopy(p)
    r = analyze_melodic_structure(p)
    assert p == original and r == analyze_melodic_structure(p)
    p["notes"].reverse()
    assert analyze_melodic_structure(p) == r
    a = analyze(original)
    assert a["melodic_structure"] == r
    clock = TimeGrid(p["time_grid"])
    by_id = {n["id"]:n for n in p["notes"]}
    for f in r["fragments"]:
        assert f["start"] == by_id[f["note_ids"][0]]["start"]
        assert f["end"] == max(by_id[k]["end"] for k in f["note_ids"])
        if f["location"]["start"]["position"] is not None:
            assert clock.seconds_to_position(f["start"]) == f["location"]["start"]["position"]
    assert "旋律、节奏与段落条件候选" in report_markdown(original,a)
    assert "coverage.complete=false" in critique_context(original,a)
