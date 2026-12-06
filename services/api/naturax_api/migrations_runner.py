"""Alembic migration runner used at application and worker startup."""

from __future__ import annotations

import logging
from pathlib import Path

from .config import DATABASE_URL, ROOT

logger = logging.getLogger("naturax.migrations")

ALEMBIC_INI = ROOT / "alembic.ini"
MIGRATIONS_DIR = ROOT / "migrations"


def alembic_config():
    from alembic.config import Config

    if not ALEMBIC_INI.exists() or not MIGRATIONS_DIR.exists():
        raise FileNotFoundError("Alembic configuration is missing from the deployment image.")
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    # ConfigParser interpolation: escape percent signs in URLs/passwords.
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    return config


def run_migrations() -> None:
    from alembic import command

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
