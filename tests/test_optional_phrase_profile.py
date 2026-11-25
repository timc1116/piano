import json

import pytest

from piano_assistant import full_score_review, local_notation
from piano_assistant.constraints import source_reference
from test_full_score_review import passage


def test_optional_review_is_bound_to_source(tmp_path, monkeypatch):
    piece = passage()
    path = tmp_path / 'phrase.json'
    monkeypatch.setenv('PIANO_PHRASE_REVIEW', str(path))
    generic = local_notation.begin_review(piece)
    assert generic['beats'] == [0., 12.] and generic['targets'] == []
    assert full_score_review.build(piece, None, {})
    with pytest.raises(ValueError, match='手动'):
        local_notation.pending_v3_voices(piece, generic)
    record = dict(source=source_reference(piece), beats=[0., 1., 2.],
                  melody=['0'], uncertain=[], accent_indices=[1])
    path.write_text(json.dumps(record), encoding='utf8')
    review = local_notation.begin_review(piece)
    assert review['targets'] == ['0'] and review['accents'] == [1.]
    assert full_score_review.build(piece, None, {})[0]['notes'][0]['role'] == '旋律'
    assert local_notation.begin_review(dict(piece, version_id='changed'))['targets'] == []
