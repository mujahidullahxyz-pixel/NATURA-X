"""System status: inference availability, hardware and counts."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from science.inference import (
    MODEL_ID,
    OFFICIAL_NOTEBOOK,
    OfficialCellGemmaAdapter,
    cellgemma_service_status,
)
from science.pathway_sets import PATHWAY_SETS, PATHWAY_VERSION
from science.reproducibility import software_versions

from ..config import API_VERSION, DISCLAIMER, SUPPORTED_CELL_LINES
from ..db import get_db
from ..deps import get_current_user
from ..models import Dataset, Prediction, PredictionJob, Signature, User
from ..schemas import SystemStatus

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def status(user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    import os
    import platform
    import shutil

    adapter = OfficialCellGemmaAdapter()
    gpu_available = OfficialCellGemmaAdapter.gpu_available()
    service = cellgemma_service_status()
    service_ready = bool(service.get("ready"))
    if adapter.configured() and gpu_available:
        cellgemma_reason = "Ready in-process on this GPU host."
    elif service_ready:
        cellgemma_reason = "Ready via the GPU inference service."
    else:
        cellgemma_reason = (
            "Requires the GPU inference service with a CUDA device, the official "
            "checkpoint and decoder assets. No silent fallback is used."
        )
    from ..models import ModelVersion

    versions = db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())).all()

    def count(model) -> int:
        return int(db.scalar(select(func.count(model.id)).where(model.user_id == user.id)) or 0)

    return SystemStatus(
        api_version=API_VERSION,
        database="sqlite" if "sqlite" in str(db.bind.url) else "postgresql",
        inference={
            "default_backend": "simulated",
            "simulated": {
                "available": True,
                "label": "Simulated stand-in — not CellGemma",
                "description": (
                    "Deterministic latent-effect simulation used to develop and test the "
                    "workflow. Every output is labelled simulated."
                ),
            },
            "cellgemma": {
                "available": service_ready or (adapter.configured() and gpu_available),
                "configured": bool(service.get("configured")) or adapter.configured(),
                "gpu_available": gpu_available,
                "checkpoint": MODEL_ID,
                "decoder": "dataset-specific ExpressionDecoder (required)",
                "reference": OFFICIAL_NOTEBOOK,
                "service": service,
                "reason": cellgemma_reason,
            },
        },
        model_versions=[
            {
                "id": v.id,
                "name": v.name,
                "backend": v.backend,
                "checkpoint": v.checkpoint,
                "decoder": v.decoder,
                "revision": v.revision,
            }
            for v in versions
        ],
        counts={
            "datasets": count(Dataset),
            "signatures": count(Signature),
            "jobs": count(PredictionJob),
            "predictions": count(Prediction),
        },
        disclaimer=DISCLAIMER,
        gpu={
            "platform": platform.platform(),
            "python": software_versions()["python"],
            "disk_free_gb": round(shutil.disk_usage("/").free / 1e9, 1),
            "cpu_count": os.cpu_count() or 0,
            "cuda": gpu_available,
        },
    )


@router.get("/reference")
def reference():
    """Static scientific reference material used by the interface."""
    return {
        "pathway_sets": {name: len(genes) for name, genes in PATHWAY_SETS.items()},
        "pathway_version": PATHWAY_VERSION,
        "supported_cell_lines": sorted(SUPPORTED_CELL_LINES),
        "dataset_references": {
            "Tahoe-100M": "https://huggingface.co/datasets/tahoebio/Tahoe-100M",
            "LINCS L1000": "https://lincsproject.org/",
            "CELLxGENE": "https://cellxgene.cziscience.com/",
            "GEO": "https://www.ncbi.nlm.nih.gov/geo/",
            "DepMap": "https://depmap.org/portal/",
        },
        "model_references": {
            "cellgemma": f"https://huggingface.co/{MODEL_ID}",
            "notebook": OFFICIAL_NOTEBOOK,
        },
        "disclaimer": DISCLAIMER,
    }
