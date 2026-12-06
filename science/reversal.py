"""Directional reversal scoring with uncertainty.

R_j = -cosine(D, P_j). Positive means the predicted perturbation response
points opposite to the disease signature in the chosen expression space.
A positive score is a hypothesis-generating signal only: it is not evidence
of efficacy, safety, restoration of healthy function, or clinical benefit.
"""

from __future__ import annotations

import numpy as np


def _aligned_vectors(disease: dict[str, float], predicted: dict[str, float]):
    genes = [g for g in disease.keys() if g in predicted]
    d = np.array([disease[g] for g in genes], dtype=float)
    p = np.array([predicted[g] for g in genes], dtype=float)
    return genes, d, p


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


def weighted_cosine(disease: np.ndarray, predicted: np.ndarray) -> float:
    """Weight each gene by its disease-signature magnitude: |D| * cos(D, P)."""
    weights = np.abs(disease)
    denom = float(np.linalg.norm(weights * disease) * np.linalg.norm(weights * predicted))
    if denom == 0.0:
        return 0.0
    return float(np.dot(weights * disease, weights * predicted) / denom)


def reversal_score(
    disease: dict[str, float],
    predicted: dict[str, float],
    n_bootstrap: int = 500,
    seed: int = 0,
) -> dict:
    """Compute unweighted and weighted reversal scores plus a bootstrap CI.

    The bootstrap resamples signature genes (not cells), which propagates
    uncertainty in signature composition into the score. It does not capture
    model uncertainty or biological variability between donors.
    """
    genes, d, p = _aligned_vectors(disease, predicted)
    if len(genes) < 10:
        raise ValueError(
            f"Only {len(genes)} signature genes overlap the prediction; need >= 10."
        )
    score = -cosine(d, p)
    weighted = -weighted_cosine(d, p)

    rng = np.random.default_rng(seed)
    draws = np.empty(n_bootstrap)
    n = len(genes)
    for i in range(n_bootstrap):
        idx = rng.integers(0, n, size=n)
        draws[i] = -cosine(d[idx], p[idx])
    lower, upper = np.percentile(draws, [2.5, 97.5])

    # Genes contributing most to opposition (negative product => opposite sign).
    contributions = d * p
    order = np.argsort(contributions)
    opposing = [
        {"gene": genes[i], "disease": float(d[i]), "predicted": float(p[i])}
        for i in order[:10]
    ]
    concordant = [
        {"gene": genes[i], "disease": float(d[i]), "predicted": float(p[i])}
        for i in order[::-1][:10]
    ]

    return {
        "score": float(score),
        "weighted_score": float(weighted),
        "ci_low": float(lower),
        "ci_high": float(upper),
        "n_bootstrap": n_bootstrap,
        "n_genes": n,
        "bootstrap_std": float(np.std(draws)),
        "opposing_genes": opposing,
        "concordant_genes": concordant,
        "interpretation": (
            "Opposes disease signature" if score > 0.1
            else "Concordant with disease signature" if score < -0.1
            else "Weak / ambiguous direction"
        ),
    }
