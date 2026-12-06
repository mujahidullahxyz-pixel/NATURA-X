# NX-001 cloud infrastructure test report

Date: 2026-12-06 · Branch `nx-001-cloud-infra` · Start commit
`788aaba5b977305d90f31dd60481e1a9c6b0f4e6` (tag `nx-001-alpha`) ·
Environment: Freebuff Cloud sandbox (see
[`docs/infrastructure/nx-001-cloud-infrastructure-assessment.md`](../infrastructure/nx-001-cloud-infrastructure-assessment.md)).

Everything in the "Executed" sections was run in this environment. The
"Not executed" sections state the exact reason. No result below is inferred from
reading code.

## Executed

### 1. Clean dependency installation and lockfile

```
python3 -m venv /tmp/lockenv
/tmp/lockenv/bin/pip install -r requirements.txt      → exit 0
/tmp/lockenv/bin/pip check                           → No broken requirements found.
/tmp/lockenv/bin/pip freeze                          → requirements.lock (46 packages)
/tmp/lockenv/bin/python -m pytest                    → 66 passed (before the last two tests)
```

`requirements.lock` pins every runtime and test dependency, including
`psycopg 3.3.9`, `alembic 1.20.1`, `boto3 1.44.19`, `SQLAlchemy 2.1.10`,
`FastAPI 0.165.2`, `pandas 3.1.2`, `numpy 2.5.5`, `scipy 1.18.1`.

### 2. Test suite — SQLite

```
.venv/bin/python -m pytest
69 passed, 2 warnings in 5.09s
```

Warnings: a Starlette `TestClient`/httpx deprecation and a SciPy precision
warning in the pre-existing science test. Neither is a failure.

### 3. Test suite — real PostgreSQL + Alembic

The suite was executed against an embedded PostgreSQL 16 started for the test
(`pgserver`), with `NATURAX_DATABASE_URL` pointing at it and a fresh storage
directory:

```
.venv/bin/python /tmp/run_pg_suite.py
PYTEST_EXIT 0                       # full suite, 69 tests
ALEMBIC_REVISION 93aee2c9fd2a
TABLES 15 alembic_version,dataset_versions,datasets,gene_results,model_versions,
       pathway_results,perturbations,prediction_jobs,predictions,projects,
       sessions,signatures,users,validations,worker_heartbeats
ROWS users=7 datasets=3
```

This proves the Alembic baseline creates the schema on PostgreSQL, the
application seeds and runs against it, and the worker tests (`SKIP LOCKED`
claims, lease recovery) behave on PostgreSQL rather than SQLite.

### 4. Database migrations

```
.venv/bin/python -m naturax_api.migrate
migrations applied; current revision = 93aee2c9fd2a
```

Migrations also run automatically at API startup and at worker startup (the
worker waits for the schema and retries). A worker started before the API's
migrations was observed failing, fixed, and re-verified.

### 5. Frontend production build

```
cd apps/web
npm ci --no-audit --no-fund      → exit 0
npx tsc --noEmit                 → exit 0
npm run build                    → exit 0
  ✓ Compiled successfully
  9 routes: / /_not-found /analyzer /data /icon.svg /lab /login /results/[id]
```

### 6. Split-stack end-to-end run (PostgreSQL, API, worker, Next.js)

`scripts/local_stack.py` starts the production-shaped stack locally using
embedded PostgreSQL (a verification harness, not part of the runtime). All
checks passed:

| Check | Result |
| --- | --- |
| `api_health` | 200 `{"status":"ok"}` |
| `readiness` | 200, database `postgresql`, storage writable, migrations at head |
| `cookie_login` | 200, HttpOnly session + CSRF cookies |
| `csrf_enforced` | mutation without CSRF header → 403 |
| `seeded_dataset` | synthetic demo present |
| `perturbations` | 5 |
| `seeded_prediction` | present |
| `report_download` | CSV 34 982 bytes |
| `upload` / `upload_persisted` | 201, 12 cells × 20 genes |
| `job_submitted_to_queue` | 201 (no `run_inline`) |
| `worker_executed_job` | `completed`, executed by the separate worker process |
| `new_prediction_report` | 200 |

