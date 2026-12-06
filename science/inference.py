"""CellGemma inference adapters.

Two backends exist and are never conflated:

`SimulatedCellGemma`
    A deterministic, documented simulation of a perturbation-response model.
    It exists so the full NX-001 workflow (signature -> prediction -> reversal ->
    evaluation -> report) can be developed and tested without a GPU. Its outputs
    are labelled ``backend="simulated"`` everywhere they appear, including the
    report and the UI.

`OfficialCellGemmaAdapter`
    The real integration point for ``google/cellgemma-e4b`` plus a dataset
    specific ``ExpressionDecoder``. It requires an NVIDIA GPU, the official
    checkpoint, matching decoder assets, and the prompt/decoder code taken from
    the official inference notebook. It refuses to fabricate a prompt format:
    if the official prompt builder and decoder are not wired, it raises an
    explicit configuration error instead of producing plausible-looking output.
"""

from __future__ import annotations

import os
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


class OfficialCellGemmaAdapter:
    """Real CellGemma integration point, guarded against silent fallback.

    Usage requires:
      * an NVIDIA GPU with a supported PyTorch/CUDA build,
      * ``pip install -e ".[gpu]"``,
      * the official checkpoint and the dataset-specific ExpressionDecoder,
      * prompt construction and decoding copied from the official inference
        notebook (not re-invented here).

    ``prompt_builder(batch) -> str`` and ``decoder(tokens, batch) -> np.ndarray``
    must be supplied by the operator from the official notebook. Until then
    ``predict`` raises ``CellGemmaNotConfigured``.
    """

    backend = "cellgemma"
    name = MODEL_ID

    def __init__(self, decoder_path: str | None = None, prompt_builder=None, decoder=None):
        self.decoder_path = decoder_path or os.environ.get("NATURAX_DECODER_PATH")
        self.prompt_builder = prompt_builder
        self.decoder = decoder
        self.tokenizer = None
        self.model = None

    @staticmethod
    def gpu_available() -> bool:
        try:
            import torch  # noqa: F401
        except Exception:  # pragma: no cover - optional dependency
            return False
        import torch

        return bool(torch.cuda.is_available())

    def configured(self) -> bool:
        return bool(self.prompt_builder and self.decoder and self.decoder_path)

    def load(self, checkpoint: str = MODEL_ID):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if not torch.cuda.is_available():
            raise RuntimeError(
                "Official CellGemma inference requires a CUDA GPU. "
                "Use a remote GPU worker, or the simulated backend for UI development."
            )
        if not self.configured():
            raise CellGemmaNotConfigured(
                "Official CellGemma needs an ExpressionDecoder path plus prompt/decoder "
                f"code from the official notebook ({OFFICIAL_NOTEBOOK})."
            )
        self.tokenizer = AutoTokenizer.from_pretrained(checkpoint)
        self.model = AutoModelForCausalLM.from_pretrained(
            checkpoint, device_map="auto", torch_dtype=torch.bfloat16
        ).eval()
        return self

    def predict(self, genes, disease_vector, perturbation, seed=0) -> InferenceResult:
        if not self.configured():
            raise CellGemmaNotConfigured(
                "Official CellGemma adapter is not configured. Provide the official "
                "prompt builder, decoder and decoder assets; NATURA-X will not invent "
                "a prompt format or decoder mapping."
            )
        raise CellGemmaNotConfigured(
            "Official inference path is scaffolded but not wired in this environment. "
            "Run the official Colab notebook first, record checkpoint/decoder revisions, "
            "then implement prompt_builder/decoder in services/inference."
        )


class CellGemmaNotConfigured(RuntimeError):
    """Raised when official inference is requested without full configuration."""


def get_adapter(backend: str = "simulated", **kwargs):
    if backend == "simulated":
        return SimulatedCellGemma(**kwargs)
    if backend == "cellgemma":
        return OfficialCellGemmaAdapter(**kwargs)
    raise ValueError(f"Unknown inference backend: {backend}")
