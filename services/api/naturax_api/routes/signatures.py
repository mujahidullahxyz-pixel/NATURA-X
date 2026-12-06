"""Disease-signature computation endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..analysis import compute_signature
from ..db import get_db
from ..deps import get_current_user
from ..models import DatasetVersion, Signature, User
from ..schemas import SignatureIn, SignatureOut
from ..serializers import iso

router = APIRouter(prefix="/api/signatures", tags=["signatures"])


def _out(row: Signature) -> SignatureOut:
    return SignatureOut(
        id=row.id,
        dataset_version_id=row.dataset_version_id,
        name=row.name,
        case_population=row.case_population,
        control_population=row.control_population,
        method=row.method,
        n_genes=int(row.stats.get("n_deg", 0)),
        n_up=int(row.stats.get("n_up", 0)),
        n_down=int(row.stats.get("n_down", 0)),
        stats=row.stats,
        created_at=iso(row.created_at),
    )


@router.get("", response_model=list[SignatureOut])
def list_signatures(
    dataset_version_id: str | None = None,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    query = select(Signature).where(Signature.user_id == user.id)
    if dataset_version_id:
        query = query.where(Signature.dataset_version_id == dataset_version_id)
    rows = db.scalars(query.order_by(Signature.created_at.desc())).all()
    return [_out(row) for row in rows]


@router.get("/{signature_id}")
def get_signature(
    signature_id: str,
    limit: int = 300,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    row = db.get(Signature, signature_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Signature not found.")
    payload = _out(row).model_dump()
    payload["de_genes"] = (row.de_genes or [])[: max(1, min(limit, 500))]
    payload["top_up"] = row.stats.get("signature", {}).get("top_up", [])
    payload["top_down"] = row.stats.get("signature", {}).get("top_down", [])
    payload["preprocessing"] = row.stats.get("preprocessing", {})
    return payload


@router.post("", response_model=SignatureOut, status_code=201)
def create_signature(
    payload: SignatureIn,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    version = db.get(DatasetVersion, payload.dataset_version_id)
    if not version or version.dataset.user_id != user.id:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    if payload.case_population == payload.control_population:
        raise HTTPException(status_code=400, detail="Case and control populations must differ.")
    try:
        row = compute_signature(
            db,
            user,
            version,
            case_population=payload.case_population,
            control_population=payload.control_population,
            name=payload.name,
            padj_threshold=payload.padj_threshold,
            lfc_threshold=payload.lfc_threshold,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _out(row)


@router.delete("/{signature_id}")
def delete_signature(
    signature_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    row = db.get(Signature, signature_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Signature not found.")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}
