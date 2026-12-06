"""ORM -> API payload helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from .models import Dataset, DatasetVersion, Prediction, PredictionJob


def iso(value) -> str | None:
    return value.isoformat() if value else None


def latest_version(dataset: Dataset) -> DatasetVersion | None:
    if not dataset.versions:
        return None
    return max(dataset.versions, key=lambda v: v.version)


def dataset_out(dataset: Dataset) -> dict:
    version = latest_version(dataset)
    return {
        "id": dataset.id,
        "name": dataset.name,
        "source": dataset.source,
        "assay": dataset.assay,
        "species": dataset.species,
        "license": dataset.license,
        "notes": dataset.notes,
        "checksum": dataset.checksum,
        "created_at": iso(dataset.created_at),
        "project_id": dataset.project_id,
        "version_id": version.id if version else "",
        "n_cells": version.n_cells if version else 0,
        "n_genes": version.n_genes if version else 0,
        "populations": version.populations if version else [],
        "perturbation_count": len(version.perturbation_rows) if version else 0,
        "qc": version.qc if version else {},
    }


def dataset_detail(dataset: Dataset) -> dict:
    payload = dataset_out(dataset)
    version = latest_version(dataset)
    payload["perturbations"] = [
        {
            "id": p.id,
            "name": p.name,
            "target": p.target,
            "dose": p.dose,
            "dose_unit": p.dose_unit,
            "timepoint_h": p.timepoint_h,
            "cell_line": p.cell_line,
            "population": p.population,
            "smiles": (p.meta or {}).get("smiles"),
            "metadata": p.meta,
        }
        for p in (version.perturbation_rows if version else [])
    ]
    payload["provenance"] = version.provenance if version else {}
    return payload


def job_out(db: DbSession, job: PredictionJob) -> dict:
    version = db.get(DatasetVersion, job.dataset_version_id)
    prediction = db.scalar(select(Prediction).where(Prediction.job_id == job.id))
    signature_name = None
    perturbation_name = None
    dataset_name = None
    if version:
        dataset_name = version.dataset.name if version.dataset else None
        pert = next(
            (p for p in version.perturbation_rows if p.id == job.perturbation_id), None
        )
        perturbation_name = pert.name if pert else None
    from .models import Signature

    signature = db.get(Signature, job.signature_id)
    signature_name = signature.name if signature else None
    return {
        "id": job.id,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "backend": job.backend,
        "error": job.error,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "params": job.params,
        "prediction_id": prediction.id if prediction else None,
        "dataset_name": dataset_name,
        "perturbation_name": perturbation_name,
        "signature_name": signature_name,
    }


def prediction_context(db: DbSession, prediction: Prediction) -> dict:
    job = prediction.job
    version = db.get(DatasetVersion, job.dataset_version_id) if job else None
    perturbation = (
        next((p for p in version.perturbation_rows if p.id == job.perturbation_id), None)
        if version and job
        else None
    )
    return {
        "dataset_id": version.dataset.id if version else None,
        "dataset_name": version.dataset.name if version else None,
        "dataset_version_id": version.id if version else None,
        "dataset_source": version.dataset.source if version else None,
        "n_cells": version.n_cells if version else 0,
        "n_genes": version.n_genes if version else 0,
        "cell_line": perturbation.cell_line if perturbation else None,
        "population": perturbation.population if perturbation else None,
        "perturbation": perturbation.name if perturbation else None,
        "target": perturbation.target if perturbation else None,
        "dose": perturbation.dose if perturbation else None,
        "dose_unit": perturbation.dose_unit if perturbation else None,
        "timepoint_h": perturbation.timepoint_h if perturbation else None,
        "seed": (job.params or {}).get("seed") if job else None,
        "job_id": job.id if job else None,
    }
