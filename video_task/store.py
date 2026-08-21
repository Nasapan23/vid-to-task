from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .models import JobMode, JobStatus, JobView


def now() -> str:
    return datetime.now(UTC).isoformat()


class JobStore:
    def __init__(self, database: Path) -> None:
        self.database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, source_name TEXT NOT NULL, source_size INTEGER NOT NULL,
                status TEXT NOT NULL, stage TEXT NOT NULL, progress INTEGER NOT NULL,
                message TEXT, error TEXT, outputs TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
            if "mode" not in columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN mode TEXT NOT NULL DEFAULT 'video_tasks'")

    def connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def create(self, job_id: str, source_name: str, source_size: int, mode: JobMode) -> JobView:
        stamp = now()
        with self.connection() as conn:
            conn.execute(
                """INSERT INTO jobs
                (id, source_name, source_size, status, stage, progress, message, error, outputs, created_at, updated_at, mode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (job_id, source_name, source_size, JobStatus.QUEUED, "queued", 0, "Waiting for a worker", None, "[]", stamp, stamp, mode),
            )
        return self.get(job_id)

    def get(self, job_id: str) -> JobView:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        return JobView(**{**dict(row), "outputs": json.loads(row["outputs"])})

    def list(self) -> list[JobView]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
        return [JobView(**{**dict(row), "outputs": json.loads(row["outputs"])}) for row in rows]

    def update(self, job_id: str, *, status: JobStatus | None = None, stage: str | None = None, progress: int | None = None, message: str | None = None, error: str | None = None, outputs: list[str] | None = None) -> None:
        changes: dict[str, object] = {"updated_at": now()}
        for key, value in {"status": status, "stage": stage, "progress": progress, "message": message, "error": error}.items():
            if value is not None:
                changes[key] = value
        if outputs is not None:
            changes["outputs"] = json.dumps(outputs)
        fields = ", ".join(f"{name} = ?" for name in changes)
        with self.connection() as conn:
            conn.execute(f"UPDATE jobs SET {fields} WHERE id = ?", (*changes.values(), job_id))

    def reset_for_retry(self, job_id: str) -> None:
        with self.connection() as conn:
            conn.execute("UPDATE jobs SET status = ?, stage = ?, message = ?, error = NULL, updated_at = ? WHERE id = ?", (JobStatus.QUEUED, "queued", "Retrying from the latest checkpoint", now(), job_id))
