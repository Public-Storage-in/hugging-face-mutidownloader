from pathlib import Path

from hf_ray_downloader.models import ManifestEntry, StorageConfig, StorageType
from hf_ray_downloader.storage import LocalStorage, sha256_file


def test_local_storage_commit_is_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"hello")
    storage = LocalStorage(StorageConfig(type=StorageType.LOCAL, root=str(tmp_path / "out")))
    entry = ManifestEntry(path="nested/file.bin", size=5)

    assert not storage.is_complete(entry)
    storage.commit(source, entry, None)
    assert storage.is_complete(entry)
    assert (tmp_path / "out/nested/file.bin").read_bytes() == b"hello"


def test_local_storage_checksum_rejects_same_size_corruption(tmp_path: Path) -> None:
    target = tmp_path / "out" / "file.bin"
    target.parent.mkdir()
    target.write_bytes(b"jello")
    storage = LocalStorage(StorageConfig(type=StorageType.LOCAL, root=str(tmp_path / "out")))
    entry = ManifestEntry(
        path="file.bin",
        size=5,
        lfs_sha256="2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
    )

    assert not storage.is_complete(entry, verify_checksum=True)


def test_sha256_file(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"hello")
    assert sha256_file(path) == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
