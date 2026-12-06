"""Single-process background job worker."""

from __future__ import annotations

import logging
import queue
import threading

from sqlalchemy import select

from .analysis import execute_job
from .db import SessionLocal
from .models import PredictionJob

logger = logging.getLogger("naturax.worker")

_queue: "queue.Queue[str]" = queue.Queue()
_thread: threading.Thread | None = None
_lock = threading.Lock()


def _loop() -> None:
    while True:
        job_id = _queue.get()
        try:
            execute_job(job_id)
        except Exception:  # pragma: no cover - defensive
            logger.exception("Unhandled job failure for %s", job_id)
        finally:
            _queue.task_done()


def start_worker() -> None:
    global _thread
    with _lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=_loop, name="naturax-jobs", daemon=True)
        _thread.start()


def enqueue(job_id: str) -> None:
    start_worker()
    _queue.put(job_id)


def recover_stale_jobs() -> int:
    """Mark jobs left running by a previous process as failed."""
    db = SessionLocal()
    count = 0
    try:
        stale = db.scalars(
            select(PredictionJob).where(PredictionJob.status.in_(["running", "queued"]))
        ).all()
        for job in stale:
            job.status = "failed"
            job.stage = "interrupted"
            job.error = "Worker restarted before the job finished. Resubmit to retry."
            count += 1
        db.commit()
    finally:
        db.close()
    return count
