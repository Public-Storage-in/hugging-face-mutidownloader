from pathlib import Path

from hf_ray_downloader.models import DownloadResult, Manifest, ManifestEntry, ResultStatus
from hf_ray_downloader.orchestrator import format_duration, write_reports
from hf_ray_downloader.state import StateStore


def test_state_resume(tmp_path: Path) -> None:
    manifest = Manifest(
        repo_id="org/data",
        repo_type="dataset",
        requested_revision="main",
        resolved_revision="commit",
        created_at="2026-01-01T00:00:00Z",
        entries=[ManifestEntry(path="a", size=1)],
    )
    store = StateStore(tmp_path / "state.db")
    store.record(
        "commit",
        DownloadResult(path="a", status=ResultStatus.SUCCEEDED, size=1),
    )
    assert store.completed_paths(manifest) == {"a"}
    store.close()


def test_write_reports_groups_failures(tmp_path: Path) -> None:
    manifest = Manifest(
        repo_id="org/data",
        repo_type="dataset",
        requested_revision="main",
        resolved_revision="commit",
        created_at="2026-01-01T00:00:00Z",
        entries=[
            ManifestEntry(path="ok", size=1),
            ManifestEntry(path="bad-a", size=2),
            ManifestEntry(path="bad-b", size=3),
        ],
    )
    summary = {"failed": 2, "succeeded": 0, "skipped": 1}
    files = write_reports(
        tmp_path / "reports",
        manifest,
        [
            DownloadResult(path="ok", status=ResultStatus.SKIPPED, size=1),
            DownloadResult(
                path="bad-a",
                status=ResultStatus.FAILED,
                size=2,
                error="TimeoutError: timed out",
            ),
            DownloadResult(
                path="bad-b",
                status=ResultStatus.FAILED,
                size=3,
                error="TimeoutError: timed out",
            ),
        ],
        summary,
    )

    assert set(files) == {
        "success_list",
        "failed_list",
        "failure_reasons",
        "summary",
    }
    assert len((tmp_path / "reports/success-list.json").read_text()) > 0
    assert '"count": 2' in (
        tmp_path / "reports/failure-reasons.json"
    ).read_text()


def test_format_duration() -> None:
    assert format_duration(0) == "0s"
    assert format_duration(65) == "1m05s"
    assert format_duration(3661) == "1h01m01s"
