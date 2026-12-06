# NX-001 validation report (alpha)

Date: 2026-12-06 · Code: `nx-001-alpha` · Dataset: NX-001 synthetic example
(`datasets/manifests/nx001-demo.json`, SHA-256 matches manifest) · Seed 20261206 ·
Harness: `scripts/validation_harness.py` → `docs/validation/nx-001-baseline-run.json`

This report separates three things that are easy to conflate: what the pipeline
*computes*, what the demo run *shows*, and what would count as *validation*. Only the
first two are available at alpha; the third is blocked and itemised at the end.

---

## 1. Headline result

The workflow runs end-to-end and is reproducible byte-for-byte for the simulated
backend, but the demo reversal scores are **not evidence of predictive skill**. The
simulator generates its prediction from the same disease vector it is scored against,
so the near-perfect reversal scores are a property of the generator, not of a model.

| Compound | latent alpha (generator) | R | 95% CI | Pearson pred vs obs | mean-shift | random | skill | replicate r |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NX-1042 | +0.95 | +0.981 | [+0.975, +0.987] | +0.430 | +0.000 | +0.043 | +0.430 | +0.781 |
| NX-2087 | +0.75 | +0.976 | [+0.965, +0.985] | +0.359 | +0.000 | −0.008 | +0.359 | +0.723 |
| NX-3311 | +0.35 | +0.777 | [+0.697, +0.846] | +0.196 | −0.000 | +0.016 | +0.196 | +0.264 |
| NX-4520 | −0.25 | −0.381 | [−0.545, −0.201] | +0.094 | +0.000 | −0.006 | +0.094 | +0.186 |
| NX-5199 | +0.55 | +0.952 | [+0.931, +0.967] | +0.356 | −0.000 | −0.018 | +0.356 | +0.643 |

Correlation between R and the generative latent alpha: **r = +0.924**.

Read the two right-hand columns together. R ≈ 0.98 while the prediction–observation
Pearson correlation is only 0.43. A model that actually predicted held-out responses
would move both numbers together. This is the expected signature of a vector that is a
noisy copy of the target direction: cosine-style scores saturate long before
gene-level agreement does. It is exactly why the analysis plan co-reports Pearson,
DEG overlap and pathway consistency instead of ranking on R alone, and why R is
labelled hypothesis-generating in the UI.

## 2. Comparison against baselines

Baselines are computed from the same held-out observed vector, by
`science.evaluation.evaluate_all`:

- **Mean-shift baseline** — predict the mean observed log2FC for every gene. Pearson
  0.000 by construction (constant vector); it is included so that no skill is claimed
  over a constant.
- **Random baseline** — Gaussian draws at the observed scale, seeded. Pearson between
  −0.018 and +0.043 across the five compounds, i.e. noise around zero.
- **Skill over mean-shift** — model Pearson minus mean-shift Pearson. Ranges
  +0.094 (NX-4520) to +0.430 (NX-1042). All positive but small in absolute terms.
- **Replicate agreement** — mean pairwise Pearson across three independent simulated
  draws, 0.186–0.781. Replicate agreement tracks the signal-to-noise ratio of the
  generator and is the honest precision ceiling for the current demo.

Conclusion: against the baselines the pipeline shows the expected ordering
(stronger latent effect → higher agreement), which validates the *implementation*.
It cannot distinguish a good model from a good simulator.

## 3. Leakage audit

Checks executed by the harness on every run; the first two abort the run if violated.

| Probe | Result |
| --- | --- |
| Signature built from untreated (vehicle) cells only | pass — case = resistant/vehicle (90 cells), control = parental/vehicle (90 cells) |
| Signature cells that are actually treated | 0 |
| Signature cell set ∩ evaluated treated cell set | empty (disjoint) |
| Evaluation split | held-out treated cells vs population-matched vehicle cells |
| Cell-level random split used for any reported metric | no |
| Gene universe | 700 genes shared by signature and predictions; no post-hoc gene selection |
| Thresholds fixed before scoring | padj ≤ 0.1, |log2FC| ≥ 0.5, cosine on signed vector |
| Signature hash recorded | yes, `vector_hash` in the run JSON |

Two honest caveats that the audit cannot fix:

