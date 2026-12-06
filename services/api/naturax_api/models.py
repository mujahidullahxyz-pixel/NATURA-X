"""ORM models for NX-001 metadata, jobs and results."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uuid4() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(200))
    password_salt: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    projects: Mapped[list["Project"]] = relationship(back_populates="owner")


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    disease_area: Mapped[str] = mapped_column(String(120), default="cancer")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    owner: Mapped[User] = relationship(back_populates="projects")


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(80), default="upload")
    assay: Mapped[str] = mapped_column(String(120), default="")
    species: Mapped[str] = mapped_column(String(120), default="Homo sapiens")
    license: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    checksum: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    versions: Mapped[list["DatasetVersion"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    file_path: Mapped[str] = mapped_column(String(500))
    n_cells: Mapped[int] = mapped_column(Integer, default=0)
    n_genes: Mapped[int] = mapped_column(Integer, default=0)
    genes: Mapped[list] = mapped_column(JSON, default=list)
    populations: Mapped[list] = mapped_column(JSON, default=list)
    perturbations: Mapped[list] = mapped_column(JSON, default=list)
    qc: Mapped[dict] = mapped_column(JSON, default=dict)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    perturbation_rows: Mapped[list["Perturbation"]] = relationship(
        back_populates="dataset_version", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("dataset_id", "version", name="uq_dataset_version"),)


class Perturbation(Base):
    __tablename__ = "perturbations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    dataset_version_id: Mapped[str] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), index=True)
    target: Mapped[str | None] = mapped_column(String(120), nullable=True)
    dose: Mapped[float | None] = mapped_column(Float, nullable=True)
    dose_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    timepoint_h: Mapped[float | None] = mapped_column(Float, nullable=True)
    cell_line: Mapped[str | None] = mapped_column(String(120), nullable=True)
    population: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_control: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    dataset_version: Mapped[DatasetVersion] = relationship(back_populates="perturbation_rows")


class Signature(Base):
    __tablename__ = "signatures"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_version_id: Mapped[str] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    case_population: Mapped[str] = mapped_column(String(120))
    control_population: Mapped[str] = mapped_column(String(120))
    method: Mapped[str] = mapped_column(String(200), default="Welch t-test on log1p(CPM)")
    genes: Mapped[list] = mapped_column(JSON, default=list)
    vector: Mapped[dict] = mapped_column(JSON, default=dict)
    de_genes: Mapped[list] = mapped_column(JSON, default=list)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200))
    backend: Mapped[str] = mapped_column(String(40))
    checkpoint: Mapped[str] = mapped_column(String(200), default="")
    decoder: Mapped[str] = mapped_column(String(200), default="")
    revision: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PredictionJob(Base):
    __tablename__ = "prediction_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dataset_version_id: Mapped[str] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    signature_id: Mapped[str] = mapped_column(
        ForeignKey("signatures.id", ondelete="CASCADE"), index=True
    )
    perturbation_id: Mapped[str] = mapped_column(
        ForeignKey("perturbations.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    backend: Mapped[str] = mapped_column(String(40), default="simulated")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(120), default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    prediction: Mapped["Prediction | None"] = relationship(
        back_populates="job", uselist=False, cascade="all, delete-orphan"
    )


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("prediction_jobs.id", ondelete="CASCADE"), unique=True, index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    backend: Mapped[str] = mapped_column(String(40))
    reversal_score: Mapped[float] = mapped_column(Float, default=0.0)
    reversal_score_weighted: Mapped[float] = mapped_column(Float, default=0.0)
    reversal_ci: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    baselines: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    ood: Mapped[bool] = mapped_column(Boolean, default=False)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    diagnostics: Mapped[dict] = mapped_column(JSON, default=dict)
    gene_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    job: Mapped[PredictionJob] = relationship(back_populates="prediction")
    gene_results: Mapped[list["GeneResult"]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan"
    )
    pathway_results: Mapped[list["PathwayResult"]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan"
    )
    validations: Mapped[list["Validation"]] = relationship(
        back_populates="prediction", cascade="all, delete-orphan"
    )


class GeneResult(Base):
    __tablename__ = "gene_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), index=True
    )
    gene: Mapped[str] = mapped_column(String(80), index=True)
    rank: Mapped[int] = mapped_column(Integer, default=0)
    predicted_lfc: Mapped[float] = mapped_column(Float, default=0.0)
    observed_lfc: Mapped[float | None] = mapped_column(Float, nullable=True)
    disease_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_deg: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[str] = mapped_column(String(20), default="neutral")
    prediction: Mapped[Prediction] = relationship(back_populates="gene_results")


class PathwayResult(Base):
    __tablename__ = "pathway_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), index=True
    )
    pathway: Mapped[str] = mapped_column(String(200))
    direction: Mapped[str] = mapped_column(String(40), default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    p_value: Mapped[float] = mapped_column(Float, default=1.0)
    fdr: Mapped[float] = mapped_column(Float, default=1.0)
    n_overlap: Mapped[int] = mapped_column(Integer, default=0)
    overlap_genes: Mapped[list] = mapped_column(JSON, default=list)
    significant: Mapped[bool] = mapped_column(Boolean, default=False)
    prediction: Mapped[Prediction] = relationship(back_populates="pathway_results")


class WorkerHeartbeat(Base):
    """Liveness row for each job-worker process."""

    __tablename__ = "worker_heartbeats"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    state: Mapped[str] = mapped_column(String(80), default="starting")


class Validation(Base):
    __tablename__ = "validations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4)
    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), index=True
    )
    split: Mapped[str] = mapped_column(String(120), default="held-out perturbation")
    method: Mapped[str] = mapped_column(String(200), default="")
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    prediction: Mapped[Prediction] = relationship(back_populates="validations")
