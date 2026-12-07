"""CPU-only tests for the real CellGemma client.

The GPU itself is not available here; these tests exercise the client contract
(authentication, payload, parsing, overlap gating and failure modes) against a
fake HTTP transport. They do not claim the model was run.
"""

from __future__ import annotations

import json

import httpx
import pytest

from science.inference import (
    CellGemmaNotConfigured,
    CellGemmaServiceError,
    PerturbationSpec,
    RemoteCellGemmaAdapter,
    get_adapter,
)

GENES = [f"GENE{i}" for i in range(60)]
SMILES = "Cc1[nH]c2ccccc2c1CCNCc1ccc(/C=C/C(=O)NO)cc1"


def _prediction(genes: list[str]) -> dict:
    return {
        "backend": "cellgemma",
        "model": {
            "name": "google/cellgemma-e4b",
            "checkpoint": "google/cellgemma-e4b",
            "revision": "abc123",
            "dtype": "bfloat16",
            "decoder": "tahoe",
        },
        "predicted_lfc": {g: 0.05 * (i + 1) for i, g in enumerate(genes)},
        "replicates": [
            {g: 0.04 * (i + 1) for i, g in enumerate(genes)},
            {g: 0.06 * (i + 1) for i, g in enumerate(genes)},
        ],
        "gene_overlap": {"n_requested": len(genes), "n_returned": len(genes), "n_missing": 0},
        "provenance": {"prompt_sha256": "deadbeef", "model": {"revision": "abc123"}},
    }


def test_payload_carries_smiles_dose_and_decoder():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer secret-token"
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=_prediction(GENES))

    adapter = RemoteCellGemmaAdapter(
        base_url="http://inference:8100",
        token="secret-token",
        decoder="tahoe",
        transport=httpx.MockTransport(handler),
    )
    spec = PerturbationSpec(
        name="Panobinostat",
        dose=0.5,
        dose_unit="uM",
        cell_line="MCF7",
        metadata={"smiles": SMILES},
    )
    result = adapter.predict(GENES, {}, spec, seed=11)

    assert seen["decoder"] == "tahoe"
    assert seen["perturbation"]["smiles"] == SMILES
    assert seen["perturbation"]["dose"] == 0.5
    assert seen["genes"] == GENES
    assert seen["seed"] == 11
    assert result.backend == "cellgemma"
    assert len(result.predicted_lfc) == len(GENES)
    assert result.diagnostics["provenance"]["prompt_sha256"] == "deadbeef"


def test_cellgemma_backend_factory_returns_the_remote_client(monkeypatch):
    monkeypatch.delenv("NATURAX_INFERENCE_SERVICE_URL", raising=False)
    adapter = get_adapter("cellgemma")
    assert isinstance(adapter, RemoteCellGemmaAdapter)
    assert adapter.configured() is False


def test_adapter_requires_configuration():
    adapter = RemoteCellGemmaAdapter(base_url="", token="")
    assert adapter.configured() is False
    with pytest.raises(CellGemmaNotConfigured):
        adapter.predict(GENES, {}, PerturbationSpec(name="x"), seed=0)


def test_low_gene_overlap_is_refused():
    def handler(_request: httpx.Request) -> httpx.Response:
        payload = _prediction(GENES)
        payload["predicted_lfc"] = {"GENE0": 0.1, "GENE1": 0.2}
        return httpx.Response(200, json=payload)

    adapter = RemoteCellGemmaAdapter(
        base_url="http://inference:8100",
        token="t",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(CellGemmaServiceError, match="overlap"):
        adapter.predict(GENES, {}, PerturbationSpec(name="x"), seed=0)


def test_service_error_body_is_surfaced_without_fake_output():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            json={"detail": {"blockers": ["No CUDA device is visible."]}},
        )

    adapter = RemoteCellGemmaAdapter(
        base_url="http://inference:8100",
        token="t",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(CellGemmaServiceError, match="CUDA"):
        adapter.predict(GENES, {}, PerturbationSpec(name="x"), seed=0)


def test_unreachable_service_is_reported_as_an_error():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    adapter = RemoteCellGemmaAdapter(
        base_url="http://inference:8100",
        token="t",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(CellGemmaServiceError, match="ConnectError"):
        adapter.predict(GENES, {}, PerturbationSpec(name="x"), seed=0)


def test_health_reports_unreachable_without_raising():
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    adapter = RemoteCellGemmaAdapter(
        base_url="http://inference:8100",
        token="t",
        transport=httpx.MockTransport(handler),
    )
    health = adapter.health()
    assert health["reachable"] is False
    assert health["ready"] is False
