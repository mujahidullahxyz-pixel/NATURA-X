"""Golden tests for the prompt format and output parser ported from the
official CellGemma notebook. Any change to prompt wording is a model-interface
change, so these tests intentionally pin it.
"""

from __future__ import annotations

import numpy as np

from cellgemma_service.prompts import (
    PROMPT_INSTRUCTION,
    build_prompt,
    build_source_sentence,
    chat_prompt,
    drug_perturbation_text,
    knockdown_perturbation_text,
)
from cellgemma_service.decoder import parse_output_sentence


def test_drug_perturbation_text_matches_official_format():
    text = drug_perturbation_text(
        drug_name="Panobinostat",
        smiles="Cc1[nH]c2ccccc2c1CCNCc1ccc(/C=C/C(=O)NO)cc1",
        concentration_um=0.5,
    )
    assert text == (
        "Drug name: Panobinostat\n"
        "Drug SMILES: Cc1[nH]c2ccccc2c1CCNCc1ccc(/C=C/C(=O)NO)cc1\n"
        "Concentration: 0.5 uM"
    )


def test_prompt_has_exact_sections_and_order():
    genes = ["A", "B", "C"]
    ctrl = np.array([2.0, 1.0, 0.0], dtype=np.float32)
    baseline = np.array([3.0, 0.5, 0.1], dtype=np.float32)
    prompt = build_prompt(
        drug_perturbation_text("DrugX", "CCO", 1.0), genes, ctrl, baseline
    )
    assert prompt.startswith(PROMPT_INSTRUCTION)
    assert "\n\nDrug name: DrugX\nDrug SMILES: CCO\nConcentration: 1.0 uM\n\n" in prompt
    assert "Source: A B" in prompt
    assert "Mean Global prediction: A B" in prompt
    assert prompt.endswith("Target: ")
    # Section order: instruction, perturbation, Source, Mean Global, Target.
    order = [
        prompt.index("Examine how"),
        prompt.index("\n\nDrug name:"),
        prompt.index("\n\nSource: "),
        prompt.index("\n\nMean Global prediction: "),
        prompt.index("\nTarget: "),
    ]
    assert order == sorted(order)


def test_source_sentence_ranks_descending_and_caps_top_k():
    expr = np.array([1.0, 5.0, 3.0])
    assert build_source_sentence(expr, ["LOW", "HIGH", "MID"]) == "HIGH MID LOW"
    assert build_source_sentence(expr, ["LOW", "HIGH", "MID"], top_k=1) == "HIGH"


def test_chat_wrapper_uses_gemma_turn_tokens():
    wrapped = chat_prompt("hello")
    assert wrapped == "<bos><|turn>user\nhello<turn|>\n<|turn>model\n"


def test_knockdown_text_uses_knowledge_graph_sentence():
    sentences = {"MYC": " MYC is a regulator of cell growth. "}
    assert (
        knockdown_perturbation_text("myc".upper(), sentences)
        == "Gene knockdown: MYC is a regulator of cell growth."
    )


def test_parser_drops_unknown_genes_and_keeps_direction():
    gene_to_idx = {"A": 0, "B": 1}
    up, down = parse_output_sentence("+A -B +NOTAGENE -ALSO_NOT junk +A", gene_to_idx)
    assert up == ["A", "A"]
    assert down == ["B"]
