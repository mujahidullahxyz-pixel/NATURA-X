"""CellGemma inference adapters.

Three backends exist and are never conflated:

``SimulatedCellGemma``
    A deterministic, documented simulation of a perturbation-response model.
    Every output is labelled ``backend="simulated"``.

``RemoteCellGemmaAdapter``
    The real integration point: it calls the separate GPU inference service
    (``services/inference``), which loads ``google/cellgemma-e4b`` and the
    dataset-specific ``ExpressionDecoder``. It fails loudly with the service's
    blockers; it never falls back to simulated output.

``OfficialCellGemmaAdapter``
    In-process guard retained for deployments that embed the model. It refuses
    to run unless prompt builder, generator and decoder are supplied.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from .pathway_sets import PATHWAY_SETS
from .reproducibility import stable_hash

MODEL_ID = "google/cellgemma-e4b"
OFFICIAL_NOTEBOOK = (
    "https://colab.research.google.com/github/google-gemma/docs/blob/main/"
    "docs/notebooks/cellgemma-inference.ipynb"
)


@dataclass
class PerturbationSpec:
    name: str
    target: str | None = None
    dose: float | None = None
    dose_unit: str | None = None
    timepoint_h: float | None = None
    cell_line: str | None = None
    population: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class InferenceResult:
    backend: str
    model: str
    predicted_lfc: dict[str, float]
    baseline_lfc: dict[str, float]
    replicate_lfc: list[dict[str, float]]
    ranked_genes: list[dict]
    diagnostics: dict

    @property
    def is_simulated(self) -> bool:
        return self.backend == "simulated"


class CellGemmaNotConfigured(RuntimeError):
    """Raised when official inference is requested without full configuration."""


class CellGemmaServiceError(RuntimeError):
    """Raised when the GPU inference service is unreachable or not ready."""


def _unit(vector: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(vector)
    return vector / norm if norm else vector


class SimulatedCellGemma:
    """Documented latent-effect simulation, not a trained model.

    Generation model for perturbation j:
        P_j = -alpha_j * D_scaled + module_j + N(0, sigma)
    where D_scaled is the disease signature scaled to unit maximum magnitude,
    module_j is an effect concentrated in the perturbation's annotated pathway,
    and alpha_j is a latent reversal coefficient carried in perturbation
    metadata (``latent_alpha``). Replicate predictions use independent noise
    seeds and quantify run-to-run stability.
    """

    backend = "simulated"
    name = f"{MODEL_ID} (simulated stand-in)"

    def __init__(self, n_replicates: int = 3, noise_sigma: float = 0.20):
        self.n_replicates = n_replicates
        self.noise_sigma = noise_sigma

    def predict(
        self,
        genes: list[str],
        disease_vector: dict[str, float],
        perturbation: PerturbationSpec,
        seed: int = 0,
    ) -> InferenceResult:
        genes = list(genes)
        rng = np.random.default_rng(
            int(stable_hash({"p": perturbation.name, "seed": seed})[:8], 16)
        )
        d = np.array([disease_vector.get(g, 0.0) for g in genes], dtype=float)
        max_abs = float(np.max(np.abs(d))) if d.size else 0.0
        d_scaled = d / max_abs if max_abs else d

        latent_alpha = float(perturbation.metadata.get("latent_alpha", 0.45))
        alpha_hat = max(-0.8, min(1.5, latent_alpha * 0.82 + rng.normal(0, 0.10)))
        target_pathway = perturbation.metadata.get("target_pathway")
        module_direction = float(perturbation.metadata.get("module_direction", 1.0))
        module = np.zeros_like(d_scaled)
        if target_pathway and target_pathway in PATHWAY_SETS:
            member_mask = np.array([g in PATHWAY_SETS[target_pathway] for g in genes])
            if member_mask.any():
                module = np.zeros_like(d_scaled)
                module[member_mask] = module_direction * rng.normal(0.55, 0.12, member_mask.sum())

        core = -alpha_hat * d_scaled * 2.5 + module

        def draw(local_seed: int) -> dict[str, float]:
            local_rng = np.random.default_rng(
                int(stable_hash({"p": perturbation.name, "seed": seed, "r": local_seed})[:8], 16)
            )
            values = core + local_rng.normal(0, self.noise_sigma, size=core.size)
            return {gene: float(value) for gene, value in zip(genes, values)}

        predicted = draw(0)
        replicates = [draw(i + 1) for i in range(self.n_replicates)]

        ranked = sorted(predicted.items(), key=lambda kv: abs(kv[1]), reverse=True)[:200]
        diagnostics = {
            "latent_alpha": latent_alpha,
            "alpha_estimate": float(alpha_hat),
            "target_pathway": target_pathway,
            "noise_sigma": self.noise_sigma,
            "n_replicates": self.n_replicates,
            "note": (
                "Simulated perturbation-response stand-in. Not a CellGemma output. "
                "Metrics are illustrative of the workflow only."
            ),
        }
        return InferenceResult(
            backend=self.backend,
            model=self.name,
            predicted_lfc=predicted,
            baseline_lfc={gene: 0.0 for gene in genes},
            replicate_lfc=replicates,
            ranked_genes=[
                {"gene": gene, "rank": i + 1, "predicted_lfc": value}
                for i, (gene, value) in enumerate(ranked)
            ],
            diagnostics=diagnostics,
        )


class RemoteCellGemmaAdapter:
    """Client for the separate GPU CellGemma inference service."""

    backend = "cellgemma"
    name = MODEL_ID

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        decoder: str | None = None,
        timeout: float | None = None,
        transport=None,
        n_replicates: int = 3,
    ):
        self.base_url = (
            base_url
            if base_url is not None
            else os.environ.get("NATURAX_INFERENCE_SERVICE_URL", "")
        ).rstrip("/")
        self.token = (
            token
            if token is not None
            else os.environ.get("NATURAX_INFERENCE_SERVICE_TOKEN", "")
        )
        self.decoder = decoder or os.environ.get("NATURAX_CELLGEMMA_DECODER", "tahoe")
        self.timeout = timeout or float(
            os.environ.get("NATURAX_INFERENCE_TIMEOUT_SECONDS", "600")
        )
        self.transport = transport
        self.n_replicates = n_replicates

    def configured(self) -> bool:
        return bool(self.base_url and self.token)

    @staticmethod
    def gpu_available() -> bool:
        try:
            import torch
        except Exception:  # pragma: no cover - optional dependency
            return False
        return bool(torch.cuda.is_available())

    def _client(self):
        import httpx

        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        return httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=self.timeout,
            transport=self.transport,
        )

    def health(self, timeout: float = 5.0) -> dict:
        if not self.base_url:
            return {"reachable": False, "ready": False, "error": "service URL not configured"}
        import httpx

        try:
            with self._client() as client:
                response = client.get("/health", timeout=timeout)
            if response.status_code != 200:
                return {
                    "reachable": True,
                    "ready": False,
                    "http_status": response.status_code,
                    "error": "service reported not ready",
                    "blockers": (response.json() or {}).get("blockers", []),
                }
            return {"reachable": True, **response.json()}
        except Exception as exc:  # noqa: BLE001 - status must never raise
            return {
                "reachable": False,
                "ready": False,
                "error": type(exc).__name__,
                "blockers": ["GPU inference service is unreachable."],
            }

    def predict(
        self,
        genes: list[str],
        disease_vector: dict[str, float],
        perturbation: PerturbationSpec,
        seed: int = 0,
    ) -> InferenceResult:
        if not self.configured():
            raise CellGemmaNotConfigured(
                "The CellGemma backend needs NATURAX_INFERENCE_SERVICE_URL and "
                "NATURAX_INFERENCE_SERVICE_TOKEN. Use the simulated backend for UI work."
            )
        payload = {
            "genes": list(genes),
            "perturbation": {
                "name": perturbation.name,
                "target": perturbation.target,
                "smiles": perturbation.metadata.get("smiles"),
                "dose": perturbation.dose,
                "dose_unit": perturbation.dose_unit,
                "timepoint_h": perturbation.timepoint_h,
                "cell_line": perturbation.cell_line,
                "population": perturbation.population,
            },
            "decoder": self.decoder,
            "seed": int(seed),
            "n_replicates": self.n_replicates,
        }
        import httpx

        try:
            with self._client() as client:
                response = client.post("/v1/predict", json=payload)
        except httpx.HTTPError as exc:
            raise CellGemmaServiceError(
                f"GPU inference service request failed: {type(exc).__name__}"
            ) from exc
        if response.status_code != 200:
            detail = "GPU inference service refused the request."
            try:
                body = response.json()
                detail = body.get("detail") or body.get("blockers") or detail
                if isinstance(detail, list):
                    detail = "; ".join(str(item) for item in detail)
            except Exception:  # noqa: BLE001
                pass
            raise CellGemmaServiceError(f"{detail} (HTTP {response.status_code})")

        data = response.json()
        predicted = {str(g): float(v) for g, v in (data.get("predicted_lfc") or {}).items()}
        if len(predicted) < 1:
            raise CellGemmaServiceError("Inference service returned an empty LFC vector.")
        minimum_overlap = int(os.environ.get("NATURAX_CELLGEMMA_MIN_GENE_OVERLAP", "50"))
        if len(predicted) < minimum_overlap:
            raise CellGemmaServiceError(
                f"Only {len(predicted)} predicted genes overlap the requested universe "
                f"(minimum {minimum_overlap}). Check the decoder/gene vocabulary."
            )

        ranked = sorted(predicted.items(), key=lambda kv: abs(kv[1]), reverse=True)
        return InferenceResult(
            backend=self.backend,
            model=(data.get("model") or {}).get("name", MODEL_ID),
            predicted_lfc=predicted,
            baseline_lfc={},
            replicate_lfc=[
                {str(g): float(v) for g, v in rep.items()}
                for rep in (data.get("replicates") or [])
            ],
            ranked_genes=[
                {"gene": gene, "rank": i + 1, "predicted_lfc": value}
                for i, (gene, value) in enumerate(ranked[:200])
            ],
            diagnostics={
                "service": "cellgemma-inference",
                "provenance": data.get("provenance", {}),
                "gene_overlap": data.get("gene_overlap", {}),
                "note": "Real checkpoint inference on the GPU service; predictions are not experimental data.",
            },
        )


class OfficialCellGemmaAdapter:
    """In-process guard for embedding the real model in this API.

    Kept deliberately inert: the supported deployment runs the model in
    ``services/inference`` instead. If an operator embeds it, they must supply
    the official prompt builder, generator and decoder; nothing is invented.
    """

    backend = "cellgemma"
    name = MODEL_ID

    def __init__(self, decoder_path: str | None = None, prompt_builder=None, decoder=None,
                 generator=None):
        self.decoder_path = decoder_path or os.environ.get("NATURAX_DECODER_PATH")
        self.prompt_builder = prompt_builder
        self.decoder = decoder
        self.generator = generator

    @staticmethod
    def gpu_available() -> bool:
        try:
            import torch  # noqa: F401
        except Exception:  # pragma: no cover - optional dependency
            return False
        import torch

        return bool(torch.cuda.is_available())

    def configured(self) -> bool:
        return bool(self.prompt_builder and self.decoder and self.generator and self.decoder_path)

    def predict(self, genes, disease_vector, perturbation, seed=0) -> InferenceResult:
        if not self.configured():
            raise CellGemmaNotConfigured(
                "In-process CellGemma is not configured. Deploy services/inference and set "
                "NATURAX_INFERENCE_SERVICE_URL, or supply prompt builder, generator and decoder."
            )
        raise CellGemmaNotConfigured(
            "In-process inference path is not implemented; use services/inference."
        )


_status_lock = threading.Lock()
_status_cache: dict = {"at": 0.0, "value": None}


def cellgemma_service_status(force: bool = False, ttl: float = 10.0) -> dict:
    """Cached health of the GPU inference service, safe to call from requests."""
    service_url = os.environ.get("NATURAX_INFERENCE_SERVICE_URL", "").strip().rstrip("/")
    now = time.monotonic()
    with _status_lock:
        cached = _status_cache["value"]
        if not force and cached is not None and now - _status_cache["at"] < ttl:
            return cached
    if not service_url:
        value = {
            "configured": False,
            "reachable": False,
            "ready": False,
            "service_url": None,
            "blockers": [
                "NATURAX_INFERENCE_SERVICE_URL is not set; no GPU inference service is wired.",
                "The official checkpoint and decoder are not deployed in this environment.",
            ],
        }
    else:
        value = RemoteCellGemmaAdapter().health()
        value["configured"] = bool(
            service_url and os.environ.get("NATURAX_INFERENCE_SERVICE_TOKEN")
        )
        value["service_url"] = service_url
    with _status_lock:
        _status_cache["value"] = value
        _status_cache["at"] = now
    return value


def reset_status_cache() -> None:
    with _status_lock:
        _status_cache["value"] = None
        _status_cache["at"] = 0.0


def get_adapter(backend: str = "simulated", **kwargs):
    if backend == "simulated":
        return SimulatedCellGemma(**kwargs)
    if backend == "cellgemma":
        if os.environ.get("NATURAX_INFERENCE_SERVICE_URL"):
            return RemoteCellGemmaAdapter(**kwargs)
        return OfficialCellGemmaAdapter(**kwargs)
    raise ValueError(f"Unknown inference backend: {backend}")
