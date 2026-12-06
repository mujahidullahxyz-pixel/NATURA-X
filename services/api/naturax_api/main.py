"""NATURA-X FastAPI application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import API_TITLE, API_VERSION, ensure_dirs
from .db import Base, SessionLocal, engine
from .routes import auth, datasets, jobs, predictions, projects, signatures, system
from .seed import seed_demo
from .worker import recover_stale_jobs, start_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("naturax")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    Base.metadata.create_all(engine)
    recover_stale_jobs()
    db = SessionLocal()
    try:
        seed_demo(db)
    except Exception:  # noqa: BLE001 - seeding is best-effort, never blocks startup
        logger.exception("Demo seeding failed")
        db.rollback()
    finally:
        db.close()
    start_worker()
    logger.info("NATURA-X API %s ready", API_VERSION)
    yield


app = FastAPI(title=API_TITLE, version=API_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (auth, projects, datasets, signatures, jobs, predictions, system):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": API_VERSION}


@app.get("/api/meta")
def meta():
    from .config import DISCLAIMER

    return {
        "name": API_TITLE,
        "version": API_VERSION,
        "programme": "NX-001",
        "release": "Alpha",
        "disclaimer": DISCLAIMER,
    }
