"""Bounded in-process render and export queue with resumable SSE snapshots."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from backend.project_store import RevisionConflictError
from studio_core.job_progress import JobControl, report

_FINISHED = frozenset(("succeeded", "cancelled", "failed"))


class Job:
    def __init__(self, project_id: str):
        self.id = uuid.uuid4().hex
        self.control = JobControl(self.id, self._progress)
        self.future: Future | None = None
        self.version = 0
        self.finished = 0.0
        self.state = dict(job_id=self.id, project_id=project_id, status="queued",
                          progress=0.0, stage="正在排队", result=None, error="", status_code=202)

    def _update(self, **changes) -> None:
        self.state.update(changes)
        self.version += 1
        if self.state["status"] in _FINISHED:
            self.finished = time.monotonic()

    def snapshot(self) -> dict:
        with self.control.lock:
            return dict(self.state)

    def _progress(self, fraction: float, stage: str) -> None:
        self._update(progress=max(self.state["progress"], min(0.99, float(fraction))), stage=stage)

    def cancel(self) -> dict:
        with self.control.lock:
            if not self.finished and self.control.cancel():
                if self.future and self.future.cancel():
                    self._update(status="cancelled", stage="已取消", status_code=200)
                else:
                    self._update(status="cancelling", stage="正在取消")
            return self.snapshot()

    def run(self, action: Callable[[], dict]) -> None:
        with self.control.activate():
            try:
                with self.control.lock:
                    report(0.01, "正在载入工程")
                    self._update(status="running")
                result = action()
                outcome = dict(status="succeeded", progress=1.0, stage="已完成",
                               result=result, status_code=200)
            except Exception as exc:
                if isinstance(exc, HTTPException):
                    code, detail = exc.status_code, str(exc.detail)
                elif isinstance(exc, RevisionConflictError):
                    code, detail = 409, str(exc)
                else:
                    code, detail = (503 if isinstance(exc, TimeoutError) else 500), str(exc)
                outcome = dict(status="failed", stage="处理失败", error=detail, status_code=code)
            with self.control.lock:
                if self.control.cancelled:
                    self._update(status="cancelled", stage="已取消", status_code=200)
                else:
                    self._update(**outcome)

    def events(self) -> StreamingResponse:
        async def snapshots():
            version = -1
            heartbeat = time.monotonic()
            while True:
                if version != self.version:
                    with self.control.lock:
                        version, state = self.version, self.snapshot()
                    yield f"id: {version}\ndata: {json.dumps(state, ensure_ascii=False)}\n\n"
                    if state["status"] in _FINISHED:
                        return
                    heartbeat = time.monotonic()
                elif time.monotonic() - heartbeat > 12:
                    yield ": heartbeat\n\n"
                    heartbeat = time.monotonic()
                await asyncio.sleep(0.1)
        return StreamingResponse(snapshots(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


class JobQueue:
    def __init__(self, workers: int):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mw_render")
        self.lock = threading.Lock()
        self.jobs: dict[str, Job] = {}
        self.closing = False

    def submit(self, project_id: str, action: Callable[[], dict]) -> dict:
        with self.lock:
            done = sorted((j for j in self.jobs.values() if j.finished), key=lambda j: j.finished)
            if self.closing or len(self.jobs) - len(done) >= 16:
                raise HTTPException(503, "渲染队列已满或服务正在关闭")
            for i, job in enumerate(done):
                if i < len(done) - 16 or time.monotonic() - job.finished > 900:
                    del self.jobs[job.id]
            job = Job(project_id)
            self.jobs[job.id] = job
            job.future = self.pool.submit(job.run, action)
            return job.snapshot()

    def get(self, job_id: str) -> Job:
        with self.lock:
            if job_id not in self.jobs:
                raise HTTPException(404, "任务不存在或已过期")
            return self.jobs[job_id]

    def close(self) -> None:
        with self.lock:
            self.closing = True
            for job in self.jobs.values():
                job.cancel()
        self.pool.shutdown(wait=True, cancel_futures=True)
