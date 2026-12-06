"""Runtime configuration."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVICES_DIR = ROOT / "services"
EXAMPLES_DIR = ROOT / "datasets" / "examples"
MANIFEST_DIR = ROOT / "datasets" / "manifests"
STORAGE_DIR = Path(os.environ.get("NATURAX_STORAGE_DIR", ROOT / "var" / "storage"))
VAR_DIR = ROOT / "var"

DATABASE_URL = os.environ.get("NATURAX_DATABASE_URL", f"sqlite:///{VAR_DIR / 'naturax.db'}")
API_TITLE = "NATURA-X Research API"
API_VERSION = "0.1.0"

# Demo account. Created only when the database is empty. Change for any real
# deployment; credentials live in the DB, not in code paths that bypass auth.
DEMO_EMAIL = os.environ.get("NATURAX_DEMO_EMAIL", "demo@natura-x.org")
DEMO_PASSWORD = os.environ.get("NATURAX_DEMO_PASSWORD", "naturax-demo")
DEMO_NAME = "Demo Researcher"

DEFAULT_SESSION_DAYS = 30
MAX_UPLOAD_BYTES = 256 * 1024 * 1024

INFERENCE_BACKEND_DEFAULT = os.environ.get("NATURAX_INFERENCE_BACKEND", "simulated")
ALLOWED_BACKENDS = {"simulated", "cellgemma"}

SUPPORTED_CELL_LINES = {"MCF7", "A549", "HEK293T", "K562", "HCT116"}

DISCLAIMER = (
    "NATURA-X produces computational research outputs. Predictions are not "
    "diagnoses, treatments, or evidence of clinical efficacy or safety. "
    "Experimental validation by qualified collaborators is required."
)


def ensure_dirs() -> None:
    for path in (STORAGE_DIR, VAR_DIR, EXAMPLES_DIR, MANIFEST_DIR):
        path.mkdir(parents=True, exist_ok=True)
