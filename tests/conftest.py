"""Test configuration: isolated database and storage per test session."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="naturax-tests-"))
os.environ.setdefault("NATURAX_DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}")
os.environ.setdefault("NATURAX_STORAGE_DIR", str(_TMP / "storage"))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from naturax_api.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def demo_token(client) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": "demo@natura-x.org", "password": "naturax-demo"},
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


@pytest.fixture(scope="session")
def auth_headers(demo_token) -> dict:
    return {"Authorization": f"Bearer {demo_token}"}
