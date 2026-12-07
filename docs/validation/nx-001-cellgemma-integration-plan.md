# CellGemma integration plan (NX-001, verified against upstream docs)

Status: plan only — this document records the plan and was not executed against the real
model. The shipped client is `science/inference.py::RemoteCellGemmaAdapter`, calling the
GPU service in `services/inference`; the API returns HTTP 409 rather than simulating when
that service is not configured or not ready. Steps below that name an in-process adapter
describe the superseded plan.

Verified on 2026-12-06 against:

- <https://gemma.ai/models/cellgemma/inference> (inference walkthrough, prompt format)
- <https://huggingface.co/google/cellgemma-e4b> (weights, decoders, helper files)
- <https://gemma.ai/models/cellgemma/model-card> (architecture, licence)
- <https://github.com/google-gemma/docs/blob/main/docs/notebooks/cellgemma-inference.ipynb>
  (official notebook; reference implementation)

## Verified facts

| Fact | Value | Consequence for us |
| --- | --- | --- |
| Model | `google/cellgemma-e4b`, Gemma 4 E4B, 8B total / 4.5B effective params, 42 layers, 16K context | Single-GPU inference is realistic at α stage |
| Licence | Apache 2.0 (weights, tokenizer, decoders) | Compatible with this repository; keep the notice |
| Vocabulary | 262,144 base Gemma 4 tokens + 19,881 canonical HGNC gene symbols; 282K total | Our gene symbols must be canonical HGNC, uppercased |
| Stage 1 output | Ranked residual DEGs as `+GENE` / `-GENE` tokens, relative to a dataset mean-shift baseline | Not a full expression vector; residual semantics matter downstream |
| Sampling | `do_sample=True, temperature=0.7`; `MAX_NEW_TOKENS=8192` for benchmark-matching output | Runs are **non-deterministic**; replicate draws are the unit of stability |
| VRAM | ~18 GB bfloat16; 24 GB workstation GPU recommended; 4-bit via bitsandbytes is demo-only and unbenchmarked | Rules out this VM; needs a dedicated GPU worker |
| Stage 2 | Dataset-specific MLP `ExpressionDecoder` at `decoders/<dataset>/` (`config.json`, `model.safetensors`, `mean_delta_global.json`) | Decoder must match the assay; `tahoe` for Tahoe-100M |
| Bundled decoders | Small molecules `tahoe, l1000, emeraldbay, sciplex`; CRISPR `nadig/replogle, vcc, norman`; cytokines/clinical `parse, dong, tisch` | Only `tahoe` is relevant to the NX-001 plan |
| Helper files | `controls_sample.json` (per-dataset control cells), `kg_sentences.json` (STRING sentences for CRISPR/cytokine targets) | Controls define the expression space and gene order |
| Drug prompt | `Drug name:`, `Drug SMILES:`, `Concentration: <n> uM` — in that order, instruction preamble unchanged | **We do not store SMILES anywhere today** |
| `Source:` / `Mean Global prediction:` | Top 1,000 positively expressed genes of the control cell / of `max(0, control + mean_delta)` | Our `top_n` gene selection must be replaced by this exact ranking |

## Gap analysis against the current codebase

| Requirement | Current state | Work needed |
| --- | --- | --- |
| Drug SMILES | `Perturbation.meta` has target, target_pathway, module_direction, latent_alpha; manifest has no SMILES | Add optional `smiles` to manifest + `Perturbation.meta`, surface it in the dataset detail API, reject drug predictions that lack it |
| Canonical gene vocabulary | `science/preprocessing.harmonize_genes` maps aliases to symbols but not necessarily to the decoder's gene list | Intersect with the decoder gene list (from `controls_sample.json` / `mean_delta_global.json`) at prediction time; record the dropped genes in provenance |
| Control expression vector | We use our own log1p(CPM) matrix | Stage 1/2 operate in the decoder's expression space; use `controls_sample.json` for the matching dataset and map our signature genes onto it |
| Prompt builder | Not implemented (deliberately) | Port `build_prompt`, `drug_perturbation_text`, `build_source_sentence` verbatim from the official notebook; do not reword the instruction |
| Decoder | Not implemented | Port `ExpressionDecoder` and `reconstruct_expression` verbatim; load weights from the Hub with a pinned revision |
| Replicates | `SimulatedCellGemma(n_replicates=3)` exists and `replicate_agreement` is reported | Map each replicate to an independent sampled generation with recorded seeds/temperature |
| Determinism / provenance | Provenance hash covers model name, seed, backend | Extend to checkpoint revision, decoder revision, temperature, max_new_tokens, GPU dtype, CUDA/driver versions |
| Runtime placement | Inference runs inline in the job worker (`worker.py`) | Move real inference to a GPU worker (separate process or HTTP service); keep the queue contract, add timeouts and retries |

