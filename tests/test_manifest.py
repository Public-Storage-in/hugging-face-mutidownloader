from hf_ray_downloader.manifest import _matches
from hf_ray_downloader.models import Manifest, ManifestEntry


def test_include_exclude_patterns() -> None:
    assert _matches("data/a.parquet", ["data/**"], ["**/*.md"])
    assert not _matches("README.md", ["data/**"], [])
    assert not _matches("data/README.md", ["data/**"], ["**/*.md"])


def test_manifest_total_bytes() -> None:
    manifest = Manifest(
        repo_id="org/data",
        repo_type="dataset",
        requested_revision="main",
        resolved_revision="abc",
        created_at="2026-01-01T00:00:00Z",
        entries=[ManifestEntry(path="a", size=2), ManifestEntry(path="b", size=3)],
    )
    assert manifest.total_bytes == 5
