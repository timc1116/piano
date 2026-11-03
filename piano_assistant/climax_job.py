"""One cancellable local job; workers never touch Tk or the live project."""
from queue import Queue, Empty
from threading import Event, Thread

from .climax import Cancelled, checkpoint


class ClimaxJob:
    def __init__(self, operation):
        self.cancel=Event()
        self.events=Queue()
        self.operation=operation
        self.thread=Thread(target=self._run,name='climax-local',daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _run(self):
        try:
            result=self.operation(self.cancel,lambda text:self.events.put(('progress',text)))
            checkpoint(self.cancel)
            self.events.put(('done',result))
        except Cancelled as error:
            self.events.put(('cancelled',str(error)))
        except Exception as error:
            self.events.put(('error',str(error)))
        finally:
            self.operation=None

    def drain(self):
        result=[]
        while True:
            try:
                result.append(self.events.get_nowait())
            except Empty:
                return result
