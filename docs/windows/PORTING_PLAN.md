# Windows port: plan and architecture

Status: **phase 0 (foundation) done, phase 1 (file → transcript) in progress, phase 2
(recording) prototype working, phase 5 (translation) started**.
This document is the shared plan for the `parola-windows` repository. It describes the target
architecture, the steps in order, what "done" means for each, and what is deliberately left
for later.

The Mac app remains the reference. A Windows feature is ported when the same product behaviour
is available, not when the code merely compiles.

## 0. Two repositories, linked

| Project | Repository | What lives there |
|---|---|---|
| macOS app | <https://github.com/jacopo-grandi/parola> | the original Mac app: SwiftUI shell, Core Audio capture, MLX backends, Mac installer |
| Windows app | <https://github.com/jacopo-grandi/parola-windows> | this repository: Windows host layer, CTranslate2/sherpa-onnx backends, pywebview shell, Windows guide |

The two projects are linked from their READMEs and kept as separate repositories. No Windows
code is committed to the Mac repository; the only change there is a README link (opened as a
separate PR). The Mac repository is kept as the `upstream` remote here for reference, but there
is no automatic sync: shared-core fixes are copied by hand, and platform-specific changes stay
in their own repository.

This repository started from the Mac codebase and still carries the upstream core (including
macOS-only folders and tests) while the port is in progress. Those paths are not part of the
Windows app; Windows-specific code lives only here.

## 1. What is being ported

P.A.R.O.L.A. is three layers, and each has a different Windows answer:

| Layer | macOS today | Windows target | Porting cost |
|---|---|---|---|
| Web UI and HTTP API | FastAPI + `app/static` in WKWebView | same FastAPI + static UI in Edge WebView2 (pywebview) | low |
| Speech pipeline | MLX Whisper + Parakeet MLX, sherpa-onnx diarization, CTranslate2 translation | faster-whisper (CTranslate2) + sherpa-onnx Parakeet; diarization unchanged; ToTTI v1 from Hugging Face | medium |
| System integration | Core Audio process taps, SwiftUI menu bar and floating recorder, call detection, dictation | WASAPI loopback capture, tray icon, topmost floating window, call detection, global hotkey | high |

The domain model, schema, metrics, correction log, glossary, search, projects, export,
title suggestions and the web interface are platform-neutral and stay shared.

## 2. Target architecture

```
┌──────────────────────────── P.A.R.O.L.A. on Windows ────────────────────────────┐
│  pywebview window (Edge WebView2)                                               │
│    └── FastAPI + app/static (unchanged UI, host-aware guide)                    │
│          ├── ASR factory ── faster-whisper (CTranslate2, CPU)                   │
│          │                └─ sherpa-onnx Parakeet TDT 0.6B v3 (second opinion)   │
│          ├── capture service ── mic + system loopback (phase 2)                  │
│          ├── diarization (sherpa-onnx, CPU)                                      │
│          ├── translation (CTranslate2 Opus-MT / ToTTI)                           │
│          └── local storage under %LOCALAPPDATA%\PAROLA                           │
└──────────────────────────────────────────────────────────────────────────────────┘
```

The engine runs in a background thread inside the shell process (`parola.desktop`).
`parola serve` still serves the same app to a normal browser for development. The engine binds
to `127.0.0.1` only and never exposes a network service.

### Host abstraction

`parola.host` is the single place for "where am I running":

- `is_windows()`, `is_macos()`, `platform_name()`
- `app_home()`, `calls_dir()`, `logs_dir()`, `cache_dir()`, `models_dir()`, `engine_log()`
- `ffmpeg_exe()`, `ffmpeg_available()`

Windows layout (all overrideable with `PAROLA_HOME`, `PAROLA_DATA_DIR`, `PAROLA_LOG_DIR`,
`PAROLA_CACHE_DIR`, `PAROLA_MODELS_DIR`, `PAROLA_FFMPEG`):

