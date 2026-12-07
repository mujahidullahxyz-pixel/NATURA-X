"""End-to-end API tests: auth, datasets, signatures, jobs, reports, isolation."""

from __future__ import annotations


def test_health_and_status(client, auth_headers):
    assert client.get("/api/health").json()["status"] == "ok"
    status = client.get("/api/system/status", headers=auth_headers).json()
    assert status["inference"]["simulated"]["available"] is True
    assert status["inference"]["cellgemma"]["available"] is False
    assert status["counts"]["datasets"] >= 1


def test_unauthenticated_requests_are_rejected(client):
    # The API now authenticates browsers with an HttpOnly cookie; a fresh
    # browser has none, so the shared TestClient jar is cleared here.
    client.cookies.clear()
    assert client.get("/api/datasets").status_code == 401
    assert client.get("/api/predictions").status_code == 401


def test_seeded_workflow(client, auth_headers):
    datasets = client.get("/api/datasets", headers=auth_headers).json()
    assert len(datasets) == 1
    dataset = datasets[0]
    assert dataset["n_cells"] > 100
    assert "resistant" in dataset["populations"]

    detail = client.get(f"/api/datasets/{dataset['id']}", headers=auth_headers).json()
    assert detail["perturbation_count"] == 5
    assert detail["provenance"]["manifest"]["source"] == "synthetic-demo"

    signatures = client.get("/api/signatures", headers=auth_headers).json()
    assert len(signatures) >= 1
    signature = signatures[0]
    assert signature["n_genes"] > 50
    assert signature["stats"]["signature"]["n_genes"] > 50

    jobs = client.get("/api/jobs", headers=auth_headers).json()
    assert len(jobs) >= 1
    seeded_job = jobs[0]
    assert seeded_job["status"] == "completed"
    assert seeded_job["prediction_id"]

    prediction = client.get(
        f"/api/predictions/{seeded_job['prediction_id']}", headers=auth_headers
    ).json()
    assert -1.0 <= prediction["reversal_score"] <= 1.0
    assert prediction["backend"] == "simulated"
    assert prediction["gene_results"]
    assert prediction["pathways"]
    codes = {w["code"] for w in prediction["warnings"]}
    assert "simulated_backend" in codes
    assert "synthetic_data" in codes
    assert prediction["metrics"]["model"]["pearson"] is not None
    assert prediction["provenance"]["provenance_hash"]
    assert prediction["context"]["perturbation"] == "NX-1042"


def test_submit_new_job_and_reproducibility(client, auth_headers):
    dataset = client.get("/api/datasets", headers=auth_headers).json()[0]
    detail = client.get(f"/api/datasets/{dataset['id']}", headers=auth_headers).json()
    signature = client.get("/api/signatures", headers=auth_headers).json()[0]
    perturbation = next(p for p in detail["perturbations"] if p["name"] == "NX-1042")

    body = {
        "dataset_version_id": dataset["version_id"],
        "signature_id": signature["id"],
        "perturbation_id": perturbation["id"],
        "backend": "simulated",
        "seed": 7,
    }
    first = client.post("/api/jobs?run_inline=true", json=body, headers=auth_headers)
    assert first.status_code == 201, first.text
    second = client.post("/api/jobs?run_inline=true", json=body, headers=auth_headers)
    assert second.status_code == 201

    first_prediction = client.get(
        f"/api/predictions/{first.json()['prediction_id']}", headers=auth_headers
    ).json()
    second_prediction = client.get(
        f"/api/predictions/{second.json()['prediction_id']}", headers=auth_headers
    ).json()
    assert first_prediction["reversal_score"] == second_prediction["reversal_score"]
    assert first_prediction["gene_results"][0]["predicted_lfc"] == second_prediction[
        "gene_results"
    ][0]["predicted_lfc"]

    csv_report = client.get(
        f"/api/predictions/{first_prediction['id']}/report.csv", headers=auth_headers
    )
    assert csv_report.status_code == 200
    assert "predicted_lfc" in csv_report.text

    markdown = client.get(
        f"/api/predictions/{first_prediction['id']}/report.md", headers=auth_headers
    )
    assert markdown.status_code == 200
    assert "computational research outputs" in markdown.text
    assert "Provenance hash" in markdown.text

    payload = client.get(
        f"/api/predictions/{first_prediction['id']}/report.json", headers=auth_headers
    ).json()
    assert payload["context"]["perturbation"] == "NX-1042"
    assert payload["genes"][0]["gene"]


