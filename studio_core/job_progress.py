"""Cooperative rendering checkpoints, inert for synchronous API and CLI calls."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar


class JobCancelled(Exception):
    """A queued operation was cancelled before its publication fence."""


class JobControl:
    def __init__(self, identity: str, notify: Callable[[float, str], None]):
        self.identity = identity
        self.notify = notify
        self.lock = threading.RLock()
        self.cancelled = False
        self.publishing = False
        self.callbacks: set[Callable[[], None]] = set()

    @contextmanager
    def activate(self) -> Iterator[None]:
        token = _current.set(self)
        try:
            yield
        finally:
            _current.reset(token)

    def checkpoint(self) -> None:
        if self.cancelled:
            raise JobCancelled("任务已取消")

    def cancel(self) -> bool:
        with self.lock:
            if self.cancelled or self.publishing:
                return False
            self.cancelled = True
            for callback in tuple(self.callbacks):
                # The worker can still be waiting for a model's HTTP response.
                threading.Thread(target=callback, daemon=True, name="mw_cancel").start()
            return True


_current: ContextVar[JobControl | None] = ContextVar("musewish_job", default=None)


def job_id() -> str | None:
    job = _current.get()
    return job.identity if job else None


def report(fraction: float, stage: str) -> None:
    job = _current.get()
    if job:
        with job.lock:
            job.checkpoint()
            job.notify(fraction, stage)


def begin_publication() -> None:
    """Serialize the last cancellation check with entry into atomic commit."""
    job = _current.get()
    if job:
        with job.lock:
            job.checkpoint()
            job.publishing = True
            job.notify(0.99, "正在提交工程")


@contextmanager
def on_cancel(callback: Callable[[], None]) -> Iterator[None]:
    job = _current.get()
    if not job:
        yield
        return
    with job.lock:
        job.checkpoint()
        job.callbacks.add(callback)
    try:
        yield
    finally:
        with job.lock:
            job.callbacks.discard(callback)
    job.checkpoint()
