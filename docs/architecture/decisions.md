# Architecture decisions

## AD-001 — Modular monorepo

`apps/web`, `services/api`, `science/` and the GPU worker boundary are separate so inference can move
from a laptop notebook to a remote GPU worker without rewriting the application or the scientific
methods. The science package has no web or database imports, so it can be used from notebooks and
tests directly.

## AD-002 — Simulated and official inference are different types

The simulated backend is a `SimulatedCellGemma` adapter with a documented generative model. The
official adapter refuses to produce output until the checkpoint, decoder and prompt builder are
configured. There is no automatic fallback in either direction, and the backend string is persisted
on every prediction and shown in every report.

Rejected alternative: a single adapter that "uses the simulator when the GPU is absent". That makes
it impossible for a reader to tell what produced a number.

## AD-003 — Signatures use unperturbed cells only

Disease signatures compare vehicle/control cells between populations. An earlier implementation
included treated cells in the case group; this inflated within-group variance and mixed drug effects
into the reference vector. The corrected behaviour records how many treated cells were excluded.

## AD-004 — Reversal scoring stays transparent

`R = −cos(D, P)` plus a magnitude-weighted variant and a bootstrap interval over signature genes.
Gene weighting, expression magnitude, cell context, uncertainty and toxicity are reported separately.
No composite score is invented, because a single "cure score" would hide exactly the distinctions the
blueprint requires.

## AD-005 — Jobs are asynchronous with an explicit state machine

States: `queued → running → completed | failed`. Progress and stage are stored, errors are recorded
with their type, and jobs left running by a restart are marked `interrupted` rather than silently
retried. Tests can run inline with `run_inline=true`; production uses the worker thread.

## AD-006 — SQLite locally, PostgreSQL for deployment

SQLAlchemy models use portable types (JSON, floats, strings). SQLite is the default for a solo
developer; a PostgreSQL URL is a configuration change. Large expression files stay on disk (or object
storage in deployment), never in the database.

## AD-007 — Provenance is a first-class record

Every prediction stores the dataset checksum, signature configuration, preprocessing parameters,
model revision, seed, software versions and a SHA-256 hash over the record. Re-running a job with the
same inputs reproduces the simulated output exactly.

## AD-008 — Report formats

CSV for gene tables, JSON for machine-readable full results, Markdown for reading and archiving, and
browser print for PDF. Server-side PDF generation was not added because it would require an extra
dependency and a second rendering path for the same content.

## AD-009 — Auth and isolation

Opaque bearer tokens (SHA-256 hashed at rest), scrypt password hashing, per-user foreign keys, and
ownership checks on every dataset, signature, job and prediction. Registration creates an isolated
project. This is deliberately small and dependency-free; SSO/OIDC is a deployment concern.
