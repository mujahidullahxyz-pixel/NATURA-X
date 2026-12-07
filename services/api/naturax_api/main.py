"""NATURA-X FastAPI application."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import (
    ALLOWED_ORIGINS,
    API_TITLE,
    API_VERSION,
    AUTO_MIGRATE,
    EMBEDDED_WORKER,
    SEED_DEMO,
    ensure_dirs,
)
from .db import SessionLocal, database_label
from .migrations_runner import current_revision, run_migrations, schema_is_managed
from .routes import auth, datasets, jobs, predictions, projects, signatures, system
from .seed import seed_demo
from .storage import storage_healthcheck
from .worker import active_workers, recover_stale_jobs, start_worker, stop_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("naturax")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    if AUTO_MIGRATE and schema_is_managed():
        run_migrations()
    else:
        logger.warning(
            "Automatic migrations are disabled; expecting an already-migrated schema"
        )
    recover_stale_jobs()
    if SEED_DEMO:
        db = SessionLocal()
        try:
            seed_demo(db)
        except Exception:  # noqa: BLE001 - seeding is best-effort, never blocks startup
            logger.exception("Demo seeding failed")
            db.rollback()
        finally:
            db.close()
    else:
        logger.info("Demo seeding disabled (NATURAX_SEED_DEMO=0)")
    if EMBEDDED_WORKER:
        start_worker()
    logger.info("NATURA-X API %s ready (database=%s)", API_VERSION, database_label())
    try:
        yield
    finally:
        stop_worker()


app = FastAPI(title=API_TITLE, version=API_VERSION, lifespan=lifespan)

_wildcard = "*" in ALLOWED_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=not _wildcard,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Content-Disposition", "Retry-After"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    request_id = uuid.uuid4().hex
    logger.exception("Unhandled error on %s %s (request %s)", request.method, request.url.path, request_id)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error. Quote the request id when reporting this.",
            "request_id": request_id,
        },
    )


for module in (auth, projects, datasets, signatures, jobs, predictions, system):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    """Liveness: the process answers HTTP."""
    return {"status": "ok", "version": API_VERSION}


@app.get("/api/health/ready")
def readiness():
    """Readiness: database, migrations, object storage and job workers."""
    checks: dict = {}
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"ok": True, "backend": database_label()}
    except Exception as exc:  # noqa: BLE001
        checks["database"] = {"ok": False, "backend": database_label(), "error": type(exc).__name__}
    finally:
        db.close()

    try:
        storage = storage_healthcheck()
        checks["storage"] = {"ok": bool(storage.get("writable")), **storage}
    except Exception as exc:  # noqa: BLE001
        checks["storage"] = {"ok": False, "error": type(exc).__name__}

    try:
        workers = active_workers()
    except Exception:  # noqa: BLE001
        workers = []
    checks["workers"] = {
        "ok": bool(workers),
        "count": len(workers),
        "active": workers,
        "embedded": EMBEDDED_WORKER,
    }
    checks["migrations"] = {"revision": current_revision()}

    ok = bool(checks["database"]["ok"] and checks["storage"]["ok"])
    body = {"status": "ok" if ok else "degraded", "version": API_VERSION, "checks": checks}
    if not ok:
        raise HTTPException(status_code=503, detail=body)
    return body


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


# Keep a stable reference for tests and tooling that import the app factory.
def create_app() -> FastAPI:
    return app


__all__ = ["app", "create_app"]
