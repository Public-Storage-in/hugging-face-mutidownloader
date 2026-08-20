from __future__ import annotations

import logging
import os
import random
import shutil
import time
from pathlib import Path

import ray

from .models import DownloadConfig, DownloadResult, ManifestEntry, ResultStatus
from .storage import make_storage, sha256_file

# Hugging Face emits an unauthenticated-request warning for public repositories.
# Warnings stay out of the terminal; errors are still available in task results
# and the failure reports.
logging.disable(logging.WARNING)


@ray.remote(max_retries=0)
def download_one(
    config_data: dict,
    revision: str,
    entry_data: dict,
) -> dict:
    config = DownloadConfig.model_validate(config_data)
    entry = ManifestEntry.model_validate(entry_data)
    os.environ["HF_HUB_ETAG_TIMEOUT"] = str(int(config.connect_timeout_seconds))
    os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] = str(int(config.download_timeout_seconds))
    token = token_from_environment()
    started = time.monotonic()
    storage = make_storage(config.storage)
    if storage.is_complete(entry, verify_checksum=config.verify_sha256):
        return DownloadResult(
            path=entry.path,
            status=ResultStatus.SKIPPED,
            size=entry.size,
            elapsed_seconds=time.monotonic() - started,
        ).model_dump(mode="json")

    work_dir = config.temp_dir / revision / f"{ray.get_runtime_context().get_task_id()}"
    work_dir.mkdir(parents=True, exist_ok=True)
    attempts = 0
    last_error: Exception | None = None
    try:
        # Import after setting HF_* variables because huggingface_hub reads
        # timeout constants during module import.
        from huggingface_hub import hf_hub_download

        for attempts in range(1, config.max_attempts + 1):
            try:
                local_path = Path(
                    hf_hub_download(
                        repo_id=config.repo.repo_id,
                        repo_type=config.repo.repo_type,
                        filename=entry.path,
                        revision=revision,
                        token=token,
                        local_dir=work_dir,
                        force_download=attempts > 1,
                    )
                )
                actual_size = local_path.stat().st_size
                if actual_size != entry.size:
                    raise OSError(
                        f"size mismatch for {entry.path}: expected {entry.size}, got {actual_size}"
                    )
                checksum = sha256_file(local_path) if config.verify_sha256 else None
                if entry.lfs_sha256 and checksum and checksum != entry.lfs_sha256:
                    raise OSError(f"sha256 mismatch for {entry.path}")
                storage.commit(local_path, entry, checksum)
                if not storage.is_complete(
                    entry, verify_checksum=config.verify_sha256
                ):
                    raise OSError(f"post-commit verification failed for {entry.path}")
                return DownloadResult(
                    path=entry.path,
                    status=ResultStatus.SUCCEEDED,
                    size=entry.size,
                    checksum=checksum,
                    attempts=attempts,
                    elapsed_seconds=time.monotonic() - started,
                ).model_dump(mode="json")
            except Exception as error:  # noqa: BLE001
                last_error = error
                if attempts < config.max_attempts:
                    delay = config.base_backoff_seconds * (2 ** (attempts - 1))
                    time.sleep(delay + random.uniform(0, delay * 0.25))
        return DownloadResult(
            path=entry.path,
            status=ResultStatus.FAILED,
            size=entry.size,
            attempts=attempts,
            error=f"{type(last_error).__name__}: {last_error}",
            elapsed_seconds=time.monotonic() - started,
        ).model_dump(mode="json")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def token_from_environment() -> str | None:
    return os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN")
