"""Cancellable account operations for the Tk desktop.

The worker owns network/DPAPI access.  Tk and project state remain on the UI
thread, and results never include credentials.
"""
from queue import Empty, Queue
from threading import Event, Thread

from . import chatgpt_auth as auth


# Group the state and operations for account job.
class AccountJob:
    """Own one cancellable account operation and its thread-to-Tk event queue.

    Credential and DPAPI work stays inside the worker; the UI thread only starts,
    cancels, and drains typed status/result events.  Cancellation is cooperative:
    a backend may observe the Event, while stale progress from another operation
    is not transferred onto project state by this class.
    """
    # Set up the account job state and dependencies.
    def __init__(self, operation, proxy=None, folder=auth.DEFAULT_FOLDER, backend=auth):
        if operation not in ('status', 'login', 'reauthorize', 'logout', 'models'):
            raise ValueError('Unknown account operation')
        self.operation = operation
        self.proxy = proxy or None
        self.folder = folder
        self.backend = backend
        # Use queue to compute events.
        self.events = Queue()
        # Use event to compute cancelled.
        self.cancelled = Event()
        # Use thread to compute thread.
        self.thread = Thread(target=self._run, daemon=False)

    # Start.
    def start(self):
        # Start on thread.
        self.thread.start()

    def cancel(self):
        # Set on cancelled.
        self.cancelled.set()

    # Run.
    def _run(self):
        try:
            # Use perform to compute result.
            result = self._perform()
        except Exception as error:
            # Put on events.
            self.events.put(('cancelled' if self.cancelled.is_set() else 'failed', str(error)))
        else:
            # Put on events.
            self.events.put(('cancelled', '操作已取消') if self.cancelled.is_set()
                            else ('complete', result))

    def _perform(self):
        backend = self.backend
        # Exit early when self.operation == 'status'.
        if self.operation == 'status':
            return backend.status(folder=self.folder)
        # Prepare transport for this step.
        transport = backend.Transport(proxy=self.proxy)
        # Exit early when self.operation == 'login'.
        if self.operation == 'login':
            return backend.login(transport, folder=self.folder,
                                 cancelled=self.cancelled.is_set)
        # Handle the case where self.operation == 'reauthorize'.
        if self.operation == 'reauthorize':
            # Use status on backend to compute current.
            current = backend.status(folder=self.folder)
            # Reject this input when not current.get('active').
            if not current.get('active'):
                raise backend.AuthError('Sign in with ChatGPT first')
            return backend.login(transport, folder=self.folder, account=current['active'],
                                 cancelled=self.cancelled.is_set)
        # Exit early when self.operation == 'logout'.
        if self.operation == 'logout':
            return backend.logout(transport, folder=self.folder)
        # Keep vault on backend scoped to this block.
        with backend.vault(self.folder) as (data, save):
            # Use active record on backend to compute record.
            record = backend.active_record(data, save, transport)
            # Use models on backend to compute values.
            values = backend.models(transport, record)
        return {'state': 'models_available', 'models': values,
                'billing': 'chatgpt_plan'}

    def drain(self):
        # Keep processing while True.
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
