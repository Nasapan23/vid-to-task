from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from .ai import generate_tasks, render_tasks, transcript_markdown, transcript_plain_text, transcribe, write_json
from .config import Settings
from .errors import ProcessingError
from .media import extract_speech_audio, probe, transcription_chunks
from .models import JobMode, Transcript


def process(source: Path, output_dir: Path, settings: Settings, update: Callable[[str, int, str], None], mode: JobMode = JobMode.VIDEO_TASKS) -> list[str]:
    raw_path = output_dir / "transcript_raw.json"
    transcript_path = output_dir / ("transcript.txt" if mode is JobMode.AUDIO_TRANSCRIPT else "transcript.md")
    if raw_path.is_file():
        update("transcription", 75, "Resuming from the saved transcript")
        try:
            transcript = Transcript.model_validate(json.loads(raw_path.read_text(encoding="utf-8"))["merged"])
        except (OSError, KeyError, ValueError) as exc:
            raise ProcessingError("The saved transcript checkpoint is invalid.") from exc
        transcript_path.write_text(render_transcript(transcript, mode), encoding="utf-8")
        return finish(transcript, output_dir, settings, update, mode=mode)
    update("inspection", 5, "Inspecting media")
    source_info = probe(source)
    if not any(stream.get("codec_type") == "audio" for stream in source_info.streams):
        raise ProcessingError("The uploaded file has no audio stream.")
    update("audio", 15, "Extracting compact speech audio")
    opus, mp3 = extract_speech_audio(source, output_dir)
    mp3_info = probe(mp3)
    update("chunking", 28, "Preparing transcription upload")
    chunks = transcription_chunks(mp3, mp3_info.duration_seconds, output_dir)
    update("transcription", 35, "Transcribing audio")
    def transcription_update(message: str) -> None:
        completed = int(message.split(" part ")[1].split(" of ")[0])
        update("transcription", 35 + int(35 * completed / len(chunks)), message)
    transcript, raw = transcribe(chunks, source_info.duration_seconds, transcription_update)
    write_json(raw_path, raw)
    transcript_path.write_text(render_transcript(transcript, mode), encoding="utf-8")
    return finish(transcript, output_dir, settings, update, source_info.model_dump(mode="json"), mode)


def render_transcript(transcript: Transcript, mode: JobMode) -> str:
    if mode is JobMode.AUDIO_TRANSCRIPT:
        return transcript_plain_text(transcript)
    return transcript_markdown(transcript)


def finish(transcript: Transcript, output_dir: Path, settings: Settings, update: Callable[[str, int, str], None], input_metadata: dict[str, object] | None = None, mode: JobMode = JobMode.VIDEO_TASKS) -> list[str]:
    update("tasks", 75, "Extracting action items and decisions")
    tasks = generate_tasks(transcript, settings.task_model)
    task_path = output_dir / "task_list.md"
    task_path.write_text(render_tasks(tasks), encoding="utf-8")
    update("summary", 92, "Writing summary")
    summary_path = output_dir / "summary.json"
    transcript_name = "transcript.txt" if mode is JobMode.AUDIO_TRANSCRIPT else "transcript.md"
    existing_audio = [name for name in ("audio_speech.opus", "audio_transcription.mp3", "transcript_raw.json", transcript_name) if (output_dir / name).is_file()]
    write_json(summary_path, {"mode": mode, "input_metadata": input_metadata or {}, "generated_files": [*existing_audio, task_path.name], "transcript_language": transcript.language, "transcript_duration_seconds": transcript.duration, "number_of_words": len(transcript.words), "number_of_transcript_segments": len(transcript.segments), "number_of_action_items": len(tasks.action_items), "number_of_decisions": len(tasks.decisions), "number_of_open_questions": len(tasks.open_questions)})
    update("complete", 100, "Ready")
    return [*existing_audio, task_path.name, summary_path.name]
