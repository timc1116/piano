"""Regression tests for a Windows workstation with no MuseScore executable."""
from pathlib import Path

import pytest

from piano_assistant import score_view, workspace_score, duet_review
from test_candidate_score import profile


def test_preview_and_export_without_musescore(profile, tmp_path, monkeypatch):
    pytest.importorskip('verovio')
    pytest.importorskip('resvg_py')
    from piano_assistant import candidate_score
    missing = tmp_path / 'not-installed.exe'
    monkeypatch.setattr(score_view, 'MUSESCORE', missing)
    monkeypatch.setattr(duet_review, 'MUSESCORE', missing)
    monkeypatch.setenv('PIANO_DUET_CONFIG', str(tmp_path / 'unconfigured.json'))
    monkeypatch.delenv('PIANO_DUET_PYTHON', raising=False)
    monkeypatch.delenv('PIANO_DUET_MODEL', raising=False)

    source, row = profile
    doc = candidate_score.bind_tracks(source, row, tmp_path)
    folder = tmp_path / 'scores'
    previews, issues = duet_review.generate(doc, folder)
    xml = folder / 'Ensemble' / 'Ensemble.musicxml'
    baseline = xml.read_bytes()

    assert all(pages for pages in previews.values())
    assert all(Path(page).read_bytes().startswith(b'\x89PNG')
               for pages in previews.values() for page in pages)
    assert workspace_score._render_preview(xml, 'DuET · ', False)
    assert not list(folder.glob('*/*.mid'))
    target = duet_review.export(folder, tmp_path, True, ('Ensemble',), ('.musicxml',))
    assert (target / xml.name).read_bytes() == baseline == xml.read_bytes()


def test_confirmed_score_keeps_xml_if_all_preview_renderers_fail(tmp_path, monkeypatch):
    from piano_assistant import full_score_review
    from test_full_score_review import passage
    data = passage()
    sections = full_score_review.build(data, None, {})

    def mock_write(piece, sections, path, draft):
        assert not draft
        path.write_bytes(b'<score-partwise/>')
        return 'confirmed'

    def offline(*args, **kwargs):
        raise OSError('simulated missing renderer')

    monkeypatch.setattr(full_score_review, 'write_score', mock_write)
    monkeypatch.setattr(workspace_score, 'render_musicxml', offline)
    score = workspace_score.generate_full_score(data, sections, tmp_path, False)
    try:
        assert score.pages == [] and not score.draft
        assert score.export(tmp_path / 'score.musicxml').read_bytes() == score.xml
    finally:
        score.folder.cleanup()
