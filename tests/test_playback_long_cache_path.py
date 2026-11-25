from pathlib import Path
import pytest
from piano_assistant import playback


def test_wav_long_path_fallback_unchanged_and_cleaned(tmp_path,monkeypatch):
    original=tmp_path/'original.wav'; original.write_bytes(b'bs')
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    player=playback.WindowsPlayer.__new__(playback.WindowsPlayer)
    player.recording_temp=None;player.midi_sequence=None;player.opened=False
    player.alias='mock'
    played=[]
    def open_(path,kind):
        if Path(path)==original:
            raise playback.MCIError(304,'driver error')
        played.append(Path(path));assert Path(path).read_bytes()==original.read_bytes()
        player.opened=True
    def command(query):
        if ' length' in query: return '2000'
        if query.startswith('play '): assert query.endswith('from 250 to 1500')
        if query.startswith('close '): assert played[0].exists()
    player._open=open_;player.command=command
    player.play_recording(original,.25,1.5)
    assert played[0].exists() and len(played)==1
    player.stop()
    assert not played[0].exists() and original.read_bytes()==b'bs'


def test_unrelated_mci_error_is_not_retried(tmp_path):
    original=tmp_path/'original.wav'; original.write_bytes(b'bs')
    player=playback.WindowsPlayer.__new__(playback.WindowsPlayer)
    player._open=lambda *args: (_ for _ in ()).throw(playback.MCIError(306,'other error'))
    with pytest.raises(playback.MCIError) as err:
        player.play_recording(original,0.,1.)
    assert err.value.code==306
