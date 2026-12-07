# NATURA-X — NX-001 Research Studio

Biological intelligence for a healthier world. NATURA-X is **research infrastructure**, not a
diagnostic product and not an automated cure-finding machine.

This repository implements the complete NX-001 workflow from the implementation blueprint:

> Can perturbation-aware AI, combined with multi-omics and experimental evidence, identify
> interventions whose predicted cellular response consistently opposes a disease-associated
> molecular signature across independent biological contexts?

The first release answers a narrower, testable version: **one dataset, one cell context, one
perturbation, one prediction, one reproducible report** — with every stage separated and labelled.

---

## What is implemented

| Layer | Implementation |
| --- | --- |
| Web app | Next.js 15 + TypeScript + Tailwind: Overview, Data Explorer, Cell Analyzer, Perturbation Lab, Results, print-ready report |
| API | FastAPI + Pydantic + SQLAlchemy, token sessions, per-user isolation |
| Metadata | PostgreSQL 16 in deployment (Alembic migrations), SQLite for local tests; immutable provenance records |
| Jobs | Separate DB-backed worker: `SKIP LOCKED` claims, heartbeat, lease recovery, status/stage/progress |
| Inference | `SimulatedCellGemma` (clearly labelled) + `RemoteCellGemmaAdapter` calling a separate GPU service |
| Science | QC, gene harmonization, log1p(CPM), Welch DE + BH FDR, signed signature D, reversal scoring with bootstrap CI, pathway enrichment, evaluation with baselines |
| Reports | CSV, JSON and Markdown exports plus a printable result page; provenance hash in every report |
| Tests | 79 unit + integration tests covering science, auth, sessions/CSRF, rate limits, uploads, jobs, worker claims, migrations, tenant isolation, CPU/CUDA replicate seeding, and local/S3 storage (S3 via a local emulator only) |

### Scientific pipeline

1. **Import** expression data (CSV/TSV cells × genes, or H5AD with dense/CSR `X`) with optional
   cell metadata; validate schema, harmonize gene symbols, compute QC, store checksum.
2. **Signature** — differential expression between a case and control population using
   **vehicle/control cells only**; BH FDR; signed log2FC vector `D`.
3. **Predict** — run the inference backend to obtain a response vector `P` (ranked residual genes
   and reconstructed log fold changes), with seed, checkpoint and preprocessing recorded.
4. **Reversal** — `R = −cos(D, P)`, weighted score, bootstrap interval over signature genes.
5. **Interpret** — hypergeometric pathway enrichment, stress/toxicity heuristic, OOD flags.
6. **Evaluate** — Pearson/Spearman against the observed held-out response, DEG precision/recall,
   replicate agreement, mean-shift and random baselines.
7. **Report** — ranked genes, pathways, metrics, warnings, provenance hash, limitations.

A positive reversal score is a **hypothesis-generating signal**. It does not demonstrate restored
cell function, efficacy, safety or clinical benefit.

---

## Quick start

Requires Python 3.11+ and Node 20+.

```bash
# 1. Python environment
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Generate the synthetic NX-001 example (700 genes × 630 cells)
.venv/bin/python scripts/generate_example.py

# 3. Run the API (seeds the demo workspace on first start)
PYTHONPATH=services/api:. .venv/bin/uvicorn naturax_api.main:app --port 8000

# 4. Run the web app (proxies /api to the API)
cd apps/web
npm install
npm run dev
```

Open http://localhost:3000 and sign in with the seeded demo account:

```
demo@natura-x.org / naturax-demo
```

The demo workspace contains one synthetic dataset, one completed prediction (NX-1042) and all five
perturbations, so every screen has content immediately.

### Tests

```bash
.venv/bin/python -m pytest
```

The suite runs against an isolated temporary SQLite database; it never touches `var/naturax.db`.

---

## Real vs simulated inference — read this first

`SimulatedCellGemma` is a **documented latent-effect simulation**, not a trained model and not
CellGemma. It exists so the workflow, UI, evaluation and reporting can be built and tested without
a GPU. Every prediction produced by it carries `backend="simulated"` in the database, API response,
UI badge and report, plus explicit warnings.

