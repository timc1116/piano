"""Offline beat/meter estimation worker; it never touches Tk or project state."""

import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from . import project_store as store
from .beat_candidates import estimate_grid_file


# Group the state and operations for beat grid job.
class BeatGridJob:
    # Set up the beat grid job state and dependencies.
    def __init__(self, project, workspace):
        # Use queue to compute events.
        self.events = Queue()
        # Use path to compute workspace.
        self.workspace = Path(workspace)
        # Use thread to compute thread.
        self.thread = Thread(target=self._run, args=(project,), daemon=False)

    # Start.
    def start(self):
        # Start on thread.
        self.thread.start()

    # Run.
    def _run(self, project):
        try:
            # Mkdir on workspace.
            self.workspace.mkdir(parents=True, exist_ok=True)
            # Use inspect project on store to compute info.
            info = store.inspect_project(project)
            # The transcription input has the same zero point and duration as
            # the piece. The original recording can contain leading material.
            name = Path(info['assets']['transcription_input']['filename']).name
            # Divide to calculate source.
            source = self.workspace / name
            # Export asset on store.
            store.export_asset(project, 'transcription_input', source)
            # Divide to calculate output.
            output = self.workspace / 'estimate'
            # Estimate grid file.
            estimate_grid_file(source, output)
            # Use loads on json to compute result.
            result = json.loads((output / 'beat_candidates.json').read_text(encoding='utf-8-sig'))
            # Put on events.
            self.events.put(('complete', dict(result=result, decoded=output / 'decoded.wav')))
        except Exception as error:
            # Put on events.
            self.events.put(('failed', str(error)))

    def drain(self):
        # Keep processing while True.
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
