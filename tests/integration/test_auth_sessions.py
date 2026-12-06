"""Cookie session and CSRF tests (finding F-3 remediation)."""

from __future__ import annotations

import uuid

from naturax_api.config import CSRF_COOKIE, SESSION_COOKIE

DEMO = {"email": "demo@natura-x.org", "password": "naturax-demo"}


def _cookie_login(client) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json=DEMO)
    assert response.status_code == 200, response.text


def test_login_sets_httponly_session_and_readable_csrf_cookie(client):
    client.cookies.clear()
    response = client.post("/api/auth/login", json=DEMO)
    assert response.status_code == 200
    raw = response.headers.get_list("set-cookie")
    session = next(c for c in raw if c.startswith(f"{SESSION_COOKIE}="))
    csrf = next(c for c in raw if c.startswith(f"{CSRF_COOKIE}="))
    assert "HttpOnly" in session
    assert "HttpOnly" not in csrf
    assert "SameSite=lax" in session
    assert client.cookies.get(SESSION_COOKIE)
    assert client.get("/api/datasets").status_code == 200


def test_cookie_mutations_require_csrf_header(client):
    _cookie_login(client)
    payload = {"name": "CSRF check", "description": "", "disease_area": "cancer"}
    rejected = client.post("/api/projects", json=payload)
    assert rejected.status_code == 403
    assert "CSRF" in rejected.json()["detail"]

    csrf = client.cookies.get(CSRF_COOKIE)
    accepted = client.post("/api/projects", json=payload, headers={"X-CSRF-Token": csrf})
    assert accepted.status_code == 200, accepted.text


def test_bearer_tokens_do_not_require_csrf(client):
    client.cookies.clear()
    token = client.post("/api/auth/login", json=DEMO).json()["token"]
    response = client.post(
        "/api/projects",
        json={"name": "Bearer client", "description": "", "disease_area": "cancer"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200


def test_logout_revokes_the_session_and_clears_cookies(client):
    # Use a throwaway account: logout revokes every session for the user, so
    # logging out the shared demo account would invalidate other tests' tokens.
    client.cookies.clear()
    registration = client.post(
        "/api/auth/register",
        json={
            "email": f"logout-{uuid.uuid4().hex[:8]}@example.org",
            "password": "correct horse battery staple",
            "name": "Logout",
        },
    )
    assert registration.status_code == 200, registration.text
    csrf = client.cookies.get(CSRF_COOKIE)
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert not client.cookies.get(SESSION_COOKIE)
