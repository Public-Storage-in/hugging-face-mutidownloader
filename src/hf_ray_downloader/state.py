from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import DownloadResult, Manifest, ResultStatus


class StateStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS files (
              revision TEXT NOT NULL,
              path TEXT NOT NULL,
              size INTEGER NOT NULL,
              status TEXT NOT NULL,
              checksum TEXT,
              attempts INTEGER NOT NULL,
              error TEXT,
              elapsed_seconds REAL NOT NULL,
              updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (revision, path)
            )
            """
        )
        self.connection.commit()

    def record(self, revision: str, result: DownloadResult) -> None:
        self.connection.execute(
            """
            INSERT INTO files(revision,path,size,status,checksum,attempts,error,elapsed_seconds)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(revision,path) DO UPDATE SET
              size=excluded.size,status=excluded.status,checksum=excluded.checksum,
              attempts=excluded.attempts,error=excluded.error,
              elapsed_seconds=excluded.elapsed_seconds,updated_at=CURRENT_TIMESTAMP
            """,
            (
                revision,
                result.path,
                result.size,
                result.status.value,
                result.checksum,
                result.attempts,
                result.error,
                result.elapsed_seconds,
            ),
        )
        self.connection.commit()

    def completed_paths(self, manifest: Manifest) -> set[str]:
        rows = self.connection.execute(
            "SELECT path FROM files WHERE revision=? AND status IN (?, ?)",
            (manifest.resolved_revision, ResultStatus.SUCCEEDED, ResultStatus.SKIPPED),
        ).fetchall()
        return {row[0] for row in rows}

    def close(self) -> None:
        self.connection.close()
