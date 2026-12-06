"""Stage 2 of CellGemma: the dataset-specific ExpressionDecoder.

The architecture, parser and reconstruction code are ported verbatim from the
official notebook (cells 5, 7 and 13), retrieved 2026-12-06. Torch is imported
lazily so this module can be imported on a CPU-only host to report why the
service is not ready.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

# Task one-hot encoding for the `mean_global` residual task (official notebook).
_MEAN_GLOBAL_TASK_ONE_HOT = [0.0] * 7 + [1.0]


def _expression_decoder_class(torch, nn):
    class ExpressionDecoder(nn.Module):
        """MLP that reconstructs expression deltas from rank features and baseline expression.

        Concatenates the baseline `control_expression` to the feature vector
        (`input_dim + 1`), applies `BatchNorm1d`, passes the result through the
        MLP, and softly clamps negative deltas so that `baseline + delta >= 0`.
        """

        def __init__(self, input_dim: int, hidden_dims: list[int], max_exp_arg: float = 88.0):
            super().__init__()
            self.input_dim = input_dim
            self.max_exp_arg = max_exp_arg
            self.bn0 = nn.BatchNorm1d(input_dim + 1)
            layers, d = [self.bn0], input_dim + 1
            for h in hidden_dims:
                layers += [nn.Linear(d, h), nn.ReLU()]
                d = h
            self.mlp = nn.Sequential(*layers, nn.Linear(d, 1))

        def forward(self, features, control_expression):
            eps, ctrl = 1e-6, control_expression.view(-1, 1)
            x = self.mlp(torch.cat([features, ctrl], dim=1))
            ctrl_safe = ctrl - torch.where(x >= 0, eps, -eps)
            exp_term = (x / ctrl_safe).clamp(max=self.max_exp_arg)
            neg_delta = ctrl_safe * (torch.exp(exp_term) - 1.0)
            return torch.where(x > 0, x, neg_delta) + eps

    return ExpressionDecoder


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_decoder(directory: str | Path) -> tuple[Any, dict[str, float], dict]:
    """Load a dataset-specific ExpressionDecoder and its global mean deltas."""
    directory = Path(directory)
    required = ["config.json", "model.safetensors", "mean_delta_global.json"]
    missing = [name for name in required if not (directory / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Decoder directory {directory} is missing: {', '.join(missing)}"
        )

    from safetensors.torch import load_file

    import torch

    cfg = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    decoder_cls = _expression_decoder_class(torch, torch.nn)
    decoder = decoder_cls(cfg["input_dim"], cfg["hidden_dims"])
    decoder.load_state_dict(load_file(str(directory / "model.safetensors")))
    mean_deltas = json.loads((directory / "mean_delta_global.json").read_text(encoding="utf-8"))
    manifest = {
        "name": directory.name,
        "config": cfg,
        "files": {name: file_sha256(directory / name) for name in required},
    }
    return decoder.eval(), {k.upper(): float(v) for k, v in mean_deltas.items()}, manifest


def parse_output_sentence(sentence: str, gene_to_idx: dict[str, int]) -> tuple[list[str], list[str]]:
    """Split model output into known upregulated and downregulated genes."""
    tokens = sentence.split()
    up = [t[1:].upper() for t in tokens if t.startswith("+")]
    down = [t[1:].upper() for t in tokens if t.startswith("-")]
    up = [g for g in up if g in gene_to_idx]
    down = [g for g in down if g in gene_to_idx]
    return up, down


def reconstruct_expression(
    response_text: str,
    gene_names: list[str],
    ctrl_expr: np.ndarray,
    baseline: np.ndarray,
    decoder,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (predicted_expr, predicted_lfc) using the ExpressionDecoder."""
    import torch

    gene_to_idx = {g: i for i, g in enumerate(gene_names)}
    up, down = parse_output_sentence(response_text, gene_to_idx)

    residual_vec = np.zeros_like(baseline)
    if up or down:
        features, ctrl_vals, indices = [], [], []
        for is_up, genes in ((1.0, up), (0.0, down)):
            for rank, gene in enumerate(genes):
                idx = gene_to_idx[gene]
                features.append(
                    [is_up, float(rank), float(len(up)), float(len(down))]
                    + _MEAN_GLOBAL_TASK_ONE_HOT
                )
                ctrl_vals.append(baseline[idx])
                indices.append(idx)

        with torch.no_grad():
            deltas = decoder(
                torch.tensor(features, dtype=torch.float32),
                torch.tensor(ctrl_vals, dtype=torch.float32),
            )
        residual_vec[indices] = deltas.cpu().numpy().flatten()

    predicted_expr = baseline + residual_vec
    return predicted_expr, predicted_expr - ctrl_expr