1. **Generator coupling (high).** The simulated backend takes the disease vector as
   input (`P = −alpha·D/|D| + module + noise`). Any scoring function based on the angle
   between D and P therefore measures how faithfully the simulator was implemented.
   The UI warning `simulated_backend` and `SUPPORTED` labelling are the only things
   preventing a reader from mistaking it for skill.
2. **Signature composition, not cell noise (medium).** R is stable to bootstrap
   resampling of genes (the reported CI), but less stable to recomputing the signature
   on half the vehicle cells:

| Compound | half-split R median | min | max | sd | permuted-signature p |
| --- | --- | --- | --- | --- | --- |
| NX-1042 | +0.886 | +0.788 | +0.962 | 0.047 | 0.002 |
| NX-2087 | +0.887 | +0.812 | +0.976 | 0.044 | 0.002 |
| NX-3311 | +0.726 | +0.531 | +0.873 | 0.086 | 0.002 |
| NX-4520 | −0.334 | −0.592 | −0.011 | 0.152 | 0.002 |
| NX-5199 | +0.868 | +0.767 | +0.958 | 0.044 | 0.002 |

Twenty half-splits of the 90 case and 90 control vehicle cells each. NX-1042's point
estimate falls from +0.981 to a median of +0.886, and NX-4520's interval straddles
zero (−0.011 to −0.592). The 95% bootstrap CI in the product resamples *genes* and
understates this; that is now a documented limitation rather than a surprise.

The permutation null (500 shuffles of the signature across genes, preserving
magnitudes) gives a floor p = 0.002 for every compound, which confirms direction is
specific to the signature rather than an artefact of the gene set — again, within the
coupled simulator.

## 4. Reproducibility

- Every run records dataset checksums, preprocessing parameters, thresholds, seed,
  model/backend name and a provenance hash (`science/reproducibility.py`).
- Re-running a simulated job with the same seed and dataset checksum reproduces the
  output exactly; this is covered by `tests/integration/test_api.py`.
- The harness is deterministic: `PYTHONPATH=. .venv/bin/python scripts/validation_harness.py`
  regenerates the JSON and the tables above from the checked-in dataset.
- Not yet pinned: numerical library versions are recorded at runtime, not locked. A
  `pip freeze` lock is required before any external reproduction claim.

## 5. Blocked: independently reproducible real-data analysis

This milestone item cannot be completed in the current environment, and no substitute
result is reported in its place.

Blockers, in order:

1. **No GPU or checkpoint.** `google/cellgemma-e4b` needs ~18 GB VRAM in bfloat16
   (24 GB GPU recommended; 4-bit is demo-only and unbenchmarked). The adapter
   deliberately raises instead of falling back to the simulator.
2. **No decoder assets or control distribution.** The `tahoe` ExpressionDecoder,
   `controls_sample.json` and `mean_delta_global.json` are not vendored here.
3. **No licensed real dataset ingested.** Tahoe-100M requires download, licence and
   metadata review before it can enter `datasets/`; the import path
   (`science/preprocessing.read_h5ad` + `services/api/naturax_api/ingest.py`) exists
   but has only been exercised on synthetic data and small fixtures.

What would count as the deliverable, once unblocked:

- One command that ingests a public Tahoe-100M subset, records its checksum and
  licence, and writes a signature from vehicle cells only.
- Predictions for perturbations held out from the signature, with replicate
  agreement reported.
- Pearson/Spearman, DEG precision/recall/Jaccard, pathway Jaccard and stress burden
  against mean-shift and random baselines, with CIs.
- An overlap audit of study IDs, cell lines and compounds against CellGemma's public
  training/evaluation description before the word "independent" is used.

Prerequisites and the wiring plan are in
[nx-001-cellgemma-integration-plan.md](nx-001-cellgemma-integration-plan.md).

## 6. Status summary

| Milestone item | Status |
| --- | --- |
| Independently reproducible real-data analysis | blocked (no GPU, checkpoint, decoder, or licensed data) |
| Comparison against statistical baselines | done for the demo; synthetic only |
| Leakage-resistant validation report | done — probes pass, generator coupling documented |
| Security test report | done — see `docs/security/nx-001-security-report.md` |
| Verified CellGemma integration plan | done — see `nx-001-cellgemma-integration-plan.md` |