| What | Where on Windows |
|---|---|
| Calls, transcripts, projects | `%LOCALAPPDATA%\PAROLA\calls` |
| Engine log | `%LOCALAPPDATA%\PAROLA\logs\engine.log` |
| Cache, diarization models | `%LOCALAPPDATA%\PAROLA\cache` |
| Speech models | `%LOCALAPPDATA%\PAROLA\models` |

The Mac paths are unchanged.

### Backend matrix

| Stage | macOS | Windows | Status |
|---|---|---|---|
| Primary ASR | mlx-whisper, `mlx-community/whisper-large-v3-turbo` | faster-whisper 1.2.x + CTranslate2, `dropbox-dash/faster-whisper-large-v3-turbo` (int8, CPU) | adapter and factory done; `tiny` smoke test done; default model benchmark pending |
| Doubtful words | parakeet-mlx, `mlx-community/parakeet-tdt-0.6b-v3` | sherpa-onnx, `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8` | adapter done and tried on one sample; alignment parity pending |
| VAD | energy VAD + Whisper `clip_timestamps` | faster-whisper Silero VAD for now; evaluate a faithful port of the upstream energy VAD | temporary difference; measure before release |
| Diarization | sherpa-onnx, pyannote segmentation + WeSpeaker embedding | same models and code, cache path adapted | not run on Windows yet |
| Translation | CTranslate2 + sentencepiece, ToTTI v1 | CTranslate2 + sentencepiece; ToTTI v1 installed from `jacopo-grandi/totti-en-it` (tag `v1`, CC BY 4.0) under `%LOCALAPPDATA%\PAROLA\models\opus-mt-en-it-totti-v1-ct2` | download and call-view translation verified on Windows; live subtitles pending |
| File decoding | ffmpeg | ffmpeg if present, else PyAV fallback (16 kHz mono s16 WAV) | fallback implemented and exercised by the smoke test |
| Capture | Swift helper, Core Audio process taps | cspa 1.4.2 / WASAPI: microphone + default-output loopback, two aligned tracks | prototype works on this machine; 30-min soak, device switching and Bluetooth pending |
| Shell | SwiftUI + WKWebView, menu bar | pywebview + WebView2, tray and floating window in phase 4 | main window works; tray/floating not yet |
| Dictation | Swift, right Option key | global hotkey + paste into the focused app | phase 4 |
| Call detection | Core Audio + NSWorkspace | CapabilityAccessManager + WASAPI heuristics, always ask before recording | phase 4 |

## 3. Steps

Each step is a thin vertical slice with a "done when" test. Do not start the next step until
the previous one is usable; it is fine to leave later steps as interfaces or explicit errors.

### Phase 0 — Foundation (done)

- Start a separate `parola-windows` repository from the Mac codebase, keeping the shared
  Python core and web UI; Windows changes go only here, the Mac repository gets a README link.
- Add `parola.host`, platform-marked dependencies, backend factory.
- Add the faster-whisper and sherpa-onnx Parakeet adapters.
- Make `parola doctor`, the engine, and `parola desktop` start on Windows without MLX.
- Add `parola desktop` (pywebview main window around the local engine).
- Add Windows tests and skip POSIX/Swift-only tests with explicit reasons.
- Replace the inherited macOS workflow with a `windows-latest` CI job: Python 3.12 via uv,
  ffmpeg via Chocolatey, `uv sync --frozen --group titles`, ruff, pytest and the Node helper
  tests. The first inherited run had been cancelled because GitHub could not allocate a
  `macos-15` arm64 runner; the Windows job does not depend on that scarce runner pool.

**Done when:** on a clean Windows machine `uv sync` installs, `uv run parola desktop` opens the
window, the engine answers on localhost, and the non-Mac tests pass.

