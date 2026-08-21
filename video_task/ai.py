from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from openai import APIConnectionError, APIError, APITimeoutError, OpenAI, RateLimitError
from pydantic import ValidationError

from .errors import ProcessingError
from .models import TaskEntry, TaskList, TimedSegment, TimedWord, Transcript

T = TypeVar("T")


def client() -> OpenAI:
    if not os.getenv("OPENAI_API_KEY"):
        raise ProcessingError("OPENAI_API_KEY is not set. Add it to .env and restart the server.")
    return OpenAI()


def retry(operation: Callable[[], T], label: str) -> T:
    for attempt in range(4):
        try:
            return operation()
        except (APIConnectionError, APITimeoutError, RateLimitError) as exc:
            if attempt == 3:
                raise ProcessingError(f"{label} failed after retries: {exc}") from exc
            time.sleep(2**attempt)
        except APIError as exc:
            raise ProcessingError(f"{label} failed: {exc}") from exc
    raise AssertionError("unreachable")


def response_dict(response: Any) -> dict[str, Any]:
    if hasattr(response, "model_dump"):
        return response.model_dump(mode="json")
    if hasattr(response, "to_dict"):
        return response.to_dict()
    if isinstance(response, dict):
        return response
    raise ProcessingError("OpenAI returned an unsupported transcription response.")


def transcribe(chunks: list[tuple[Path, float]], duration: float, report: Callable[[str], None]) -> tuple[Transcript, dict[str, Any]]:
    api, words, segments, raw, text_parts, language = client(), [], [], [], [], None
    for index, (chunk, offset) in enumerate(chunks, 1):
        report(f"Transcribing part {index} of {len(chunks)}")
        def submit() -> Any:
            with chunk.open("rb") as audio_file:
                return api.audio.transcriptions.create(model="whisper-1", file=audio_file, response_format="verbose_json", timestamp_granularities=["word"])
        payload = response_dict(retry(submit, f"Transcribing {chunk.name}"))
        raw.append({"file": chunk.name, "offset_seconds": offset, "response": payload})
        language = language or payload.get("language")
        text_parts.append(str(payload.get("text") or "").strip())
        for item in payload.get("words") or []:
            try:
                words.append(TimedWord(word=str(item["word"]), start=float(item["start"]) + offset, end=float(item["end"]) + offset))
            except (KeyError, TypeError, ValueError, ValidationError):
                continue
        for item in payload.get("segments") or []:
            try:
                segments.append(TimedSegment(text=str(item["text"]).strip(), start=float(item["start"]) + offset, end=float(item["end"]) + offset))
            except (KeyError, TypeError, ValueError, ValidationError):
                continue
    transcript = Transcript(language=language, duration=duration, text="\n".join(part for part in text_parts if part), words=sorted(words, key=lambda item: item.start), segments=sorted(segments, key=lambda item: item.start))
    return transcript, {"chunks": raw, "merged": transcript.model_dump(mode="json")}


def timestamp(seconds: float) -> str:
    hours, remain = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(remain, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def words_to_text(words: list[TimedWord]) -> str:
    value = ""
    for item in words:
        token = item.word.strip()
        if token:
            value += token if not value or token[0] in ".,!?;:%)]}”’" else " " + token
    return value


def transcript_markdown(transcript: Transcript) -> str:
    if not transcript.words:
        return "\n\n".join(f"[{timestamp(item.start)}] {item.text}" for item in transcript.segments) + "\n"
    groups: list[list[TimedWord]] = [[transcript.words[0]]]
    for word in transcript.words[1:]:
        current, text = groups[-1], words_to_text(groups[-1])
        gap = word.start - current[-1].end
        if gap >= 1.15 or (gap >= 0.45 and text.endswith((".", "!", "?"))) or (len(current) >= 85 and text.endswith((".", "!", "?"))):
            groups.append([word])
        else:
            current.append(word)
    return "\n\n".join(f"[{timestamp(group[0].start)}] {words_to_text(group)}" for group in groups) + "\n"


def transcript_plain_text(transcript: Transcript) -> str:
    """Render readable transcript paragraphs without generated timestamps."""
    if not transcript.words:
        paragraphs = [item.text.strip() for item in transcript.segments if item.text.strip()]
        if not paragraphs and transcript.text.strip():
            paragraphs = [transcript.text.strip()]
        return "\n\n".join(paragraphs) + "\n"
    groups: list[list[TimedWord]] = [[transcript.words[0]]]
    for word in transcript.words[1:]:
        current, text = groups[-1], words_to_text(groups[-1])
        gap = word.start - current[-1].end
        if gap >= 1.15 or (gap >= 0.45 and text.endswith((".", "!", "?"))) or (len(current) >= 85 and text.endswith((".", "!", "?"))):
            groups.append([word])
        else:
            current.append(word)
    return "\n\n".join(words_to_text(group) for group in groups) + "\n"


def generate_tasks(transcript: Transcript, model: str) -> TaskList:
    prompt = "\n".join([
        "Analyze this timestamped transcript and preserve its source language.",
        "Extract only explicit or strongly implied action items. Do not invent commitments, owners, deadlines, or technical details. Merge duplicate tasks and sort lists by first timestamp.",
        "Every action item, decision, and open question needs exact start/end seconds, concise title, completion criteria, source-grounded context, and a short exact supporting quote. Set unstated action owner, deadline, and dependencies_or_blockers to null. Do not convert speculation into a task.",
        "Transcript:", transcript_markdown(transcript),
    ])
    def submit() -> Any:
        return client().responses.create(model=model, input=prompt, text={"format": {"type": "json_schema", "name": "timestamped_task_list", "strict": True, "schema": TaskList.model_json_schema()}})
    try:
        return TaskList.model_validate_json(retry(submit, "Generating task list").output_text)
    except (ValidationError, AttributeError) as exc:
        raise ProcessingError("Task-list response did not match the expected structured schema.") from exc


def render_tasks(tasks: TaskList) -> str:
    def entry(item: TaskEntry, action: bool) -> str:
        lines = [f"### {item.title}", f"Source: [{timestamp(item.start)}–{timestamp(max(item.start, item.end))}] — “{item.supporting_quote.replace(chr(10), ' ')}”"]
        if action:
            lines.append(f"Owner: {item.owner or 'Unassigned'}")
        if item.deadline:
            lines.append(f"Deadline: {item.deadline}")
        lines.extend([f"Completion criteria: {item.completion_criteria}", f"Context: {item.context}"])
        if item.dependencies_or_blockers:
            lines.append(f"Dependencies/blockers: {item.dependencies_or_blockers}")
        return "\n".join(lines)
    sections = [("Action items", tasks.action_items, True), ("Decisions", tasks.decisions, False), ("Open questions", tasks.open_questions, False)]
    return "\n\n".join(f"## {title}\n\n" + ("\n\n".join(entry(item, action) for item in sorted(entries, key=lambda value: value.start)) or "None.") for title, entries, action in sections) + "\n"


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
