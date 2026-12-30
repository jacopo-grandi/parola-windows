"""Windows capture: clock alignment, WAV writing, and an optional real-device smoke test."""

import os
import sys
import wave

import numpy as np
import pytest

from parola.capture.windows_capture import (
    SAMPLE_RATE,
    TrackTimeline,
    WavTrack,
    rms_dbfs,
)


def test_first_block_starts_at_the_shared_epoch():
    timeline = TrackTimeline(epoch_ns=1_000_000_000)
    placement = timeline.place(1_100_000_000, 1600)  # 100 ms after the epoch
    assert placement.silence == 0 and placement.drop == 0


def test_a_late_block_is_trimmed_and_an_early_one_waits_for_silence():
    # 100 ms of audio already written; a block arriving 200 ms later starts 100 ms late.
    timeline = TrackTimeline(epoch_ns=0)
    timeline.written = 1600
    late = timeline.place(500_000_000, 1600)  # target = 6400, delta = 4800
    assert late.silence == 4800 and late.drop == 0
    # A block far behind the written position is trimmed.
    late_again = TrackTimeline(epoch_ns=0)
    late_again.written = 3200
    dropped = late_again.place(200_000_000, 1600)  # target = 1600, delta = -1600
    assert dropped.silence == 0 and dropped.drop == 1600


def test_jitter_inside_the_tolerance_is_left_alone():
    timeline = TrackTimeline(epoch_ns=0)
    timeline.written = 1600
    # Target = 1760 (10 ms ahead): inside the 40 ms tolerance, no silence inserted.
    placement = timeline.place(210_000_000, 1600)
    assert placement.silence == 0 and placement.drop == 0


def test_pause_shifts_the_epoch_so_both_tracks_continue_where_they_stopped():
    timeline = TrackTimeline(epoch_ns=0)
    timeline.written = 1600
    # Recorded for 100 ms, paused for one second, then the next block arrives at 1.2 s.
    timeline.shift(1_000_000_000)
    placement = timeline.place(1_200_000_000, 1600)
    # Without the shift the block would be 1.1 s ahead of the written end; after it, 0.
    assert placement.silence == 0 and placement.drop == 0


def test_wav_track_writes_silence_and_pcm(tmp_path):
    path = tmp_path / "track.wav"
    track = WavTrack(path)
    track.write(np.array([0, 1000, -1000], dtype="<i2"))
    track.write_silence(5)
    track.close()
    with wave.open(str(path), "rb") as f:
        assert f.getnchannels() == 1 and f.getsampwidth() == 2
        assert f.getframerate() == SAMPLE_RATE
        assert f.getnframes() == 8
        samples = np.frombuffer(f.readframes(8), dtype="<i2")
    assert samples.tolist() == [0, 1000, -1000, 0, 0, 0, 0, 0]


def test_levels_are_dbfs_and_silence_is_capped():
    assert rms_dbfs(np.zeros(1600, dtype="<i2")) == -120.0
    assert rms_dbfs(np.full(1600, 32767, dtype="<i2")) == pytest.approx(0.0, abs=0.01)
    quiet = rms_dbfs(np.full(1600, 3277, dtype="<i2"))
    assert -21.0 < quiet < -19.0


@pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("PAROLA_TEST_AUDIO"),
    reason="needs Windows audio hardware and PAROLA_TEST_AUDIO=1",
)
def test_real_devices_record_two_aligned_tracks(tmp_path):
    from parola.capture.windows_capture import WindowsCapture

    capture = WindowsCapture(tmp_path, "smoke", levels=True, duration=1.5)
    summary = capture.run()
    assert summary["backend"] == "cspa-wasapi"
    lengths = []
    for channel in ("mic", "system"):
        assert summary[channel]["file"] == f"smoke.{channel}.wav"
        with wave.open(str(tmp_path / summary[channel]["file"]), "rb") as f:
            assert f.getnchannels() == 1 and f.getsampwidth() == 2
            assert f.getframerate() == SAMPLE_RATE
            lengths.append(f.getnframes())
    assert abs(lengths[0] - lengths[1]) <= SAMPLE_RATE * 0.1
    assert (tmp_path / "smoke.capture.json").exists()