Verified on 2026-12-30 on Windows 11 (AMD Ryzen 680M iGPU, 16 GB RAM, Python 3.12):
`parola desktop` opens the main window and shows the first-run screen; the test suite is
529 passed / 32 skipped with ffmpeg and the `titles` group installed (the Windows CI setup;
469 passed / 88 skipped without them); `parola transcribe --model tiny --lang en` and the full default
`dropbox-dash/faster-whisper-large-v3-turbo` produced transcripts through the PyAV fallback
with no ffmpeg installed. The full Windows model set (about 2.23 GB, ToTTI v1 included) was
downloaded through `ModelDownload` into a scratch `PAROLA_HOME`; the server import flow then
ran with diarization on the synthetic sample. The WebView window was inspected through its
accessibility tree: the sidebar offers Registra, the call language and file import, the guide
is `guide.windows.md`, and the first-run screen lists 1.6 GB + 0.5 GB + 33 MB + 91 MB.

One upstream issue found and fixed here: the WeSpeaker voice-model asset on the sherpa-onnx
release was replaced on 2026-12-07. Its published SHA-256 (`e984…9012`) no longer matches the
download; GitHub's own asset metadata reports the new digest `ce2c…e39b`, which is now pinned in
`src/parola/diarize.py`. Without that update a fresh install on any platform stops at the
voice models with "checksum mismatch". The fix is in this repository; the macOS repository
still has the old digest and needs the same shared-core fix separately (not part of this port).

### Phase 1 — File → transcript (in progress)

The first useful Windows workflow is importing an audio/video file, transcribing it, reviewing
it, and exporting it. Recording is not required for this slice.

- Primary backend: faster-whisper on CPU with word timestamps, growing text and progress.
- Model download: Windows plan with the Whisper snapshot, the Parakeet archive and ToTTI v1
  (EN→IT), shown in the first-run screen only after the person agrees. Sizes, the Parakeet
  SHA-256 and the ToTTI revision are pinned.
- File decoding: ffmpeg when available; PyAV fallback for transcription when it is not.
- UI: the existing import flow; guide and setup text no longer say "Mac".

**Done when:**

- A clean machine downloads only what the first-run screen lists, then works offline.
- Importing a 10-minute mixed IT/EN file through the UI yields a transcript with word
  timestamps, editable and exportable, and the engine logs no missing-Mac dependency.
- `faster-whisper` with the default conversion is measured against the MLX baseline on the
  adjudicated references; the result is written down, including any fidelity WER gap.
- No network request happens after the first download (verify with a local proxy or firewall).

Verified: full-size download through `ModelDownload` (Whisper snapshot, Parakeet archive,
voice models, ToTTI v1), default-model transcription, server `/api/import` with a mixed track
and diarization, and offline cache detection. Still to verify: the upload through an actual
clicked file picker in the WebView, a long/multi-speaker file, the WER/RTF measurement, and
whether Silero VAD changes doubtful-word flags compared with the Mac.

### Phase 2 — Recording (in progress: prototype works)

- Capture the microphone and the system output as two separate, aligned 16 kHz mono tracks
  with `capture-system-or-process-audio` 1.4.2 (cspa, WASAPI), pinned to `<1.5`. PyAudioWPatch
  remains the fallback and a native helper the escape hatch if alignment or device following
  proves insufficient.
- Keep the same observable protocol as the Swift helper (`--out-dir`, `--name`, `--levels`,
  summary JSON, same WAV and capture.json names). On Windows the helper is a Python module,
  `parola.capture.windows_capture`, controlled with `pause` / `resume` / `stop` lines on stdin
  instead of POSIX signals. The transcription pipeline is unchanged.
- Both tracks are placed on one wall clock (`TrackTimeline`): gaps are filled with silence and
  late blocks are trimmed once they exceed a 40 ms tolerance; pause/resume shifts the epoch by
  the paused duration so both tracks cut the same stretch. cspa's own drift-compensating mixer
  cannot be used for this because it returns a single mixed stream, not the two sides.
- Live levels on stderr, pause/resume, stop, capture.json with device names, dead-mic /
  no-speech warnings from the existing pipeline, and recovery from a crashed helper.
- The sidebar Registra button and language selector are back on Windows; `parola record` uses
  the same helper. Devices are listed through cspa; choosing a different default input/output
  from the app is still phase 4 (use Windows Settings).

