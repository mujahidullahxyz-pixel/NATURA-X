"""Prediction job submission and status."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..analysis import execute_job
from ..db import get_db
from ..deps import get_current_user
from ..models import DatasetVersion, Perturbation, PredictionJob, Project, Signature, User
from ..schemas import JobIn, JobOut
from ..serializers import job_out
from ..worker import enqueue

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("", response_model=JobOut, status_code=201)
def submit_job(
    payload: JobIn,
    run_inline: bool = False,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    version = db.get(DatasetVersion, payload.dataset_version_id)
    if not version or version.dataset.user_id != user.id:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    signature = db.get(Signature, payload.signature_id)
    if not signature or signature.user_id != user.id:
        raise HTTPException(status_code=404, detail="Signature not found.")
    if signature.dataset_version_id != version.id:
        raise HTTPException(
            status_code=400, detail="Signature was computed from a different dataset version."
        )
    perturbation = db.get(Perturbation, payload.perturbation_id)
    if not perturbation or perturbation.dataset_version_id != version.id:
        raise HTTPException(status_code=404, detail="Perturbation not found for this dataset.")

    if payload.backend == "cellgemma":
        from science.inference import OfficialCellGemmaAdapter, get_adapter

        adapter = get_adapter("cellgemma")
        if not adapter.configured():
            raise HTTPException(
                status_code=409,
                detail=(
                    "Official CellGemma backend is not configured on this deployment. "
                    "It requires the separate GPU inference service "
                    "(NATURAX_INFERENCE_SERVICE_URL + NATURAX_INFERENCE_SERVICE_TOKEN), "
                    "the google/cellgemma-e4b checkpoint and a dataset-specific "
                    "ExpressionDecoder. Use the simulated backend to exercise the workflow."
                ),
            )
        smiles = (perturbation.meta or {}).get("smiles")
        from ..config import CELLGEMMA_REQUIRE_SMILES

        if CELLGEMMA_REQUIRE_SMILES and not smiles and perturbation.target is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    "CellGemma small-molecule inference requires a canonical SMILES in the "
                    "dataset manifest (perturbations[].smiles) or a smiles column in the cell "
                    "metadata. Refusing to invent one."
                ),
            )
        _ = OfficialCellGemmaAdapter  # keep the guard import explicit

    job = PredictionJob(
        user_id=user.id,
        project_id=payload.project_id or version.dataset.project_id,
        dataset_version_id=version.id,
        signature_id=signature.id,
        perturbation_id=perturbation.id,
        status="queued",
        stage="queued",
        backend=payload.backend,
        params={
            "seed": payload.seed,
            "dose": payload.dose if payload.dose is not None else perturbation.dose,
            "timepoint_h": payload.timepoint_h
            if payload.timepoint_h is not None
            else perturbation.timepoint_h,
            "signature_id": signature.id,
            "perturbation": perturbation.name,
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if run_inline:
        execute_job(job.id)
        db.expire_all()
        job = db.get(PredictionJob, job.id)
    else:
        enqueue(job.id)
    return JobOut(**job_out(db, job))


@router.get("", response_model=list[JobOut])
def list_jobs(
    limit: int = 50,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    rows = db.scalars(
        select(PredictionJob)
        .where(PredictionJob.user_id == user.id)
        .order_by(PredictionJob.created_at.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    return [JobOut(**job_out(db, job)) for job in rows]


@router.get("/{job_id}", response_model=JobOut)
def get_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    job = db.get(PredictionJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JobOut(**job_out(db, job))
