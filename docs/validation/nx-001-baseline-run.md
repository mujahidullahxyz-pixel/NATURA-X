# NX-001 baseline run (auto-generated)

Generated 2026-12-06T13:49:44+00:00 by `scripts/validation_harness.py`.

Dataset: NX-001 synthetic example (630 cells x 700 genes, checksum match: True).

| Compound | latent alpha | R | 95% CI | Pearson | mean-shift | random | skill | replicate r |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NX-1042 | +0.95 | +0.981 | [+0.975, +0.987] | +0.430 | +0.000 | +0.043 | +0.430 | +0.781 |
| NX-2087 | +0.75 | +0.976 | [+0.965, +0.985] | +0.359 | +0.000 | -0.008 | +0.359 | +0.723 |
| NX-3311 | +0.35 | +0.777 | [+0.697, +0.846] | +0.196 | -0.000 | +0.016 | +0.196 | +0.264 |
| NX-4520 | -0.25 | -0.381 | [-0.545, -0.201] | +0.094 | +0.000 | -0.006 | +0.094 | +0.186 |
| NX-5199 | +0.55 | +0.952 | [+0.931, +0.967] | +0.356 | +0.000 | -0.018 | +0.356 | +0.643 |

Correlation between R and the generative latent alpha: +0.924 (near 1.0 is expected and shows the demo cannot validate predictive skill).

| Compound | half-split R median | min | max | sd | permuted-signature p |
| --- | --- | --- | --- | --- | --- |
| NX-1042 | +0.886 | +0.788 | +0.962 | 0.047 | 0.002 |
| NX-2087 | +0.887 | +0.812 | +0.976 | 0.044 | 0.002 |
| NX-3311 | +0.726 | +0.531 | +0.873 | 0.086 | 0.002 |
| NX-4520 | -0.334 | -0.592 | -0.011 | 0.152 | 0.002 |
| NX-5199 | +0.868 | +0.767 | +0.958 | 0.044 | 0.002 |
