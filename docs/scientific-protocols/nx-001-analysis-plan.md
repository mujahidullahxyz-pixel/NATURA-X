# NX-001 pre-specified analysis plan (v1.0)

Status: Alpha. This plan is written before running confirmatory analyses and is versioned with the
code. Any deviation must be recorded with its reason.

## Study question

Can a perturbation-response model identify interventions whose predicted transcriptional response
opposes a disease-associated signature, and does that opposition agree with observed responses in
held-out perturbations?

A positive reversal score is not evidence of efficacy, safety, or restored healthy cell function.

## Data

- Primary demo: fully synthetic dataset (`datasets/manifests/nx001-demo.json`), 630 cells, 700 genes.
- Real-data plan: a documented Tahoe-100M subset with the matching dataset-specific
  `ExpressionDecoder`, imported after licence and metadata review.
- Splits:
  - Disease signature: **vehicle/control cells only**, case population vs control population.
  - Prediction evaluation: perturbations held out from the signature; observed response computed
    from treated cells vs population-matched vehicle cells in the same dataset.
  - No random cell-level split is used for validation claims.
- Overlap audit: record study IDs, cell lines, compounds and conditions against published
  CellGemma training/evaluation information before calling anything independent validation.

## Endpoints

Primary: directional reversal score `R_j = −cos(D, P_j)` with a 95% bootstrap interval over
signature genes (500 resamples, fixed seed).

Co-primary (must be reported together):

- Pearson and Spearman correlation between predicted and observed log2FC.
- DEG precision/recall/Jaccard at |log2FC| ≥ 0.5.
- Pathway consistency (Jaccard of top enriched pathways).
- Replicate agreement across model replicates.
- Stress-marker burden (toxicity warning heuristic).
- Mean-shift and random baselines; skill over the stronger baseline.

## Inclusion criteria

- Dataset passes QC: ≥ 10 cells, ≥ 200 genes, numeric matrix, unique gene symbols after
  harmonization, identifiable control cells.
- Signature has ≥ 10 genes overlapping the prediction and ≥ 25 genes overall.
- Perturbation has dose and timepoint; missing values are flagged, not imputed silently.

## Decision rules

- A candidate is **prioritised for follow-up** only if R > 0.1 with the 95% interval excluding 0,
  pathway evidence is directionally consistent, replicate agreement ≥ 0.5, and no stress-burden
  warning. Otherwise it is reported as inconclusive or negative.
- Rankings remain multi-dimensional. No scalar "cure score" is produced.

## Multiple testing

BH FDR at 0.1 for differential expression; BH at 0.25 for demo-scale pathway enrichment. Thresholds
are stored with every signature and prediction.

## Reporting

Every run exports: dataset checksum and licence, cell context, control definition, preprocessing
parameters, model/checkpoint/decoder revision, seed, genes, pathways, metrics, baselines, warnings
and provenance hash. Negative results are reported, not hidden.

## Stopping and expansion

Expansion to tuberculosis and other diseases begins only after this workflow passes technical
reproduction, decoder compatibility checks and external review of the analysis plan.
