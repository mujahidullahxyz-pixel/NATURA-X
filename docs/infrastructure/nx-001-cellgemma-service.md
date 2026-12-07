# CellGemma inference service

`services/inference` is the only place the official checkpoint is loaded. It is
a separate FastAPI process (`cellgemma_service.app:app`, port 8100) with one
model per GPU and a bearer token shared with the API.

The research API never calls the model directly. A `cellgemma` job is queued in
PostgreSQL; the worker calls this service; if the service is not ready the job
fails with the reported blocker. There is no fallback to simulated output.

## What is verified, and what is not

Verified in this repository:

- The prompt builder, `ExpressionDecoder` architecture, output parser and
  reconstruction code are ported **verbatim** from the official notebook
  `google-gemma/docs/docs/notebooks/cellgemma-inference.ipynb` (retrieved
  2026-12-06) into `services/inference/cellgemma_service/{prompts,decoder}.py`.
  Golden tests pin the instruction text, section order, drug-prompt fields,
  chat turn tokens and parser behaviour (`tests/unit/test_cellgemma_prompts.py`).
- The API client (`science/inference.py::RemoteCellGemmaAdapter`) is tested
  against a fake HTTP transport on CPU, including payload/SMILES propagation,
  overlap gating and failure modes (`tests/unit/test_cellgemma_adapter.py`).
- The service starts, reports its blockers and returns HTTP 503 instead of a
  prediction when prerequisites are missing
  (`tests/integration/test_inference_service.py`).

**Not verified:** real GPU inference. This environment has no CUDA device, no
PyTorch GPU build, no checkpoint, no decoder weights and no helper assets. No
CellGemma output has been produced or is claimed anywhere in this repository.

## Asset layout

Mount a host directory at `/models` (read-only is fine except the HF cache):

```
/models/
  hf-cache/                                  # HF_HOME; checkpoint + decoder downloads
  assets/
    controls_sample.json                     # per-dataset control cells (genes + expression)
    kg_sentences.json                        # STRING sentences for knockdown targets
  decoders/
    tahoe/
      config.json
      model.safetensors
      mean_delta_global.json
```

The decoder directory name is the dataset name sent by the API
(`NATURAX_CELLGEMMA_DECODER`, default `tahoe`). Bundled upstream decoders are
small molecules (`tahoe`, `l1000`, `emeraldbay`, `sciplex`), CRISPR
(`nadig/replogle`, `vcc`, `norman`) and cytokine/clinical (`parse`, `dong`,
`tisch`). Only `tahoe` is relevant to the NX-001 Tahoe-100M plan.

Pin the checkpoint revision for reproducibility:

```
NATURAX_CELLGEMMA_CHECKPOINT=google/cellgemma-e4b
NATURAX_CELLGEMMA_REVISION=<commit-sha-from-the-model-repo>
```

The service records `model.revision`, decoder file SHA-256 digests, decoder
config, dtype, GPU name/VRAM/compute capability, temperature, `max_new_tokens`,
seed, replicate count, the per-replicate seeding record (CPU `torch.manual_seed`
plus `torch.cuda.manual_seed_all` on every visible CUDA device, or
`cuda.available: false` on a CPU-only host) and the SHA-256 of the exact prompt
in every response's `provenance`. The API copies that record into the prediction's provenance and
`ModelVersion` row, so a report can be tied to exact assets.

## Endpoints

| Method | Path | Auth | Behaviour |
| --- | --- | --- | --- |
| GET | `/health` | none | 200 with `ready`, blockers, GPU and decoder status |
| GET | `/health/ready` | none | 503 until the checkpoint is loaded |
| GET | `/v1/provenance` | bearer | model/decoder/GPU record |
| POST | `/v1/predict` | bearer | one perturbation, 1–5 replicate draws |

Request (from the API worker):

```json
{
  "genes": ["ABCB1", "TP53", "..."],
  "perturbation": {
    "name": "Panobinostat", "smiles": "Cc1[nH]...", "dose": 0.5,
    "dose_unit": "uM", "cell_line": "MCF7", "target": null
  },
  "decoder": "tahoe", "seed": 7, "n_replicates": 3,
  "temperature": 0.7, "max_new_tokens": 8192
}
```

Response: `predicted_lfc` for the requested genes present in the decoder's
vocabulary, `replicates`, `ranked_genes`, `gene_overlap`, raw `responses`, and
`provenance`. The API refuses a prediction when fewer than
`NATURAX_CELLGEMMA_MIN_GENE_OVERLAP` (default 50) requested genes overlap; the
reversal score itself needs ≥10 signature genes and raises otherwise.

## Prompt rules the API enforces

- Small molecule: canonical SMILES **and** a concentration are required.
  `Drug name:` / `Drug SMILES:` / `Concentration: <n> uM`, in that order.
- Otherwise a knockdown requires `target` plus an entry in `kg_sentences.json`.
- If neither exists the request is rejected (422 at submission when no target
  and no SMILES; 422 from the service if the target has no KG sentence).
  NATURA-X does not invent a SMILES string or a target description.

SMILES can be supplied in a dataset manifest (`perturbations[].smiles`) or a
`smiles`/`canonical_smiles` column in cell metadata; it is stored in
`Perturbation.meta["smiles"]` and shown by the dataset detail endpoint. The
synthetic demo has no SMILES, so real jobs on it are refused.

## Hardware and runtime

- bf16 needs ≈18 GB VRAM; the model card recommends a 24 GB GPU.
- 4-bit (`NATURAX_CELLGEMMA_DTYPE=4bit`) requires
  `NATURAX_CELLGEMMA_ALLOW_4BIT=1` and is explicitly unbenchmarked upstream;
  do not compare 4-bit results with bf16 baselines.
- Sampling is `do_sample=True, temperature=0.7`; runs are **not deterministic**.
  Replicates are the unit of stability, and `replicate_agreement` is reported.
- Replicate `i` seeds both the CPU and CUDA generators with `seed + i`:
  `torch.manual_seed` **and** `torch.cuda.manual_seed_all`, so the documented
  replicate seeds actually control GPU sampling rather than only CPU-side
  randomness. `provenance.generation.seeding` lists the seed applied to each
  replicate and whether CUDA seeding happened. Seeding does not make GPU
  sampling bit-reproducible across batch shapes, kernels or hardware revisions;
  replicate agreement is still the reported stability measure.
- `max_new_tokens` is capped at 8192 (the benchmark setting); prompt +
  completion must fit the 16K context.
- Load time is minutes; Compose gives the container a 300 s start period.

## Running on a real GPU host

```bash
export NATURAX_MODEL_DIR=/srv/naturax-models
export NATURAX_INFERENCE_SERVICE_TOKEN=$(openssl rand -hex 32)
docker compose --profile gpu build inference
docker compose --profile gpu up -d inference
curl -s localhost:8100/health | jq
```

Acceptance checks before quoting any real prediction:

1. `/health` reports `ready: true` with the expected GPU and decoder digests.
2. One known drug produces `+GENE`/`-GENE` tokens; `gene_overlap.n_returned`
   is recorded and above the configured minimum.
3. Three replicates are produced and `replicate_agreement` is stored.
4. The prediction's provenance contains the pinned checkpoint/decoder revisions,
   prompt hash and generation parameters.
5. Compare against the official notebook on the notebook's own example before
   trusting any downstream reversal score.