def test_cellgemma_backend_is_refused_not_faked(client, auth_headers):
    dataset = client.get("/api/datasets", headers=auth_headers).json()[0]
    detail = client.get(f"/api/datasets/{dataset['id']}", headers=auth_headers).json()
    signature = client.get("/api/signatures", headers=auth_headers).json()[0]
    perturbation = detail["perturbations"][0]
    response = client.post(
        "/api/jobs",
        json={
            "dataset_version_id": dataset["version_id"],
            "signature_id": signature["id"],
            "perturbation_id": perturbation["id"],
            "backend": "cellgemma",
            "seed": 1,
        },
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert "not configured" in response.json()["detail"].lower()


def test_signature_can_be_recomputed(client, auth_headers):
    dataset = client.get("/api/datasets", headers=auth_headers).json()[0]
    response = client.post(
        "/api/signatures",
        json={
            "dataset_version_id": dataset["version_id"],
            "name": "Recomputed resistant signature",
            "case_population": "resistant",
            "control_population": "parental",
            "padj_threshold": 0.1,
            "lfc_threshold": 0.5,
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    signature = response.json()
    assert signature["n_genes"] > 50
    de = client.get(f"/api/signatures/{signature['id']}", headers=auth_headers).json()
    assert de["de_genes"]
    assert de["method"].startswith("Welch")


def test_upload_validation_and_profiles(client, auth_headers):
    header = "cell_id," + ",".join(f"G{i}" for i in range(20))
    rows = [header]
    for cell in range(12):
        rows.append(f"c{cell}," + ",".join(str((cell + i) % 7) for i in range(20)))
    payload = "\n".join(rows).encode()
    response = client.post(
        "/api/datasets/upload",
        files={"file": ("tiny.csv", payload, "text/csv")},
        data={"name": "Tiny upload", "source": "upload"},
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    dataset = response.json()
    assert dataset["n_cells"] == 12
    assert dataset["n_genes"] == 20
    profiles = client.get(
        f"/api/datasets/{dataset['id']}/profiles", headers=auth_headers
    )
    assert profiles.status_code == 200
    assert len(profiles.json()["genes"]) == 20

    bad = client.post(
        "/api/datasets/upload",
        files={"file": ("bad.xlsx", b"not an expression file", "application/octet-stream")},
        data={"name": "Bad"},
        headers=auth_headers,
    )
    assert bad.status_code == 400


def test_tenant_isolation(client):
    email = "other@example.org"
    registration = client.post(
        "/api/auth/register",
        json={"email": email, "password": "another-pass-123", "name": "Other"},
    )
    assert registration.status_code == 200, registration.text
    token = registration.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/datasets", headers=headers).json() == []
    assert client.get("/api/predictions", headers=headers).json() == []

    demo_dataset = client.get(
        "/api/datasets",
        headers={"Authorization": "Bearer " + _demo_token(client)},
    ).json()[0]
    assert client.get(f"/api/datasets/{demo_dataset['id']}", headers=headers).status_code == 404


def test_dense_h5ad_upload_discovers_plain_string_obs(client, auth_headers, tmp_path):
    """Regression: dense X and plain string obs columns must survive ingestion.

    A dense H5AD stores X as an HDF5 Dataset, which has no ``keys()``, and its
    obs columns as plain datasets rather than numpy arrays. Both cases used to
    either raise (``'Dataset' object has no attribute 'keys'``) or be silently
    dropped, which lost the population and perturbation metadata.
    """
    import h5py
    import numpy as np

    n_cells, n_genes = 12, 20
    rng = np.random.default_rng(7)
    matrix = rng.integers(0, 10, size=(n_cells, n_genes)).astype("float32")
    populations = np.array(["parental"] * 4 + ["resistant"] * 8, dtype="S")
    perturbations = np.array(["vehicle"] * 6 + ["NX-TEST"] * 6, dtype="S")
    doses = np.array([np.nan] * 6 + [2.5] * 6, dtype="float64")

    path = tmp_path / "dense.h5ad"
    with h5py.File(path, "w") as handle:
        handle.create_dataset("X", data=matrix)
        var = handle.create_group("var")
        var.create_dataset(
            "_index", data=np.array([f"G{i}" for i in range(n_genes)], dtype="S")
        )
        obs = handle.create_group("obs")
        obs.create_dataset(
            "_index", data=np.array([f"cell{i}" for i in range(n_cells)], dtype="S")
        )
        obs.create_dataset("population", data=populations)
        obs.create_dataset("perturbation", data=perturbations)
        obs.create_dataset("dose_uM", data=doses)

    with open(path, "rb") as payload:
        response = client.post(
            "/api/datasets/upload",
            files={"file": ("dense.h5ad", payload, "application/x-hdf5")},
            data={"name": "Dense H5AD", "source": "upload"},
            headers=auth_headers,
        )

    assert response.status_code == 201, response.text
    dataset = response.json()
    assert (dataset["n_cells"], dataset["n_genes"]) == (n_cells, n_genes)
    assert dataset["populations"] == ["parental", "resistant"]
    assert dataset["perturbation_count"] == 1
    perturbation = dataset["perturbations"][0]
    assert perturbation["name"] == "NX-TEST"
    assert perturbation["dose"] == 2.5
    assert "_index" not in dataset["provenance"]["metadata_columns"]


def _demo_token(client) -> str:
    return client.post(
        "/api/auth/login",
        json={"email": "demo@natura-x.org", "password": "naturax-demo"},
    ).json()["token"]
