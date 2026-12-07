"""Runtime configuration.

Everything that differs between a laptop and a deployment is an environment
variable here. Production mode (``NATURAX_ENV=production``) refuses to start
with the development demo credentials, so the demo account can never silently
become a known-credentials production login.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVICES_DIR = ROOT / "services"
EXAMPLES_DIR = ROOT / "datasets" / "examples"
MANIFEST_DIR = ROOT / "datasets" / "manifests"
VAR_DIR = ROOT / "var"


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return float(raw)


ENVIRONMENT = os.environ.get("NATURAX_ENV", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT in {"production", "prod"}

STORAGE_DIR = Path(os.environ.get("NATURAX_STORAGE_DIR", VAR_DIR / "storage"))

# ``postgres://`` and ``postgresql://`` URLs are normalised to the psycopg 3
# dialect so a standard provider URL works without editing.
DATABASE_URL = os.environ.get("NATURAX_DATABASE_URL", f"sqlite:///{VAR_DIR / 'naturax.db'}")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://") :]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://") :]

DATABASE_POOL_SIZE = _int("NATURAX_DATABASE_POOL_SIZE", 5)
DATABASE_POOL_RECYCLE_SECONDS = _int("NATURAX_DATABASE_POOL_RECYCLE", 1800)

API_TITLE = "NATURA-X Research API"
API_VERSION = "0.1.0"

# Demo account. Created only when explicitly enabled and the database is empty.
DEMO_EMAIL = os.environ.get("NATURAX_DEMO_EMAIL", "demo@natura-x.org")
DEMO_PASSWORD = os.environ.get("NATURAX_DEMO_PASSWORD", "naturax-demo")
DEMO_NAME = "Demo Researcher"
SEED_DEMO = _bool("NATURAX_SEED_DEMO", not IS_PRODUCTION)

_WEAK_DEMO_PASSWORDS = {
    "",
    "naturax-demo",
    "change-me-before-deploying",
    "changeme",
    "password",
}
if IS_PRODUCTION and SEED_DEMO and (
    DEMO_PASSWORD in _WEAK_DEMO_PASSWORDS or len(DEMO_PASSWORD) < 12
):
    raise RuntimeError(
        "Refusing to start: NATURAX_ENV=production with a default or weak demo password. "
        "Set NATURAX_SEED_DEMO=0, or set NATURAX_DEMO_PASSWORD to at least 12 characters."
    )

DEFAULT_SESSION_DAYS = 30
MAX_UPLOAD_BYTES = _int("NATURAX_MAX_UPLOAD_BYTES", 256 * 1024 * 1024)
MAX_UPLOAD_CELLS = _int("NATURAX_MAX_UPLOAD_CELLS", 2_000_000)

INFERENCE_BACKEND_DEFAULT = os.environ.get("NATURAX_INFERENCE_BACKEND", "simulated")
ALLOWED_BACKENDS = {"simulated", "cellgemma"}

SUPPORTED_CELL_LINES = {"MCF7", "A549", "HEK293T", "K562", "HCT116"}

# --- Sessions -------------------------------------------------------------
SESSION_COOKIE = os.environ.get("NATURAX_SESSION_COOKIE", "naturax_session")
CSRF_COOKIE = os.environ.get("NATURAX_CSRF_COOKIE", "naturax_csrf")
CSRF_HEADER = "x-csrf-token"
COOKIE_SECURE = _bool("NATURAX_COOKIE_SECURE", IS_PRODUCTION)
COOKIE_SAMESITE = os.environ.get("NATURAX_COOKIE_SAMESITE", "lax").lower()
COOKIE_DOMAIN = os.environ.get("NATURAX_COOKIE_DOMAIN") or None

# --- CORS -----------------------------------------------------------------
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "NATURAX_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]

# --- Rate limiting --------------------------------------------------------
RATE_LIMIT_ENABLED = _bool("NATURAX_RATE_LIMIT_ENABLED", True)
LOGIN_MAX_FAILURES = _int("NATURAX_LOGIN_MAX_FAILURES", 10)
LOGIN_WINDOW_SECONDS = _int("NATURAX_LOGIN_WINDOW_SECONDS", 900)
REGISTER_MAX_ATTEMPTS = _int("NATURAX_REGISTER_MAX_ATTEMPTS", 20)
REGISTER_WINDOW_SECONDS = _int("NATURAX_REGISTER_WINDOW_SECONDS", 3600)
TRUST_PROXY_HEADERS = _bool("NATURAX_TRUST_PROXY_HEADERS", False)

# --- Object storage -------------------------------------------------------
STORAGE_BACKEND = os.environ.get("NATURAX_STORAGE_BACKEND", "local").strip().lower()
S3_BUCKET = os.environ.get("NATURAX_S3_BUCKET", "")
S3_PREFIX = os.environ.get("NATURAX_S3_PREFIX", "naturax")
S3_REGION = os.environ.get("NATURAX_S3_REGION", "")
S3_ENDPOINT_URL = os.environ.get("NATURAX_S3_ENDPOINT_URL") or None
S3_ACCESS_KEY_ID = os.environ.get("NATURAX_S3_ACCESS_KEY_ID") or None
S3_SECRET_ACCESS_KEY = os.environ.get("NATURAX_S3_SECRET_ACCESS_KEY") or None

if STORAGE_BACKEND == "s3" and not S3_BUCKET:
    raise RuntimeError("NATURAX_STORAGE_BACKEND=s3 requires NATURAX_S3_BUCKET.")

# --- Database migrations --------------------------------------------------
# Only the API applies migrations (serialised by a database lock). The worker
# waits this long for the schema before exiting; the container then restarts.
AUTO_MIGRATE = _bool("NATURAX_AUTO_MIGRATE", True)
SCHEMA_WAIT_SECONDS = _float("NATURAX_SCHEMA_WAIT_SECONDS", 300.0)

# --- Job worker -----------------------------------------------------------
# In production the worker is its own process/container. Development and tests
# keep an embedded thread so `uvicorn` alone is enough to run the app.
EMBEDDED_WORKER = _bool("NATURAX_EMBEDDED_WORKER", not IS_PRODUCTION)
WORKER_POLL_SECONDS = _float("NATURAX_WORKER_POLL_SECONDS", 1.0)
WORKER_LEASE_SECONDS = _int("NATURAX_WORKER_LEASE_SECONDS", 900)
WORKER_HEARTBEAT_SECONDS = _int("NATURAX_WORKER_HEARTBEAT_SECONDS", 5)
WORKER_ID = os.environ.get("NATURAX_WORKER_ID", "")

# --- CellGemma inference service -----------------------------------------
INFERENCE_SERVICE_URL = os.environ.get("NATURAX_INFERENCE_SERVICE_URL", "").strip().rstrip("/")
INFERENCE_SERVICE_TOKEN = os.environ.get("NATURAX_INFERENCE_SERVICE_TOKEN", "")
INFERENCE_TIMEOUT_SECONDS = _float("NATURAX_INFERENCE_TIMEOUT_SECONDS", 600.0)
CELLGEMMA_REQUIRE_SMILES = _bool("NATURAX_CELLGEMMA_REQUIRE_SMILES", True)
CELLGEMMA_DECODER = os.environ.get("NATURAX_CELLGEMMA_DECODER", "tahoe")
CELLGEMMA_MIN_GENE_OVERLAP = _int("NATURAX_CELLGEMMA_MIN_GENE_OVERLAP", 50)

DISCLAIMER = (
    "NATURA-X produces computational research outputs. Predictions are not "
    "diagnoses, treatments, or evidence of clinical efficacy or safety. "
    "Experimental validation by qualified collaborators is required."
)


def ensure_dirs() -> None:
    for path in (STORAGE_DIR, VAR_DIR, EXAMPLES_DIR, MANIFEST_DIR):
        path.mkdir(parents=True, exist_ok=True)
