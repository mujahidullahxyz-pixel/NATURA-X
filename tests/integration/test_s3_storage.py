"""S3 object storage backend, executed against a local S3 emulator (moto).

The emulator is a real HTTP S3 endpoint served by ``moto.server``, so boto3
performs real signed requests, uploads and downloads. It proves the backend's
code paths run; it does not prove behaviour against AWS S3, Cloudflare R2 or
MinIO, which is called out in ``docs/validation/nx-001-cloud-test-report.md``.
"""

from __future__ import annotations

import time
import urllib.request
import uuid
from pathlib import Path

import pytest

moto_server = pytest.importorskip(
    "moto.server",
    reason="S3 execution tests need moto: pip install 'moto[server]>=5.0'",
)


@pytest.fixture(scope="module")
def s3_endpoint():
    server = moto_server.ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    endpoint = f"http://{host}:{port}"
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            urllib.request.urlopen(endpoint, timeout=2).read()
            break
        except OSError:
            time.sleep(0.1)
    else:  # pragma: no cover - emulator never answered
        server.stop()
        raise RuntimeError("moto S3 emulator did not start")
    yield endpoint
    server.stop()


def _backend(monkeypatch, endpoint: str, prefix: str = "naturax"):
    import boto3

    from naturax_api import storage as storage_module

    bucket = f"naturax-tests-{uuid.uuid4().hex[:12]}"
    monkeypatch.setattr(storage_module, "S3_BUCKET", bucket)
    monkeypatch.setattr(storage_module, "S3_PREFIX", prefix)
    monkeypatch.setattr(storage_module, "S3_REGION", "us-east-1")
    monkeypatch.setattr(storage_module, "S3_ENDPOINT_URL", endpoint)
    monkeypatch.setattr(storage_module, "S3_ACCESS_KEY_ID", "test-key")
    monkeypatch.setattr(storage_module, "S3_SECRET_ACCESS_KEY", "test-secret")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
    )
    client.create_bucket(Bucket=bucket)
    return storage_module.S3Storage(), client, bucket, storage_module


def _keys(client, bucket: str) -> list[str]:
    response = client.list_objects_v2(Bucket=bucket)
    return [item["Key"] for item in response.get("Contents", [])]


def test_s3_put_fetch_delete_roundtrip(monkeypatch, tmp_path: Path, s3_endpoint):
    storage, client, bucket, _ = _backend(monkeypatch, s3_endpoint)
    source = tmp_path / "expression.csv"
    source.write_bytes(b"gene,cell\nTP53,1.0\n")

    key = storage.put_file(source, "datasets/abc.csv")
    assert key == "datasets/abc.csv"
    assert _keys(client, bucket) == ["naturax/datasets/abc.csv"]
    assert source.exists(), "put_file must upload, never consume the source"

    fetched = storage.fetch(key)
    assert fetched.read_bytes() == b"gene,cell\nTP53,1.0\n"

    storage.delete(key)
    assert _keys(client, bucket) == []


def test_s3_healthcheck_probe_roundtrip(monkeypatch, s3_endpoint):
    """The readiness probe must really write, read and remove an S3 object."""
    storage, client, bucket, storage_module = _backend(monkeypatch, s3_endpoint)
    monkeypatch.setattr(storage_module, "_backend", storage)

    result = storage_module.storage_healthcheck()

    assert result["backend"] == "s3"
    assert result["bucket"] == bucket
    assert result["prefix"] == "naturax"
    assert result["writable"] is True
    assert _keys(client, bucket) == [], "healthcheck must delete its probe object"


def test_s3_fetch_missing_object_propagates_error(monkeypatch, s3_endpoint):
    from botocore.exceptions import ClientError

    storage, _, _, _ = _backend(monkeypatch, s3_endpoint)
    with pytest.raises(ClientError):
        storage.fetch(f"missing-{uuid.uuid4().hex}.csv")


def test_s3_prefix_is_optional(monkeypatch, tmp_path: Path, s3_endpoint):
    storage, client, bucket, _ = _backend(monkeypatch, s3_endpoint, prefix="")
    source = tmp_path / "sig.json"
    source.write_text("{}", encoding="utf-8")

    storage.put_file(source, "signatures/sig.json")
    assert "signatures/sig.json" in _keys(client, bucket)
