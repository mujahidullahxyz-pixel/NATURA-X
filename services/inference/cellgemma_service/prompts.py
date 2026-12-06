"""CellGemma prompt construction.

Ported verbatim from the official notebook,
``google-gemma/docs/docs/notebooks/cellgemma-inference.ipynb`` (cells 7 and 9),
retrieved 2026-12-06. The instruction wording, section order and formatting are
part of the model interface and must not be reworded.
"""

from __future__ import annotations

import numpy as np

PROMPT_INSTRUCTION = (
    "Examine how the single-cell sample, captured in 'Source:', responds"
    " transcriptionally to the perturbation under the stated experimental"
    " conditions. You are given the dataset-wide average prediction in 'Mean"
    " Global prediction:' and you need to predict the residual from that mean"
    " to the true final expression."
)


def build_source_sentence(expr: np.ndarray, gene_names: list[str], top_k: int = 1000) -> str:
    """Format an expression vector into a rank-ordered top-K gene sentence."""
    ranked = [gene_names[i] for i in np.argsort(expr)[::-1] if expr[i] > 0]
    return " ".join(ranked[:top_k])


def build_prompt(
    perturbation_text: str,
    gene_names: list[str],
    ctrl_expr: np.ndarray,
    baseline: np.ndarray,
) -> str:
    """Assemble the fixed CellGemma perturbation prompt template."""
    return (
        f"{PROMPT_INSTRUCTION}\n\n"
        f"{perturbation_text}\n\n"
        f"Source: {build_source_sentence(ctrl_expr, gene_names)}\n\n"
        f"Mean Global prediction: {build_source_sentence(baseline, gene_names)}\n"
        "Target: "
    )


def drug_perturbation_text(drug_name: str, smiles: str, concentration_um: float) -> str:
    """Format small-molecule perturbation metadata."""
    return (
        f"Drug name: {drug_name}\n"
        f"Drug SMILES: {smiles}\n"
        f"Concentration: {concentration_um} uM"
    )


def knockdown_perturbation_text(target_gene: str, kg_sentences: dict[str, str]) -> str:
    """Format a genetic knockdown using the target's knowledge-graph sentence."""
    return f"Gene knockdown: {kg_sentences[target_gene].strip()}"


def chat_prompt(prompt: str) -> str:
    """Wrap the prompt in Gemma 4 turn tokens, as the official notebook does."""
    return f"<bos><|turn>user\n{prompt}<turn|>\n<|turn>model\n"
