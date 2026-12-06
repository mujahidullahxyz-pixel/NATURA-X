"""Signature computation and prediction job execution."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from science import evaluation, inference, pathways, preprocessing, reversal, signatures
from science.reproducibility import build_provenance, stable_hash

from .config import ALLOWED_BACKENDS, DISCLAIMER, SUPPORTED_CELL_LINES
from .db import SessionLocal
from .models import (
    DatasetVersion,
    GeneResult,
    ModelVersion,
    PathwayResult,
    Perturbation,
    Prediction,
    PredictionJob,
    Signature,
    User,
    Validation,
)
from .ingest import CONTROL_ALIASES, POPULATION_COLUMNS, PERTURBATION_COLUMNS, _find_column
from .storage import get_storage

logger = logging.getLogger("naturax.jobs")


def read_version(db: DbSession, version: DatasetVersion) -> preprocessing.ExpressionDataset:
    storage = get_storage()
    expression = preprocessing.load_dataset(str(storage.fetch(version.file_path)))
    metadata_path = (version.provenance or {}).get("metadata_path")
    if metadata_path:
        expression = preprocessing.attach_metadata(expression, pd.read_csv(storage.fetch(metadata_path)))
    return expression


def _records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records"))


def compute_signature(
    db: DbSession,
    user: User,
    version: DatasetVersion,
    *,
    case_population: str,
    control_population: str,
    name: str,
    padj_threshold: float = 0.1,
    lfc_threshold: float = 0.5,
) -> Signature:
    expression = read_version(db, version)
    matrix, genes, prep = preprocessing.prepare_for_analysis(expression)
    obs = expression.obs
    pop_col = _find_column(list(obs.columns), POPULATION_COLUMNS)
    if pop_col is None:
        raise ValueError("Dataset has no population/cell_type/condition column for grouping.")
    case_mask = obs[pop_col].astype(str).to_numpy() == case_population
    control_mask = obs[pop_col].astype(str).to_numpy() == control_population
    if not case_mask.any() or not control_mask.any():
        raise ValueError("One of the selected populations has no cells.")

    # A disease signature must be estimated from unperturbed cells only.
    # Treating drug-treated cells as part of the disease group would mix the
    # perturbation response into the reference signature.
    pert_col = _find_column(list(obs.columns), PERTURBATION_COLUMNS)
    excluded_treated = 0
    if pert_col is not None:
        baseline = _control_alias_mask(obs[pert_col])
        excluded_treated = int((case_mask | control_mask).sum() - (baseline & (case_mask | control_mask)).sum())
        case_mask = case_mask & baseline
        control_mask = control_mask & baseline
    if case_mask.sum() < 3 or control_mask.sum() < 3:
        raise ValueError(
            "Not enough unperturbed (vehicle/control) cells in the selected populations "
            f"(case={int(case_mask.sum())}, control={int(control_mask.sum())})."
        )
    de = signatures.differential_expression(
        matrix,
        genes,
        case_mask,
        control_mask,
        padj_threshold=padj_threshold,
        lfc_threshold=lfc_threshold,
    )
    signature = signatures.signed_signature(de, padj_threshold, lfc_threshold)
    summary = signatures.signature_summary(de)
    stats = {
        **summary,
        "case_cells": int(case_mask.sum()),
        "control_cells": int(control_mask.sum()),
        "excluded_treated_cells": excluded_treated,
        "cell_selection": "vehicle/control cells only (treated cells excluded)",
        "signature": signature,
        "preprocessing": prep,
        "padj_threshold": padj_threshold,
        "lfc_threshold": lfc_threshold,
    }
    row = Signature(
        user_id=user.id,
        dataset_version_id=version.id,
        name=name or f"{case_population} vs {control_population}",
        case_population=case_population,
        control_population=control_population,
        method="Welch t-test on log1p(CPM); BH FDR; signed log2FC vector",
        genes=genes,
        vector=signature["vector"],
        de_genes=_records(de.head(500)),
        stats=stats,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _control_alias_mask(series: pd.Series) -> np.ndarray:
    return np.array([str(v).lower() in CONTROL_ALIASES for v in series])


def _observed_response(
    expression: preprocessing.ExpressionDataset,
    matrix: np.ndarray,
    genes: list[str],
    perturbation: Perturbation,
) -> tuple[dict[str, float] | None, dict]:
    obs = expression.obs
    pert_col = _find_column(list(obs.columns), PERTURBATION_COLUMNS)
    pop_col = _find_column(list(obs.columns), POPULATION_COLUMNS)
    if pert_col is None or pop_col is None:
        return None, {"available": False, "reason": "Dataset lacks perturbation or population metadata."}

    population = perturbation.population
    treated_mask = np.array(obs[pert_col].astype(str) == perturbation.name, dtype=bool)
    if population:
        treated_mask = treated_mask & np.array(
            obs[pop_col].astype(str) == population, dtype=bool
        )
    control_mask = _control_alias_mask(obs[pert_col])
    if population:
        control_mask = control_mask & np.array(
            obs[pop_col].astype(str) == population, dtype=bool
        )

    if treated_mask.sum() < 5 or control_mask.sum() < 5:
        return None, {
            "available": False,
            "reason": (
                f"Insufficient observed cells (treated={int(treated_mask.sum())}, "
                f"control={int(control_mask.sum())})."
            ),
        }

    de = signatures.differential_expression(matrix, genes, treated_mask, control_mask)
    observed = dict(zip(de["gene"], de["log2fc"].astype(float)))
    metadata = {
        "available": True,
        "split": "observed held-out perturbation vs population-matched control",
        "treated_cells": int(treated_mask.sum()),
        "control_cells": int(control_mask.sum()),
        "population": population,
        "n_deg": int(de["is_deg"].sum()),
        "top_genes": _records(
            de.reindex(de["log2fc"].abs().sort_values(ascending=False).index).head(10)[
                ["gene", "log2fc", "padj"]
            ]
        ),
    }
    return observed, metadata


def _warnings_for(
    backend: str,
    perturbation: Perturbation,
    observed_meta: dict,
    stress: dict,
    metrics: dict,
    ood_reasons: list[str],
    source: str,
) -> list[dict]:
    items: list[dict] = [
        {
            "code": "computational_only",
            "severity": "info",
            "message": DISCLAIMER,
        }
    ]
    if backend == "simulated":
        items.append(
            {
                "code": "simulated_backend",
                "severity": "warning",
                "message": (
                    "This prediction was produced by the simulated inference stand-in, "
                    "not by CellGemma. Results demonstrate the workflow only."
                ),
            }
        )
    if backend == "cellgemma":
        items.append(
            {
                "code": "model_prediction",
                "severity": "info",
                "message": (
                    "Produced by the real CellGemma checkpoint and decoder on the GPU "
                    "service. This is a model prediction, not an experimental measurement."
                ),
            }
        )
    if source == "synthetic-demo":
        items.append(
            {
                "code": "synthetic_data",
                "severity": "warning",
                "message": "Dataset is fully synthetic; no biological interpretation is valid.",
            }
        )
    if not observed_meta.get("available"):
        items.append(
            {
                "code": "no_observed_response",
                "severity": "warning",
                "message": f"No observed response available: {observed_meta.get('reason')}",
            }
        )
    if stress.get("flag"):
        items.append(
            {
                "code": "stress_burden",
                "severity": "warning",
                "message": (
                    "Predicted response is dominated by cellular-stress markers "
                    f"(mean LFC {stress['mean_lfc']:.2f}); apparent reversal may reflect "
                    "toxicity rather than a specific mechanism."
                ),
            }
        )
    agreement = metrics.get("replicate_agreement")
    if agreement is not None and agreement < 0.5:
        items.append(
            {
                "code": "low_replicate_agreement",
                "severity": "caution",
                "message": f"Replicate predictions disagree (mean r={agreement:.2f}).",
            }
        )
    for reason in ood_reasons:
        items.append({"code": "ood", "severity": "caution", "message": reason})
    if perturbation.dose is None or perturbation.timepoint_h is None:
        items.append(
            {
                "code": "missing_context",
                "severity": "caution",
                "message": "Dose or timepoint is missing; the response context is underspecified.",
            }
        )
    return items


def get_model_version(
    db: DbSession, backend: str, details: dict | None = None
) -> ModelVersion:
    name = "cellgemma-e4b" if backend == "cellgemma" else "cellgemma-e4b (simulated)"
    existing = db.scalar(select(ModelVersion).where(ModelVersion.name == name))
    if existing:
        if details:
            existing.checkpoint = details.get("checkpoint") or existing.checkpoint
            existing.decoder = details.get("decoder") or existing.decoder
            existing.revision = details.get("revision") or existing.revision
            db.commit()
        return existing
    model = ModelVersion(
        name=name,
        backend=backend,
        checkpoint=(details or {}).get("checkpoint")
        or (inference.MODEL_ID if backend == "cellgemma" else "n/a (simulated stand-in)"),
        decoder=(details or {}).get("decoder")
        or ("dataset-specific ExpressionDecoder" if backend == "cellgemma" else "n/a"),
        revision=(details or {}).get("revision") or ("official" if backend == "cellgemma" else "sim-1"),
        notes=(
            "Real checkpoint and decoder; official prompt format required."
            if backend == "cellgemma"
            else "Deterministic latent-effect simulation for workflow development."
        ),
    )
    db.add(model)
    db.commit()
    db.refresh(model)
    return model


def execute_job(job_id: str) -> None:
    """Run a queued prediction job. Safe to call from a worker thread."""
    db = SessionLocal()
    job: PredictionJob | None = None
    try:
        job = db.get(PredictionJob, job_id)
        if job is None:
            return
        if job.status not in {"queued", "running"}:
            return
        job.status = "running"
        job.stage = "loading dataset"
        job.progress = 10
        job.started_at = datetime.now(timezone.utc)
        db.commit()

        version = db.get(DatasetVersion, job.dataset_version_id)
        signature = db.get(Signature, job.signature_id)
        perturbation = db.get(Perturbation, job.perturbation_id)
        if not version or not signature or not perturbation:
            raise RuntimeError("Job references missing dataset, signature or perturbation.")
        if job.backend not in ALLOWED_BACKENDS:
            raise RuntimeError(f"Backend '{job.backend}' is not enabled.")

        expression = read_version(db, version)
        matrix, genes, prep = preprocessing.prepare_for_analysis(expression)
        job.stage = "computing observed response"
        job.progress = 30
        db.commit()

        observed, observed_meta = _observed_response(expression, matrix, genes, perturbation)

        job.stage = "running inference"
        job.progress = 45
        db.commit()
        adapter = inference.get_adapter(job.backend)
        disease_vector = {g: float(v) for g, v in (signature.vector or {}).items() if g in genes}
        override_dose = job.params.get("dose")
        override_time = job.params.get("timepoint_h")
        spec = inference.PerturbationSpec(
            name=perturbation.name,
            target=perturbation.target,
            dose=float(override_dose) if override_dose is not None else perturbation.dose,
            dose_unit=perturbation.dose_unit,
            timepoint_h=float(override_time)
            if override_time is not None
            else perturbation.timepoint_h,
            cell_line=perturbation.cell_line,
            population=perturbation.population,
            metadata=perturbation.meta or {},
        )
        result = adapter.predict(genes, disease_vector, spec, seed=int(job.params.get("seed", 7)))

        job.stage = "scoring reversal and pathways"
        job.progress = 65
        db.commit()

        reversal_result = reversal.reversal_score(
            disease_vector, result.predicted_lfc, seed=int(job.params.get("seed", 7))
        )
        pathway_rows = pathways.enrich(result.predicted_lfc)
        stress = pathways.stress_burden(result.predicted_lfc)
        metrics = evaluation.evaluate_all(
            result.predicted_lfc,
            observed or {},
            result.replicate_lfc,
            seed=int(job.params.get("seed", 7)),
        )
        if observed:
            metrics["pathway_consistency"] = pathways.pathway_consistency(
                result.predicted_lfc, observed
            )

        ood_reasons: list[str] = []
        cell_line = perturbation.cell_line
        if cell_line and cell_line not in SUPPORTED_CELL_LINES:
            ood_reasons.append(f"Cell line '{cell_line}' is outside the declared supported contexts.")
        if len(disease_vector) < 25:
            ood_reasons.append("Disease signature overlaps fewer than 25 predicted genes.")
        if job.backend == "simulated":
            ood_reasons.append("Simulated backend: not a validated model context.")

        warnings = _warnings_for(
            job.backend,
            perturbation,
            observed_meta,
            stress,
            metrics,
            ood_reasons,
            version.dataset.source,
        )

        dataset_payload = {
            "dataset_id": version.dataset.id,
            "dataset_name": version.dataset.name,
            "version": version.version,
            "source": version.dataset.source,
            "checksum": version.dataset.checksum,
            "license": version.dataset.license,
            "n_cells": version.n_cells,
            "n_genes": version.n_genes,
            "cell_line": perturbation.cell_line,
            "population": perturbation.population,
            "perturbation": perturbation.name,
            "target": perturbation.target,
            "dose": perturbation.dose,
            "dose_unit": perturbation.dose_unit,
            "timepoint_h": perturbation.timepoint_h,
            "signature_id": signature.id,
            "signature_name": signature.name,
            "signature_case": signature.case_population,
            "signature_control": signature.control_population,
            "signature_genes": len(disease_vector),
        }
        model_version = get_model_version(
            db, job.backend, (result.diagnostics or {}).get("provenance")
        )
        model_payload = {
            "name": model_version.name,
            "backend": model_version.backend,
            "checkpoint": model_version.checkpoint,
            "decoder": model_version.decoder,
            "revision": model_version.revision,
        }
        inference_payload = {
            "backend": job.backend,
            "seed": int(job.params.get("seed", 7)),
            "n_replicates": len(result.replicate_lfc),
            "diagnostics": result.diagnostics,
            "requested_dose": job.params.get("dose"),
            "requested_timepoint_h": job.params.get("timepoint_h"),
        }
        provenance = build_provenance(
            dataset=dataset_payload,
            signature={
                "id": signature.id,
                "name": signature.name,
                "method": signature.method,
                "case": signature.case_population,
                "control": signature.control_population,
                "stats": signature.stats,
            },
            model=model_payload,
            inference=inference_payload,
            preprocessing=prep,
            seed=int(job.params.get("seed", 7)),
            input_checksum=version.dataset.checksum,
        )
        provenance["observed_metadata"] = observed_meta
        provenance["stress_burden"] = stress
        provenance["pathway_sets"] = "naturax-curated-v1"
        provenance["analysis_hash"] = stable_hash(
            {"prov": provenance["provenance_hash"], "perturbation": perturbation.name}
        )

        prediction = Prediction(
            job_id=job.id,
            user_id=job.user_id,
            model_version_id=model_version.id,
            backend=job.backend,
            reversal_score=reversal_result["score"],
            reversal_score_weighted=reversal_result["weighted_score"],
            reversal_ci={
                "low": reversal_result["ci_low"],
                "high": reversal_result["ci_high"],
                "n_bootstrap": reversal_result["n_bootstrap"],
                "std": reversal_result["bootstrap_std"],
                "interpretation": reversal_result["interpretation"],
                "opposing_genes": reversal_result["opposing_genes"],
                "concordant_genes": reversal_result["concordant_genes"],
                "n_genes": reversal_result["n_genes"],
            },
            metrics=metrics,
            baselines={
                "mean_shift": metrics.get("mean_shift_baseline"),
                "random": metrics.get("random_baseline"),
                "skill_vs_mean_shift": metrics.get("skill_vs_mean_shift"),
            },
            warnings=warnings,
            ood=bool(ood_reasons),
            provenance=provenance,
            diagnostics=result.diagnostics,
            gene_count=len(result.predicted_lfc),
        )
        db.add(prediction)
        db.flush()

        ranked = sorted(
            result.predicted_lfc.items(), key=lambda kv: abs(kv[1]), reverse=True
        )
        for rank, (gene, value) in enumerate(ranked[:5000], start=1):
            observed_value = observed.get(gene) if observed else None
            db.add(
                GeneResult(
                    prediction_id=prediction.id,
                    gene=gene,
                    rank=rank,
                    predicted_lfc=float(value),
                    observed_lfc=float(observed_value) if observed_value is not None else None,
                    disease_value=float(disease_vector.get(gene, 0.0)),
                    is_deg=bool(abs(value) >= 0.5),
                    direction="up" if value > 0 else "down" if value < 0 else "neutral",
                )
            )

        for row in pathway_rows:
            db.add(
                PathwayResult(
                    prediction_id=prediction.id,
                    pathway=row["pathway"],
                    direction=row["direction"],
                    score=float(row["score"]),
                    p_value=float(row["p_value"]),
                    fdr=float(row["fdr"]),
                    n_overlap=int(row["n_overlap"]),
                    overlap_genes=row["overlap_genes"],
                    significant=bool(row["fdr_significant"]),
                )
            )

        db.add(
            Validation(
                prediction_id=prediction.id,
                split=observed_meta.get("split", "no observed response"),
                method="predicted vs observed log2FC; mean-shift and random baselines",
                metrics=metrics,
                notes=(
                    "Held-out perturbation response in the same cell population. "
                    "Not independent validation: same dataset and preprocessing."
                ),
            )
        )

        job.status = "completed"
        job.stage = "completed"
        job.progress = 100
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:  # noqa: BLE001 - job errors are recorded, not swallowed
        logger.exception("Prediction job %s failed", job_id)
        db.rollback()
        if job is not None:
            job.status = "failed"
            job.stage = "failed"
            job.error = f"{type(exc).__name__}: {exc}"
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()
