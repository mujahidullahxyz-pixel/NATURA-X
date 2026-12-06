# NATURA-X cloud infrastructure assessment

Measured 2026-12-06 inside the Freebuff Cloud sandbox (`gVisor`, hostname
`foe093expk`), on branch `nx-001-cloud-infra` (start commit
`788aaba5b977305d90f31dd60481e1a9c6b0f4e6`, tag `nx-001-alpha`).

Every value below came from a command run in this environment. Nothing is
assumed from the plan or from the provider's general documentation.

| Resource | Measured value | Command |
| --- | --- | --- |
| CPU | 2 vCPU, AMD family 23, 1 thread/core, AVX2/FMA/SHA-NI | `nproc`, `lscpu` |
| RAM | 4.0 GiB total, 0 swap, 3.9 GiB available | `free -h` |
| Disk | `/` 10 GB (9.1 MB used), `/workspace` 8.0 GB (516 MB used) | `df -h / /workspace` |
| GPU | **none** — no `nvidia-smi`, no `/dev/nvidia*` | `nvidia-smi`, `ls /dev/nvidia*` |
| Python | 3.12.3 (system), venv per project | `python3 --version` |
| Node.js | v24.22.1, npm 11.19.1 | `node --version`, `npm --version` |
| Docker | **absent** — `docker: command not found`, no `/var/run/docker.sock` | `docker --version` |
| PostgreSQL | no system server, no `psql` | `psql --version` |
| Redis | absent | `redis-server --version` |
| Privileges | uid 64195211, no root; `sudo` blocked by `no_new_privs` | `id`, `sudo -n true` |
| Network egress | HTTPS 200 to pypi.org, huggingface.co, github.com, registry.npmjs.org | `curl -o /dev/null -w '%{http_code}'` |
| Open ports | only 22022 before the app; 3000/8010 free | `ss -ltnp` |
| OS / kernel | Ubuntu 24.04.5, Linux 4.19.0-gvisor x86_64 | `/etc/os-release`, `uname -a` |

## Persistence and process lifetime

- Only `/workspace` is checkpointed, with a 4 GiB compressed limit.
- Dependencies that can be rebuilt are **not** checkpointed: `.venv`,
  `node_modules`, `.next`, build output, caches. After a restore they must be
  reinstalled (`pip install -r requirements.txt`, `npm ci`).
- Processes and system packages do not survive archiving. A server started
  here is a live development process, not a service.
- The preview hostname changes after a restore; the port mapping
  (3000 → `*.freebuff.site`) is per-session.
- A PostgreSQL cluster created for verification outside `/workspace`
  (`/tmp/...`) is **not** durable; production data belongs in a managed
  database or a named Docker volume on a host the owner controls.

## Hosting verdict

**Freebuff Cloud is a temporary development sandbox, not persistent production
hosting for this architecture.**

- There is no Docker daemon, so the Compose stack cannot be built or run here.
- There is no GPU, so `google/cellgemma-e4b` (≈18 GB bf16) cannot run here.
- There is no managed PostgreSQL, no long-lived process supervisor and no
  durable process storage.
- Freebuff Sites deploys Cloudflare Workers / static assets (and Next.js via the
  OpenNext adapter) — it cannot host this FastAPI + PostgreSQL + Docker +
  GPU-inference topology as a persistent service.

What **was** possible and was executed: the whole stack ran in this sandbox on
an embedded PostgreSQL 16 with the API, a separate worker process and the built
Next.js server, verified end to end (see
[`docs/validation/nx-001-cloud-test-report.md`](../validation/nx-001-cloud-test-report.md)).
That preview is temporary and proves the application works; it is not a
production URL.

Because persistent hosting is unavailable here, the deliverable is a portable
deployment package: Dockerfiles, Compose, Alembic migrations, environment
template, lockfile and the guides in this directory. It can be deployed to
infrastructure the project owner controls (a VM with Docker, or the same
containers on a managed platform) without code changes.
