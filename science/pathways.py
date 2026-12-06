"""Hypergeometric pathway enrichment over predicted response directions."""

from __future__ import annotations

import numpy as np
from scipy import stats

from .pathway_sets import PATHWAY_SETS, STRESS_GENES, all_pathway_genes


def top_response_genes(predicted: dict[str, float], n: int = 150) -> list[str]:
    ranked = sorted(predicted.items(), key=lambda kv: abs(kv[1]), reverse=True)
    return [gene for gene, _ in ranked[:n]]


def enrich(
    predicted: dict[str, float],
    min_abs_lfc: float = 0.25,
    fdr_threshold: float = 0.25,
    pathway_sets: dict[str, list[str]] | None = None,
) -> list[dict]:
    """One-sided hypergeometric test for each pathway.

    Background = genes present in the prediction. Hits = response genes above
    |min_abs_lfc|. Direction is the mean signed response of the pathway's hit
    genes, so an enrichment can be reported as suppressed rather than induced.
    """
    pathway_sets = pathway_sets or PATHWAY_SETS
    background = set(predicted.keys())
    hits = {g for g, v in predicted.items() if abs(v) >= min_abs_lfc}
    n_background = len(background)
    n_hits = len(hits)
    results: list[dict] = []

    for name, members in pathway_sets.items():
        members_in_bg = [g for g in members if g in background]
        if len(members_in_bg) < 5:
            continue
        overlap = [g for g in members_in_bg if g in hits]
        k = len(overlap)
        if n_hits == 0:
            continue
        p_value = float(
            stats.hypergeom.sf(k - 1, n_background, len(members_in_bg), n_hits)
        )
        values = [predicted[g] for g in overlap] or [0.0]
        direction = "induced" if float(np.mean(values)) >= 0 else "suppressed"
        results.append(
            {
                "pathway": name,
                "n_pathway_genes": len(members_in_bg),
                "n_overlap": k,
                "overlap_genes": sorted(overlap, key=lambda g: -abs(predicted[g]))[:15],
                "direction": direction,
                "score": float(np.mean(values)),
                "p_value": p_value,
                "fdr": 1.0,
                "fdr_significant": False,
            }
        )

    if not results:
        return results

    p_values = np.array([r["p_value"] for r in results])
    order = np.argsort(p_values)
    m = len(p_values)
    adjusted = p_values.copy()
    running = 1.0
    for rank_idx, idx in enumerate(order[::-1], start=1):
        rank = m - rank_idx + 1
        running = min(running, p_values[idx] * m / rank)
        adjusted[idx] = running
    for result, fdr in zip(results, adjusted):
        result["fdr"] = float(min(1.0, max(0.0, fdr)))
        result["fdr_significant"] = bool(result["fdr"] <= fdr_threshold)

    results.sort(key=lambda r: (r["fdr"], -r["n_overlap"]))
    return results


def stress_burden(predicted: dict[str, float]) -> dict:
    """Mean predicted response across canonical cellular-stress markers.

    A large positive burden is a warning that an apparent reversal may be
    driven by generic stress or death rather than a specific mechanism.
    """
    present = {g: predicted[g] for g in STRESS_GENES if g in predicted}
    if not present:
        return {"mean_lfc": 0.0, "genes": 0, "flag": False}
    mean_lfc = float(np.mean(list(present.values())))
    return {
        "mean_lfc": mean_lfc,
        "genes": len(present),
        "flag": bool(mean_lfc > 0.5),
        "markers": sorted(present, key=lambda g: -present[g])[:8],
    }


def pathway_consistency(predicted: dict[str, float], observed: dict[str, float]) -> dict:
    """Jaccard overlap of the top enriched pathways in prediction vs observation."""
    pred = {r["pathway"] for r in enrich(predicted)[:5]}
    obs = {r["pathway"] for r in enrich(observed)[:5]}
    if not pred and not obs:
        return {"jaccard": 0.0, "shared": [], "predicted": [], "observed": []}
    shared = sorted(pred & obs)
    union = pred | obs
    return {
        "jaccard": len(shared) / len(union) if union else 0.0,
        "shared": shared,
        "predicted": sorted(pred),
        "observed": sorted(obs),
    }


def pathway_gene_universe() -> list[str]:
    return all_pathway_genes()
