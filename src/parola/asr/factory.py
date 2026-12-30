"""Choose the speech backends for the host operating system.

The rest of the application asks this module for a primary transcriber and a second opinion
instead of importing MLX or CTranslate2 classes directly. The Mac keeps its existing
mlx-whisper / parakeet-mlx pair; Windows uses faster-whisper and sherpa-onnx.
"""

from __future__ import annotations

from parola import host


def default_model() -> str:
    """The primary model id for this platform."""
    if host.is_windows():
        from parola.asr.faster_whisper_backend import DEFAULT_MODEL

        return DEFAULT_MODEL
    from parola.asr.mlx_whisper_backend import DEFAULT_MODEL

    return DEFAULT_MODEL


def speech_repos() -> list[str]:
    """Hugging Face repositories whose cache decides whether the primary model is on disk."""
    if host.is_windows():
        from parola.asr.faster_whisper_backend import DEFAULT_MODEL

        return [DEFAULT_MODEL]
    from parola.asr.mlx_whisper_backend import DEFAULT_MODEL
    from parola.asr.parakeet_backend import PARAKEET_MODEL

    return [DEFAULT_MODEL, PARAKEET_MODEL]


def create_primary_backend(model: str | None = None, *, vad: bool = True, **kwargs):
    """A transcriber for the host: MLX on Apple Silicon, faster-whisper on Windows."""
    if host.is_windows():
        from parola.asr.faster_whisper_backend import FasterWhisperBackend

        return FasterWhisperBackend(model or default_model(), vad=vad, **kwargs)
    from parola.asr.mlx_whisper_backend import MLXWhisperBackend

    return MLXWhisperBackend(model or default_model(), vad=vad, **kwargs)


def create_second_opinion():
    """The model that flags doubtful words: Parakeet v3 through the platform's runtime."""
    if host.is_windows():
        from parola.asr.sherpa_parakeet_backend import SherpaParakeetBackend

        return SherpaParakeetBackend()
    from parola.asr.parakeet_backend import ParakeetBackend

    return ParakeetBackend()


def default_backends():
    """Primary and second opinion for a recording, with the offline cache handled first."""
    from parola.models import offline_if_cached

    offline_if_cached(speech_repos())
    return create_primary_backend(vad=True), create_second_opinion()
