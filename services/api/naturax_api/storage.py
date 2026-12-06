"""Dataset file storage: local filesystem or S3-compatible object storage.

``DatasetVersion.file_path`` stores a storage key. The local backend maps keys
to files under ``NATURAX_STORAGE_DIR`` (absolute legacy paths still resolve);
the S3 backend uploads objects and downloads them to a scratch directory when
the scientific pipeline needs a local file handle.
"""

from __future__ import annotations

import atexit
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Protocol

from .config import (
    S3_ACCESS_KEY_ID,
    S3_BUCKET,
    S3_ENDPOINT_URL,
    S3_PREFIX,
    S3_REGION,
    S3_SECRET_ACCESS_KEY,
    STORAGE_BACKEND,
    STORAGE_DIR,
)

_scratch: Path | None = None
_scratch_lock = threading.Lock()


def _scratch_dir() -> Path:
    global _scratch
    with _scratch_lock:
        if _scratch is None:
            _scratch = Path(tempfile.mkdtemp(prefix="naturax-objects-"))
            atexit.register(shutil.rmtree, _scratch, True)
        return _scratch


class StorageBackend(Protocol):
    name: str

    def put_file(self, source: Path, key: str) -> str: ...

    def fetch(self, key: str) -> Path: ...

    def delete(self, key: str) -> None: ...

    def describe(self) -> dict: ...


class LocalStorage:
    name = "local"

    def __init__(self, root: Path = STORAGE_DIR):
        self.root = Path(root)

    def put_file(self, source: Path, key: str) -> str:
        self.root.mkdir(parents=True, exist_ok=True)
        destination = self.root / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        if Path(source).resolve() != destination.resolve():
            shutil.copy2(str(source), destination)
        return key

    def fetch(self, key: str) -> Path:
        candidate = Path(key)
        if candidate.is_absolute() and candidate.exists():
            return candidate
        path = self.root / key
        if not path.exists():
            raise FileNotFoundError(f"Stored object not found: {key}")
        return path

    def delete(self, key: str) -> None:
        candidate = Path(key)
        if candidate.is_absolute():
            target = candidate
        else:
            target = self.root / key
        target.unlink(missing_ok=True)

    def describe(self) -> dict:
        return {"backend": self.name, "root": str(self.root), "exists": self.root.exists()}


class S3Storage:
    name = "s3"

    def __init__(self) -> None:
        import boto3

        if not S3_BUCKET:
            raise RuntimeError("S3 storage requires NATURAX_S3_BUCKET.")
        session_kwargs = {}
        if S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY:
            session_kwargs = {
                "aws_access_key_id": S3_ACCESS_KEY_ID,
                "aws_secret_access_key": S3_SECRET_ACCESS_KEY,
            }
        self.bucket = S3_BUCKET
        self.prefix = S3_PREFIX.strip("/")
        self.client = boto3.client(
            "s3",
            region_name=S3_REGION or None,
            endpoint_url=S3_ENDPOINT_URL,
            **session_kwargs,
        )

    def _object_key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_file(self, source: Path, key: str) -> str:
        self.client.upload_file(str(source), self.bucket, self._object_key(key))
        return key

    def fetch(self, key: str) -> Path:
        destination = _scratch_dir() / key.replace("/", "_")
        if not destination.exists():
            self.client.download_file(self.bucket, self._object_key(key), str(destination))
        return destination

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._object_key(key))

    def describe(self) -> dict:
        return {"backend": self.name, "bucket": self.bucket, "prefix": self.prefix}


_backend: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _backend
    if _backend is None:
        _backend = S3Storage() if STORAGE_BACKEND == "s3" else LocalStorage()
    return _backend


def reset_storage() -> None:
    """Testing hook: rebuild the backend after changing configuration."""
    global _backend
    _backend = None


def storage_healthcheck() -> dict:
    """Write, read and delete a probe object to prove storage works."""
    backend = get_storage()
    key = ".healthcheck"
    path = _scratch_dir() / "healthcheck"
    path.write_text("ok", encoding="utf-8")
    try:
        backend.put_file(path, key)
        fetched = backend.fetch(key)
        value = fetched.read_text(encoding="utf-8")
    finally:
        backend.delete(key)
    return {**backend.describe(), "writable": value == "ok"}
