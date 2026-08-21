# Video to Task

Video to Task is a local web application with two modes: turn recorded meetings, lectures, and walkthroughs into timestamped transcripts and evidence-backed task lists, or turn audio into clean transcript text without timestamps while preserving to-dos and decisions.

The browser UI supports drag and drop, shows each job's progress, retains recent job records locally, and exposes generated results for download. Video processing, uploads, and results are kept in the local `data/` directory. The generated MP3 audio (or safely sized chunks) is sent to OpenAI for transcription; the timestamped transcript text is sent to OpenAI to extract tasks. Source video files are never uploaded anywhere else.

## Architecture

```text
Browser UI → FastAPI → persistent SQLite job store → bounded worker pool
                              ↓
                   local ffmpeg / ffprobe processing
                              ↓
                OpenAI transcription + task extraction
```

The worker count is configurable, which lets a deployment control concurrent CPU and API work rather than accepting unlimited processing at once.

Each job persists a transcript checkpoint as soon as transcription completes. If task extraction fails later, use **Retry from checkpoint** in the failed job card after correcting the issue; the app reuses the saved transcript instead of uploading or transcribing the source again.

## Setup

Requires Python 3.11+. The project dependency installer provides local FFmpeg and ffprobe binaries automatically when system copies are unavailable.

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `OPENAI_API_KEY` in `.env`; do not commit this file. Configure `TASK_MODEL`, `JOB_WORKERS`, and `MAX_UPLOAD_MB` there if needed.

Start the local app:

```powershell
python app.py
```

Open `http://127.0.0.1:8000` in your browser, choose **Video → tasks** or **Audio → transcript**, then drop in your recording.

## Outputs per job

- `audio_speech.opus` — mono 24 kHz Opus at 32 kbps.
- `audio_transcription.mp3` — mono 24 kHz MP3 at 32 kbps.
- `transcript_raw.json` — raw transcription API response(s) and merged offsets.
- `transcript.md` — transcript paragraphs beginning with original-timeline `[HH:MM:SS]` timestamps in Video → tasks mode.
- `transcript.txt` — clean transcript paragraphs without generated timestamps in Audio → transcript mode.
- `task_list.md` — chronological action items, decisions, and open questions with source ranges and quotes.
- `summary.json` — input metadata and output counts.

Audio → transcript mode uses speech pauses to create readable paragraphs while keeping the complete transcript. It also creates `task_list.md` with to-dos, decisions, and open questions.

For MP3s over OpenAI's 25 MB upload limit, the app makes conservative chunks at detected silence boundaries where possible and applies each chunk's original-video offset while merging timestamp data.

## Optional system FFmpeg installation

- macOS: `brew install ffmpeg`
- Ubuntu/Debian: `sudo apt update && sudo apt install ffmpeg`
- Fedora: `sudo dnf install ffmpeg`
- Windows: `winget install Gyan.FFmpeg`, then start a new terminal.

Verify with `ffmpeg -version` and `ffprobe -version`.

If FFmpeg is installed but your shell cannot find it, add its `bin` directory to `PATH` or set `FFMPEG_BIN_DIR` in `.env`, then restart the app. For the standard Winget package on this machine, use:

```dotenv
FFMPEG_BIN_DIR=C:\Users\Nisipeanu\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0-full_build\bin
```

## Troubleshooting

- **No audio stream:** choose a file with at least one audio track.
- **`OPENAI_API_KEY` error:** add the key to `.env` and restart the app. It is never displayed in the UI or logs.
- **FFmpeg unavailable:** install FFmpeg and ensure its `bin` folder is on `PATH`.
- **A job fails:** the job card displays the safe error message. Job artifacts and raw responses remain in `data/jobs/<job-id>/` for inspection.
- **Server restart:** existing job records remain visible. Jobs interrupted during a restart are not resumed automatically; upload the source again to run a new job.
