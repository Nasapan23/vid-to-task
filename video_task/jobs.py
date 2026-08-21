from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import Settings
from .models import JobMode, JobStatus
from .pipeline import process
from .store import JobStore

LOG = logging.getLogger(__name__)


class JobRunner:
    def __init__(self, store: JobStore, settings: Settings) -> None:
        self.store, self.settings = store, settings
        self.pool = ThreadPoolExecutor(max_workers=settings.max_workers, thread_name_prefix="video-job")

    def submit(self, job_id: str, source: Path, output_dir: Path, mode: JobMode) -> None:
        self.pool.submit(self._run, job_id, source, output_dir, mode)

    def retry(self, job_id: str, output_dir: Path) -> None:
        record = self.store.get(job_id)
        if record.status is not JobStatus.FAILED:
            raise ValueError("Only failed jobs can be retried.")
        source = next(output_dir.glob("source.*"), None)
        if source is None:
            raise ValueError("The original upload is no longer available.")
        self.store.reset_for_retry(job_id)
        self.pool.submit(self._run, job_id, source, output_dir, record.mode)

    def _run(self, job_id: str, source: Path, output_dir: Path, mode: JobMode) -> None:
        self.store.update(job_id, status=JobStatus.RUNNING, stage="starting", progress=1, message="Starting")
        try:
            outputs = process(source, output_dir, self.settings, lambda stage, progress, message: self.store.update(job_id, stage=stage, progress=progress, message=message), mode)
            self.store.update(job_id, status=JobStatus.SUCCEEDED, stage="complete", progress=100, message="Ready", outputs=outputs)
        except Exception as exc:
            LOG.exception("Job %s failed", job_id)
            self.store.update(job_id, status=JobStatus.FAILED, stage="failed", message="Processing stopped", error=str(exc)[:2000])
