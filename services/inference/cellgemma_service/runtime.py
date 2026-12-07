"""CellGemma runtime: hardware checks, checkpoint loading, generation, decoding.

Nothing here fabricates output. Every prerequisite is checked explicitly and
reported as a blocker; the service refuses to serve predictions until they all
pass.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .decoder import load_decoder, reconstruct_expression
from .prompts import (
    build_prompt,
    chat_prompt,
    drug_perturbation_text,
    knockdown_perturbation_text,
)

MODEL_ID = "google/cellgemma-e4b"
MAX_CONTEXT_TOKENS = 16384
SEED_STRATEGY = (
    "torch.manual_seed and torch.cuda.manual_seed_all per replicate "
    "(CPU and every visible CUDA device)"
)


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def seed_generators(torch_module: Any, seed: int) -> dict:
    """Seed the CPU and every CUDA generator before a sampled generation.

    ``torch.manual_seed`` alone does not control CUDA sampling, so replicate
    seeds must also be applied with ``torch.cuda.manual_seed_all``. The returned
    record is stored in provenance so a report states exactly what was seeded.
    """
    seed = int(seed)
    torch_module.manual_seed(seed)
    cuda_record: dict[str, Any] = {
        "available": False,
        "manual_seed_all": False,
        "device_count": 0,
    }
    try:
        cuda_available = bool(torch_module.cuda.is_available())
    except Exception:  # noqa: BLE001 - a CPU-only build may not expose cuda
        cuda_available = False
    if cuda_available:
        torch_module.cuda.manual_seed_all(seed)
        cuda_record = {
            "available": True,
            "manual_seed_all": True,
            "device_count": int(torch_module.cuda.device_count()),
        }
    return {"seed": seed, "torch_manual_seed": True, "cuda": cuda_record}


@dataclass
class PredictRequest:
    genes: list[str]
    perturbation: dict
    decoder: str = "tahoe"
    seed: int = 0
    n_replicates: int = 3
    temperature: float = 0.7
    max_new_tokens: int = 8192


class RequestRejected(ValueError):
    """Request cannot be served for a documented, user-correctable reason."""


class RuntimeNotReady(RuntimeError):
    def __init__(self, blockers: list[str]):
        super().__init__("; ".join(blockers))
        self.blockers = blockers


@dataclass
class RuntimeStatus:
    ready: bool
    blockers: list[str] = field(default_factory=list)
    gpu: dict = field(default_factory=dict)
    model: dict = field(default_factory=dict)
    decoder: dict = field(default_factory=dict)


class CellGemmaRuntime:
    def __init__(self) -> None:
        self.checkpoint = os.environ.get("NATURAX_CELLGEMMA_CHECKPOINT", MODEL_ID)
        self.revision = os.environ.get("NATURAX_CELLGEMMA_REVISION", "main")
        self.decoder_root = Path(os.environ.get("NATURAX_DECODER_DIR", "/models/decoders"))
        self.assets_dir = Path(os.environ.get("NATURAX_CELLGEMMA_ASSETS", "/models/assets"))
        self.dtype = os.environ.get("NATURAX_CELLGEMMA_DTYPE", "bfloat16").lower()
        self.load_on_start = _bool("NATURAX_CELLGEMMA_LOAD_ON_START", True)
        self.default_max_new_tokens = int(os.environ.get("NATURAX_CELLGEMMA_MAX_NEW_TOKENS", "8192"))
        self.min_vram_gb = float(os.environ.get("NATURAX_CELLGEMMA_MIN_VRAM_GB", "0"))
        self.allow_4bit = _bool("NATURAX_CELLGEMMA_ALLOW_4BIT", False)
        self.max_concurrency = 1

        self.tokenizer: Any = None
        self.model: Any = None
        self.controls: dict = {}
        self.kg_sentences: dict = {}
        self.decoders: dict[str, tuple[Any, dict, dict]] = {}
        self.loaded = False
        self.load_error: str | None = None
        self.loaded_at: str | None = None
        self._lock = threading.Lock()

    # -- environment -------------------------------------------------------
    def gpu_info(self) -> dict:
        info: dict = {"cuda_available": False}
        try:
            import torch
        except Exception as exc:  # noqa: BLE001
            info["error"] = f"torch not importable: {type(exc).__name__}"
            return info
        info["torch"] = torch.__version__
        info["cuda"] = torch.version.cuda
        info["cuda_available"] = bool(torch.cuda.is_available())
        if info["cuda_available"]:
            props = torch.cuda.get_device_properties(0)
            info.update(
                {
                    "device_name": props.name,
                    "vram_gb": round(props.total_memory / 1024**3, 1),
                    "compute_capability": f"{props.major}.{props.minor}",
                    "device_count": torch.cuda.device_count(),
                }
            )
        return info

    def blockers(self) -> list[str]:
        problems: list[str] = []
        try:
            import torch
        except Exception:
            return ["PyTorch is not installed in the inference image."]

        if not torch.cuda.is_available():
            problems.append("No CUDA device is visible to the inference container.")
        elif self.min_vram_gb:
            props = torch.cuda.get_device_properties(0)
            vram_gb = props.total_memory / 1024**3
            if vram_gb < self.min_vram_gb:
                problems.append(
                    f"GPU has {vram_gb:.1f} GB VRAM; NATURAX_CELLGEMMA_MIN_VRAM_GB="
                    f"{self.min_vram_gb} is required."
                )
        if not self.assets_dir.exists():
            problems.append(
                f"CellGemma helper assets are missing at {self.assets_dir} "
                "(controls_sample.json and kg_sentences.json)."
            )
        elif not (self.assets_dir / "controls_sample.json").exists():
            problems.append("controls_sample.json is missing from the assets directory.")
        if not self.decoder_root.exists():
            problems.append(f"Decoder root {self.decoder_root} does not exist.")
        return problems

    def status(self) -> RuntimeStatus:
        return RuntimeStatus(
            ready=bool(self.loaded and self.model is not None),
            blockers=self.blockers() if not self.loaded else [],
            gpu=self.gpu_info(),
            model={
                "name": MODEL_ID,
                "checkpoint": self.checkpoint,
                "revision": self.revision,
                "dtype": self.dtype,
                "loaded": self.loaded,
                "loaded_at": self.loaded_at,
                "error": self.load_error,
            },
            decoder=self._decoder_status(),
        )

    def _decoder_status(self) -> dict:
        entries = {}
        for name, (_, _, manifest) in self.decoders.items():
            entries[name] = {
                "files": manifest.get("files", {}),
                "input_dim": manifest.get("config", {}).get("input_dim"),
                "hidden_dims": manifest.get("config", {}).get("hidden_dims"),
            }
        return {"root": str(self.decoder_root), "loaded": entries}

    # -- assets ------------------------------------------------------------
    def _load_assets(self) -> None:
        controls_path = self.assets_dir / "controls_sample.json"
        if controls_path.exists():
            self.controls = json.loads(controls_path.read_text(encoding="utf-8"))
        kg_path = self.assets_dir / "kg_sentences.json"
        if kg_path.exists():
            self.kg_sentences = json.loads(kg_path.read_text(encoding="utf-8"))

    def _load_decoder(self, name: str):
        if name not in self.decoders:
            directory = self.decoder_root / name
            self.decoders[name] = load_decoder(directory)
        return self.decoders[name]

    # -- model -------------------------------------------------------------
    def initialize(self) -> None:
        with self._lock:
            if self.loaded:
                return
            problems = self.blockers()
            if problems:
                self.load_error = "; ".join(problems)
                raise RuntimeNotReady(problems)
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            self._load_assets()
            if not self.controls:
                self.load_error = "controls_sample.json loaded empty."
                raise RuntimeNotReady([self.load_error])

            self.tokenizer = AutoTokenizer.from_pretrained(
                self.checkpoint, revision=self.revision
            )
            kwargs: dict[str, Any] = {
                "device_map": "auto",
                "revision": self.revision,
            }
            if self.dtype == "4bit":
                if not self.allow_4bit:
                    raise RuntimeNotReady(
                        [
                            "4-bit loading requested but NATURAX_CELLGEMMA_ALLOW_4BIT is not set. "
                            "4-bit is explicitly unbenchmarked upstream."
                        ]
                    )
                from transformers import BitsAndBytesConfig

                kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16
                )
            else:
                kwargs["torch_dtype"] = torch.bfloat16
            self.model = AutoModelForCausalLM.from_pretrained(self.checkpoint, **kwargs).eval()
            self.loaded = True
            self.load_error = None
            self.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # -- inference ---------------------------------------------------------
    def _control_cell(self, dataset: str) -> tuple[list[str], np.ndarray, np.ndarray, int]:
        if dataset not in self.controls:
            raise RequestRejected(
                f"controls_sample.json has no dataset '{dataset}'. "
                f"Available: {', '.join(sorted(self.controls)) or 'none'}."
            )
        payload = self.controls[dataset]
        cells = payload.get("cells") or []
        if not cells:
            raise RequestRejected(f"controls_sample.json has no control cells for '{dataset}'.")
        cell_idx = int(os.environ.get("NATURAX_CELLGEMMA_CONTROL_CELL_INDEX", "0"))
        if cell_idx >= len(cells):
            raise RequestRejected(
                f"Control cell index {cell_idx} is out of range for '{dataset}'."
            )
        genes = [str(g).upper() for g in payload["genes"]]
        ctrl_expr = np.array(cells[cell_idx]["expression"], dtype=np.float32)
        if ctrl_expr.shape[0] != len(genes):
            raise RequestRejected(
                f"controls_sample.json is inconsistent for '{dataset}': "
                f"{len(genes)} genes but {ctrl_expr.shape[0]} expression values."
            )
        _, mean_deltas, _ = self._load_decoder(dataset)
        mean_vec = np.array([mean_deltas[g] for g in genes], dtype=np.float32)
        baseline = np.maximum(0.0, ctrl_expr + mean_vec)
        return genes, ctrl_expr, baseline, cell_idx

    def _perturbation_text(self, perturbation: dict) -> str:
        smiles = (perturbation.get("smiles") or "").strip()
        if smiles:
            dose = perturbation.get("dose")
            if dose is None:
                raise RequestRejected(
                    "Drug prompts require a concentration; the perturbation has no dose."
                )
            return drug_perturbation_text(
                drug_name=perturbation.get("name") or "unknown",
                smiles=smiles,
                concentration_um=float(dose),
            )
        target = (perturbation.get("target") or "").strip().upper()
        if target and target in self.kg_sentences:
            return knockdown_perturbation_text(target, self.kg_sentences)
        raise RequestRejected(
            "CellGemma needs either a canonical SMILES (small molecule) or a target gene "
            "with a knowledge-graph sentence (knockdown). Neither is available; refusing "
            "to invent one."
        )

    def _generate(self, prompt: str, temperature: float, max_new_tokens: int) -> str:
        import torch

        inputs = self.tokenizer(
            chat_prompt(prompt), return_tensors="pt", add_special_tokens=False
        ).to(self.model.device)
        if inputs["input_ids"].shape[1] + max_new_tokens > MAX_CONTEXT_TOKENS:
            raise RequestRejected(
                "Prompt plus max_new_tokens exceeds the 16K CellGemma context window."
            )
        eot_id = self.tokenizer.convert_tokens_to_ids("<turn|>")
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=True,
                temperature=temperature,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=[self.tokenizer.eos_token_id, eot_id],
            )
        gen_tokens = outputs[0, inputs["input_ids"].shape[1] :]
        return self.tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()

    def predict(self, request: PredictRequest) -> dict:
        if not self.loaded or self.model is None:
            raise RuntimeNotReady(self.blockers() or ["Model is not loaded."])
        if not request.genes:
            raise RequestRejected("Request contains no genes.")
        if request.n_replicates < 1 or request.n_replicates > 5:
            raise RequestRejected("n_replicates must be between 1 and 5.")

        dataset = request.decoder
        genes, ctrl_expr, baseline, cell_idx = self._control_cell(dataset)
        perturbation_text = self._perturbation_text(request.perturbation)
        prompt = build_prompt(perturbation_text, genes, ctrl_expr, baseline)

        import torch

        decoder, _, decoder_manifest = self._load_decoder(dataset)
        requested = {str(g).upper() for g in request.genes}
        overlap = [i for i, gene in enumerate(genes) if gene in requested]

        replicates: list[dict[str, float]] = []
        ranked: list[dict] = []
        response_texts: list[str] = []
        seed_records: list[dict] = []
        for replicate in range(request.n_replicates):
            seed_records.append(
                {"replicate": replicate, **seed_generators(torch, int(request.seed) + replicate)}
            )
            text = self._generate(prompt, request.temperature, request.max_new_tokens)
            response_texts.append(text)
            predicted_expr, predicted_lfc = reconstruct_expression(
                text, genes, ctrl_expr, baseline, decoder
            )
            mapped = {
                genes[i]: float(predicted_lfc[i]) for i in overlap
            }
            replicates.append(mapped)
            if replicate == 0:
                ordered = sorted(mapped.items(), key=lambda kv: abs(kv[1]), reverse=True)
                ranked = [
                    {"gene": gene, "rank": rank + 1, "predicted_lfc": value}
                    for rank, (gene, value) in enumerate(ordered[:200])
                ]

        primary = replicates[0]
        return {
            "backend": "cellgemma",
            "model": {
                "name": MODEL_ID,
                "checkpoint": self.checkpoint,
                "revision": self.revision,
                "dtype": self.dtype,
                "decoder": dataset,
            },
            "predicted_lfc": primary,
            "replicates": replicates,
            "ranked_genes": ranked,
            "gene_overlap": {
                "n_requested": len(requested),
                "n_decoder_genes": len(genes),
                "n_returned": len(primary),
                "n_missing": len(requested) - len(primary),
            },
            "responses": response_texts,
            "provenance": {
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "model": {
                    "name": MODEL_ID,
                    "checkpoint": request_snapshot(self.checkpoint),
                    "revision": self.revision,
                    "dtype": self.dtype,
                    "quantization": "4bit" if self.dtype == "4bit" else "none",
                },
                "decoder": {
                    "name": dataset,
                    "files": decoder_manifest.get("files", {}),
                    "input_dim": decoder_manifest.get("config", {}).get("input_dim"),
                    "hidden_dims": decoder_manifest.get("config", {}).get("hidden_dims"),
                },
                "generation": {
                    "do_sample": True,
                    "temperature": request.temperature,
                    "max_new_tokens": request.max_new_tokens,
                    "seed": request.seed,
                    "n_replicates": request.n_replicates,
                    "seed_strategy": SEED_STRATEGY,
                    "seeding": seed_records,
                },
                "control": {"dataset": dataset, "cell_index": cell_idx, "n_genes": len(genes)},
                "prompt_sha256": __import__("hashlib").sha256(prompt.encode()).hexdigest(),
                "gpu": self.gpu_info(),
            },
        }


def request_snapshot(checkpoint: str) -> str:
    """Record the checkpoint source exactly as configured."""
    return checkpoint
