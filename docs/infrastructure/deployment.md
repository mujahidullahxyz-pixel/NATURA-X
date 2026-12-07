# Deploying NATURA-X NX-001

This is the deployment reference for the `nx-001-cloud-infra` branch. The
services are separate processes with separate failure domains:

```
browser ── TLS/reverse proxy ── web (Next.js 15, port 3000)
                                  │  /api/* rewrite
                                  ▼
                               api (FastAPI, port 8000)
                                  │            │
                    PostgreSQL 16            S3-compatible storage
                                  ▲            (or local volume)
                                  │
                               worker (python -m naturax_api.worker)
                                  │  HTTP + bearer token
                                  ▼
                          inference (CellGemma, GPU, port 8100)
```

Why a separate worker: signature computation, decoding and report generation
take seconds to minutes and must not run inside a web request or a Next.js
handler. Why a separate inference service: the checkpoint needs ≈18 GB VRAM and
minutes to load; it must never share a pod with the API.

Queue: jobs are rows in `prediction_jobs` and are claimed with
`SELECT … FOR UPDATE SKIP LOCKED`. This is equivalent to a Redis-backed queue
for this workload and removes one stateful service; no Redis is required.
Each worker writes a heartbeat row, which `/api/health/ready` reports.

## Prerequisites

- Docker Engine 24+ with Compose v2, 4 vCPU and 8 GB RAM for db + api + worker
  + web.
- For real CellGemma: a CUDA 12.4 host with one GPU of ≥24 GB VRAM
  (bf16 is ≈18 GB; `NATURAX_CELLGEMMA_MIN_VRAM_GB` defaults to 18 and the model
  card recommends 24 GB), NVIDIA container runtime, and the model assets
  described in [`nx-001-cellgemma-service.md`](nx-001-cellgemma-service.md).
- A TLS-terminating reverse proxy in front of `web` for any public deployment.
- PostgreSQL backups (see below).

## 1. Configure

```bash
cp .env.example .env
# required at minimum:
#   POSTGRES_PASSWORD=$(openssl rand -hex 32)
#   NATURAX_SEED_DEMO=0            (no demo account in production)
#   NATURAX_ALLOWED_ORIGINS=https://your.domain
#   NATURAX_COOKIE_SECURE=true     (HTTPS only)
#   NATURAX_INFERENCE_SERVICE_TOKEN=$(openssl rand -hex 32)   (if using GPU)
```

`NATURAX_ENV=production` refuses to start with the default demo password. The
demo account is only created when `NATURAX_SEED_DEMO=1` and the database is
empty; never enable it on a shared host.

Storage: leave `NATURAX_STORAGE_BACKEND=local` for a single host (the
`naturax-data` volume). Set `s3` plus `NATURAX_S3_*` for object storage; any
S3-compatible provider is intended to work (AWS S3, Cloudflare R2, MinIO,
Wasabi).

The S3 backend is executed in tests against a local moto S3 emulator
(`tests/integration/test_s3_storage.py`: upload, download, delete, prefixing and
the readiness probe). That proves the code paths and boto3 wiring run, but it
has **not** been exercised against a real AWS S3, Cloudflare R2 or MinIO bucket
in this repository. Before relying on it in production, point it at a
disposable bucket and confirm `GET /api/health/ready` reports
`"storage": {"backend": "s3", ..., "writable": true}`, then upload and download
one dataset.

## 2. Build and start

```bash
docker compose build
docker compose up -d db
docker compose up -d api worker web
docker compose ps
```

The API container runs `python -m naturax_api.migrate` before `uvicorn`; the
worker does not migrate. The worker waits for a real Alembic revision: it polls
`alembic_version` for up to `NATURAX_SCHEMA_WAIT_SECONDS` (default 300) and only
then starts polling for jobs. If no revision appears in that window it exits with
status 1 and the container restarts, so a worker that starts before the API
simply idles until the migration lands.

The schema is created **only** by Alembic. The API no longer falls back to
`Base.metadata.create_all`: `NATURAX_AUTO_MIGRATE` (default on) makes the API
apply pending revisions at startup; with it disabled, the database must already
be at head or queries fail against missing tables. Every Alembic run is
serialised with a database lock (PostgreSQL advisory lock, SQLite file lock), so
several API replicas or an operator command cannot race the baseline revision.
Migrations are Alembic revisions under `migrations/versions/`.

GPU host only, after mounting the model:

```bash
docker compose --profile gpu up -d inference
```

## 3. Verify

