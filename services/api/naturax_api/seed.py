"""Seed the demo workspace on first start."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from science.reproducibility import utc_now

from .analysis import compute_signature, execute_job
from .config import DEMO_EMAIL, DEMO_NAME, DEMO_PASSWORD, EXAMPLES_DIR, MANIFEST_DIR
from .ingest import copy_example, create_dataset
from .models import Dataset, PredictionJob, Project, Signature, User
from .security import hash_password

logger = logging.getLogger("naturax.seed")


def seed_demo(db: DbSession) -> bool:
    if db.scalar(select(User).limit(1)) is not None:
        return False

    expression_src = EXAMPLES_DIR / "nx001_demo_expression.csv"
    metadata_src = EXAMPLES_DIR / "nx001_demo_metadata.csv"
    if not expression_src.exists() or not metadata_src.exists():
        logger.warning("Demo dataset missing; run scripts/generate_example.py")
        return False

    manifest_path = MANIFEST_DIR / "nx001-demo.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    password_hash, salt = hash_password(DEMO_PASSWORD)
    user = User(
        email=DEMO_EMAIL,
        name=DEMO_NAME,
        password_hash=password_hash,
        password_salt=salt,
    )
    db.add(user)
    db.commit()

    project = Project(
        user_id=user.id,
        name="NX-001 — Cellular state reversal",
        description=(
            "Reproduce a perturbation-response prediction, then evaluate a transparent "
            "disease-signature reversal analysis against observed responses."
        ),
        disease_area="cancer",
    )
    db.add(project)
    db.commit()

    expression_path = copy_example(expression_src)
    metadata_path = copy_example(metadata_src)

    dataset = create_dataset(
        db,
        user,
        file_path=str(expression_path),
        name="NX-001 synthetic example (MCF7)",
        source="synthetic-demo",
        assay="synthetic single-cell RNA-seq counts",
        species="Homo sapiens",
        license="CC0-1.0 (synthetic)",
        notes=(
            "Fully synthetic demonstration dataset. Named compounds are fictional "
            "identifiers. Never treat these results as biological evidence."
        ),
        project_id=project.id,
        metadata_path=str(metadata_path),
        manifest=manifest,
        checksum=manifest.get("checksums", {}).get("expression_sha256"),
    )

    version = dataset.versions[0]
    signature = compute_signature(
        db,
        user,
        version,
        case_population="resistant",
        control_population="parental",
        name="Resistant state vs parental (NX-001)",
    )

    perturbation = next(
        (p for p in version.perturbation_rows if p.name == "NX-1042"), None
    )
    if perturbation is not None:
        job = PredictionJob(
            user_id=user.id,
            project_id=project.id,
            dataset_version_id=version.id,
            signature_id=signature.id,
            perturbation_id=perturbation.id,
            status="queued",
            stage="queued",
            backend="simulated",
            params={
                "seed": 7,
                "dose": perturbation.dose,
                "timepoint_h": perturbation.timepoint_h,
                "signature_id": signature.id,
                "perturbation": perturbation.name,
                "seeded": True,
                "seeded_at": utc_now(),
            },
        )
        db.add(job)
        db.commit()
        execute_job(job.id)

    logger.info("Seeded demo workspace for %s", DEMO_EMAIL)
    return True
