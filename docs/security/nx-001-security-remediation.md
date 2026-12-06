# Security remediation — cloud infrastructure branch

Date: 2026-12-06 · Branch `nx-001-cloud-infra` · Replaces the open-findings
status in [`nx-001-security-report.md`](nx-001-security-report.md).

The alpha report listed 15 verified controls and 8 open findings. This branch
addresses the five application-level findings and documents the two environment
gaps. Everything below is covered by an executable test except where stated.

## Status

| # | Finding | Status | Evidence |
| --- | --- | --- | --- |
| F-1 | No login rate limiting | **Fixed** | `naturax_api/ratelimit.py`; 10 failures / 15 min per IP+email (register 20/h); 429 + `Retry-After`; counter reset on success. `tests/integration/test_rate_limit.py` |
| F-2 | Wildcard CORS | **Fixed** | `NATURAX_ALLOWED_ORIGINS` (default localhost:3000); credentials only to listed origins. `test_cors_rejects_unlisted_origins` |
| F-3 | Bearer token in `localStorage` | **Fixed** | HttpOnly `naturax_session` cookie (`SameSite=Lax`, `Secure` in production) plus double-submit `naturax_csrf` header on unsafe methods; bearer tokens remain for API clients and are CSRF-exempt. `tests/integration/test_auth_sessions.py` |
| F-4 | Default demo credentials auto-seeded | **Fixed** | Seeding is opt-in (`NATURAX_SEED_DEMO=0` by default in production); production refuses the default password at import. `tests/integration/test_production_config.py` |
| F-5 | No security headers | **Fixed** | `nosniff`, `DENY`, `no-referrer`, `no-store` on `/api/*`, `X-Request-ID`. `test_security_headers_are_present` |
| F-6 | Untrusted HDF5 parsed in-process | **Mitigated, not eliminated** | Cell cap (`NATURAX_MAX_UPLOAD_CELLS`), executable-content sniffing, 256 MiB byte cap. Parsing still happens in-process; run uploads in a resource-limited subprocess before accepting untrusted third-party files. |
| F-7 | Registration reveals account existence | **Accepted** | Self-service signup requires a distinct 409. Revisit if accounts become invite-only. |
| F-8 | No TLS/storage/backup hardening in repo | **Documented** | TLS termination, cookie flags, backups and object-store versioning are in `docs/infrastructure/deployment.md`. |

## What changed, concretely

- **Sessions.** Login/registration issue a 256-bit opaque token stored only as a
  SHA-256 digest, set as an HttpOnly cookie. The browser no longer keeps a
  token in `localStorage`; `apps/web/lib/api.ts` sends `credentials:
  same-origin` and echoes the CSRF cookie in `X-CSRF-Token` for mutations.
  `deps.py` accepts cookie or bearer, and enforces CSRF only for
  cookie-authenticated unsafe methods (bearer headers are not attached
  automatically).
- **Rate limiting.** A thread-safe sliding window with bounded key memory.
  Keys combine client IP (optionally `X-Forwarded-For` when
  `NATURAX_TRUST_PROXY_HEADERS=1`) and the attempted email. Successful logins
  clear the counter. `429` responses are generic and carry `Retry-After`.
- **CORS.** Explicit origin list; wildcard is rejected for credentialed
  requests. `Access-Control-Allow-Credentials` is only sent to listed origins.
- **Errors.** Unhandled exceptions return `{"detail": "Internal server
  error…", "request_id": …}` with the traceback only in server logs. Upload
  validation errors remain descriptive but contain no paths or library names.
- **Uploads.** Allowed extensions only, UUID storage keys (no client filenames
  on disk), byte cap, cell cap, and a magic-byte check that rejects executables
  and scripts.
- **Demo account.** `NATURAX_ENV=production` + `NATURAX_SEED_DEMO=1` + default
  password raises at startup. The login page only pre-fills demo credentials
  when built with `NEXT_PUBLIC_DEMO_MODE=1`.
- **Isolation.** Existing per-user scoping is unchanged; the suite still proves
  cross-account access returns 404 for datasets, versions, profiles, signatures,
  predictions, reports and jobs on both SQLite and PostgreSQL.

## Residual risks and required operator action

1. **In-process rate limiter.** It is per API process. With more than one API
   replica, use sticky sessions or move counters to a shared store (for example
   PostgreSQL or Redis). Documented in the deployment guide.
2. **Multi-process CSRF.** Double-submit CSRF is sound for same-site cookies;
   if the API is ever served from a different site than the web app, switch to
   a signed double-submit token with a server-side secret.
3. **HDF5 parser.** See F-6. Treat uploaded files as untrusted input; isolate
   parsing before enabling public uploads.
4. **Secrets.** `.env` is ignored; `.env.example` contains no secrets. Use the
   host's secret manager or Compose secrets in production. Rotate
   `NATURAX_INFERENCE_SERVICE_TOKEN` and database passwords on a schedule.
5. **Dependency scanning.** Not wired into CI here. Recommended:
   `pip-audit -r requirements.lock` and `npm audit --omit=dev` in CI.

## How to rerun these tests

```bash
.venv/bin/python -m pytest tests/integration/test_security.py \
    tests/integration/test_auth_sessions.py \
    tests/integration/test_rate_limit.py \
    tests/integration/test_production_config.py -v
```

Full suite: 69 passed on SQLite and on PostgreSQL (see the cloud test report).
