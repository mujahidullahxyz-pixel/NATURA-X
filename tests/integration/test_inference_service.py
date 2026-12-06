"""The GPU inference service must refuse to serve without its real prerequisites.

This host has no CUDA device and no torch install, so the honest outcome is a
reachable, unhealthy service with explicit blockers and no predictions.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from cellgemma_service.app import app
from cellgemma_service.decoder import load_decoder

PREDICT_BODY = {
    "genes": ["A", "B", "C"],
    "perturbation": {"name": "DrugX", "smiles": "CCO", "dose": 1.0},
    "decoder": "tahoe",
}


def test_health_reports_blockers_without_gpu(monkeypatch):
    monkeypatch.setenv("NATURAX_INFERENCE_SERVICE_TOKEN", "test-token")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["ready"] is False
        assert body["blockers"], "a not-ready service must explain why"
        assert any(
            "PyTorch" in blocker or "CUDA" in blocker for blocker in body["blockers"]
        ), body["blockers"]
        assert client.get("/health/ready").status_code == 503


def test_predict_requires_service_token(monkeypatch):
    monkeypatch.setenv("NATURAX_INFERENCE_SERVICE_TOKEN", "test-token")
    with TestClient(app) as client:
        assert client.post("/v1/predict", json=PREDICT_BODY).status_code == 401
        assert (
            client.post(
                "/v1/predict",
                json=PREDICT_BODY,
                headers={"Authorization": "Bearer wrong"},
            ).status_code
            == 401
        )


def test_predict_returns_503_with_blockers_instead_of_fake_output(monkeypatch):
    monkeypatch.setenv("NATURAX_INFERENCE_SERVICE_TOKEN", "test-token")
    with TestClient(app) as client:
        response = client.post(
            "/v1/predict",
            json=PREDICT_BODY,
            headers={"Authorization": "Bearer test-token"},
        )
        assert response.status_code == 503
        detail = response.json()["detail"]
        assert detail["blockers"]
        assert "predicted_lfc" not in response.text


def test_decoder_loader_reports_missing_assets(tmp_path):
    with pytest.raises(FileNotFoundError, match="missing"):
        load_decoder(tmp_path / "does-not-exist")
