"""NX-001 validation harness.

Runs the alpha-stage endpoints on the documented synthetic demo dataset and
records what they can and cannot establish:

1. Baseline comparison - the simulated prediction is scored against
   mean-shift and random baselines using `science.evaluation`.
2. Signature stability - the disease signature is recomputed on repeated
   half-splits of the vehicle cells and R is recomputed, which probes
   sensitivity to signature composition rather than to cell-level noise.
3. Leakage probes - explicit assertions that the signature is built from
   untreated vehicle cells only, that signature cells and evaluated treated
   cells are disjoint, and a measurement of the generator coupling that makes
   the demo reversal score uninformative about real skill.

Every number printed here is produced by this script; nothing is hard-coded.
Outputs: docs/validation/nx-001-baseline-run.json and a Markdown summary.

Run from the repository root:
    PYTHONPATH=. .venv/bin/python scripts/validation_harness.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]

from science import evaluation, inference, preprocessing, reversal, signatures  # noqa: E402
from science.reproducibility import file_sha256, stable_hash, utc_now  # noqa: E402

EXPRESSION = ROOT / "datasets" / "examples" / "nx001_demo_expression.csv"
METADATA = ROOT / "datasets" / "examples" / "nx001_demo_metadata.csv"
MANIFEST = ROOT / "datasets" / "manifests" / "nx001-demo.json"
OUT_DIR = ROOT / "docs" / "validation"
SEED = 20261206
N_HALF_SPLITS = 20
N_PERMUTATIONS = 500
CONTROL = "vehicle"


def load() -> tuple[preprocessing.ExpressionDataset, np.ndarray, list[str], dict]:
    manifest = json.loads(MANIFEST.read_text())
    expression = preprocessing.load_dataset(EXPRESSION)
    import pandas as pd

    expression = preprocessing.attach_metadata(expression, pd.read_csv(METADATA))
    matrix, genes, prep = preprocessing.prepare_for_analysis(expression)
    manifest["_observed_checksums"] = {
        "expression_sha256": file_sha256(EXPRESSION),
        "metadata_sha256": file_sha256(METADATA),
    }
    manifest["_preprocessing"] = prep
    return expression, matrix, genes, manifest


def build_signature(
    obs, matrix, genes, case_mask, control_mask
) -> tuple[dict[str, float], dict, dict]:
    de = signatures.differential_expression(matrix, genes, case_mask, control_mask)
    sig = signatures.signed_signature(de)
    return sig["vector"], sig, signatures.signature_summary(de)


def main() -> None:
    expression, matrix, genes, manifest = load()
    obs = expression.obs
    population = obs["population"].astype(str).to_numpy()
    perturbation = obs["perturbation"].astype(str).to_numpy()
    cell_ids = obs.index.astype(str).to_numpy()
    is_control = np.array([str(v).lower() == CONTROL for v in perturbation])

    case_mask = (population == "resistant") & is_control
    control_mask = (population == "parental") & is_control
    disease, disease_sig, disease_summary = build_signature(
        obs, matrix, genes, case_mask, control_mask
    )

    compounds = [p for p in manifest["perturbations"]]
    predictions = {}
    observed = {}
    observed_meta = {}
    for entry in compounds:
        name = entry["name"]
        treated_mask = (population == "resistant") & (perturbation == name)
        background_mask = (population == "resistant") & is_control
        de = signatures.differential_expression(matrix, genes, treated_mask, background_mask)
        observed[name] = dict(zip(de["gene"], de["log2fc"].astype(float)))
        observed_meta[name] = {
            "treated_cells": int(treated_mask.sum()),
            "control_cells": int(background_mask.sum()),
            "n_deg": int(de["is_deg"].sum()),
            "cell_ids": sorted(cell_ids[treated_mask].tolist()),
        }
        spec = inference.PerturbationSpec(
            name=name,
            target=entry.get("target"),
            dose=entry.get("dose"),
            dose_unit=entry.get("dose_unit"),
            timepoint_h=entry.get("timepoint_h"),
            cell_line="MCF7",
            population=entry.get("population"),
            metadata={
                "target_pathway": entry.get("target_pathway"),
                "module_direction": entry.get("module_direction", 1.0),
                "latent_alpha": entry.get("latent_alpha", 0.45),
            },
        )
        result = inference.SimulatedCellGemma(n_replicates=3).predict(
            genes, disease, spec, seed=7
        )
        predictions[name] = result

    # ---- leakage probes -------------------------------------------------
    signature_cells = set(cell_ids[case_mask | control_mask].tolist())
    treated_cells = set()
    for name in observed_meta:
        treated_cells |= set(observed_meta[name]["cell_ids"])
    leakage = {
        "signature_cells_total": len(signature_cells),
        "signature_cells_that_are_treated": int(
            sum(1 for cid in signature_cells if cid not in set(cell_ids[is_control].tolist()))
        ),
        "signature_and_evaluation_cells_disjoint": not bool(signature_cells & treated_cells),
        "signature_case_population": "resistant (vehicle only)",
        "signature_control_population": "parental (vehicle only)",
        "evaluation_split": "held-out treated cells vs population-matched vehicle cells",
        "cell_level_random_split_used": False,
    }
    if not leakage["signature_and_evaluation_cells_disjoint"]:
        raise SystemExit("LEAKAGE: signature cells overlap evaluated treated cells")

    # ---- baseline comparison -------------------------------------------
    rows = []
    for name, result in predictions.items():
        metrics = evaluation.evaluate_all(
            result.predicted_lfc, observed[name], replicates=result.replicate_lfc, seed=SEED
        )
        rev = reversal.reversal_score(disease, result.predicted_lfc, seed=SEED)
        rows.append(
            {
                "compound": name,
                "latent_alpha": result.diagnostics["latent_alpha"],
                "alpha_estimate": result.diagnostics["alpha_estimate"],
                "reversal_score": rev["score"],
                "reversal_ci": [rev["ci_low"], rev["ci_high"]],
                "weighted_score": rev["weighted_score"],
                "model_pearson": metrics["model"]["pearson"],
                "model_spearman": metrics["model"]["spearman"],
                "mean_shift_pearson": metrics["mean_shift_baseline"]["pearson"],
                "random_pearson": metrics["random_baseline"]["pearson"],
                "skill_vs_mean_shift": metrics["skill_vs_mean_shift"],
                "deg": metrics["deg"],
                "replicate_agreement": metrics["replicate_agreement"],
            }
        )

    alphas = np.array([r["latent_alpha"] for r in rows], dtype=float)
    scores = np.array([r["reversal_score"] for r in rows], dtype=float)
    generator_coupling = {
        "pearson_r_vs_latent_alpha": float(np.corrcoef(alphas, scores)[0, 1]),
        "note": (
            "The simulated model is generated from the same disease vector it is "
            "scored against (P = -alpha * D/|D| + module + noise), so R tracks the "
            "generative parameter almost exactly. This confirms the implementation "
            "is correct; it is not evidence of predictive skill."
        ),
    }

    # ---- signature-stability half-splits --------------------------------
    rng = np.random.default_rng(SEED)
    case_idx = np.flatnonzero(case_mask)
    control_idx = np.flatnonzero(control_mask)
    half_split_scores: dict[str, list[float]] = {name: [] for name in predictions}
    for _ in range(N_HALF_SPLITS):
        half_case = rng.permutation(case_idx)[: len(case_idx) // 2]
        half_control = rng.permutation(control_idx)[: len(control_idx) // 2]
        m_case = np.zeros(len(cell_ids), dtype=bool)
        m_control = np.zeros(len(cell_ids), dtype=bool)
        m_case[half_case] = True
        m_control[half_control] = True
        vector, _, _ = build_signature(obs, matrix, genes, m_case, m_control)
        for name, result in predictions.items():
            half_split_scores[name].append(
                reversal.reversal_score(vector, result.predicted_lfc, n_bootstrap=50, seed=SEED)["score"]
            )

    stability = {}
    for name, values in half_split_scores.items():
        arr = np.array(values)
        stability[name] = {
            "n_splits": len(arr),
            "min": float(arr.min()),
            "median": float(np.median(arr)),
            "max": float(arr.max()),
            "sd": float(arr.std(ddof=1)),
        }

    # ---- permuted-signature null ----------------------------------------
    perm_rng = np.random.default_rng(SEED)
    disease_values = np.array(list(disease.values()), dtype=float)
    disease_keys = list(disease.keys())
    null = {}
    for name, result in predictions.items():
        pred = np.array([result.predicted_lfc[g] for g in disease_keys], dtype=float)
        draws = np.empty(N_PERMUTATIONS)
        for i in range(N_PERMUTATIONS):
            permuted = dict(zip(disease_keys, perm_rng.permutation(disease_values)))
            draws[i] = reversal.reversal_score(permuted, result.predicted_lfc, n_bootstrap=1, seed=i)["score"]
        observed_score = float(next(r for r in rows if r["compound"] == name)["reversal_score"])
        null[name] = {
            "null_mean": float(draws.mean()),
            "null_sd": float(draws.std(ddof=1)),
            "null_p95": float(np.percentile(draws, 95)),
            "empirical_p_two_sided": float(
                (np.sum(np.abs(draws) >= abs(observed_score)) + 1) / (N_PERMUTATIONS + 1)
            ),
        }

    payload = {
        "generated_at": utc_now(),
        "dataset": {
            "name": manifest.get("dataset"),
            "source": manifest.get("source"),
            "license": manifest.get("license"),
            "checksums": manifest["_observed_checksums"],
            "checksum_matches_manifest": (
                manifest["_observed_checksums"]["expression_sha256"]
                == manifest.get("checksums", {}).get("expression_sha256")
            ),
            "n_cells": int(matrix.shape[0]),
            "n_genes": int(matrix.shape[1]),
            "seed": SEED,
            "preprocessing": manifest["_preprocessing"],
        },
        "signature": {
            "vector_hash": stable_hash(disease),
            "n_genes": disease_sig["n_genes"],
            "n_up": disease_sig["n_up"],
            "n_down": disease_sig["n_down"],
            "summary": disease_summary,
        },
        "leakage_probes": leakage,
        "generator_coupling": generator_coupling,
        "compounds": rows,
        "half_split_stability": stability,
        "permuted_signature_null": null,
        "limits": [
            "All inputs and the predictive model are synthetic; no claim about biology.",
            "The simulated backend reuses the disease vector, so R is not independent evidence.",
            "Real-data validation requires the Tahoe-100M subset and the official CellGemma decoder.",
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "nx-001-baseline-run.json").write_text(json.dumps(payload, indent=2) + "\n")

    lines = [
        "# NX-001 baseline run (auto-generated)",
        "",
        f"Generated {payload['generated_at']} by `scripts/validation_harness.py`.",
        "",
        f"Dataset: {payload['dataset']['name']} ({payload['dataset']['n_cells']} cells x "
        f"{payload['dataset']['n_genes']} genes, checksum match: "
        f"{payload['dataset']['checksum_matches_manifest']}).",
        "",
        "| Compound | latent alpha | R | 95% CI | Pearson | mean-shift | random | skill | replicate r |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['compound']} | {r['latent_alpha']:+.2f} | {r['reversal_score']:+.3f} | "
            f"[{r['reversal_ci'][0]:+.3f}, {r['reversal_ci'][1]:+.3f}] | "
            f"{r['model_pearson']:+.3f} | {r['mean_shift_pearson']:+.3f} | "
            f"{r['random_pearson']:+.3f} | {r['skill_vs_mean_shift']:+.3f} | "
            f"{r['replicate_agreement']:+.3f} |"
        )
    lines += [
        "",
        f"Correlation between R and the generative latent alpha: "
        f"{generator_coupling['pearson_r_vs_latent_alpha']:+.3f} "
        "(near 1.0 is expected and shows the demo cannot validate predictive skill).",
        "",
        "| Compound | half-split R median | min | max | sd | permuted-signature p |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in predictions:
        s = stability[name]
        lines.append(
            f"| {name} | {s['median']:+.3f} | {s['min']:+.3f} | {s['max']:+.3f} | "
            f"{s['sd']:.3f} | {null[name]['empirical_p_two_sided']:.3f} |"
        )
    (OUT_DIR / "nx-001-baseline-run.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
