"""Dataset upload, inspection and expression profiles."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from science import preprocessing

from ..analysis import read_version
from ..db import get_db
from ..deps import get_current_user
from ..ingest import create_dataset, save_upload
from ..models import Dataset, DatasetVersion, Project, User
from ..schemas import DatasetDetail, DatasetOut
from ..serializers import dataset_detail, dataset_out, latest_version

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def _owned_dataset(db: DbSession, dataset_id: str, user: User) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if not dataset or dataset.user_id != user.id:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return dataset


@router.get("", response_model=list[DatasetOut])
def list_datasets(
    user: User = Depends(get_current_user), db: DbSession = Depends(get_db)
):
    datasets = db.scalars(
        select(Dataset).where(Dataset.user_id == user.id).order_by(Dataset.created_at.desc())
    ).all()
    return [dataset_out(d) for d in datasets]


@router.get("/{dataset_id}", response_model=DatasetDetail)
def get_dataset(
    dataset_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    return dataset_detail(_owned_dataset(db, dataset_id, user))


@router.post("/upload", response_model=DatasetDetail, status_code=201)
def upload_dataset(
    file: UploadFile = File(...),
    name: str = Form(default=""),
    source: str = Form(default="upload"),
    assay: str = Form(default=""),
    species: str = Form(default="Homo sapiens"),
    license: str = Form(default=""),
    notes: str = Form(default=""),
    project_id: str = Form(default=""),
    metadata: UploadFile | None = File(default=None),
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    if project_id:
        project = db.get(Project, project_id)
        if not project or project.user_id != user.id:
            raise HTTPException(status_code=404, detail="Project not found.")

    path, _size = save_upload(file)
    metadata_path = None
    if metadata is not None and metadata.filename:
        meta_path, _ = save_upload(metadata)
        metadata_path = str(meta_path)

    try:
        dataset = create_dataset(
            db,
            user,
            file_path=str(path),
            name=name.strip() or (file.filename or "Untitled dataset"),
            source=source,
            assay=assay,
            species=species,
            license=license,
            notes=notes,
            project_id=project_id or None,
            metadata_path=metadata_path,
        )
    except preprocessing.InputFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - surface a clean 422 for bad input
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Dataset rejected: {exc}") from exc

    return dataset_detail(dataset)


@router.get("/{dataset_id}/profiles")
def expression_profiles(
    dataset_id: str,
    top_n: int = 30,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    dataset = _owned_dataset(db, dataset_id, user)
    version = latest_version(dataset)
    if version is None:
        raise HTTPException(status_code=400, detail="Dataset has no versions.")
    expression = read_version(db, version)
    matrix, genes, _prep = preprocessing.prepare_for_analysis(expression)
    variances = matrix.var(axis=0)
    idx = variances.argsort()[::-1][: max(1, min(top_n, 60))]
    selected = [genes[i] for i in idx]

    from ..ingest import POPULATION_COLUMNS, _find_column

    pop_col = _find_column(list(expression.obs.columns), POPULATION_COLUMNS)
    if pop_col is None:
        groups = {"all": [0] * matrix.shape[0]}
    else:
        groups = {
            str(pop): (expression.obs[pop_col].astype(str).to_numpy() == str(pop)).nonzero()[0].tolist()
            for pop in sorted(expression.obs[pop_col].dropna().unique())
        }

    profiles = {}
    for pop, rows in groups.items():
        if not rows:
            continue
        means = matrix[rows][:, idx].mean(axis=0)
        profiles[pop] = [float(v) for v in means]

    return {
        "dataset_id": dataset.id,
        "version_id": version.id,
        "genes": selected,
        "populations": profiles,
        "n_cells": {pop: len(rows) for pop, rows in groups.items()},
        "normalization": "log1p(CPM)",
    }


@router.delete("/{dataset_id}")
def delete_dataset(
    dataset_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    dataset = _owned_dataset(db, dataset_id, user)
    db.delete(dataset)
    db.commit()
    return {"status": "deleted"}


@router.get("/versions/{version_id}")
def get_version(
    version_id: str,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    version = db.get(DatasetVersion, version_id)
    if not version or version.dataset.user_id != user.id:
        raise HTTPException(status_code=404, detail="Dataset version not found.")
    return {
        "id": version.id,
        "dataset_id": version.dataset_id,
        "version": version.version,
        "n_cells": version.n_cells,
        "n_genes": version.n_genes,
        "populations": version.populations,
        "qc": version.qc,
        "provenance": version.provenance,
    }
