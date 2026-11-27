"""One cancellable worker; only the UI thread may touch Tk or its session."""
from queue import Queue, Empty
from threading import Event, Thread

from .candidate_provider import generate_project


# Group the state and operations for generation job.
class GenerationJob:
    # Set up the generation job state and dependencies.
    def __init__(self, path, intent, revision, output, provider=None):
        # Use queue to compute events.
        self.events = Queue()
        # Use event to compute cancelled.
        self.cancelled = Event()
        self.output = output
        # Use thread to compute thread.
        self.thread = Thread(target=self._run,
            args=(path, intent, revision, output, provider), daemon=False)

    # Start.
    def start(self):
        # Start on thread.
        self.thread.start()

    # Run.
    def _run(self, path, intent, revision, output, provider):
        try:
            # Use generate project to compute result.
            result = generate_project(path, intent, revision, output, provider=provider,
                cancelled=self.cancelled.is_set,
                progress=lambda message: self.events.put(('progress', message)))
        except Exception as error:
            # Put on events.
            self.events.put(('cancelled' if self.cancelled.is_set() else 'failed', str(error)))
        else:
            # A cancellation arriving after commit must not hide a saved result.
            self.events.put(('complete', result))

    def drain(self):
        # Keep processing while True.
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
