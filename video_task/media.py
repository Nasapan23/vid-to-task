from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .errors import ProcessingError
from .models import MediaInfo

MAX_TRANSCRIPTION_BYTES = 25 * 1024 * 1024
SAFE_CHUNK_BYTES = 22 * 1024 * 1024


def executable(name: str) -> str:
    found = shutil.which(name)
    configured_dir = os.getenv("FFMPEG_BIN_DIR")
    if not found and configured_dir:
        candidate = Path(configured_dir).expanduser() / f"{name}.exe"
        if candidate.is_file():
            found = str(candidate)
    if not found and os.name == "nt":
        winget_root = Path(os.getenv("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        for candidate in sorted(winget_root.glob(f"Gyan.FFmpeg_*/**/bin/{name}.exe"), reverse=True):
            if candidate.is_file():
                found = str(candidate)
                break
    if not found:
        try:
            import static_ffmpeg

            static_ffmpeg.add_paths(weak=True)
            found = shutil.which(name)
        except (ImportError, OSError):
            pass
    if not found:
        raise ProcessingError(f"{name} is not available. Install the project dependencies, add FFmpeg to PATH, or set FFMPEG_BIN_DIR in .env, then restart the server.")
    return found


def command(args: list[str], label: str, capture: bool = False) -> str:
    try:
        result = subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise ProcessingError(f"Required executable is unavailable: {args[0]}") from exc
    except subprocess.CalledProcessError as exc:
        raise ProcessingError(f"{label} failed. {(exc.stderr or '').strip()[-1200:]}") from exc
    return result.stdout or ""


def probe(path: Path) -> MediaInfo:
    raw = command([executable("ffprobe"), "-v", "error", "-show_entries", "format=duration,format_name,size:stream=index,codec_type,codec_name,channels,sample_rate", "-of", "json", str(path)], f"Inspecting {path.name}", True)
    try:
        data = json.loads(raw)
        fmt = data["format"]
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ProcessingError(f"ffprobe returned invalid metadata for {path.name}.") from exc
    if duration <= 0:
        raise ProcessingError(f"{path.name} has no positive duration.")
    return MediaInfo(path=str(path), duration_seconds=duration, format_name=fmt.get("format_name"), size_bytes=int(fmt.get("size") or path.stat().st_size), streams=list(data.get("streams") or []))


def extract_speech_audio(source: Path, output_dir: Path) -> tuple[Path, Path]:
    ffmpeg = executable("ffmpeg")
    opus, mp3 = output_dir / "audio_speech.opus", output_dir / "audio_transcription.mp3"
    common = ["-vn", "-map", "0:a:0?", "-ac", "1", "-ar", "24000"]
    command([ffmpeg, "-y", "-i", str(source), *common, "-c:a", "libopus", "-b:a", "32k", str(opus)], "Creating compact listening audio")
    command([ffmpeg, "-y", "-i", str(source), *common, "-c:a", "libmp3lame", "-b:a", "32k", str(mp3)], "Creating transcription audio")
    return opus, mp3


def silence_ends(audio: Path) -> list[float]:
    try:
        result = subprocess.run([executable("ffmpeg"), "-hide_banner", "-i", str(audio), "-af", "silencedetect=noise=-35dB:d=0.45", "-f", "null", "-"], check=True, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError:
        return []
    return [float(item) for item in re.findall(r"silence_end:\s*([0-9.]+)", result.stderr or "")]


def transcription_chunks(audio: Path, duration: float, output_dir: Path) -> list[tuple[Path, float]]:
    if audio.stat().st_size < MAX_TRANSCRIPTION_BYTES:
        return [(audio, 0.0)]
    maximum = max(30.0, duration * SAFE_CHUNK_BYTES / audio.stat().st_size)
    ends, start, ranges = silence_ends(audio), 0.0, []
    while start < duration - 0.05:
        hard_end = min(duration, start + maximum)
        choices = [value for value in ends if start + 15 < value <= hard_end]
        end = max(choices) if choices and hard_end < duration else hard_end
        ranges.append((start, end))
        start = end
    chunk_dir = output_dir / "transcription_chunks"
    chunk_dir.mkdir(exist_ok=True)
    chunks: list[tuple[Path, float]] = []
    for index, (start, end) in enumerate(ranges, 1):
        chunk = chunk_dir / f"chunk_{index:03d}.mp3"
        command([executable("ffmpeg"), "-y", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(audio), "-vn", "-ac", "1", "-ar", "24000", "-c:a", "libmp3lame", "-b:a", "32k", str(chunk)], f"Creating chunk {index}")
        if chunk.stat().st_size >= MAX_TRANSCRIPTION_BYTES:
            raise ProcessingError(f"{chunk.name} is over OpenAI's 25 MB transcription upload limit.")
        chunks.append((chunk, start))
    return chunks
