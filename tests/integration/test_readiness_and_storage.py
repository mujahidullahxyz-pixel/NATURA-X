"""Readiness endpoint and object-storage backend tests."""

from __future__ import annotations

from pathlib import Path

from naturax_api.storage import LocalStorage


def test_readiness_reports_database_storage_and_migrations(client):
    response = client.get("/api/health/ready")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    checks = body["checks"]
    from naturax_api.db import database_label

    assert checks["database"]["ok"] is True
    assert checks["database"]["backend"] == database_label()
    assert checks["storage"]["ok"] is True
    assert checks["migrations"]["revision"]
    assert "workers" in checks


def test_local_storage_put_fetch_delete(tmp_path: Path):
    storage = LocalStorage(root=tmp_path)
    source = tmp_path / "source.bin"
    source.write_bytes(b"expression-matrix")
    key = storage.put_file(source, "datasets/abc.csv")
    assert key == "datasets/abc.csv"
    assert storage.fetch(key).read_bytes() == b"expression-matrix"
    assert source.exists(), "put_file must copy, never consume the source"
    storage.delete(key)
    assert not (tmp_path / key).exists()


def test_local_storage_rejects_missing_objects(tmp_path: Path):
    storage = LocalStorage(root=tmp_path)
    try:
        storage.fetch("does-not-exist.csv")
    except FileNotFoundError as exc:
        assert "not found" in str(exc).lower()
    else:  # pragma: no cover - explicit failure if no exception
        raise AssertionError("missing object must raise FileNotFoundError")