```bash
curl -fsS http://localhost:8000/api/health            # liveness
curl -fsS http://localhost:8000/api/health/ready | jq # db, storage, worker, migration
curl -fsS http://localhost:8100/health | jq           # GPU service blockers/ready
docker compose logs --tail=50 api worker
```

Expected readiness shape:

```json
{
  "status": "ok",
  "checks": {
    "database": {"ok": true, "backend": "postgresql"},
    "storage": {"ok": true, "backend": "local", "writable": true},
    "workers": {"ok": true, "count": 1, "active": [{"id": "worker-1", "state": "idle"}]},
    "migrations": {"revision": "93aee2c9fd2a"}
  }
}
```

A missing worker heartbeat makes `workers.ok` false; the endpoint stays 200 for
database/storage failures and returns 503 with details.

## 4. Reverse proxy and TLS

Terminate TLS at Caddy/nginx and proxy to `web:3000`. Because the browser talks
to the Next.js origin and `/api/*` is rewritten server-side, the session cookie
is same-origin and the API port need not be public. Example Caddy:

```
research.example.org {
    reverse_proxy 127.0.0.1:3000
    encode zstd gzip
}
```

Keep `NATURAX_TRUST_PROXY_HEADERS=1` only when a trusted proxy sets
`X-Forwarded-For` (used for rate-limit keys). Set `NATURAX_COOKIE_SECURE=true`
behind HTTPS. Do not expose PostgreSQL or the inference port publicly.

## 5. Migrations and rollback

```bash
docker compose exec api python -m naturax_api.migrate     # apply
docker compose exec api alembic current                  # inspect
docker compose exec api alembic downgrade -1             # last-resort rollback
```

Migration failure is fatal at startup by design; fix forward rather than
running the new API against an old schema. Applying these commands is mandatory
when `NATURAX_AUTO_MIGRATE` is disabled, because nothing creates missing tables
implicitly anymore.

## 6. Backups

```bash
# database
docker compose exec -T db pg_dump -U naturax -Fc naturax > naturax-$(date +%F).dump
# restore into an empty database
docker compose exec -T db pg_restore -U naturax -d naturax --clean < naturax-2026-12-06.dump
# local dataset objects
docker run --rm -v naturax_naturax-data:/data -v "$PWD":/backup alpine \
  tar czf /backup/naturax-data-$(date +%F).tgz -C /data .
```

For S3 storage, enable bucket versioning and lifecycle rules instead of the
volume snapshot. Back up the database and the object store together: dataset
rows point at storage keys.

## 7. Scaling

- API: `docker compose up -d --scale api=2` behind the proxy. Rate limiting is
  in-process, so either pin sessions per replica (sticky cookies) or move the
  limiter to a shared store when scaling auth.
- Worker: scale independently (`--scale worker=2`); `SKIP LOCKED` prevents
  double processing. Each replica gets its own `NATURAX_WORKER_ID`.
- Database: `NATURAX_DATABASE_POOL_SIZE` per process; total connections ≈
  replicas × pool size.
- Inference: concurrency must stay 1 per GPU. Run one inference service per GPU
  and put a queue/load balancer in front if needed.

## 8. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| API exits: `Refusing to start` | production + default demo password | set `NATURAX_SEED_DEMO=0` or a strong `NATURAX_DEMO_PASSWORD` |
| readiness `workers.ok=false` | worker not running or clock skew | `docker compose logs worker`; heartbeat is 30 s |
| readiness 503 | database unreachable or storage not writable | check `db` health, volume permissions (`/data` owned by uid 10001) |
| `cellgemma` job 409 | inference service URL/token not set | configure both, start `inference` |
| `cellgemma` job failed | service blockers (no CUDA, missing assets, missing SMILES) | read `GET :8100/health`; the job error names the blocker |
| login 429 | rate limit (10 failures/15 min per IP+email) | wait, or clear via restart (in-memory limiter) |
| uploads 413/422 | 256 MiB limit, cell cap, or schema rejection | check `NATURAX_MAX_UPLOAD_BYTES`, `NATURAX_MAX_UPLOAD_CELLS` |

## What has and has not been executed

Executed in this repository's sandbox (see the test report): PostgreSQL
migrations, the full test suite on SQLite and PostgreSQL, API + separate worker
+ built Next.js server with uploads, downloads, cookie auth, CSRF, queued job
execution and worker/API restart persistence.

Not executed here: `docker build`, `docker compose up` (no Docker daemon in the
sandbox) and real CellGemma inference (no GPU). Those steps follow the
configuration above and must be run on the target host before claiming a
deployment.
