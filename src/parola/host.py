"""The host P.A.R.O.L.A. runs on: operating system, app folders and external tools.

The macOS build grew up around fixed ``~/Library`` and ``~/.cache`` paths. The Windows port
keeps the same layout on the Mac and puts everything under ``%LOCALAPPDATA%\\PAROLA`` on
Windows. Environment variables override each folder, which is also how the tests and a
development checkout keep their data out of the real app's folders.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "PAROLA"
MAC_APP_SUPPORT = "P.A.R.O.L.A."


def is_windows() -> bool:
    return sys.platform == "win32"


def is_macos() -> bool:
    return sys.platform == "darwin"


def platform_name() -> str:
    """A short, stable name for the running platform."""
    if is_windows():
        return "windows"
    if is_macos():
        return "macos"
    return "linux"


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None


def app_home() -> Path:
    """The app's own folder: user data, logs, caches and models live below it on Windows."""
    override = _env_path("PAROLA_HOME")
    if override is not None:
        return override
    if is_windows():
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / APP_DIR_NAME
    if is_macos():
        return Path.home() / "Library" / "Application Support" / MAC_APP_SUPPORT
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "parola"


def calls_dir() -> Path:
    """Where the desktop app keeps calls and their transcripts."""
    return _env_path("PAROLA_DATA_DIR") or app_home() / "calls"


def logs_dir() -> Path:
    override = _env_path("PAROLA_LOG_DIR")
    if override is not None:
        return override
    if is_macos():
        return Path.home() / "Library" / "Logs" / MAC_APP_SUPPORT
    return app_home() / "logs"


def cache_dir() -> Path:
    override = _env_path("PAROLA_CACHE_DIR")
    if override is not None:
        return override
    if is_macos():
        return Path.home() / ".cache" / "parola"
    if is_windows():
        return app_home() / "cache"
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "parola"


def models_dir() -> Path:
    """Where the Windows speech models live (the Mac uses the Hugging Face cache)."""
    override = _env_path("PAROLA_MODELS_DIR")
    if override is not None:
        return override
    if is_windows():
        return app_home() / "models"
    return cache_dir() / "models"


def diarization_dir() -> Path:
    return cache_dir() / "diarization"


def engine_log() -> Path:
    return logs_dir() / "engine.log"


def repo_root() -> Path:
    """The checkout root when running from source (``src/parola/host.py`` -> repo)."""
    return Path(__file__).resolve().parents[2]


def ffmpeg_exe() -> str:
    """The ffmpeg executable: an explicit override, a bundled copy in ``bin/``, or PATH."""
    override = os.environ.get("PAROLA_FFMPEG")
    if override:
        return override
    names = ("ffmpeg.exe", "ffmpeg") if is_windows() else ("ffmpeg",)
    for base in (repo_root() / "bin", Path(sys.executable).resolve().parent / "bin"):
        for name in names:
            candidate = base / name
            if candidate.is_file():
                return str(candidate)
    # On PATH, keep the plain name: callers and tests expect ``ffmpeg`` as the command.
    return "ffmpeg"


def ffmpeg_available() -> bool:
    exe = ffmpeg_exe()
    return Path(exe).is_file() or shutil.which(exe) is not None
