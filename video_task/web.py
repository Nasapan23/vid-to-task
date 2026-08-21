from __future__ import annotations

import logging
import re
import shutil
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from .config import Settings
from .jobs import JobRunner
from .models import JobMode, JobView
from .store import JobStore

LOG = logging.getLogger(__name__)
SETTINGS = Settings.load()
STORE = JobStore(SETTINGS.data_dir / "jobs.sqlite3")
RUNNER = JobRunner(STORE, SETTINGS)
APP = FastAPI(title="Video to Task", version="1.0.0")
CHUNK = 1024 * 1024


def job_dir(job_id: str) -> Path:
    return SETTINGS.data_dir / "jobs" / job_id


def public_job(job: JobView, request: Request) -> dict[str, object]:
    data = job.model_dump(mode="json")
    data["downloads"] = [{"name": name, "url": str(request.url_for("download", job_id=job.id, filename=name))} for name in job.outputs]
    return data


@APP.get("/", response_class=HTMLResponse)
def home() -> str:
    return (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


@APP.get("/static/{filename}")
def static(filename: str) -> FileResponse:
    allowed = {"app.css", "app.js"}
    if filename not in allowed:
        raise HTTPException(404)
    return FileResponse(Path(__file__).parent / "static" / filename)


@APP.get("/api/jobs")
def jobs(request: Request) -> list[dict[str, object]]:
    return [public_job(job, request) for job in STORE.list()]


@APP.get("/api/jobs/{job_id}")
def job(job_id: str, request: Request) -> dict[str, object]:
    try:
        return public_job(STORE.get(job_id), request)
    except KeyError as exc:
        raise HTTPException(404, "Job not found") from exc


@APP.post("/api/jobs", status_code=202)
async def create_job(request: Request, file: UploadFile = File(...), mode: JobMode = Form(JobMode.VIDEO_TASKS)) -> dict[str, object]:
    name = Path(file.filename or "upload.bin").name
    if not name or name == ".":
        raise HTTPException(400, "Choose a valid file.")
    job_id = str(uuid.uuid4())
    directory = job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / f"source{Path(name).suffix.lower()[:16]}"
    written = 0
    try:
        with source.open("wb") as output:
            while block := await file.read(CHUNK):
                written += len(block)
                if written > SETTINGS.max_upload_bytes:
                    raise HTTPException(413, f"File exceeds the {SETTINGS.max_upload_bytes // 1024 // 1024} MB limit.")
                output.write(block)
    except HTTPException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    finally:
        await file.close()
    record = STORE.create(job_id, name, written, mode)
    RUNNER.submit(job_id, source, directory, mode)
    return public_job(record, request)


@APP.post("/api/jobs/{job_id}/retry", status_code=202)
def retry_job(job_id: str, request: Request) -> dict[str, object]:
    try:
        RUNNER.retry(job_id, job_dir(job_id))
        return public_job(STORE.get(job_id), request)
    except KeyError as exc:
        raise HTTPException(404, "Job not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@APP.get("/api/jobs/{job_id}/files/{filename}", name="download")
def download(job_id: str, filename: str) -> FileResponse:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
        raise HTTPException(404)
    try:
        record = STORE.get(job_id)
    except KeyError as exc:
        raise HTTPException(404) from exc
    if filename not in record.outputs:
        raise HTTPException(404)
    path = job_dir(job_id) / filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, filename=filename)


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    SETTINGS.data_dir.mkdir(parents=True, exist_ok=True)
    uvicorn.run(APP, host="127.0.0.1", port=8000, log_level="info")
