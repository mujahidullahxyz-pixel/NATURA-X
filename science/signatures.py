"""Differential expression and signed disease signatures."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def benjamini_hochberg(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float)
    n = p.size
    if n == 0:
        return p
    order = np.argsort(p)
    ranked = p[order] * n / np.arange(1, n + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adjusted = np.empty(n, dtype=float)
    adjusted[order] = np.clip(ranked, 0.0, 1.0)
    return adjusted


def differential_expression(
    matrix: np.ndarray,
    genes: list[str],
    case_mask: np.ndarray,
    control_mask: np.ndarray,
    min_cells: int = 3,
    lfc_threshold: float = 0.5,
    padj_threshold: float = 0.1,
) -> pd.DataFrame:
    """Welch t-test on log1p(CPM) values.

    Returns one row per gene with log2 fold change (case - control), means,
    t statistic, two-sided p value, BH-adjusted p value and DEG flags.
    """
    case_mask = np.asarray(case_mask, dtype=bool)
    control_mask = np.asarray(control_mask, dtype=bool)
    if case_mask.sum() < min_cells or control_mask.sum() < min_cells:
        raise ValueError(
            f"Need at least {min_cells} cells per group "
            f"(case={int(case_mask.sum())}, control={int(control_mask.sum())})."
        )
    case = matrix[case_mask]
    control = matrix[control_mask]
    mean_case = case.mean(axis=0)
    mean_control = control.mean(axis=0)
    log2fc = (mean_case - mean_control) / np.log(2.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        t_stat, p_value = stats.ttest_ind(case, control, axis=0, equal_var=False)
    t_stat = np.nan_to_num(t_stat, nan=0.0)
    p_value = np.nan_to_num(p_value, nan=1.0)
    p_value = np.clip(p_value, 0.0, 1.0)
    padj = benjamini_hochberg(p_value)
    frame = pd.DataFrame(
        {
            "gene": genes,
            "log2fc": log2fc,
            "mean_case": mean_case,
            "mean_control": mean_control,
            "t_stat": t_stat,
            "p_value": p_value,
            "padj": padj,
        }
    )
    frame["is_deg"] = (frame["padj"] <= padj_threshold) & (frame["log2fc"].abs() >= lfc_threshold)
    frame["direction"] = np.where(frame["log2fc"] > 0, "up", "down")
    return frame.sort_values(["padj", "log2fc"], ascending=[True, False]).reset_index(drop=True)


def signed_signature(
    de_frame: pd.DataFrame,
    padj_threshold: float = 0.1,
    lfc_threshold: float = 0.5,
) -> dict:
    """Build the signed disease vector D.

    Genes meeting both the adjusted-p and effect-size thresholds carry their
    log2 fold change; all other genes are zero. This keeps D oriented and
    sparse, rather than letting thousands of null genes dominate a cosine.
    """
    mask = (de_frame["padj"] <= padj_threshold) & (de_frame["log2fc"].abs() >= lfc_threshold)
    selected = de_frame.loc[mask, ["gene", "log2fc", "padj"]]
    vector = {str(row.gene): float(row.log2fc) for row in selected.itertuples()}
    up = selected[selected["log2fc"] > 0]
    down = selected[selected["log2fc"] < 0]
    return {
        "vector": vector,
        "n_genes": len(vector),
        "n_up": int(len(up)),
        "n_down": int(len(down)),
        "thresholds": {
            "padj": padj_threshold,
            "abs_log2fc": lfc_threshold,
            "statistic": "Welch t-test on log1p(CPM)",
        },
        "top_up": up.sort_values("log2fc", ascending=False).head(10)["gene"].tolist(),
        "top_down": down.sort_values("log2fc").head(10)["gene"].tolist(),
    }


def signature_summary(de_frame: pd.DataFrame) -> dict:
    deg = de_frame[de_frame["is_deg"]]
    return {
        "n_tested": int(len(de_frame)),
        "n_deg": int(len(deg)),
        "n_up": int((deg["direction"] == "up").sum()),
        "n_down": int((deg["direction"] == "down").sum()),
        "strongest": deg.reindex(deg["log2fc"].abs().sort_values(ascending=False).index)
        .head(10)[["gene", "log2fc", "padj"]]
        .to_dict(orient="records"),
    }
