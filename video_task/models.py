from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class JobMode(StrEnum):
    VIDEO_TASKS = "video_tasks"
    AUDIO_TRANSCRIPT = "audio_transcript"


class JobView(BaseModel):
    id: str
    source_name: str
    source_size: int
    mode: JobMode = JobMode.VIDEO_TASKS
    status: JobStatus
    stage: str
    progress: int = Field(ge=0, le=100)
    message: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str
    outputs: list[str] = Field(default_factory=list)


class TimedWord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    word: str
    start: float = Field(ge=0)
    end: float = Field(ge=0)


class TimedSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str | None = None
    duration: float = Field(ge=0)
    text: str
    words: list[TimedWord] = Field(default_factory=list)
    segments: list[TimedSegment] = Field(default_factory=list)


class TaskEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    owner: str | None
    deadline: str | None
    completion_criteria: str = Field(min_length=1)
    context: str = Field(min_length=1)
    dependencies_or_blockers: str | None
    supporting_quote: str = Field(min_length=1)


class TaskList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_items: list[TaskEntry]
    decisions: list[TaskEntry]
    open_questions: list[TaskEntry]


class MediaInfo(BaseModel):
    path: str
    duration_seconds: float
    format_name: str | None
    size_bytes: int
    streams: list[dict[str, Any]]
