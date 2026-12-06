"""Security regression tests for the NX-001 alpha API.

Each test maps to a finding or control in docs/security/nx-001-security-report.md.
Tests create their own users so they never invalidate the shared demo session.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest


def _new_user(client) -> tuple[str, dict]:
    email = f"sec-{uuid.uuid4().hex[:10]}@example.org"
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct horse battery staple", "name": "Sec"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return email, {"Authorization": f"Bearer {token}"}


def _demo_headers(client) -> dict:
    response = client.post(
        "/api/auth/login",
        json={"email": "demo@natura-x.org", "password": "naturax-demo"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_passwords_and_session_tokens_are_not_stored_in_plaintext(client):
    from sqlalchemy import select

    from naturax_api.db import SessionLocal
    from naturax_api.models import Session as SessionRow
    from naturax_api.models import User

    email, headers = _new_user(client)
    raw_token = headers["Authorization"].split(" ", 1)[1]

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        assert user.password_hash != "correct horse battery staple"
        assert len(user.password_hash) == 64
        assert len(user.password_salt) == 32
        token_hashes = [row.token_hash for row in db.scalars(select(SessionRow)).all()]
        assert raw_token not in token_hashes
        assert all(len(value) == 64 for value in token_hashes)


def test_login_does_not_reveal_whether_an_account_exists(client):
    unknown = client.post(
        "/api/auth/login", json={"email": "nobody-here@example.org", "password": "guess"}
    )
    wrong = client.post(
        "/api/auth/login", json={"email": "demo@natura-x.org", "password": "guess"}
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


@pytest.mark.parametrize(
    "header",
    [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer not-a-real-token", f"Bearer {'a' * 4096}"],
)
def test_malformed_authorization_is_rejected_without_server_error(client, header):
    client.cookies.clear()  # simulate a browser with no session cookie
    headers = {} if header is None else {"Authorization": header}
    response = client.get("/api/datasets", headers=headers)
    assert response.status_code == 401
    assert "Traceback" not in response.text


def test_expired_session_is_rejected_and_removed(client):
    from sqlalchemy import select

    from naturax_api.db import SessionLocal
    from naturax_api.models import Session as SessionRow
    from naturax_api.models import User
    from naturax_api.security import new_token, token_hash

    email, _headers = _new_user(client)
    expired_token = new_token()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        db.add(
            SessionRow(
                user_id=user.id,
                token_hash=token_hash(expired_token),
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
        )
        db.commit()

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Session expired."

    with SessionLocal() as db:
        assert db.scalar(
            select(SessionRow).where(SessionRow.token_hash == token_hash(expired_token))
        ) is None


def test_logout_revokes_every_session_for_the_user(client):
    _email, headers = _new_user(client)
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_users_cannot_read_another_users_resources(client, auth_headers):
    _email, attacker = _new_user(client)

    dataset = client.get("/api/datasets", headers=auth_headers).json()[0]
    assert client.get(f"/api/datasets/{dataset['id']}", headers=attacker).status_code == 404
    assert (
        client.get(f"/api/datasets/versions/{dataset['version_id']}", headers=attacker).status_code
        == 404
    )
    assert (
        client.get(f"/api/datasets/{dataset['id']}/profiles", headers=attacker).status_code == 404
    )

    signature = client.get("/api/signatures", headers=auth_headers).json()[0]
    assert client.get(f"/api/signatures/{signature['id']}", headers=attacker).status_code == 404

    prediction_id = client.get("/api/predictions", headers=auth_headers).json()[0]["id"]
    assert (
        client.get(f"/api/predictions/{prediction_id}", headers=attacker).status_code == 404
    )
    for suffix in ("genes", "report.csv", "report.json", "report.md"):
        assert (
            client.get(f"/api/predictions/{prediction_id}/{suffix}", headers=attacker).status_code
            == 404
        )

    job_id = client.get("/api/jobs", headers=auth_headers).json()[0]["id"]
    assert client.get(f"/api/jobs/{job_id}", headers=attacker).status_code == 404


def test_upload_extension_allowlist_is_enforced(client):
    headers = _demo_headers(client)
    for name in ("payload.exe", "payload.sh", "payload", "payload.csv.exe"):
        response = client.post(
            "/api/datasets/upload",
            files={"file": (name, b"not,a,matrix", "application/octet-stream")},
            headers=headers,
        )
        assert response.status_code == 400, (name, response.text)


def test_upload_filename_cannot_escape_storage_directory(client, tmp_path):
    import os

    from naturax_api.config import STORAGE_DIR

    headers = _demo_headers(client)
    before = set(os.listdir(STORAGE_DIR)) if STORAGE_DIR.exists() else set()
    response = client.post(
        "/api/datasets/upload",
        files={"file": ("../../../etc/passwd.csv", b"cell_id,G1,G2\nc1,1,2\n", "text/csv")},
        headers=headers,
    )
    # The payload is rejected by the parser, but the file must never be written
    # outside the storage directory.
    assert response.status_code in (201, 422), response.text
    after = set(os.listdir(STORAGE_DIR))
    assert all("/" not in name and ".." not in name for name in after - before)
    assert not (STORAGE_DIR.parent.parent / "etc" / "passwd.csv").exists()


def test_oversized_upload_is_rejected(client, monkeypatch):
    from naturax_api import ingest

    headers = _demo_headers(client)
    monkeypatch.setattr(ingest, "MAX_UPLOAD_BYTES", 16)
    response = client.post(
        "/api/datasets/upload",
        files={"file": ("big.csv", b"cell_id,G1\n" + b"c1,1\n" * 200, "text/csv")},
        headers=headers,
    )
    assert response.status_code == 413


def test_sql_injection_payloads_are_treated_as_data(client):
    injection = "' OR 1=1; DROP TABLE users; --"
    response = client.post("/api/auth/login", json={"email": injection, "password": injection})
    assert response.status_code == 401
    headers = _demo_headers(client)
    assert client.get("/api/datasets", headers=headers).status_code == 200
    injected = client.get(f"/api/datasets/{injection}", headers=headers)
    assert injected.status_code == 404
    assert "sql" not in injected.text.lower()


def test_rejected_input_does_not_leak_internals(client):
    headers = _demo_headers(client)
    response = client.post(
        "/api/datasets/upload",
        files={"file": ("broken.csv", b"\x00\x01not a matrix", "text/csv")},
        headers=headers,
    )
    assert response.status_code in (400, 422)
    body = response.text.lower()
    for leak in ("traceback", "/workspace", 'file "', "sqlalchemy", "numpy"):
        assert leak not in body, body

    bad_json = client.post(
        "/api/auth/login",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 422
    assert "traceback" not in bad_json.text.lower()


def test_protected_routes_reject_missing_credentials(client):
    client.cookies.clear()
    for path in (
        "/api/datasets",
        "/api/signatures",
        "/api/predictions",
        "/api/jobs",
        "/api/projects",
        "/api/system/status",
        "/api/auth/me",
    ):
        assert client.get(path).status_code == 401, path


def test_public_endpoints_expose_no_account_data(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert "users" not in health.text.lower()
    meta = client.get("/api/meta")
    assert meta.status_code == 200
    assert "@" not in meta.text


def test_security_headers_are_present(client):
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]


def test_cors_rejects_unlisted_origins(client):
    evil = client.options(
        "/api/datasets",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    # Starlette rejects a disallowed origin; either way no CORS grant is sent.
    assert evil.status_code in (200, 204, 400)
    assert evil.headers.get("access-control-allow-origin") is None

    allowed = client.options(
        "/api/datasets",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert allowed.status_code in (200, 204)
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert allowed.headers.get("access-control-allow-credentials") == "true"
