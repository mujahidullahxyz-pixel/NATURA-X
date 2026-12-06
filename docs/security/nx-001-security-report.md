# NX-001 security test report (alpha)

> **Status update (2026-12-06, branch `nx-001-cloud-infra`).** Findings F-1 to F-5
> are fixed and covered by tests; F-6 is mitigated; F-7 is accepted; F-8 is
> documented for operators. See
> [`nx-001-security-remediation.md`](nx-001-security-remediation.md) for the
> current status and evidence. The text below is the original alpha snapshot.

Date: 2026-12-06 · Scope: FastAPI service in `services/api/` (API v0.1.0, SQLite) ·
Suite: `tests/integration/test_security.py` (20 tests) ·
Full suite: 38 passed.

This is a white-box test report for a single-user-per-account research alpha, not a
penetration test. It records what was executed, what passed, and what is still open.
No third-party network, browser, TLS or hosting-layer testing was performed.

## How the tests were run

```
.venv/bin/python -m pytest tests/integration/test_security.py   # 20 passed
.venv/bin/python -m pytest                                     # 38 passed, 2 warnings
```

Tests run against an isolated temporary SQLite database and storage directory
(`tests/conftest.py`), create their own users, and never reuse the shared demo
session. Each test below is executable evidence for one row.

## Verified controls

| # | Control | Test | Result |
| --- | --- | --- | --- |
| 1 | Passwords hashed with scrypt (n=16384, r=8, p=1, 32-byte digest, 16-byte salt); plaintext never stored | `test_passwords_and_session_tokens_are_not_stored_in_plaintext` | pass |
| 2 | Session tokens are 256-bit random, stored only as SHA-256 digests; raw token absent from DB | same | pass |
| 3 | Login responses do not distinguish unknown email from wrong password | `test_login_does_not_reveal_whether_an_account_exists` | pass |
| 4 | Malformed, empty, oversized and wrong-scheme `Authorization` headers return 401, never 5xx | `test_malformed_authorization_is_rejected_without_server_error` (7 cases) | pass |
| 5 | Expired sessions are rejected **and deleted** | `test_expired_session_is_rejected_and_removed` | pass |
| 6 | Logout revokes all sessions for the account | `test_logout_revokes_every_session_for_the_user` | pass |
| 7 | Cross-account object access denied with 404 (datasets, versions, profiles, signatures, predictions, gene lists, all three report formats, jobs) | `test_users_cannot_read_another_users_resources` | pass |
| 8 | Upload extension allowlist rejects executables, scripts and double extensions | `test_upload_extension_allowlist_is_enforced` | pass |
| 9 | Upload filenames cannot escape the storage directory (stored as UUID + validated suffix) | `test_upload_filename_cannot_escape_storage_directory` | pass |
| 10 | Uploads larger than `MAX_UPLOAD_BYTES` are rejected with 413 and the partial file removed | `test_oversized_upload_is_rejected` | pass |
| 11 | SQL-injection strings in login and path parameters are treated as data; no bypass, no 5xx | `test_sql_injection_payloads_are_treated_as_data` | pass |
| 12 | Rejected input does not leak tracebacks, filesystem paths, ORM or library internals | `test_rejected_input_does_not_leak_internals` | pass |
| 13 | Every non-public route returns 401 without credentials | `test_protected_routes_reject_missing_credentials` | pass |
| 14 | `/api/health` and `/api/meta` expose no account data | `test_public_endpoints_expose_no_account_data` | pass |
| 15 | CORS preflight is explicit and non-credentialed | `test_cors_policy_is_explicit_and_non_credentialed` | pass (see F-2) |

Design choices that support these results: object lookups are scoped by
`user_id` before use, ORM queries are parameterised, uploads are written to a
UUID-named file inside `STORAGE_DIR`, sessions are opaque server-side records, and
public endpoints are limited to health and programme metadata.

## Open findings

Ordered by what would matter first for a shared deployment. None was fixed in this
milestone; each lists the smallest sufficient remediation.

### F-1 · No rate limiting or lockout on authentication (Medium)

`/api/auth/login` and `/api/auth/register` accept unlimited attempts. scrypt at
n=16384 makes each guess ~50–100 ms, which slows but does not prevent offline-grade
credential stuffing, and nothing throttles registration spam.

*Remediation:* per-IP and per-account counters (e.g. 10 failures / 15 min, exponential
backoff), a generic 429 response, and a note that scrypt N should be raised once the
API is not single-tenant.

### F-2 · Wildcard CORS (Medium)

`main.py` sets `allow_origins=["*"]`. Credentials are disabled and auth is a bearer
header, so a hostile page cannot read another user's data with the victim's cookie
(there is no cookie); the risk is that any origin can drive the API with a token it
obtains by other means and can read unauthenticated responses.

*Remediation:* replace `*` with the deployment's web origin list via configuration.

### F-3 · Session token stored in `localStorage` (Low–Medium)

`apps/web/lib/api.ts` persists the bearer token in `localStorage`. Any XSS in the web
app, or in a dependency, can exfiltrate a 30-day session. There is no CSP yet, so
there is no second line of defence.

*Remediation:* move to an `HttpOnly; Secure; SameSite=Lax` cookie with double-submit
CSRF protection, or add a strict CSP and shorten session lifetime. Not changed here
because it is an architectural change, not a bug fix.

### F-4 · Default demo credentials and auto-seeded account (Medium for any shared deploy)

`NATURAX_DEMO_EMAIL` / `NATURAX_DEMO_PASSWORD` default to `demo@natura-x.org` /
`naturax-demo` and the account is created automatically on an empty database. The
alpha is fine on a laptop; on a shared host it is a known-credentials account.

*Remediation:* require explicit opt-in (`NATURAX_SEED_DEMO=1`), refuse to start with
default credentials when `NATURAX_ENV != dev`, and rotate on first login.

### F-5 · No security headers (Low)

Responses carry no `X-Content-Type-Options`, `Referrer-Policy`,
`Content-Security-Policy` or HSTS (HSTS belongs at the proxy). Impact is limited today
because the API serves JSON, but report downloads are user-influenced content.

*Remediation:* one middleware adding `nosniff`, `no-referrer`, and
`Content-Disposition: attachment` on exports.

### F-6 · Untrusted HDF5 parsed in-process (Low)

`read_h5ad` hands uploaded `.h5ad`/`.h5` files to `h5py` inside the API process, with a
256 MiB byte cap but no limit on decompressed size, object count or parse time. A
crafted file can exhaust memory or stall a worker; h5py's parser is not hardened
against malicious input.

*Remediation:* parse uploads in a subprocess with `RLIMIT_AS`/timeout, cap
`n_cells * n_genes`, and run the API worker as an unprivileged user with no network
egress.

### F-7 · Registration reveals account existence (Low)

`POST /api/auth/register` returns 409 for an existing email. Standard trade-off for
self-service signup; noted for completeness.

### F-8 · No transport, storage or backup hardening in-repo (Info)

TLS termination, database file permissions, backups and key management are deployment
concerns and are not configured here. SQLite stores data unencrypted at rest.

## Not tested

- TLS configuration, HTTP/2, proxy header handling (no proxy in scope).
- Browser-side XSS/CSRF behaviour of the Next.js app beyond token storage inspection.
- Concurrency and denial-of-service behaviour of the background job worker.
- PostgreSQL path (provided in `docker-compose.yml`, never executed).
- Dependency vulnerability scanning (`pip-audit` / `npm audit`) — recommend adding to CI.
- Real CellGemma inference surface (adapter refuses configuration by design).