Verified on this machine with real devices (Realtek microphone and speakers):

- Two-track capture for 3 s: both WAVs 16 kHz mono 16-bit, same length; system loopback
  captured a played 440 Hz tone while idle silence was filled; capture.json had both devices.
- Pause/resume with a played tone: levels stopped during pause, both tracks resumed; final
  lengths 2.049 s (mic) and 2.039 s (system), a 10 ms difference after pause/resume.
- `RecordingSession` start → levels → pause → resume → stop → fake transcription reached
  `done`, wrote transcript and capture.json, and kept the system side while warning that the
  silent microphone heard no speech.
- **Quiet-microphone bug found in a real test and fixed.** A recording of a voice at about
  -41..-50 dBFS against an English background video was skipped as a dead microphone: the old
  guard counted 4.3% of seconds at or above -40 dBFS against a 5% minimum, even though the mic
  track transcribed correctly when run alone. The guard now uses the adaptive energy VAD
  (`has_speech`, at least 0.5 s of detected sound), keeping quiet speech while still rejecting
  a dead mic's rustle and 0.2 s pop. The affected test call was reprocessed with the full
  pipeline and now has both `Io` and `Altri` segments. Regression tests cover both sides.

Still to verify for this phase: a 30-minute real call with app audio, drift over the whole
call, default-device switch and Bluetooth headset changes, the Registra button clicked in the
WebView, and `parola record` with a real model.

**Done when:** a 30-minute call with one app playing audio and a microphone records two
tracks, pause/resume keeps them aligned, a device switch does not lose the call, and the
transcript shows the two sides separately. Measure drift over the whole call.

Risk: Windows has no exact equivalent of Core Audio process taps. WASAPI loopback captures the
default output or a process tree (not a browser tab); document what is captured, and never
record without a click.

### Phase 3 — Second opinion and voices

- Wire the sherpa-onnx Parakeet adapter into `default_backends` (already selected by the
  factory) and verify word alignment against faster-whisper's words on real audio.
- Check that doubtful-word flags are comparable to the MLX/Parakeet pair; record any
  difference in the porting notes rather than assuming parity.
- Diarization and echo removal on Windows; speaker naming in the UI.

**Done when:** a recorded call and an imported file show doubtful words and voices; the
measured flag rate and caught-error share are within an agreed tolerance of the macOS baseline
on the same references.

### Phase 4 — Desktop integration

- Tray icon (pystray or a Win32 shell helper): open window, record/stop, quit, build line.
- Floating recorder: frameless, always-on-top pywebview window; shrink to dot; pause/stop.
- Call detection: poll the Windows microphone privacy store and WASAPI sessions, allowlist
  apps, debounce, always ask; no auto-recording.
- Dictation: global hotkey (Win32 `RegisterHotKey` or a low-level hook), record while held,
  transcribe through the engine, paste into the focused app; fillers stripped as on macOS.
- Single instance (named mutex), startup with Windows (optional), settings for input/output.
- Replace the remaining Mac-only labels and controls in the UI (for example the recorder
  button, device menus, and live-subtitle toggles) with Windows equivalents or hide them
  until supported.

**Done when:** closing the window keeps the app available from the tray; a call can be started
and stopped from the tray or the floating recorder; dictation works in Notepad and a browser;
the call prompt never records without a click.

### Phase 5 — Translation, live subtitles and remaining features (in progress)

