"""Dataset ingestion: validation, QC, metadata and perturbation discovery."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session as DbSession

from science import preprocessing
from science.reproducibility import file_sha256, utc_now

from .config import EXAMPLES_DIR, MAX_UPLOAD_BYTES, STORAGE_DIR
from .models import Dataset, DatasetVersion, Perturbation, User

CONTROL_ALIASES = {"vehicle", "dmso", "control", "untreated", "mock", "none", ""}
POPULATION_COLUMNS = ("population", "cell_type", "condition", "group", "state")
PERTURBATION_COLUMNS = ("perturbation", "treatment", "compound", "drug")


def _find_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    lowered = {c.lower(): c for c in columns}
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    return None


def _clean(value):
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    return value


def discover_metadata(dataset: preprocessing.ExpressionDataset) -> dict:
    obs = dataset.obs
    pop_col = _find_column(list(obs.columns), POPULATION_COLUMNS)
    pert_col = _find_column(list(obs.columns), PERTURBATION_COLUMNS)
    populations = (
        sorted({str(v) for v in obs[pop_col].dropna().unique()}) if pop_col else ["all"]
    )
    perturbations = []
    if pert_col:
        for name in sorted({str(v) for v in obs[pert_col].dropna().unique()}):
            if name.lower() in CONTROL_ALIASES:
                continue
            rows = obs[obs[pert_col].astype(str) == name]
            population = str(rows[pop_col].iloc[0]) if pop_col else None
            dose = _clean(rows["dose_uM"].iloc[0]) if "dose_uM" in rows else None
            timepoint = _clean(rows["timepoint_h"].iloc[0]) if "timepoint_h" in rows else None
            cell_line = _clean(rows["cell_line"].iloc[0]) if "cell_line" in rows else None
            perturbations.append(
                {
                    "name": name,
                    "population": population,
                    "dose": float(dose) if dose is not None else None,
                    "dose_unit": "uM" if dose is not None else None,
                    "timepoint_h": float(timepoint) if timepoint is not None else None,
                    "cell_line": str(cell_line) if cell_line else None,
                    "n_cells": int(len(rows)),
                }
            )
    return {
        "population_column": pop_col,
        "perturbation_column": pert_col,
        "populations": populations,
        "perturbations": perturbations,
    }


def _metadata_for(name: str, manifest: dict | None) -> dict:
    if not manifest:
        return {}
    for entry in manifest.get("perturbations", []):
        if str(entry.get("name")) == name:
            return entry
    return {}


def create_dataset(
    db: DbSession,
    user: User,
    *,
    file_path: str,
    name: str,
    source: str = "upload",
    assay: str = "",
    species: str = "Homo sapiens",
    license: str = "",
    notes: str = "",
    project_id: str | None = None,
    metadata_path: str | None = None,
    manifest: dict | None = None,
    checksum: str | None = None,
) -> Dataset:
    expression = preprocessing.load_dataset(file_path)
    if metadata_path:
        metadata = pd.read_csv(metadata_path)
        expression = preprocessing.attach_metadata(expression, metadata)
    expression = preprocessing.fill_missing(expression)
    harmonized, gene_report = preprocessing.harmonize_genes(expression)
    qc = preprocessing.qc_report(harmonized)
    qc["gene_harmonization"] = gene_report

    discovered = discover_metadata(harmonized)

    dataset = Dataset(
        user_id=user.id,
        project_id=project_id,
        name=name,
        source=source,
        assay=assay or (manifest or {}).get("assay", ""),
        species=species or (manifest or {}).get("species", ""),
        license=license or (manifest or {}).get("license", ""),
        notes=notes,
        checksum=checksum or file_sha256(file_path),
    )
    db.add(dataset)
    db.flush()

    version = DatasetVersion(
        dataset_id=dataset.id,
        version=1,
        file_path=str(file_path),
        n_cells=harmonized.n_cells,
        n_genes=harmonized.n_genes,
        genes=harmonized.genes,
        populations=discovered["populations"],
        perturbations=[
            {k: p[k] for k in ("name", "population", "dose", "dose_unit", "timepoint_h", "cell_line")}
            for p in discovered["perturbations"]
        ],
        qc=qc,
        provenance={
            "metadata_path": metadata_path,
            "metadata_columns": list(harmonized.obs.columns),
            "population_column": discovered["population_column"],
            "perturbation_column": discovered["perturbation_column"],
            "manifest": manifest or {},
            "ingested_at": utc_now(),
            "checksum": dataset.checksum,
            "source": source,
        },
    )
    db.add(version)
    db.flush()

    for entry in discovered["perturbations"]:
        extra = _metadata_for(entry["name"], manifest)
        meta = {
            "target": extra.get("target"),
            "target_pathway": extra.get("target_pathway"),
            "module_direction": extra.get("module_direction", 1.0),
            "latent_alpha": extra.get("latent_alpha", 0.45),
            "n_cells": entry["n_cells"],
        }
        db.add(
            Perturbation(
                dataset_version_id=version.id,
                name=entry["name"],
                target=extra.get("target"),
                dose=entry["dose"],
                dose_unit=entry["dose_unit"],
                timepoint_h=entry["timepoint_h"],
                cell_line=entry["cell_line"],
                population=entry["population"],
                is_control=False,
                meta=meta,
            )
        )
    db.commit()
    db.refresh(dataset)
    return dataset


def save_upload(file: UploadFile) -> tuple[Path, int]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in preprocessing.SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file '{file.filename}'. Upload .csv, .tsv, .h5ad or .h5. "
                "The importer validates assay, schema and gene vocabulary before use."
            ),
        )
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    destination = STORAGE_DIR / f"{uuid.uuid4()}{suffix}"
    size = 0
    with destination.open("wb") as handle:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                handle.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="Upload exceeds 256 MiB limit.")
            handle.write(chunk)
    return destination, size


def load_demo_manifest() -> dict:
    path = EXAMPLES_DIR.parent / "manifests" / "nx001-demo.json"
    if path.exists():
        return json.loads(path.read_text())
    return {}


def copy_example(src: Path) -> Path:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    destination = STORAGE_DIR / f"demo-{src.name}"
    if not destination.exists() or file_sha256(destination) != file_sha256(src):
        shutil.copyfile(src, destination)
    return destination
