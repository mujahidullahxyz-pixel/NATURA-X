"""FastAPI wrapper around the CellGemma runtime.

This service is the only place the official checkpoint is loaded. It is kept
separate from the research API so GPU memory, model loading and long generation
times never sit inside an ordinary web request handler.

Run locally (GPU host):

    uvicorn cellgemma_service.app:app --host 0.0.0.0 --port 8100
"""

from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .runtime import CellGemmaRuntime, PredictRequest, RequestRejected, RuntimeNotReady

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("naturax.inference")


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime = CellGemmaRuntime()
    app.state.runtime = runtime
    try:
        runtime.initialize()
        logger.info("CellGemma loaded: %s", runtime.checkpoint)
    except RuntimeNotReady as exc:
        # Start unhealthy rather than crash-looping, so /health can explain why.
        logger.error("CellGemma not ready: %s", "; ".join(exc.blockers))
    except Exception as exc:  # noqa: BLE001
        runtime.load_error = f"{type(exc).__name__}: {exc}"
        logger.exception("CellGemma initialisation failed")
    yield
    runtime.model = None


app = FastAPI(title="NATURA-X CellGemma inference service", version="0.1.0", lifespan=lifespan)


def get_runtime(request: Request) -> CellGemmaRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="Inference runtime is not initialised.")
    return runtime


def require_token(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("NATURAX_INFERENCE_SERVICE_TOKEN", "")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="NATURAX_INFERENCE_SERVICE_TOKEN is not set on the inference service.",
        )
    if not authorization or not hmac.compare_digest(authorization, f"Bearer {expected}"):
        raise HTTPException(status_code=401, detail="Invalid inference service token.")


class PerturbationIn(BaseModel):
    name: str = ""
    target: str | None = None
    smiles: str | None = None
    dose: float | None = None
    dose_unit: str | None = None
    timepoint_h: float | None = None
    cell_line: str | None = None
    population: str | None = None


class PredictIn(BaseModel):
    genes: list[str] = Field(min_length=1, max_length=30000)
    perturbation: PerturbationIn
    decoder: str = "tahoe"
    seed: int = 0
    n_replicates: int = Field(default=3, ge=1, le=5)
    temperature: float = Field(default=0.7, gt=0, le=2)
    max_new_tokens: int = Field(default=8192, ge=1, le=8192)


@app.get("/health")
def health(runtime: CellGemmaRuntime = Depends(get_runtime)):
    status = runtime.status()
    return {
        "status": "ready" if status.ready else "not_ready",
        "ready": status.ready,
        "blockers": status.blockers,
        "gpu": status.gpu,
        "model": status.model,
        "decoder": status.decoder,
    }


@app.get("/health/ready")
def readiness(runtime: CellGemmaRuntime = Depends(get_runtime)):
    status = runtime.status()
    if not status.ready:
        raise HTTPException(
            status_code=503,
            detail={"ready": False, "blockers": status.blockers},
        )
    return {"ready": True, "model": status.model, "gpu": status.gpu}


@app.get("/v1/provenance", dependencies=[Depends(require_token)])
def provenance(runtime: CellGemmaRuntime = Depends(get_runtime)):
    status = runtime.status()
    if not status.ready:
        raise HTTPException(status_code=503, detail={"blockers": status.blockers})
    return {"model": status.model, "decoder": status.decoder, "gpu": status.gpu}


@app.post("/v1/predict", dependencies=[Depends(require_token)])
def predict(payload: PredictIn, runtime: CellGemmaRuntime = Depends(get_runtime)):
    request = PredictRequest(
        genes=payload.genes,
        perturbation=payload.perturbation.model_dump(),
        decoder=payload.decoder,
        seed=payload.seed,
        n_replicates=payload.n_replicates,
        temperature=payload.temperature,
        max_new_tokens=payload.max_new_tokens,
    )
    try:
        return runtime.predict(request)
    except RuntimeNotReady as exc:
        raise HTTPException(status_code=503, detail={"blockers": exc.blockers}) from exc
    except RequestRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
