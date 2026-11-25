from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.ui-runtime/site-packages'))
from PySide6.QtCore import QCoreApplication
from piano_assistant.qt_workspace import WorkspaceBridge
from piano_assistant.qt_materials import local_backends

def wait(b):
    end=time.monotonic()+20
    while b.busy and time.monotonic()<end:
        QCoreApplication.processEvents(); time.sleep(.02)
    assert not b.busy

def test_materials_failure_keeps_existing_selection(tmp_path):
    app=QCoreApplication.instance() or QCoreApplication([])
    b=WorkspaceBridge(); m=b.materials
    try:
        m.sample={'source_name':'keep'}
        m.selectAudio(str(tmp_path/'no.wav')); wait(b)
        assert m.sample['source_name']=='keep' and m.error and not m.job
        m.selectAudio(str(tmp_path/'no.mid'))
        assert 'WAV' in m.error and not b.busy
    finally:b.close()

def test_materials_existing_destination_and_missing_target(tmp_path):
    app=QCoreApplication.instance() or QCoreApplication([])
    b=WorkspaceBridge(); m=b.materials
    try:
        source=Path('examples/fixtures/single_melody.wav').resolve()
        m.wav=source; m.sample={'local_path':str(source)}
        m.start(); assert '保存位置' in m.error and not m.job
        dest=tmp_path/'exists.piano'; dest.write_bytes(b'keep')
        m.target=str(dest); m.start()
        assert not m.job and not b.busy and dest.read_bytes()==b'keep'
    finally:b.close()

def test_files_available_does_not_claim_model_validation():
    for row in local_backends():
        if row['available']: assert '实际转录' in row['detail']

def test_terminal_event_journal_and_busy_release(tmp_path):
    from types import SimpleNamespace
    app=QCoreApplication.instance() or QCoreApplication([])
    b=WorkspaceBridge();m=b.materials
    try:
        m.sample={'sha256':'fixture'};m.evidence=str(tmp_path/'evidence');m.started=time.monotonic()
        m.job=SimpleNamespace(drain=lambda:iter([('cancelled','Import canceled')]))
        b.busy=True;m.tick()
        assert not b.busy and not m.job and m.phase=='cancelled'
        import json
        assert json.loads((tmp_path/'evidence/qt-outcome.json').read_text(encoding='utf8'))['state']=='cancelled'
    finally:b.close()
