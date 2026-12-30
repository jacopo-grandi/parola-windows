"""Windows capture helper: microphone and system loopback as two aligned 16 kHz tracks.

The Swift helper does this on macOS with Core Audio process taps. On Windows the same job is
done with cspa (WASAPI): one stream for the default microphone, one for the default output
loopback, both converted to 16 kHz mono 16-bit PCM. cspa's mixer can combine targets with
drift compensation, but it returns one mixed stream; P.A.R.O.L.A. needs the two sides apart,
so the helper opens two streams and aligns them on a shared wall clock.

The helper speaks the same small protocol as the Swift binary:

* ``LEVELS {"mic": -20.0, "system": -12.5}`` on stderr;
* ``parola-capture: recording`` on stderr once both streams are open;
* one JSON summary on stdout when it stops;
* on Windows, control commands on stdin: ``pause``, ``resume``, ``stop`` (the Mac helper uses
  SIGUSR1/SIGUSR2/SIGINT instead).

Run as ``python -m parola.capture.windows_capture --out-dir DIR --name NAME [--levels]``.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import sys
import threading
import time
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000
FRAMES = 1_600  # 100 ms at 16 kHz
TOLERANCE_FRAMES = 640  # 40 ms: how far a block may drift before silence/drop is inserted
LEVELS_EVERY_NS = 200_000_000
READ_TIMEOUT_MS = 200


@dataclass(frozen=True)
class Placement:
    """How to fit a block arriving at ``arrival_ns`` onto a track's timeline."""

    silence: int  # silence frames to write before the block
    drop: int  # leading frames of the block to discard


class TrackTimeline:
    """Where the next block of one track belongs on the shared wall clock.

    ``epoch_ns`` is the wall-clock instant of sample 0. A block that arrives early leaves a
    gap, filled with silence so the track stays aligned with the other one. A block that
    arrives late is trimmed by the excess. Small jitter inside ``tolerance_frames`` is left
    alone. Pausing shifts the epoch by the pause duration: both tracks cut the same stretch,
    exactly as the Swift helper does.
    """

    def __init__(
        self,
        epoch_ns: int,
        *,
        rate: int = SAMPLE_RATE,
        tolerance_frames: int = TOLERANCE_FRAMES,
    ) -> None:
        self.epoch_ns = epoch_ns
        self.rate = rate
        self.tolerance_frames = tolerance_frames
        self.written = 0

    def place(self, arrival_ns: int, frames: int) -> Placement:
        target = round((arrival_ns - self.epoch_ns) * self.rate / 1_000_000_000) - frames
        target = max(0, target)
        delta = target - self.written
        if delta > self.tolerance_frames:
            return Placement(silence=delta, drop=0)
        if delta < -self.tolerance_frames:
            return Placement(silence=0, drop=min(frames, -delta))
        return Placement(silence=0, drop=0)

    def shift(self, delta_ns: int) -> None:
        self.epoch_ns += delta_ns


def rms_dbfs(samples: np.ndarray) -> float:
    """RMS level of 16-bit samples in dBFS, capped at -120 for digital silence."""
    if samples.size == 0:
        return -120.0
    x = samples.astype(np.float64) / 32768.0
    rms = math.sqrt(float(np.mean(x * x)))
    return round(max(-120.0, 20.0 * math.log10(max(rms, 1e-9))), 1)


