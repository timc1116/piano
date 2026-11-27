"""One cancellable local job; workers never touch Tk or the live project."""
from queue import Queue, Empty
from threading import Event, Thread

from .climax import Cancelled, checkpoint


# Group the state and operations for climax job.
class ClimaxJob:
    # Set up the climax job state and dependencies.
    def __init__(self, operation):
        # Use event to compute cancel.
        self.cancel=Event()
        # Use queue to compute events.
        self.events=Queue()
        self.operation=operation
        # Use thread to compute thread.
        self.thread=Thread(target=self._run,name='climax-local',daemon=True)

    # Start.
    def start(self):
        # Start on thread.
        self.thread.start()
        return self

    # Run.
    def _run(self):
        try:
            # Use operation to compute result.
            result=self.operation(self.cancel,lambda text:self.events.put(('progress',text)))
            # Checkpoint.
            checkpoint(self.cancel)
            # Put on events.
            self.events.put(('done',result))
        except Cancelled as error:
            # Put on events.
            self.events.put(('cancelled',str(error)))
        except Exception as error:
            # Put on events.
            self.events.put(('error',str(error)))
        finally:
            self.operation=None

    def drain(self):
        result=[]
        # Keep processing while True.
        while True:
            try:
                # Collect self.events.get_nowait() in result.
                result.append(self.events.get_nowait())
            except Empty:
                return result
