# Contributing

NATURA-X is a research platform. Changes that touch scientific behaviour need more than a passing
build.

## Ground rules

1. **Never conflate prediction with observation.** Every result must state its backend, dataset
   version, seed and whether an observed comparison exists.
2. **Never fabricate model output.** The official CellGemma adapter must fail loudly when its
   checkpoint, decoder or prompt builder is missing. Simulated output stays labelled simulated in
   the database, API, UI and report.
3. **Keep provenance complete.** New analysis parameters belong in the signature stats or the
   prediction provenance record, not only in memory.
4. **Do not commit restricted data or model weights.** `datasets/examples/` holds small synthetic
   files only.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/generate_example.py
.venv/bin/python -m pytest

cd apps/web && npm install && npm run build
```

## Science changes

- Add a unit test for any new metric or transformation, including an edge case (constant input,
  tiny sample, missing genes).
- Do not weaken thresholds or assertions to make a run pass. Negative results are valid results and
  should be reported.
- Changes to the disease signature must keep treated cells out of the case/control groups.
- Changes to reversal scoring must document what the score does and does not claim.

## Style

- Python: type hints on public functions, deterministic seeds, no hidden global state.
- TypeScript: strict mode, no `any` in new code, components stay client-side only where needed.
- Commit messages describe why the change was made, not only what changed.
