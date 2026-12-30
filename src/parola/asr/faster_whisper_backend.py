"""Whisper large-v3-turbo on Windows through faster-whisper (CTranslate2, CPU).

The Mac backend runs MLX and reads Whisper's own decoding loop for live text. On Windows
CTranslate2 is the portable engine: the model is a CTranslate2 conversion of the same
``openai/whisper-large-v3-turbo`` weights, and faster-whisper yields decoded segments as a
generator, which is enough for the growing transcript and the progress bar. The conversion
from faster-whisper segments to P.A.R.O.L.A.'s schema lives in ``convert_segment`` so it can
be tested without a model on disk.
"""

from __future__ import annotations

import gc
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from parola.asr.base import ASRResult
from parola.schema import Segment, Word
from parola.schema.vocab import LANGS

DEFAULT_MODEL = "dropbox-dash/faster-whisper-large-v3-turbo"
# The files faster-whisper needs from the repository. The README and .gitattributes are not
# downloaded, and the download screen can report their size before asking.
MODEL_FILES = (
    "config.json",
    "model.bin",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.json",
)

# One loaded model per configuration. The Mac releases models after every call for memory;
# here the same hook drops these references and lets Python free them.
_LOADED: dict[tuple[Any, ...], Any] = {}


def clear_models() -> None:
    """Drop every loaded Whisper model. Safe to call at any time."""
    _LOADED.clear()
    gc.collect()


def _merge_words(raw_words: Iterable[Any]) -> list[Word]:
    """Build words from faster-whisper's sub-word tokens.

    A token that starts with a space opens a word; tokens without one continue the previous
    word (elisions, punctuation). faster-whisper's ``Word`` carries start, end, word and
    probability, the same shape mlx-whisper returns.
    """
    words: list[Word] = []
    for raw in raw_words:
        token = raw.word
        text = token.strip()
        if not text:
            continue
        start = float(raw.start)
        end = max(float(raw.end), start)
        probability = getattr(raw, "probability", None)
        if words and not token[:1].isspace():
            prev = words[-1]
            probs = [p for p in (prev.probability, probability) if p is not None]
            words[-1] = Word(
                text=prev.text + text,
                start=prev.start,
                end=max(end, prev.end or end),
                probability=min(probs) if probs else None,
            )
        else:
            words.append(Word(text=text, start=start, end=end, probability=probability))
    return words


def convert_segment(raw: Any, language: str | None = None,
                    previous_start: float | None = None) -> Segment:  # fmt: skip
    """One faster-whisper segment as a schema ``Segment``.

    The schema only knows Italian and English; another detected language stays in the
    metadata and the segment's ``lang`` is left empty. A segment that starts before the
    previous one (possible with word timestamps) is moved forward, keeping text order.
    """
    start = float(raw.start)
    if previous_start is not None:
        start = max(start, previous_start)
    end = max(float(raw.end), start)
    return Segment(
        text=raw.text.strip(),
        start=start,
        end=end,
        lang=language if language in LANGS else None,
        words=_merge_words(getattr(raw, "words", None) or []),
    )


class FasterWhisperBackend:
    """P.A.R.O.L.A.'s primary ASR backend on Windows."""

    name = "faster-whisper"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 0,
        vad: bool = True,
        beam_size: int = 5,
        download_root: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        self.model = model
        self.device = device
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads
        self.vad = vad
        self.beam_size = beam_size
        self.download_root = download_root
        self.local_files_only = local_files_only
        self.on_progress = None
        self.on_segments = None

    def _key(self) -> tuple[Any, ...]:
        return (
            self.model,
            self.device,
            self.compute_type,
            self.cpu_threads,
            self.download_root,
            self.local_files_only,
        )

    def _load(self) -> Any:
        key = self._key()
        if key in _LOADED:
            return _LOADED[key]
        from faster_whisper import WhisperModel

        model = WhisperModel(
            self.model,
            device=self.device,
            compute_type=self.compute_type,
            cpu_threads=self.cpu_threads,
            download_root=self.download_root,
            local_files_only=self.local_files_only,
        )
        _LOADED[key] = model
        return model

    def transcribe(self, wav_path: Path, language: str | None = None) -> ASRResult:
        """Transcribe a 16 kHz mono wav, reporting growing text as segments arrive."""
        from parola.audio import wav_duration

        model = self._load()
        raw_segments, info = model.transcribe(
            str(wav_path),
            language=language,
            word_timestamps=True,
            vad_filter=self.vad,
            beam_size=self.beam_size,
        )
        detected = getattr(info, "language", None)
        duration = float(getattr(info, "duration", 0.0) or 0.0) or wav_duration(wav_path)
        segments: list[Segment] = []
        previous_start: float | None = None
        for raw in raw_segments:
            segment = convert_segment(raw, detected, previous_start)
            previous_start = segment.start
            segments.append(segment)
            if self.on_segments is not None:
                self.on_segments(list(segments))
            if self.on_progress is not None and duration > 0:
                self.on_progress(min(1.0, max(0.0, float(raw.end) / duration)))
        if self.on_progress is not None:
            self.on_progress(1.0)
        return ASRResult(segments=segments, language=detected)
