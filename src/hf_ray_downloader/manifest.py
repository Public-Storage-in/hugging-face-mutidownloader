from __future__ import annotations

import fnmatch
from datetime import UTC, datetime

from huggingface_hub import HfApi

from .models import DownloadConfig, Manifest, ManifestEntry


def _matches(path: str, include: list[str], exclude: list[str]) -> bool:
    included = not include or any(fnmatch.fnmatch(path, pattern) for pattern in include)
    excluded = any(fnmatch.fnmatch(path, pattern) for pattern in exclude)
    return included and not excluded


def build_manifest(config: DownloadConfig, token: str | None = None) -> Manifest:
    api = HfApi(token=token)
    info = api.repo_info(
        repo_id=config.repo.repo_id,
        repo_type=config.repo.repo_type,
        revision=config.repo.revision,
        files_metadata=True,
    )
    entries: list[ManifestEntry] = []
    siblings = getattr(info, "siblings", None) or []
    for sibling in siblings:
        path = sibling.rfilename
        if not _matches(path, config.repo.include, config.repo.exclude):
            continue
        lfs = getattr(sibling, "lfs", None)
        entries.append(
            ManifestEntry(
                path=path,
                size=int(getattr(sibling, "size", 0) or 0),
                blob_id=getattr(sibling, "blob_id", None),
                lfs_sha256=(
                    lfs.get("sha256")
                    if isinstance(lfs, dict)
                    else getattr(lfs, "sha256", None)
                ),
            )
        )
    entries.sort(key=lambda item: (-item.size, item.path))
    resolved_revision = getattr(info, "sha", None)
    if not resolved_revision:
        raise RuntimeError(f"Hub did not return a revision SHA for {config.repo.repo_id}")
    return Manifest(
        repo_id=config.repo.repo_id,
        repo_type=config.repo.repo_type,
        requested_revision=config.repo.revision,
        resolved_revision=resolved_revision,
        created_at=datetime.now(UTC).isoformat(),
        entries=entries,
    )
