"""Prediction results, gene tables and report exports."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Prediction, User
from ..reporting import gene_rows, to_csv, to_json, to_markdown
from ..schemas import GeneRow, PathwayRow, PredictionOut
from ..serializers import iso, prediction_context

router = APIRouter(prefix="/api/predictions", tags=["predictions"])


def _owned(db: DbSession, prediction_id: str, user: User) -> Prediction:
    prediction = db.get(Prediction, prediction_id)
    if not prediction or prediction.user_id != user.id:
        raise HTTPException(status_code=404, detail="Prediction not found.")
    return prediction


def _payload(db: DbSession, prediction: Prediction, gene_limit: int = 300) -> PredictionOut:
    genes = sorted(prediction.gene_results, key=lambda r: r.rank)[:gene_limit]
    pathways = sorted(prediction.pathway_results, key=lambda p: p.fdr)
    return PredictionOut(
        id=prediction.id,
        job_id=prediction.job_id,
        backend=prediction.backend,
        reversal_score=prediction.reversal_score,
        reversal_score_weighted=prediction.reversal_score_weighted,
        reversal_ci=prediction.reversal_ci or {},
        metrics=prediction.metrics or {},
        warnings=prediction.warnings or [],
        ood=prediction.ood,
        provenance=prediction.provenance or {},
        diagnostics=prediction.diagnostics or {},
        created_at=iso(prediction.created_at),
        gene_results=[
            GeneRow(
                gene=g.gene,
                rank=g.rank,
                predicted_lfc=g.predicted_lfc,
                observed_lfc=g.observed_lfc,
                disease_value=g.disease_value,
                is_deg=g.is_deg,
                direction=g.direction,
            )
            for g in genes
        ],
        pathways=[
            PathwayRow(
                pathway=p.pathway,
                direction=p.direction,
                score=p.score,
                p_value=p.p_value,
                fdr=p.fdr,
                n_overlap=p.n_overlap,
                overlap_genes=p.overlap_genes or [],
                significant=p.significant,
            )
            for p in pathways
        ],
        context=prediction_context(db, prediction),
    )


@router.get("")
def list_predictions(
    user: User = Depends(get_current_user), db: DbSession = Depends(get_db)
):
    rows = db.scalars(
        select(Prediction)
        .where(Prediction.user_id == user.id)
        .order_by(Prediction.created_at.desc())
        .limit(100)
    ).all()
    return [
        {
            "id": p.id,
            "job_id": p.job_id,
            "backend": p.backend,
            "created_at": iso(p.created_at),
            "reversal_score": p.reversal_score,
            "context": prediction_context(db, p),
        }
        for p in rows
    ]


@router.get("/{prediction_id}", response_model=PredictionOut)
def get_prediction(
    prediction_id: str,
    gene_limit: int = Query(default=300, ge=1, le=5000),
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    return _payload(db, _owned(db, prediction_id, user), gene_limit=gene_limit)


@router.get("/{prediction_id}/genes")
def prediction_genes(
    prediction_id: str,
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    direction: str | None = None,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    prediction = _owned(db, prediction_id, user)
    rows = sorted(prediction.gene_results, key=lambda r: r.rank)
    if direction in {"up", "down"}:
        rows = [r for r in rows if r.direction == direction]
    window = rows[offset : offset + limit]
    return {
        "total": len(rows),
        "offset": offset,
        "items": [
            {
                "gene": r.gene,
                "rank": r.rank,
                "predicted_lfc": r.predicted_lfc,
                "observed_lfc": r.observed_lfc,
                "disease_value": r.disease_value,
                "is_deg": r.is_deg,
                "direction": r.direction,
            }
            for r in window
        ],
    }


@router.get("/{prediction_id}/report.csv")
def report_csv(
    prediction_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    prediction = _owned(db, prediction_id, user)
    return Response(
        content=to_csv(prediction),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="naturax-{prediction.id}.csv"'
        },
    )


@router.get("/{prediction_id}/report.json")
def report_json(
    prediction_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    prediction = _owned(db, prediction_id, user)
    context = prediction_context(db, prediction)
    return Response(
        content=to_json(prediction, context),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="naturax-{prediction.id}.json"'
        },
    )


@router.get("/{prediction_id}/report.md")
def report_markdown(
    prediction_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    prediction = _owned(db, prediction_id, user)
    context = prediction_context(db, prediction)
    return Response(
        content=to_markdown(prediction, context),
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="naturax-{prediction.id}.md"'
        },
    )
