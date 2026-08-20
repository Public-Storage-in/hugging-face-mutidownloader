from __future__ import annotations

import hashlib
import os
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from .models import ManifestEntry, StorageConfig, StorageType


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


class Storage(ABC):
    @abstractmethod
    def is_complete(self, entry: ManifestEntry, verify_checksum: bool = False) -> bool: ...

    @abstractmethod
    def commit(self, source: Path, entry: ManifestEntry, checksum: str | None) -> None: ...


class LocalStorage(Storage):
    def __init__(self, config: StorageConfig):
        self.root = Path(config.root).expanduser().resolve()

    def target(self, entry: ManifestEntry) -> Path:
        return self.root / entry.path

    def is_complete(self, entry: ManifestEntry, verify_checksum: bool = False) -> bool:
        target = self.target(entry)
        if not target.is_file() or target.stat().st_size != entry.size:
            return False
        if verify_checksum and entry.lfs_sha256:
            return sha256_file(target) == entry.lfs_sha256
        return True

    def commit(self, source: Path, entry: ManifestEntry, checksum: str | None) -> None:
        target = self.target(entry)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{os.getpid()}.partial")
        shutil.copyfile(source, temporary)
        os.replace(temporary, target)


class S3Storage(Storage):
    def __init__(self, config: StorageConfig):
        self.bucket = config.bucket or ""
        self.prefix = config.prefix.strip("/")
        access_key = os.getenv("TOS_ACCESS_KEY") or os.getenv("AWS_ACCESS_KEY_ID")
        secret_key = os.getenv("TOS_SECRET_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY")
        session_token = os.getenv("TOS_SESSION_TOKEN") or os.getenv(
            "AWS_SESSION_TOKEN"
        )
        self.client = boto3.client(
            "s3",
            endpoint_url=config.endpoint_url,
            region_name=config.region,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            aws_session_token=session_token,
            config=BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "virtual"},
            ),
        )
        self.transfer_config = TransferConfig(
            multipart_threshold=64 * 1024 * 1024,
            multipart_chunksize=64 * 1024 * 1024,
            max_concurrency=4,
            use_threads=True,
        )

    def key(self, entry: ManifestEntry) -> str:
        return "/".join(part for part in (self.prefix, entry.path) if part)

    def is_complete(self, entry: ManifestEntry, verify_checksum: bool = False) -> bool:
        try:
            response = self.client.head_object(Bucket=self.bucket, Key=self.key(entry))
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise
        if int(response["ContentLength"]) != entry.size:
            return False
        if verify_checksum and entry.lfs_sha256:
            metadata = response.get("Metadata", {})
            return metadata.get("sha256") == entry.lfs_sha256
        return True

    def commit(self, source: Path, entry: ManifestEntry, checksum: str | None) -> None:
        metadata = {
            "hf-path": entry.path,
            "hf-size": str(entry.size),
        }
        if checksum:
            metadata["sha256"] = checksum
        self.client.upload_file(
            str(source),
            self.bucket,
            self.key(entry),
            ExtraArgs={"Metadata": metadata},
            Config=self.transfer_config,
        )


def make_storage(config: StorageConfig) -> Storage:
    if config.type == StorageType.LOCAL:
        return LocalStorage(config)
    if config.type == StorageType.S3:
        return S3Storage(config)
    raise ValueError(f"Unsupported storage type: {config.type}")
