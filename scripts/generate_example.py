"""Generate the NX-001 synthetic example dataset.

The dataset is explicitly synthetic: raw counts for 700 genes across 196 cells
from a documented latent model. It exists so the complete workflow can be run
and tested end to end without a GPU or restricted data. It is not derived from
Tahoe-100M, LINCS or any patient data and must never be presented as such.

Run from the repository root:
    python scripts/generate_example.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from science.pathway_sets import PATHWAY_SETS  # noqa: E402
from science.reproducibility import file_sha256, stable_hash  # noqa: E402

OUT_DIR = ROOT / "datasets" / "examples"
MANIFEST_DIR = ROOT / "datasets" / "manifests"
SEED = 20261206
N_FILLER_GENES = 700

# Genes whose disease-state shift is structured by pathway. Sign is the
# direction of the disease-associated shift in the resistant population.
PATHWAY_DIRECTION = {
    "Hypoxia": 1,
    "EMT": 1,
    "Cell cycle": 1,
    "Apoptosis": -1,
    "p53 pathway": -1,
    "PI3K-AKT-mTOR": 1,
    "Immune evasion": 1,
    "Metabolism": 1,
    "Oxidative stress (NRF2)": -1,
    "Cellular stress / UPR": 0.5,
    "DNA repair": 1,
    "Inflammation / NF-kB": 0.5,
}

PERTURBATIONS = [
    {
        "name": "NX-1042",
        "target": "HIF1A",
        "target_pathway": "Hypoxia",
        "module_direction": -1.0,
        "dose": 1.0,
        "dose_unit": "uM",
        "timepoint_h": 24,
        "latent_alpha": 0.95,
    },
    {
        "name": "NX-2087",
        "target": "AKT1",
        "target_pathway": "PI3K-AKT-mTOR",
        "module_direction": -1.0,
        "dose": 0.5,
        "dose_unit": "uM",
        "timepoint_h": 24,
        "latent_alpha": 0.75,
    },
    {
        "name": "NX-3311",
        "target": "CDK4",
        "target_pathway": "Cell cycle",
        "module_direction": -1.0,
        "dose": 2.0,
        "dose_unit": "uM",
        "timepoint_h": 24,
        "latent_alpha": 0.35,
    },
    {
        "name": "NX-4520",
        "target": "TNF",
        "target_pathway": "Inflammation / NF-kB",
        "module_direction": 1.0,
        "dose": 0.1,
        "dose_unit": "uM",
        "timepoint_h": 24,
        "latent_alpha": -0.25,
    },
    {
        "name": "NX-5199",
        "target": "KEAP1",
        "target_pathway": "Oxidative stress (NRF2)",
        "module_direction": 1.0,
        "dose": 1.0,
        "dose_unit": "uM",
        "timepoint_h": 24,
        "latent_alpha": 0.55,
    },
]

CELLS_PER_GROUP = 90


def gene_universe() -> list[str]:
    pathway_genes = []
    for genes in PATHWAY_SETS.values():
        for gene in genes:
            if gene not in pathway_genes:
                pathway_genes.append(gene)
    filler = [f"NXG{i:04d}" for i in range(1, N_FILLER_GENES - len(pathway_genes) + 1)]
    genes = pathway_genes + filler
    assert len(genes) == len(set(genes))
    return genes[:N_FILLER_GENES]


def build_effects(genes: list[str], rng: np.random.Generator) -> np.ndarray:
    effects = np.zeros(len(genes))
    index = {gene: i for i, gene in enumerate(genes)}
    for pathway, direction in PATHWAY_DIRECTION.items():
        members = [g for g in PATHWAY_SETS[pathway] if g in index]
        if not members:
            continue
        for gene in members:
            magnitude = abs(rng.normal(0.85, 0.25))
            effects[index[gene]] = direction * magnitude
    # A subset of filler genes also shifts, so the signature is not purely
    # pathway-annotated.
    filler_idx = [i for i, g in enumerate(genes) if g.startswith("NXG")]
    chosen = rng.choice(filler_idx, size=int(len(filler_idx) * 0.08), replace=False)
    effects[chosen] = rng.normal(0, 0.7, size=len(chosen))
    return effects


def main() -> None:
    rng = np.random.default_rng(SEED)
    genes = gene_universe()
    n_genes = len(genes)

    base_mean = rng.lognormal(mean=1.5, sigma=0.75, size=n_genes)
    base_mean = np.clip(base_mean, 0.2, 90.0)
    zero_prob = np.clip(rng.beta(1.2, 6.0, size=n_genes), 0.0, 0.7)

    disease_effect = build_effects(genes, rng)

    rows = []
    groups = [("parental", "vehicle", None)] + [("resistant", "vehicle", None)] + [
        ("resistant", p["name"], p) for p in PERTURBATIONS
    ]

    gene_index = {gene: i for i, gene in enumerate(genes)}
    for population, perturbation_name, spec in groups:
        for replicate in range(1, 4):
            for cell in range(CELLS_PER_GROUP // 3):
                cell_size = rng.lognormal(mean=0.0, sigma=0.35)
                effect = np.zeros(n_genes)
                if population == "resistant":
                    effect += disease_effect * 0.70
                if spec is not None:
                    alpha = spec["latent_alpha"]
                    response = -alpha * disease_effect * 0.62
                    module = np.zeros(n_genes)
                    members = [
                        gene_index[g]
                        for g in PATHWAY_SETS[spec["target_pathway"]]
                        if g in gene_index
                    ]
                    if members:
                        module[members] = spec["module_direction"] * rng.normal(
                            0.6, 0.15, size=len(members)
                        )
                    noise = rng.normal(0, 0.3, size=n_genes)
                    effect += (response + module + noise) * 0.60
                means = base_mean * cell_size * np.exp(effect)
                dropout = rng.random(n_genes) < zero_prob
                counts = rng.poisson(np.clip(means, 0, None)).astype(np.int32)
                counts[dropout] = 0
                rows.append(
                    {
                        "cell_id": f"{population}_{perturbation_name}_r{replicate}_c{cell:02d}",
                        "counts": counts,
                        "population": population,
                        "perturbation": perturbation_name,
                        "replicate": replicate,
                        "cell_line": "MCF7",
                        "dose_uM": 0.0 if spec is None else spec["dose"],
                        "timepoint_h": 24,
                    }
                )

    expression = pd.DataFrame(
        [row["counts"] for row in rows], columns=genes
    )
    expression.insert(0, "cell_id", [row["cell_id"] for row in rows])
    metadata = pd.DataFrame(
        [
            {
                "cell_id": row["cell_id"],
                "population": row["population"],
                "perturbation": row["perturbation"],
                "replicate": row["replicate"],
                "cell_line": row["cell_line"],
                "dose_uM": row["dose_uM"],
                "timepoint_h": row["timepoint_h"],
            }
            for row in rows
        ]
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    expression_path = OUT_DIR / "nx001_demo_expression.csv"
    metadata_path = OUT_DIR / "nx001_demo_metadata.csv"
    expression.to_csv(expression_path, index=False)
    metadata.to_csv(metadata_path, index=False)

    manifest = {
        "dataset": "NX-001 synthetic example",
        "version": "1.0.0",
        "source": "synthetic-demo",
        "assay": "synthetic single-cell RNA-seq counts",
        "species": "Homo sapiens (gene symbols only; synthetic counts)",
        "cell_line": "MCF7 (labelled context; counts are synthetic)",
        "license": "CC0-1.0 (generated, no patient or licensed data)",
        "description": (
            "Fully synthetic counts generated from a documented latent model. "
            "Used to exercise the NX-001 workflow end to end. Not biological evidence."
        ),
        "files": {
            "expression": "datasets/examples/nx001_demo_expression.csv",
            "metadata": "datasets/examples/nx001_demo_metadata.csv",
        },
        "checksums": {
            "expression_sha256": file_sha256(expression_path),
            "metadata_sha256": file_sha256(metadata_path),
        },
        "generation": {
            "script": "scripts/generate_example.py",
            "seed": SEED,
            "cells": len(rows),
            "genes": n_genes,
            "cells_per_group": CELLS_PER_GROUP,
            "groups": ["parental / vehicle", "resistant / vehicle"]
            + [f"resistant / {p['name']}" for p in PERTURBATIONS],
            "latent_model": "counts ~ Poisson(base_mean * cell_size * exp(effect))",
            "effect_scale": 0.70,
            "disease_effect_hash": stable_hash(disease_effect.tolist())[:16],
        },
        "populations": {
            "parental": "control population",
            "resistant": "disease-associated resistant state",
        },
        "perturbations": [
            {
                "name": p["name"],
                "target": p["target"],
                "dose": p["dose"],
                "dose_unit": p["dose_unit"],
                "timepoint_h": p["timepoint_h"],
                "population": "resistant",
                "target_pathway": p["target_pathway"],
                "module_direction": p["module_direction"],
                "latent_alpha": p["latent_alpha"],
            }
            for p in PERTURBATIONS
        ],
        "validation_split": (
            "All perturbations are held out from the disease signature, which is "
            "computed only from parental vs resistant vehicle cells."
        ),
        "warnings": [
            "Synthetic data: no biological or clinical conclusions may be drawn.",
            "Named compounds are fictional identifiers, not real drugs.",
        ],
    }
    manifest_path = MANIFEST_DIR / "nx001-demo.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    print(f"Wrote {expression_path} ({expression.shape[0]} cells x {n_genes} genes)")
    print(f"Wrote {metadata_path}")
    print(f"Wrote {manifest_path}")
    print(f"expression_sha256={manifest['checksums']['expression_sha256']}")


if __name__ == "__main__":
    main()
