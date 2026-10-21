"""One cancellable worker; only the UI thread may touch Tk or its session."""
from queue import Queue, Empty
from threading import Event, Thread

from .candidate_provider import generate_project


class GenerationJob:
    def __init__(self, path, intent, revision, output, provider=None):
        self.events = Queue()
        self.cancelled = Event()
        self.output = output
        self.thread = Thread(target=self._run,
            args=(path, intent, revision, output, provider), daemon=False)

    def start(self):
        self.thread.start()

    def _run(self, path, intent, revision, output, provider):
        try:
            result = generate_project(path, intent, revision, output, provider=provider,
                cancelled=self.cancelled.is_set,
                progress=lambda message: self.events.put(('progress', message)))
        except Exception as error:
            self.events.put(('cancelled' if self.cancelled.is_set() else 'failed', str(error)))
        else:
            # A cancellation arriving after commit must not hide a saved result.
            self.events.put(('complete', result))

    def drain(self):
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
