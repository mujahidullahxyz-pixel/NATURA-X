"""Migration ownership: the API migrates (under a lock), the worker only waits."""

from __future__ import annotations

import os
import subprocess
import sys
import threading

from naturax_api.migrations_runner import current_revision, run_migrations

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _python(code: str, tmp_path, extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({"PYTHONPATH": f"{ROOT}/services/api:{ROOT}"})
    env.update(
        {
            "NATURAX_DATABASE_URL": f"sqlite:///{tmp_path / 'fresh.db'}",
            "NATURAX_STORAGE_DIR": str(tmp_path / "storage"),
            "NATURAX_SEED_DEMO": "0",
            "NATURAX_EMBEDDED_WORKER": "0",
        }
    )
    env.update(extra or {})
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_worker_waits_for_schema_instead_of_migrating(tmp_path):
    result = _python(
        "import naturax_api.worker as w; print(w.ensure_schema(timeout=0.5))",
        tmp_path,
        {"NATURAX_AUTO_MIGRATE": "1"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"
    # The worker must not have applied Alembic itself.
    assert not (tmp_path / "fresh.db").exists() or not _has_table(
        tmp_path / "fresh.db", "alembic_version"
    )


def _has_table(path, name: str) -> bool:
    import sqlite3

    connection = sqlite3.connect(path)
    try:
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        return row is not None
    finally:
        connection.close()


def test_concurrent_migration_runs_are_serialised(client):
    errors: list[BaseException] = []

    def _migrate():
        try:
            run_migrations()
        except BaseException as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=_migrate) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not any(thread.is_alive() for thread in threads)
    assert not errors, errors
    assert current_revision() is not None
