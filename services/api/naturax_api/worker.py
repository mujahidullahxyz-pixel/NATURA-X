"""Database-backed prediction job worker.

Jobs live in PostgreSQL (or SQLite for development) and are claimed with
``SELECT ... FOR UPDATE SKIP LOCKED``, so any number of worker containers can
run without duplicating work. A crashed worker's lease expires and the job is
marked interrupted instead of staying ``running`` forever.

Run it as its own process:

    python -m naturax_api.worker
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .analysis import execute_job
from .config import (
    EMBEDDED_WORKER,
    SCHEMA_WAIT_SECONDS,
    WORKER_HEARTBEAT_SECONDS,
    WORKER_LEASE_SECONDS,
    WORKER_POLL_SECONDS,
    WORKER_ID,
)
from .db import IS_SQLITE, SessionLocal
from .models import PredictionJob, WorkerHeartbeat

logger = logging.getLogger("naturax.worker")

_thread: threading.Thread | None = None
_stop_event = threading.Event()
_claim_lock = threading.Lock()


def new_worker_id() -> str:
    return WORKER_ID or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def recover_stale_jobs(lease_seconds: int | None = None) -> int:
    """Fail jobs whose worker died after claiming them."""
    lease = WORKER_LEASE_SECONDS if lease_seconds is None else lease_seconds
    cutoff = _now() - timedelta(seconds=lease)
    db = SessionLocal()
    count = 0
    try:
        stale = db.scalars(select(PredictionJob).where(PredictionJob.status == "running")).all()
        for job in stale:
            started = job.started_at
            if started is not None and started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if started is not None and started > cutoff:
                continue
            job.status = "failed"
            job.stage = "interrupted"
            job.error = (
                "Worker lease expired before the job finished. "
                "Resubmit to retry; no partial prediction was stored."
            )
            job.finished_at = _now()
            count += 1
        db.commit()
    finally:
        db.close()
    if count:
        logger.warning("Recovered %s stale job(s)", count)
    return count


def claim_next_job(worker_id: str) -> str | None:
    """Atomically transition the oldest queued job to running."""
    with _claim_lock:
        db = SessionLocal()
        try:
            query = (
                select(PredictionJob)
                .where(PredictionJob.status == "queued")
                .order_by(PredictionJob.created_at)
                .limit(1)
            )
            if not IS_SQLITE:
                query = query.with_for_update(skip_locked=True)
            job = db.scalars(query).first()
            if job is None:
                return None
            job.status = "running"
            job.stage = f"claimed by {worker_id}"
            job.progress = 5
            job.started_at = _now()
            db.commit()
            return job.id
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


def record_heartbeat(worker_id: str, started_at: datetime) -> None:
    db = SessionLocal()
    try:
        row = db.get(WorkerHeartbeat, worker_id)
        if row is None:
            db.add(
                WorkerHeartbeat(
                    id=worker_id, started_at=started_at, last_seen_at=_now(), state="idle"
                )
            )
        else:
            row.last_seen_at = _now()
        db.commit()
    finally:
        db.close()


def mark_worker_state(worker_id: str, state: str) -> None:
    db = SessionLocal()
    try:
        row = db.get(WorkerHeartbeat, worker_id)
        if row is not None:
            row.state = state
            row.last_seen_at = _now()
            db.commit()
    finally:
        db.close()


def active_workers(max_age_seconds: int = 30) -> list[dict]:
    cutoff = _now() - timedelta(seconds=max_age_seconds)
    db = SessionLocal()
    try:
        rows = db.scalars(select(WorkerHeartbeat)).all()
        result = []
        for row in rows:
            seen = row.last_seen_at
            if seen is not None and seen.tzinfo is None:
                seen = seen.replace(tzinfo=timezone.utc)
            if seen is not None and seen >= cutoff:
                result.append(
                    {
                        "id": row.id,
                        "state": row.state,
                        "last_seen_at": seen.isoformat(),
                    }
                )
        return result
    finally:
        db.close()


class Worker:
    def __init__(self, worker_id: str | None = None, poll_seconds: float | None = None):
        self.worker_id = worker_id or new_worker_id()
        self.poll_seconds = WORKER_POLL_SECONDS if poll_seconds is None else poll_seconds
        self.started_at = _now()
        self._last_heartbeat = 0.0

    def _heartbeat(self) -> None:
        now = time.monotonic()
        if now - self._last_heartbeat >= WORKER_HEARTBEAT_SECONDS:
            record_heartbeat(self.worker_id, self.started_at)
            self._last_heartbeat = now

    def run_once(self) -> bool:
        """Claim and execute one job. Returns True when a job was processed."""
        self._heartbeat()
        job_id = claim_next_job(self.worker_id)
        if job_id is None:
            return False
        logger.info("Worker %s picked up job %s", self.worker_id, job_id)
        mark_worker_state(self.worker_id, f"running:{job_id}")
        try:
            execute_job(job_id)
        finally:
            mark_worker_state(self.worker_id, "idle")
        return True

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        stop_event = stop_event or _stop_event
        logger.info("Worker %s started (poll %.1fs)", self.worker_id, self.poll_seconds)
        try:
            recover_stale_jobs()
        except Exception:  # noqa: BLE001 - a fresh database may not be migrated yet
            logger.exception("Stale-job recovery failed; will retry on the next cycle")
        failures = 0
        try:
            while not stop_event.is_set():
                try:
                    processed = self.run_once()
                except Exception:  # noqa: BLE001 - never let one bad cycle kill the worker
                    failures += 1
                    logger.exception(
                        "Worker cycle failed (%s consecutive); retrying", failures
                    )
                    stop_event.wait(min(30.0, self.poll_seconds * failures))
                    continue
                if failures:
                    logger.info("Worker recovered after %s failed cycle(s)", failures)
                    failures = 0
                if not processed:
                    stop_event.wait(self.poll_seconds)
        finally:
            mark_worker_state(self.worker_id, "stopped")
            logger.info("Worker %s stopped", self.worker_id)


def start_worker() -> threading.Thread | None:
    """Start the embedded development worker thread (idempotent)."""
    global _thread
    if not EMBEDDED_WORKER:
        return None
    with _claim_lock:
        if _thread and _thread.is_alive():
            return _thread
        _stop_event.clear()
        worker = Worker()

        def _loop():
            try:
                worker.run_forever()
            except Exception:  # pragma: no cover - defensive
                logger.exception("Worker thread crashed")

        _thread = threading.Thread(target=_loop, name="naturax-jobs", daemon=True)
        _thread.start()
        return _thread


def stop_worker(timeout: float = 5.0) -> None:
    _stop_event.set()
    thread = _thread
    if thread and thread.is_alive():
        thread.join(timeout=timeout)


def enqueue(job_id: str) -> None:
    """Jobs are already persisted as queued; the worker polls for them.

    In embedded mode this only guarantees the local worker thread is running.
    """
    if EMBEDDED_WORKER:
        start_worker()


def ensure_schema(timeout: float | None = None) -> bool:
    """Wait until the API has applied migrations; never migrate from the worker.

    Two processes running Alembic at the same time produced a duplicate baseline
    upgrade attempt, so migrations belong to the API entrypoint, which serialises
    them with a database lock. The worker only polls for the Alembic revision.
    """
    from sqlalchemy import text

    wait_seconds = SCHEMA_WAIT_SECONDS if timeout is None else timeout
    deadline = time.time() + wait_seconds
    logger.info("Waiting up to %.0fs for the API to apply database migrations", wait_seconds)
    while time.time() < deadline:
        db = SessionLocal()
        try:
            db.execute(text("SELECT version_num FROM alembic_version"))
            return True
        except Exception:  # noqa: BLE001 - table absent or database starting
            db.rollback()
        finally:
            db.close()
        time.sleep(2)
    return False


def main() -> None:  # pragma: no cover - process entry point
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if not ensure_schema():
        logger.error(
            "Database schema is unavailable after %.0fs; worker exiting (the API applies migrations)",
            SCHEMA_WAIT_SECONDS,
        )
        raise SystemExit(1)
    stop = threading.Event()

    def _handle(signum, _frame):
        logger.info("Received signal %s, shutting down", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    Worker().run_forever(stop)


if __name__ == "__main__":  # pragma: no cover
    main()