### 7. Restart and recovery

Within one live stack:

```
restart worker (PID 8626 → 8929) → check: 13/13 pass, job completed
restart api    (PID 8640 → 8943) → check: 13/13 pass, job completed
```

Persistence evidence across both restarts: datasets 5 → 6 (each check uploads
one) and predictions 2 → 3, with the same seeded dataset, signature and
perturbations. Sessions issued before the API restart remained valid because
they live in PostgreSQL, not process memory.

After the restarts:
`GET /api/health/ready` → `workers.ok=true, count=1, state=idle`,
`migrations.revision=93aee2c9fd2a`.

### 8. Real CellGemma client and service (no GPU)

- `tests/unit/test_cellgemma_prompts.py`: prompt instruction, section order,
  drug prompt, chat turn tokens, parser — ported from the official notebook.
- `tests/unit/test_cellgemma_adapter.py`: SMILES/dose/decoder payload, auth
  header, gene-overlap gate, 503 blocker propagation, unreachable service.
- `tests/integration/test_inference_service.py`: `/health` reports `ready:false`
  with the real blockers; `/v1/predict` returns 401 without a token and 503
  with blockers — never a fabricated prediction.

Observed blocker on this host: `PyTorch is not installed` / `No CUDA device is
visible`. There is no GPU and no checkpoint here.

## Not executed, and why

| Item | Status | Reason |
| --- | --- | --- |
| `docker build` / `docker compose up` | **not run** | `docker: command not found`; no `/var/run/docker.sock`; no root. Dockerfiles and Compose are provided but unverified by a build. |
| Real CellGemma inference | **not run** | No CUDA device, no PyTorch GPU build, no checkpoint/decoder/helper assets (~18 GB VRAM). |
| Real-data analysis | **blocked** | No licensed Tahoe-100M subset ingested and no decoder assets; unchanged from the alpha report. |
| Cross-user isolation on PostgreSQL | covered by suite | The isolation tests ran in the PostgreSQL suite above. |
| TLS / reverse proxy | **not run** | No proxy or certificate in the sandbox. Configuration documented. |
| Backup/restore drill | **not run** | Would need a second PostgreSQL target; commands documented in the deployment guide. |
| Concurrency/load test | **not run** | 2 vCPU sandbox is not representative; queue claims are covered functionally by tests. |
| Browser click-through | **not run** | The stack is shown in the preview panel; no interactive browser session was used for this report. |
| `pip-audit` / `npm audit` | **not run** | Not installed; recommended for CI. |

## Behaviour changes introduced by this branch

- Browsers authenticate with an HttpOnly cookie; mutations require a CSRF
  header. Existing bearer-token API clients continue to work.
- Login/registration are rate limited (429 + `Retry-After`).
- CORS is an explicit allowlist.
- Production refuses the default demo password; demo seeding is opt-in.
- Datasets can be stored on an S3-compatible backend; metadata moved to
  PostgreSQL via Alembic.
- Jobs are claimed from the database by a separate worker with a heartbeat and
  lease recovery; the embedded worker remains for development.
- Two existing security tests were adjusted for the cookie session: a shared
  `TestClient` cookie jar made "unauthenticated" requests authenticated, and
  the logout test now uses a throwaway account instead of the shared demo user.

## Reproduce

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/generate_example.py
.venv/bin/python -m pytest
cd apps/web && npm ci && npm run build && cd ../..
python scripts/local_stack.py --start
python scripts/local_stack.py --check
python scripts/local_stack.py --restart worker && python scripts/local_stack.py --check
python scripts/local_stack.py --restart api && python scripts/local_stack.py --check
python scripts/local_stack.py --stop
```
