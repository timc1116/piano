from pathlib import Path
import pytest

from piano_assistant import duet_notation as duet
from piano_assistant import workspace_score as score


def piece(**overrides):
    return dict(version_id="v1", notes=[dict(id="a", pitch=60)], **overrides)


@pytest.mark.parametrize("override", [
    {"time_grid": {"status": "user_confirmed"}},
    {"annotations": {"notes": [{"hand": {"status": "user_confirmed"}}]}},
    {"key_signature": {"status": "user_confirmed"}},
    {"notation_voices": {"status": "user_confirmed"}},
    {"keyboard_draft": True}, {"cover_melody": True}, {"adoption": {"plan": {}}},
])
def test_confirmed_or_other_sources_skip_duet(override):
    assert not duet.eligible(piece(**override), [])


def test_explicit_draft_meter_is_preserved():
    assert duet.eligible(piece(), [{"nativeGrid": False, "draftMeter": None}])
    assert not duet.eligible(piece(), [{"nativeGrid": False, "draftMeter": "6/4"}])


def test_pitches_count_real_attacks_not_tie_continuations(tmp_path):
    path = tmp_path / "score.musicxml"
    note = "<pitch><step>C</step><octave>4</octave></pitch>"
    xml = ("<score-partwise><part><measure><attributes><staves>2</staves></attributes>"
           f"<note>{note}<duration>8</duration><tie type='start'/></note>"
           f"<note>{note}<duration>8</duration><tie type='stop'/></note>"
           "</measure></part></score-partwise>")
    path.write_text(xml, encoding="utf8")
    assert duet._check_attacks(path, piece()) == dict(
        original=1, score=1, missing_by_pitch={}, extra_by_pitch={})
    report = duet._check_attacks(path, {"notes": [{"pitch": 61}]})
    assert report == dict(original=1, score=1, missing_by_pitch={61: 1}, extra_by_pitch={60: 1})


@pytest.mark.parametrize("notes", [
    '',
    '<note><rest/><duration>4</duration></note>',
    '<note><pitch><step>C</step><octave>4</octave></pitch><duration>0</duration></note>',
])
def test_empty_or_invalid_score_is_rejected(notes, tmp_path):
    path = tmp_path / "score.musicxml"
    path.write_text("<score-partwise><part><measure><attributes><staves>2</staves></attributes>"
                    + notes + "</measure></part></score-partwise>", encoding="utf8")
    with pytest.raises(ValueError):
        duet._check_attacks(path, piece())


def test_valid_duet_attack_mismatch_stays_duet(monkeypatch, tmp_path):
    import json
    from piano_assistant import full_score_review
    def accepted(p, folder):
        path=folder/"model.musicxml"
        path.write_bytes(b"<score-partwise/>")
        review=dict(original=2, score=1, missing_by_pitch={60:1}, extra_by_pitch={})
        (folder/"duet-attack-review.json").write_text(json.dumps(review), encoding="utf-8")
        return path
    def legacy(*args):
        pytest.fail("a usable DuET result must not fall back just due to note disagreement")
    monkeypatch.setattr(duet, "make_score", accepted)
    monkeypatch.setattr(full_score_review, "write_score", legacy)
    monkeypatch.setattr(score, "_render_preview", lambda *a: [])
    draft=score.generate_full_score(piece(), [], tmp_path, True, prefer_duet=True)
    assert draft.alignment.startswith(duet.PREFIX)
    assert "1/2" in draft.alignment
    assert draft.xml == b"<score-partwise/>"
    draft.folder.cleanup()


def test_default_alternative_failure_is_labeled_and_keeps_existing_writer(monkeypatch, tmp_path):
    from piano_assistant import full_score_review
    called = []

    def previous(p, s, path, draft):
        called.append("legacy")
        path.write_bytes(b"<score-partwise/>")
        return "prior"

    def unavailable(*args):
        called.append("duet")
        raise FileNotFoundError("offline")

    monkeypatch.setattr(duet, "make_score", unavailable)
    monkeypatch.setattr(full_score_review, "write_score", previous)
    monkeypatch.setattr(score, "render_musicxml", lambda *a, **k: [])
    data = piece()
    ordinary = score.generate_full_score(data, [], tmp_path, True, prefer_duet=True)
    assert ordinary.alignment == duet.FALLBACK + "prior"
    assert ordinary.xml == b"<score-partwise/>"
    assert called == ["duet", "legacy"]
    ordinary.folder.cleanup()
    override = score.generate_full_score(data, [{"draftMeter": "6/4"}], tmp_path, True, prefer_duet=True)
    assert override.alignment == "prior" and called[-1] == "legacy" and called.count("duet") == 1
    override.folder.cleanup()
    untouched = score.generate_full_score(data, [], tmp_path, False, prefer_duet=True)
    assert untouched.alignment == "prior" and called.count("duet") == 1
    untouched.folder.cleanup()


def test_renderer_failure_leaves_fallback_draft_exportable(tmp_path, monkeypatch):
    from test_full_score_review import passage
    from piano_assistant import full_score_review
    data = passage()
    monkeypatch.setenv('PIANO_DUET_CONFIG', str(tmp_path / 'unconfigured.json'))
    monkeypatch.delenv('PIANO_DUET_PYTHON', raising=False)
    monkeypatch.delenv('PIANO_DUET_MODEL', raising=False)
    def failed(*args, **kwargs):
        raise RuntimeError('renderer unavailable')
    monkeypatch.setattr(score, 'render_musicxml', failed)
    sections = full_score_review.build(data, None, {})
    draft = score.generate_full_score(data, sections, tmp_path, True, prefer_duet=True)
    try:
        assert draft.alignment.startswith(duet.FALLBACK) and draft.pages == []
        exported = draft.export(tmp_path / 'fallback.musicxml', allow_draft=True)
        assert exported.read_bytes() == draft.xml
    finally:
        draft.folder.cleanup()