## Implementation steps

1. **Pin assets.** Record `huggingface_hub` revision SHAs for the checkpoint, `decoders/tahoe/*`, `controls_sample.json`, `kg_sentences.json`. Add them to `docs/` and to provenance.
2. **Data model.** Add `smiles` (nullable) to the perturbation manifest schema and to `Perturbation.meta`; plumb through `ingest.create_dataset` and the dataset detail serializer.
3. **Adapter.** Shipped as `RemoteCellGemmaAdapter` (API client) plus the GPU service in `services/inference`, which owns the checkpoint, prompt builder and decoder. The API refuses with 409 when the service is not configured; `tests/unit/test_cellgemma_adapter.py` and `tests/integration/test_inference_service.py` cover the client contract and the service blockers on CPU.
4. **Stage 2 alignment.** Convert decoder output (`predicted_expr`, `predicted_lfc`) into the `dict[gene, lfc]` our reversal/evaluation code expects, restricted to signature genes; store the dropped-gene count.
5. **GPU service.** Wrap the adapter in a small FastAPI/HTTP worker with `/predict` (prompt batch in, ranked tokens + LFC out), request timeout ≥ 120 s for `MAX_NEW_TOKENS=8192`, and concurrency 1 per GPU. The main API calls it, keeping bearer auth and job queue semantics.
6. **Guardrails.** A prediction job with `backend="cellgemma"` must fail loudly (409/500 with reason) when VRAM, revision, SMILES or decoder is missing — never fall back to simulated.
7. **Reproducibility.** Same-seed reproducibility does not hold under sampling; the acceptance criterion becomes "replicate agreement ≥ recorded threshold" plus a recorded manifest of all non-deterministic parameters.

## Acceptance criteria before any real-data claim

- [ ] Checkpoint and decoder revisions pinned and recorded in provenance.
- [ ] Prompt is byte-identical in structure to the official notebook (golden-file test against a captured prompt).
- [ ] `decoders/tahoe` loads and `reconstruct_expression` reproduces the notebook's output on the notebook's own example within tolerance.
- [ ] Adapter fakes: CPU-only unit tests cover prompt construction, token parsing (unknown genes dropped, rank preserved), and LFC alignment.
- [ ] Three replicate draws per perturbation; replicate agreement reported; no result quoted without it.
- [ ] Held-out split documented: perturbations excluded from the disease signature, observed responses computed from treated vs population-matched vehicle cells.
- [ ] Overlap audit of the Tahoe-100M subset (study/cell line/drug) against CellGemma's public evaluation description before the word "independent" is used.
- [ ] Cost/latency measured on the target GPU and recorded (expected: minutes per perturbation at 8192 new tokens).

## Risks

- **Silent distribution shift.** Our demo gene universe (700 genes) is far smaller than the decoder's; intersection could leave few overlapping genes. Gate on a minimum overlap (≥ 200 genes) and report the shortfall.
- **SMILES availability.** Small-molecule prompts are invalid without a canonical SMILES; Tahoe-100M ships them, ad-hoc uploads may not.
- **Quantization drift.** 4-bit is explicitly unbenchmarked upstream; do not report 4-bit results alongside bfloat16 baselines.
- **Sampling variance mistaken for biology.** With temperature 0.7 the ranked list varies run to run; replicate agreement must be reported before any reversal score.
