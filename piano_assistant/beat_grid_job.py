"""Offline beat/meter estimation worker; it never touches Tk or project state."""

import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from . import project_store as store
from .beat_candidates import estimate_grid_file


class BeatGridJob:
    def __init__(self, project, workspace):
        self.events = Queue()
        self.workspace = Path(workspace)
        self.thread = Thread(target=self._run, args=(project,), daemon=False)

    def start(self):
        self.thread.start()

    def _run(self, project):
        try:
            self.workspace.mkdir(parents=True, exist_ok=True)
            info = store.inspect_project(project)
            # The transcription input has the same zero point and duration as
            # the piece. The original recording can contain leading material.
            name = Path(info['assets']['transcription_input']['filename']).name
            source = self.workspace / name
            store.export_asset(project, 'transcription_input', source)
            output = self.workspace / 'estimate'
            estimate_grid_file(source, output)
            result = json.loads((output / 'beat_candidates.json').read_text(encoding='utf-8-sig'))
            self.events.put(('complete', dict(result=result, decoded=output / 'decoded.wav')))
        except Exception as error:
            self.events.put(('failed', str(error)))

    def drain(self):
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
