"""Reproducible report generation (Markdown, CSV, JSON)."""

from __future__ import annotations

import csv
import io
import json

from .config import DISCLAIMER
from .models import Prediction


def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def gene_rows(prediction: Prediction, limit: int = 200) -> list[dict]:
    rows = sorted(prediction.gene_results, key=lambda r: r.rank)[:limit]
    return [
        {
            "gene": r.gene,
            "rank": r.rank,
            "predicted_lfc": r.predicted_lfc,
            "observed_lfc": r.observed_lfc,
            "disease_value": r.disease_value,
            "is_deg": r.is_deg,
            "direction": r.direction,
        }
        for r in rows
    ]


def to_csv(prediction: Prediction) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["gene", "rank", "predicted_lfc", "observed_lfc", "disease_value", "is_deg", "direction"]
    )
    for row in sorted(prediction.gene_results, key=lambda r: r.rank):
        writer.writerow(
            [
                row.gene,
                row.rank,
                f"{row.predicted_lfc:.6f}",
                "" if row.observed_lfc is None else f"{row.observed_lfc:.6f}",
                "" if row.disease_value is None else f"{row.disease_value:.6f}",
                row.is_deg,
                row.direction,
            ]
        )
    return buffer.getvalue()


def to_json(prediction: Prediction, context: dict) -> str:
    metrics = prediction.metrics or {}
    payload = {
        "prediction_id": prediction.id,
        "job_id": prediction.job_id,
        "backend": prediction.backend,
        "created_at": prediction.created_at.isoformat(),
        "context": context,
        "reversal": {
            "score": prediction.reversal_score,
            "weighted_score": prediction.reversal_score_weighted,
            "interval": prediction.reversal_ci,
        },
        "metrics": metrics,
        "baselines": prediction.baselines,
        "warnings": prediction.warnings,
        "out_of_distribution": prediction.ood,
        "pathways": [
            {
                "pathway": p.pathway,
                "direction": p.direction,
                "score": p.score,
                "p_value": p.p_value,
                "fdr": p.fdr,
                "n_overlap": p.n_overlap,
                "overlap_genes": p.overlap_genes,
                "significant": p.significant,
            }
            for p in sorted(prediction.pathway_results, key=lambda p: p.fdr)
        ],
        "provenance": prediction.provenance,
        "genes": gene_rows(prediction, limit=5000),
        "disclaimer": DISCLAIMER,
    }
    return json.dumps(payload, indent=2, default=str)


