"""Development entry point for the Video to Task web application."""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.stderr.write("video-to-task requires Python 3.11 or newer.\n")
    raise SystemExit(2)

from video_task.web import run


if __name__ == "__main__":
    run()
