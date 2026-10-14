import json
import importlib.util
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_checkpoint_resume_rejects_changed_protocol_without_overwriting(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('comparison_runner', ROOT / 'scripts/compare_backends.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    fixtures = tmp_path / 'examples/fixtures'
    fixtures.mkdir(parents=True)
    (fixtures / 'manifest.json').write_text(json.dumps({'cases': ['example']}))
    (fixtures / 'example.wav').write_bytes(b'input identity only; inference is not invoked')
    (fixtures / 'example.mid').write_bytes(b'reference identity')
    external = tmp_path / 'work/external'
    external.mkdir(parents=True)
    (external / 'pistachio-15s.wav').write_bytes(b'external input identity')
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    destination = tmp_path / 'comparison'
    command = ['compare_backends.py', '--out', str(destination), '--max-jobs', '0']
    monkeypatch.setattr(sys, 'argv', command)
    runner.main()
    path = destination / 'comparison.json'
    original = path.read_bytes()
    assert json.loads(original)['state'] == 'checkpoint'
    monkeypatch.setattr(sys, 'argv', command + ['--resume'])
    runner.main()
    assert path.read_bytes() == original
    data = json.loads(original)
    data['protocol']['onset_tolerance_seconds'] = .1
    path.write_text(json.dumps(data), encoding='utf-8')
    changed = path.read_bytes()
    with pytest.raises(ValueError, match='Protocol/input changed'):
        runner.main()
    assert path.read_bytes() == changed
