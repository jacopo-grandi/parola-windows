"""Parakeet TDT 0.6B v3 on Windows through sherpa-onnx (CPU, ONNX Runtime).

The Mac build runs Parakeet through parakeet-mlx. For Windows sherpa-onnx publishes the same
NVIDIA model as an int8 NeMo transducer archive, so the second opinion that flags doubtful
words can stay the same model. sherpa-onnx returns token-level timestamps; this module turns
them into the same whitespace-delimited words the rest of P.A.R.O.L.A. uses.
"""

from __future__ import annotations

import gc
import math
from pathlib import Path
from typing import Any

import numpy as np

from parola import host
from parola.asr.base import ASRResult
from parola.schema import Segment, Word

PARAKEET_MODEL = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
MODEL_FILES = (
    "encoder.int8.onnx",
    "encoder.int8.weights",
    "decoder.int8.onnx",
    "joiner.int8.onnx",
    "tokens.txt",
)
SENTENCE_END = ".!?…"
MAX_SEGMENT_SECONDS = 30.0

_LOADED: dict[tuple[Any, ...], Any] = {}


def clear_models() -> None:
    _LOADED.clear()
    gc.collect()


def model_dir() -> Path:
    """The extracted Parakeet archive: ``<models>/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8``."""
    return host.models_dir() / PARAKEET_MODEL


def model_ready(directory: Path | None = None) -> bool:
    base = directory or model_dir()
    return all((base / name).is_file() for name in MODEL_FILES)


def _token_end(result: Any, i: int, start: float) -> float:
    durations = getattr(result, "durations", None) or []
    if i < len(durations) and durations[i]:
        return max(start + float(durations[i]), start)
    timestamps = getattr(result, "timestamps", None) or []
    if i + 1 < len(timestamps):
        return max(float(timestamps[i + 1]), start)
    return start


def tokens_to_words(result: Any) -> list[Word]:
    """Join sherpa-onnx tokens into words, using their leading space as the boundary.

    NeMo's BPE tokens carry a leading space on a new word (``" Ask"``, ``" sk"``), while
    continuations and punctuation do not. Token timestamps become the word's start and end;
    a word made of several tokens keeps the lowest confidence and the full time span.
    """
    tokens = list(getattr(result, "tokens", None) or [])
    timestamps = list(getattr(result, "timestamps", None) or [])
    log_probs = list(getattr(result, "ys_log_probs", None) or [])
    words: list[Word] = []
    for i, raw in enumerate(tokens):
        text = str(raw)
        if not text.strip():
            continue
        start = float(timestamps[i]) if i < len(timestamps) else 0.0
        end = _token_end(result, i, start)
        probability = None
        if i < len(log_probs) and log_probs[i] is not None:
            probability = min(1.0, max(0.0, math.exp(float(log_probs[i]))))
        if words and not text[:1].isspace():
            prev = words[-1]
            probs = [p for p in (prev.probability, probability) if p is not None]
            words[-1] = Word(
                text=prev.text + text.strip(),
                start=prev.start,
                end=max(prev.end or end, end),
                probability=min(probs) if probs else None,
            )
        else:
            words.append(Word(text=text.strip(), start=start, end=end, probability=probability))
    return words


def _ends_sentence(word: Word) -> bool:
    return word.text.rstrip("\"'”\u2019)]}").endswith(tuple(SENTENCE_END))


def group_segments(words: list[Word], gap: float = 1.5) -> list[Segment]:
    """Group words into readable segments at sentence ends, long pauses, or 30 seconds."""
    groups: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if current:
            prev = current[-1]
            too_long = (word.end or word.start or 0.0) - (
                current[0].start or 0.0
            ) > MAX_SEGMENT_SECONDS
            if too_long or _ends_sentence(prev) or (word.start or 0.0) - (prev.end or 0.0) > gap:
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    segments: list[Segment] = []
    for group in groups:
        start = group[0].start or 0.0
        if segments:
            start = max(start, segments[-1].start)
        end = max(group[-1].end or start, start)
        segments.append(
            Segment(start=start, end=end, text=" ".join(w.text for w in group), words=group)
        )
    return segments


def convert_result(result: Any) -> ASRResult:
    """sherpa-onnx's NeMo transducer result as an ``ASRResult`` (language is not reported)."""
    return ASRResult(segments=group_segments(tokens_to_words(result)), language=None)


class SherpaParakeetBackend:
    """Second opinion on Windows: Parakeet TDT 0.6B v3 int8, ONNX Runtime on the CPU."""

    name = "sherpa-parakeet"

    def __init__(self, directory: Path | None = None, *, num_threads: int = 4) -> None:
        self.model = PARAKEET_MODEL
        self.directory = directory or model_dir()
        self.num_threads = num_threads
        self.on_progress = None
        self.on_segments = None

    def _recognizer(self) -> Any:
        key = (str(self.directory), self.num_threads)
        if key in _LOADED:
            return _LOADED[key]
        if not model_ready(self.directory):
            raise FileNotFoundError(
                f"Parakeet model not found in {self.directory}; download the models from the app"
            )
        import sherpa_onnx

        base = self.directory
        ort_config = base / "ort.config"
        provider = f"cpu:{ort_config}" if ort_config.is_file() else "cpu"
        recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(base / "encoder.int8.onnx"),
            decoder=str(base / "decoder.int8.onnx"),
            joiner=str(base / "joiner.int8.onnx"),
            tokens=str(base / "tokens.txt"),
            num_threads=self.num_threads,
            model_type="nemo_transducer",
            provider=provider,
        )
        _LOADED[key] = recognizer
        return recognizer

    def transcribe(self, wav_path: Path, language: str | None = None) -> ASRResult:
        """Transcribe a wav. Parakeet detects the language itself and cannot be forced."""
        from parola.audio.vad import load_audio

        if self.on_progress is not None:
            self.on_progress(0.0)
        samples, rate = load_audio(wav_path)
        recognizer = self._recognizer()
        stream = recognizer.create_stream()
        stream.accept_waveform(rate, np.asarray(samples, dtype=np.float32))
        recognizer.decode_stream(stream)
        result = convert_result(stream.result)
        if self.on_segments is not None:
            self.on_segments(list(result.segments))
        if self.on_progress is not None:
            self.on_progress(1.0)
        return result
