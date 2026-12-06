"""Provenance and reproducibility helpers."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import scipy


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path: str | Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def software_versions() -> dict:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "naturax": "0.1.0",
    }


def build_provenance(
    *,
    dataset: dict,
    signature: dict | None,
    model: dict,
    inference: dict,
    preprocessing: dict,
    seed: int,
    input_checksum: str | None,
) -> dict:
    """Immutable record attached to every prediction."""
    record = {
        "created_at": utc_now(),
        "dataset": dataset,
        "signature": signature,
        "model": model,
        "inference": inference,
        "preprocessing": preprocessing,
        "random_seed": seed,
        "input_checksum": input_checksum,
        "software": software_versions(),
        "pathway_sets": "naturax-curated-v1",
    }
    record["provenance_hash"] = stable_hash(record)
    return record
