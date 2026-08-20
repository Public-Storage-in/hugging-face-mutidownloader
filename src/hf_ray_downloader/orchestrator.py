from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections import Counter
from pathlib import Path

import ray

from .models import DownloadConfig, DownloadResult, Manifest, ResultStatus
from .state import StateStore
from .worker import download_one

logging.disable(logging.WARNING)


def format_duration(seconds: float) -> str:
    total_seconds = max(0, int(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{seconds:02d}s"
    if minutes:
        return f"{minutes}m{seconds:02d}s"
    return f"{seconds}s"


def render_progress(
    completed: int,
    total: int,
    successful: int,
    failed: int,
    started_at: float,
) -> None:
    elapsed = time.monotonic() - started_at
    ratio = completed / total if total else 1.0
    if completed:
        remaining = elapsed * (total - completed) / completed
        eta = format_duration(remaining)
    else:
        eta = "--"
    line = (
        f"\r进度 {completed}/{total} ({ratio:.1%}) | "
        f"成功 {successful} | 失败 {failed} | "
        f"已耗时 {format_duration(elapsed)} | 预计剩余 {eta}"
    )
    sys.stdout.write(line)
    sys.stdout.flush()


def save_manifest(manifest: Manifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(path)


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate_json(path.read_text(encoding="utf-8"))


def write_reports(
    report_dir: Path,
    manifest: Manifest,
    results: list[DownloadResult],
    summary: dict,
) -> dict[str, str]:
    report_dir.mkdir(parents=True, exist_ok=True)
    successful_results = [
        item
        for item in results
        if item.status in {ResultStatus.SUCCEEDED, ResultStatus.SKIPPED}
    ]
    failed_results = [
        item for item in results if item.status == ResultStatus.FAILED
    ]
    successful = [
        item.model_dump(mode="json")
        for item in successful_results
    ]
    failed = [
        item.model_dump(mode="json")
        for item in failed_results
    ]
    reason_groups: dict[str, dict] = {}
    for item in failed_results:
        reason = item.error or "unknown error"
        group = reason_groups.setdefault(
            reason,
            {"reason": reason, "count": 0, "paths": []},
        )
        group["count"] += 1
        group["paths"].append(item.path)

    report_files = {
        "success_list": str(report_dir / "success-list.json"),
        "failed_list": str(report_dir / "failed-list.json"),
        "failure_reasons": str(report_dir / "failure-reasons.json"),
        "summary": str(report_dir / "summary.json"),
    }
    reports = {
        "success_list": successful,
        "failed_list": failed,
        "failure_reasons": sorted(
            reason_groups.values(),
            key=lambda item: (-item["count"], item["reason"]),
        ),
        "summary": {
            **summary,
            "repo_id": manifest.repo_id,
            "repo_type": manifest.repo_type,
            "requested_revision": manifest.requested_revision,
            "report_files": report_files,
        },
    }
    filenames = {
        "success_list": "success-list.json",
        "failed_list": "failed-list.json",
        "failure_reasons": "failure-reasons.json",
        "summary": "summary.json",
    }
    for key, filename in filenames.items():
        target = report_dir / filename
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(
            json.dumps(reports[key], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
    return report_files


def run_download(config: DownloadConfig, manifest: Manifest) -> dict:
    ray_address = os.getenv("RAY_ADDRESS")
    ray.init(
        address=ray_address or None,
        ignore_reinit_error=True,
        log_to_driver=True,
    )
    state = StateStore(config.state_db)
    completed = state.completed_paths(manifest)
    # The object store is the source of truth. A checkpoint can outlive a
    # deleted object, so every entry must reach a worker, which will HEAD the
    # target and skip it without downloading when it is still present.
    pending_entries = manifest.entries
    in_flight: dict[ray.ObjectRef, str] = {}
    results: list[DownloadResult] = []
    iterator = iter(pending_entries)
    config_data = config.model_dump(mode="json")
    progress_started_at = time.monotonic()
    render_progress(0, len(manifest.entries), 0, 0, progress_started_at)

    def submit_next() -> bool:
        try:
            entry = next(iterator)
        except StopIteration:
            return False
        ref = download_one.options(
            num_cpus=config.task_cpus,
            memory=config.task_memory_bytes,
        ).remote(config_data, manifest.resolved_revision, entry.model_dump(mode="json"))
        in_flight[ref] = entry.path
        return True

    for _ in range(min(config.max_in_flight, len(pending_entries))):
        submit_next()

    try:
        while in_flight:
            ready, _ = ray.wait(list(in_flight), num_returns=1)
            ref = ready[0]
            path = in_flight.pop(ref)
            try:
                result = DownloadResult.model_validate(ray.get(ref))
            except Exception as error:  # noqa: BLE001
                entry = next(item for item in manifest.entries if item.path == path)
                result = DownloadResult(
                    path=path,
                    status=ResultStatus.FAILED,
                    size=entry.size,
                    error=f"RayTaskError: {error}",
                )
            state.record(manifest.resolved_revision, result)
            results.append(result)
            successful = sum(
                item.status in {ResultStatus.SUCCEEDED, ResultStatus.SKIPPED}
                for item in results
            )
            failed = sum(item.status == ResultStatus.FAILED for item in results)
            render_progress(
                len(results),
                len(manifest.entries),
                successful,
                failed,
                progress_started_at,
            )
            if result.status == ResultStatus.FAILED and config.fail_fast:
                for pending_ref in in_flight:
                    ray.cancel(pending_ref, force=True)
                break
            submit_next()
    finally:
        state.close()
        ray.shutdown()

    sys.stdout.write("\n")
    sys.stdout.flush()
    counts = Counter(result.status.value for result in results)
    summary = {
        "revision": manifest.resolved_revision,
        "manifest_files": len(manifest.entries),
        "previously_completed": len(completed),
        "processed": len(results),
        "succeeded": counts[ResultStatus.SUCCEEDED],
        "skipped": counts[ResultStatus.SKIPPED],
        "failed": counts[ResultStatus.FAILED],
        "bytes_processed": sum(
            item.size for item in results if item.status != ResultStatus.FAILED
        ),
    }
    report_files = write_reports(config.report_dir, manifest, results, summary)
    summary["report_files"] = report_files
    return summary
