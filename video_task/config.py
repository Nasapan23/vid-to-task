from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_upload_bytes: int
    max_workers: int
    task_model: str

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv()
        return cls(
            data_dir=Path(os.getenv("VIDEO_TASK_DATA_DIR", "data")).resolve(),
            max_upload_bytes=int(os.getenv("MAX_UPLOAD_MB", "2048")) * 1024 * 1024,
            max_workers=max(1, int(os.getenv("JOB_WORKERS", "2"))),
            task_model=os.getenv("TASK_MODEL", "gpt-5.6-terra"),
        )
