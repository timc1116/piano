import numpy as np
import pytest

from piano_assistant import duet_review
from piano_assistant.time_grid import TimeGrid


# Synthetic rubato grid including the exclusive right boundary.
BEATS = np.cumsum([0.] + [.48, .52, .43] * 12).tolist()


def test_synthetic_pedal_and_variable_clock(tmp_path, monkeypatch):
    raw = np.float64(0.1351)
    original = duet_review.notation

    def check_input(piece, path):
        stamp = piece['pedals'][0]['time']
        assert type(stamp) is float and stamp.hex() == float(raw).hex()
        assert piece['pedals'][0]['value'] == 127
        clock = TimeGrid(piece['keyboard_draft']['grid'], allow_candidate=True)
        assert [p['bpm'] for p in clock.tempi] == [60/(b-a) for a,b in zip(BEATS, BEATS[1:])]
        assert len(clock.tempi) == 36
        assert clock.seconds_to_position(stamp)['bar'] == 1
        return original(piece, path)

    monkeypatch.setattr(duet_review, 'notation', check_input)
    note = dict(id='1', pitch=60, velocity=72, start=np.int32(0), end=np.float64(.5))
    tree = duet_review.engrave('Piano', [note], [dict(time=raw, value=127),dict(time=.5,value=0)],
                               dict(beats=np.array(BEATS), meter=3, title='Excerpt'), tmp_path)
    assert [p.get('type') for p in tree.findall('.//pedal')] == ['start','stop']


@pytest.mark.parametrize('value', [True,np.bool_(False),'0.1',float('nan'),np.inf,-np.inf,-.1])
def test_invalid_time_inputs(value):
    with pytest.raises(ValueError):
        duet_review.clipped([(value,1,60,80)],0,2,0)
    with pytest.raises(ValueError):
        duet_review.score_beats([0,value,2])
    with pytest.raises(ValueError):
        duet_review.engrave('Piano',[],[dict(time=value,value=127)],dict(beats=[0,1]),None)


@pytest.mark.parametrize('start,end', [(1,1),(1,.5),(-.1,1),(0,2)])
def test_invalid_local_interval(start, end):
    with pytest.raises(ValueError):
        duet_review.engrave('Piano',[dict(start=start,end=end)],[],dict(beats=[0,1]),None)


def test_out_of_range_pedal_and_duplicate_beat():
    with pytest.raises(ValueError):
        duet_review.engrave('Piano',[],[dict(time=1.1,value=127)],dict(beats=[0,1]),None)
    with pytest.raises(ValueError):
        duet_review.score_beats([0,.5,.5])