`RemoteCellGemmaAdapter` is the real integration point for
[`google/cellgemma-e4b`](https://huggingface.co/google/cellgemma-e4b). It calls the separate GPU
inference service in `services/inference`, which loads the official checkpoint and a
**dataset-specific `ExpressionDecoder`** using the prompt format and decoding from the
[official inference notebook](https://colab.research.google.com/github/google-gemma/docs/blob/main/docs/notebooks/cellgemma-inference.ipynb).
The model is never loaded inside the API process. API submissions using `backend="cellgemma"`
return `409` unless `NATURAX_INFERENCE_SERVICE_URL` and `NATURAX_INFERENCE_SERVICE_TOKEN` are set
and the service reports ready — the system never silently substitutes simulated output.

The simulated adapter's generative model is:

```
P_j = -alpha_j * D_scaled + module_j + N(0, 0.20)
```

where `alpha_j` is a latent reversal coefficient in perturbation metadata and `module_j` is an effect
concentrated in the perturbation's annotated pathway. Replicate predictions use independent noise
seeds. Metrics from simulated runs illustrate the workflow only.

---

## Demo dataset (synthetic)

`scripts/generate_example.py` writes `datasets/examples/nx001_demo_expression.csv` (630 cells × 700
genes of raw counts) and `nx001_demo_metadata.csv`, plus the manifest
`datasets/manifests/nx001-demo.json`.

- 7 groups × 90 cells: parental/vehicle, resistant/vehicle, and resistant treated with each of five
  **fictional** compounds (NX-1042, NX-2087, NX-3311, NX-4520, NX-5199).
- Counts are drawn from `Poisson(base_mean × cell_size × exp(effect))` with a documented seed.
- License: CC0-1.0. It is generated data: **no patient, licensed or Tahoe/LINCS data is included**,
  and no biological conclusion may be drawn from it.

Uploading real data: check the licence and access terms first, keep restricted data out of Git, and
record the dataset revision. Importing Tahoe-100M or LINCS requires their assay-specific decoders;
a generic CSV must not be treated as decoder-compatible.

---

## Repository layout

```
apps/web/                 Next.js research studio
services/api/             FastAPI application
  naturax_api/            routes, models, ingest, jobs, reporting
science/                  preprocessing, signatures, inference, reversal, pathways, evaluation
datasets/examples/        synthetic demo data (small)
datasets/manifests/       dataset manifest with checksum and provenance
scripts/                  example generation and utilities
tests/unit/               scientific methods
tests/integration/        API, auth, jobs, reports
docs/architecture/        technical decisions
docs/scientific-protocols/ pre-specified analysis plan
infrastructure/docker/    container definitions
```

## API summary

All endpoints except `/api/health`, `/api/health/ready`, `/api/meta` and
`/api/auth/*` require an HttpOnly session cookie (browsers) or
`Authorization: Bearer <token>` (API clients). Cookie-authenticated mutations
must also send `X-CSRF-Token` matching the `naturax_csrf` cookie.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/register` · `/api/auth/login` | Create account / obtain token |
| GET | `/api/auth/me` | Current user |
| GET/POST | `/api/projects` | Research projects |
| GET | `/api/datasets` · `/api/datasets/{id}` | List / inspect datasets |
| POST | `/api/datasets/upload` | Multipart import + validation + QC |
| GET | `/api/datasets/{id}/profiles` | Top-variable gene means per population |
| GET/POST | `/api/signatures` | List / compute signed disease signatures |
| GET | `/api/signatures/{id}` | Signature with DE genes |
| POST | `/api/jobs` | Submit a prediction job (`run_inline=true` for tests) |
| GET | `/api/jobs` · `/api/jobs/{id}` | Queue and status |
| GET | `/api/predictions` · `/{id}` | Results with genes, pathways, metrics |
| GET | `/{id}/report.csv` `.json` `.md` | Reproducible exports |
| GET | `/api/system/status` | Inference availability, hardware, counts |

Interactive docs are served at `/docs` when the API is running.

## Provenance

Every prediction stores: dataset id, version, checksum and licence; cell line, population, control
definition; perturbation, target, dose, timepoint; preprocessing steps and parameters; model name,
backend, checkpoint, decoder and revision; inference seed and replicate count; software versions;
pathway-set version; warnings; and a SHA-256 `provenance_hash` over the record. Re-running the same
job with the same seed and dataset checksum reproduces the output exactly for the simulated backend.

## Deployment notes

The application is packaged as five separated services: Next.js web, FastAPI,
PostgreSQL, a job worker and a GPU CellGemma inference service.

- `docker compose build && docker compose up -d db api worker web` runs the CPU
  stack; `docker compose --profile gpu up -d inference` adds the GPU service on
  a CUDA host.
- Migrations are Alembic revisions under `migrations/`; the API applies them at
  startup (serialised by a database lock), the worker waits for the schema, and
  `python -m naturax_api.migrate` applies them explicitly.
- `GET /api/health/ready` reports database, storage, migration revision and
  worker heartbeats.
- Use PostgreSQL (`NATURAX_DATABASE_URL`) and object storage for any shared
  deployment. Production refuses the default demo password and seeds no demo
  account unless explicitly enabled.
- Full configuration, TLS, backups and scaling:
  [`docs/infrastructure/deployment.md`](docs/infrastructure/deployment.md).
- Docker was unavailable in the development sandbox, so the images have not been
  built here; the API/worker/web processes and PostgreSQL were run directly and
  verified (see the cloud test report).

## Validation, security and the alpha milestone

`nx-001-alpha` is a frozen snapshot of the working workflow. The milestone documents live in:

- `docs/validation/nx-001-validation-report.md` — baselines, leakage audit and measured signature
  stability, with the reproducibility harness in `scripts/validation_harness.py`.
- `docs/security/nx-001-security-report.md` — 20 executed security tests and the open findings.
- `docs/validation/nx-001-cellgemma-integration-plan.md` — the verified plan for real CellGemma
  inference (checkpoint/decoder revisions, prompt and SMILES requirements, GPU budget).

Development continues on the `nx-001-validation` branch; the tag is the resting point.

## Cloud infrastructure branch

`nx-001-cloud-infra` adds the portable deployment architecture without changing
the frozen alpha (`nx-001-alpha`). Documents:

- `docs/infrastructure/nx-001-cloud-infrastructure-assessment.md` — measured
  sandbox capabilities and the hosting verdict.
- `docs/infrastructure/deployment.md` — Compose deployment, migrations, health,
  backups, TLS and scaling.
- `docs/infrastructure/nx-001-cellgemma-service.md` — GPU service, assets,
  provenance and the remaining real-inference blockers.
- `docs/security/nx-001-security-remediation.md` — status of every prior finding.
- `docs/validation/nx-001-cloud-test-report.md` — executed commands and results.

Freebuff Cloud is a temporary development sandbox (no Docker, no GPU, no
persistent processes), so there is **no permanent production URL**; the preview
is a live demonstration only. The Compose package targets infrastructure the
owner controls.

## Known limitations

- The GPU path for CellGemma is scaffolded and guarded, but has not been validated on a GPU here:
  no checkpoint, decoder or CUDA device was available.
- No independent external cohort validation; the demo uses a single synthetic dataset.
- H5AD support covers dense and CSR/CSC `X` with standard `obs`/`var` indexes; other AnnData
  layouts are rejected explicitly.
- Pathway enrichment uses a bundled curated subset (`naturax-curated-v1`), not full Reactome/GSEA.
- PDF export is via browser print; only CSV/JSON/Markdown are generated server-side.
- The reversal score is directional only; it is not a mechanism, dose-response, or safety model.
- Docker images and Compose were written but not built here (no Docker daemon); no TLS proxy,
  backup drill or load test was executed in the sandbox.
- Authentication rate limiting is in-process; run sticky sessions or a shared counter store when
  scaling the API beyond one replica.
- Real CellGemma inference is unverified: no CUDA device, checkpoint, decoder or licensed data
  was available. The service refuses rather than simulating.

## Licence

Code: MIT. Demo data: CC0-1.0. Third-party datasets and model weights keep their own licences and
access terms.
