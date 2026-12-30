<h1 align="center"><img src="docs/assets/parola.png" alt="P.A.R.O.L.A." width="720"></h1>
<p align="center"><b>P</b>arlato <b>A</b>scoltato, <b>R</b>iconosciuto e <b>O</b>rganizzato in <b>L</b>ocale, <b>A</b>lla lettera</p>
<p align="center"><b>Windows port</b> — local, word-for-word transcription of Italian and English audio and calls.</p>

**Looking for the macOS version?** → [`jacopo-grandi/parola`](https://github.com/jacopo-grandi/parola).
The macOS app lives there; this repository is the Windows app. They are separate projects linked
from their READMEs, and Windows code lives only here.

Status: **in development**. The foundation works: the app opens in a native WebView2 window,
imports audio and video files, transcribes them locally, marks doubtful words with a second
model, and keeps the review, search, project, glossary and export workflow. Call recording
(microphone + system audio on two aligned tracks) has a working prototype, and the first-run
download now installs ToTTI v1, the EN→IT translation model. Tray, floating recorder, call
detection, dictation, live subtitles, packaging and the remaining validation are still to
come; the step-by-step plan and current gaps are in
[`docs/windows/PORTING_PLAN.md`](docs/windows/PORTING_PLAN.md).

## What works today on Windows

- **Native window**: `parola desktop` opens the existing web UI in Edge WebView2 through
  pywebview, around the local FastAPI engine.
- **Local transcription of audio/video files**: faster-whisper (CTranslate2, CPU, int8) with
  `whisper-large-v3-turbo`, word timestamps, growing text and progress. Italian, English, or
  both in the same file.
- **Doubtful words**: Parakeet TDT 0.6B v3 through sherpa-onnx (int8, CPU) flags the words a
  second model does not confirm; the person reviews and corrects only those.
- **Recording a call (prototype)**: **Registra** captures the default microphone ("Io") and
  the system output ("Altri") through WASAPI loopback as two 16 kHz mono tracks, with live
  levels, pause/resume and a clock that keeps the tracks aligned. Stopping starts the same
  transcription, doubtful-word and voice pipeline as an imported file.
- **Who speaks**: sherpa-onnx diarization on imported files and recordings, with the same
  models and clustering as the macOS app (validated so far only on a short single-speaker
  sample on Windows).
- **English calls in Italian (ToTTI v1)**: the first-run download installs
  [`jacopo-grandi/totti-en-it`](https://huggingface.co/jacopo-grandi/totti-en-it) (tag `v1`,
  CC BY 4.0, 91 MB); in a call, the **IT** toggle shows Italian under every English line.
  Verified in the Windows window and through the local API: the engine records
  `opus-mt-en-it-totti-v1-ct2` and the IT toggle shows the Italian line under the English one.
- **The shared workflow**: corrections and undo, learned glossary, search across calls,
  projects, title suggestions, and export to text, Markdown, Word, JSON or PDF.
- **First-run download with consent**: the app lists the models and downloads them only when
  asked (about 2.2 GB once); after that, transcription, translation and review run offline.
- **CLI**: `parola transcribe`, `parola serve`, `parola desktop`, `parola doctor` and the
  existing maintenance commands.

### Not yet on Windows

- The recording prototype still needs a long-call soak (30+ minutes), device switching and
  Bluetooth testing, and validation of the live clock alignment on real calls. Choosing the
  input/output device is done from Windows Settings, not yet from the app.
- Tray icon, floating recorder, call detection, dictation and live subtitles (CC/listening).
- The packaged installer and the frozen executable.

## Install and run (development)

Requirements: Windows 11 x64, Python 3.12 managed by [`uv`](https://docs.astral.sh/uv/), and the
Edge WebView2 runtime (preinstalled on Windows 11). `ffmpeg` is optional for transcription: when
it is not on PATH, PyAV decodes the input. It is still needed for FLAC compression, playback of
FLAC files and loudness measurement.

```powershell
git clone https://github.com/jacopo-grandi/parola-windows.git
cd parola-windows
uv python install 3.12
uv sync
uv run parola desktop
```

On first start the app asks before downloading the speech, voice and translation models. Calls and
transcripts go to `%LOCALAPPDATA%\PAROLA\calls`, models to `%LOCALAPPDATA%\PAROLA\models`.

Or from a terminal:

```powershell
uv run parola transcribe .\call.m4a --lang it
uv run parola doctor
```

`parola transcribe` writes `<name>.json` (segments and words with timestamps) and `<name>.txt`
next to the input, or into `--out`.

More detail, environment overrides and the optional ffmpeg install: [`docs/windows/DEV_SETUP.md`](docs/windows/DEV_SETUP.md).

## Windows and macOS: same product, different platform layers

| Layer | macOS app (`parola`) | Windows app (this repository) |
|---|---|---|
| Primary speech model | mlx-whisper (Apple Silicon) | faster-whisper / CTranslate2 (CPU, int8) |
| Second opinion | parakeet-mlx | sherpa-onnx Parakeet TDT 0.6B v3 int8 |
| Diarization | sherpa-onnx, pyannote + WeSpeaker | same models, running on Windows |
| EN→IT translation | CTranslate2, ToTTI v1 | CTranslate2, ToTTI v1 installed from Hugging Face |
| Audio capture | Core Audio process taps, Swift helper | cspa / WASAPI loopback (mic + default output), prototype |
| Native shell | SwiftUI + WKWebView, menu bar | pywebview + Edge WebView2 |
| File decoding | ffmpeg | ffmpeg or PyAV fallback |
| Data folder | `~/Library/Application Support/P.A.R.O.L.A.` | `%LOCALAPPDATA%\PAROLA` |

The schema, correction log, glossary, search, projects, export, title logic and web UI are shared
with the Mac codebase. The Windows-specific code lives in this repository only: `host.py`, the
ASR factory and Windows backends, the Windows capture helper, the Windows download plan, the
desktop shell and the Windows guide. The macOS-only folders and tests still present in the tree
are the upstream core this port started from; they are not part of the Windows app and are
skipped on Windows.

The two repositories are developed separately. Shared-core fixes are copied by hand and should
stay portable; platform-specific changes belong in their own repository. There is no automatic
sync, and a change made here does not modify the macOS app.

## Repository layout

| Path | What it is |
|---|---|
| `src/parola/host.py` | host detection, app folders, ffmpeg lookup |
| `src/parola/asr/` | ASR interfaces, factory and the Windows backends |
| `src/parola/desktop/` | pywebview shell and the local engine supervisor |
| `src/parola/app/` | FastAPI server and static web UI (host-aware) |
| `src/parola/capture/` | recording session, Windows capture helper (cspa/WASAPI) and device listing |
| `src/parola/models.py` | model readiness and the first download plan |
| `docs/windows/` | porting plan and Windows development setup |
| `tests/` | shared tests plus Windows-specific tests |

## Development

```powershell
uv run pytest
uv run ruff check . ; uv run ruff format --check .
```

The porting plan, architecture decisions and acceptance criteria are in
[`docs/windows/PORTING_PLAN.md`](docs/windows/PORTING_PLAN.md). The macOS repository keeps its own
installer, native shell and Core Audio capture; the measurement method is described in
[`METHODOLOGY.md`](METHODOLOGY.md) and [`TOTTI.md`](TOTTI.md). Windows WER/RTF parity is still to
be measured and written down.

## Models and licences

| Model | What it does | Licence | Size |
|---|---|---|---|
| Whisper large-v3-turbo (CTranslate2, `dropbox-dash/faster-whisper-large-v3-turbo`) | transcript | MIT | 1.6 GB |
| Parakeet TDT 0.6B v3 (sherpa-onnx int8 export) | doubtful words | CC BY 4.0 | 0.5 GB |
| pyannote segmentation 3.0 + WeSpeaker VoxCeleb ResNet34-LM | who speaks | MIT / CC BY 4.0 | 33 MB |
| [ToTTI v1](https://huggingface.co/jacopo-grandi/totti-en-it) (`jacopo-grandi/totti-en-it`, tag `v1`) | EN→IT translation | CC BY 4.0, with the attributions in its model card | 91 MB |

Weights are not in this repository: the app downloads them once, only when the person asks.
ToTTI v1 is pinned to the commit the `v1` tag points to.

## The macOS version

The original app, with its native menu bar, floating recorder, Core Audio capture, dictation and
live subtitles, is at [`jacopo-grandi/parola`](https://github.com/jacopo-grandi/parola).

## License

Code: [MIT](LICENSE). The P.A.R.O.L.A. name and logo identify this project and are not covered by
the MIT license: forks and derived works may not present themselves under them.