class WavTrack:
    """A mono 16-bit wav being written, flushed after every block so a crash keeps the audio."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.frames = 0
        self._wave = wave.open(str(path), "wb")  # noqa: SIM115 - held open for the whole call
        self._wave.setnchannels(1)
        self._wave.setsampwidth(2)
        self._wave.setframerate(SAMPLE_RATE)

    def _flush(self) -> None:
        handle = getattr(self._wave, "_file", None)
        if handle is not None:
            handle.flush()

    def write(self, samples: np.ndarray) -> None:
        data = np.asarray(samples, dtype="<i2").tobytes()
        if not data:
            return
        self._wave.writeframes(data)
        self.frames += len(data) // 2
        self._flush()

    def write_silence(self, frames: int) -> None:
        if frames <= 0:
            return
        self._wave.writeframes(b"\0\0" * frames)
        self.frames += frames
        self._flush()

    def close(self) -> None:
        self._wave.close()


class WindowsCapture:
    """One recording: two cspa streams, one WAV per channel, levels and pause/resume."""

    def __init__(
        self,
        out_dir: Path,
        name: str,
        *,
        mic: bool = True,
        system: bool = True,
        levels: bool = False,
        duration: float | None = None,
    ) -> None:
        if not mic and not system:
            raise ValueError("at least one of microphone and system audio is needed")
        self.out_dir = Path(out_dir)
        self.name = name
        self.mic = mic
        self.system = system
        self.levels = levels
        self.duration = duration
        self.started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._lock = threading.Lock()
        self._paused = False
        self._pause_started_ns = 0
        self._stop = threading.Event()
        self._stopping = False
        self._error: str | None = None
        self._tracks: dict[str, WavTrack] = {}
        self._timelines: dict[str, TrackTimeline] = {}
        self._streams: dict[str, object] = {}
        self._readers: list[threading.Thread] = []
        self._levels: dict[str, float] = {}
        self._last_levels_ns = 0
        self._devices: dict[str, str | None] = {}

    # ---------------------------------------------------------------- commands

    def pause(self) -> None:
        with self._lock:
            if not self._paused:
                self._paused = True
                self._pause_started_ns = time.monotonic_ns()

    def resume(self) -> None:
        with self._lock:
            if self._paused:
                delta = time.monotonic_ns() - self._pause_started_ns
                for timeline in self._timelines.values():
                    timeline.shift(delta)
                self._paused = False
                self._pause_started_ns = 0

    def stop(self) -> None:
        self._stop.set()

    def _commands(self) -> None:
        try:
            for raw in sys.stdin:
                command = raw.strip().lower()
                if command == "pause":
                    self.pause()
                elif command == "resume":
                    self.resume()
                elif command == "stop":
                    self.stop()
                    return
        except (OSError, ValueError):
            pass

    # ---------------------------------------------------------------- capture

    def run(self) -> dict:
        import capture_system_or_process_audio as cspa

        self.out_dir.mkdir(parents=True, exist_ok=True)
        channels = [ch for ch, on in (("mic", self.mic), ("system", self.system)) if on]
        targets = {}
        if self.mic:
            targets["mic"] = cspa.microphone()
        if self.system:
            targets["system"] = cspa.default_output()
        self._devices = {ch: self._device_name(cspa, ch) for ch in channels}

        try:
            for channel in channels:
                request = cspa.request(
                    targets[channel],
                    output_converter=cspa.OutputConverter(
                        rate=SAMPLE_RATE,
                        channels=1,
                        sample_format=cspa.SampleType.I16,
                    ),
                    silence_on_idle=True,
                )
                self._streams[channel] = request.open()
        except Exception as e:
            self._close_streams()
            raise RuntimeError(f"could not open audio capture: {e}") from e

        epoch_ns = time.monotonic_ns()
        for channel in channels:
            self._tracks[channel] = WavTrack(self.out_dir / f"{self.name}.{channel}.wav")
            self._timelines[channel] = TrackTimeline(epoch_ns)
        print("parola-capture: recording", file=sys.stderr, flush=True)
        threading.Thread(target=self._commands, name="parola-capture-stdin", daemon=True).start()
        for channel in channels:
            reader = threading.Thread(
                target=self._reader,
                args=(channel, self._streams[channel]),
                name=f"parola-capture-{channel}",
                daemon=True,
            )
            reader.start()
            self._readers.append(reader)

        try:
            if self.duration is not None:
                self._stop.wait(self.duration)
            else:
                self._stop.wait()
        except KeyboardInterrupt:
            pass
        finally:
            self._shutdown()
        if self._error:
            raise RuntimeError(self._error)
        summary = self.summary()
        capture_path = self.out_dir / f"{self.name}.capture.json"
        capture_path.write_text(
            json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8"
        )
        return summary

    @staticmethod
    def _device_name(cspa: object, channel: str) -> str | None:
        """The current default device's name, resolved from the device list.

        ``microphone()``/``default_output()`` are follow-default targets and carry no name
        until they are resolved; the settings and capture.json want the name actually used.
        """
        if channel == "mic":
            current = cspa.default_input_device_id()  # type: ignore[attr-defined]
            devices = cspa.input_devices()  # type: ignore[attr-defined]
        else:
            current = cspa.default_output_device_id()  # type: ignore[attr-defined]
            devices = cspa.output_devices()  # type: ignore[attr-defined]
        for target in devices:
            if target.device_id == current:
                return target.name
        return None

    def _reader(self, channel: str, stream: object) -> None:
        try:
            while not self._stop.is_set():
                outcome = stream.read(frames=FRAMES, timeout_ms=READ_TIMEOUT_MS)  # type: ignore[attr-defined]
                blocks = outcome.blocks
                if not blocks:
                    if outcome.failure is not None and not self._stopping:
                        raise RuntimeError(f"{channel} capture failed: {outcome.failure}")
                    continue
                for block in blocks:
                    samples = np.frombuffer(block.to_bytes(), dtype="<i2")
                    if samples.size == 0:
                        continue
                    now = time.monotonic_ns()
                    with self._lock:
                        if self._paused:
                            continue
                        timeline = self._timelines[channel]
                        writer = self._tracks[channel]
                        placement = timeline.place(now, int(samples.size))
                        if placement.silence:
                            writer.write_silence(placement.silence)
                            timeline.written += placement.silence
                        if placement.drop:
                            samples = samples[placement.drop :]
                        if samples.size:
                            writer.write(samples)
                            timeline.written += int(samples.size)
                            self._levels[channel] = rms_dbfs(samples)
                        self._emit_levels_locked(now)
        except Exception as e:  # a device lost mid-call: the caller salvages what is on disk
            if not self._stopping:
                self._error = str(e) or e.__class__.__name__
                self._stop.set()

    def _emit_levels_locked(self, now_ns: int) -> None:
        if not self.levels or not self._levels:
            return
        if now_ns - self._last_levels_ns < LEVELS_EVERY_NS:
            return
        self._last_levels_ns = now_ns
        payload = {ch: self._levels.get(ch, -120.0) for ch in self._tracks}
        print("LEVELS " + json.dumps(payload), file=sys.stderr, flush=True)

    def _shutdown(self) -> None:
        self._stopping = True
        self._stop.set()
        self._close_streams()
        for reader in self._readers:
            reader.join(timeout=3.0)
        for track in self._tracks.values():
            try:
                track.close()
            except Exception as e:
                if not self._error:
                    self._error = str(e) or e.__class__.__name__

    def _close_streams(self) -> None:
        for stream in self._streams.values():
            with contextlib.suppress(Exception):
                stream.stop()  # type: ignore[attr-defined]
        self._streams.clear()

    def summary(self) -> dict:
        seconds = {channel: track.frames / SAMPLE_RATE for channel, track in self._tracks.items()}
        result: dict = {
            "started_at": self.started_at,
            "elapsed_seconds": round(max(seconds.values(), default=0.0), 3),
            "backend": "cspa-wasapi",
        }
        for channel in self._tracks:
            entry: dict = {
                "file": f"{self.name}.{channel}.wav",
                "seconds": round(seconds[channel], 3),
            }
            key = "input_device" if channel == "mic" else "output_device"
            entry[key] = self._devices.get(channel) or None
            result[channel] = entry
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parola-capture-windows")
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--levels", action="store_true")
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--no-mic", action="store_true")
    parser.add_argument("--no-system", action="store_true")
    args = parser.parse_args(argv)
    try:
        capture = WindowsCapture(
            args.out_dir,
            args.name,
            mic=not args.no_mic,
            system=not args.no_system,
            levels=args.levels,
            duration=args.duration,
        )
        summary = capture.run()
    except Exception as e:
        print(f"parola-capture: {e}", file=sys.stderr, flush=True)
        return 1
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
