"""Prediction evaluation against observed responses, with baselines."""

from __future__ import annotations

import warnings

import numpy as np
from scipy import stats


def _pairs(predicted: dict[str, float], observed: dict[str, float]):
    genes = [g for g in predicted if g in observed]
    p = np.array([predicted[g] for g in genes], dtype=float)
    o = np.array([observed[g] for g in genes], dtype=float)
    return genes, p, o


def correlation_metrics(predicted: dict[str, float], observed: dict[str, float]) -> dict:
    genes, p, o = _pairs(predicted, observed)
    if len(genes) < 10:
        return {"n_genes": len(genes), "pearson": None, "spearman": None}
    if np.std(p) == 0 or np.std(o) == 0:
        return {"n_genes": len(genes), "pearson": 0.0, "spearman": 0.0}
    pearson = float(np.corrcoef(p, o)[0, 1])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        spearman = float(stats.spearmanr(p, o).statistic)
    if np.isnan(spearman):
        spearman = 0.0
    return {"n_genes": len(genes), "pearson": pearson, "spearman": spearman}


def deg_metrics(
    predicted: dict[str, float],
    observed: dict[str, float],
    threshold: float = 0.5,
    top_k: int | None = None,
) -> dict:
    """Precision / recall / Jaccard of differential genes (|LFC| >= threshold)."""
    genes, p, o = _pairs(predicted, observed)
    n = len(genes)
    if n == 0:
        return {"precision": None, "recall": None, "jaccard": None, "n_predicted": 0, "n_observed": 0}
    pred_deg = {g for g, v in predicted.items() if g in observed and abs(v) >= threshold}
    obs_deg = {g for g, v in observed.items() if g in predicted and abs(v) >= threshold}
    if top_k:
        pred_deg = set(sorted(pred_deg, key=lambda g: -abs(predicted[g]))[:top_k])
    tp = len(pred_deg & obs_deg)
    precision = tp / len(pred_deg) if pred_deg else 0.0
    recall = tp / len(obs_deg) if obs_deg else 0.0
    union = pred_deg | obs_deg
    return {
        "precision": float(precision),
        "recall": float(recall),
        "jaccard": float(tp / len(union)) if union else 0.0,
        "n_predicted": len(pred_deg),
        "n_observed": len(obs_deg),
        "threshold": threshold,
    }


def replication_agreement(replicates: list[dict[str, float]]) -> float | None:
    """Mean pairwise Pearson correlation across replicate predictions."""
    if len(replicates) < 2:
        return None
    scores = []
    for i in range(len(replicates)):
        for j in range(i + 1, len(replicates)):
            genes = [g for g in replicates[i] if g in replicates[j]]
            if len(genes) < 10:
                continue
            a = np.array([replicates[i][g] for g in genes])
            b = np.array([replicates[j][g] for g in genes])
            if np.std(a) == 0 or np.std(b) == 0:
                scores.append(0.0)
                continue
            scores.append(float(np.corrcoef(a, b)[0, 1]))
    return float(np.mean(scores)) if scores else None


def mean_shift_baseline(genes: list[str], observed: dict[str, float]) -> dict[str, float]:
    """Baseline: predict the average observed response for every gene.

    Uses the observed vector's mean, which is the weakest sensible baseline and
    is deliberately included so reported skill is not overstated.
    """
    mean = float(np.mean(list(observed.values()))) if observed else 0.0
    return {gene: mean for gene in genes}


def random_baseline(
    genes: list[str], observed: dict[str, float], seed: int = 0
) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    scale = float(np.std(list(observed.values()))) if observed else 1.0
    return {gene: float(rng.normal(0, scale or 1.0)) for gene in genes}


def evaluate_all(
    predicted: dict[str, float],
    observed: dict[str, float],
    replicates: list[dict[str, float]] | None = None,
    seed: int = 0,
) -> dict:
    genes = list(predicted.keys())
    observed_subset = {g: observed[g] for g in genes if g in observed}
    baseline = mean_shift_baseline(list(observed_subset.keys()), observed_subset)
    random = random_baseline(list(observed_subset.keys()), observed_subset, seed=seed)
    metrics = {
        "model": correlation_metrics(predicted, observed),
        "mean_shift_baseline": correlation_metrics(baseline, observed),
        "random_baseline": correlation_metrics(random, observed),
        "deg": deg_metrics(predicted, observed),
        "replicate_agreement": replication_agreement(replicates or []),
    }
    model_r = metrics["model"]["pearson"]
    metrics["skill_vs_mean_shift"] = (
        None if model_r is None else float(model_r - (metrics["mean_shift_baseline"]["pearson"] or 0.0))
    )
    return metrics
