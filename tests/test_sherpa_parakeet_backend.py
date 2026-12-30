"""The Windows second opinion: sherpa-onnx tokens become words and readable segments."""

from types import SimpleNamespace

import pytest

from parola.asr.sherpa_parakeet_backend import (
    SherpaParakeetBackend,
    convert_result,
    group_segments,
    model_ready,
    tokens_to_words,
)


def result(tokens, timestamps, durations=None, log_probs=None):
    return SimpleNamespace(
        tokens=tokens,
        timestamps=timestamps,
        durations=durations or [],
        ys_log_probs=log_probs or [],
    )


def test_tokens_join_on_leading_space_and_keep_timing():
    r = result(
        [" Hel", "lo", ".", " How", " are", " you", "?"],
        [0.0, 0.2, 0.6, 1.0, 1.2, 1.4, 1.7],
        [0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.3],
        [-0.1, -0.2, -0.05, -0.01, -0.02, -0.03, -0.04],
    )
    words = tokens_to_words(r)
    assert [w.text for w in words] == ["Hello.", "How", "are", "you?"]
    assert words[0].start == 0.0 and words[0].end == 0.8
    assert words[0].probability == pytest.approx(0.8187, abs=1e-3)
    assert words[1].start == 1.0 and words[1].end == 1.2


def test_segments_break_at_sentence_end_and_long_pauses():
    r = result(
        [" Hello", ".", " How", " are", " you", "?", " Bye", "."],
        [0.0, 0.4, 0.8, 1.0, 1.2, 1.5, 5.0, 5.4],
        [0.4, 0.1, 0.2, 0.2, 0.2, 0.2, 0.4, 0.1],
    )
    words = tokens_to_words(r)
    assert [s.text for s in group_segments(words)] == ["Hello.", "How are you?", "Bye."]


def test_convert_result_keeps_words_inside_segments():
    r = result([" Ciao", " a", " tutti", "."], [0.0, 0.2, 0.4, 0.9], [0.2, 0.2, 0.4, 0.1])
    out = convert_result(r)
    assert out.language is None
    [seg] = out.segments
    assert seg.text == "Ciao a tutti."
    assert [w.text for w in seg.words] == ["Ciao", "a", "tutti."]


def test_missing_model_is_reported_before_loading_sherpa(tmp_path):
    backend = SherpaParakeetBackend(directory=tmp_path)
    assert not model_ready(tmp_path)
    with pytest.raises(FileNotFoundError, match="Parakeet model not found"):
        backend._recognizer()
