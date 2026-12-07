"""Alembic migration runner used at application startup.

Only the API entrypoint applies migrations. Every application of migrations is
wrapped in a database-level lock, so several API replicas (or an operator
running ``python -m naturax_api.migrate``) starting at the same time queue up
instead of racing Alembic's baseline revision. Workers never migrate: they wait
for the schema (see ``naturax_api.worker.ensure_schema``).
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
from pathlib import Path

from .config import DATABASE_URL, ROOT, VAR_DIR

logger = logging.getLogger("naturax.migrations")

ALEMBIC_INI = ROOT / "alembic.ini"
MIGRATIONS_DIR = ROOT / "migrations"

# Stable 63-bit key for PostgreSQL session advisory locks ("nx-migrat").
MIGRATION_LOCK_KEY = 0x6E785F6D69677261


def alembic_config():
    from alembic.config import Config

    if not ALEMBIC_INI.exists() or not MIGRATIONS_DIR.exists():
        raise FileNotFoundError("Alembic configuration is missing from the deployment image.")
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    # ConfigParser interpolation: escape percent signs in URLs/passwords.
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    return config


@contextlib.contextmanager
def _sqlite_migration_lock():
    """Serialise migrations between processes sharing a SQLite file."""
    try:
        import fcntl
    except ImportError:  # pragma: no cover - Windows development
        yield
        return
    digest = hashlib.sha256(DATABASE_URL.encode()).hexdigest()[:16]
    lock_path = VAR_DIR / f"migrations-{digest}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


@contextlib.contextmanager
def _postgres_migration_lock():
    """Hold a session advisory lock for the whole Alembic run."""
    from sqlalchemy import text

    from .db import engine

    connection = engine.connect()
    try:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        connection.commit()  # session-level lock survives the commit
        yield
    finally:
        try:
            connection.execute(
                text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY}
            )
            connection.commit()
        finally:
            connection.close()


@contextlib.contextmanager
def migration_lock():
    """Serialise schema changes across API replicas and operator commands."""
    from .db import engine

    backend = engine.dialect.name
    if backend == "sqlite":
        with _sqlite_migration_lock():
            yield
    elif backend == "postgresql":
        with _postgres_migration_lock():
            yield
    else:  # pragma: no cover - no other backend is supported
        yield


def run_migrations() -> None:
    from alembic import command

    with migration_lock():
        logger.info("Applying database migrations (serialised by database lock)")
        command.upgrade(alembic_config(), "head")
    logger.info("Database migrations applied")


def current_revision() -> str | None:
    from sqlalchemy import text

    from .db import SessionLocal

    db = SessionLocal()
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 - table absent means unmanaged schema
        db.rollback()
        return None
    finally:
        db.close()


def schema_is_managed() -> bool:
    return Path(ALEMBIC_INI).exists() and MIGRATIONS_DIR.exists()