- ToTTI v1 is published at [`jacopo-grandi/totti-en-it`](https://huggingface.co/jacopo-grandi/totti-en-it)
  (CC BY 4.0, about 91 MB). The Windows first-run download installs the files at the commit
  the `v1` tag points to into `%LOCALAPPDATA%\PAROLA\models\opus-mt-en-it-totti-v1-ct2`;
  `parola.totti.translator` looks there on Windows (the Mac keeps `data/models`).
- Verified on Windows: the full model set downloaded (2.23 GB) and `models_ready()` became
  true; `Translator` chose `opus-mt-en-it-totti-v1-ct2` and translated English sentences into
  Italian (including a filler sentence and the model card's examples); the server's
  `POST /api/recordings/{name}/translate` returned the Italian line with engine
  `opus-mt-en-it-totti-v1-ct2`; and in the WebView the call's **Traduci in italiano** toggle
  was switched on, the UI showed `ToTTI v1`, and the Italian line appeared under the English
  one.
- The CC button for live subtitles is hidden on Windows for now: it needs the streaming
  capture helper (listening mode), which is still macOS-only. The plain Opus-MT fallback is
  not auto-installed on Windows.
- Port any remaining Mac-only paths (dictation warm-up, listen mode, device settings).
- Keep all network behaviour unchanged: local only, except the explicit first download.

**Done when:** IT translation appears under English lines and live subtitles work while
listening, or are explicitly hidden when the translation model is not on disk.

### Phase 6 — Packaging and distribution

- PyInstaller `--onedir` build (or Nuitka if needed), frozen entry point, engine log to
  `%LOCALAPPDATA%\PAROLA\logs`.
- Keep model weights outside the executable, downloaded on first run with checksums.
- Edge WebView2 runtime: present on Windows 11; document the bootstrapper for older machines.
- ffmpeg: ship an LGPL build as a separate executable if needed for FLAC/playback/loudness,
  with licence text and source offer; never a GPL build unless the project accepts GPL.
- Installer, Start Menu entry, app icon, code signing, version/build line.
- Windows CI: install with `uv sync`, run tests, build the onedir package, smoke-test the
  frozen executable's `doctor` and `desktop`.

**Done when:** a non-developer Windows machine installs the app, downloads models with consent,
records and transcribes a call offline, and `doctor` gives a useful report.

### Phase 7 — Validation and release

- Run the same adjudicated references and metrics; report per-system WER, RTF and memory on
  the Windows target; compare with the Mac baseline.
- Long-call soak (at least one hour), device-switch, sleep/wake, antivirus false positives,
  no network after download, privacy (no recordings in git or logs).
- Check licences of the CTranslate2 Whisper conversion and the sherpa-onnx Parakeet export;
  keep the P.A.R.O.L.A. name/logo restriction in mind for third-party builds.
- Update README, INSTALL, METHODOLOGY and this plan with measured facts.

## 4. Decisions taken so far

| Decision | Why | Rejected / deferred |
|---|---|---|
| Separate `parola-windows` repository, seeded from the Mac codebase; keep shared core and UI; cross-link the READMEs | the measurement, schema, editing and UI are the product; rewriting loses them, and keeping the two apps in separate repositories keeps Windows code out of the Mac app | one repository with both platform layers; clean-room rewrite; automatic sync |
| Reuse FastAPI + static UI; add pywebview shell | smallest shell, WebView2 already on Windows 11, no second UI | Electron (heavy), Tauri (needs Rust/MSVC), PySide6 (large), native WinUI (no Python reuse) |
| Primary ASR: faster-whisper on CPU, int8 | mature Windows wheels, word timestamps, streaming segments, no torch | openai-whisper/torch (heavy, slow); whisper.cpp/Vulkan as an optional AMD iGPU experiment |
| Second opinion: sherpa-onnx Parakeet TDT 0.6B v3 int8 | same NVIDIA model, CPU, already used for diarization | NeMo/torch; parakeet.cpp |
| Pin PyAV `<19` | faster-whisper 1.2.1 calls `av.open(metadata_errors=...)`, removed in PyAV 19; verified on 2026-12-30 | patching faster-whisper; unpinned av |
| Capture: evaluate cspa 1.4.2 first, PyAudioWPatch fallback, native helper escape hatch | cspa offers default-output/process loopback, 16 kHz mono and device following; it is new, so pin and soak-test it | soundcard (Windows mono issues), sounddevice (no loopback), virtual audio driver |
| Two cspa streams aligned on one wall clock; silence/trim past 40 ms; pause shifts the epoch | cspa's mixer returns one mixed stream, while Io/Altri must stay separate; a shared clock needs no native helper for the first prototype | one mixed stream; native QPC-timestamped helper now |
| CI runs on `windows-latest` with ffmpeg and the `titles` group; Mac-only helper tests are skipped on Windows | the inherited `macos-15` job tests the wrong platform and depends on scarce arm64 runners; the Mac-only fake-helper tests are POSIX executables | keeping the macOS runner; running without ffmpeg (fewer tests) |
| Two separate tracks for Io/Altri | keeps the upstream "told apart by channel" design and the echo logic | single mixed stream (simpler, loses side labels) |
| Python 3.12 via uv | matches upstream; all Windows wheels verified | 3.13 (wheels exist, but no need yet) |
| Models outside the executable under `%LOCALAPPDATA%\PAROLA\models` | first-run consent, checksums, smaller updates | bundling weights in the installer |
| PyAV fallback for file decoding; ffmpeg optional for ASR | Windows users often lack ffmpeg; faster-whisper already ships PyAV | hard-requiring ffmpeg for `transcribe` |
| Model download plan is platform-specific | MLX snapshots and CTranslate2/ONNX artifacts differ | one universal download list |
| ToTTI v1 installed from Hugging Face (`jacopo-grandi/totti-en-it`), pinned to the commit of tag `v1`, into `%LOCALAPPDATA%\PAROLA\models\opus-mt-en-it-totti-v1-ct2`; included in the first-run download (91 MB, CC BY 4.0) | the weights are now published; the translator already loads a CTranslate2 folder from disk, so a local_dir download is enough; pinning the commit keeps the weights from drifting | manual conversion of plain Opus-MT; a separate translation installer UI; not installing it |

## 5. Known gaps

- **Recording is a validated prototype, not yet a long-call feature.** Short captures (2-3 s),
  loopback tone, pause/resume and the session pipeline were exercised; a 30-minute call,
  drift over time, device switches, Bluetooth headsets, sleep/wake and the WebView Registra
  button still need a real test. Device changes are followed by cspa's default targets, but
  that has not been verified here.
- **Call-view translation is verified; live subtitles are not.** The model downloads,
  `Translator` translates, the translate endpoint returns the ToTTI line, and the **IT**
  toggle shows it in the window. Live subtitles/CC and listening still need a streaming
  capture helper and are hidden on Windows. Only ToTTI v1 is installed; the plain Opus-MT
  fallback is not auto-installed.
- **UI import through the file picker has not been clicked through** in the WebView. The
  server endpoint it calls was exercised with the full model set, and the window itself was
  opened and inspected.
- **Default Whisper conversion is unbenchmarked.** `dropbox-dash/faster-whisper-large-v3-turbo`
  is a third-party CTranslate2 conversion; it must be compared with the MLX baseline before
  claiming parity.
- **VAD differs** between the MLX backend (upstream energy VAD) and faster-whisper (Silero
  `vad_filter`). This can change doubtful-word flags and WER; measure and port if needed.
- **Diarization ran on a five-second single-speaker sample only.** Tray, floating recorder,
  call detection, dictation and packaging are not ported yet.
- **The settings gear still shows Mac-shaped device controls** (audio input/output lists and
  the dictation switch). The Windows guide, setup text and sidebar recorder are already
  host-aware; the rest is phase 4.
- The Mac-only tests are skipped on Windows with explicit reasons (Swift/POSIX helper, MLX
  decoding, MLX model plan). They must keep running on macOS CI.

## 6. Verification targets for the finished port

These are proposed acceptance targets to confirm with the author before release:

- Fidelity WER on the adjudicated references: no worse than +1.0 point versus the macOS
  baseline for each language, with any gap explained and dated.
- After the first model download, zero outbound network requests during transcription and
  review.
- One-hour call: both tracks aligned within 100 ms at the end (to be confirmed after the
  capture prototype), memory peak within the 16 GB target machine's budget, no lost audio on
  pause/resume or device switch.
- No audio or personal data in logs, git, crash reports or temp files; deleted calls remain
  recoverable only from the app's trash, as on macOS.
