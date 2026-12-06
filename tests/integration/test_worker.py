"""Background worker tests: exclusive claims, lease recovery, heartbeats."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from naturax_api.db import SessionLocal
from naturax_api.models import DatasetVersion, Perturbation, PredictionJob, Signature, User
from naturax_api.worker import (
    active_workers,
    claim_next_job,
    record_heartbeat,
    recover_stale_jobs,
    start_worker,
    stop_worker,
)


def _ids():
    db = SessionLocal()
    try:
        user = db.scalar(select(User).limit(1))
        version = db.scalar(select(DatasetVersion).limit(1))
        signature = db.scalar(select(Signature).limit(1))
        perturbation = db.scalar(
            select(Perturbation).where(Perturbation.dataset_version_id == version.id).limit(1)
        )
        return user.id, version.id, signature.id, perturbation.id
    finally:
        db.close()


def _new_job(status: str = "queued", age_seconds: int = 0) -> str:
    user_id, version_id, signature_id, perturbation_id = _ids()
    db = SessionLocal()
    try:
        job = PredictionJob(
            user_id=user_id,
            dataset_version_id=version_id,
            signature_id=signature_id,
            perturbation_id=perturbation_id,
            status=status,
            stage=status,
            backend="simulated",
            params={"seed": 1},
            started_at=datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
            if status == "running"
            else None,
        )
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def _delete_job(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(PredictionJob, job_id)
        if job is not None:
            db.delete(job)
            db.commit()
    finally:
        db.close()


def test_claim_is_exclusive_and_moves_job_to_running(client):
    stop_worker()
    job_id = _new_job()
    try:
        assert claim_next_job("test-worker") == job_id
        assert claim_next_job("test-worker") is None
        db = SessionLocal()
        try:
            job = db.get(PredictionJob, job_id)
            assert job.status == "running"
            assert job.started_at is not None
        finally:
            db.close()
    finally:
        _delete_job(job_id)
        start_worker()


def test_expired_lease_marks_job_interrupted(client):
    stop_worker()
    job_id = _new_job(status="running", age_seconds=7200)
    try:
        assert recover_stale_jobs(lease_seconds=60) >= 1
        db = SessionLocal()
        try:
            job = db.get(PredictionJob, job_id)
            assert job.status == "failed"
            assert job.stage == "interrupted"
            assert "lease" in (job.error or "").lower()
        finally:
            db.close()
    finally:
        _delete_job(job_id)
        start_worker()


def test_heartbeat_marks_worker_active(client):
    worker_id = "test-heartbeat-worker"
    record_heartbeat(worker_id, datetime.now(timezone.utc))
    active = {row["id"] for row in active_workers(max_age_seconds=30)}
    assert worker_id in active
