import os
import secrets
from abc import ABC, abstractmethod
from pathlib import Path

DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"


class StorageAdapter(ABC):
    @abstractmethod
    def save_bytes(self, student_id: int, extension: str, data: bytes) -> str:
        """Persist raw bytes and return an opaque storage_key."""

    @abstractmethod
    def read_bytes(self, storage_key: str) -> bytes:
        """Read bytes for a given storage_key."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Delete stored object if present."""


class LocalStorageAdapter(StorageAdapter):
    def __init__(self, base_dir: Path | None = None) -> None:
        env_dir = os.getenv("LEARNMATE_UPLOAD_DIR", "").strip()
        self.base_dir = Path(env_dir) if env_dir else (base_dir or DEFAULT_UPLOAD_DIR)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, storage_key: str) -> Path:
        cleaned = storage_key.replace("\\", "/").lstrip("/")
        if ".." in Path(cleaned).parts:
            raise ValueError("Invalid storage key.")
        target = (self.base_dir / cleaned).resolve()
        base_resolved = self.base_dir.resolve()
        if target != base_resolved and base_resolved not in target.parents:
            raise ValueError("Storage path escapes base directory.")
        return target

    def save_bytes(self, student_id: int, extension: str, data: bytes) -> str:
        ext = extension.lower().lstrip(".")
        key = f"student_{int(student_id)}/{secrets.token_hex(16)}.{ext}"
        target = self._resolve_safe(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_safe(storage_key)
        if not target.exists():
            raise FileNotFoundError("Stored document blob not found.")
        return target.read_bytes()

    def delete(self, storage_key: str) -> None:
        try:
            target = self._resolve_safe(storage_key)
            if target.exists() and target.is_file():
                target.unlink()
        except ValueError:
            pass


class CloudStorageAdapter(StorageAdapter):
    """Deployment adapter stub for S3-compatible object storage."""

    def __init__(self) -> None:
        self.bucket = os.getenv("LEARNMATE_CLOUD_BUCKET", "").strip()
        self.endpoint = os.getenv("LEARNMATE_CLOUD_ENDPOINT", "").strip()
        if not self.bucket:
            raise RuntimeError(
                "Cloud storage adapter selected (LEARNMATE_STORAGE_BACKEND=cloud) "
                "but LEARNMATE_CLOUD_BUCKET is not configured."
            )

    def save_bytes(self, student_id: int, extension: str, data: bytes) -> str:
        raise NotImplementedError("Configure boto3/S3 client credentials for CloudStorageAdapter.")

    def read_bytes(self, storage_key: str) -> bytes:
        raise NotImplementedError("Configure boto3/S3 client credentials for CloudStorageAdapter.")

    def delete(self, storage_key: str) -> None:
        raise NotImplementedError("Configure boto3/S3 client credentials for CloudStorageAdapter.")


def get_storage_adapter() -> StorageAdapter:
    backend = os.getenv("LEARNMATE_STORAGE_BACKEND", "local").strip().lower()
    if backend == "cloud":
        return CloudStorageAdapter()
    return LocalStorageAdapter()
