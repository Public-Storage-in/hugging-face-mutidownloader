from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field, model_validator


class StorageType(StrEnum):
    LOCAL = "local"
    S3 = "s3"


class RepoConfig(BaseModel):
    repo_id: str
    repo_type: str = "dataset"
    revision: str = "main"
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=lambda: [".gitattributes"])


class StorageConfig(BaseModel):
    type: StorageType
    root: str = ""
    bucket: str | None = None
    prefix: str = ""
    endpoint_url: str | None = None
    region: str | None = None

    @model_validator(mode="after")
    def validate_target(self) -> StorageConfig:
        if self.type == StorageType.LOCAL and not self.root:
            raise ValueError("storage.root is required for local storage")
        if self.type == StorageType.S3 and not self.bucket:
            raise ValueError("storage.bucket is required for s3 storage")
        return self


class DownloadConfig(BaseModel):
    repo: RepoConfig
    storage: StorageConfig
    state_db: Path = Path("./state/download.db")
    report_dir: Path = Path("./reports")
    temp_dir: Path = Path("/tmp/hf-ray-downloader")
    max_in_flight: int = Field(default=64, ge=1)
    task_cpus: float = Field(default=1.0, gt=0)
    task_memory_bytes: int = Field(default=1_073_741_824, ge=64 * 1024 * 1024)
    max_attempts: int = Field(default=5, ge=1, le=20)
    base_backoff_seconds: float = Field(default=2.0, gt=0)
    connect_timeout_seconds: float = Field(default=20.0, gt=0)
    download_timeout_seconds: float = Field(default=600.0, gt=0)
    verify_sha256: bool = False
    fail_fast: bool = False


class ManifestEntry(BaseModel):
    path: str
    size: int = Field(ge=0)
    blob_id: str | None = None
    lfs_sha256: str | None = None


class Manifest(BaseModel):
    repo_id: str
    repo_type: str
    requested_revision: str
    resolved_revision: str
    created_at: str
    entries: list[ManifestEntry]

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.entries)


class ResultStatus(StrEnum):
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"


class DownloadResult(BaseModel):
    path: str
    status: ResultStatus
    size: int
    checksum: str | None = None
    attempts: int = 1
    error: str | None = None
    elapsed_seconds: float = 0.0
