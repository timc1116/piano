import copy

import pytest

from piano_assistant.notation_voices import confirm_notation_voices
from piano_assistant.revision import apply_edits
from piano_assistant.constraints import source_reference
from tests.test_musicxml_io import notation_piece


def config():
    return dict(version="1", status="user_confirmed", voices=[
        dict(id="rh", hand="right", note_ids=["rh-c", "rh-e", "rh-g"]),
        dict(id="lh", hand="left", note_ids=["lh-c"]),
    ])


def test_confirmation_is_complete_explicit_and_immutable():
    piece = notation_piece()
    before = copy.deepcopy(piece)
    confirmed = confirm_notation_voices(piece, config())
    assert piece == before
    assert confirmed["notation_voices"] == config()
    assert confirmed["version_id"].startswith("notation-")
    assert confirmed["parent_version"] == piece["version_id"]


@pytest.mark.parametrize("mutation", [
    lambda c: c.update(status="candidate"),
    lambda c: c["voices"][0]["note_ids"].remove("rh-g"),
    lambda c: c["voices"][1].update(hand="right"),
    lambda c: c["voices"].append(dict(id="rh", hand="right", note_ids=["rh-g"])),
])
def test_invalid_or_incomplete_assignment_is_rejected(mutation):
    piece, data = notation_piece(), config()
    mutation(data)
    with pytest.raises(ValueError):
        confirm_notation_voices(piece, data)


def test_pitch_or_time_edit_invalidates_notation_voices():
    piece = confirm_notation_voices(notation_piece(), config())
    updated = apply_edits(piece, dict(source=source_reference(piece), edits=[
        dict(note_id="rh-g", set=dict(start=.75))]))
    assert "notation_voices" not in updated
