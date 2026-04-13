"""
ffmpeg_utils.py

macOS の .app 起動時は PATH が薄くなりやすいため、
典型的な ffmpeg 配置パスも含めて探索し、pydub に反映する。
"""

from __future__ import annotations

import os
import shutil
import sys
from typing import Optional


COMMON_FFMPEG_PATHS = (
    "/opt/homebrew/bin/ffmpeg",
    "/usr/local/bin/ffmpeg",
    "/opt/local/bin/ffmpeg",
)


def locate_ffmpeg() -> Optional[str]:
    # PyInstaller bundled ffmpeg
    if hasattr(sys, '_MEIPASS'):
        candidate = os.path.join(sys._MEIPASS, "ffmpeg", "bin", "ffmpeg.exe")
        if os.path.isfile(candidate):
            return candidate

    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return ffmpeg_path

    for path in COMMON_FFMPEG_PATHS:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path

    return None


def locate_ffprobe(ffmpeg_path: Optional[str] = None) -> Optional[str]:
    # PyInstaller bundled ffprobe
    if hasattr(sys, '_MEIPASS'):
        candidate = os.path.join(sys._MEIPASS, "ffmpeg", "bin", "ffprobe.exe")
        if os.path.isfile(candidate):
            return candidate

    ffprobe_path = shutil.which("ffprobe")
    if ffprobe_path:
        return ffprobe_path

    if ffmpeg_path:
        candidate = ffmpeg_path.replace("/ffmpeg", "/ffprobe")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate

    for path in COMMON_FFMPEG_PATHS:
        candidate = path.replace("/ffmpeg", "/ffprobe")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate

    return None


def configure_pydub_ffmpeg() -> Optional[str]:
    ffmpeg_path = locate_ffmpeg()
    if not ffmpeg_path:
        return None

    ffprobe_path = locate_ffprobe(ffmpeg_path)

    ffmpeg_dir = os.path.dirname(ffmpeg_path)
    current_path = os.environ.get("PATH", "")
    path_parts = current_path.split(os.pathsep) if current_path else []
    if ffmpeg_dir not in path_parts:
        os.environ["PATH"] = os.pathsep.join([ffmpeg_dir, *path_parts]) if path_parts else ffmpeg_dir

    os.environ["FFMPEG_BINARY"] = ffmpeg_path
    if ffprobe_path:
        os.environ["FFPROBE_BINARY"] = ffprobe_path

    try:
        from pydub import AudioSegment

        AudioSegment.converter = ffmpeg_path
        AudioSegment.ffmpeg = ffmpeg_path
        if ffprobe_path:
            AudioSegment.ffprobe = ffprobe_path
    except Exception:
        pass

    if ffprobe_path:
        try:
            from pydub import utils as pydub_utils

            pydub_utils.PROBER = ffprobe_path
        except Exception:
            pass

    return ffmpeg_path
