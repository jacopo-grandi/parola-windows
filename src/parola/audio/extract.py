"""Audio extraction and conversion.

ffmpeg is the reference decoder (and the only one for a few lossless conversions elsewhere in
the app). Windows installs do not always have it on PATH, so when it is missing this module
falls back to PyAV, which ships its own FFmpeg libraries with faster-whisper. The fallback
writes exactly the same 16 kHz mono 16-bit PCM wav the ASR models expect.
"""

import subprocess
import wave
from pathlib import Path

from parola import host

ASR_SAMPLE_RATE = 16_000


class FFmpegError(RuntimeError):
    pass


def ffmpeg_command(src: Path, dst: Path, sample_rate: int = ASR_SAMPLE_RATE) -> list[str]:
    """Build the ffmpeg command that converts any audio/video file to 16-bit PCM mono wav."""
    return [
        host.ffmpeg_exe(),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-c:a",
        "pcm_s16le",
        str(dst),
    ]


def extract_audio(src: Path, dst: Path, sample_rate: int = ASR_SAMPLE_RATE) -> Path:
    """Convert ``src`` (audio or video) to a mono wav at ``sample_rate`` and write it to ``dst``."""
    if not src.is_file():
        raise FileNotFoundError(src)
    if host.ffmpeg_available():
        result = subprocess.run(
            ffmpeg_command(src, dst, sample_rate), capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            raise FFmpegError(f"ffmpeg failed on {src}: {result.stderr.strip()}")
        return dst
    try:
        _extract_with_av(src, dst, sample_rate)
    except ImportError as e:
        raise FFmpegError(
            "ffmpeg not found and PyAV is not installed: install ffmpeg (Windows: "
            "`winget install Gyan.FFmpeg` or put ffmpeg.exe in the app's bin folder)"
        ) from e
    return dst


def _extract_with_av(src: Path, dst: Path, sample_rate: int) -> None:
    """Decode the first audio stream with PyAV and write 16-bit mono PCM wav."""
    import av
    import numpy as np

    try:
        with av.open(str(src)) as container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                raise FFmpegError(f"no audio stream in {src}")
            resampler = av.audio.resampler.AudioResampler(
                format="s16", layout="mono", rate=sample_rate
            )
            frames = []
            for frame in container.decode(stream):
                frames.extend(resampler.resample(frame))
            frames.extend(resampler.resample(None))
            samples = (
                np.concatenate([frame.to_ndarray().reshape(-1) for frame in frames])
                if frames
                else np.zeros(0, dtype=np.int16)
            )
    except FFmpegError:
        raise
    except Exception as e:  # PyAV raises FFmpegError and plain ValueErrors for bad files
        raise FFmpegError(f"could not decode {src}: {e}") from e
    with wave.open(str(dst), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sample_rate)
        f.writeframes(samples.astype("<i2").tobytes())


def wav_duration(path: Path) -> float:
    """Duration in seconds of a PCM wav file."""
    with wave.open(str(path), "rb") as f:
        return f.getnframes() / f.getframerate()