def to_markdown(prediction: Prediction, context: dict) -> str:
    prov = prediction.provenance or {}
    dataset = prov.get("dataset", {})
    model = prov.get("model", {})
    metrics = prediction.metrics or {}
    model_metrics = metrics.get("model", {})
    ci = prediction.reversal_ci or {}
    lines = [
        f"# NATURA-X report — prediction {prediction.id}",
        "",
        f"**Generated:** {prediction.created_at.isoformat()}  ",
        f"**Backend:** `{prediction.backend}`  ",
        f"**Provenance hash:** `{prov.get('provenance_hash', 'n/a')}`",
        "",
        "> " + DISCLAIMER,
        "",
        "## 1. Study and dataset",
        "",
        f"- Dataset: **{dataset.get('dataset_name')}** (version {dataset.get('version')})",
        f"- Source / assay: {dataset.get('source')} / {dataset.get('assay', 'n/a')}",
        f"- Cells / genes: {dataset.get('n_cells')} / {dataset.get('n_genes')}",
        f"- Dataset checksum (SHA-256): `{dataset.get('checksum')}`",
        f"- License: {dataset.get('license') or 'n/a'}",
        "",
        "## 2. Cell context and perturbation",
        "",
        f"- Cell line: {dataset.get('cell_line') or 'n/a'}",
        f"- Population: {dataset.get('population') or 'n/a'}",
        f"- Perturbation: **{dataset.get('perturbation')}** (target {dataset.get('target') or 'n/a'})",
        f"- Dose: {dataset.get('dose')} {dataset.get('dose_unit') or ''}",
        f"- Timepoint: {dataset.get('timepoint_h')} h",
        f"- Disease signature: {dataset.get('signature_name')} "
        f"({dataset.get('signature_case')} vs {dataset.get('signature_control')}, "
        f"{dataset.get('signature_genes')} genes)",
        "",
        "## 3. Preprocessing",
        "",
        f"- Gene harmonization: {prov.get('preprocessing', {}).get('gene_harmonization')}",
        f"- Filtering: {prov.get('preprocessing', {}).get('filtering', {}).get('min_cells')} cells minimum; "
        f"{prov.get('preprocessing', {}).get('filtering', {}).get('n_dropped')} genes dropped",
        f"- Normalization: {prov.get('preprocessing', {}).get('normalization', {}).get('method')}",
        "",
        "## 4. Model and inference",
        "",
        f"- Model: {model.get('name')}",
        f"- Backend: {model.get('backend')}",
        f"- Checkpoint: {model.get('checkpoint')}",
        f"- Decoder: {model.get('decoder')}",
        f"- Revision: {model.get('revision')}",
        f"- Seed: {prov.get('random_seed')}",
        "",
        "## 5. Reversal analysis",
        "",
        f"- Directional reversal score R = -cos(D, P): **{_fmt(prediction.reversal_score)}**",
        f"- 95% bootstrap interval: [{_fmt(ci.get('low'))}, {_fmt(ci.get('high'))}]",
        f"- Weighted score: {_fmt(prediction.reversal_score_weighted)}",
        f"- Interpretation: {ci.get('interpretation', 'n/a')}",
        "",
        "A positive score means the predicted response points opposite to the disease "
        "signature. It does not demonstrate efficacy, safety, or restored cell function.",
        "",
        "## 6. Evaluation against observed response",
        "",
        f"- Split: {prov.get('observed_metadata', {}).get('split', 'n/a')}",
        f"- Pearson r: {_fmt(model_metrics.get('pearson'))}",
        f"- Spearman rho: {_fmt(model_metrics.get('spearman'))}",
        f"- Mean-shift baseline Pearson: {_fmt(metrics.get('mean_shift_baseline', {}).get('pearson'))}",
        f"- Random baseline Pearson: {_fmt(metrics.get('random_baseline', {}).get('pearson'))}",
        f"- DEG precision / recall: {_fmt(metrics.get('deg', {}).get('precision'))} / "
        f"{_fmt(metrics.get('deg', {}).get('recall'))}",
        f"- Replicate agreement: {_fmt(metrics.get('replicate_agreement'))}",
        "",
        "## 7. Pathway evidence",
        "",
        "| Pathway | Direction | FDR | Overlap |",
        "| --- | --- | --- | --- |",
    ]
    for row in sorted(prediction.pathway_results, key=lambda p: p.fdr)[:10]:
        lines.append(
            f"| {row.pathway} | {row.direction} | {row.fdr:.3f} | {row.n_overlap} |"
        )
    lines += ["", "## 8. Top predicted genes", "", "| Rank | Gene | Predicted LFC | Observed LFC | Drug |", "| --- | --- | --- | --- | --- |"]
    for row in gene_rows(prediction, limit=20):
        lines.append(
            f"| {row['rank']} | {row['gene']} | {row['predicted_lfc']:.3f} | "
            f"{_fmt(row['observed_lfc'])} | {row['disease_value']:.3f} |"
        )
    lines += ["", "## 9. Warnings and limitations", ""]
    for warning in prediction.warnings or []:
        lines.append(f"- **{warning.get('severity')}** `{warning.get('code')}`: {warning.get('message')}")
    lines += [
        "",
        "- Single dataset, single preprocessing configuration; no independent cohort.",
        "- Predictions are not experimentally validated.",
        "- Reversal scoring depends on signature gene selection and expression space.",
        "",
        "## 10. Reproducibility",
        "",
        "```json",
        json.dumps(
            {
                "seed": prov.get("random_seed"),
                "software": prov.get("software"),
                "inference": prov.get("inference"),
                "signature": prov.get("signature", {}).get("id"),
                "provenance_hash": prov.get("provenance_hash"),
            },
            indent=2,
            default=str,
        ),
        "```",
        "",
        "Re-running the same job with the same dataset checksum, signature, seed and "
        "backend reproduces this output exactly for the simulated backend.",
    ]
    return "\n".join(lines) + "\n"
