"""Authentication rate-limit tests (finding F-1 remediation)."""

from __future__ import annotations

import uuid

from naturax_api.config import LOGIN_MAX_FAILURES
from naturax_api.ratelimit import login_limiter


def test_login_failures_lock_out_and_report_retry_after(client):
    client.cookies.clear()
    email = f"lockout-{uuid.uuid4().hex[:8]}@example.org"
    try:
        for _ in range(LOGIN_MAX_FAILURES):
            assert client.post(
                "/api/auth/login", json={"email": email, "password": "wrong-password"}
            ).status_code == 401

        blocked = client.post(
            "/api/auth/login", json={"email": email, "password": "wrong-password"}
        )
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1
        assert "too many" in blocked.json()["detail"].lower()

        # Correct credentials are also refused while the lockout is active.
        assert client.post("/api/auth/login", json={"email": email, "password": "right-password"}).status_code == 429
    finally:
        login_limiter.clear()


def test_successful_login_resets_the_counter(client):
    client.cookies.clear()
    login_limiter.clear()
    login_limiter.record("testclient:login:demo@natura-x.org")
    assert client.post(
        "/api/auth/login", json={"email": "demo@natura-x.org", "password": "naturax-demo"}
    ).status_code == 200
    # A fresh wrong attempt is a 401, proving the counter was reset.
    assert client.post(
        "/api/auth/login", json={"email": "demo@natura-x.org", "password": "nope"}
    ).status_code == 401
    login_limiter.clear()
