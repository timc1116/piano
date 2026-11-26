"""Cancellable account operations for the Tk desktop.

The worker owns network/DPAPI access.  Tk and project state remain on the UI
thread, and results never include credentials.
"""
from queue import Empty, Queue
from threading import Event, Thread

from . import chatgpt_auth as auth


class AccountJob:
    """Own one cancellable account operation and its thread-to-Tk event queue.

    Credential and DPAPI work stays inside the worker; the UI thread only starts,
    cancels, and drains typed status/result events.  Cancellation is cooperative:
    a backend may observe the Event, while stale progress from another operation
    is not transferred onto project state by this class.
    """
    def __init__(self, operation, proxy=None, folder=auth.DEFAULT_FOLDER, backend=auth):
        if operation not in ('status', 'login', 'reauthorize', 'logout', 'models'):
            raise ValueError('Unknown account operation')
        self.operation = operation
        self.proxy = proxy or None
        self.folder = folder
        self.backend = backend
        self.events = Queue()
        self.cancelled = Event()
        self.thread = Thread(target=self._run, daemon=False)

    def start(self):
        self.thread.start()

    def cancel(self):
        self.cancelled.set()

    def _run(self):
        try:
            result = self._perform()
        except Exception as error:
            self.events.put(('cancelled' if self.cancelled.is_set() else 'failed', str(error)))
        else:
            self.events.put(('cancelled', '操作已取消') if self.cancelled.is_set()
                            else ('complete', result))

    def _perform(self):
        backend = self.backend
        if self.operation == 'status':
            return backend.status(folder=self.folder)
        transport = backend.Transport(proxy=self.proxy)
        if self.operation == 'login':
            return backend.login(transport, folder=self.folder,
                                 cancelled=self.cancelled.is_set)
        if self.operation == 'reauthorize':
            current = backend.status(folder=self.folder)
            if not current.get('active'):
                raise backend.AuthError('Sign in with ChatGPT first')
            return backend.login(transport, folder=self.folder, account=current['active'],
                                 cancelled=self.cancelled.is_set)
        if self.operation == 'logout':
            return backend.logout(transport, folder=self.folder)
        with backend.vault(self.folder) as (data, save):
            record = backend.active_record(data, save, transport)
            values = backend.models(transport, record)
        return {'state': 'models_available', 'models': values,
                'billing': 'chatgpt_plan'}

    def drain(self):
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
