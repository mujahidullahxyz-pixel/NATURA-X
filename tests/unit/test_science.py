"""Unit tests for scientific methods."""

from __future__ import annotations

import numpy as np
import pytest

from science import evaluation, pathways, preprocessing, reversal, signatures
from science.inference import PerturbationSpec, SimulatedCellGemma


def test_benjamini_hochberg_is_monotone_and_bounded():
    p = np.array([0.001, 0.02, 0.03, 0.2, 0.9])
    adjusted = signatures.benjamini_hochberg(p)
    assert np.all(adjusted >= p - 1e-12)
    assert np.all((adjusted >= 0) & (adjusted <= 1))
    order = np.argsort(p)
    assert np.all(np.diff(adjusted[order]) >= -1e-12)


def test_differential_expression_finds_planted_gene():
    rng = np.random.default_rng(1)
    n_cells, n_genes = 60, 40
    matrix = rng.normal(2.0, 0.3, size=(n_cells, n_genes))
    matrix[:30, 3] += 2.0  # planted up-regulation
    genes = [f"G{i}" for i in range(n_genes)]
    case = np.zeros(n_cells, dtype=bool)
    case[:30] = True
    control = ~case
    de = signatures.differential_expression(matrix, genes, case, control)
    row = de[de["gene"] == "G3"].iloc[0]
    assert row["log2fc"] > 1.5
    assert row["padj"] < 0.01
    assert row["is_deg"]


def test_signed_signature_thresholds_and_direction():
    matrix = np.array(
        [
            [1, 1, 1, 1],
            [1, 1, 1, 1],
            [1, 1, 1, 1],
            [3, 0.1, 1, 1],
            [3, 0.1, 1, 1],
            [3, 0.1, 1, 1],
        ],
        dtype=float,
    )
    case = np.array([False, False, False, True, True, True])
    control = ~case
    de = signatures.differential_expression(
        matrix, ["UP", "DOWN", "FLAT", "FLAT2"], case, control
    )
    signature = signatures.signed_signature(de, padj_threshold=0.5, lfc_threshold=0.5)
    assert "UP" in signature["vector"]
    assert signature["vector"]["UP"] > 0


def test_reversal_score_sign_and_interval():
    disease = {f"G{i}": (1.0 if i < 20 else 0.0) for i in range(60)}
    opposing = {f"G{i}": (-0.8 if i < 20 else 0.0) for i in range(60)}
    concordant = {f"G{i}": (0.8 if i < 20 else 0.0) for i in range(60)}
    result = reversal.reversal_score(disease, opposing, n_bootstrap=100, seed=0)
    assert result["score"] == pytest.approx(1.0)
    assert result["ci_low"] <= result["ci_high"]
    assert reversal.reversal_score(disease, concordant, n_bootstrap=50, seed=0)["score"] < 0


def test_reversal_requires_enough_overlap():
    with pytest.raises(ValueError):
        reversal.reversal_score({"A": 1.0}, {"A": -1.0}, n_bootstrap=10)


def test_normalization_is_log_cpm():
    data = preprocessing.ExpressionDataset(
        matrix=np.array([[10, 10], [10, 10]], dtype=float),
        genes=["A", "B"],
        obs=preprocessing.pd.DataFrame({"cell_id": ["c1", "c2"]}),
    )
    matrix, params = preprocessing.normalize_log1p_cpm(data)
    assert params["method"] == "log1p(CPM)"
    assert np.allclose(matrix[0], np.log1p([500_000, 500_000]))


def test_gene_harmonization_collapses_duplicates():
    data = preprocessing.ExpressionDataset(
        matrix=np.array([[1, 5, 2], [1, 7, 3]], dtype=float),
        genes=["a", "A", "ENSG1.2"],
        obs=preprocessing.pd.DataFrame({"cell_id": ["c1", "c2"]}),
    )
    harmonized, report = preprocessing.harmonize_genes(data)
    assert harmonized.genes == ["A", "ENSG1"]
    assert report["duplicates_collapsed"] == 1


def test_pathway_enrichment_detects_signal():
    predicted = {gene: 0.0 for gene in pathways.PATHWAY_SETS["Apoptosis"]}
    for gene in pathways.PATHWAY_SETS["Apoptosis"][:15]:
        predicted[gene] = 2.0
    predicted.update({f"NXG{i}": 0.01 for i in range(200)})
    results = pathways.enrich(predicted, min_abs_lfc=0.5)
    top = results[0]
    assert top["pathway"] == "Apoptosis"
    assert top["direction"] == "induced"
    assert top["fdr"] < 0.05


def test_evaluation_reports_skill_over_baseline():
    rng = np.random.default_rng(2)
    observed = {f"G{i}": float(rng.normal(0, 1)) for i in range(100)}
    predicted = {g: v * 0.8 + float(rng.normal(0, 0.2)) for g, v in observed.items()}
    metrics = evaluation.evaluate_all(predicted, observed, seed=0)
    assert metrics["model"]["pearson"] > 0.8
    assert metrics["skill_vs_mean_shift"] > 0.5
    assert metrics["deg"]["precision"] is not None


def test_simulated_inference_is_deterministic():
    adapter = SimulatedCellGemma()
    genes = [f"G{i}" for i in range(100)]
    disease = {f"G{i}": 1.0 for i in range(100)}
    spec = PerturbationSpec(
        name="NX-TEST",
        target="HIF1A",
        metadata={"latent_alpha": 0.8, "target_pathway": "Hypoxia"},
    )
    first = adapter.predict(genes, disease, spec, seed=11)
    second = adapter.predict(genes, disease, spec, seed=11)
    third = adapter.predict(genes, disease, spec, seed=12)
    assert first.predicted_lfc == second.predicted_lfc
    assert first.predicted_lfc != third.predicted_lfc
    assert first.backend == "simulated"
    assert len(first.replicate_lfc) == 3
