"""Pydantic request/response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    name: str


class TokenOut(BaseModel):
    token: str
    user: UserOut


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    disease_area: str = "cancer"


class ProjectOut(BaseModel):
    id: str
    name: str
    description: str
    disease_area: str
    created_at: str
    dataset_count: int = 0
    job_count: int = 0


class DatasetOut(BaseModel):
    id: str
    name: str
    source: str
    assay: str
    species: str
    license: str
    notes: str
    checksum: str
    created_at: str
    project_id: str | None = None
    version_id: str
    n_cells: int
    n_genes: int
    populations: list[str]
    perturbation_count: int
    qc: dict


class DatasetDetail(DatasetOut):
    perturbations: list[dict]
    provenance: dict
    checksum: str


class SignatureIn(BaseModel):
    dataset_version_id: str
    name: str = Field(default="", max_length=200)
    case_population: str
    control_population: str
    padj_threshold: float = 0.1
    lfc_threshold: float = 0.5


class SignatureOut(BaseModel):
    id: str
    dataset_version_id: str
    name: str
    case_population: str
    control_population: str
    method: str
    n_genes: int
    n_up: int
    n_down: int
    stats: dict
    created_at: str


class JobIn(BaseModel):
    dataset_version_id: str
    signature_id: str
    perturbation_id: str
    backend: Literal["simulated", "cellgemma"] = "simulated"
    seed: int = 7
    dose: float | None = None
    timepoint_h: float | None = None
    project_id: str | None = None


class JobOut(BaseModel):
    id: str
    status: str
    stage: str
    progress: int
    backend: str
    error: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    params: dict
    prediction_id: str | None = None
    dataset_name: str | None = None
    perturbation_name: str | None = None
    signature_name: str | None = None


class GeneRow(BaseModel):
    gene: str
    rank: int
    predicted_lfc: float
    observed_lfc: float | None = None
    disease_value: float | None = None
    is_deg: bool
    direction: str


class PathwayRow(BaseModel):
    pathway: str
    direction: str
    score: float
    p_value: float
    fdr: float
    n_overlap: int
    overlap_genes: list[str]
    significant: bool


class PredictionOut(BaseModel):
    id: str
    job_id: str
    backend: str
    reversal_score: float
    reversal_score_weighted: float
    reversal_ci: dict
    metrics: dict
    warnings: list[dict]
    ood: bool
    provenance: dict
    diagnostics: dict
    created_at: str
    gene_results: list[GeneRow]
    pathways: list[PathwayRow]
    context: dict[str, Any]


class SystemStatus(BaseModel):
    api_version: str
    database: str
    inference: dict
    model_versions: list[dict]
    counts: dict
    disclaimer: str
    gpu: dict
