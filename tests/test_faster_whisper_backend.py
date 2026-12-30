"""The Windows primary backend: conversion, callbacks and host selection, without a model."""

from types import SimpleNamespace

from parola import host
from parola.asr import factory
from parola.asr.faster_whisper_backend import (
    DEFAULT_MODEL,
    FasterWhisperBackend,
    convert_segment,
)


def word(text, start, end, probability=0.9):
    return SimpleNamespace(word=text, start=start, end=end, probability=probability)


def test_subword_tokens_become_whitespace_words():
    raw = SimpleNamespace(
        start=1.0,
        end=3.0,
        text=" d'accordo, va bene",
        words=[
            word(" d", 1.0, 1.2),
            word("'", 1.2, 1.3, 0.4),
            word("accordo", 1.3, 1.6, 0.8),
            word(",", 1.6, 1.7),
            word(" va", 1.8, 2.0),
            word(" bene", 2.0, 2.4),
        ],
    )
    seg = convert_segment(raw, "it")
    assert [w.text for w in seg.words] == ["d'accordo,", "va", "bene"]
    assert seg.words[0].start == 1.0 and seg.words[0].end == 1.7
    assert seg.words[0].probability == 0.4
    assert seg.lang == "it" and seg.text == "d'accordo, va bene"


def test_segment_language_and_clock_are_safe():
    raw = SimpleNamespace(start=0.5, end=0.2, text=" ciao", words=[])
    seg = convert_segment(raw, "fr", previous_start=1.0)
    assert seg.start == 1.0 and seg.end == 1.0
    assert seg.lang is None  # the schema only knows it/en


def test_backend_reports_growing_segments_and_progress(monkeypatch, tmp_path):
    calls = {}
    raws = [
        SimpleNamespace(start=0.0, end=1.0, text=" Ciao", words=[word(" Ciao", 0.0, 1.0)]),
        SimpleNamespace(
            start=1.0,
            end=4.0,
            text=" a tutti",
            words=[word(" a", 1.0, 1.2), word(" tutti", 1.2, 4.0)],
        ),
    ]
    info = SimpleNamespace(language="it", duration=4.0)

    class FakeModel:
        def transcribe(self, path, **kwargs):
            calls.update(path=path, kwargs=kwargs)
            return iter(raws), info

    backend = FasterWhisperBackend()
    monkeypatch.setattr(backend, "_load", lambda: FakeModel())
    seen, progress = [], []
    backend.on_segments = lambda segments: seen.append(len(segments))
    backend.on_progress = progress.append
    result = backend.transcribe(tmp_path / "a.wav")

    assert calls["path"].endswith("a.wav")
    assert calls["kwargs"]["word_timestamps"] is True
    assert calls["kwargs"]["language"] is None
    assert seen == [1, 2]
    assert progress == [0.25, 1.0, 1.0]
    assert result.language == "it"
    assert [s.text for s in result.segments] == ["Ciao", "a tutti"]
    assert [w.text for w in result.segments[1].words] == ["a", "tutti"]


def test_factory_selects_the_windows_pair(monkeypatch):
    monkeypatch.setattr(host, "is_windows", lambda: True)
    assert factory.default_model() == DEFAULT_MODEL
    assert factory.speech_repos() == [DEFAULT_MODEL]
    primary = factory.create_primary_backend()
    second = factory.create_second_opinion()
    assert isinstance(primary, FasterWhisperBackend)
    assert second.name == "sherpa-parakeet"


def test_factory_keeps_the_mac_pair(monkeypatch):
    monkeypatch.setattr(host, "is_windows", lambda: False)
    primary = factory.create_primary_backend()
    second = factory.create_second_opinion()
    assert primary.name == "mlx-whisper"
    assert second.name == "parakeet-mlx"
